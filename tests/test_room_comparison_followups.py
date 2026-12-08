import asyncio

from app.services import chat_service
from app.services.booking_context_service import get_booking_context, update_booking_context
from app.services.conversation_service import create_conversation
from app.services.chat_message_service import save_message
from app.services.hotel_service import get_all_hotels, get_hotel_by_name
from app.services.room_service import get_room_types_by_hotel


ROOM_NAMES = (
    "Deluxe Room Park View (Nariman)",
    "Deluxe Suite Park View",
)


def _room_by_name(rooms, name):
    return next(room for room in rooms if room.name == name)


def test_room_catalog_then_colloquial_plural_features_followup_uses_all_saved_types(db):
    hotel = get_hotel_by_name(db, "Rixos Radamis Sharm El Sheikh")
    rooms = get_room_types_by_hotel(db, hotel.id)
    conversation = create_conversation(db)
    update_booking_context(db, conversation.conversation_id, {
        "current_hotel_id": hotel.id,
        "last_room_type_ids": [room.id for room in rooms],
        "current_topic": "room_catalog",
    })

    reply = asyncio.run(chat_service.generate_room_reply(
        db=db,
        hotel=hotel,
        language="Arabic",
        message="\u0645\u0645\u064a\u0632\u0627\u062a\u0647\u0645 \u0625\u064a\u0647\u061f",
        conversation_context=[
            {"sender_type": "CUSTOMER", "content": "\u0627\u0639\u0631\u0636 \u0623\u0646\u0648\u0627\u0639 \u0627\u0644\u063a\u0631\u0641"},
            {"sender_type": "ASSISTANT", "content": "\u0623\u0646\u0648\u0627\u0639 \u0627\u0644\u063a\u0631\u0641"},
        ],
        conversation_id=conversation.conversation_id,
    ))

    assert all(room.name in reply for room in rooms)
    assert "\u062a\u0641\u0627\u0635\u064a\u0644 \u0623\u0646\u0648\u0627\u0639 \u0627\u0644\u063a\u0631\u0641" in reply
    assert "\u0627\u0644\u0645\u0633\u0627\u062d\u0629" in reply
    assert "\u062a\u062c\u0631\u064a\u0628\u064a\u0629" in reply


def test_selected_room_pair_survives_feature_followups_and_explanation(db, monkeypatch):
    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    assert hotel is not None
    rooms = get_room_types_by_hotel(db, hotel.id)
    selected = [_room_by_name(rooms, name) for name in ROOM_NAMES]
    conversation = create_conversation(db)
    captured = []

    async def use_grounded_fallback(fallback_reply, **kwargs):
        captured.append(kwargs)
        return fallback_reply

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_grounded_fallback)
    turns = [
        "إيه الفرق بين Deluxe Room Park View (Nariman) وDeluxe Suite Park View؟",
        "ممكن تشرح لي المميزات؟",
        "مميزات الغرفتين دول اشرحهم بالتفصيل",
        "الاتنين",
    ]
    history = []
    replies = []

    for turn_index, turn in enumerate(turns):
        reply = asyncio.run(chat_service.generate_room_reply(
            db=db,
            hotel=hotel,
            language="Arabic",
            message=turn,
            conversation_context=history,
            conversation_id=conversation.conversation_id,
        ))
        replies.append(reply)
        history.extend([
            {"sender_type": "CUSTOMER", "content": turn},
            {"sender_type": "ASSISTANT", "content": reply},
        ])
        call = captured[-1]
        assert {item["room_type"].id for item in call["room_results"]} == {room.id for room in selected}, (turn_index, turn, reply, call)
        assert len(call["room_results"]) == 2, (turn_index, turn, reply)

    for reply in replies:
        assert all(name in reply for name in ROOM_NAMES)
        assert "واي فاي" in reply or "مميزات الغرف المسجلة" in reply
        assert "إفطار" not in reply
    assert "المميزات المشتركة" in replies[0]
    assert "قائمة جميع" not in replies[-1]
    assert all(room.name not in replies[-1] for room in rooms if room.name not in ROOM_NAMES)
    assert "المساحة" in replies[0]
    assert "السعة القصوى" in replies[0]


def test_direct_feature_question_is_scoped_to_named_room_and_explained_in_arabic(db, monkeypatch):
    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    room = _room_by_name(get_room_types_by_hotel(db, hotel.id), "Deluxe Suite Park View")
    living_area = next(
        (link.feature for link in room.feature_links
         if link.feature and link.feature.code == "LIVING_AREA" and link.is_available),
        None,
    )
    assert living_area is not None
    conversation = create_conversation(db)
    captured = {}

    async def use_grounded_fallback(fallback_reply, **kwargs):
        captured.update(kwargs)
        return fallback_reply

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_grounded_fallback)
    reply = asyncio.run(chat_service.generate_room_reply(
        db=db,
        hotel=hotel,
        language="Arabic",
        message="يعني إيه Separate Living Area في Deluxe Suite Park View؟",
        conversation_context=[],
        conversation_id=conversation.conversation_id,
    ))

    assert [item["room_type"].id for item in captured["room_results"]] == [room.id]
    assert "منطقة معيشة منفصلة" in reply
    assert "مساحة جلوس منفصلة" in reply
    assert "مميزات الغرف المسجلة في" not in reply


def test_direct_feature_question_keeps_english_when_user_asks_in_english(db, monkeypatch):
    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    room = _room_by_name(get_room_types_by_hotel(db, hotel.id), "Deluxe Suite Park View")
    conversation = create_conversation(db)
    captured = {}

    async def use_grounded_fallback(fallback_reply, **kwargs):
        captured.update(kwargs)
        return fallback_reply

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_grounded_fallback)
    reply = asyncio.run(chat_service.generate_room_reply(
        db=db,
        hotel=hotel,
        language="English",
        message="What does Separate Living Area mean in Deluxe Suite Park View?",
        conversation_context=[],
        conversation_id=conversation.conversation_id,
    ))

    assert [item["room_type"].id for item in captured["room_results"]] == [room.id]
    assert "Separate Living Area" in reply
    assert "separate" in reply.casefold() or "living" in reply.casefold()


def test_feature_followup_phrases_are_understood_as_room_explanations():
    from app.services.chat_service import (
        is_room_explanation_followup,
        is_room_feature_listing_request,
        is_room_selection_reference,
    )

    context = {"current_topic": "room_comparison", "last_room_type_ids": [21, 22]}
    assert is_room_feature_listing_request("\u0645\u0645\u064a\u0632\u0627\u062a\u0647\u0645 \u0625\u064a\u0647\u061f")
    catalog_context = {"current_topic": "room_catalog", "last_room_type_ids": [21, 22]}
    assert is_room_explanation_followup("\u0647\u0645", catalog_context)
    assert is_room_explanation_followup("\u062f\u064a", catalog_context)
    assert is_room_explanation_followup("\u0643\u0644 \u0648\u0627\u062d\u062f\u0629 \u0641\u064a\u0647\u0645", catalog_context)
    assert is_room_feature_listing_request("ممكن تشرح لي المميزات؟")
    assert is_room_feature_listing_request("مميزات الغرفتين دول اشرحهم بالتفصيل")
    assert is_room_selection_reference("الاتنين")
    assert is_room_explanation_followup("الاتنين", context)


def test_branch_location_question_ignores_stale_room_context_and_uses_current_brand(db, monkeypatch):
    montaza = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    conversation = create_conversation(db)
    update_booking_context(db, conversation.conversation_id, {
        "current_hotel_id": montaza.id,
        "current_topic": "room_details",
    })
    expected_branches = [
        hotel for hotel in get_all_hotels(db)
        if hotel.brand and hotel.brand.name.casefold() == montaza.brand.name.casefold()
    ]

    classifier_calls = []

    async def classify_as_branch_list(message, conversation_context=None):
        classifier_calls.append((message, conversation_context))
        return {
            "intent": "HOTEL_BRANCH_LIST",
            "category": "HOTEL",
            "language": "Arabic",
            "hotel_reference": "CURRENT",
        }

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_as_branch_list)
    result = asyncio.run(chat_service.process_customer_message(
        db=db,
        message="فين فروعكم في مصر؟",
        conversation_id=conversation.conversation_id,
    ))

    assert len(expected_branches) > 1
    assert classifier_calls and classifier_calls[0][0] == "فين فروعكم في مصر؟"
    assert all(hotel.name in result["reply"] for hotel in expected_branches)
    assert "العنوان:" not in result["reply"]


def test_llm_classifier_supports_semantic_branch_list_intent(monkeypatch):
    from app.services import chat_guard_service

    observed = {}

    async def return_branch_intent(prompt, system_message=None, response_format=None):
        observed.update(prompt=prompt, system=system_message)
        return '{"intent":"HOTEL_BRANCH_LIST","category":"HOTEL","language":"Arabic","hotel_reference":"CURRENT"}'

    monkeypatch.setattr(chat_guard_service, "generate_response", return_branch_intent)
    classification = asyncio.run(chat_guard_service.classify_customer_message(
        message="انتوا موجودين فين غير هنا؟",
        conversation_context=[
            {"sender_type": "CUSTOMER", "content": "معلومات عن Rixos Montaza Alexandria"},
            {"sender_type": "ASSISTANT", "content": "Rixos Montaza Alexandria"},
        ],
    ))

    assert classification["intent"] == "HOTEL_BRANCH_LIST"
    assert "Rixos Montaza Alexandria" in observed["prompt"]
    assert "HOTEL_BRANCH_LIST" in observed["system"]


def test_branch_answer_resumes_pending_room_price_for_city_and_room(db, monkeypatch):
    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    conversation = create_conversation(db)
    save_message(db, conversation, "CUSTOMER", "I want information about Rixos hotels.")
    save_message(db, conversation, "ASSISTANT", "Rixos is the hotel brand we were discussing.")
    classifications = [
        {"intent": "HOTEL_PRICE_INQUIRY", "category": "HOTEL",
         "language": "English", "hotel_reference": "NONE"},
        {"intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
         "language": "Arabic", "hotel_reference": "NONE"},
    ]

    async def classifier_misses_followup(message, conversation_context=None):
        return classifications.pop(0)

    monkeypatch.setattr(chat_service, "classify_customer_message", classifier_misses_followup)
    first = asyncio.run(chat_service.process_customer_message(
        db=db,
        message="What is the price of One Bedroom Bungalow?",
        conversation_id=conversation.conversation_id,
    ))
    assert "Which branch" in first["reply"]
    assert get_booking_context(db, conversation.conversation_id).get("pending_intent") == "HOTEL_PRICE_INQUIRY"

    result = asyncio.run(chat_service.process_customer_message(
        db=db,
        message="اسكندرية One Bedroom Bungalow",
        conversation_id=conversation.conversation_id,
    ))

    assert "One Bedroom Bungalow" in result["reply"]
    assert any(ord(char) == 0x062a for char in result["reply"])  # Arabic sample marker says "experimental"
    assert "السلام عليكم" not in result["reply"]
    assert get_booking_context(db, conversation.conversation_id).get("pending_intent") is None
