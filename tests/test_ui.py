"""
Automated Headless UI Verification Tests for SmartDesk AI Streamlit App.
Uses Streamlit's built-in AppTest framework to verify rendering, tab layout,
metrics, and interactive Hybrid Search Sandbox without requiring a live browser.
"""

from pathlib import Path
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def test_streamlit_app_initial_render(monkeypatch):
    """Verify app.py boots cleanly with all 3 tabs, KPI metrics, and policy directory."""
    # Disable optional access gate during UI render test even if .env sets APP_ACCESS_CODE
    monkeypatch.setenv("APP_ACCESS_CODE", "")
    monkeypatch.setenv("ALLOWED_EMAILS", "")
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.run()

    assert not at.exception, f"Unexpected exception during initial render: {at.exception}"
    assert len(at.tabs) == 3
    assert len(at.metric) >= 9  # 4 Ticket KPIs + 5 Retrieval Benchmark KPIs
    assert len(at.expander) >= 52  # Pre-seeded tickets + 50 KB policies + Deliberate Gaps


def test_streamlit_hybrid_search_sandbox_interaction(monkeypatch):
    """Verify Tab 3 Live Hybrid Search Sandbox executes and renders confidence score."""
    monkeypatch.setenv("APP_ACCESS_CODE", "")
    monkeypatch.setenv("ALLOWED_EMAILS", "")
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.run()
    assert not at.exception

    # Locate the Hybrid Search Sandbox input (in Tab 3) and submit a query
    sandbox_inputs = [
        ti for ti in at.text_input if "Test any employee query" in (ti.label or "")
    ]
    assert len(sandbox_inputs) == 1
    sandbox_inputs[0].set_value("How do I connect to the corporate VPN?")

    run_buttons = [b for b in at.button if "Run Hybrid Search" in (b.label or "")]
    assert len(run_buttons) == 1
    run_buttons[0].click().run()

    assert not at.exception
    # Confidence & Gate Decision metrics should now appear (3 additional metrics)
    assert len(at.metric) >= 12
    gate_metrics = [m for m in at.metric if m.label == "Gate Decision"]
    assert len(gate_metrics) == 1
    assert "Answer" in gate_metrics[0].value


def test_tab2_ticket_dashboard_enforces_employee_privacy(monkeypatch):
    """Verify Tab 2 hides colleague tickets for Employee role and reveals full queue for HR Staff."""
    monkeypatch.setenv("APP_ACCESS_CODE", "")
    monkeypatch.setenv("ALLOWED_EMAILS", "")
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.run()
    assert not at.exception

    # Default anonymous Employee sees 0 tickets (colleague tickets hidden)
    total_metric = next(m for m in at.metric if m.label == "Total Tickets")
    assert total_metric.value == "0"

    # Switch SSO Role Profile in sidebar to HR Staff -> sees full cross-employee ops queue
    role_box = next(sb for sb in at.sidebar.selectbox if "SSO Role Profile" in (sb.label or ""))
    role_box.set_value("hr_staff").run()
    assert not at.exception
    total_metric_hr = next(m for m in at.metric if m.label == "Total Tickets")
    assert int(total_metric_hr.value) >= 1
