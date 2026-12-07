"""
Unit & Headless UI Tests for Portable Access Control & Session FinOps Budget Guardrail
(src/access_control.py + app.py access gate).
"""

from pathlib import Path
from streamlit.testing.v1 import AppTest

from src.access_control import (
    check_session_budget,
    get_access_control_status,
    get_allowed_emails,
    is_access_gate_enabled,
    verify_access,
)

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def test_access_gate_disabled_when_unset(monkeypatch):
    """When APP_ACCESS_CODE and ALLOWED_EMAILS are unset, access passes transparently."""
    monkeypatch.delenv("APP_ACCESS_CODE", raising=False)
    monkeypatch.delenv("ALLOWED_EMAILS", raising=False)
    assert is_access_gate_enabled() is False
    ok, msg = verify_access(access_code="", email="")
    assert ok is True
    assert msg == ""
    status = get_access_control_status()
    assert status["gate_enabled"] is False
    assert status["code_required"] is False
    assert status["email_whitelist_count"] == 0


def test_verify_access_code_only(monkeypatch):
    """Verify constant-time APP_ACCESS_CODE enforcement."""
    monkeypatch.setenv("APP_ACCESS_CODE", "novatech-secret-2026")
    monkeypatch.delenv("ALLOWED_EMAILS", raising=False)

    assert is_access_gate_enabled() is True
    assert verify_access(access_code="")[0] is False
    assert verify_access(access_code="wrong-code")[0] is False
    ok, msg = verify_access(access_code="novatech-secret-2026")
    assert ok is True
    assert msg == ""


def test_verify_allowed_emails_only(monkeypatch):
    """Verify case-insensitive comma-separated ALLOWED_EMAILS enforcement."""
    monkeypatch.delenv("APP_ACCESS_CODE", raising=False)
    monkeypatch.setenv("ALLOWED_EMAILS", "Alice@NovaTech.com, bob@novatech.com ")

    assert get_allowed_emails() == {"alice@novatech.com", "bob@novatech.com"}
    assert verify_access(email="intruder@other.com")[0] is False
    assert verify_access(email="not-an-email")[0] is False
    assert verify_access(email="ALICE@novatech.com")[0] is True
    assert verify_access(email="bob@novatech.com")[0] is True


def test_verify_both_code_and_email_required(monkeypatch):
    """When both APP_ACCESS_CODE and ALLOWED_EMAILS are set, both must match."""
    monkeypatch.setenv("APP_ACCESS_CODE", "demo-42")
    monkeypatch.setenv("ALLOWED_EMAILS", "vip@novatech.com")

    assert verify_access(access_code="demo-42", email="nope@novatech.com")[0] is False
    assert verify_access(access_code="wrong", email="vip@novatech.com")[0] is False
    assert verify_access(access_code="demo-42", email="VIP@novatech.com")[0] is True


def test_session_budget_caps(monkeypatch):
    """Verify optional MAX_SESSION_COST_USD and MAX_SESSION_QUERIES guardrails."""
    monkeypatch.delenv("MAX_SESSION_COST_USD", raising=False)
    monkeypatch.delenv("MAX_SESSION_QUERIES", raising=False)
    assert check_session_budget(10.0, 500)[0] is True

    monkeypatch.setenv("MAX_SESSION_COST_USD", "0.25")
    monkeypatch.setenv("MAX_SESSION_QUERIES", "5")

    assert check_session_budget(0.10, 2)[0] is True

    ok_cost, msg_cost = check_session_budget(0.25, 2)
    assert ok_cost is False
    assert "$0.25" in msg_cost

    ok_q, msg_q = check_session_budget(0.10, 5)
    assert ok_q is False
    assert "5 queries" in msg_q

    status = get_access_control_status()
    assert status["max_session_cost_usd"] == 0.25
    assert status["max_session_queries"] == 5


def test_streamlit_access_gate_blocks_and_unlocks(monkeypatch):
    """Headless UI test proving app.py gates unauthenticated visitors and unlocks with the right code."""
    monkeypatch.setenv("APP_ACCESS_CODE", "unit-test-pass-99")
    monkeypatch.delenv("ALLOWED_EMAILS", raising=False)

    at = AppTest.from_file(APP_PATH, default_timeout=20)
    at.run()
    assert not at.exception
    # Locked: chat input is NOT rendered yet
    assert len(at.chat_input) == 0
    assert len(at.text_input) == 1

    # Wrong code keeps the app locked and shows an error
    at.text_input[0].input("wrong-code")
    at.button[0].click().run()
    assert not at.exception
    assert len(at.error) == 1
    assert len(at.chat_input) == 0

    # Correct code unlocks SmartDesk AI
    at.text_input[0].input("unit-test-pass-99")
    at.button[0].click().run()
    assert not at.exception
    assert len(at.chat_input) >= 1
