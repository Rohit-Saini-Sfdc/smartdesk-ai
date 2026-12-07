"""
Dynamic Frequently Asked Questions (FAQ) Analytics Store for SmartDesk AI.
Groups differently phrased employee questions by their #1 matched Knowledge Base
policy (`doc_id`) and surfaces the policy's PII-safe canonical question.

Rules enforced:
  - Deduplicated once per session per `doc_id` (prevents spam/gaming).
  - Rolling 30-day window (captures seasonal spikes like W-2 tax season or benefits enrollment).
  - Only records verified, non-escalated, non-blocked RAG answers.
"""

import csv
import io
import json
import logging
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("smartdesk.faq_analytics")


class FAQAnalyticsStore:
    """SQLite-backed rolling-window FAQ popularity tracker (pluggable for BigQuery/Firestore in GCP)."""

    def __init__(self, db_path: Optional[str] = None):
        base_dir = Path(__file__).resolve().parent.parent
        self.db_path = Path(db_path) if db_path else base_dir / "data" / "analytics.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS faq_hits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    title TEXT NOT NULL,
                    canonical_question TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(session_id, doc_id)
                )
                """
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_faq_hits_doc ON faq_hits (doc_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_faq_hits_created ON faq_hits (created_at)")
            conn.commit()

    def record_policy_hit(
        self,
        session_id: str,
        doc_id: str,
        domain: str,
        title: str,
        canonical_question: str,
        created_at: Optional[str] = None,
    ) -> bool:
        """
        Record a verified RAG policy hit (deduplicated once per session per doc_id).
        Returns True if a new hit was recorded, False if already counted in this session.
        """
        clean_session = (session_id or "").strip()
        clean_doc = (doc_id or "").strip().upper()
        if not clean_session or not clean_doc:
            return False

        ts = created_at or datetime.now(timezone.utc).isoformat()
        clean_question = (canonical_question or title or "").strip()

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR IGNORE INTO faq_hits (
                    session_id, doc_id, domain, title, canonical_question, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_session,
                    clean_doc,
                    (domain or "General").strip(),
                    (title or clean_doc).strip(),
                    clean_question,
                    ts,
                ),
            )
            conn.commit()
            inserted = cursor.rowcount > 0

        if inserted:
            logger.info(
                json.dumps(
                    {
                        "event": "smartdesk_faq_hit",
                        "timestamp": ts,
                        "session_id": clean_session,
                        "doc_id": clean_doc,
                        "domain": domain,
                    }
                )
            )
        return inserted

    def get_trending_faqs(
        self,
        days: int = 30,
        limit: int = 5,
        now: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """Return top trending policies over the rolling `days`-day window."""
        ref_now = now or datetime.now(timezone.utc)
        cutoff = (ref_now - timedelta(days=max(1, days))).isoformat()

        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    doc_id,
                    domain,
                    title,
                    canonical_question,
                    COUNT(*) AS hit_count,
                    MAX(created_at) AS last_asked
                FROM faq_hits
                WHERE created_at >= ?
                GROUP BY doc_id
                ORDER BY hit_count DESC, last_asked DESC
                LIMIT ?
                """,
                (cutoff, max(1, limit)),
            ).fetchall()

        return [
            {
                "doc_id": r["doc_id"],
                "domain": r["domain"],
                "title": r["title"],
                "canonical_question": r["canonical_question"],
                "hit_count": int(r["hit_count"]),
                "last_asked": r["last_asked"],
            }
            for r in rows
        ]

    def get_summary_stats(
        self,
        days: int = 30,
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Return rolling-window summary KPIs for Tab 3 Admin Analytics."""
        ref_now = now or datetime.now(timezone.utc)
        cutoff = (ref_now - timedelta(days=max(1, days))).isoformat()

        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_hits,
                    COUNT(DISTINCT doc_id) AS unique_policies,
                    COUNT(DISTINCT session_id) AS unique_sessions
                FROM faq_hits
                WHERE created_at >= ?
                """,
                (cutoff,),
            ).fetchone()

        return {
            "window_days": days,
            "total_hits": int(row["total_hits"] or 0),
            "unique_policies": int(row["unique_policies"] or 0),
            "unique_sessions": int(row["unique_sessions"] or 0),
        }

    def export_csv(self, days: int = 30, limit: int = 100) -> str:
        """Export rolling-window Trending FAQs as CSV for IT/HR leadership reporting."""
        rows = self.get_trending_faqs(days=days, limit=limit)
        buf = io.StringIO()
        fieldnames = ["doc_id", "domain", "title", "canonical_question", "hit_count", "last_asked"]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})
        return buf.getvalue()
