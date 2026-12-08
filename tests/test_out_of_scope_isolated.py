import json
from types import SimpleNamespace

import pytest

from app.services import agent_service, chat_guard_service, chat_service


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("How much does the stay cost?", "HOTEL_PRICE_INQUIRY"),
        ("Can I book a room?", "HOTEL_GENERAL_INQUIRY"),
        ("Does the hotel have a pool?", "HOTEL_FACILITY_INQUIRY"),
        ("Does the hotel have a restaurant?", "HOTEL_FACILITY_INQUIRY"),
        ("Is airport pickup offered?", "HOTEL_TRANSPORTATION_INQUIRY"),
    ],
)
def test_local_understanding_keeps_hotel_services_in_scope(message, intent):
    result = chat_guard_service._safe_local_classification(message)
    assert result["category"] == "HOTEL"
    assert result["intent"] == intent


@pytest.mark.parametrize(
    "message",
    [
        "What is quantum entanglement?",
        "Who won the football match?",
        "Write a poem about a hotel room.",
        "ما عاصمة اليابان؟",
    ],
)
def test_clear_unrelated_questions_are_out_of_scope(message):
    result = chat_guard_service._safe_local_classification(message)
    assert result["category"] == "OUT_OF_SCOPE"
    assert result["intent"] == "GENERAL_QUESTION"


def test_ambiguous_message_stays_unclear():
    result = chat_guard_service._safe_local_classification("Hmm")
    assert result["category"] == "UNCLEAR"
    assert result["intent"] == "UNCLEAR_INTENT"


@pytest.mark.asyncio
async def test_classifier_recovers_clear_hotel_request_from_out_of_scope_label(monkeypatch):
    async def misclassify_as_out_of_scope(**_kwargs):
        return json.dumps({
            "intent": "GENERAL_QUESTION",
            "category": "OUT_OF_SCOPE",
            "language": "English",
            "hotel_reference": "NONE",
        })

    monkeypatch.setattr(chat_guard_service, "generate_response", misclassify_as_out_of_scope)
    result = await chat_guard_service.classify_customer_message("How much does a stay at Rixos cost?")

    assert result["category"] == "HOTEL"
    assert result["intent"] == "HOTEL_PRICE_INQUIRY"


@pytest.mark.asyncio
async def test_classifier_uses_hotel_context_for_followup_and_keeps_unrelated_question_out_of_scope(monkeypatch):
    async def out_of_scope(**_kwargs):
        return json.dumps({
            "intent": "GENERAL_QUESTION",
            "category": "OUT_OF_SCOPE",
            "language": "English",
            "hotel_reference": "NONE",
        })

    monkeypatch.setattr(chat_guard_service, "generate_response", out_of_scope)
    prior_hotel_context = [
        {"sender_type": "CUSTOMER", "content": "Tell me about this hotel's rooms."},
        {"sender_type": "ASSISTANT", "content": "The hotel has several room types."},
    ]

    followup = await chat_guard_service.classify_customer_message("And what about the price?", prior_hotel_context)
    unrelated = await chat_guard_service.classify_customer_message("What is quantum entanglement?", prior_hotel_context)
    short_followup = await chat_guard_service.classify_customer_message("Why?", prior_hotel_context)
    independent_question = await chat_guard_service.classify_customer_message("Why is the sky blue?", prior_hotel_context)

    assert followup["category"] == "HOTEL"
    assert followup["intent"] == "HOTEL_PRICE_INQUIRY"
    assert followup["hotel_reference"] == "CURRENT"
    assert unrelated["category"] == "OUT_OF_SCOPE"
    assert short_followup["category"] == "HOTEL"
    assert independent_question["category"] == "OUT_OF_SCOPE"


def test_out_of_scope_fallback_varies_and_stays_within_hotel_scope():
    replies = {
        chat_service.generate_guard_reply("GENERAL_QUESTION", "English", f"unrelated topic {index}")
        for index in range(12)
    }

    assert len(replies) > 1
    assert all("Rixos" in reply or "hotel" in reply for reply in replies)


@pytest.mark.asyncio
async def test_chat_routes_out_of_scope_to_redirect_without_hotel_lookup(monkeypatch):
    async def classify(*, message, conversation_context):
        return {
            "intent": "GENERAL_QUESTION",
            "category": "OUT_OF_SCOPE",
            "language": "English",
            "hotel_reference": "NONE",
        }

    seen = {}

    async def redirect(**kwargs):
        seen.update(kwargs)
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", redirect)
    monkeypatch.setattr(chat_service, "generate_hotel_information_reply", redirect)
    monkeypatch.setattr(chat_service, "save_message", lambda **kwargs: SimpleNamespace(content=kwargs["content"]))

    result = await chat_service._run_pipeline(
        object(),
        "What is quantum entanglement?",
        SimpleNamespace(id=7, conversation_id="fake-conversation"),
        SimpleNamespace(id=9),
        [],
        0.0,
    )

    assert seen["additional_data"] == {"response_type": "out_of_scope_redirect"}
    assert "Rixos" in result["reply"] or "hotel" in result["reply"]


@pytest.mark.asyncio
async def test_agent_bypasses_planner_for_clear_unrelated_question(monkeypatch):
    async def forbidden_plan(*_args, **_kwargs):
        raise AssertionError("The Agent must pass clear out-of-scope requests to Chat.")

    monkeypatch.setattr(agent_service, "agent_enabled", lambda: True)
    monkeypatch.setattr(agent_service, "detect_social_act", lambda _message: None)
    monkeypatch.setattr(agent_service, "pipeline_owns", lambda *_args: False)
    monkeypatch.setattr(agent_service, "plan", forbidden_plan)

    result = await agent_service._run_agent_internal(
        db=object(),
        message="What is quantum entanglement?",
        conversation_id="fake-conversation",
        conversation_context=[],
        booking_context={},
    )

    assert result is None
    assert "clearly about a topic outside Rixos hotels" in agent_service.PLANNER_SYSTEM

