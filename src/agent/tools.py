"""
Google ADK Tool Registry for SmartDesk AI.
Provides dependency-injected, strictly-typed tools for Hybrid RAG retrieval,
Human-in-the-Loop (HITL) ticket drafting/creation, and live ticket status lookups.
"""

import logging
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

from google.adk.tools import ToolContext

from src.agent.prompts import SLA_GUIDANCE
from src.rag.hybrid_retriever import HybridRetriever
from src.rag.indexer import normalize_user_role
from src.ticketing.models import (
    TicketCategory,
    TicketCreateRequest,
    TicketPriority,
    TicketResponse,
)
from src.ticketing.service import TicketingService

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def is_valid_email(email: str) -> bool:
    """Validate corporate email address format."""
    return bool(email and EMAIL_REGEX.match(email.strip()))


def normalize_category(category: str) -> str:
    """Normalize arbitrary department strings into canonical TicketCategory values."""
    if not category:
        return TicketCategory.IT_SUPPORT.value
    low = category.strip().lower()
    if any(k in low for k in ("it", "tech", "laptop", "hardware", "software", "vpn", "devops", "devsecops", "access", "network")):
        return TicketCategory.IT_SUPPORT.value
    if any(k in low for k in ("hr", "human", "people", "leave", "sabbatical", "payroll", "benefit", "immigration", "visa", "legal", "onboarding")):
        return TicketCategory.HR_POLICIES.value
    if any(k in low for k in ("facilit", "parking", "office", "workplace", "desk", "building", "ev")):
        return TicketCategory.FACILITIES.value
    if any(k in low for k in ("secur", "badge", "lockout", "physical")):
        return TicketCategory.SECURITY.value
    return TicketCategory.GENERAL.value


def normalize_priority(priority: str) -> str:
    """Normalize urgency strings into canonical TicketPriority values."""
    if not priority:
        return TicketPriority.MEDIUM.value
    low = priority.strip().lower()
    if any(k in low for k in ("crit", "p0", "sev0", "emergency", "outage")):
        return TicketPriority.CRITICAL.value
    if any(k in low for k in ("high", "urgent", "p1", "sev1", "blocker")):
        return TicketPriority.HIGH.value
    if any(k in low for k in ("low", "p3", "minor")):
        return TicketPriority.LOW.value
    return TicketPriority.MEDIUM.value


def serialize_ticket(ticket: TicketResponse) -> Dict[str, Any]:
    """Convert TicketResponse Pydantic model into an LLM-friendly dictionary."""
    return {
        "ticket_id": ticket.ticket_id,
        "employee_email": ticket.employee_email,
        "title": ticket.title,
        "description": ticket.description,
        "category": ticket.category,
        "priority": ticket.priority,
        "status": ticket.status,
        "created_at": ticket.created_at,
        "updated_at": ticket.updated_at,
        "url": ticket.url,
        "backend": ticket.backend,
        "comments": [
            {
                "author": c.author,
                "comment": c.comment,
                "created_at": c.created_at,
            }
            for c in ticket.comments
        ],
    }


class SmartDeskTools:
    """
    Dependency-injected tool container exposing Google ADK-compatible functions.
    Shared session state keys maintained via ToolContext:
      - employee_email: str
      - last_retrieval: dict
      - pending_ticket_draft: dict | None
      - last_created_ticket: dict | None
    """

    def __init__(
        self,
        retriever: Optional[HybridRetriever] = None,
        ticketing: Optional[TicketingService] = None,
    ):
        self.retriever = retriever or HybridRetriever()
        self.ticketing = ticketing or TicketingService()
        self._kb_md_root = Path(__file__).resolve().parent.parent.parent / "data" / "knowledge_base" / "markdown"
        self._kb_md_index: Dict[str, str] = {}
        self._build_kb_markdown_index()

    def _build_kb_markdown_index(self) -> None:
        """Map doc_id (e.g. 'IT-07') -> repo-relative markdown path for clickable GitHub KB links."""
        if not self._kb_md_root.exists():
            return
        repo_root = self._kb_md_root.parent.parent.parent
        for md_file in self._kb_md_root.rglob("*.md"):
            prefix = md_file.name.split("_", 1)[0].upper()
            if prefix:
                rel = md_file.relative_to(repo_root).as_posix()
                self._kb_md_index[prefix] = rel

    def _resolve_kb_article_link(self, doc_id: str, title: str) -> str:
        """Return a clickable GitHub Markdown link for a KB policy if available, else bold ID + title."""
        clean_id = (doc_id or "").strip().upper()
        rel_path = self._kb_md_index.get(clean_id)
        if not rel_path:
            # Refresh once in case a policy was added at runtime
            self._build_kb_markdown_index()
            rel_path = self._kb_md_index.get(clean_id)

        label = f"`{clean_id}` — {title}" if title else f"`{clean_id}`"
        owner = os.getenv("GITHUB_REPO_OWNER", "Rohit-Saini-Sfdc").strip()
        repo = os.getenv("GITHUB_REPO_NAME", "smartdesk-ai").strip()
        branch = os.getenv("GITHUB_KB_BRANCH", "main").strip() or "main"

        if rel_path and owner and repo:
            encoded_rel = quote(rel_path, safe="/")
            url = f"https://github.com/{owner}/{repo}/blob/{branch}/{encoded_rel}"
            return f"[{label}]({url})"
        return label

    def _build_kb_handoff_section(
        self,
        tool_context: Optional[ToolContext],
        title: str,
        description: str,
    ) -> str:
        """
        Build a structured Markdown KB handoff block with clickable KB article links,
        confidence scores, and any RBAC-filtered document notices for IT/HR technicians.
        Falls back to a live read-only retrieval if the agent skipped search_knowledge_base.
        """
        lr: Optional[Dict[str, Any]] = None
        user_role = "employee"
        if tool_context is not None:
            user_role = normalize_user_role(tool_context.state.get("user_role", "employee"))
            lr = tool_context.state.get("last_retrieval")

        if not lr and self.retriever is not None:
            fallback_query = f"{title} {description}".strip()
            if fallback_query:
                try:
                    res = self.retriever.retrieve(query=fallback_query, top_n=3, user_role=user_role)
                    sources = [
                        {
                            "doc_id": c.doc_id,
                            "title": c.title,
                            "domain": c.domain,
                            "dense_cosine_score": c.dense_score,
                            "sparse_bm25_score": c.sparse_score,
                        }
                        for c in res.chunks
                    ]
                    lr = {
                        "query": fallback_query[:180],
                        "confidence": round(res.confidence, 4),
                        "confidence_zone": res.confidence_zone,
                        "user_role": user_role,
                        "sources": sources,
                        "restricted_access_blocked": res.restricted_access_blocked,
                        "blocked_doc_titles": list(getattr(res, "blocked_doc_titles", None) or []),
                        "blocked_doc_ids": list(getattr(res, "blocked_doc_ids", None) or []),
                    }
                except Exception as exc:
                    logger.warning("Fallback KB retrieval for ticket handoff failed: %s", exc)

        if not lr:
            return ""

        query_txt = str(lr.get("query", "")).strip()
        zone = lr.get("confidence_zone", "low")
        conf_pct = f"{float(lr.get('confidence', 0.0)):.1%}"
        role_used = lr.get("user_role", user_role)

        lines = [
            "### KB Search Context (Checked Before Escalation)",
            f"- **Query Checked:** `{query_txt}`",
            f"- **Confidence & Gate:** `{conf_pct}` (`{zone}` · Role: `{role_used}`)",
        ]

        sources = (lr.get("sources") or [])[:3]
        if sources:
            lines.append("- **Related Authorized KB Articles Checked:**")
            for src in sources:
                doc_id = src.get("doc_id", "")
                doc_title = src.get("title", "")
                domain = src.get("domain", "")
                dense_s = src.get("dense_cosine_score")
                bm25_s = src.get("sparse_bm25_score")
                score_bits = []
                if domain:
                    score_bits.append(domain)
                if dense_s is not None:
                    score_bits.append(f"Dense: {float(dense_s):.3f}")
                if bm25_s is not None:
                    score_bits.append(f"BM25: {float(bm25_s):.2f}")
                suffix = f" *({' · '.join(score_bits)})*" if score_bits else ""
                lines.append(f"  - {self._resolve_kb_article_link(doc_id, doc_title)}{suffix}")
        else:
            lines.append("- **Related Authorized KB Articles Checked:** None above threshold")

        if lr.get("restricted_access_blocked"):
            blocked_names = ", ".join(lr.get("blocked_doc_titles") or lr.get("blocked_doc_ids") or [])
            if blocked_names:
                lines.append(f"- **Restricted Policies Filtered (RBAC):** {blocked_names}")

        return "\n".join(lines)

    def get_tools(self) -> List[Callable]:
        """Return list of bound tool methods for Google ADK Agent registration."""
        return [
            self.search_knowledge_base,
            self.draft_support_ticket,
            self.create_support_ticket,
            self.check_ticket_status,
            self.add_ticket_comment,
        ]

    def search_knowledge_base(
        self,
        tool_context: ToolContext,
        query: str,
        top_k: int = 3,
    ) -> Dict[str, Any]:
        """
        Search the NovaTech Solutions IT, HR, Onboarding, and Payroll knowledge base
        using Hybrid RAG (ChromaDB dense vectors + BM25 keyword search + RRF fusion).

        Always call this tool before answering any company policy, procedure, benefit,
        payroll, or IT troubleshooting question.

        Args:
            query: The employee's question or search keywords.
            top_k: Number of top matching policy documents to retrieve (default 3).

        Returns:
            Dictionary with retrieval status, confidence score, escalation flag,
            verified source citations, and full parent policy text context.
        """
        # Enforce pre-retrieval RBAC strictly from session/SSO state (NEVER from user chat text)
        user_role = "employee"
        if tool_context is not None:
            user_role = normalize_user_role(tool_context.state.get("user_role", "employee"))

        result = self.retriever.retrieve(query=query, top_n=top_k, user_role=user_role)

        # Deduplicate sources by doc_id while preserving highest score
        sources: List[Dict[str, Any]] = []
        seen_docs = set()
        for chunk in result.chunks:
            if chunk.doc_id not in seen_docs:
                seen_docs.add(chunk.doc_id)
                sources.append(
                    {
                        "doc_id": chunk.doc_id,
                        "title": chunk.title,
                        "domain": chunk.domain,
                        "category": chunk.category,
                        "rrf_score": round(chunk.score, 4),
                        "rrf_max": chunk.rrf_max,
                        "rrf_match_pct": chunk.rrf_normalized_pct,
                        "dense_cosine_score": chunk.dense_score,
                        "dense_rank": chunk.dense_rank,
                        "sparse_bm25_score": chunk.sparse_score,
                        "sparse_rank": chunk.sparse_rank,
                    }
                )

        if result.escalation_needed:
            status_val = "escalation_needed"
        elif result.confidence_zone == "borderline":
            status_val = "borderline_match"
        else:
            status_val = "found"

        restricted_notice = str((getattr(result, "metadata", None) or {}).get("restricted_notice") or "")
        blocked_doc_ids = list(getattr(result, "blocked_doc_ids", None) or [])
        blocked_doc_titles = list(getattr(result, "blocked_doc_titles", None) or [])
        restricted_blocked = bool(getattr(result, "restricted_access_blocked", False))

        retrieval_record = {
            "query": query,
            "status": status_val,
            "confidence": round(result.confidence, 4),
            "confidence_zone": result.confidence_zone,
            "user_role": user_role,
            "restricted_access_blocked": restricted_blocked,
            "blocked_doc_ids": blocked_doc_ids,
            "blocked_doc_titles": blocked_doc_titles,
            "restricted_notice": restricted_notice,
            "escalation_needed": result.escalation_needed,
            "suggested_action": result.suggested_action,
            "suggested_category": result.suggested_category,
            "sources": sources,
            "formatted_context": result.formatted_context,
            "metadata": result.metadata,
        }

        # Persist into ADK session state for UI citation badges, ticket handoff context, and evaluation
        if tool_context is not None:
            tool_context.state["last_retrieval"] = retrieval_record

        if result.escalation_needed:
            esc_context = (
                "No authoritative authorized policy fully covers this request "
                f"(confidence below threshold: {result.metadata.get('reason', 'Confidence below threshold')}). "
                "Do NOT fabricate policy details. Acknowledge the gap empathetically "
                "and offer to create a support ticket."
            )
            if restricted_notice:
                esc_context = (
                    f"{restricted_notice}\n\n{esc_context} "
                    "Clearly mention the restricted documents listed above so the employee knows why "
                    "full information is not available to their role."
                )
            return {
                "status": "escalation_needed",
                "confidence": round(result.confidence, 4),
                "confidence_zone": "low",
                "user_role": user_role,
                "restricted_access_blocked": restricted_blocked,
                "blocked_doc_ids": blocked_doc_ids,
                "blocked_doc_titles": blocked_doc_titles,
                "restricted_notice": restricted_notice,
                "escalation_needed": True,
                "suggested_action": "escalate_to_ticket",
                "suggested_category": normalize_category(result.suggested_category),
                "sources": [],
                "context": esc_context,
            }

        if result.confidence_zone == "borderline":
            return {
                "status": "borderline_match",
                "confidence": round(result.confidence, 4),
                "confidence_zone": "borderline",
                "user_role": user_role,
                "restricted_access_blocked": restricted_blocked,
                "blocked_doc_ids": blocked_doc_ids,
                "blocked_doc_titles": blocked_doc_titles,
                "restricted_notice": restricted_notice,
                "escalation_needed": False,
                "suggested_action": "answer_with_ticket_offer",
                "suggested_category": result.suggested_category,
                "sources": sources,
                "context": (
                    f"{result.formatted_context}\n\n"
                    "[GATE NOTE — BORDERLINE CONFIDENCE]: This is the closest related authorized policy, "
                    "but confidence is moderate. Present what is covered with its [Source: ...] "
                    "citation AND proactively offer to open a support ticket if the employee's "
                    "specific question isn't fully answered."
                ),
            }

        return {
            "status": "found",
            "confidence": round(result.confidence, 4),
            "confidence_zone": "high",
            "user_role": user_role,
            "restricted_access_blocked": restricted_blocked,
            "blocked_doc_ids": blocked_doc_ids,
            "blocked_doc_titles": blocked_doc_titles,
            "restricted_notice": restricted_notice,
            "escalation_needed": False,
            "suggested_action": "answer",
            "suggested_category": result.suggested_category,
            "sources": sources,
            "context": result.formatted_context,
        }

    def draft_support_ticket(
        self,
        tool_context: ToolContext,
        title: str,
        description: str,
        category: str = "IT Support",
        priority: str = "Medium",
        employee_email: str = "",
    ) -> Dict[str, Any]:
        """
        Prepare and validate a support ticket draft for Human-in-the-Loop (HITL) review.
        MUST be called BEFORE create_support_ticket so the employee can review and approve
        every field before submission.

        Args:
            title: Concise one-line summary of the issue.
            description: Detailed explanation synthesizing user context and troubleshooting attempted.
            category: Department category ('IT Support', 'HR Policies', 'Workplace & Facilities', 'Physical Security', or 'General Operations').
            priority: Urgency level ('Low', 'Medium', 'High', or 'Critical').
            employee_email: Employee corporate email address (optional if already stored in session memory).

        Returns:
            Dictionary containing the validated draft summary awaiting explicit user approval.
        """
        resolved_email = (employee_email or "").strip().lower()
        if not resolved_email and tool_context is not None:
            resolved_email = str(tool_context.state.get("employee_email", "")).strip().lower()

        if not is_valid_email(resolved_email):
            return {
                "status": "email_required",
                "message": (
                    "A valid corporate email address (e.g., jane.doe@novatech.com) is required "
                    "before drafting a support ticket. Please ask the employee for their email."
                ),
            }

        norm_category = normalize_category(category)
        norm_priority = normalize_priority(priority)

        # Auto-attach rich KB search context (with clickable KB article links & scores)
        # so IT/HR technicians immediately see which policies SmartDesk already checked.
        search_context_md = self._build_kb_handoff_section(
            tool_context=tool_context,
            title=title,
            description=description,
        )

        clean_desc = description.strip()
        if search_context_md and "KB Search Context" not in clean_desc:
            clean_desc = f"{clean_desc}\n\n---\n{search_context_md}"

        draft = {
            "employee_email": resolved_email,
            "title": title.strip(),
            "description": clean_desc,
            "category": norm_category,
            "priority": norm_priority,
            "sla_guidance": SLA_GUIDANCE.get(norm_priority, SLA_GUIDANCE["Medium"]),
            "search_context": search_context_md,
        }

        if tool_context is not None:
            tool_context.state["employee_email"] = resolved_email
            tool_context.state["pending_ticket_draft"] = draft

        return {
            "status": "awaiting_confirmation",
            "draft": draft,
            "message": (
                "Ticket draft saved and awaiting Human-in-the-Loop confirmation. "
                "Present these exact fields to the employee and ask: "
                "'Here is the support ticket I will create for you. Shall I go ahead?'"
            ),
        }

    def create_support_ticket(
        self,
        tool_context: ToolContext,
        title: str,
        description: str,
        category: str = "IT Support",
        priority: str = "Medium",
        employee_email: str = "",
        user_confirmed: bool = False,
    ) -> Dict[str, Any]:
        """
        Submit a confirmed support ticket to the NovaTech Ticketing System (GitHub Issues / SQLite).

        CRITICAL SAFEGUARD: Never call this tool with user_confirmed=True unless the employee
        has explicitly reviewed the ticket summary and confirmed they want to proceed.

        Args:
            title: Concise one-line summary of the issue.
            description: Detailed narrative of the issue and context.
            category: Department category ('IT Support', 'HR Policies', 'Workplace & Facilities', 'Physical Security', 'General Operations').
            priority: Urgency level ('Low', 'Medium', 'High', 'Critical').
            employee_email: Corporate email address (uses session memory if omitted).
            user_confirmed: Must be True ONLY after explicit employee confirmation.

        Returns:
            Dictionary with created ticket ID, tracking URL, status, and SLA guidance.
        """
        resolved_email = (employee_email or "").strip().lower()
        if not resolved_email and tool_context is not None:
            resolved_email = str(tool_context.state.get("employee_email", "")).strip().lower()
            if not resolved_email:
                pending = tool_context.state.get("pending_ticket_draft") or {}
                resolved_email = str(pending.get("employee_email", "")).strip().lower()

        if not is_valid_email(resolved_email):
            return {
                "status": "email_required",
                "message": "A valid corporate email address is required to submit a support ticket.",
            }

        norm_category = normalize_category(category)
        norm_priority = normalize_priority(priority)

        # Programmatic Human-in-the-Loop safeguard
        if not user_confirmed:
            draft = {
                "employee_email": resolved_email,
                "title": title.strip(),
                "description": description.strip(),
                "category": norm_category,
                "priority": norm_priority,
                "sla_guidance": SLA_GUIDANCE.get(norm_priority, SLA_GUIDANCE["Medium"]),
            }
            if tool_context is not None:
                tool_context.state["employee_email"] = resolved_email
                tool_context.state["pending_ticket_draft"] = draft
            return {
                "status": "confirmation_required",
                "draft": draft,
                "message": (
                    "Blocked by Human-in-the-Loop safeguard: user_confirmed is False. "
                    "Present the ticket summary to the employee and wait for explicit approval "
                    "before calling create_support_ticket with user_confirmed=True."
                ),
            }

        # Always preserve / attach rich KB Search Context (clickable KB article links & scores)
        # even if the LLM shortened `description` when calling create_support_ticket.
        final_desc = description.strip()
        if "KB Search Context" not in final_desc:
            pending_ctx = ""
            if tool_context is not None:
                pending_draft = tool_context.state.get("pending_ticket_draft") or {}
                pending_ctx = str(pending_draft.get("search_context") or "").strip()
            if not pending_ctx:
                pending_ctx = self._build_kb_handoff_section(
                    tool_context=tool_context,
                    title=title,
                    description=final_desc,
                )
            if pending_ctx:
                final_desc = f"{final_desc}\n\n---\n{pending_ctx}"

        req = TicketCreateRequest(
            employee_email=resolved_email,
            title=title.strip(),
            description=final_desc,
            category=norm_category,
            priority=norm_priority,
        )

        created = self.ticketing.create_ticket(req)
        serialized = serialize_ticket(created)
        serialized["sla_guidance"] = SLA_GUIDANCE.get(norm_priority, SLA_GUIDANCE["Medium"])

        if tool_context is not None:
            tool_context.state["employee_email"] = resolved_email
            tool_context.state["pending_ticket_draft"] = None
            tool_context.state["last_created_ticket"] = serialized

        return {
            **serialized,
            "ticket_status": serialized["status"],
            "status": "created",
        }

    def check_ticket_status(
        self,
        tool_context: ToolContext,
        employee_email: str = "",
        ticket_id: str = "",
    ) -> Dict[str, Any]:
        """
        Look up the live status, updates, and technician comments of support tickets.
        Can search by a specific ticket_id (e.g., 'IT-2847', 'HR-1092', 'GH-14') or
        retrieve all tickets associated with an employee's corporate email address.

        Args:
            employee_email: Corporate email address (uses session memory automatically if omitted).
            ticket_id: Specific ticket reference ID if the employee provided one.

        Returns:
            Dictionary containing matching ticket details, status, and technician comments.
        """
        clean_id = (ticket_id or "").strip()
        resolved_email = (employee_email or "").strip().lower()
        user_role = "employee"
        if tool_context is not None:
            user_role = normalize_user_role(tool_context.state.get("user_role", "employee"))

        if resolved_email and is_valid_email(resolved_email) and tool_context is not None:
            tool_context.state["employee_email"] = resolved_email
        elif not resolved_email and tool_context is not None:
            resolved_email = str(tool_context.state.get("employee_email", "")).strip().lower()

        is_privileged_ops = user_role in ("hr_staff", "it_admin")

        # Priority 1: Lookup by explicit ticket ID (with strict ownership privacy check for standard employees)
        if clean_id:
            if not is_privileged_ops and not is_valid_email(resolved_email):
                return {
                    "status": "email_required",
                    "count": 0,
                    "tickets": [],
                    "message": (
                        "For privacy and security, please confirm your NovaTech corporate email address "
                        f"before I look up ticket '{clean_id}'."
                    ),
                }
            ticket = self.ticketing.get_ticket_by_id(clean_id)
            if ticket:
                if not is_privileged_ops and ticket.employee_email.strip().lower() != resolved_email:
                    return {
                        "status": "access_denied",
                        "count": 0,
                        "tickets": [],
                        "message": (
                            f"For privacy and security, ticket '{clean_id}' cannot be displayed because it is "
                            "not associated with your corporate email address. Employees may only view their own tickets."
                        ),
                    }
                if tool_context is not None and not tool_context.state.get("employee_email"):
                    tool_context.state["employee_email"] = ticket.employee_email
                return {
                    "status": "found",
                    "count": 1,
                    "tickets": [serialize_ticket(ticket)],
                }
            return {
                "status": "not_found",
                "count": 0,
                "tickets": [],
                "message": f"No support ticket was found with reference ID '{clean_id}'.",
            }

        # Priority 2: Lookup by employee email
        if not is_valid_email(resolved_email):
            return {
                "status": "email_required",
                "count": 0,
                "tickets": [],
                "message": (
                    "Please ask the employee for their NovaTech corporate email address "
                    "(or specific ticket ID) so we can look up their support tickets."
                ),
            }

        tickets = self.ticketing.get_tickets_by_email(resolved_email)
        if not tickets:
            return {
                "status": "no_tickets",
                "count": 0,
                "employee_email": resolved_email,
                "tickets": [],
                "message": f"No support tickets were found for {resolved_email}.",
            }

        return {
            "status": "found",
            "count": len(tickets),
            "employee_email": resolved_email,
            "tickets": [serialize_ticket(t) for t in tickets],
        }

    def add_ticket_comment(
        self,
        tool_context: ToolContext,
        ticket_id: str,
        comment: str,
        employee_email: str = "",
    ) -> Dict[str, Any]:
        """
        Add a follow-up note or update from the employee to an existing support ticket.

        Args:
            ticket_id: The ticket reference ID (e.g., 'IT-2847', 'GH-12').
            comment: The follow-up comment text to append.
            employee_email: Corporate email address of the employee (uses session memory if omitted).

        Returns:
            Dictionary confirming whether the comment was appended.
        """
        clean_id = (ticket_id or "").strip()
        resolved_email = (employee_email or "").strip().lower()
        user_role = "employee"
        if tool_context is not None:
            user_role = normalize_user_role(tool_context.state.get("user_role", "employee"))
        if not resolved_email and tool_context is not None:
            resolved_email = str(tool_context.state.get("employee_email", "")).strip().lower()

        if not clean_id or not comment.strip():
            return {
                "status": "error",
                "message": "Both ticket_id and comment text are required.",
            }

        is_privileged_ops = user_role in ("hr_staff", "it_admin")
        if not is_privileged_ops:
            existing = self.ticketing.get_ticket_by_id(clean_id)
            if existing is None:
                return {
                    "status": "not_found",
                    "message": f"Could not find ticket '{clean_id}' to add a comment.",
                }
            if not is_valid_email(resolved_email) or existing.employee_email.strip().lower() != resolved_email:
                return {
                    "status": "access_denied",
                    "message": (
                        f"For privacy and security, you can only add comments to tickets associated with "
                        "your own corporate email address."
                    ),
                }

        success = self.ticketing.add_comment(
            ticket_id=clean_id,
            author=resolved_email or "Employee",
            comment=comment.strip(),
        )
        if not success:
            return {
                "status": "not_found",
                "message": f"Could not find ticket '{clean_id}' to add a comment.",
            }

        return {
            "status": "comment_added",
            "ticket_id": clean_id,
            "author": resolved_email or "Employee",
            "comment": comment.strip(),
        }
