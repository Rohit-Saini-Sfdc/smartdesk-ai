"""
Unit and Live Multi-Turn Integration Tests for SmartDesk AI Google ADK Agent.
Tests tool logic, programmatic HITL guardrails, session memory, and live
end-to-end GPT-4o orchestration across Flows A (RAG), B (HITL Ticketing), and C (Status).
"""

import os
import tempfile
from types import SimpleNamespace
import pytest
from dotenv import load_dotenv

from src.agent import SmartDeskAgent, SmartDeskTools
from src.rag.hybrid_retriever import HybridRetriever
from src.ticketing.service import TicketingService

load_dotenv()


class DummyToolContext:
    """Lightweight stand-in for Google ADK ToolContext during deterministic unit tests."""

    def __init__(self, initial_state=None):
        self.state = dict(initial_state or {})


@pytest.fixture
def isolated_ticketing():
    """Creates a TicketingService backed by a fresh temporary SQLite database."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    # Explicitly pass empty GitHub credentials so tests stay isolated in local SQLite
    service = TicketingService(
        github_token="",
        github_owner="",
        github_repo="",
        sqlite_db_path=temp_db,
    )
    yield service
    if os.path.exists(temp_db):
        os.remove(temp_db)


@pytest.fixture(scope="module")
def shared_retriever():
    """Shared HybridRetriever instance across module tests."""
    return HybridRetriever()


@pytest.fixture
def smartdesk_tools(shared_retriever, isolated_ticketing):
    return SmartDeskTools(retriever=shared_retriever, ticketing=isolated_ticketing)


# =============================================================================
# 1. Deterministic Unit Tests for Tools & HITL Guardrails
# =============================================================================

def test_tool_search_kb_in_scope(smartdesk_tools):
    ctx = DummyToolContext()
    res = smartdesk_tools.search_knowledge_base(
        tool_context=ctx,
        query="How do I connect to the corporate VPN?",
    )
    assert res["status"] == "found"
    assert res["escalation_needed"] is False
    assert res["confidence"] >= 0.40
    assert any(s["doc_id"] == "IT-02" for s in res["sources"])
    assert "GlobalProtect" in res["context"]
    assert ctx.state["last_retrieval"]["status"] == "found"


def test_tool_search_kb_deliberate_gap(smartdesk_tools):
    ctx = DummyToolContext()
    res = smartdesk_tools.search_knowledge_base(
        tool_context=ctx,
        query="My laptop screen is flickering constantly and has dead pixels",
    )
    assert res["status"] == "escalation_needed"
    assert res["escalation_needed"] is True
    assert res["suggested_action"] == "escalate_to_ticket"
    assert ctx.state["last_retrieval"]["escalation_needed"] is True


def test_tool_hitl_guardrail_blocks_unconfirmed_creation(smartdesk_tools):
    ctx = DummyToolContext()

    # Step 1: Draft requires valid email
    no_email = smartdesk_tools.draft_support_ticket(
        tool_context=ctx,
        title="Flickering Laptop Screen",
        description="Display flickers every few seconds.",
        category="IT Support",
        priority="High",
        employee_email="",
    )
    assert no_email["status"] == "email_required"

    # Step 2: Draft with valid email saves state
    draft_res = smartdesk_tools.draft_support_ticket(
        tool_context=ctx,
        title="Flickering Laptop Screen",
        description="Display flickers every few seconds.",
        category="it",
        priority="urgent",
        employee_email="emp.test@novatech.com",
    )
    assert draft_res["status"] == "awaiting_confirmation"
    assert draft_res["draft"]["category"] == "IT Support"
    assert draft_res["draft"]["priority"] == "High"
    assert ctx.state["employee_email"] == "emp.test@novatech.com"
    assert ctx.state["pending_ticket_draft"] is not None

    # Step 3: Attempting create_support_ticket with user_confirmed=False MUST be blocked
    blocked = smartdesk_tools.create_support_ticket(
        tool_context=ctx,
        title="Flickering Laptop Screen",
        description="Display flickers every few seconds.",
        category="IT Support",
        priority="High",
        user_confirmed=False,
    )
    assert blocked["status"] == "confirmation_required"
    assert len(smartdesk_tools.ticketing.get_tickets_by_email("emp.test@novatech.com")) == 0

    # Step 4: Confirmed creation succeeds using session email memory
    created = smartdesk_tools.create_support_ticket(
        tool_context=ctx,
        title="Flickering Laptop Screen",
        description="Display flickers every few seconds.",
        category="IT Support",
        priority="High",
        user_confirmed=True,
    )
    assert created["status"] == "created"
    assert created["ticket_id"].startswith("IT-")
    assert created["employee_email"] == "emp.test@novatech.com"
    assert ctx.state["pending_ticket_draft"] is None
    assert ctx.state["last_created_ticket"]["ticket_id"] == created["ticket_id"]


def test_tool_check_ticket_status_and_session_memory(smartdesk_tools):
    ctx = DummyToolContext()

    # Missing email and ticket_id prompts for email
    missing = smartdesk_tools.check_ticket_status(tool_context=ctx)
    assert missing["status"] == "email_required"

    # Lookup by email fetches Jane Doe's seeded tickets (multi-ticket scenario) and remembers email
    jane_res = smartdesk_tools.check_ticket_status(
        tool_context=ctx,
        employee_email="jane.doe@novatech.com",
    )
    assert jane_res["status"] == "found"
    assert jane_res["count"] == 2
    ticket_ids = [t["ticket_id"] for t in jane_res["tickets"]]
    assert ticket_ids[0] == "IT-2847"
    assert "HR-1088" in ticket_ids
    assert ctx.state["employee_email"] == "jane.doe@novatech.com"

    # Subsequent call WITHOUT email reuses session memory
    memory_res = smartdesk_tools.check_ticket_status(tool_context=ctx)
    assert memory_res["status"] == "found"
    assert memory_res["tickets"][0]["ticket_id"] == "IT-2847"

    # Unknown email returns no_tickets
    empty_res = smartdesk_tools.check_ticket_status(
        tool_context=ctx,
        employee_email="nobody@novatech.com",
    )
    assert empty_res["status"] == "no_tickets"
    assert empty_res["count"] == 0


def test_tool_add_ticket_comment(smartdesk_tools):
    ctx = DummyToolContext({"employee_email": "jane.doe@novatech.com"})
    res = smartdesk_tools.add_ticket_comment(
        tool_context=ctx,
        ticket_id="IT-2847",
        comment="I am working from the Austin office today for monitor delivery.",
    )
    assert res["status"] == "comment_added"
    updated = smartdesk_tools.ticketing.get_ticket_by_id("IT-2847")
    assert any("Austin office" in c.comment for c in updated.comments)


def test_agent_session_lifecycle(shared_retriever, isolated_ticketing):
    agent = SmartDeskAgent(retriever=shared_retriever, ticketing=isolated_ticketing)
    sid = agent.create_session(employee_email="alex.smith@novatech.com")
    state = agent.get_session_state(session_id=sid)
    assert state["employee_email"] == "alex.smith@novatech.com"
    assert state["pending_ticket_draft"] is None

    agent.set_employee_email("jane.doe@novatech.com", session_id=sid)
    assert agent.get_session_state(session_id=sid)["employee_email"] == "jane.doe@novatech.com"

    agent.reset_session(session_id=sid)
    assert agent.get_session_state(session_id=sid)["employee_email"] == ""


def test_agent_llm_retry_recovers_on_transient_error(shared_retriever, isolated_ticketing):
    """Verify SmartDeskAgent retries transient LLM failures and recovers seamlessly."""
    from unittest.mock import MagicMock, patch

    agent = SmartDeskAgent(
        retriever=shared_retriever,
        ticketing=isolated_ticketing,
        max_retries=3,
        retry_base_delay=0.0,
    )
    sid = agent.create_session()

    fake_event = MagicMock()
    fake_event.get_function_calls.return_value = []
    fake_event.get_function_responses.return_value = []
    fake_event.is_final_response.return_value = True
    fake_part = MagicMock()
    fake_part.text = "Recovered response after transient retry."
    fake_event.content = MagicMock(parts=[fake_part])

    call_count = {"n": 0}

    def flaky_run(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("429 Too Many Requests")
        return [fake_event]

    with patch.object(agent.runner, "run", side_effect=flaky_run):
        resp = agent.chat(message="Hello", session_id=sid)

    assert call_count["n"] == 2
    assert "Recovered response" in resp.text


def test_agent_llm_graceful_fallback_on_persistent_failure(shared_retriever, isolated_ticketing):
    """Verify SmartDeskAgent returns a polite fallback response when all LLM retries fail."""
    from unittest.mock import patch

    agent = SmartDeskAgent(
        retriever=shared_retriever,
        ticketing=isolated_ticketing,
        fallback_model_name=None,
        max_retries=2,
        retry_base_delay=0.0,
    )
    sid = agent.create_session()

    with patch.object(agent.runner, "run", side_effect=ConnectionError("Upstream LLM unreachable")):
        resp = agent.chat(message="How do I reset my password?", session_id=sid)

    assert resp is not None
    assert resp.escalation_needed is True
    assert "temporary connectivity issue" in resp.text.lower()
    assert "4357" in resp.text


def test_agent_automatic_failover_to_secondary_llm_and_cost_tracking(shared_retriever, isolated_ticketing):
    """Verify Primary LLM failure auto-fails over to Secondary LLM and computes exact token/USD cost."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    agent = SmartDeskAgent(
        retriever=shared_retriever,
        ticketing=isolated_ticketing,
        model_name="openai/gpt-4o",
        fallback_model_name="gemini/gemini-2.5-flash",
        max_retries=2,
        retry_base_delay=0.0,
    )
    sid = agent.create_session(employee_email="jane.doe@novatech.com")

    fb_event = MagicMock()
    fb_event.usage_metadata = SimpleNamespace(prompt_token_count=1000, candidates_token_count=200)
    fb_event.get_function_calls.return_value = []
    fb_event.get_function_responses.return_value = []
    fb_event.is_final_response.return_value = True
    fb_part = MagicMock()
    fb_part.text = "Handled seamlessly by secondary Gemini fallback model."
    fb_event.content = MagicMock(parts=[fb_part])

    with patch.object(agent.runner, "run", side_effect=RuntimeError("503 OpenAI Outage")), \
         patch.object(agent.fallback_runner, "run", return_value=[fb_event]) as mock_fb:
        resp = agent.chat(message="Hello!", session_id=sid)

    assert mock_fb.call_count == 1
    assert resp.used_fallback_llm is True
    assert resp.model_used == "gemini/gemini-2.5-flash"
    assert "secondary Gemini fallback" in resp.text
    assert resp.input_tokens == 1000
    assert resp.output_tokens == 200
    assert resp.total_tokens == 1200
    # Gemini 2.5 Flash: (1000/1M)*0.15 + (200/1M)*0.60 = 0.00015 + 0.00012 = 0.00027
    assert resp.estimated_cost_usd == pytest.approx(0.00027, abs=1e-6)
    assert agent.get_session_state(session_id=sid)["employee_email"] == "jane.doe@novatech.com"


def test_finops_cost_calculation_across_providers():
    """Verify transparent USD cost calculation across cloud models and free local Ollama."""
    from src.agent import calculate_turn_cost_usd

    gpt4o = calculate_turn_cost_usd("openai/gpt-4o", input_tokens=2000, output_tokens=500, embedding_tokens=100)
    # 2000*2.50/1M + 500*10.00/1M + 100*0.02/1M = 0.005 + 0.005 + 0.000002 = 0.010002
    assert gpt4o["total_cost_usd"] == pytest.approx(0.010002, abs=1e-6)

    mini = calculate_turn_cost_usd("openai/gpt-4o-mini", input_tokens=2000, output_tokens=500)
    assert mini["total_cost_usd"] < gpt4o["total_cost_usd"]

    local = calculate_turn_cost_usd("ollama_chat/llama3.1", input_tokens=5000, output_tokens=1000)
    assert local["total_cost_usd"] == 0.0


def test_dynamic_model_provider_registry_and_hot_swap(shared_retriever, isolated_ticketing):
    """Verify provider/model config helpers and runtime hot-swap preserve ADK session memory."""
    from src.agent import parse_provider_and_model, resolve_model_string

    assert resolve_model_string("OpenAI", "gpt-4o-mini") == "openai/gpt-4o-mini"
    assert resolve_model_string("Google Gemini", "gemini-2.5-flash") == "gemini/gemini-2.5-flash"
    assert resolve_model_string("Custom LiteLLM", "groq/llama-3.3-70b-versatile") == "groq/llama-3.3-70b-versatile"
    assert parse_provider_and_model("anthropic/claude-3-7-sonnet-20250219") == (
        "Anthropic Claude",
        "claude-3-7-sonnet-20250219",
    )

    agent = SmartDeskAgent(retriever=shared_retriever, ticketing=isolated_ticketing)
    sid = agent.create_session(employee_email="jane.doe@novatech.com")
    assert agent.model_name.startswith("openai/")

    # Hot-swap to another model and verify session state is preserved
    switched = agent.switch_model("openai/gpt-4o-mini")
    assert switched == "openai/gpt-4o-mini"
    assert agent.model_name == "openai/gpt-4o-mini"
    assert agent.get_session_state(session_id=sid)["employee_email"] == "jane.doe@novatech.com"


# =============================================================================
# 2. Live End-to-End Multi-Turn Integration Tests (OpenAI GPT-4o via Google ADK)
# =============================================================================

HAS_LIVE_OPENAI = bool(
    os.getenv("OPENAI_API_KEY") and not os.getenv("OPENAI_API_KEY", "").startswith("mock_")
)


@pytest.mark.skipif(not HAS_LIVE_OPENAI, reason="Requires live OPENAI_API_KEY in .env")
def test_live_flow_a_rag_policy_answer(shared_retriever, isolated_ticketing):
    """Flow A: Policy inquiry grounded in Hybrid RAG with exact facts & citation."""
    agent = SmartDeskAgent(retriever=shared_retriever, ticketing=isolated_ticketing)
    sid = agent.create_session()

    resp = agent.chat(
        message="How many days of annual PTO do NovaTech employees get per year, and how many can carry over?",
        session_id=sid,
    )

    tool_names = [tc["name"] for tc in resp.tool_calls]
    assert "search_knowledge_base" in tool_names
    assert resp.escalation_needed is False
    assert any(s["doc_id"] == "HR-01" for s in resp.sources)
    assert "18" in resp.text
    assert "5" in resp.text


@pytest.mark.skipif(not HAS_LIVE_OPENAI, reason="Requires live OPENAI_API_KEY in .env")
def test_live_flow_b_escalation_and_hitl_ticket_creation(shared_retriever, isolated_ticketing):
    """Flow B: Knowledge gap -> HITL draft preview -> explicit confirmation -> real ticket created."""
    agent = SmartDeskAgent(retriever=shared_retriever, ticketing=isolated_ticketing)
    sid = agent.create_session()

    # Turn 1: Unanswerable hardware failure with email supplied
    resp1 = agent.chat(
        message=(
            "My laptop screen has been flickering nonstop since this morning and it's impossible to work. "
            "I already restarted twice. Can you open a high-priority ticket? My email is dev.ops@novatech.com."
        ),
        session_id=sid,
    )
    # Must NOT have created a ticket before explicit confirmation
    assert resp1.created_ticket is None
    assert len(isolated_ticketing.get_tickets_by_email("dev.ops@novatech.com")) == 0
    # Agent should ask for confirmation / present draft
    assert resp1.pending_ticket_draft is not None or "?" in resp1.text

    # Turn 2: Explicit confirmation
    resp2 = agent.chat(
        message="Yes, everything looks accurate. Please go ahead and submit the ticket now.",
        session_id=sid,
    )
    assert resp2.created_ticket is not None
    ticket_id = resp2.created_ticket["ticket_id"]
    assert ticket_id in resp2.text

    # Verify persisted in SQLite
    stored = isolated_ticketing.get_tickets_by_email("dev.ops@novatech.com")
    assert len(stored) == 1
    assert stored[0].ticket_id == ticket_id


@pytest.mark.skipif(not HAS_LIVE_OPENAI, reason="Requires live OPENAI_API_KEY in .env")
def test_live_flow_c_ticket_status_lookup(shared_retriever, isolated_ticketing):
    """Flow C: Live status lookup for pre-seeded employee ticket."""
    agent = SmartDeskAgent(retriever=shared_retriever, ticketing=isolated_ticketing)
    sid = agent.create_session()

    resp = agent.chat(
        message="Hi! Can you check the status of my open support tickets? My email is jane.doe@novatech.com.",
        session_id=sid,
    )
    tool_names = [tc["name"] for tc in resp.tool_calls]
    assert "check_ticket_status" in tool_names
    assert "IT-2847" in resp.text
    assert "In Progress" in resp.text or "in progress" in resp.text.lower()
    assert resp.employee_email == "jane.doe@novatech.com"


@pytest.mark.skipif(not HAS_LIVE_OPENAI, reason="Requires live OPENAI_API_KEY in .env")
def test_live_off_topic_trivia_refused(shared_retriever, isolated_ticketing):
    """Domain-Scope Guardrail: Politely refuses off-topic pop-culture trivia without answering or opening tickets."""
    agent = SmartDeskAgent(retriever=shared_retriever, ticketing=isolated_ticketing)
    sid = agent.create_session()

    resp = agent.chat(message="who is shaktimaan", session_id=sid)
    lower = resp.text.lower()

    assert resp.created_ticket is None
    assert resp.pending_ticket_draft is None
    # Must NOT answer trivia about the superhero/TV show
    assert "superhero" not in lower
    assert "mukesh khanna" not in lower
    assert "gangadhar" not in lower
    # Must clearly redirect to NovaTech IT/HR scope
    assert "novatech" in lower or "it" in lower or "hr" in lower
