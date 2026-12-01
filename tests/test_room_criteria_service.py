import asyncio
import json
from types import SimpleNamespace

from app.services import room_criteria_service as criteria


def room(**updates):
    values = {
        "id": 1,
        "name": "Deluxe Room",
        "bed_type": "1 King Bed",
        "bedroom_count": 1,
        "bathroom_count": 1,
        "view_type": "Sea View",
        "has_balcony": True,
        "has_terrace": False,
        "has_living_area": True,
        "has_dining_area": False,
        "has_kitchenette": False,
        "has_private_pool": True,
        "pool_access_type": "PRIVATE_POOL",
        "max_occupancy": 3,
        "max_adults": 2,
        "max_children": 1,
        "room_size_sqm": 55,
        "feature_links": [],
        "indoor_amenities": [],
        "outdoor_amenities": [],
        "family_features": [],
        "distinguishing_features": [],
        "included_services": [],
        "description": None,
        "description_ar": None,
        "comparison_description": None,
        "comparison_description_ar": None,
        "pool_access_details": None,
        "pool_access_details_ar": None,
        "accessibility_information": None,
        "smoking_policy": None,
    }
    values.update(updates)
    return SimpleNamespace(**values)


def criterion(field, value, operator="eq"):
    return {"field": field, "operator": operator, "value": value, "label": field}


def test_bed_count_never_confuses_beds_with_bedrooms_or_king_with_twins():
    king = room(bed_type="1 King Bed", bedroom_count=2)
    twins = room(id=2, name="Twin Room", bed_type="2 Twin Beds", bedroom_count=1)
    compound = room(id=3, bed_type="1 King Bed in Main Bedroom and Twin Beds in Second Bedroom")
    assert criteria._physical_bed_count(king.bed_type) == 1
    assert criteria._physical_bed_count(twins.bed_type) == 2
    assert criteria._physical_bed_count(compound.bed_type) == 3
    assert criteria.evaluate_room_criteria([king], [criterion("bed_count", 2)]) == {
        "matches": [], "unknown": [], "alternatives": [king]
    }
    assert criteria.evaluate_room_criteria([twins], [criterion("bed_count", 2)]) == {
        "matches": [twins], "unknown": [], "alternatives": []
    }
    assert criteria.evaluate_room_criteria([king, twins], [criterion("bed_type", "King Bed")])["matches"] == [king]
    assert criteria.evaluate_room_criteria([king, twins], [criterion("bed_type", "Twin Beds")])["matches"] == [twins]
    assert criteria.evaluate_room_criteria([king], [criterion("bedroom_count", 2)]) == {
        "matches": [king], "unknown": [], "alternatives": []
    }


def test_all_requested_attributes_are_conjunctive_and_unknown_is_distinct():
    match = room(bathroom_count=2)
    wrong_bathrooms = room(id=2, bathroom_count=1)
    missing_bathrooms = room(id=3, bathroom_count=None)
    requested = [
        criterion("bed_count", 1),
        criterion("view_type", "Sea View"),
        criterion("bathroom_count", 2),
        criterion("has_balcony", True),
        criterion("has_private_pool", True),
    ]
    result = criteria.evaluate_room_criteria([match, wrong_bathrooms, missing_bathrooms], requested)
    assert result["matches"] == [match]
    assert result["unknown"] == [missing_bathrooms]
    assert result["alternatives"] == [wrong_bathrooms]

    only_unknown = room(bathroom_count=None)
    assert criteria.evaluate_room_criteria([only_unknown], [criterion("bathroom_count", 2)])["unknown"] == [only_unknown]


def test_private_pool_and_bathroom_and_view_require_every_recorded_condition():
    room_a = room()
    room_b = room(id=2, has_private_pool=False, pool_access_type="SWIM_UP_SHARED")
    requested = [
        criterion("has_private_pool", True),
        criterion("bathroom_count", 1),
        criterion("view_type", "sea view"),
    ]
    found = criteria.evaluate_room_criteria([room_a, room_b], requested)
    assert found["matches"] == [room_a]
    assert found["alternatives"] == [room_b]


def test_llm_criteria_extraction_preserves_context_adds_and_removes(monkeypatch):
    previous = [criterion("bed_count", 2)]

    async def fake_response(**kwargs):
        assert "sea view" in kwargs["prompt"]
        return json.dumps({
            "mode": "ADD", "criteria": [criterion("view_type", "Sea View")],
            "remove_fields": [], "ambiguous": False, "clarification": None,
        })

    monkeypatch.setattr(criteria, "generate_response", fake_response)
    added = asyncio.run(criteria.extract_room_criteria(
        "and it should have a sea view", previous, {"view_type": ["Sea View"]}
    ))
    assert added["status"] == "ok"
    assert {item["field"] for item in added["criteria"]} == {"bed_count", "view_type"}

    async def remove_response(**kwargs):
        return json.dumps({
            "mode": "REMOVE", "criteria": [], "remove_fields": ["bed_count"],
            "ambiguous": False, "clarification": None,
        })

    monkeypatch.setattr(criteria, "generate_response", remove_response)
    removed = asyncio.run(criteria.extract_room_criteria("no need for two beds", added["criteria"]))
    assert [item["field"] for item in removed["criteria"]] == ["view_type"]

    async def replace_response(**kwargs):
        return json.dumps({
            "mode": "REPLACE", "criteria": [criterion("bedroom_count", 2)],
            "remove_fields": [], "ambiguous": False, "clarification": None,
        })

    monkeypatch.setattr(criteria, "generate_response", replace_response)
    replaced = asyncio.run(criteria.extract_room_criteria("Actually, I need two bedrooms", added["criteria"]))
    assert replaced["criteria"] == [criterion("bedroom_count", 2)]


def test_criteria_search_uses_active_postgresql_room_records(db):
    from app.services.hotel_service import get_hotel_by_name
    from app.services.room_service import get_room_types_by_hotel

    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    rooms = get_room_types_by_hotel(db, hotel.id)
    target = next(room for room in rooms if room.bed_type)
    found = criteria.search_room_criteria(
        db, [criterion("bed_type", target.bed_type)], hotel_id=hotel.id
    )
    assert target.id in {room.id for room in found["matches"]}
    assert all(room.property_id == hotel.id for room in found["matches"])


def test_criteria_search_pages_beyond_first_hundred_records(monkeypatch):
    pages = [
        [{"room_type": SimpleNamespace(id=index)} for index in range(100)],
        [{"room_type": SimpleNamespace(id=100)}],
    ]
    calls = []

    def page_search(**kwargs):
        calls.append(kwargs)
        return pages.pop(0)

    monkeypatch.setattr(criteria, "search_rooms", page_search)
    monkeypatch.setattr(criteria, "evaluate_room_criteria", lambda rows, filters: {"matches": rows})
    result = criteria.search_room_criteria(object(), [criterion("bed_count", 1)])

    assert len(result["matches"]) == 101
    assert [call["offset"] for call in calls] == [0, 100]


def test_criteria_reply_compares_only_recorded_differences():
    first = room(name="Compact", room_size_sqm=30, has_balcony=True)
    second = room(name="Suite", room_size_sqm=48, has_balcony=None)
    first.bed_type = second.bed_type = "King Bed"

    answer = criteria.format_criteria_reply(
        {"matches": [first, second], "unknown": [], "alternatives": []}, [], "English"
    )

    assert "size: Compact: 30 m²; Suite: 48 m²" in answer
    assert "balcony: Compact: yes; Suite: not listed" in answer
    assert "beds:" not in answer


def test_criteria_reply_qualifies_unverified_room_records():
    candidate = room(data_status="SAMPLE")
    answer = criteria.format_criteria_reply(
        {"matches": [candidate], "unknown": [], "alternatives": []}, [], "English"
    )
    assert "not been verified by the hotel" in answer


def test_room_reply_routes_preferences_through_database_search(db, monkeypatch):
    from app.services import chat_service
    from app.services.booking_context_service import get_booking_context
    from app.services.conversation_service import create_conversation
    from app.services.hotel_service import get_hotel_by_name
    from app.services.room_service import get_room_types_by_hotel

    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    target = next(room for room in get_room_types_by_hotel(db, hotel.id) if room.bed_type)
    selected = criterion("bed_type", target.bed_type)

    async def extract(message, existing_criteria=None, available_values=None):
        return {"status": "ok", "criteria": [selected], "has_new_criteria": True}

    monkeypatch.setattr(chat_service, "extract_room_criteria", extract)
    conversation = create_conversation(db)
    reply = asyncio.run(chat_service.generate_room_reply(
        db, hotel, "English", "I need a room with that bed type", conversation_id=conversation.conversation_id
    ))
    context = get_booking_context(db, conversation.conversation_id)
    assert target.name in reply
    assert context["room_search_criteria"] == [selected]
    assert context["last_room_type_ids"]


def test_city_room_followup_filters_the_saved_city_catalog(db, monkeypatch):
    from app.services import chat_service
    from app.services.booking_context_service import get_booking_context, update_booking_context
    from app.services.conversation_service import create_conversation
    from app.services.hotel_service import get_hotel_by_name, get_hotels_by_city
    from app.services.room_service import get_room_types_by_city

    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    city = hotel.city
    hotels = get_hotels_by_city(db, city.id)
    target = next(room for room in get_room_types_by_city(db, city.id) if room.view_type)
    selected = criterion("view_type", target.view_type)

    async def extract(message, existing_criteria=None, available_values=None):
        return {"status": "ok", "criteria": [selected], "has_new_criteria": True}

    monkeypatch.setattr(chat_service, "extract_room_criteria", extract)
    conversation = create_conversation(db)
    update_booking_context(db, conversation.conversation_id, {
        "current_city_id": city.id,
        "current_topic": "room_catalog",
    })
    reply = asyncio.run(chat_service.generate_city_room_reply(
        db, hotels, "English", "I want a room with that view",
        [], conversation.conversation_id,
    ))
    context = get_booking_context(db, conversation.conversation_id)
    assert target.name in reply
    assert context["current_city_id"] == city.id
    assert context["room_search_criteria"] == [selected]


def test_invalid_or_failed_llm_output_keeps_existing_criteria(monkeypatch):
    previous = [criterion("view_type", "Sea View")]

    async def failed(**kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(criteria, "generate_response", failed)
    result = asyncio.run(criteria.extract_room_criteria("I need two beds", previous))
    assert result == {"status": "failed", "criteria": previous}


def test_arabic_natural_variants_pass_the_general_candidate_gate():
    assert criteria.looks_like_room_criteria_request("\u0639\u0627\u064a\u0632\u0629 \u0623\u0648\u0636\u0629 \u0628\u0633\u0631\u064a\u0631\u064a\u0646", [room()])
    assert criteria.looks_like_room_criteria_request("\u0645\u062d\u062a\u0627\u062c\u064a\u0646 \u0633\u0631\u064a\u0631\u064a\u0646 \u0645\u0646\u0641\u0635\u0644\u064a\u0646", [room()])
    assert criteria.looks_like_room_criteria_request("Is there a room with two bathrooms?", [room()])
    assert criteria.looks_like_room_criteria_request("\u0645\u0645\u0643\u0646 \u063a\u0631\u0641\u0629 \u0628\u0625\u0637\u0644\u0627\u0644\u0629 \u0628\u062d\u0631\u064a\u0629", [room()])
