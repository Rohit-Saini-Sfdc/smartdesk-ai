"""
Observability & Telemetry Layer for SmartDesk AI.
Provides unified instrumentation ready for:
  1. Google Cloud Observability (OpenTelemetry -> Cloud Trace + Structured JSON Cloud Logging)
     for Vertex AI Agent Engine & Cloud Run deployments.
  2. LangSmith Tracing (@traceable) for prompt & multi-turn chain inspection.

Operates safely with zero-overhead graceful fallback when running locally without cloud keys.
"""

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

logger = logging.getLogger("smartdesk.observability")

try:
    from langsmith import traceable as _langsmith_traceable
    _HAS_LANGSMITH = True
except ImportError:
    _HAS_LANGSMITH = False
    _langsmith_traceable = None

_OTEL_INITIALIZED = False


def is_langsmith_enabled() -> bool:
    """Return True if LangSmith tracing is configured and active."""
    tracing_flag = (
        os.getenv("LANGSMITH_TRACING", "").lower() == "true"
        or os.getenv("LANGCHAIN_TRACING_V2", "").lower() == "true"
    )
    has_key = bool(os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY"))
    return _HAS_LANGSMITH and tracing_flag and has_key


def is_gcp_trace_enabled() -> bool:
    """Return True if Google Cloud Trace OpenTelemetry export is configured."""
    return (
        os.getenv("GCP_CLOUD_TRACE_ENABLED", "").lower() == "true"
        and bool(os.getenv("GOOGLE_CLOUD_PROJECT"))
    )


def configure_gcp_observability(service_name: str = "smartdesk-ai") -> Dict[str, Any]:
    """
    Initialize OpenTelemetry tracing targeting Google Cloud Trace when enabled.
    Because Google ADK natively emits OpenTelemetry spans, attaching the
    CloudTraceSpanExporter automatically traces all LLM calls and tool invocations
    in GCP Cloud Trace on Cloud Run and Vertex AI Agent Engine.
    """
    global _OTEL_INITIALIZED
    status = {
        "service_name": service_name,
        "gcp_trace_enabled": False,
        "project_id": os.getenv("GOOGLE_CLOUD_PROJECT", ""),
        "mode": "local_structured_logging",
    }

    if not is_gcp_trace_enabled():
        return status

    if _OTEL_INITIALIZED:
        status["gcp_trace_enabled"] = True
        status["mode"] = "gcp_cloud_trace"
        return status

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter

        project_id = os.getenv("GOOGLE_CLOUD_PROJECT")
        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        exporter = CloudTraceSpanExporter(project_id=project_id)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)

        _OTEL_INITIALIZED = True
        status["gcp_trace_enabled"] = True
        status["mode"] = "gcp_cloud_trace"
        logger.info("Initialized OpenTelemetry Google Cloud Trace exporter for project=%s", project_id)
    except ImportError:
        logger.warning(
            "GCP_CLOUD_TRACE_ENABLED=true but opentelemetry-exporter-gcp-trace is not installed. "
            "Falling back to local structured logging."
        )
        status["mode"] = "local_structured_logging_missing_exporter"
    except Exception as exc:
        logger.warning("Failed to initialize Google Cloud Trace exporter: %s", exc)
        status["mode"] = f"fallback_error: {exc}"

    return status


def log_turn_telemetry(
    session_id: str,
    model_name: str,
    tools_called: list[str],
    confidence: Optional[float],
    escalation_needed: bool,
    latency_ms: float,
    ticket_created_id: Optional[str] = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    total_tokens: int = 0,
    estimated_cost_usd: float = 0.0,
    used_fallback_llm: bool = False,
) -> Dict[str, Any]:
    """
    Emit a structured JSON telemetry record compatible with Google Cloud Logging
    (automatically parsed as jsonPayload in Cloud Run / Vertex AI Agent Engine)
    including FinOps token & USD cost transparency and LLM failover indicators.
    """
    payload = {
        "event": "smartdesk_agent_turn",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "model": model_name,
        "used_fallback_llm": used_fallback_llm,
        "tools_called": tools_called,
        "rag_confidence": confidence,
        "escalation_needed": escalation_needed,
        "ticket_created_id": ticket_created_id,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "estimated_cost_usd": estimated_cost_usd,
        "latency_ms": latency_ms,
        "langsmith_traced": is_langsmith_enabled(),
        "gcp_cloud_trace": is_gcp_trace_enabled(),
    }
    logger.info(json.dumps(payload))
    return payload


def get_observability_status() -> Dict[str, Any]:
    """Return a clean summary of active observability providers for UI & diagnostics."""
    return {
        "langsmith_enabled": is_langsmith_enabled(),
        "langsmith_project": os.getenv("LANGSMITH_PROJECT", "smartdesk-ai"),
        "gcp_cloud_trace_enabled": is_gcp_trace_enabled(),
        "gcp_project": os.getenv("GOOGLE_CLOUD_PROJECT", ""),
        "structured_json_logging": True,
    }
