
import pytest

from app.services.llm_response_service import (
    GroundedResponseValidationError,
    validate_customer_answer,
)


def make_context(rag_items=None):
    return {
        "language": "English",
        "current_customer_message": "Does the hotel have a swimming pool?",
        "confirmed_hotel": {
            "id": 7,
            "city_id": 3,
            "name": "Example Hotel",
            "city": "Alexandria",
        },
        "verified_database_facts": {},
        "retrieved_knowledge_evidence": {
            "status": "available" if rag_items else "not_retrieved",
            "items": rag_items or [],
        },
    }


def test_matching_rag_evidence_supports_hotel_pool_claim():
    context = make_context([
        {
            "text": "Example Hotel has a swimming pool.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "city_id": 3,
            "source_type": "hotel_profiles",
            "source_id": "42",
        }
    ])

    validate_customer_answer(
        "The hotel has a swimming pool.",
        context,
    )


def test_pool_claim_without_supporting_evidence_is_rejected():
    context = make_context()

    with pytest.raises(GroundedResponseValidationError):
        validate_customer_answer(
            "The hotel has a swimming pool.",
            context,
        )


def test_rag_price_does_not_replace_verified_pricing_results():
    context = make_context([
        {
            "text": "The room costs EGP 5000 per night.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "city_id": 3,
            "source_type": "hotel_profiles",
            "source_id": "42",
        }
    ])

    with pytest.raises(GroundedResponseValidationError):
        validate_customer_answer(
            "The room costs EGP 5000 per night.",
            context,
        )


def test_hotel_level_rag_does_not_support_room_specific_pool_claim():
    context = make_context([
        {
            "text": "Example Hotel has a swimming pool.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "city_id": 3,
            "source_type": "hotel_profiles",
            "source_id": "42",
            "kind": "hotel",
        }
    ])
    context["current_customer_message"] = (
        "Does the Deluxe Sea View room have a swimming pool?"
    )
    context["verified_database_facts"] = {
        "room_catalog": {
            "items": [
                {
                    "name": "Deluxe Sea View",
                    "verified_features": [],
                    "verified_details": {},
                }
            ]
        }
    }

    with pytest.raises(GroundedResponseValidationError):
        validate_customer_answer(
            "The Deluxe Sea View room has a swimming pool.",
            context,
        )


def test_rag_evidence_without_city_id_is_rejected():
    context = make_context([
        {
            "text": "Example Hotel has a swimming pool.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "source_type": "hotel_profiles",
            "source_id": "42",
        }
    ])

    with pytest.raises(GroundedResponseValidationError):
        validate_customer_answer(
            "The hotel has a swimming pool.",
            context,
        )


def test_rag_evidence_from_different_city_is_rejected():
    context = make_context([
        {
            "text": "Example Hotel has a swimming pool.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "city_id": 99,
            "source_type": "hotel_profiles",
            "source_id": "42",
        }
    ])

    with pytest.raises(GroundedResponseValidationError):
        validate_customer_answer(
            "The hotel has a swimming pool.",
            context,
        )


def test_room_specific_rag_evidence_supports_matching_room_pool_claim():
    context = make_context([
        {
            "text": "Deluxe Sea View room includes a swimming pool.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "city_id": 3,
            "source_type": "room_types",
            "source_id": "101",
            "room_id": 101,
            "kind": "room",
        }
    ])
    context["current_customer_message"] = (
        "Does the Deluxe Sea View room have a swimming pool?"
    )
    context["verified_database_facts"] = {
        "room_catalog": {
            "items": [
                {
                    "name": "Deluxe Sea View",
                    "verified_features": [],
                    "verified_details": {},
                }
            ]
        }
    }

    validate_customer_answer(
        "The Deluxe Sea View room has a swimming pool.",
        context,
    )


def test_room_rag_evidence_for_another_room_is_rejected():
    context = make_context([
        {
            "text": "Deluxe Park View room includes a swimming pool.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "city_id": 3,
            "source_type": "room_types",
            "source_id": "102",
            "room_id": 102,
            "kind": "room",
        }
    ])
    context["current_customer_message"] = (
        "Does the Deluxe Sea View room have a swimming pool?"
    )
    context["verified_database_facts"] = {
        "room_catalog": {
            "items": [
                {
                    "name": "Deluxe Sea View",
                    "verified_features": [],
                    "verified_details": {},
                }
            ]
        }
    }

    with pytest.raises(GroundedResponseValidationError):
        validate_customer_answer(
            "The Deluxe Sea View room has a swimming pool.",
            context,
        )
