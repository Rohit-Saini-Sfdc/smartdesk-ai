"""
SmartDesk AI Agent Package.
Exports the Google ADK agent orchestrator, response models, tools container, and prompts.
"""

from .agent import (
    SmartDeskAgent,
    SmartDeskResponse,
    create_adk_agent,
    is_langsmith_enabled,
)
from .config import (
    FALLBACK_MODEL_PRESETS,
    MODEL_PRICING_PER_1M_TOKENS,
    PROVIDER_CATALOG,
    calculate_turn_cost_usd,
    get_default_fallback_model,
    get_default_provider_and_model,
    get_model_pricing,
    get_provider_credential_status,
    list_providers,
    parse_provider_and_model,
    resolve_model_string,
)
from .prompts import SLA_GUIDANCE, SMARTDESK_SYSTEM_INSTRUCTION
from .tools import SmartDeskTools

__all__ = [
    "SmartDeskAgent",
    "SmartDeskResponse",
    "SmartDeskTools",
    "create_adk_agent",
    "is_langsmith_enabled",
    "PROVIDER_CATALOG",
    "FALLBACK_MODEL_PRESETS",
    "MODEL_PRICING_PER_1M_TOKENS",
    "list_providers",
    "resolve_model_string",
    "parse_provider_and_model",
    "get_default_provider_and_model",
    "get_default_fallback_model",
    "get_model_pricing",
    "calculate_turn_cost_usd",
    "get_provider_credential_status",
    "SMARTDESK_SYSTEM_INSTRUCTION",
    "SLA_GUIDANCE",
]
