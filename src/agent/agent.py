"""
Google ADK Multi-Tool Agent Orchestrator for SmartDesk AI.
Connects OpenAI GPT-4o via LiteLLM with Hybrid RAG retrieval, Human-in-the-Loop
ticketing workflows, multi-turn session memory, and LangSmith observability.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Coroutine, Dict, List, Optional, TypeVar

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.events import Event, EventActions
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from src.agent.config import (
    calculate_turn_cost_usd,
    get_default_fallback_model,
    get_default_provider_and_model,
    resolve_model_string,
)
from src.agent.prompts import SMARTDESK_SYSTEM_INSTRUCTION
from src.agent.tools import SmartDeskTools
from src.observability import (
    configure_gcp_observability,
    is_langsmith_enabled,
    log_turn_telemetry,
)
from src.rag.hybrid_retriever import HybridRetriever
from src.rag.indexer import normalize_user_role
from src.security import InputSecurityGuardrail
from src.ticketing.service import TicketingService

load_dotenv()
logger = logging.getLogger(__name__)

T = TypeVar("T")


def _run_coro(coro: Coroutine[Any, Any, T]) -> T:
    """Safely execute an async coroutine from synchronous code (including inside running loops)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


# Optional LangSmith tracing decorator
try:
    from langsmith import traceable as _langsmith_traceable
except ImportError:
    _langsmith_traceable = None


@dataclass
class SmartDeskResponse:
    """Structured response object returned by SmartDeskAgent after each turn."""

    text: str
    session_id: str
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    sources: List[Dict[str, Any]] = field(default_factory=list)
    retrieved_context: str = ""
    confidence: Optional[float] = None
    confidence_zone: Optional[str] = None
    user_role: str = "employee"
    restricted_access_blocked: bool = False
    blocked_doc_ids: List[str] = field(default_factory=list)
    blocked_doc_titles: List[str] = field(default_factory=list)
    escalation_needed: bool = False
    pending_ticket_draft: Optional[Dict[str, Any]] = None
    created_ticket: Optional[Dict[str, Any]] = None
    employee_email: Optional[str] = None
    latency_ms: float = 0.0
    langsmith_traced: bool = False
    model_used: str = ""
    used_fallback_llm: bool = False
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    cost_breakdown: Dict[str, Any] = field(default_factory=dict)


def _dynamic_system_instruction(ctx: ReadonlyContext) -> str:
    """
    Inject the current verified SSO role and session corporate email from ADK session
    state on every turn so role/email changes in the sidebar take effect immediately
    without re-asking for email, while user chat text can never spoof SSO privileges.
    """
    state = getattr(ctx, "state", None) or {}
    active_role = normalize_user_role(state.get("user_role", "employee"))
    active_email = (state.get("employee_email") or "").strip().lower()
    email_line = (
        f"- **Verified Session Corporate Email:** `{active_email}` "
        "(already set in the employee's session — reuse this email automatically when calling "
        "`draft_support_ticket`, `check_ticket_status`, or `add_ticket_comment` WITHOUT asking the employee for their email again!)\n"
        if active_email
        else "- **Verified Session Corporate Email:** *(not set yet — ask the employee once if needed for ticket creation or status lookup)*\n"
    )
    return (
        f"{SMARTDESK_SYSTEM_INSTRUCTION}\n\n"
        "### ACTIVE VERIFIED SSO SESSION CONTEXT\n"
        f"- **Current Verified SSO Role:** `{active_role}`\n"
        f"{email_line}"
        "- If the Verified SSO Role or Email differs from an earlier turn in the conversation, "
        "you **MUST** call `search_knowledge_base` (or `check_ticket_status`) fresh instead of "
        "reusing an earlier refusal or answer from a previous role/email.\n"
    )


def create_adk_agent(
    tools_container: SmartDeskTools,
    model_name: Optional[str] = None,
    api_key: Optional[str] = None,
    api_base: Optional[str] = None,
) -> Agent:
    """
    Factory function to construct the Google ADK LlmAgent wired with LiteLLM
    (provider-agnostic) and the SmartDesk toolset.
    """
    if model_name:
        resolved_model = model_name
    else:
        default_provider, default_model = get_default_provider_and_model()
        resolved_model = resolve_model_string(default_provider, default_model)

    llm_kwargs: Dict[str, Any] = {}
    if api_key and api_key.strip():
        llm_kwargs["api_key"] = api_key.strip()
    if api_base and api_base.strip():
        llm_kwargs["api_base"] = api_base.strip()

    return Agent(
        name="smartdesk_ai_agent",
        model=LiteLlm(model=resolved_model, **llm_kwargs),
        description=(
            "Enterprise IT & HR Operations Agent for NovaTech Solutions. "
            "Resolves policy questions with Hybrid RAG citations, creates HITL-confirmed "
            "support tickets, and checks live ticket statuses."
        ),
        instruction=_dynamic_system_instruction,
        tools=tools_container.get_tools(),
    )


class SmartDeskAgent:
    """
    High-level conversational controller wrapping Google ADK Runner and SessionService.
    Provides synchronous and asynchronous interfaces suitable for Streamlit, CLI, and Pytest.
    """

    def __init__(
        self,
        retriever: Optional[HybridRetriever] = None,
        ticketing: Optional[TicketingService] = None,
        model_name: Optional[str] = None,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        fallback_model_name: Optional[str] = "__default__",
        fallback_api_key: Optional[str] = None,
        fallback_api_base: Optional[str] = None,
        app_name: str = "smartdesk_ai",
        max_retries: int = 3,
        retry_base_delay: float = 0.75,
    ):
        self.app_name = app_name
        if model_name:
            self.model_name = model_name
        else:
            default_provider, default_model = get_default_provider_and_model()
            self.model_name = resolve_model_string(default_provider, default_model)
        self._api_key = api_key
        self._api_base = api_base
        self.fallback_model_name = (
            get_default_fallback_model()
            if fallback_model_name == "__default__"
            else (fallback_model_name.strip() if fallback_model_name else None)
        )
        self._fallback_api_key = fallback_api_key
        self._fallback_api_base = fallback_api_base
        self.max_retries = max(1, max_retries)
        self.retry_base_delay = max(0.0, retry_base_delay)
        self.security_guardrail = InputSecurityGuardrail()
        configure_gcp_observability(service_name=self.app_name)
        self.retriever = retriever or HybridRetriever()
        self.ticketing = ticketing or TicketingService()
        self.tools_container = SmartDeskTools(
            retriever=self.retriever,
            ticketing=self.ticketing,
        )
        self.adk_agent = create_adk_agent(
            tools_container=self.tools_container,
            model_name=self.model_name,
            api_key=self._api_key,
            api_base=self._api_base,
        )
        self.session_service = InMemorySessionService()
        self.runner = Runner(
            app_name=self.app_name,
            agent=self.adk_agent,
            session_service=self.session_service,
        )
        self.fallback_adk_agent: Optional[Agent] = None
        self.fallback_runner: Optional[Runner] = None
        self._rebuild_fallback_runner()

    def _rebuild_fallback_runner(self) -> None:
        """Initialize or clear the secondary fallback LLM runner sharing session_service."""
        if (
            self.fallback_model_name
            and self.fallback_model_name.lower() not in ("none", "disabled")
            and self.fallback_model_name != self.model_name
        ):
            self.fallback_adk_agent = create_adk_agent(
                tools_container=self.tools_container,
                model_name=self.fallback_model_name,
                api_key=self._fallback_api_key,
                api_base=self._fallback_api_base,
            )
            self.fallback_runner = Runner(
                app_name=self.app_name,
                agent=self.fallback_adk_agent,
                session_service=self.session_service,
            )
        else:
            self.fallback_adk_agent = None
            self.fallback_runner = None

    def switch_model(
        self,
        model_name: str,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
        fallback_model_name: Optional[str] = "__keep__",
        fallback_api_key: Optional[str] = "__keep__",
        fallback_api_base: Optional[str] = "__keep__",
    ) -> str:
        """
        Hot-swap the underlying Primary (and optional Secondary Fallback) LiteLLM
        provider/model at runtime without resetting active ADK sessions or history.
        """
        clean_model = model_name.strip()
        if not clean_model:
            raise ValueError("model_name must be a non-empty LiteLLM model identifier.")

        self.model_name = clean_model
        self._api_key = api_key.strip() if api_key and api_key.strip() else None
        self._api_base = api_base.strip() if api_base and api_base.strip() else None
        if fallback_model_name != "__keep__":
            fb = (fallback_model_name or "").strip()
            self.fallback_model_name = None if (not fb or fb.lower().startswith("none")) else fb
        if fallback_api_key != "__keep__":
            self._fallback_api_key = fallback_api_key.strip() if fallback_api_key and fallback_api_key.strip() else None
        if fallback_api_base != "__keep__":
            self._fallback_api_base = fallback_api_base.strip() if fallback_api_base and fallback_api_base.strip() else None

        self.adk_agent = create_adk_agent(
            tools_container=self.tools_container,
            model_name=self.model_name,
            api_key=self._api_key,
            api_base=self._api_base,
        )
        self.runner = Runner(
            app_name=self.app_name,
            agent=self.adk_agent,
            session_service=self.session_service,
        )
        self._rebuild_fallback_runner()
        logger.info(
            "SmartDeskAgent switched runtime LLM to primary='%s', fallback='%s'",
            self.model_name,
            self.fallback_model_name,
        )
        return self.model_name

    def _default_initial_state(
        self,
        employee_email: str = "",
        user_role: str = "employee",
    ) -> Dict[str, Any]:
        return {
            "employee_email": employee_email.strip().lower() if employee_email else "",
            "user_role": normalize_user_role(user_role),
            "last_retrieval": None,
            "pending_ticket_draft": None,
            "last_created_ticket": None,
        }

    def _update_session_state(
        self,
        session_id: str,
        user_id: str,
        state_delta: Dict[str, Any],
    ) -> None:
        """Persist a state_delta into ADK's session service using an official system Event."""
        async def _apply() -> None:
            session = await self.session_service.get_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id,
            )
            if session is not None:
                ev = Event(
                    invocation_id=f"sys_{uuid.uuid4().hex[:8]}",
                    author=self.adk_agent.name,
                    actions=EventActions(state_delta=state_delta),
                )
                await self.session_service.append_event(session=session, event=ev)

        _run_coro(_apply())

    def create_session(
        self,
        user_id: str = "employee",
        session_id: Optional[str] = None,
        employee_email: str = "",
        user_role: str = "employee",
    ) -> str:
        """Create and initialize a new multi-turn conversation session."""
        sid = session_id or f"sess_{uuid.uuid4().hex[:10]}"
        _run_coro(
            self.session_service.create_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=sid,
                state=self._default_initial_state(employee_email=employee_email, user_role=user_role),
            )
        )
        return sid

    def ensure_session(
        self,
        user_id: str = "employee",
        session_id: str = "default",
        employee_email: str = "",
        user_role: Optional[str] = None,
    ) -> str:
        """Ensure a session exists before running a turn; create if absent."""
        existing = _run_coro(
            self.session_service.get_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id,
            )
        )
        if existing is None:
            _run_coro(
                self.session_service.create_session(
                    app_name=self.app_name,
                    user_id=user_id,
                    session_id=session_id,
                    state=self._default_initial_state(
                        employee_email=employee_email,
                        user_role=user_role or "employee",
                    ),
                )
            )
        else:
            delta: Dict[str, Any] = {}
            if employee_email and not existing.state.get("employee_email"):
                delta["employee_email"] = employee_email.strip().lower()
            if user_role is not None:
                norm_role = normalize_user_role(user_role)
                if existing.state.get("user_role") != norm_role:
                    delta["user_role"] = norm_role
            if delta:
                self._update_session_state(
                    session_id=session_id,
                    user_id=user_id,
                    state_delta=delta,
                )
        return session_id

    def get_session_state(
        self,
        session_id: str = "default",
        user_id: str = "employee",
    ) -> Dict[str, Any]:
        """Return a snapshot of the current session's structured state."""
        session = _run_coro(
            self.session_service.get_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=session_id,
            )
        )
        return dict(session.state) if session else {}

    def set_employee_email(
        self,
        email: str,
        session_id: str = "default",
        user_id: str = "employee",
    ) -> None:
        """Pre-populate or update the employee's email in session memory."""
        self.ensure_session(user_id=user_id, session_id=session_id)
        self._update_session_state(
            session_id=session_id,
            user_id=user_id,
            state_delta={"employee_email": email.strip().lower()},
        )

    def set_user_role(
        self,
        role: str,
        session_id: str = "default",
        user_id: str = "employee",
    ) -> str:
        """Explicitly update the verified SSO user role in session state (never settable from chat text)."""
        norm_role = normalize_user_role(role)
        self.ensure_session(user_id=user_id, session_id=session_id, user_role=norm_role)
        return norm_role

    def reset_session(
        self,
        session_id: str = "default",
        user_id: str = "employee",
        employee_email: str = "",
    ) -> str:
        """Delete an existing session and recreate a clean conversation context."""
        try:
            _run_coro(
                self.session_service.delete_session(
                    app_name=self.app_name,
                    user_id=user_id,
                    session_id=session_id,
                )
            )
        except Exception:
            pass
        return self.create_session(
            user_id=user_id,
            session_id=session_id,
            employee_email=employee_email,
        )

    def _execute_turn_sync(
        self,
        message: str,
        session_id: str,
        user_id: str,
        employee_email: str = "",
    ) -> SmartDeskResponse:
        """Core synchronous turn execution using Google ADK Runner."""
        start_time = time.perf_counter()
        self.ensure_session(
            user_id=user_id,
            session_id=session_id,
            employee_email=employee_email,
        )

        # Pre-Validation Input Security Guardrail (< 1 ms, zero LLM cost)
        sec_result = self.security_guardrail.validate(message=message, session_id=session_id)
        if not sec_result.allowed:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            state = self.get_session_state(session_id=session_id, user_id=user_id)
            log_turn_telemetry(
                session_id=session_id,
                model_name=self.model_name,
                tools_called=[f"security_blocked:{sec_result.threat_type}"],
                confidence=None,
                escalation_needed=False,
                latency_ms=latency_ms,
            )
            return SmartDeskResponse(
                text=sec_result.safe_refusal_message,
                session_id=session_id,
                tool_calls=[
                    {
                        "name": "input_security_guardrail",
                        "args": {"action": "blocked"},
                        "response": {
                            "allowed": False,
                            "threat_type": sec_result.threat_type,
                            "matched_rule": sec_result.matched_rule,
                        },
                    }
                ],
                employee_email=state.get("employee_email") or None,
                latency_ms=latency_ms,
                langsmith_traced=is_langsmith_enabled(),
            )

        user_content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=message)],
        )

        def _collect_from_runner(active_runner: Runner) -> Dict[str, Any]:
            t_calls: List[Dict[str, Any]] = []
            t_parts: List[str] = []
            rag_flag = False
            created_tkt: Optional[Dict[str, Any]] = None
            in_toks = 0
            out_toks = 0

            events = active_runner.run(
                user_id=user_id,
                session_id=session_id,
                new_message=user_content,
            )
            for event in events:
                usage = getattr(event, "usage_metadata", None)
                if usage is not None:
                    p_tok = getattr(usage, "prompt_token_count", None)
                    c_tok = getattr(usage, "candidates_token_count", None)
                    if isinstance(p_tok, int):
                        in_toks += p_tok
                    if isinstance(c_tok, int):
                        out_toks += c_tok

                for fc in event.get_function_calls():
                    t_calls.append(
                        {
                            "name": fc.name,
                            "args": dict(fc.args) if fc.args else {},
                            "response": None,
                        }
                    )
                    if fc.name == "search_knowledge_base":
                        rag_flag = True

                for fr in event.get_function_responses():
                    resp_dict = dict(fr.response) if fr.response else {}
                    for entry in reversed(t_calls):
                        if entry["name"] == fr.name and entry["response"] is None:
                            entry["response"] = resp_dict
                            break
                    if fr.name == "create_support_ticket" and resp_dict.get("status") == "created":
                        created_tkt = resp_dict

                if event.is_final_response() and event.content and event.content.parts:
                    for part in event.content.parts:
                        if getattr(part, "text", None):
                            t_parts.append(part.text)

            return {
                "tool_calls": t_calls,
                "final_text_parts": t_parts,
                "rag_used": rag_flag,
                "created_ticket": created_tkt,
                "input_tokens": in_toks,
                "output_tokens": out_toks,
            }

        turn_data: Optional[Dict[str, Any]] = None
        last_error: Optional[Exception] = None
        active_model_used = self.model_name
        used_fallback_llm = False

        # 1. Primary LLM with exponential-backoff retry
        primary_error_msg: Optional[str] = None
        fallback_error_msg: Optional[str] = None
        for attempt in range(self.max_retries):
            try:
                turn_data = _collect_from_runner(self.runner)
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                primary_error_msg = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "Primary LLM '%s' attempt %d/%d failed: %s",
                    self.model_name,
                    attempt + 1,
                    self.max_retries,
                    exc,
                )
                if attempt + 1 < self.max_retries and self.retry_base_delay > 0:
                    time.sleep(self.retry_base_delay * (2 ** attempt))

        # 2. Automatic Failover to Secondary Configured LLM (Principle #5: LLM Resilience)
        if last_error is not None and self.fallback_runner is not None and self.fallback_model_name:
            logger.warning(
                "Primary LLM '%s' unavailable. Automatically failing over to secondary LLM '%s'.",
                self.model_name,
                self.fallback_model_name,
            )
            try:
                turn_data = _collect_from_runner(self.fallback_runner)
                active_model_used = self.fallback_model_name
                used_fallback_llm = True
                last_error = None
            except Exception as fb_exc:
                fallback_error_msg = f"{type(fb_exc).__name__}: {fb_exc}"
                logger.error(
                    "Secondary fallback LLM '%s' also failed: %s",
                    self.fallback_model_name,
                    fb_exc,
                )
                last_error = fb_exc

        # 3. Graceful Degradation if all configured LLMs are unreachable
        if last_error is not None or turn_data is None:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            state = self.get_session_state(session_id=session_id, user_id=user_id)
            log_turn_telemetry(
                session_id=session_id,
                model_name=self.model_name,
                tools_called=["llm_fallback"],
                confidence=None,
                escalation_needed=True,
                latency_ms=latency_ms,
                used_fallback_llm=False,
            )
            return SmartDeskResponse(
                text=(
                    "I'm sorry — I ran into a temporary connectivity issue reaching the AI service "
                    "after multiple retry attempts. Please try your request again in a moment. "
                    "If this is urgent, you can contact the 24/7 IT Helpdesk at extension 4357 (HELP) "
                    "or check existing tickets in the **Ticket Management Dashboard** tab."
                ),
                session_id=session_id,
                tool_calls=[
                    {
                        "name": "llm_failover_diagnostic",
                        "args": {
                            "primary_model": self.model_name,
                            "fallback_model": self.fallback_model_name or "None",
                        },
                        "response": {
                            "primary_error": (primary_error_msg or "")[:240],
                            "fallback_error": (fallback_error_msg or "Not attempted")[:240],
                        },
                    }
                ],
                escalation_needed=True,
                pending_ticket_draft=state.get("pending_ticket_draft"),
                employee_email=state.get("employee_email") or None,
                latency_ms=latency_ms,
                langsmith_traced=is_langsmith_enabled(),
                model_used=self.model_name,
                used_fallback_llm=False,
            )

        tool_calls_log = turn_data["tool_calls"]
        final_text_parts = turn_data["final_text_parts"]
        rag_used_this_turn = turn_data["rag_used"]
        created_ticket_this_turn = turn_data["created_ticket"]
        input_tokens = turn_data["input_tokens"]
        output_tokens = turn_data["output_tokens"]

        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        state = self.get_session_state(session_id=session_id, user_id=user_id)

        sources: List[Dict[str, Any]] = []
        retrieved_context = ""
        confidence: Optional[float] = None
        confidence_zone: Optional[str] = None
        restricted_access_blocked = False
        blocked_doc_ids: List[str] = []
        blocked_doc_titles: List[str] = []
        escalation_needed = False
        active_role = normalize_user_role(state.get("user_role", "employee"))

        if rag_used_this_turn and state.get("last_retrieval"):
            lr = state["last_retrieval"]
            sources = lr.get("sources", [])
            retrieved_context = lr.get("formatted_context", "")
            confidence = lr.get("confidence")
            confidence_zone = lr.get("confidence_zone")
            restricted_access_blocked = bool(lr.get("restricted_access_blocked", False))
            blocked_doc_ids = list(lr.get("blocked_doc_ids") or [])
            blocked_doc_titles = list(lr.get("blocked_doc_titles") or [])
            escalation_needed = bool(lr.get("escalation_needed", False))

        final_text = "\n".join(final_text_parts).strip()
        if not final_text:
            final_text = (
                "I processed your request, but did not generate a text response. "
                "Please let me know how I can help you further."
            )

        # Fallback token estimate if a provider omits usage_metadata
        if input_tokens == 0 and output_tokens == 0 and final_text:
            input_tokens = max(1, (len(message) + len(retrieved_context)) // 4)
            output_tokens = max(1, len(final_text) // 4)

        embedding_tokens = max(1, len(message) // 4) if (rag_used_this_turn and self.retriever.has_real_embeddings) else 0
        cost_info = calculate_turn_cost_usd(
            model_name=active_model_used,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            embedding_tokens=embedding_tokens,
        )

        log_turn_telemetry(
            session_id=session_id,
            model_name=active_model_used,
            tools_called=[tc["name"] for tc in tool_calls_log],
            confidence=confidence,
            escalation_needed=escalation_needed,
            latency_ms=latency_ms,
            ticket_created_id=(created_ticket_this_turn or {}).get("ticket_id"),
            input_tokens=cost_info["input_tokens"],
            output_tokens=cost_info["output_tokens"],
            total_tokens=cost_info["total_tokens"],
            estimated_cost_usd=cost_info["total_cost_usd"],
            used_fallback_llm=used_fallback_llm,
        )

        return SmartDeskResponse(
            text=final_text,
            session_id=session_id,
            tool_calls=tool_calls_log,
            sources=sources,
            retrieved_context=retrieved_context,
            confidence=confidence,
            confidence_zone=confidence_zone,
            user_role=active_role,
            restricted_access_blocked=restricted_access_blocked,
            blocked_doc_ids=blocked_doc_ids,
            blocked_doc_titles=blocked_doc_titles,
            escalation_needed=escalation_needed,
            pending_ticket_draft=state.get("pending_ticket_draft"),
            created_ticket=created_ticket_this_turn,
            employee_email=state.get("employee_email") or None,
            latency_ms=latency_ms,
            langsmith_traced=is_langsmith_enabled(),
            model_used=active_model_used,
            used_fallback_llm=used_fallback_llm,
            input_tokens=cost_info["input_tokens"],
            output_tokens=cost_info["output_tokens"],
            total_tokens=cost_info["total_tokens"],
            estimated_cost_usd=cost_info["total_cost_usd"],
            cost_breakdown=cost_info,
        )

    def chat(
        self,
        message: str,
        session_id: str = "default",
        user_id: str = "employee",
        employee_email: str = "",
    ) -> SmartDeskResponse:
        """
        Send a message to SmartDesk AI and receive a structured SmartDeskResponse.
        Automatically traces the turn in LangSmith when LANGSMITH_TRACING=true.
        """
        if is_langsmith_enabled() and _langsmith_traceable is not None:
            traced_fn = _langsmith_traceable(
                name="smartdesk_agent_turn",
                run_type="chain",
                metadata={"session_id": session_id, "model": self.model_name},
            )(self._execute_turn_sync)
            return traced_fn(
                message=message,
                session_id=session_id,
                user_id=user_id,
                employee_email=employee_email,
            )
        return self._execute_turn_sync(
            message=message,
            session_id=session_id,
            user_id=user_id,
            employee_email=employee_email,
        )

    async def achat(
        self,
        message: str,
        session_id: str = "default",
        user_id: str = "employee",
        employee_email: str = "",
    ) -> SmartDeskResponse:
        """Asynchronous interface wrapping chat() in a background thread."""
        return await asyncio.to_thread(
            self.chat,
            message,
            session_id,
            user_id,
            employee_email,
        )

    def confirm_pending_ticket(
        self,
        session_id: str = "default",
        user_id: str = "employee",
        title: Optional[str] = None,
        description: Optional[str] = None,
        category: Optional[str] = None,
        priority: Optional[str] = None,
        employee_email: Optional[str] = None,
    ) -> SmartDeskResponse:
        """
        Programmatic helper for interactive UI confirmation buttons (HITL).
        Supports inline edits made directly in the HITL preview card before submission,
        synchronizing the updated draft into session state prior to confirmation.
        """
        state = self.get_session_state(session_id=session_id, user_id=user_id)
        draft = dict(state.get("pending_ticket_draft") or {})
        edited_fields: List[str] = []
        if draft:
            if title is not None and title.strip() and title.strip() != draft.get("title"):
                draft["title"] = title.strip()
                edited_fields.append(f"Title='{draft['title']}'")
            if description is not None and description.strip() and description.strip() != draft.get("description"):
                draft["description"] = description.strip()
                edited_fields.append("updated Description")
            if category is not None and category.strip() and category.strip() != draft.get("category"):
                draft["category"] = category.strip()
                edited_fields.append(f"Category='{draft['category']}'")
            if priority is not None and priority.strip() and priority.strip() != draft.get("priority"):
                draft["priority"] = priority.strip()
                edited_fields.append(f"Priority='{draft['priority']}'")
            if employee_email is not None and employee_email.strip() and employee_email.strip().lower() != draft.get("employee_email"):
                draft["employee_email"] = employee_email.strip().lower()
                edited_fields.append(f"Email='{draft['employee_email']}'")

            if edited_fields:
                self._update_session_state(
                    session_id=session_id,
                    user_id=user_id,
                    state_delta={
                        "pending_ticket_draft": draft,
                        "employee_email": draft.get("employee_email", state.get("employee_email", "")),
                    },
                )
                return self.chat(
                    message=(
                        "Yes, I reviewed and updated the draft with: "
                        f"Title='{draft['title']}', Category='{draft['category']}', "
                        f"Priority='{draft['priority']}', Employee Email='{draft['employee_email']}', "
                        f"Description='{draft['description']}'. "
                        "I confirm these exact updated details. Please go ahead and submit the support ticket now."
                    ),
                    session_id=session_id,
                    user_id=user_id,
                )

        return self.chat(
            message="Yes, I confirm all the ticket details above. Please go ahead and submit the support ticket now.",
            session_id=session_id,
            user_id=user_id,
        )

    def cancel_pending_ticket(
        self,
        session_id: str = "default",
        user_id: str = "employee",
    ) -> SmartDeskResponse:
        """
        Programmatic helper for interactive UI cancellation buttons (HITL).
        Clears the pending draft and notifies the agent conversationally.
        """
        self._update_session_state(
            session_id=session_id,
            user_id=user_id,
            state_delta={"pending_ticket_draft": None},
        )
        return self.chat(
            message="Please cancel this ticket draft for now; do not submit it.",
            session_id=session_id,
            user_id=user_id,
        )
