"""
Automated Headless UI Verification Tests for SmartDesk AI Streamlit App.
Uses Streamlit's built-in AppTest framework to verify rendering, tab layout,
metrics, and interactive Hybrid Search Sandbox without requiring a live browser.
"""

from pathlib import Path
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def test_streamlit_app_initial_render():
    """Verify app.py boots cleanly with all 3 tabs, KPI metrics, and policy directory."""
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.run()

    assert not at.exception, f"Unexpected exception during initial render: {at.exception}"
    assert len(at.tabs) == 3
    assert len(at.metric) >= 9  # 4 Ticket KPIs + 5 Retrieval Benchmark KPIs
    assert len(at.expander) >= 52  # Pre-seeded tickets + 50 KB policies + Deliberate Gaps


def test_streamlit_hybrid_search_sandbox_interaction():
    """Verify Tab 3 Live Hybrid Search Sandbox executes and renders confidence score."""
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
