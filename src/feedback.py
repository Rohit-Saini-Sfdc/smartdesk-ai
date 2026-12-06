"""
Closed-Loop User Feedback Store for SmartDesk AI.
Captures 👍 / 👎 ratings alongside full debugging context (user query, AI response,
active LLM model, RAG confidence, cited sources, and tools invoked) so admins can
investigate failures, export BI reports, and turn thumbs-down cases into regression evals.
"""

import csv
import io
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("smartdesk.feedback")

FEEDBACK_ISSUE_CATEGORIES = [
    "Incorrect Policy / Outdated",
    "Missing Context / Retrieval Miss",
    "Hallucination / Unsupported Claim",
    "Wrong Escalation / Tool Call",
    "Tone / Formatting",
    "Other",
]

FEEDBACK_STATUSES = ["New", "Reviewed", "Resolved"]


class FeedbackStore:
    """SQLite-backed storage and analytics engine for human-in-the-loop quality feedback."""

    def __init__(self, db_path: Optional[str] = None):
        base_dir = Path(__file__).resolve().parent.parent
        self.db_path = Path(db_path) if db_path else base_dir / "data" / "feedback.db"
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
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    employee_email TEXT NOT NULL,
                    rating TEXT NOT NULL,
                    issue_category TEXT NOT NULL,
                    comment TEXT NOT NULL,
                    user_query TEXT NOT NULL,
                    assistant_response TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    rag_confidence REAL,
                    cited_sources TEXT NOT NULL,
                    tools_called TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'New'
                )
                """
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_feedback_rating ON feedback (rating)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_feedback_status ON feedback (status)")
            conn.commit()

    def submit_feedback(
        self,
        session_id: str,
        rating: str,
        user_query: str,
        assistant_response: str,
        model_name: str,
        employee_email: str = "",
        issue_category: str = "",
        comment: str = "",
        rag_confidence: Optional[float] = None,
        cited_sources: Optional[List[str]] = None,
        tools_called: Optional[List[str]] = None,
    ) -> int:
        """Persist a 👍 ('up') or 👎 ('down') feedback record with full debugging metadata."""
        clean_rating = "up" if str(rating).strip().lower() in ("up", "positive", "thumbs_up", "1") else "down"
        resolved_category = issue_category.strip() or (
            "Helpful & Accurate" if clean_rating == "up" else "Incorrect Policy / Outdated"
        )
        now = datetime.now(timezone.utc).isoformat()
        sources_json = json.dumps(cited_sources or [])
        tools_json = json.dumps(tools_called or [])

        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO feedback (
                    created_at, session_id, employee_email, rating, issue_category,
                    comment, user_query, assistant_response, model_name,
                    rag_confidence, cited_sources, tools_called, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    session_id,
                    (employee_email or "anonymous").strip().lower(),
                    clean_rating,
                    resolved_category,
                    comment.strip(),
                    user_query.strip(),
                    assistant_response.strip(),
                    model_name,
                    rag_confidence,
                    sources_json,
                    tools_json,
                    "Resolved" if clean_rating == "up" else "New",
                ),
            )
            conn.commit()
            feedback_id = int(cursor.lastrowid)

        # Emit structured JSON log compatible with Google Cloud Logging alerts
        logger.info(
            json.dumps(
                {
                    "event": "smartdesk_user_feedback",
                    "feedback_id": feedback_id,
                    "timestamp": now,
                    "session_id": session_id,
                    "rating": clean_rating,
                    "issue_category": resolved_category,
                    "model": model_name,
                    "rag_confidence": rag_confidence,
                    "tools_called": tools_called or [],
                }
            )
        )
        return feedback_id

    def list_feedback(
        self,
        rating_filter: str = "All",
        status_filter: str = "All",
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Retrieve feedback records filtered by rating and triage status."""
        clauses: List[str] = []
        params: List[Any] = []

        if rating_filter in ("up", "down"):
            clauses.append("rating = ?")
            params.append(rating_filter)
        if status_filter in FEEDBACK_STATUSES:
            clauses.append("status = ?")
            params.append(status_filter)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM feedback {where_sql} ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            rows = conn.execute(sql, params).fetchall()

        results: List[Dict[str, Any]] = []
        for r in rows:
            results.append(
                {
                    "id": r["id"],
                    "created_at": r["created_at"],
                    "session_id": r["session_id"],
                    "employee_email": r["employee_email"],
                    "rating": r["rating"],
                    "issue_category": r["issue_category"],
                    "comment": r["comment"],
                    "user_query": r["user_query"],
                    "assistant_response": r["assistant_response"],
                    "model_name": r["model_name"],
                    "rag_confidence": r["rag_confidence"],
                    "cited_sources": json.loads(r["cited_sources"] or "[]"),
                    "tools_called": json.loads(r["tools_called"] or "[]"),
                    "status": r["status"],
                }
            )
        return results

    def update_status(self, feedback_id: int, new_status: str) -> bool:
        """Update admin triage status ('New', 'Reviewed', 'Resolved')."""
        if new_status not in FEEDBACK_STATUSES:
            return False
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE feedback SET status = ? WHERE id = ?", (new_status, feedback_id))
            conn.commit()
            return cursor.rowcount > 0

    def get_summary_metrics(self) -> Dict[str, Any]:
        """Compute CSAT, thumbs-up/down counts, open investigation count, and category breakdown."""
        with self._get_connection() as conn:
            total = conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0]
            up_cnt = conn.execute("SELECT COUNT(*) FROM feedback WHERE rating = 'up'").fetchone()[0]
            down_cnt = conn.execute("SELECT COUNT(*) FROM feedback WHERE rating = 'down'").fetchone()[0]
            open_down = conn.execute(
                "SELECT COUNT(*) FROM feedback WHERE rating = 'down' AND status != 'Resolved'"
            ).fetchone()[0]
            cat_rows = conn.execute(
                """
                SELECT issue_category, COUNT(*) AS cnt
                FROM feedback
                WHERE rating = 'down'
                GROUP BY issue_category
                ORDER BY cnt DESC
                """
            ).fetchall()

        csat_pct = round((up_cnt / total) * 100.0, 1) if total > 0 else 0.0
        return {
            "total": total,
            "thumbs_up": up_cnt,
            "thumbs_down": down_cnt,
            "csat_pct": csat_pct,
            "open_investigations": open_down,
            "down_by_category": {r["issue_category"]: r["cnt"] for r in cat_rows},
        }

    def export_csv(self) -> str:
        """Export all feedback rows as CSV for executive reporting and BI dashboards."""
        records = self.list_feedback(limit=1000)
        buf = io.StringIO()
        fieldnames = [
            "id",
            "created_at",
            "rating",
            "status",
            "issue_category",
            "employee_email",
            "model_name",
            "rag_confidence",
            "cited_sources",
            "tools_called",
            "user_query",
            "comment",
            "assistant_response",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for rec in records:
            row = {k: rec.get(k, "") for k in fieldnames}
            row["cited_sources"] = ", ".join(rec.get("cited_sources", []))
            row["tools_called"] = ", ".join(rec.get("tools_called", []))
            writer.writerow(row)
        return buf.getvalue()

    def export_regression_eval_json(self) -> str:
        """
        Export unresolved & reviewed thumbs-down cases as structured JSON test cases
        ready to add into tests/eval_generation.py or tests/eval_retrieval.py.
        """
        down_records = self.list_feedback(rating_filter="down", limit=500)
        eval_cases = [
            {
                "id": f"FB-REG-{r['id']:03d}",
                "created_at": r["created_at"],
                "triage_status": r["status"],
                "issue_category": r["issue_category"],
                "query": r["user_query"],
                "previous_bad_response": r["assistant_response"],
                "user_feedback_note": r["comment"],
                "model_used": r["model_name"],
                "rag_confidence": r["rag_confidence"],
                "cited_sources": r["cited_sources"],
                "tools_called": r["tools_called"],
            }
            for r in down_records
        ]
        return json.dumps(
            {
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "total_regression_candidates": len(eval_cases),
                "cases": eval_cases,
            },
            indent=2,
        )
