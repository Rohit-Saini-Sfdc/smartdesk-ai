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
from google.adk.events import Event, EventActions
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from src.agent.config import (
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
    escalation_needed: bool = False
    pending_ticket_draft: Optional[Dict[str, Any]] = None
    created_ticket: Optional[Dict[str, Any]] = None
    employee_email: Optional[str] = None
    latency_ms: float = 0.0
    langsmith_traced: bool = False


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
        instruction=SMARTDESK_SYSTEM_INSTRUCTION,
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

    def switch_model(
        self,
        model_name: str,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
    ) -> str:
        """
        Hot-swap the underlying LiteLLM provider/model at runtime without resetting
        active ADK sessions, conversation history, or pending HITL drafts.
        """
        clean_model = model_name.strip()
        if not clean_model:
            raise ValueError("model_name must be a non-empty LiteLLM model identifier.")

        self.model_name = clean_model
        self._api_key = api_key.strip() if api_key and api_key.strip() else None
        self._api_base = api_base.strip() if api_base and api_base.strip() else None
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
        logger.info("SmartDeskAgent switched runtime LLM to '%s'", self.model_name)
        return self.model_name

    def _default_initial_state(self, employee_email: str = "") -> Dict[str, Any]:
        return {
            "employee_email": employee_email.strip().lower() if employee_email else "",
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
                    author="system",
                    actions=EventActions(state_delta=state_delta),
                )
                await self.session_service.append_event(session=session, event=ev)

        _run_coro(_apply())

    def create_session(
        self,
        user_id: str = "employee",
        session_id: Optional[str] = None,
        employee_email: str = "",
    ) -> str:
        """Create and initialize a new multi-turn conversation session."""
        sid = session_id or f"sess_{uuid.uuid4().hex[:10]}"
        _run_coro(
            self.session_service.create_session(
                app_name=self.app_name,
                user_id=user_id,
                session_id=sid,
                state=self._default_initial_state(employee_email=employee_email),
            )
        )
        return sid

    def ensure_session(
        self,
        user_id: str = "employee",
        session_id: str = "default",
        employee_email: str = "",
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
                    state=self._default_initial_state(employee_email=employee_email),
                )
            )
        elif employee_email and not existing.state.get("employee_email"):
            self._update_session_state(
                session_id=session_id,
                user_id=user_id,
                state_delta={"employee_email": employee_email.strip().lower()},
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

        tool_calls_log: List[Dict[str, Any]] = []
        final_text_parts: List[str] = []
        rag_used_this_turn = False
        created_ticket_this_turn: Optional[Dict[str, Any]] = None
        last_error: Optional[Exception] = None

        for attempt in range(self.max_retries):
            tool_calls_log = []
            final_text_parts = []
            rag_used_this_turn = False
            created_ticket_this_turn = None
            try:
                events = self.runner.run(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=user_content,
                )

                for event in events:
                    # Capture tool invocations
                    for fc in event.get_function_calls():
                        tool_calls_log.append(
                            {
                                "name": fc.name,
                                "args": dict(fc.args) if fc.args else {},
                                "response": None,
                            }
                        )
                        if fc.name == "search_knowledge_base":
                            rag_used_this_turn = True

                    # Capture tool outputs
                    for fr in event.get_function_responses():
                        resp_dict = dict(fr.response) if fr.response else {}
                        # Attach response to the matching pending tool call entry
                        for entry in reversed(tool_calls_log):
                            if entry["name"] == fr.name and entry["response"] is None:
                                entry["response"] = resp_dict
                                break
                        if fr.name == "create_support_ticket" and resp_dict.get("status") == "created":
                            created_ticket_this_turn = resp_dict

                    # Capture final assistant text
                    if event.is_final_response() and event.content and event.content.parts:
                        for part in event.content.parts:
                            if getattr(part, "text", None):
                                final_text_parts.append(part.text)

                last_error = None
                break
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "SmartDeskAgent LLM turn attempt %d/%d failed: %s",
                    attempt + 1,
                    self.max_retries,
                    exc,
                )
                if attempt + 1 < self.max_retries and self.retry_base_delay > 0:
                    time.sleep(self.retry_base_delay * (2 ** attempt))

        if last_error is not None:
            latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
            state = self.get_session_state(session_id=session_id, user_id=user_id)
            log_turn_telemetry(
                session_id=session_id,
                model_name=self.model_name,
                tools_called=["llm_fallback"],
                confidence=None,
                escalation_needed=True,
                latency_ms=latency_ms,
            )
            return SmartDeskResponse(
                text=(
                    "I'm sorry — I ran into a temporary connectivity issue reaching the AI service "
                    "after multiple retry attempts. Please try your request again in a moment. "
                    "If this is urgent, you can contact the 24/7 IT Helpdesk at extension 4357 (HELP) "
                    "or check existing tickets in the **Ticket Management Dashboard** tab."
                ),
                session_id=session_id,
                tool_calls=tool_calls_log,
                escalation_needed=True,
                pending_ticket_draft=state.get("pending_ticket_draft"),
                employee_email=state.get("employee_email") or None,
                latency_ms=latency_ms,
                langsmith_traced=is_langsmith_enabled(),
            )

        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        state = self.get_session_state(session_id=session_id, user_id=user_id)

        sources: List[Dict[str, Any]] = []
        retrieved_context = ""
        confidence: Optional[float] = None
        escalation_needed = False

        if rag_used_this_turn and state.get("last_retrieval"):
            lr = state["last_retrieval"]
            sources = lr.get("sources", [])
            retrieved_context = lr.get("formatted_context", "")
            confidence = lr.get("confidence")
            escalation_needed = bool(lr.get("escalation_needed", False))

        final_text = "\n".join(final_text_parts).strip()
        if not final_text:
            final_text = (
                "I processed your request, but did not generate a text response. "
                "Please let me know how I can help you further."
            )

        log_turn_telemetry(
            session_id=session_id,
            model_name=self.model_name,
            tools_called=[tc["name"] for tc in tool_calls_log],
            confidence=confidence,
            escalation_needed=escalation_needed,
            latency_ms=latency_ms,
            ticket_created_id=(created_ticket_this_turn or {}).get("ticket_id"),
        )

        return SmartDeskResponse(
            text=final_text,
            session_id=session_id,
            tool_calls=tool_calls_log,
            sources=sources,
            retrieved_context=retrieved_context,
            confidence=confidence,
            escalation_needed=escalation_needed,
            pending_ticket_draft=state.get("pending_ticket_draft"),
            created_ticket=created_ticket_this_turn,
            employee_email=state.get("employee_email") or None,
            latency_ms=latency_ms,
            langsmith_traced=is_langsmith_enabled(),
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
    ) -> SmartDeskResponse:
        """
        Programmatic helper for interactive UI confirmation buttons (HITL).
        Sends explicit confirmation through the agent so the ticket is created
        and the conversation history stays fully synchronized.
        """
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
