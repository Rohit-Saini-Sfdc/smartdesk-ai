"""
End-to-End Integration, Offline Failover, and Observability Tests for SmartDesk AI.
Verifies:
  1. Offline Failover: HybridRetriever in BM25-only mode & TicketingService SQLite fallback.
  2. Observability Hooks: Structured JSON telemetry, LangSmith detection, GCP Cloud Trace readiness.
  3. Multi-Turn Cross-Flow Session Memory + Interactive HITL Confirm/Cancel Helpers.
"""

import os
import tempfile
from unittest.mock import patch
import pytest
from dotenv import load_dotenv

from src.agent import SmartDeskAgent
from src.observability import (
    configure_gcp_observability,
    get_observability_status,
    log_turn_telemetry,
)
from src.rag.hybrid_retriever import HybridRetriever
from src.ticketing.models import TicketCategory, TicketCreateRequest, TicketPriority
from src.ticketing.service import TicketingService

load_dotenv()

HAS_LIVE_OPENAI = bool(
    os.getenv("OPENAI_API_KEY") and not os.getenv("OPENAI_API_KEY", "").startswith("mock_")
)


@pytest.fixture
def isolated_ticketing():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    svc = TicketingService(
        github_token="",
        github_owner="",
        github_repo="",
        sqlite_db_path=temp_db,
    )
    yield svc
    if os.path.exists(temp_db):
        os.remove(temp_db)


def test_offline_rag_bm25_failover():
    """Verify HybridRetriever operates deterministically via BM25 when OpenAI key is unavailable."""
    offline_retriever = HybridRetriever(api_key="mock_offline_key")
    assert offline_retriever.has_real_embeddings is False
    assert offline_retriever.dense_weight == 0.0
    assert offline_retriever.sparse_weight == 1.0

    res = offline_retriever.retrieve("How do I reset my Okta password?", top_n=3)
    assert res.escalation_needed is False
    assert any(c.doc_id == "IT-01" for c in res.chunks)

    gap_res = offline_retriever.retrieve("My laptop screen is flickering constantly", top_n=3)
    assert gap_res.escalation_needed is True


def test_offline_ticketing_network_failover(isolated_ticketing):
    """Verify TicketingService fails over transparently to SQLite if GitHub times out."""
    svc = TicketingService(
        github_token="ghp_test_token",
        github_owner="org",
        github_repo="repo",
        sqlite_db_path=str(isolated_ticketing.sqlite.db_path),
    )
    svc._github_ready = True

    with patch.object(svc.github, "create_ticket", side_effect=TimeoutError("Network unreachable")):
        ticket = svc.create_ticket(
            TicketCreateRequest(
                employee_email="offline.tester@novatech.com",
                title="VPN Token Reset",
                description="Need Duo hardware token resynced.",
                category=TicketCategory.IT_SUPPORT.value,
                priority=TicketPriority.MEDIUM.value,
            )
        )
        assert ticket.backend == "sqlite"
        assert ticket.ticket_id.startswith("IT-")
        assert svc.get_ticket_by_id(ticket.ticket_id) is not None


def test_observability_status_and_structured_logging():
    """Verify GCP Cloud Trace readiness, LangSmith flags, and structured JSON turn logs."""
    status = get_observability_status()
    assert status["structured_json_logging"] is True
    assert "langsmith_enabled" in status
    assert "gcp_cloud_trace_enabled" in status

    gcp_cfg = configure_gcp_observability(service_name="smartdesk-test")
    assert gcp_cfg["service_name"] == "smartdesk-test"

    payload = log_turn_telemetry(
        session_id="sess_obs_1",
        model_name="openai/gpt-4o",
        tools_called=["search_knowledge_base"],
        confidence=0.98,
        escalation_needed=False,
        latency_ms=420.5,
    )
    assert payload["event"] == "smartdesk_agent_turn"
    assert payload["session_id"] == "sess_obs_1"
    assert payload["rag_confidence"] == 0.98


@pytest.mark.skipif(not HAS_LIVE_OPENAI, reason="Requires live OPENAI_API_KEY in .env")
def test_e2e_cross_flow_memory_and_ui_hitl_confirm(isolated_ticketing):
    """
    Full multi-turn cross-flow verification:
      Turn 1: Deliberate gap + email -> drafts ticket, does NOT submit yet.
      Turn 2: UI confirm_pending_ticket() -> submits real ticket in SQLite.
      Turn 3: Status lookup WITHOUT repeating email -> recalls session email and returns new ticket!
    """
    retriever = HybridRetriever()
    agent = SmartDeskAgent(retriever=retriever, ticketing=isolated_ticketing)
    sid = agent.create_session()

    # Turn 1: Trigger gap + provide email
    r1 = agent.chat(
        message=(
            "How do I reserve an EV charging parking spot in the office basement? "
            "Please draft a ticket for me — my email is priya.patel@novatech.com."
        ),
        session_id=sid,
    )
    assert r1.created_ticket is None
    assert len(isolated_ticketing.get_tickets_by_email("priya.patel@novatech.com")) == 0

    # Turn 2: Interactive UI confirmation helper submits the ticket
    r2 = agent.confirm_pending_ticket(session_id=sid)
    assert r2.created_ticket is not None
    created_id = r2.created_ticket["ticket_id"]
    assert created_id in r2.text

    # Turn 3: Check ticket status WITHOUT repeating email (proves cross-flow session memory)
    r3 = agent.chat(
        message="Great, thanks! Can you check the current status of my tickets now?",
        session_id=sid,
    )
    assert "check_ticket_status" in [tc["name"] for tc in r3.tool_calls]
    assert created_id in r3.text
    assert r3.employee_email == "priya.patel@novatech.com"


def test_incremental_policy_upsert_and_live_hot_reload():
    """
    Verify live incremental re-chunking & re-indexing on an isolated temporary KB:
      1. Seed 1 policy in a temp kb_entries.json & build initial index.
      2. Update policy rule (18 days -> 25 days) via upsert_document().
      3. Call retriever.reload_indexes() and verify updated content is retrieved immediately.
    """
    import json
    import shutil
    from pathlib import Path

    temp_dir = Path(tempfile.mkdtemp(prefix="smartdesk_reindex_"))
    try:
        kb_file = temp_dir / "kb_entries.json"
        chroma_dir = temp_dir / "chroma_db"
        initial_entries = [
            {
                "id": "HR-01",
                "domain": "HR Policies",
                "category": "Leave",
                "title": "Annual Paid Time Off (PTO) Policy",
                "keywords": ["pto", "annual leave", "vacation"],
                "content": "Employees receive 18 days of annual PTO per calendar year.",
                "sample_questions": ["How many days of annual PTO do employees get?"],
            }
        ]
        kb_file.write_text(json.dumps(initial_entries, indent=2), encoding="utf-8")

        retriever = HybridRetriever(
            chroma_dir=str(chroma_dir),
            kb_path=str(kb_file),
            api_key="mock_offline_key",
        )
        res_before = retriever.retrieve("How many days of annual PTO do employees get?")
        assert "18 days" in res_before.formatted_context

        # Perform incremental single-doc re-chunk & re-index
        updated_entry = {
            **initial_entries[0],
            "content": "Effective immediately, employees receive 25 days of annual PTO per calendar year.",
        }
        stats = retriever.indexer.upsert_document(updated_entry)
        assert stats["action"] == "updated"
        assert stats["doc_id"] == "HR-01"
        assert stats["chunks_reindexed"] == 2

        # Hot-reload retriever in-place and confirm immediate live reflection
        reload_stats = retriever.reload_indexes()
        assert reload_stats["total_documents"] == 1
        res_after = retriever.retrieve("How many days of annual PTO do employees get?")
        assert "25 days" in res_after.formatted_context
        assert "18 days" not in res_after.formatted_context
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_feedback_loop_storage_triage_and_eval_export():
    """Verify 👍 / 👎 persistence, CSAT metrics, admin triage, CSV report, and regression eval JSON export."""
    import json
    from src.feedback import FeedbackStore

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name

    try:
        store = FeedbackStore(db_path=temp_db)

        # Submit 1 positive and 1 negative feedback with debugging context
        id_up = store.submit_feedback(
            session_id="sess_fb_1",
            rating="up",
            user_query="How do I connect to the VPN?",
            assistant_response="Use GlobalProtect at vpn.novatech.com.",
            model_name="openai/gpt-4o",
            employee_email="jane.doe@novatech.com",
            rag_confidence=0.867,
            cited_sources=["IT-02"],
            tools_called=["search_knowledge_base"],
        )
        id_down = store.submit_feedback(
            session_id="sess_fb_1",
            rating="down",
            user_query="What is the international travel per diem?",
            assistant_response="Meal cap is $85/day.",
            model_name="gemini/gemini-2.5-flash",
            employee_email="alex.smith@novatech.com",
            issue_category="Missing Context / Retrieval Miss",
            comment="Did not mention international currency conversion rules.",
            rag_confidence=0.62,
            cited_sources=["HR-07"],
            tools_called=["search_knowledge_base"],
        )

        summary = store.get_summary_metrics()
        assert summary["total"] == 2
        assert summary["thumbs_up"] == 1
        assert summary["thumbs_down"] == 1
        assert summary["csat_pct"] == 50.0
        assert summary["open_investigations"] == 1

        # Triage thumbs-down item to Resolved
        assert store.update_status(id_down, "Reviewed") is True
        assert store.update_status(id_down, "Resolved") is True
        assert store.get_summary_metrics()["open_investigations"] == 0

        # Verify CSV export & Regression Eval JSON export
        csv_text = store.export_csv()
        assert "international travel per diem" in csv_text
        assert "gemini/gemini-2.5-flash" in csv_text

        eval_payload = json.loads(store.export_regression_eval_json())
        assert eval_payload["total_regression_candidates"] == 1
        assert eval_payload["cases"][0]["issue_category"] == "Missing Context / Retrieval Miss"
        assert eval_payload["cases"][0]["query"] == "What is the international travel per diem?"
        assert id_up != id_down
    finally:
        if os.path.exists(temp_db):
            os.remove(temp_db)
