import re
from fastapi.testclient import TestClient
from types import SimpleNamespace

from app.database.session import get_db
from app.main import app
from app.services import chat_service
from app.services.chat_guard_service import _safe_local_classification


def test_room_context_includes_only_active_available_feature_links():
    active_feature = SimpleNamespace(is_active=True, name="Balcony")
    unavailable_feature = SimpleNamespace(is_active=True, name="Private Pool")
    inactive_feature = SimpleNamespace(is_active=False, name="Jacuzzi")
    room = SimpleNamespace(name="Test Room", feature_links=[
        SimpleNamespace(is_available=True, feature=active_feature),
        SimpleNamespace(is_available=False, feature=unavailable_feature),
        SimpleNamespace(is_available=True, feature=inactive_feature),
    ])
    hotel = SimpleNamespace(city=None, brand=None)

    item = chat_service.build_room_information_results(hotel, [room])[0]
    assert item["features"] == [active_feature]


def test_first_two_room_follow_up_resolves_against_selected_hotel_catalog(db):
    from app.services.chat_service import get_referenced_room_ids
    from app.services.hotel_service import get_hotel_by_name
    from app.services.room_service import get_room_types_by_hotel

    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    rooms = get_room_types_by_hotel(db, hotel.id)
    ids = get_referenced_room_ids(db, hotel.id, [
        {"sender_type": "CUSTOMER", "content": "Explain the first two rooms."},
    ])

    assert ids == [room.id for room in rooms[:2]]


def test_demo_promotion_is_not_presented_as_an_official_hotel_offer(db):
    from app.services.hotel_service import get_hotel_by_name
    from app.services.promotion_service import get_hotel_promotions

    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    offers = get_hotel_promotions(db, hotel.id)
    assert all("demo" not in str(item).casefold() for item in offers)


def test_local_classifier_routes_offer_questions_to_promotions():
    result = _safe_local_classification(
        "Are there any offers at this hotel?",
        [{"sender_type": "CUSTOMER", "content": "Tell me about Rixos Montaza Alexandria."}],
    )
    assert result["intent"] == "HOTEL_PROMOTION_INQUIRY"


def test_local_classifier_understands_arabic_price_followup_from_room_context():
    result = _safe_local_classification(
        "\u0627\u0644\u0633\u0639\u0631",
        [
            {"sender_type": "CUSTOMER", "content": "\u0633\u0639\u0631 One Bedroom Bungalow"},
            {"sender_type": "ASSISTANT", "content": "\u0623\u064a \u0641\u0631\u0639 \u062a\u0642\u0635\u062f\u061f"},
            {"sender_type": "CUSTOMER", "content": "Rixos Montaza Alexandria"},
        ],
    )
    assert result["intent"] == "HOTEL_PRICE_INQUIRY"
    assert result["category"] == "HOTEL"
    assert result["hotel_reference"] == "CURRENT"


def test_local_classifier_routes_reworded_room_comparison_to_room_intent():
    result = _safe_local_classification(
        "\u0627\u064a \u0627\u0644\u0641\u0631\u0642 \u0628\u064a\u0646 Deluxe Room \u0648 Deluxe Suite",
        [{"sender_type": "CUSTOMER", "content": "Rixos Montaza Alexandria"}],
    )
    assert result["intent"] == "HOTEL_ROOM_INQUIRY"


def test_arabic_city_only_request_selects_unique_hotel_and_arabic_response(db, monkeypatch):
    captured = {}

    async def classify(message, conversation_context=None):
        return {
            "intent": "HOTEL_ROOM_INQUIRY",
            "category": "HOTEL",
            "language": "English",  # Latest-message script must override this.
            "hotel_reference": "NONE",
        }

    async def grounded_fallback(fallback_reply, **kwargs):
        captured.update(kwargs)
        return fallback_reply

    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", grounded_fallback)
    import asyncio
    asyncio.run(chat_service.process_customer_message(
        db, "ما أنواع الغرف في فرع الإسكندرية؟"
    ))

    assert captured["language"] == "Arabic"
    assert captured["hotel"].name == "Rixos Montaza Alexandria"
    assert len(captured["room_results"]) == 13


def test_api_preserves_hotel_context_and_returns_database_rooms(db, monkeypatch):
    def override_db():
        yield db

    async def classify(message, conversation_context=None):
        return _safe_local_classification(message, conversation_context)

    response_contexts = []

    async def use_database_fallback(fallback_reply, **kwargs):
        response_contexts.append(kwargs)
        return fallback_reply

    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_database_fallback)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            first = client.post("/chat/", json={
                "message": "What room types are available at Rixos Montaza Alexandria?"
            })
            assert first.status_code == 200, first.text
            first_data = first.json()
            assert first_data["conversation_id"]
            assert "Club Superior Room" in first_data["reply"]
            assert response_contexts[0]["hotel"].name == "Rixos Montaza Alexandria"
            assert response_contexts[0]["additional_data"]["registered_room_count"] == 13
            assert len(response_contexts[0]["room_results"]) == 13
            assert all(
                item["room_type"].name
                for item in response_contexts[0]["room_results"]
            )

            follow_up = client.post("/chat/", json={
                "message": "What about its rooms?",
                "conversation_id": first_data["conversation_id"],
            })
            assert follow_up.status_code == 200, follow_up.text
            assert follow_up.json()["conversation_id"] == first_data["conversation_id"]
            assert "Club Superior Room" in follow_up.json()["reply"]

            switched = client.post("/chat/", json={
                "message": "Tell me about Rixos Sharm El Sheikh",
                "conversation_id": first_data["conversation_id"],
            })
            assert switched.status_code == 200, switched.text
            sharm_follow_up = client.post("/chat/", json={
                "message": "What room types does it have?",
                "conversation_id": first_data["conversation_id"],
            })
            assert sharm_follow_up.status_code == 200, sharm_follow_up.text
            assert "Rixos Sharm El Sheikh" in sharm_follow_up.json()["reply"]
            assert "Club Superior Room" not in sharm_follow_up.json()["reply"]
            from app.database.models import HotelProperty
            from app.services.room_service import get_room_types_by_hotel
            sharm_hotel = db.query(HotelProperty).filter_by(name="Rixos Sharm El Sheikh").first()
            assert sharm_hotel is not None
            for room in get_room_types_by_hotel(db, sharm_hotel.id):
                assert room.name in sharm_follow_up.json()["reply"]

            city_switch = client.post("/chat/", json={
                "message": "What about Alexandria?",
                "conversation_id": first_data["conversation_id"],
            })
            assert city_switch.status_code == 200, city_switch.text
            assert "Rixos Montaza Alexandria" in city_switch.json()["reply"]
            city_follow_up = client.post("/chat/", json={
                "message": "What room types does it have?",
                "conversation_id": first_data["conversation_id"],
            })
            assert city_follow_up.status_code == 200, city_follow_up.text
            assert "Club Superior Room" in city_follow_up.json()["reply"]
            alexandria_hotel = db.query(HotelProperty).filter_by(name="Rixos Montaza Alexandria").first()
            assert alexandria_hotel is not None
            for room in get_room_types_by_hotel(db, alexandria_hotel.id):
                assert room.name in city_follow_up.json()["reply"]

            history = client.get(
                f"/chat/{first_data['conversation_id']}/messages"
            )
            assert history.status_code == 200
            assert history.json()["total_messages"] == 12
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_api_rejects_unknown_conversation_id(db, monkeypatch):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.post("/chat/", json={
                "message": "Tell me about Rixos",
                "conversation_id": "not-a-real-conversation",
            })
        assert response.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_complete_room_comparison_returns_every_sharm_room_without_llm(db, monkeypatch):
    import re
    from app.database.models import HotelProperty
    from app.services.room_service import get_room_types_by_hotel

    def override_db():
        yield db

    async def classify_room_comparison(message, conversation_context=None):
        return {"intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
                "language": "Arabic" if any(ord(char) >= 0x600 for char in message) else "English",
                "hotel_reference": "CURRENT"}

    async def fail_if_response_llm_called(*args, **kwargs):
        raise AssertionError("Room comparison response should use the selected database records")

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_room_comparison)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fail_if_response_llm_called)
    app.dependency_overrides[get_db] = override_db
    expected_hotels = (
        "Club Privé by Rixos Sharm El Sheikh",
        "Rixos Premium Seagate",
        "Rixos Radamis Sharm El Sheikh",
        "Rixos Sharm El Sheikh",
    )
    try:
        with TestClient(app) as client:
            for hotel_name in expected_hotels:
                hotel = db.query(HotelProperty).filter_by(name=hotel_name).one()
                rooms = get_room_types_by_hotel(db, hotel.id)
                response = client.post("/chat/", json={
                    "message": f"Compare every room type at {hotel_name}"
                })
                assert response.status_code == 200, response.text
                reply = response.json()["reply"]
                assert all(reply.count(f"\n\u2022 {room.name}") == 1 for room in rooms)
                assert "SAMPLE" not in reply

                arabic_response = client.post("/chat/", json={
                    "message": f"\u0642\u0627\u0631\u0646 \u0643\u0644 \u0623\u0646\u0648\u0627\u0639 \u0627\u0644\u063a\u0631\u0641 \u0641\u064a {hotel_name}",
                })
                assert arabic_response.status_code == 200, arabic_response.text
                arabic_reply = arabic_response.json()["reply"]
                assert all(arabic_reply.count(f"\n\u2022 {room.name_ar or room.name}") == 1 for room in rooms)
                assert "SAMPLE" not in arabic_reply
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_arabic_room_price_followup_uses_prior_hotel_and_fixed_prices(db, monkeypatch):
    from app.database.models import HotelProperty
    from app.services.chat_message_service import save_message
    from app.services.conversation_service import create_conversation
    from app.services.room_service import get_room_types_by_hotel

    async def classify_room_price_task(message, conversation_context=None):
        return {"intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
                "language": "Arabic", "hotel_reference": "CURRENT"}

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_room_price_task)
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        hotel = db.query(HotelProperty).filter_by(name="Rixos Premium Seagate").one()
        conversation = create_conversation(db)
        save_message(db, conversation, "CUSTOMER", f"Tell me about {hotel.name}.")
        rooms = get_room_types_by_hotel(db, hotel.id)
        with TestClient(app) as client:
            response = client.post("/chat/", json={
                "message": "\u0642\u0627\u0631\u0646 \u0623\u0633\u0639\u0627\u0631 \u0643\u0644 \u0627\u0644\u063a\u0631\u0641",
                "conversation_id": conversation.conversation_id,
            })
        assert response.status_code == 200, response.text
        reply = response.json()["reply"]
        assert all(room.name in reply for room in rooms)
        assert reply.count("SAMPLE") == len(rooms)
        assert "\u062a\u062c\u0631\u064a\u0628\u064a\u0629" in reply and "\u063a\u064a\u0631 \u0631\u0633\u0645\u064a\u0629" in reply
    finally:
        app.dependency_overrides.pop(get_db, None)



def test_arabic_room_price_comparison_asks_for_hotel_when_context_is_unknown(db, monkeypatch):
    async def classify_room_price_task(message, conversation_context=None):
        return {"intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
                "language": "Arabic", "hotel_reference": "NONE"}

    async def fail_if_response_model_called(*args, **kwargs):
        raise AssertionError("A missing hotel should be clarified from the database")

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_room_price_task)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fail_if_response_model_called)

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.post("/chat/", json={
                "message": "ايه الفرق بين كل نوع وسعر كل نوع",
            })
        assert response.status_code == 200, response.text
        assert "تقصد أنهي فندق" in response.json()["reply"]
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_price_and_availability_chat_paths_never_use_stay_dates(db, monkeypatch):
    from app.services import chat_service
    from app.database.models import HotelProperty
    from app.services.room_service import get_room_types_by_hotel

    async def classify_price(message, conversation_context=None):
        return {"intent": "HOTEL_PRICE_INQUIRY", "category": "HOTEL",
                "language": "English", "hotel_reference": "NONE"}

    async def classify_availability(message, conversation_context=None):
        return {"intent": "HOTEL_AVAILABILITY_INQUIRY", "category": "HOTEL",
                "language": "English", "hotel_reference": "NONE"}

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_price)
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        hotel = db.query(HotelProperty).filter_by(name="Rixos Premium Seagate").one()
        rooms = get_room_types_by_hotel(db, hotel.id)
        with TestClient(app) as client:
            response = client.post("/chat/", json={
                "message": f"Show prices for all rooms at {hotel.name} from 2030-01-10 to 2030-01-12"
            })
            assert response.status_code == 200, response.text
            reply = response.json()["reply"]
            assert all(room.name in reply for room in rooms)
            assert "SAMPLE: indicative, experimental estimate, not official" in reply
            assert "check-in" not in reply.casefold()
            assert "indicative" in reply.casefold() and "season" in reply.casefold()

            price_api = client.get(f"/rooms/{rooms[0].id}/prices")
            assert price_api.status_code == 200
            assert price_api.json()["base_price"] is not None
            assert price_api.json()["status"] == "AVAILABLE"
            assert price_api.json()["base_price_data_status"] == "SAMPLE"
            assert "check_in" not in price_api.json() and "check_out" not in price_api.json()

            catalog = client.get("/rooms/search", params={"hotel_id": hotel.id})
            assert catalog.status_code == 200
            assert all("availability" not in item and "prices" not in item for item in catalog.json()["results"])

            monkeypatch.setattr(chat_service, "classify_customer_message", classify_availability)
            availability = client.post("/chat/", json={
                "message": f"Is a room available at {hotel.name} from 2030-01-10 to 2030-01-12?"
            })
            assert availability.status_code == 200
            assert "not offered right now" in availability.json()["reply"].casefold()
            assert "check-in" not in availability.json()["reply"].casefold()
    finally:
        app.dependency_overrides.pop(get_db, None)
