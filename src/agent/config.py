"""
Dynamic LLM Provider & Model Configuration Registry for SmartDesk AI.
Eliminates hardcoded model/provider strings and powers runtime Admin UI model
switching through Google ADK's LiteLlm connector.
"""

import os
from typing import Any, Dict, List, Optional, Tuple

PROVIDER_CATALOG: Dict[str, Dict[str, Any]] = {
    "OpenAI": {
        "prefix": "openai",
        "env_var": "OPENAI_API_KEY",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini"],
        "default_model": "gpt-4o",
        "notes": "Requires OPENAI_API_KEY in environment or session override.",
    },
    "Google Gemini": {
        "prefix": "gemini",
        "env_var": "GEMINI_API_KEY",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
        "default_model": "gemini-2.5-flash",
        "notes": "Requires GEMINI_API_KEY (Google AI Studio) in environment or session override.",
    },
    "Anthropic Claude": {
        "prefix": "anthropic",
        "env_var": "ANTHROPIC_API_KEY",
        "models": [
            "claude-3-7-sonnet-20250219",
            "claude-3-5-sonnet-20241022",
            "claude-3-5-haiku-20241022",
        ],
        "default_model": "claude-3-7-sonnet-20250219",
        "notes": "Requires ANTHROPIC_API_KEY in environment or session override.",
    },
    "Vertex AI (GCP)": {
        "prefix": "vertex_ai",
        "env_var": "GOOGLE_CLOUD_PROJECT",
        "models": ["gemini-2.5-pro", "gemini-2.5-flash"],
        "default_model": "gemini-2.5-flash",
        "notes": "Uses GCP Application Default Credentials + GOOGLE_CLOUD_PROJECT.",
    },
    "Ollama (Local)": {
        "prefix": "ollama_chat",
        "env_var": None,
        "models": ["llama3.1", "qwen2.5:14b", "mistral"],
        "default_model": "llama3.1",
        "notes": "Connects to local Ollama runtime (http://localhost:11434) with no API key.",
    },
    "Custom LiteLLM": {
        "prefix": "",
        "env_var": None,
        "models": [],
        "default_model": "openai/gpt-4o",
        "notes": "Enter any LiteLLM-compatible '<provider>/<model>' identifier.",
    },
}


def resolve_model_string(provider: str, model_id: str) -> str:
    """Build a canonical LiteLLM model string without double-prefixing."""
    clean_model = (model_id or "").strip()
    if not clean_model:
        spec = PROVIDER_CATALOG.get(provider, PROVIDER_CATALOG["OpenAI"])
        clean_model = spec["default_model"]

    if "/" in clean_model:
        return clean_model

    spec = PROVIDER_CATALOG.get(provider)
    if spec and spec.get("prefix"):
        return f"{spec['prefix']}/{clean_model}"
    return clean_model


def parse_provider_and_model(full_model_name: str) -> Tuple[str, str]:
    """Infer UI provider display name and short model ID from a LiteLLM model string."""
    raw = (full_model_name or "openai/gpt-4o").strip()
    if "/" in raw:
        prefix, short_model = raw.split("/", 1)
        for prov_name, spec in PROVIDER_CATALOG.items():
            if spec.get("prefix") == prefix:
                return prov_name, short_model
        return "Custom LiteLLM", raw
    return "OpenAI", raw


def get_default_provider_and_model() -> Tuple[str, str]:
    """Read default provider and model from environment variables with safe fallback."""
    env_model = os.getenv("SMARTDESK_LLM_MODEL", "").strip()
    env_provider = os.getenv("SMARTDESK_LLM_PROVIDER", "").strip()

    if env_model:
        if "/" in env_model:
            return parse_provider_and_model(env_model)
        if env_provider in PROVIDER_CATALOG:
            return env_provider, env_model
        return "OpenAI", env_model

    if env_provider in PROVIDER_CATALOG:
        return env_provider, PROVIDER_CATALOG[env_provider]["default_model"]

    return "OpenAI", "gpt-4o"


def get_provider_credential_status(
    provider: str,
    session_api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Check whether required credentials for the selected provider are configured."""
    spec = PROVIDER_CATALOG.get(provider, {})
    env_var = spec.get("env_var")

    if not env_var:
        return {"ready": True, "source": "none_required", "env_var": None}

    if session_api_key and session_api_key.strip():
        return {"ready": True, "source": "session_override", "env_var": env_var}

    env_val = os.getenv(env_var, "").strip()
    if env_val and not env_val.startswith("mock_"):
        return {"ready": True, "source": "environment", "env_var": env_var}

    return {"ready": False, "source": "missing", "env_var": env_var}


def list_providers() -> List[str]:
    """Return ordered list of supported LLM provider display names."""
    return list(PROVIDER_CATALOG.keys())
