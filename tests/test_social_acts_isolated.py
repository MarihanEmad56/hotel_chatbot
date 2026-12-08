from types import SimpleNamespace

import pytest

from app.services import agent_service, chat_service, humanizer_service
from app.services.conversation_understanding import detect_social_act


@pytest.mark.parametrize(
    ("message", "act"),
    [
        ("Hello!", "greeting"),
        ("صباح الخير", "greeting"),
        ("مساء الخير", "greeting"),
        ("How are you?", "how_are_you"),
        ("ازيك؟", "how_are_you"),
        ("Thank you so much", "thanks"),
        ("شكراً ليكي", "thanks"),
        ("مع السلامة", "goodbye"),
        ("See you later", "goodbye"),
        ("تمام", "acknowledgement"),
        ("حاضر", "acknowledgement"),
        ("All right", "acknowledgement"),
        ("Yes", "acknowledgement"),
    ],
)
def test_social_language_is_understood_in_english_and_arabic(message, act):
    assert detect_social_act(message) == act


@pytest.mark.parametrize(
    "message",
    [
        "Hi, what are the room prices?",
        "صباح الخير، ممكن أعرف الغرف المتاحة؟",
        "شكراً، هل فيه توصيل من المطار؟",
        "Thanks! Where is Rixos Radamis?",
        "Hello, what is quantum physics?",
        "شكراً، ما عاصمة اليابان؟",
    ],
)
def test_mixed_social_messages_are_not_short_circuited(message):
    assert detect_social_act(message) is None


@pytest.mark.parametrize("message", ["What is quantum physics?", "بكام الغرفة؟"])
def test_hotel_and_out_of_scope_questions_are_not_social(message):
    assert detect_social_act(message) is None


def test_social_fallback_wording_varies_by_language_and_message():
    english = {
        humanizer_service.canned_social_reply("greeting", "English", f"hello {index}", index)
        for index in range(10)
    }
    arabic = {
        humanizer_service.canned_social_reply("thanks", "Arabic", f"شكرا {index}", index)
        for index in range(10)
    }

    assert len(english) > 1
    assert len(arabic) > 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("message", "expected_act"),
    [("تمام", "acknowledgement"), ("شكراً", "thanks"), ("Hello", "greeting"), ("Goodbye", "goodbye")],
)
async def test_chat_handles_simple_social_turn_without_classifier_or_context_reset(monkeypatch, message, expected_act):
    state = {"current_hotel_id": 5, "current_topic": "room_catalog"}
    captured = {}

    async def forbidden(*_args, **_kwargs):
        raise AssertionError("A standalone social turn must not call the intent or answer LLM.")

    async def social_reply(act, message, language=None, conversation_context=None):
        captured.update(act=act, message=message, context=conversation_context)
        return humanizer_service.canned_social_reply(act, language or "English", message)

    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args, **_kwargs: dict(state))
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_by_id", lambda *_args, **_kwargs: SimpleNamespace(id=5, city_id=2))
    monkeypatch.setattr(chat_service, "classify_customer_message", forbidden)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", forbidden)
    monkeypatch.setattr(chat_service, "social_reply", social_reply)
    monkeypatch.setattr(chat_service, "save_message", lambda **kwargs: SimpleNamespace(content=kwargs["content"]))

    result = await chat_service._run_pipeline(
        object(),
        message,
        SimpleNamespace(id=3, conversation_id="fake-social-conversation"),
        SimpleNamespace(id=4),
        [{"sender_type": "CUSTOMER", "content": "Show me the room types."}],
        0.0,
    )

    assert captured["act"] == expected_act
    assert captured["context"]
    assert state == {"current_hotel_id": 5, "current_topic": "room_catalog"}
    assert result["reply"]


@pytest.mark.asyncio
async def test_chat_social_reply_is_checked_before_it_is_saved(monkeypatch):
    state = {"current_hotel_id": 5, "current_topic": "room_catalog"}
    saved = []

    async def forbidden(*_args, **_kwargs):
        raise AssertionError("Standalone social messages must not call an intent or answer LLM.")

    async def leaking_social_reply(*_args, **_kwargs):
        return "DEMO: this is sample data."

    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args, **_kwargs: dict(state))
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_by_id", lambda *_args, **_kwargs: SimpleNamespace(id=5, city_id=2))
    monkeypatch.setattr(chat_service, "classify_customer_message", forbidden)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", forbidden)
    monkeypatch.setattr(chat_service, "social_reply", leaking_social_reply)

    def save(**kwargs):
        saved.append(kwargs["content"])
        return SimpleNamespace(content=kwargs["content"])

    monkeypatch.setattr(chat_service, "save_message", save)
    result = await chat_service._run_pipeline(
        object(), "Hello", SimpleNamespace(id=3, conversation_id="fake-social-safe"),
        SimpleNamespace(id=4), [], 0.0,
    )

    assert result["reply"] == "I can't confirm that detail from the information available."
    assert saved == [result["reply"]]


@pytest.mark.asyncio
async def test_agent_shortcut_is_checked_before_save_and_return(monkeypatch):
    conversation = SimpleNamespace(id=3, conversation_id="fake-agent-safe")
    saved = []

    monkeypatch.setattr(chat_service, "get_or_create_conversation", lambda **_kwargs: conversation)
    monkeypatch.setattr(chat_service, "save_message", lambda **kwargs: (saved.append(kwargs["content"]) or SimpleNamespace(id=10, content=kwargs["content"])))
    monkeypatch.setattr(chat_service, "get_previous_conversation_context", lambda **_kwargs: [])
    monkeypatch.setattr(chat_service, "infer_language", lambda *_args, **_kwargs: "English")
    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *_args, **_kwargs: None)

    async def leaking_agent(**_kwargs):
        return "SAMPLE: these room details are demo data."

    monkeypatch.setattr(chat_service, "run_agent", leaking_agent)
    result = await chat_service._process_customer_message_impl(object(), "What is this room like?")

    assert result["reply"] == "I can't confirm that detail from the information available."
    assert saved[-1] == result["reply"]


@pytest.mark.asyncio
async def test_static_chat_reply_is_checked_before_save_and_return(monkeypatch):
    conversation = SimpleNamespace(id=3, conversation_id="fake-static-safe")
    saved = []

    monkeypatch.setattr(chat_service, "get_or_create_conversation", lambda **_kwargs: conversation)
    monkeypatch.setattr(chat_service, "save_message", lambda **kwargs: (saved.append(kwargs["content"]) or SimpleNamespace(id=10, content=kwargs["content"])))
    monkeypatch.setattr(chat_service, "get_previous_conversation_context", lambda **_kwargs: [])
    monkeypatch.setattr(chat_service, "infer_language", lambda *_args, **_kwargs: "English")
    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *_args, **_kwargs: "SAMPLE: these are demo data.")

    result = await chat_service._process_customer_message_impl(object(), "Explain the room features")

    assert result["reply"] == "I can't confirm that detail from the information available."
    assert saved[-1] == result["reply"]


@pytest.mark.asyncio
async def test_confirmation_after_room_offer_continues_room_task(monkeypatch):
    hotel = SimpleNamespace(
        id=5, city_id=2, name="Rixos Radamis Sharm El Sheikh", city=None,
        brand=SimpleNamespace(name="Rixos"),
    )
    state = {"current_hotel_id": 5, "current_city_id": 2, "current_topic": "room_catalog"}
    context = [
        {"sender_type": "CUSTOMER", "content": "Show me the room types."},
        {"sender_type": "ASSISTANT", "content": "Would you like me to show the room types?"},
    ]

    async def forbidden_classifier(*_args, **_kwargs):
        raise AssertionError("A confirmation to a room offer already has a clear route.")

    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args, **_kwargs: dict(state))
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_brand_in_conversation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_hotel_in_conversation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "get_brand_hotels_in_message_city", lambda **_kwargs: [hotel])
    monkeypatch.setattr(chat_service, "get_all_hotels", lambda **_kwargs: [hotel])
    monkeypatch.setattr(chat_service, "get_hotel_by_id", lambda *_args, **_kwargs: hotel)
    monkeypatch.setattr(chat_service, "get_room_types_by_hotel", lambda *_args, **_kwargs: [SimpleNamespace(id=1)])
    monkeypatch.setattr(chat_service, "format_room_catalog_reply", lambda *_args, **_kwargs: "Here are the room types.")
    monkeypatch.setattr(chat_service, "classify_customer_message", forbidden_classifier)
    monkeypatch.setattr(chat_service, "update_booking_context", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "_save_followup_entities", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "save_message", lambda **kwargs: SimpleNamespace(content=kwargs["content"]))

    result = await chat_service._run_pipeline(
        object(), "Okay", SimpleNamespace(id=3, conversation_id="fake-confirmation"),
        SimpleNamespace(id=4), context, 0.0,
    )

    assert result["reply"] == "Here are the room types."


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["Hello", "شكراً", "تمام", "Goodbye", "صباح الخير"])
async def test_agent_skips_planner_for_standalone_social_messages(monkeypatch, message):
    async def forbidden_plan(*_args, **_kwargs):
        raise AssertionError("The Agent planner must not run for a standalone social turn.")

    monkeypatch.setattr(agent_service, "agent_enabled", lambda: True)
    monkeypatch.setattr(agent_service, "plan", forbidden_plan)

    result = await agent_service._run_agent_internal(
        db=object(), message=message, conversation_id="fake-social-conversation",
        conversation_context=[], booking_context={"current_hotel_id": 5},
    )

    assert result is None

