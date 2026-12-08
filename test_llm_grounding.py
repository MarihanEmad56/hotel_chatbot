import json
from types import SimpleNamespace

import pytest

from app.services.llm_context_service import build_customer_response_context
from app.services.llm_response_service import (
    GroundedResponseValidationError,
    customer_safe_fallback,
    validate_customer_answer,
)


def test_customer_context_redacts_only_internal_description_and_preserves_fields():
    room = {
        "name": "Club Superior Room",
        "description": "DEMO DATA - Room specifications must be verified with the hotel.",
        "accommodation_type": "ROOM",
        "max_adults": 2,
    }
    context = json.loads(build_customer_response_context(
        customer_message="What room types are listed?",
        conversation_history=[
            {"sender_type": "CUSTOMER", "content": "Tell me about Rixos Montaza Alexandria"},
            {"sender_type": "ASSISTANT", "content": "It has a private pool."},
        ],
        hotel={"id": 1, "name": "Rixos Montaza Alexandria", "brand": "Rixos", "city": "Alexandria"},
        room_results=[{"room_type": room, "availability": None, "prices": [], "features": []}],
    ))

    assert context["confirmed_hotel"]["name"] == "Rixos Montaza Alexandria"
    assert context["relevant_conversation_history"] == [
        {"role": "customer", "message": "Tell me about Rixos Montaza Alexandria"},
        {"role": "assistant", "message": "It has a private pool."},
    ]
    record = context["verified_database_facts"]["room_catalog"]["items"][0]
    assert record["name"] == "Club Superior Room"
    assert record["details_status"] == "from_database"
    assert record["verified_details"] == {
        "accommodation_type": "ROOM",
        "max_adults": 2,
    }
    assert "demo data" not in json.dumps(context).casefold()
    assert context["verified_database_facts"]["pricing"]["status"] == "unknown"
    assert context["verified_database_facts"]["availability"]["status"] == "unknown"


def test_previous_assistant_private_pool_claim_is_not_verified_evidence():
    context = json.loads(build_customer_response_context(
        customer_message="Does the room have a private pool?",
        conversation_history=[
            {"sender_type": "ASSISTANT", "content": "It has a private pool."},
        ],
        hotel={"id": 1, "name": "Rixos Montaza Alexandria", "brand": "Rixos", "city": "Alexandria"},
        room_results=[{
            "room_type": {"name": "Club Superior Room"},
            "availability": None,
            "prices": [],
            "features": [],
        }],
    ))

    assert context["relevant_conversation_history"] == [
        {"role": "assistant", "message": "It has a private pool."},
    ]
    assert context["verified_database_facts"]["room_catalog"]["items"][0]["verified_features"] == []
    with pytest.raises(GroundedResponseValidationError, match="unverified facility or room feature"):
        validate_customer_answer("It has a private pool.", context)


@pytest.mark.parametrize("answer", [
    "The room is available for booking.",
    "This room costs EGP 4,000 per night.",
    "The hotel has a private pool.",
    "There is a 20% discount this week.",
    "Check-in is at 3 PM.",
    "These specifications are demo data.",
    "This is sample data.",
    "Those room details are test data.",
    "These prices are experimental estimates.",
    "The displayed values are synthetic data.",
    "هذه البيانات تجريبية.",
    "المواصفات دي تجريبية.",
    "الأسعار المعروضة بيانات اختبار.",
    "هذه المعلومات ديمو.",
])
def test_unverified_factual_claims_are_rejected(answer):
    context = {
        "verified_database_facts": {
            "availability": {"status": "unknown"},
            "pricing": {"status": "unknown"},
            "hotel_facilities": {"status": "unknown", "items": []},
            "room_catalog": {"status": "confirmed", "items": []},
            "promotions": {"status": "unknown", "items": []},
            "hotel_policies": {"status": "unknown", "items": []},
        },
    }
    with pytest.raises(GroundedResponseValidationError):
        validate_customer_answer(answer, context)


@pytest.mark.parametrize("answer", [
    "The database lists Club Superior Room; date availability is not confirmed.",
    "I couldn't confirm a private pool feature in the room records.",
    "I don't have confirmed prices for those dates yet.",
    "I don't have confirmed information about promotions or cancellation terms.",
])
def test_natural_unknown_statements_are_allowed(answer):
    context = {
        "verified_database_facts": {
            "availability": {"status": "unknown"},
            "pricing": {"status": "unknown"},
            "hotel_facilities": {"status": "unknown", "items": []},
            "room_catalog": {"status": "confirmed", "items": []},
            "promotions": {"status": "unknown", "items": []},
            "hotel_policies": {"status": "unknown", "items": []},
        },
    }
    validate_customer_answer(answer, context)


@pytest.mark.parametrize("answer", [
    "Please test another wording.",
    "You can sample the menu before choosing.",
    "The demo starts after you select a date.",
])
def test_ordinary_test_sample_and_demo_words_are_not_provenance_disclosures(answer):
    validate_customer_answer(answer, {"verified_database_facts": {}})


@pytest.mark.parametrize("language", ["English", "Arabic"])
def test_customer_safe_fallback_is_safe_and_idempotent(language):
    safe = customer_safe_fallback("SAMPLE: these are demo data.", language)
    assert customer_safe_fallback(safe, language) == safe


def test_room_catalog_language_does_not_claim_date_availability():
    context = {
        "task": "room_catalog",
        "current_customer_message": "What room types are listed?",
        "verified_database_facts": {
            "room_catalog": {"status": "confirmed", "items": [{"name": "Club Superior Room", "verified_features": [], "availability": {"result": None}}]},
            "availability": {"status": "unknown"},
        },
    }
    validate_customer_answer("The room types listed include Club Superior Room.", context)
    with pytest.raises(GroundedResponseValidationError, match="availability"):
        validate_customer_answer("Club Superior Room is available for booking.", context)


def test_backend_hotel_catalog_requires_all_listed_names():
    context = {
        "current_customer_message": "Which hotels do you have?",
        "verified_database_facts": {
            "hotel_catalog": {"status": "confirmed", "items": [{"name": "Hotel One"}, {"name": "Hotel Two"}]},
        },
    }
    with pytest.raises(GroundedResponseValidationError, match="omitted"):
        validate_customer_answer("We have Hotel One.", context)


def test_qualified_database_no_match_is_not_claimed_as_physical_absence():
    context = {
        "task": "room_catalog",
        "verified_database_facts": {
            "room_feature_query": {"requested_feature": "Private Pool", "status": "no_confirmed_matches"},
            "room_catalog": {"status": "unknown", "items": []},
            "hotel_facilities": {"status": "unknown", "items": []},
        },
    }
    validate_customer_answer(
        "There are no matching room records in the database for a Private Pool.",
        context,
    )
    with pytest.raises(GroundedResponseValidationError, match="unverified facility"):
        validate_customer_answer("The hotel has no Private Pool rooms.", context)


def test_feature_qualifier_must_be_present_in_backend_records():
    context = {
        "verified_database_facts": {
            "room_catalog": {"items": [{
                "name": "Premium Room Beach Access",
                "verified_features": [{"name": "Beach Access"}],
                "verified_details": {},
            }]},
            "hotel_facilities": {"items": []},
        },
    }
    with pytest.raises(GroundedResponseValidationError, match="qualifier"):
        validate_customer_answer(
            "Premium Room Beach Access has direct access to the beach.",
            context,
        )


def test_room_details_follow_up_must_be_honest_when_specs_are_unknown():
    context = {
        "task": "room_catalog",
        "current_customer_message": "Could you tell me more about those rooms?",
        "verified_database_facts": {
            "room_catalog": {"specifications_status": "unknown", "items": []},
        },
    }
    with pytest.raises(GroundedResponseValidationError, match="specifications"):
        validate_customer_answer("Would you like to know more about a specific room?", context)
    validate_customer_answer(
        "The room specifications are not confirmed in the records. Which type interests you?",
        context,
    )


@pytest.mark.parametrize("answer", [
    "Hello! The rate depends on your dates.",
    "Certainly, the rate depends on your dates.",
    "Of course, the rate depends on your dates.",
])
def test_follow_up_response_cannot_repeat_greeting_or_filler(answer):
    with pytest.raises(GroundedResponseValidationError, match="greeting"):
        validate_customer_answer(answer, {
            "relevant_conversation_history": [{"role": "customer", "message": "What rooms?"}],
            "verified_database_facts": {},
        })


def test_first_response_may_use_a_greeting():
    validate_customer_answer("Hello! The hotel offers these listed rooms.", {
        "relevant_conversation_history": [],
        "verified_database_facts": {},
    })


def test_missing_price_follow_up_must_request_dates_and_adults():
    context = {
        "backend_result_metadata": {
            "search_type": "price",
            "missing_fields": ["check_in", "check_out", "adults"],
        },
        "verified_database_facts": {},
    }
    with pytest.raises(GroundedResponseValidationError, match="dates"):
        validate_customer_answer("I can check that. How many adults will be staying?", context)
    with pytest.raises(GroundedResponseValidationError, match="adult count"):
        validate_customer_answer("What are your check-in and check-out dates?", context)
    validate_customer_answer(
        "What are your check-in and check-out dates, and how many adults will be staying?",
        context,
    )


def test_response_language_must_follow_latest_message_language():
    with pytest.raises(GroundedResponseValidationError, match="requested Arabic"):
        validate_customer_answer("The listed rooms are Club Superior Room.", {"language": "Arabic"})
    with pytest.raises(GroundedResponseValidationError, match="included Arabic"):
        validate_customer_answer("الغرف المسجلة هي Club Superior Room.", {"language": "English"})
    validate_customer_answer("الغرف المسجلة هي Club Superior Room.", {"language": "Arabic"})


def test_room_feature_details_must_disclose_unconfirmed_features():
    context = {
        "language": "English",
        "current_customer_message": "Explain the first room.",
        "verified_database_facts": {
            "room_catalog": {
                "items": [{
                    "name": "Club Superior Room",
                    "verified_features": [],
                    "verified_details": {"max_adults": 2},
                }],
            },
        },
    }
    with pytest.raises(GroundedResponseValidationError, match="features are unconfirmed"):
        validate_customer_answer("Club Superior Room accommodates up to 2 adults.", context)
    validate_customer_answer(
        "Club Superior Room accommodates up to 2 adults; its specific room features are not confirmed.",
        context,
    )
