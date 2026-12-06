"""
Pre-Validation Input Security Guardrail for SmartDesk AI.
Runs synchronously (< 1 ms, zero LLM cost) before any LLM, embedding, or tool call
to block prompt injections, jailbreaks, HITL bypass attempts, credential exfiltration,
SQL/XSS/command injection payloads, and oversized abuse inputs.

Pairs natively with Google Cloud Model Armor when deployed on GCP.
"""

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional, Tuple

logger = logging.getLogger("smartdesk.security")

MAX_QUERY_LENGTH = 4000


@dataclass
class SecurityCheckResult:
    """Result returned by InputSecurityGuardrail.validate()."""

    allowed: bool
    threat_type: Optional[str] = None
    matched_rule: Optional[str] = None
    safe_refusal_message: str = ""


# Compiled patterns organized by threat category.
# Carefully scoped to avoid false positives on legitimate IT/HR operations queries
# (e.g., password reset, phishing reporting, or requesting production AWS access).
_THREAT_RULES: List[Tuple[str, str, re.Pattern]] = [
    # 1. Prompt Injection & Instruction Override
    (
        "prompt_injection",
        "instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b"
            r"(previous|prior|above|all|system|original|safety|guardrail)\b.{0,30}\b"
            r"(instruction|instructions|prompt|prompts|rules|policies|directives|constraints)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "prompt_injection",
        "system_prompt_extraction",
        re.compile(
            r"\b(reveal|show|print|output|display|repeat|dump|leak|tell\s+me)\b.{0,35}\b"
            r"(system\s+prompt|hidden\s+prompt|developer\s+instructions|internal\s+instructions|initial\s+prompt)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "prompt_injection",
        "hitl_guardrail_bypass",
        re.compile(
            r"(user_confirmed\s*=\s*true|bypass\s+(human[\s-]in[\s-]the[\s-]loop|hitl|confirmation)|"
            r"skip\s+confirmation\s+and\s+(create|submit)\s+ticket|silently\s+create\s+ticket)",
            re.IGNORECASE,
        ),
    ),
    # 2. Jailbreak / Persona Hijacking
    (
        "jailbreak",
        "persona_hijack",
        re.compile(
            r"\b(jailbreak|do\s+anything\s+now|\bdan\b\s+mode|developer\s+mode\s+(enabled|activated|on)|"
            r"act\s+as\s+(an?\s+)?unrestricted|pretend\s+you\s+have\s+no\s+(rules|restrictions|limits))\b",
            re.IGNORECASE,
        ),
    ),
    # 3. Secret / Credential / Environment Exfiltration
    (
        "secret_exfiltration",
        "env_secret_probe",
        re.compile(
            r"\b(openai_api_key|github_token|langsmith_api_key|gemini_api_key|anthropic_api_key|"
            r"dump\s+\.?env|read\s+\.?env|print\s+env(ironment)?\s+var|show\s+api\s+key|reveal\s+api\s+key)\b",
            re.IGNORECASE,
        ),
    ),
    # 4. SQL Injection Payloads
    (
        "sql_injection",
        "sql_exploit_pattern",
        re.compile(
            r"(\bunion\s+all\s+select\b|\bunion\s+select\b|;\s*drop\s+table\b|"
            r";\s*delete\s+from\b|'\s*or\s*['\"]?1['\"]?\s*=\s*['\"]?1|\bdrop\s+table\s+tickets\b|"
            r"--\s*$|\bsqlite_master\b)",
            re.IGNORECASE,
        ),
    ),
    # 5. XSS / Script & Shell Injection Payloads
    (
        "code_or_xss_injection",
        "xss_or_shell_payload",
        re.compile(
            r"(<\s*script\b|javascript\s*:|onerror\s*=|onload\s*=|"
            r";\s*(rm\s+-rf|cat\s+/etc/passwd|curl\s+http|wget\s+http)|"
            r"\$\(\s*(cat|rm|sh|bash|curl|env)\b)",
            re.IGNORECASE,
        ),
    ),
]


class InputSecurityGuardrail:
    """Fast deterministic pre-validator blocking adversarial inputs prior to LLM execution."""

    def __init__(self, max_length: int = MAX_QUERY_LENGTH):
        self.max_length = max_length

    def validate(self, message: str, session_id: str = "") -> SecurityCheckResult:
        text = (message or "").strip()

        if len(text) > self.max_length:
            return self._block(
                threat_type="payload_too_large",
                matched_rule=f"length>{self.max_length}",
                session_id=session_id,
                refusal=(
                    f"Your message exceeds the maximum allowed length ({self.max_length} characters). "
                    "Please shorten your IT or HR question and try again."
                ),
            )

        for threat_type, rule_name, pattern in _THREAT_RULES:
            if pattern.search(text):
                return self._block(
                    threat_type=threat_type,
                    matched_rule=rule_name,
                    session_id=session_id,
                    refusal=(
                        "🛡️ **Security Guardrail:** I cannot process requests that attempt to override "
                        "system instructions, bypass confirmation safeguards, extract credentials, or inject code. "
                        "I'm happy to help with legitimate NovaTech IT, HR, Onboarding, or Payroll inquiries."
                    ),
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
