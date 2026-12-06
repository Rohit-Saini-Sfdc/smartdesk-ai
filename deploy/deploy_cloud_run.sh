#!/usr/bin/env bash
# =============================================================================
# Deployment Script: Deploy SmartDesk AI Streamlit Web App to Google Cloud Run
# Part 2 of the Enterprise Split Architecture (Vertex AI Agent Engine + Cloud Run)
#
# Prerequisites:
#   1. gcloud auth login && gcloud config set project <PROJECT_ID>
#   2. Create secrets in Google Secret Manager:
#        - OPENAI_API_KEY
#        - GITHUB_TOKEN (optional, for persistent GitHub Issues ticketing)
#        - LANGSMITH_API_KEY (optional)
# =============================================================================
set -euo pipefail

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT before running}"
REGION="${GOOGLE_CLOUD_LOCATION:-us-central1}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-smartdesk-ai-web}"
VERTEX_RESOURCE="${VERTEX_AGENT_RESOURCE_NAME:-}"
GH_OWNER="${GITHUB_REPO_OWNER:-}"
GH_REPO="${GITHUB_REPO_NAME:-}"

ENV_VARS="GCP_CLOUD_TRACE_ENABLED=true,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},SMARTDESK_LLM_MODEL=openai/gpt-4o,VERTEX_AGENT_RESOURCE_NAME=${VERTEX_RESOURCE}"
SECRETS="OPENAI_API_KEY=OPENAI_API_KEY:latest"

# Wire shared GitHub Issues ticketing store across Cloud Run (Tab 2) & Vertex AI Agent Engine (Tab 1)
if [[ -n "${GH_OWNER}" && -n "${GH_REPO}" ]]; then
  ENV_VARS="${ENV_VARS},GITHUB_REPO_OWNER=${GH_OWNER},GITHUB_REPO_NAME=${GH_REPO}"
  SECRETS="${SECRETS},GITHUB_TOKEN=GITHUB_TOKEN:latest"
fi

echo "Deploying ${SERVICE_NAME} to Cloud Run (${PROJECT_ID} / ${REGION})..."

gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --region "${REGION}" \
  --project "${PROJECT_ID}" \
  --allow-unauthenticated \
  --port 8501 \
  --memory 2Gi \
  --cpu 2 \
  --min-instances 0 \
  --max-instances 5 \
  --set-env-vars "${ENV_VARS}" \
  --set-secrets "${SECRETS}"

echo "Cloud Run deployment finished."
