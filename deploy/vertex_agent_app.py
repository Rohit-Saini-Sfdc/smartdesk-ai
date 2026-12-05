"""
Vertex AI Agent Engine Entrypoint for SmartDesk AI (Enterprise Split Architecture).
Wraps the Google ADK LlmAgent inside Vertex AI's AdkApp runtime with native
Google Cloud Trace & Cloud Logging observability enabled.

Deployment to GCP is executed separately via `deploy/deploy_vertex_agent.py`.
"""

import os
from dotenv import load_dotenv

from src.agent import SmartDeskTools, create_adk_agent
from src.observability import configure_gcp_observability
from src.rag.hybrid_retriever import HybridRetriever
from src.ticketing.service import TicketingService

load_dotenv()


def build_vertex_adk_app(enable_tracing: bool = True):
    """
    Construct a Vertex AI Agent Engine compatible AdkApp wrapping SmartDesk AI.
    Requires `google-cloud-aiplatform[adk,agent_engines]` when deploying to GCP.
    """
    configure_gcp_observability(service_name="smartdesk-vertex-agent")

    retriever = HybridRetriever()
    ticketing = TicketingService()
    tools = SmartDeskTools(retriever=retriever, ticketing=ticketing)
    root_agent = create_adk_agent(
        tools_container=tools,
        model_name=os.getenv("SMARTDESK_LLM_MODEL", "openai/gpt-4o"),
    )

    try:
        from vertexai.preview.reasoning_engines import AdkApp
    except ImportError as exc:
        raise ImportError(
            "Vertex AI Agent Engine SDK is not installed locally. "
            "Install with: pip install 'google-cloud-aiplatform[adk,agent_engines]'"
        ) from exc

    return AdkApp(agent=root_agent, enable_tracing=enable_tracing)
