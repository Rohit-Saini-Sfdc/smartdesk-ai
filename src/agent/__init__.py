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
from .prompts import SLA_GUIDANCE, SMARTDESK_SYSTEM_INSTRUCTION
from .tools import SmartDeskTools

__all__ = [
    "SmartDeskAgent",
    "SmartDeskResponse",
    "SmartDeskTools",
    "create_adk_agent",
    "is_langsmith_enabled",
    "SMARTDESK_SYSTEM_INSTRUCTION",
    "SLA_GUIDANCE",
]
