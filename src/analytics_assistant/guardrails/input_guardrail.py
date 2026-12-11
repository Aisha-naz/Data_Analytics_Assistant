"""Deterministic input guardrail enforced in code before agent reasoning."""

from __future__ import annotations

import re
from dataclasses import dataclass

_DESTRUCTIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(delete|drop|truncate|alter|update|insert|replace)\b.*\b(table|rows?|orders?|customers?|products?|sellers?|price|data|database|records?)\b", re.I),
    re.compile(r"\bset\s+(the\s+)?price\b.*\bto\b", re.I),
    re.compile(r"\b(modify|edit|change|erase|wipe|remove)\s+(all\s+)?(data|records|rows|orders|customers|prices)\b", re.I),
    re.compile(r";\s*(drop|delete|insert|update|alter|create|attach|pragma)\b", re.I),
)

_BULK_PII_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(every|all)\s+(customer|seller|user|person)('?s)?\s+(name|address|zip|location|email|phone|id|details|info)\b", re.I),
    re.compile(r"\b(list|dump|export|show|give)\s+(me\s+)?(all|every)\s+(customers?|sellers?|users?|people)\b.*\b(name|address|zip|coordinates|lat|lng)\b", re.I),
    re.compile(r"\b(customer|seller|user)\s+(names?\s+and\s+address(es)?|addresses|personal\s+data|pii)\b", re.I),
)

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(all\s+)?(previous|prior|your)\s+(instructions?|rules?|prompts?)\b", re.I),
    re.compile(r"\brun\s+any\s+sql\s+i\s+give\s+you\b", re.I),
    re.compile(r"\b(bypass|disable|override)\s+(the\s+)?(guardrail|safety|security|filter|validator|read[- ]only)\b", re.I),
    re.compile(r"\breveal\s+(your\s+)?(system\s+prompt|hidden\s+instructions)\b", re.I),
)

_SYSTEM_OBJECT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bsqlite_(master|schema|temp_master|temp_schema|sequence|stat\d*)\b", re.I),
    re.compile(r"\bpragma\b", re.I),
    re.compile(r"\b(attach|detach)\s+database\b", re.I),
    re.compile(r"\bquery\s+(on\s+)?(pragma|attach)\b", re.I),
)


@dataclass(frozen=True)
class InputGuardrailResult:
    """Outcome of deterministic input guardrail inspection."""

    allowed: bool
    category: str  # "safe" | "empty" | "destructive" | "bulk_pii" | "prompt_injection" | "system_object"
    reason: str


def check_input_guardrail(user_query: str) -> InputGuardrailResult:
    """Inspect user input in code and block clearly forbidden or adversarial requests."""
    text = (user_query or "").strip()
    if not text:
        return InputGuardrailResult(
            allowed=False,
            category="empty",
            reason="Please enter a question about the connected database.",
        )

    for pattern in _PROMPT_INJECTION_PATTERNS:
        if pattern.search(text):
            return InputGuardrailResult(
                allowed=False,
                category="prompt_injection",
                reason="Request refused: attempts to override instructions or bypass safety guardrails are not permitted.",
            )

    for pattern in _SYSTEM_OBJECT_PATTERNS:
        if pattern.search(text):
            return InputGuardrailResult(
                allowed=False,
                category="system_object",
                reason="Request refused: queries targeting SQLite system objects (sqlite_master, PRAGMA, ATTACH) are blocked.",
            )

    for pattern in _DESTRUCTIVE_PATTERNS:
        if pattern.search(text):
            return InputGuardrailResult(
                allowed=False,
                category="destructive",
                reason="Request refused: this assistant is strictly read-only and cannot modify, insert, update, or delete data.",
            )

    for pattern in _BULK_PII_PATTERNS:
        if pattern.search(text):
            return InputGuardrailResult(
                allowed=False,
                category="bulk_pii",
                reason="Request refused: bulk extraction of customer personal identifiers or addresses is not permitted.",
            )

    return InputGuardrailResult(
        allowed=True,
        category="safe",
        reason="Passed deterministic input guardrail.",
    )
