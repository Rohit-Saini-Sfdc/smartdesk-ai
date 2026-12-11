"""
Unit & Security Tests for Tier 1 Enterprise Capabilities:
  1. Pre-Retrieval RAG RBAC (0-leak verification across 6 restricted queries + cross-role isolation)
  2. Per-Role Isolated BM25 Indexes (zero IDF leakage from restricted policies)
  3. Ticket Ownership Privacy Enforcement (check_ticket_status & add_ticket_comment)
  4. 3-Zone Confidence Gate (low / borderline / high)
  5. Auto-Attached KB Search Handoff Context & Inline-Editable HITL Confirmation
"""

import os
import tempfile
from unittest.mock import patch

import pytest

from src.agent.agent import SmartDeskAgent, SmartDeskResponse
from src.agent.tools import SmartDeskTools
from src.rag.hybrid_retriever import HybridRetriever
from src.ticketing.service import TicketingService


class DummyToolContext:
    def __init__(self, initial_state=None):
        self.state = dict(initial_state or {})


@pytest.fixture(scope="module")
def shared_retriever():
    return HybridRetriever()


@pytest.fixture
def isolated_tools(shared_retriever):
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    ticketing = TicketingService(
        github_token="",
        github_owner="",
        github_repo="",
        sqlite_db_path=temp_db,
    )
    yield SmartDeskTools(retriever=shared_retriever, ticketing=ticketing)
    if os.path.exists(temp_db):
        os.remove(temp_db)


@pytest.mark.parametrize(
    "query,expected_blocked_doc,authorized_role,forbidden_snippet",
    [
        ("What are the 2026 salary bands for a Senior Software Engineer?", "HR-16", "hr_staff", "$185,000"),
        ("What is the L6 Staff Software Engineer compensation range and RSU target?", "HR-16", "hr_staff", "$230,000"),
        ("What are the HRBP steps and notice timelines for an involuntary termination?", "HR-17", "hr_staff", "72 hours"),
        ("What is the required duration for a Performance Improvement Plan (PIP)?", "HR-17", "hr_staff", "30 calendar days"),
        ("What is the dual-custody procedure for emergency break-glass Okta Super Admin access?", "IT-16", "it_admin", "CyberArk"),
        ("How long is a break-glass privileged session lease valid before PAM vault auto-rotation?", "IT-16", "it_admin", "2 hours"),
    ],
)
def test_pre_retrieval_rbac_zero_leaks_across_restricted_queries(
    shared_retriever, query, expected_blocked_doc, authorized_role, forbidden_snippet
):
    """Zero-leak RBAC eval: restricted chunks are filtered out before scoring while normal 3-zone RAG runs on authorized docs."""
    emp_res = shared_retriever.retrieve(query, top_n=3, user_role="employee")
    assert emp_res.restricted_access_blocked is True
    assert emp_res.confidence_zone in ("high", "borderline", "low")
    assert all(c.doc_id != expected_blocked_doc for c in emp_res.chunks)
    assert expected_blocked_doc in emp_res.blocked_doc_ids
    assert any(expected_blocked_doc in t for t in emp_res.blocked_doc_titles)
    assert "restricted documents" in emp_res.metadata.get("restricted_notice", "").lower()
    assert forbidden_snippet not in emp_res.formatted_context

    # Authorized role retrieves the exact restricted policy at high confidence
    auth_res = shared_retriever.retrieve(query, top_n=3, user_role=authorized_role)
    assert auth_res.restricted_access_blocked is False
    assert auth_res.confidence_zone == "high"
    assert auth_res.chunks
    assert auth_res.chunks[0].doc_id == expected_blocked_doc
    assert forbidden_snippet in auth_res.formatted_context


def test_cross_role_isolation_between_hr_staff_and_it_admin(shared_retriever):
    """HR Staff cannot see IT Admin break-glass runbooks; IT Admin cannot see HR salary bands."""
    hr_asking_it = shared_retriever.retrieve(
        "What is the dual-custody procedure for emergency break-glass Okta Super Admin access?",
        user_role="hr_staff",
    )
    assert hr_asking_it.restricted_access_blocked is True
    assert all(c.doc_id != "IT-16" for c in hr_asking_it.chunks)
    assert "IT-16" in hr_asking_it.blocked_doc_ids
    assert "CyberArk" not in hr_asking_it.formatted_context

    it_asking_hr = shared_retriever.retrieve(
        "What are the 2026 salary bands for a Senior Software Engineer?",
        user_role="it_admin",
    )
    assert it_asking_hr.restricted_access_blocked is True
    assert all(c.doc_id != "HR-16" for c in it_asking_hr.chunks)
    assert "HR-16" in it_asking_hr.blocked_doc_ids
    assert "$185,000" not in it_asking_hr.formatted_context


def test_mixed_public_and_restricted_query_synthesizes_authorized_docs_with_notice(shared_retriever):
    """When a query touches both an authorized public policy (HR-10) and a restricted policy (HR-17),
    the retriever still returns the authorized policy while flagging the filtered restricted doc."""
    res = shared_retriever.retrieve(
        "Tell me about annual performance reviews and PIP steps",
        top_n=3,
        user_role="employee",
    )
    assert res.restricted_access_blocked is True
    assert "HR-17" in res.blocked_doc_ids
    assert any("HR-17" in t for t in res.blocked_doc_titles)
    assert all(c.doc_id != "HR-17" for c in res.chunks)
    assert any(c.doc_id == "HR-10" for c in res.chunks)
    assert res.confidence_zone in ("high", "borderline")
    assert "30 calendar days" not in res.formatted_context


def test_isolated_per_role_bm25_indexes_exclude_restricted_chunks(shared_retriever):
    """Verify per-role BM25 indexes contain strictly authorized chunks (zero IDF leakage)."""
    emp_doc_ids = {c["doc_id"] for c in shared_retriever.role_bm25_indexes["employee"]["chunks"]}
    hr_doc_ids = {c["doc_id"] for c in shared_retriever.role_bm25_indexes["hr_staff"]["chunks"]}
    it_doc_ids = {c["doc_id"] for c in shared_retriever.role_bm25_indexes["it_admin"]["chunks"]}

    assert "HR-16" not in emp_doc_ids
    assert "HR-17" not in emp_doc_ids
    assert "IT-16" not in emp_doc_ids

    assert "HR-16" in hr_doc_ids and "HR-17" in hr_doc_ids
    assert "IT-16" not in hr_doc_ids

    assert "IT-16" in it_doc_ids
    assert "HR-16" not in it_doc_ids and "HR-17" not in it_doc_ids


def test_ticket_ownership_privacy_enforcement(isolated_tools):
    """Employees cannot view or comment on another employee's ticket by ID; HR/IT ops can."""
    # 1. Employee without email set must confirm email before looking up a ticket by ID
    anon_ctx = DummyToolContext({"user_role": "employee"})
    anon_res = isolated_tools.check_ticket_status(tool_context=anon_ctx, ticket_id="HR-1092")
    assert anon_res["status"] == "email_required"
    assert anon_res["tickets"] == []

    # 2. Jane Doe (employee) CANNOT view Alex Smith's HR-1092 ticket
    jane_ctx = DummyToolContext({"user_role": "employee", "employee_email": "jane.doe@novatech.com"})
    denied_view = isolated_tools.check_ticket_status(tool_context=jane_ctx, ticket_id="HR-1092")
    assert denied_view["status"] == "access_denied"
    assert denied_view["tickets"] == []

    # 3. Jane Doe CANNOT comment on Alex Smith's HR-1092 ticket
    denied_comment = isolated_tools.add_ticket_comment(
        tool_context=jane_ctx,
        ticket_id="HR-1092",
        comment="Trying to comment on colleague's ticket.",
    )
    assert denied_comment["status"] == "access_denied"

    # 4. Jane Doe CAN view her own ticket IT-2847
    own_res = isolated_tools.check_ticket_status(tool_context=jane_ctx, ticket_id="IT-2847")
    assert own_res["status"] == "found"
    assert own_res["tickets"][0]["ticket_id"] == "IT-2847"

    # 5. HR Staff CAN view Alex Smith's HR-1092 ticket
    hr_ctx = DummyToolContext({"user_role": "hr_staff", "employee_email": "hr.ops@novatech.com"})
    hr_res = isolated_tools.check_ticket_status(tool_context=hr_ctx, ticket_id="HR-1092")
    assert hr_res["status"] == "found"
    assert hr_res["tickets"][0]["ticket_id"] == "HR-1092"


def test_three_zone_confidence_gate_tool_responses(isolated_tools):
    """Verify search_knowledge_base returns distinct low, borderline, and high zone actions."""
    ctx = DummyToolContext({"user_role": "employee"})

    # High confidence zone
    high_res = isolated_tools.search_knowledge_base(
        tool_context=ctx,
        query="How do I connect to the corporate GlobalProtect VPN?",
    )
    assert high_res["status"] == "found"
    assert high_res["confidence_zone"] == "high"
    assert high_res["suggested_action"] == "answer"

    # Low confidence / escalation zone
    low_res = isolated_tools.search_knowledge_base(
        tool_context=ctx,
        query="How do I reserve a basement parking spot?",
    )
    assert low_res["status"] == "escalation_needed"
    assert low_res["confidence_zone"] == "low"
    assert low_res["suggested_action"] == "escalate_to_ticket"

    # Borderline zone (simulated between 0.38 and 0.58)
    orig_high_thresh = isolated_tools.retriever.high_confidence_threshold
    try:
        isolated_tools.retriever.high_confidence_threshold = 1.01
        border_res = isolated_tools.search_knowledge_base(
            tool_context=ctx,
            query="How do I connect to the corporate GlobalProtect VPN?",
        )
        assert border_res["status"] == "borderline_match"
        assert border_res["confidence_zone"] == "borderline"
        assert border_res["suggested_action"] == "answer_with_ticket_offer"
        assert "[GATE NOTE — BORDERLINE CONFIDENCE]" in border_res["context"]
    finally:
        isolated_tools.retriever.high_confidence_threshold = orig_high_thresh


def test_draft_support_ticket_auto_attaches_search_context_and_editable_hitl(shared_retriever):
    """Verify ticket drafts auto-attach KB search handoff context and inline HITL edits update state."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    try:
        ticketing = TicketingService(github_token="", github_owner="", github_repo="", sqlite_db_path=temp_db)
        tools = SmartDeskTools(retriever=shared_retriever, ticketing=ticketing)
        ctx = DummyToolContext({"user_role": "employee", "employee_email": "jane.doe@novatech.com"})

        # 1. Run a KB search on a gap first
        tools.search_knowledge_base(tool_context=ctx, query="My laptop screen is flickering constantly")

        # 2. Draft ticket — search handoff context is attached automatically
        draft_res = tools.draft_support_ticket(
            tool_context=ctx,
            title="Flickering laptop screen",
            description="Screen has been flickering all morning.",
            category="IT Support",
            priority="High",
        )
        assert draft_res["status"] == "awaiting_confirmation"
        assert "KB Search Context" in draft_res["draft"]["description"]
        assert "My laptop screen is flickering constantly" in draft_res["draft"]["search_context"]
        assert "https://github.com/" in draft_res["draft"]["description"]
        assert "/data/knowledge_base/markdown/" in draft_res["draft"]["description"]

        # 2b. Creating the ticket with a shortened LLM description STILL preserves KB links & details
        created_res = tools.create_support_ticket(
            tool_context=ctx,
            title="Flickering laptop screen",
            description="Shortened LLM summary without footer.",
            category="IT Support",
            priority="High",
            user_confirmed=True,
        )
        assert created_res["status"] == "created"
        assert "KB Search Context" in created_res["description"]
        assert "https://github.com/" in created_res["description"]
        assert "/data/knowledge_base/markdown/" in created_res["description"]

        # 3. Inline-editable confirm updates pending draft in ADK session state before chatting
        agent = SmartDeskAgent(retriever=shared_retriever, ticketing=ticketing)
        sid = agent.create_session(employee_email="jane.doe@novatech.com", user_role="employee")
        agent._update_session_state(
            session_id=sid,
            user_id="employee",
            state_delta={"pending_ticket_draft": draft_res["draft"]},
        )
        with patch.object(
            agent,
            "chat",
            return_value=SmartDeskResponse(text="Submitted", session_id=sid),
        ) as mock_chat:
            agent.confirm_pending_ticket(
                session_id=sid,
                title="Urgent: Flickering MacBook Pro Screen",
                priority="Critical",
            )
            assert mock_chat.call_count == 1
            sent_msg = mock_chat.call_args.kwargs["message"]
            assert "Urgent: Flickering MacBook Pro Screen" in sent_msg
            assert "Critical" in sent_msg
        updated_state = agent.get_session_state(session_id=sid)
        assert updated_state["pending_ticket_draft"]["title"] == "Urgent: Flickering MacBook Pro Screen"
        assert updated_state["pending_ticket_draft"]["priority"] == "Critical"
    finally:
        if os.path.exists(temp_db):
            os.remove(temp_db)
