import asyncio

from fastapi.testclient import TestClient

from app.database.models import City
from app.database.session import get_db
from app.main import app
from app.services import chat_service
from app.services.chat_service import generate_room_reply, is_room_catalog_followup, is_room_count_request
from app.services.hotel_service import get_hotel_by_name, get_hotels_by_city
from app.services.room_service import get_room_types_by_hotel

def _u(*points):
    return "".join(chr(point) for point in points)


def test_arabic_room_type_count_and_catalog_followup_language():
    assert is_room_count_request(_u(0x0643,0x0645,0x20,0x0646,0x0648,0x0639,0x20,0x063a,0x0631,0x0641,0x0629,0x20,0x0641,0x064a,0x20,0x0627,0x0644,0x0641,0x0646,0x062f,0x0642,0x061f))
    assert is_room_count_request(_u(0x0639,0x062f,0x062f,0x20,0x0623,0x0646,0x0648,0x0627,0x0639,0x20,0x0627,0x0644,0x063a,0x0631,0x0641))
    context = [{"sender_type": "CUSTOMER", "content": "How many room types are there?"}]
    assert is_room_catalog_followup(_u(0x0625,0x064a,0x0647,0x20,0x0647,0x0645,0x0627,0x061f), context)
    assert is_room_catalog_followup("tell me them", context)
    assert is_room_catalog_followup("what are they?", context)


def test_count_followup_lists_names_without_prices_or_room_details(db):
    from app.services.chat_message_service import save_message
    from app.services.conversation_service import create_conversation
    from app.services.booking_context_service import update_booking_context

    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    conversation = create_conversation(db)
    rooms = get_room_types_by_hotel(db, hotel.id)
    update_booking_context(db, conversation.conversation_id, {
        "current_hotel_id": hotel.id,
        "last_room_type_ids": [room.id for room in rooms],
        "current_topic": "room_catalog",
        "requested_language": "English",
    })
    save_message(db, conversation, "CUSTOMER", "How many room types are there?")
    context = [{"sender_type": "CUSTOMER", "content": "How many room types are there?"}]

    reply = asyncio.run(generate_room_reply(
        db, hotel, "English", "tell me them", context, conversation.conversation_id
    ))

    assert all(room.name in reply for room in rooms)
    assert "EGP" not in reply
    assert "Maximum occupancy" not in reply
    assert "Size:" not in reply


def test_one_bedroom_filter_uses_database_field_and_saved_prices(db):
    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    rooms = get_room_types_by_hotel(db, hotel.id)
    expected = [room for room in rooms if room.bedroom_count == 1]
    excluded = [room for room in rooms if room.bedroom_count != 1]
    assert expected

    reply = asyncio.run(generate_room_reply(
        db, hotel, "English", "List all room types with one bedroom"
    ))

    assert all(room.name in reply for room in expected)
    assert all(room.name not in reply for room in excluded)
    assert "EGP" in reply
    assert "SAMPLE" in reply

    price_reply = chat_service.generate_base_price_reply(
        db, hotel, "What are prices for all rooms with one bedroom?", "English", ""
    )
    assert all(room.name in price_reply for room in expected), repr(price_reply)
    assert all(room.name not in price_reply for room in excluded)
    assert "EGP" in price_reply


def test_price_followup_switches_city_and_keeps_price_task_and_language(db, monkeypatch):
    def override_db():
        yield db

    async def classify(message, conversation_context=None):
        return {
            "intent": "HOTEL_PRICE_INQUIRY" if "price" in message.casefold() else "HOTEL_GENERAL_INQUIRY",
            "category": "HOTEL",
            "language": "English",
            "hotel_reference": "NONE",
        }

    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            first = client.post("/chat/", json={
                "message": "Show room prices at Rixos Radamis Sharm El Sheikh"
            })
            assert first.status_code == 200, first.text
            conversation_id = first.json()["conversation_id"]

            alexandria = client.post("/chat/", json={
                "message": _u(0x0637,0x0628,0x20,0x0641,0x0631,0x0639,0x20,0x0627,0x0644,0x0625,0x0633,0x0643,0x0646,0x062f,0x0631,0x064a,0x0629,0x061f),
                "conversation_id": conversation_id,
            })
            assert alexandria.status_code == 200, alexandria.text
            alexandria_hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
            alexandria_rooms = get_room_types_by_hotel(db, alexandria_hotel.id)
            alexandria_reply = alexandria.json()["reply"]
            assert all(room.name in alexandria_reply for room in alexandria_rooms), repr(alexandria_reply)
            assert "Rixos Radamis" not in alexandria_reply
            assert "SAMPLE" in alexandria_reply
            assert any("\u0627" <= char <= "\u06ff" for char in alexandria_reply)

            alamein = client.post("/chat/", json={
                "message": "What about Alamein?",
                "conversation_id": conversation_id,
            })
            assert alamein.status_code == 200, alamein.text
            alamein_city = db.query(City).filter(City.name_en == "Alamein").one()
            alamein_hotels = get_hotels_by_city(db, alamein_city.id)
            assert alamein_hotels
            alamein_rooms = [room for hotel in alamein_hotels for room in get_room_types_by_hotel(db, hotel.id)]
            assert all(room.name in alamein.json()["reply"] for room in alamein_rooms), repr(alamein.json()["reply"])
            assert "SAMPLE" in alamein.json()["reply"]
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_arabic_recommendation_intent_is_recognized():
    assert chat_service.is_hotel_recommendation_request(_u(0x0627,0x0641,0x0636,0x0644,0x20,0x0641,0x0646,0x062f,0x0642))


def test_best_and_reason_followups_are_recognized_in_both_languages():
    assert chat_service.is_hotel_recommendation_request("Who is best?")
    assert chat_service.is_hotel_recommendation_request(_u(
        0x0645,0x064a,0x0646,0x20,0x0627,0x0644,0x0623,0x0641,0x0636,0x0644,0x061f
    ))
    assert chat_service.is_recommendation_reason_followup("How come?")
    assert chat_service.is_recommendation_reason_followup(_u(0x0627,0x0634,0x0645,0x0639,0x0646,0x0649,0x061f))


def test_city_room_catalog_saves_ordered_hotel_context(db):
    from app.services.booking_context_service import get_booking_context
    from app.services.chat_service import generate_city_room_count_reply
    from app.services.conversation_service import create_conversation

    hotel = get_hotel_by_name(db, "Rixos Premium Seagate")
    city = hotel.city
    hotels = get_hotels_by_city(db, city.id)
    conversation = create_conversation(db)
    generate_city_room_count_reply(db, hotels, "English", conversation.conversation_id)
    context = get_booking_context(db, conversation.conversation_id)

    assert context["current_city_id"] == city.id
    assert context["last_hotel_ids"] == [hotel.id for hotel in hotels]


def test_sharm_hotel_recommendation_compares_registered_metrics_without_fabricating_cleanliness(db, monkeypatch):
    def override_db():
        yield db

    async def classify(message, conversation_context=None):
        return {"intent": "HOTEL_GENERAL_INQUIRY", "category": "HOTEL",
                "language": "English", "hotel_reference": "NONE"}

    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    app.dependency_overrides[get_db] = override_db
    try:
        city = db.query(City).filter(City.name_en.ilike("%sharm%")).first()
        assert city is not None
        hotels = get_hotels_by_city(db, city.id)
        assert len(hotels) == 4
        with TestClient(app) as client:
            response = client.post("/chat/", json={
                "message": "Which Rixos hotel in Sharm El Sheikh is best for room size, sea view and cleanliness?"
            })
            assert response.status_code == 200, response.text
            followup = client.post("/chat/", json={
                "message": "Why?",
                "conversation_id": response.json()["conversation_id"],
            })
        assert response.status_code == 200, response.text
        reply = response.json()["reply"]
        assert all(hotel.name in reply for hotel in hotels), repr(reply)
        assert "average" in reply and "sea views" in reply
        assert "Cleanliness scores are not recorded" in reply
        assert followup.status_code == 200, followup.text
        reason = followup.json()["reply"]
        assert "I recommended" in reason and "recorded" in reason
    finally:
        app.dependency_overrides.pop(get_db, None)



def test_price_rationale_uses_saved_room_differences_without_claiming_official_reason():
    from types import SimpleNamespace

    high = SimpleNamespace(id=1, name="Sea View Suite", name_ar=None, room_size_sqm=60, bedroom_count=2, view_type="Sea View", pool_access_type=None)
    low = SimpleNamespace(id=2, name="Garden Room", name_ar=None, room_size_sqm=35, bedroom_count=1, view_type="Garden View", pool_access_type=None)
    reply = chat_service.format_room_price_rationale(
        [high, low], {1: 15000, 2: 8000}, "English"
    )
    assert "Sea View Suite is 15,000.00 EGP" in reply
    assert "60" in reply and "35" in reply
    assert "2 bedrooms versus Garden Room's 1" in reply
    assert "does not record the hotel's official pricing rationale" in reply
