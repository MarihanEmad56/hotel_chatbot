import pytest
from sqlalchemy import select

from app.database.models import HotelProperty
from app.services import chat_service
from app.services.booking_context_service import update_booking_context
from app.services.conversation_service import create_conversation
from app.services.room_service import get_room_types_by_hotel


@pytest.fixture
def rixos_radamis(db):
    return db.scalar(select(HotelProperty).where(HotelProperty.name == "Rixos Radamis Sharm El Sheikh"))


def test_best_room_is_recognized_as_a_recommendation_not_a_catalog_request():
    assert chat_service.is_room_recommendation_request("إيه أفضل غرفة عندكم؟")
    assert chat_service.is_room_recommendation_request("إيه أفضل غرفة لعائلة من 4 أفراد؟")
    assert chat_service.is_room_recommendation_request("عايز غرفة واسعة وإطلالتها على جنينة")
    assert not chat_service.is_room_recommendation_request("اعرض أنواع الغرف")


@pytest.mark.asyncio
async def test_unqualified_best_room_compares_recorded_facts_then_asks_one_question(db, rixos_radamis, monkeypatch):
    observed = {}

    async def capture_fallback(**kwargs):
        observed.update(kwargs)
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", capture_fallback)
    rooms = get_room_types_by_hotel(db, rixos_radamis.id)
    reply = await chat_service._room_recommendation_reply(
        db, rixos_radamis, rooms, "إيه أفضل غرفة عندكم؟", "Arabic", None, [],
    )

    assert "??? 4 ?????" in reply
    assert "SAMPLE" not in reply and "indicative" not in reply.casefold()
    assert all(room.property_id == rixos_radamis.id for room in rooms)
    assert observed["force_model"] is True
    assert all(row["hotel"].id == rixos_radamis.id for row in observed["room_results"])


@pytest.mark.asyncio
async def test_family_of_four_recommendation_only_uses_rooms_with_recorded_capacity(db, rixos_radamis, monkeypatch):
    observed = {}

    async def capture_fallback(**kwargs):
        observed.update(kwargs)
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", capture_fallback)
    rooms = get_room_types_by_hotel(db, rixos_radamis.id)
    reply = await chat_service._room_recommendation_reply(
        db, rixos_radamis, rooms, "إيه أفضل غرفة لعائلة من 4 أفراد؟", "Arabic", None, [],
    )

    eligible = [room for room in rooms if room.max_occupancy is not None and room.max_occupancy >= 4]
    assert eligible
    included = [row["room_type"] for row in observed["room_results"]]
    assert included and all(room.max_occupancy >= 4 for room in included)
    assert all(room.property_id == rixos_radamis.id for room in included)
    assert any(room.name in reply for room in included)
    assert "4" in reply
    assert "SAMPLE" not in reply and "indicative" not in reply.casefold()


@pytest.mark.asyncio
@pytest.mark.parametrize(("message", "check"), [
    ("عايز غرفة بإطلالة بحرية حلوة", lambda r: r.view_type is not None and "sea" in r.view_type.casefold()),
    ("عايز غرفة على الجنينة", lambda r: r.view_type is not None and any(v in r.view_type.casefold() for v in ("garden", "park"))),
    ("عايز جناح بمسبح خاص", lambda r: r.has_private_pool is True or r.pool_access_type == "PRIVATE_POOL"),
    ("عايز غرفة فيها بلكونة", lambda r: r.has_balcony is True or any("balcony" in v.casefold() for v in chat_service._room_feature_values(r))),
])
async def test_requested_room_features_are_applied_as_hard_filters(db, rixos_radamis, monkeypatch, message, check):
    observed = {}

    async def capture_fallback(**kwargs):
        observed.update(kwargs)
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", capture_fallback)
    hotel = rixos_radamis
    if "مسبح خاص" in message:
        hotel = db.scalar(select(HotelProperty).where(HotelProperty.name == "Club Privé by Rixos Sharm El Sheikh"))
    rooms = get_room_types_by_hotel(db, hotel.id)
    await chat_service._room_recommendation_reply(
        db, hotel, rooms, message, "Arabic", None, [],
    )

    selected = [row["room_type"] for row in observed["room_results"]]
    assert selected
    assert all(room.property_id == hotel.id and check(room) for room in selected)


def test_recommendation_followup_is_limited_to_the_saved_room_shortlist():
    assert chat_service.is_room_recommendation_followup(
        "طب أنهى واحدة فيهم فيها بلكونة؟",
        {"current_topic": "room_recommendation", "last_room_type_ids": [5, 9]},
    )
    assert not chat_service.is_room_recommendation_followup(
        "طب أنهى واحدة فيهم فيها بلكونة؟",
        {"current_topic": "room_catalog", "last_room_type_ids": [5, 9]},
    )


@pytest.mark.asyncio
async def test_best_room_turn_uses_active_hotel_even_if_classifier_says_branch_list(db, rixos_radamis, monkeypatch):
    conversation = create_conversation(db)
    update_booking_context(db, conversation.conversation_id, {"current_hotel_id": rixos_radamis.id})
    observed = {}

    async def classifier(**kwargs):
        return {"intent": "HOTEL_BRANCH_LIST", "category": "HOTEL", "language": "Arabic", "hotel_reference": "CURRENT"}

    async def capture_grounded(**kwargs):
        observed.update(kwargs)
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "classify_customer_message", classifier)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", capture_grounded)
    result = await chat_service.process_customer_message(
        db=db, message="إيه أفضل غرفة عندكم؟", conversation_id=conversation.conversation_id,
    )

    assert observed["hotel"].id == rixos_radamis.id
    assert observed["additional_data"]["answer_type"] == "room_recommendation"
    assert observed["force_model"] is True
    assert "أبرز الخيارات" in result["reply"]
