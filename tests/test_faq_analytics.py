"""
Unit Tests for Dynamic Trending FAQs Analytics Store (src/faq_analytics.py).
Verifies doc_id grouping, per-session deduplication, rolling 30-day window decay,
ranking order, summary KPIs, and CSV export.
"""

import os
import tempfile
from datetime import datetime, timedelta, timezone

from src.faq_analytics import FAQAnalyticsStore


def test_faq_per_session_deduplication_and_multi_session_ranking():
    """Verify same session asking twice counts once, while distinct sessions increment & rank."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    try:
        store = FAQAnalyticsStore(db_path=temp_db)

        # Session 1 asks about VPN twice (phrased differently, both resolve to IT-02)
        assert store.record_policy_hit(
            session_id="sess_1",
            doc_id="IT-02",
            domain="IT Support",
            title="Corporate VPN Configuration with GlobalProtect",
            canonical_question="How do I connect to the VPN?",
        ) is True
        assert store.record_policy_hit(
            session_id="sess_1",
            doc_id="IT-02",
            domain="IT Support",
            title="Corporate VPN Configuration with GlobalProtect",
            canonical_question="How do I connect to the VPN?",
        ) is False  # Deduplicated!

        # Sessions 2 & 3 also ask about VPN -> IT-02 reaches 3 hits
        assert store.record_policy_hit(
            session_id="sess_2",
            doc_id="IT-02",
            domain="IT Support",
            title="Corporate VPN Configuration with GlobalProtect",
            canonical_question="How do I connect to the VPN?",
        ) is True
        assert store.record_policy_hit(
            session_id="sess_3",
            doc_id="IT-02",
            domain="IT Support",
            title="Corporate VPN Configuration with GlobalProtect",
            canonical_question="How do I connect to the VPN?",
        ) is True

        # Session 1 asks about PTO -> HR-01 has 1 hit
        assert store.record_policy_hit(
            session_id="sess_1",
            doc_id="HR-01",
            domain="HR Policies",
            title="Annual Paid Time Off (PTO) Policy",
            canonical_question="How many days of annual PTO do employees get?",
        ) is True

        trending = store.get_trending_faqs(days=30, limit=5)
        assert len(trending) == 2
        assert trending[0]["doc_id"] == "IT-02"
        assert trending[0]["hit_count"] == 3
        assert trending[1]["doc_id"] == "HR-01"
        assert trending[1]["hit_count"] == 1

        stats = store.get_summary_stats(days=30)
        assert stats["total_hits"] == 4
        assert stats["unique_policies"] == 2
        assert stats["unique_sessions"] == 3

        csv_out = store.export_csv(days=30)
        assert "IT-02" in csv_out
        assert "How do I connect to the VPN?" in csv_out
    finally:
        if os.path.exists(temp_db):
            os.remove(temp_db)


def test_faq_rolling_30_day_window_excludes_expired_hits():
    """Verify hits older than 30 days automatically age out of Trending FAQs."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        temp_db = f.name
    try:
        store = FAQAnalyticsStore(db_path=temp_db)
        now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)
        old_ts = (now - timedelta(days=45)).isoformat()
        recent_ts = (now - timedelta(days=2)).isoformat()

        # Expired 45-day-old hits for PAY-02 (W-2 tax season spike from prior period)
        for idx in range(5):
            store.record_policy_hit(
                session_id=f"old_sess_{idx}",
                doc_id="PAY-02",
                domain="Payroll & Compensation",
                title="W-2 & Tax Declarations",
                canonical_question="How do I submit my tax declaration?",
                created_at=old_ts,
            )

        # Recent 2-day-old hit for HR-06 (WFH policy)
        store.record_policy_hit(
            session_id="recent_sess_1",
            doc_id="HR-06",
            domain="HR Policies",
            title="Hybrid and Remote Work Policy",
            canonical_question="What is the WFH policy?",
            created_at=recent_ts,
        )

        trending = store.get_trending_faqs(days=30, limit=5, now=now)
        assert len(trending) == 1
        assert trending[0]["doc_id"] == "HR-06"
        assert trending[0]["hit_count"] == 1
    finally:
        if os.path.exists(temp_db):
            os.remove(temp_db)
