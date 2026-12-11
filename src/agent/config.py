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
        "models": ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-pro", "gemini-2.5-flash"],
        "default_model": "gemini-3.5-flash-lite",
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
        "models": ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-2.5-pro", "gemini-2.5-flash"],
        "default_model": "gemini-3.5-flash-lite",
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


# Published reference pricing per 1,000,000 tokens (USD) for FinOps cost transparency.
# Keyed by lowercase model suffix (matched longest-first) so provider prefixes work seamlessly.
MODEL_PRICING_PER_1M_TOKENS: Dict[str, Dict[str, float]] = {
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60},
    "gpt-4.1": {"input": 2.00, "output": 8.00},
    "gemini-3.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gemini-3.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.5-flash": {"input": 0.15, "output": 0.60},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "claude-3-7-sonnet": {"input": 3.00, "output": 15.00},
    "claude-3-5-sonnet": {"input": 3.00, "output": 15.00},
    "claude-3-5-haiku": {"input": 0.80, "output": 4.00},
    "text-embedding-3-small": {"input": 0.02, "output": 0.00},
}

FALLBACK_MODEL_PRESETS: List[str] = [
    "None (Disabled)",
    "openai/gpt-4o-mini",
    "openai/gpt-4.1-mini",
    "gemini/gemini-3.5-flash-lite",
    "anthropic/claude-3-5-haiku-20241022",
    "ollama_chat/llama3.1",
]


def get_default_fallback_model() -> Optional[str]:
    """Return configured secondary fallback LiteLLM model string, defaulting to openai/gpt-4o-mini."""
    raw = os.getenv("SMARTDESK_FALLBACK_LLM_MODEL", "openai/gpt-4o-mini").strip()
    if not raw or raw.lower() in ("none", "disabled", "false", "off"):
        return None
    return raw


def get_model_pricing(model_name: str) -> Dict[str, float]:
    """Lookup per-1M-token input/output USD rates for any LiteLLM model identifier."""
    low = (model_name or "").strip().lower()
    if low.startswith("ollama"):
        return {"input": 0.0, "output": 0.0}

    short = low.split("/", 1)[1] if "/" in low else low
    # Longest key match first so 'gpt-4o-mini' matches before 'gpt-4o'
    for key in sorted(MODEL_PRICING_PER_1M_TOKENS.keys(), key=len, reverse=True):
        if key in short:
            return MODEL_PRICING_PER_1M_TOKENS[key]

    # Conservative default rate for unknown cloud models
    return {"input": 1.00, "output": 4.00}


def calculate_turn_cost_usd(
    model_name: str,
    input_tokens: int,
    output_tokens: int,
    embedding_tokens: int = 0,
) -> Dict[str, Any]:
    """
    Calculate transparent per-query/per-task USD cost breakdown across LLM input,
    LLM output, and optional dense embedding tokens.
    """
    rates = get_model_pricing(model_name)
    emb_rate = MODEL_PRICING_PER_1M_TOKENS["text-embedding-3-small"]["input"]

    input_cost = (max(0, input_tokens) / 1_000_000.0) * rates["input"]
    output_cost = (max(0, output_tokens) / 1_000_000.0) * rates["output"]
    embedding_cost = (max(0, embedding_tokens) / 1_000_000.0) * emb_rate
    total_cost = input_cost + output_cost + embedding_cost

    return {
        "model": model_name,
        "input_tokens": max(0, input_tokens),
        "output_tokens": max(0, output_tokens),
        "embedding_tokens": max(0, embedding_tokens),
        "total_tokens": max(0, input_tokens) + max(0, output_tokens) + max(0, embedding_tokens),
        "input_rate_per_1m": rates["input"],
        "output_rate_per_1m": rates["output"],
        "llm_cost_usd": round(input_cost + output_cost, 6),
        "embedding_cost_usd": round(embedding_cost, 6),
        "total_cost_usd": round(total_cost, 6),
    }
