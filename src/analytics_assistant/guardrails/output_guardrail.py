"""Output guardrail: sensitive-field masking and validator-approval enforcement."""

from __future__ import annotations

import re
from typing import Any

from analytics_assistant.config import (
    MASKED_IDENTIFIER_COLUMNS,
    MASKED_LOCATION_COLUMNS,
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{2,4}\)?[-.\s]?)\d{4,5}[-.\s]?\d{4}\b")


class OutputGuardrailError(RuntimeError):
    """Raised when unvalidated or disallowed output is requested for display."""


def mask_value(column_name: str, value: Any) -> Any:
    """Mask sensitive customer/seller identifiers and granular location values."""
    if value is None:
        return None

    col = column_name.strip().lower()
    personal_identifier = any(
        entity in col for entity in ("customer", "seller", "user", "person", "contact")
    )
    if col in MASKED_IDENTIFIER_COLUMNS or (
        personal_identifier and ("id" in col or "name" in col)
    ):
        text = str(value)
        suffix = text[-4:] if len(text) >= 4 else "****"
        return f"MASKED_ID_***{suffix}"

    if col in MASKED_LOCATION_COLUMNS or any(
        term in col for term in ("address", "street", "postal", "zipcode", "zip_code", "latitude", "longitude")
    ):
        return "[MASKED_LOCATION]"

    if "email" in col:
        return "[MASKED_EMAIL]"
    if "phone" in col or "telephone" in col:
        return "[MASKED_PHONE]"

    if isinstance(value, str):
        scrubbed = _EMAIL_RE.sub("[MASKED_EMAIL]", value)
        scrubbed = _PHONE_RE.sub("[MASKED_PHONE]", scrubbed)
        return scrubbed

    return value


def mask_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a new list of rows with all sensitive columns masked."""
    masked: list[dict[str, Any]] = []
    for row in rows:
        masked.append({col: mask_value(col, val) for col, val in row.items()})
    return masked


def ensure_validator_approved(approved: bool, feedback: str = "") -> None:
    """Block presentation if the Validator agent did not approve the result."""
    if not approved:
        detail = feedback.strip() or "Result failed independent validation."
        raise OutputGuardrailError(
            f"Output blocked by guardrail because Validator rejected the result: {detail}"
        )
