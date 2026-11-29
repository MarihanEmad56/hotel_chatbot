import json

import pytest

from app.services.llm_context_service import build_customer_response_context
from app.services.llm_response_service import (
    GroundedResponseValidationError,
    validate_customer_answer,
)


def test_sample_hotel_facts_are_marked_for_customer_qualification():
    serialized = build_customer_response_context(
        customer_message="Tell me about the hotel",
        hotel={
            "id": 1,
            "name": "Example Property",
            "data_status": "SAMPLE",
            "profile_data_status": "SAMPLE",
        },
    )

    context = json.loads(serialized)
    assert context["sample_data_present"] is True


def test_sample_facts_cannot_be_presented_without_qualification():
    context = {
        "language": "English",
        "current_customer_message": "What is the hotel like?",
        "sample_data_present": True,
        "verified_database_facts": {},
    }

    with pytest.raises(GroundedResponseValidationError, match="indicative"):
        validate_customer_answer("It has a pool and several restaurants.", context)


def test_sample_facts_allow_customer_safe_qualification():
    context = {
        "language": "English",
        "current_customer_message": "What is the hotel like?",
        "sample_data_present": True,
        "verified_database_facts": {},
    }

    validate_customer_answer(
        "These indicative details should be confirmed with the hotel.", context
    )
