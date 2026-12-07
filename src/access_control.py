"""
Portable Access Control & Session FinOps Budget Guardrail for SmartDesk AI.

Controlled strictly through environment variables / platform secrets (never hardcoded):
  - APP_ACCESS_CODE: Shared access passcode required before loading the app.
  - ALLOWED_EMAILS: Optional comma-separated list of whitelisted user emails.
  - MAX_SESSION_COST_USD: Optional per-session USD spend cap (e.g., 0.50).
  - MAX_SESSION_QUERIES: Optional per-session query count cap (e.g., 25).

When unset (e.g. local dev or pytest), access checks pass transparently with zero friction.
"""

import hmac
import os
from typing import Any, Dict, Optional, Set, Tuple


def get_configured_access_code() -> str:
    """Return the configured APP_ACCESS_CODE from environment (stripped), or empty string."""
    return os.getenv("APP_ACCESS_CODE", "").strip()


def get_allowed_emails() -> Set[str]:
    """Return normalized lowercase set of whitelisted emails from ALLOWED_EMAILS."""
    raw = os.getenv("ALLOWED_EMAILS", "").strip()
    if not raw:
        return set()
    return {item.strip().lower() for item in raw.split(",") if item.strip()}


def is_access_gate_enabled() -> bool:
    """Return True if either APP_ACCESS_CODE or ALLOWED_EMAILS is configured."""
    return bool(get_configured_access_code() or get_allowed_emails())


def verify_access(access_code: str = "", email: str = "") -> Tuple[bool, str]:
    """
    Validate a visitor's access code and/or email against configured secrets.

    Uses constant-time comparison (`hmac.compare_digest`) for the access code and
    case-insensitive exact matching for the email whitelist. Never leaks configured secrets.
    """
    expected_code = get_configured_access_code()
    allowed_emails = get_allowed_emails()

    if not expected_code and not allowed_emails:
        return True, ""

    if allowed_emails:
        clean_email = (email or "").strip().lower()
        if not clean_email or "@" not in clean_email:
            return False, "Please enter an authorized corporate email address."
        if clean_email not in allowed_emails:
            return False, "This email address is not on the authorized access list."

    if expected_code:
        provided_code = (access_code or "").strip()
        if not provided_code:
            return False, "Please enter the access code to continue."
        if not hmac.compare_digest(provided_code, expected_code):
            return False, "Invalid access code. Please check with the app administrator."

    return True, ""


def _parse_positive_float(env_name: str) -> Optional[float]:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def _parse_positive_int(env_name: str) -> Optional[int]:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return None
    try:
        val = int(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def check_session_budget(
    session_cost_usd: float,
    session_queries: int,
) -> Tuple[bool, str]:
    """
    Enforce optional per-session FinOps guardrails (MAX_SESSION_COST_USD / MAX_SESSION_QUERIES)
    before executing an LLM turn.
    """
    max_cost = _parse_positive_float("MAX_SESSION_COST_USD")
    if max_cost is not None and session_cost_usd >= max_cost:
        return (
            False,
            f"This session has reached the configured spend limit (${max_cost:.2f}). "
            "Please contact the administrator if you need additional demo quota.",
        )

    max_queries = _parse_positive_int("MAX_SESSION_QUERIES")
    if max_queries is not None and session_queries >= max_queries:
        return (
            False,
            f"This session has reached the maximum of {max_queries} queries. "
            "Please contact the administrator if you need additional demo quota.",
        )

    return True, ""


def get_access_control_status() -> Dict[str, Any]:
    """Return a non-secret status summary for UI telemetry and diagnostics."""
    allowed = get_allowed_emails()
    return {
        "gate_enabled": is_access_gate_enabled(),
        "code_required": bool(get_configured_access_code()),
        "email_whitelist_enabled": bool(allowed),
        "email_whitelist_count": len(allowed),
        "max_session_cost_usd": _parse_positive_float("MAX_SESSION_COST_USD"),
        "max_session_queries": _parse_positive_int("MAX_SESSION_QUERIES"),
    }
