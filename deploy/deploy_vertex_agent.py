"""
Deployment Script: Push SmartDesk AI Google ADK Agent to Vertex AI Agent Engine.
Part 1 of the Enterprise Split Architecture (Vertex AI Agent Engine + Cloud Run UI).

Usage (next week when ready to deploy):
    export GOOGLE_CLOUD_PROJECT="your-gcp-project-id"
    export GOOGLE_CLOUD_LOCATION="us-central1"
    export GOOGLE_CLOUD_STAGING_BUCKET="gs://your-staging-bucket"
    export OPENAI_API_KEY="sk-..."
    python deploy/deploy_vertex_agent.py
"""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from dotenv import load_dotenv

load_dotenv()


def deploy_to_vertex_agent_engine() -> None:
    project_id = os.getenv("GOOGLE_CLOUD_PROJECT")
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    staging_bucket = os.getenv("GOOGLE_CLOUD_STAGING_BUCKET")
    openai_key = os.getenv("OPENAI_API_KEY")

    missing = [
        name
        for name, val in [
            ("GOOGLE_CLOUD_PROJECT", project_id),
            ("GOOGLE_CLOUD_STAGING_BUCKET", staging_bucket),
            ("OPENAI_API_KEY", openai_key),
        ]
        if not val
    ]
    if missing:
        raise SystemExit(
            f"Missing required environment variables for Vertex AI deployment: {', '.join(missing)}"
        )

    import vertexai
    from vertexai import agent_engines
    from deploy.vertex_agent_app import build_vertex_adk_app

    vertexai.init(
        project=project_id,
        location=location,
        staging_bucket=staging_bucket,
    )

    adk_app = build_vertex_adk_app(enable_tracing=True)

    env_vars = {
        "OPENAI_API_KEY": openai_key,
        "SMARTDESK_LLM_MODEL": os.getenv("SMARTDESK_LLM_MODEL", "openai/gpt-4o"),
        "GCP_CLOUD_TRACE_ENABLED": "true",
        "GOOGLE_CLOUD_PROJECT": project_id,
    }
    for opt_key in ("GITHUB_TOKEN", "GITHUB_REPO_OWNER", "GITHUB_REPO_NAME", "LANGSMITH_TRACING", "LANGSMITH_API_KEY", "LANGSMITH_PROJECT"):
        if os.getenv(opt_key):
            env_vars[opt_key] = os.getenv(opt_key)

    print(f"Deploying SmartDesk AI to Vertex AI Agent Engine ({project_id} / {location})...")
    remote_agent = agent_engines.create(
        agent_engine=adk_app,
        display_name="SmartDesk AI Operations Agent",
        description="NovaTech Solutions IT & HR Hybrid RAG + HITL Ticketing Agent (Google ADK)",
        requirements=[
            "google-adk>=2.0.0",
            "litellm",
            "openai",
            "chromadb",
            "rank-bm25",
            "pydantic",
            "python-dotenv",
            "requests",
            "opentelemetry-exporter-gcp-trace",
        ],
        extra_packages=["src", "data/knowledge_base"],
        env_vars=env_vars,
    )

    print("\nDeployment complete!")
    print(f"Resource Name: {remote_agent.resource_name}")
    print("Set VERTEX_AGENT_RESOURCE_NAME to this value when deploying the Cloud Run Streamlit UI.")


if __name__ == "__main__":
    deploy_to_vertex_agent_engine()
