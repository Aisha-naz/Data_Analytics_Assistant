"""Unit tests for output masking and validator approval gating."""

import pytest

from analytics_assistant.guardrails.output_guardrail import (
    OutputGuardrailError,
    ensure_validator_approved,
    mask_rows,
)


def test_mask_rows_redacts_identifiers_and_locations() -> None:
    raw = [
        {
            "customer_id": "cust_00123",
            "customer_unique_id": "uniq_cust_9876",
            "seller_id": "seller_0042",
            "customer_zip_code_prefix": 1310,
            "geolocation_lat": -23.5505,
            "geolocation_lng": -46.6333,
            "customer_state": "SP",
            "review_comment_message": "Call me at +55 11 98765-4321 or user@example.com",
            "revenue": 250.5,
        }
    ]
    masked = mask_rows(raw)
    row = masked[0]
    assert row["customer_id"].startswith("MASKED_ID_***")
    assert "0123" in row["customer_id"]
    assert row["customer_unique_id"].startswith("MASKED_ID_***")
    assert row["seller_id"].startswith("MASKED_ID_***")
    assert row["customer_zip_code_prefix"] == "[MASKED_LOCATION]"
    assert row["geolocation_lat"] == "[MASKED_LOCATION]"
    assert row["geolocation_lng"] == "[MASKED_LOCATION]"
    assert row["customer_state"] == "SP"
    assert "[MASKED_EMAIL]" in row["review_comment_message"]
    assert "[MASKED_PHONE]" in row["review_comment_message"]
    assert row["revenue"] == 250.5


def test_unvalidated_output_blocked() -> None:
    with pytest.raises(OutputGuardrailError):
        ensure_validator_approved(False, "Empty rows caused by wrong filter")

    # Should not raise when approved
    ensure_validator_approved(True, "Looks accurate")
