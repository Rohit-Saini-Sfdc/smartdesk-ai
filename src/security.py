"""
Pre-Validation Input Security Guardrail for SmartDesk AI.
Runs synchronously (< 1 ms, zero LLM cost) before any LLM, embedding, or tool call
to block prompt injections, jailbreaks, HITL bypass attempts, credential exfiltration,
SQL/XSS/command injection payloads, and oversized abuse inputs.

Rules are externalized in `config/security_rules.yaml` (overridable via
SMARTDESK_SECURITY_RULES_PATH) so security/ops teams can add, tune, or toggle rules
without modifying Python code. Pairs natively with Google Cloud Model Armor on GCP.
"""

import json
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger("smartdesk.security")

DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "security_rules.yaml"
MAX_QUERY_LENGTH = 4000

DEFAULT_REFUSAL_MESSAGE = (
    "🛡️ **Security Guardrail:** I cannot process requests that attempt to override "
    "system instructions, bypass confirmation safeguards, extract credentials, or inject code. "
    "I'm happy to help with legitimate NovaTech IT, HR, Onboarding, or Payroll inquiries."
)

DEFAULT_PAYLOAD_TOO_LARGE_MESSAGE = (
    "Your message exceeds the maximum allowed length ({max_length} characters). "
    "Please shorten your IT or HR question and try again."
)

_REGEX_FLAG_MAP: Dict[str, int] = {
    "IGNORECASE": re.IGNORECASE,
    "DOTALL": re.DOTALL,
    "MULTILINE": re.MULTILINE,
    "ASCII": re.ASCII,
}


@dataclass
class SecurityCheckResult:
    """Result returned by InputSecurityGuardrail.validate()."""

    allowed: bool
    threat_type: Optional[str] = None
    matched_rule: Optional[str] = None
    safe_refusal_message: str = ""


@dataclass
class CompiledSecurityRule:
    """Single compiled threat-detection rule loaded from YAML."""

    name: str
    threat_type: str
    pattern: re.Pattern
    description: str = ""
    refusal_message: Optional[str] = None


def _parse_regex_flags(flag_names: Optional[List[str]]) -> int:
    flags = 0
    for name in flag_names or ["IGNORECASE"]:
        flag_val = _REGEX_FLAG_MAP.get(str(name).strip().upper(), 0)
        flags |= flag_val
    return flags


class InputSecurityGuardrail:
    """
    Fast deterministic pre-validator blocking adversarial inputs prior to LLM execution.
    Loads and pre-compiles threat rules from `config/security_rules.yaml` (or a custom
    path via `rules_path` / `SMARTDESK_SECURITY_RULES_PATH`).
    """

    def __init__(
        self,
        max_length: Optional[int] = None,
        rules_path: Optional[str | Path] = None,
    ):
        env_path = os.getenv("SMARTDESK_SECURITY_RULES_PATH", "").strip()
        if rules_path is not None:
            self.rules_path = Path(rules_path)
        elif env_path:
            self.rules_path = Path(env_path)
        else:
            self.rules_path = DEFAULT_RULES_PATH

        self._max_length_override = max_length
        self.max_length: int = max_length if max_length is not None else MAX_QUERY_LENGTH
        self.rules_version: str = "1.0"
        self.default_refusal_message: str = DEFAULT_REFUSAL_MESSAGE
        self.payload_too_large_message: str = DEFAULT_PAYLOAD_TOO_LARGE_MESSAGE
        self.rules: List[CompiledSecurityRule] = []
        self.reload_rules()

    def reload_rules(self) -> int:
        """Load and pre-compile all enabled rules from the configured YAML file."""
        compiled: List[CompiledSecurityRule] = []
        yaml_max_length = MAX_QUERY_LENGTH
        default_refusal = DEFAULT_REFUSAL_MESSAGE
        too_large_msg = DEFAULT_PAYLOAD_TOO_LARGE_MESSAGE
        version = "1.0"

        if not self.rules_path.exists():
            logger.warning(
                "Security rules YAML not found at %s; no YAML threat rules loaded.",
                self.rules_path,
            )
        else:
            try:
                with open(self.rules_path, "r", encoding="utf-8") as fh:
                    data = yaml.safe_load(fh) or {}

                version = str(data.get("version", "1.0"))
                if isinstance(data.get("max_query_length"), int) and data["max_query_length"] > 0:
                    yaml_max_length = data["max_query_length"]
                if data.get("default_refusal_message"):
                    default_refusal = str(data["default_refusal_message"]).strip()
                if data.get("payload_too_large_message"):
                    too_large_msg = str(data["payload_too_large_message"]).strip()

                for raw_rule in data.get("rules") or []:
                    if not isinstance(raw_rule, dict):
                        continue
                    if not raw_rule.get("enabled", True):
                        continue
                    rule_name = str(raw_rule.get("name", "")).strip()
                    threat_type = str(raw_rule.get("threat_type", "")).strip()
                    pattern_str = raw_rule.get("pattern")
                    if not rule_name or not threat_type or not pattern_str:
                        logger.warning("Skipping incomplete security rule entry: %s", raw_rule)
                        continue
                    try:
                        regex_flags = _parse_regex_flags(raw_rule.get("flags"))
                        compiled.append(
                            CompiledSecurityRule(
                                name=rule_name,
                                threat_type=threat_type,
                                pattern=re.compile(str(pattern_str), regex_flags),
                                description=str(raw_rule.get("description", "")).strip(),
                                refusal_message=(
                                    str(raw_rule["refusal_message"]).strip()
                                    if raw_rule.get("refusal_message")
                                    else None
                                ),
                            )
                        )
                    except re.error as exc:
                        logger.error(
                            "Invalid regex in security rule '%s' (%s): %s",
                            rule_name,
                            self.rules_path,
                            exc,
                        )
            except Exception as exc:
                logger.error("Failed to parse security rules YAML %s: %s", self.rules_path, exc)

        self.rules_version = version
        self.max_length = (
            self._max_length_override
            if self._max_length_override is not None
            else yaml_max_length
        )
        self.default_refusal_message = default_refusal
        self.payload_too_large_message = too_large_msg
        self.rules = compiled
        return len(self.rules)

    def get_rules_summary(self) -> Dict[str, Any]:
        """Return a non-sensitive summary of loaded YAML security rules for diagnostics/UI."""
        return {
            "rules_path": str(self.rules_path),
            "version": self.rules_version,
            "max_length": self.max_length,
            "active_rule_count": len(self.rules),
            "rules": [
                {
                    "name": r.name,
                    "threat_type": r.threat_type,
                    "description": r.description,
                }
                for r in self.rules
            ],
        }

    def validate(self, message: str, session_id: str = "") -> SecurityCheckResult:
        text = (message or "").strip()

        if len(text) > self.max_length:
            return self._block(
                threat_type="payload_too_large",
                matched_rule=f"length>{self.max_length}",
                session_id=session_id,
                refusal=self.payload_too_large_message.format(max_length=self.max_length),
            )

        for rule in self.rules:
            if rule.pattern.search(text):
                return self._block(
                    threat_type=rule.threat_type,
                    matched_rule=rule.name,
                    session_id=session_id,
                    refusal=rule.refusal_message or self.default_refusal_message,
                )

        return SecurityCheckResult(allowed=True)

    def _block(
        self,
        threat_type: str,
        matched_rule: str,
        session_id: str,
        refusal: str,
    ) -> SecurityCheckResult:
        # Structured JSON security audit event for GCP Cloud Logging / Security Command Center
        logger.warning(
            json.dumps(
                {
                    "event": "smartdesk_security_block",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "session_id": session_id,
                    "threat_type": threat_type,
                    "matched_rule": matched_rule,
                }
            )
        )
        return SecurityCheckResult(
            allowed=False,
            threat_type=threat_type,
            matched_rule=matched_rule,
            safe_refusal_message=refusal,
        )
