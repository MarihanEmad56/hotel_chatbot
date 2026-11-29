import pytest
from fastapi.testclient import TestClient

from app.api.chat import get_db
from app.main import app
from app.services.chat_service import (
    generate_base_price_reply,
    format_room_catalog_reply,
    get_all_hotels,
    generate_hotel_list_reply,
    generate_room_reply,
    is_room_confirmation_followup,
    is_room_count_request,
    is_room_feature_listing_request,
    find_city_in_message,
    find_hotel_in_message,
    get_hotel_match_clarification,
    find_requested_facility,
    get_room_types_by_hotel,
    get_room_types_by_city,
    get_hotels_by_city,
    _room_feature_values,
    resolve_named_room_types,
    resolve_room_feature_request,
    resolve_requested_meal_plan,
)
from app.services.fuzzy_matching_service import (
    DUPLEX_ALIASES,
    match_aliases,
    normalize_search_text,
    rank_entities,
)


@pytest.mark.parametrize("query", [
    "Duplex", "Dublex", "Dupleks", "Duplx", "Duplix", "duplex room",
    "duplex suite", "duplexxx", "dublexx", "\u062f\u0648\u0628\u0644\u0643\u0633",
    "\u062f\u0628\u0644\u0648\u0643\u0633", "\u062f\u0648\u0628\u0644\u064a\u0643\u0633",
    "\u062f\u0648 \u0628\u0644\u0643\u0633", "\u062f\u0648\u0628\u0644\u0643\u0633 \u0631\u0648\u0645",
    "\u063a\u0631\u0641\u0629 \u062f\u0648\u0628\u0644\u0643\u0633", "\u062c\u0646\u0627\u062d \u062f\u0648\u0628\u0644\u0643\u0633",
    "\u0633\u0648\u064a\u062a \u062f\u0648\u0628\u0644\u0643\u0633",
])
def test_duplex_spellings_resolve_to_the_known_concept(query):
    assert match_aliases(query, DUPLEX_ALIASES).status == "matched"


def test_deluxe_is_not_mistaken_for_duplex_and_arabic_normalization_is_conservative():
    assert match_aliases("Deluxe", DUPLEX_ALIASES).status == "none"
    assert normalize_search_text("\u0623\u064e\u0643\u0650\u0627\u062f\u064a\u0645\u064a\u0629") == "\u0627\u0643\u0627\u062f\u064a\u0645\u064a\u0629"
    assert normalize_search_text("\u0645\u062f\u0631\u0633\u0629") != normalize_search_text("\u0645\u062f\u0631\u0633\u0647")
    assert normalize_search_text("\u0645\u0640\u0640\u062f\u0631\u0633\u0629   \u0645\u0643\u0631\u0631\u0629") == "\u0645\u062f\u0631\u0633\u0629 \u0645\u0643\u0631\u0631\u0629"


def test_medium_fuzzy_match_requires_clarification_and_ambiguous_records_do_not_auto_select():
    assert match_aliases("seagt", ["seagate"]).status == "clarify"
    decision = rank_entities("twin", [
        ("garden", ["twin", "Twin Garden View"]),
        ("sea", ["twin", "Twin Sea View"]),
    ])
    assert decision.status == "clarify"
    assert set(decision.alternatives) == {"garden", "sea"}


def test_mixed_language_hotel_and_hospitality_typos_resolve_conservatively(db):
    hotel = find_hotel_in_message(db, "\u0639\u0627\u064a\u0632\u0629 \u0627\u0639\u0631\u0641 rooms in \u0633\u064a\u062c\u064a\u062a")
    assert hotel is not None
    assert hotel.name == "Rixos Premium Seagate"
    assert find_requested_facility("swiming pool") == "swimming pool"
    assert find_requested_facility("resturant") == "restaurant"
    meal = resolve_requested_meal_plan("all inclussive")
    assert meal.status == "matched"
    assert meal.candidate == "ALL_INCLUSIVE"
    assert find_hotel_in_message(db, "rooms at Rixos Premum Seagate") is not None
    assert find_hotel_in_message(db, "rooms at Seagt") is None  # medium confidence asks for confirmation
    clarification = get_hotel_match_clarification(db, "rooms at Seagt")
    assert [hotel.name for hotel in clarification] == ["Rixos Premium Seagate"]


def test_city_typo_is_resolved_only_at_high_confidence(db):
    city = find_city_in_message(db, "Alexandrra")
    assert city is not None
    assert city.name_en.casefold() == "alexandria"


def test_arabic_branch_question_uses_semantic_intent_then_returns_database_hotels(db, monkeypatch):
    import asyncio
    from app.services import chat_service

    message = "ايه الفروع اللي عندكم"
    async def classify_as_branch_list(message, conversation_context=None):
        return {
            "intent": "HOTEL_BRANCH_LIST", "category": "HOTEL",
            "language": "Arabic", "hotel_reference": "NONE",
        }

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_as_branch_list)
    async def fail_if_model_rewrites_database_list(*args, **kwargs):
        raise AssertionError("The database branch list must not be rewritten")

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fail_if_model_rewrites_database_list)
    hotels = get_all_hotels(db)
    assert hotels
    direct_response = asyncio.run(generate_hotel_list_reply(db, "Arabic", message))
    assert all(hotel.name in direct_response for hotel in hotels)
    assert "These indicative details" not in direct_response
    assert "استرشادية" in direct_response

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.post("/chat/", json={"message": message})
        assert response.status_code == 200, response.text
        reply = response.json()["reply"]
        assert all(hotel.name in reply for hotel in hotels)
        assert "These indicative details" not in reply
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_feature_aliases_map_back_to_stored_room_features(db):
    rooms = get_room_types_by_hotel(db, 3)
    decision, terms = resolve_room_feature_request("Is wifi available in the room?", rooms)
    assert decision.status == "matched"
    assert terms
    assert all(term in {value for room in rooms for value in _room_feature_values(room)} for term in terms)




def test_room_followups_preserve_confirmation_and_count_intent():
    history = [
        {"sender_type": "CUSTOMER", "content": "Tell me about Duplex"},
        {"sender_type": "ASSISTANT", "content": "No Duplex room was found. Would you like me to show the available room options?"},
    ]
    assert is_room_confirmation_followup("yeah", history)
    assert is_room_confirmation_followup("اه", history)
    assert not is_room_confirmation_followup("yes", [{"sender_type": "ASSISTANT", "content": "Welcome"}])
    assert is_room_count_request("How many room types?")
    assert is_room_count_request("كم نوع غرفة؟")


def test_english_room_price_question_returns_only_the_matching_room(db):
    from app.database.models import HotelProperty

    hotel = db.get(HotelProperty, 3)
    reply = generate_base_price_reply(db, hotel, "What is the price of Deluxe Room?", "English", "")
    assert "Deluxe Room Sea View" in reply
    assert "base price" in reply.casefold()
    assert "sample: indicative, experimental estimate, not official" in reply.casefold()
    assert "Room types listed" not in reply
    assert "Family Room Garden View" not in reply


def test_english_named_room_price_is_end_to_end_and_does_not_call_llm(db, monkeypatch):
    from app.services import chat_service

    async def classify_price(message, conversation_context=None):
        return {"intent": "HOTEL_PRICE_INQUIRY", "category": "HOTEL",
                "language": "English", "hotel_reference": "NONE"}

    async def fail_if_response_model_called(*args, **kwargs):
        raise AssertionError("A stored base-price lookup should use database results")

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_price)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fail_if_response_model_called)
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.post("/chat/", json={
                "message": "What is the price of Deluxe Room at Rixos Premium Seagate?"
            })
        assert response.status_code == 200, response.text
        reply = response.json()["reply"]
        assert "Deluxe Room Sea View" in reply
        assert "Family Room Garden View" not in reply
        assert "EGP" in reply and "offers" in reply.casefold()
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_room_count_reply_is_a_stable_database_count(db):
    import asyncio
    from app.database.models import HotelProperty

    hotel = db.get(HotelProperty, 3)
    room_count = len({room.id for room in get_room_types_by_hotel(db, hotel.id)})
    reply = asyncio.run(generate_room_reply(db, hotel, "English", "How many room types?"))
    assert f"There are {room_count} room types" in reply


def test_city_room_count_followup_uses_current_city_not_stale_hotel_context(db, monkeypatch):
    """A new city in the message must override the previously selected property."""
    from app.database.models import City
    from app.services import chat_service

    async def classify_room_task(message, conversation_context=None):
        return {"intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
                "language": "Arabic", "hotel_reference": "CURRENT"}

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_room_task)

    city = (
        db.query(City)
        .filter(City.name_en.ilike("%sharm%"))
        .first()
    )
    assert city is not None
    hotels = get_hotels_by_city(db, city.id)
    expected_counts = {
        hotel.name: len({room.id for room in get_room_types_by_hotel(db, hotel.id)})
        for hotel in hotels
    }
    expected_total = len({room.id for room in get_room_types_by_city(db, city.id)})

    # Exercise the actual FastAPI route with two turns in one conversation.
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            first = client.post("/chat/", json={
                "message": "كم نوع غرفة في Rixos Montaza Alexandria"
            })
            assert first.status_code == 200, first.text
            followup = client.post("/chat/", json={
                "message": "طب وشرم",
                "conversation_id": first.json()["conversation_id"],
            })
            assert followup.status_code == 200, followup.text
            explicit_count = client.post("/chat/", json={
                "message": "كم نوع غرفة في شرم",
                "conversation_id": first.json()["conversation_id"],
            })
            comparison = client.post("/chat/", json={
                "message": "ايه الفرق بين انواع الغرف دي",
                "conversation_id": first.json()["conversation_id"],
            })
        for response in (followup, explicit_count):
            assert response.status_code == 200, response.text
            reply = response.json()["reply"]
            assert "العلمين" not in reply
            assert str(expected_total) in reply
            for count in expected_counts.values():
                assert str(count) in reply
            assert len(hotels) == 4
            assert f"{len(hotels)} فروع" in reply
        assert comparison.status_code == 200, comparison.text
        comparison_reply = comparison.json()["reply"]
        assert "العلمين" not in comparison_reply
        for hotel in hotels:
            for room in get_room_types_by_hotel(db, hotel.id):
                assert room.name in comparison_reply
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_room_count_and_room_followups_are_deterministic_across_city_context(db, monkeypatch):
    """Exercise the reported Arabic/English sequence through FastAPI + PostgreSQL."""
    from app.database.models import City
    from app.services import chat_service

    city = db.query(City).filter(City.name_en.ilike("%sharm%" )).first()
    hotels = get_hotels_by_city(db, city.id)
    expected_by_hotel = {
        hotel.id: (hotel.name, len({room.id for room in get_room_types_by_hotel(db, hotel.id)}))
        for hotel in hotels
    }
    all_rooms = get_room_types_by_city(db, city.id)
    expected_total = len({room.id for room in all_rooms})

    async def classify_room_task(message, conversation_context=None):
        return {"intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
                "language": "Arabic" if any(ord(char) >= 0x600 for char in message) else "English",
                "hotel_reference": "CURRENT"}

    monkeypatch.setattr(chat_service, "classify_customer_message", classify_room_task)

    async def fail_if_response_llm_used(*args, **kwargs):
        raise AssertionError("Retrieved database room facts should remain deterministic")

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fail_if_response_llm_used)

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            first = client.post("/chat/", json={
                "message": "كم نوع غرفة في Rixos Montaza Alexandria"
            })
            assert first.status_code == 200, first.text
            conversation_id = first.json()["conversation_id"]

            answers = []
            for message in (
                "طب وشرم",
                "كم نوع غرفة في شرم",
                "ايه انواع الغرف في شرم",
                "كم نوع",
                "كل فندق في شرم كم عدد الغرف فيه",
                "ايه الفرق بين انواع الغرف دي",
                "what advantages of each type",
                "اشرح المميزات بالعربي",
            ):
                response = client.post("/chat/", json={
                    "message": message,
                    "conversation_id": conversation_id,
                })
                assert response.status_code == 200, (message, response.text)
                answers.append((message, response.json()["reply"]))
            city_switch = client.post("/chat/", json={
                "message": "طب وفي اسكندرية",
                "conversation_id": conversation_id,
            })
            assert city_switch.status_code == 200, city_switch.text
            alexandria_catalog = client.post("/chat/", json={
                "message": "ايه انواع الغرف في اسكندرية",
                "conversation_id": conversation_id,
            })
            assert alexandria_catalog.status_code == 200, alexandria_catalog.text
            alexandria_comparison = client.post("/chat/", json={
                "message": "ايه الفرق بين كل نوع",
                "conversation_id": conversation_id,
            })
            assert alexandria_comparison.status_code == 200, alexandria_comparison.text
            alexandria_features = client.post("/chat/", json={
                "message": "اشرح المميزات بالعربي",
                "conversation_id": conversation_id,
            })
            assert alexandria_features.status_code == 200, alexandria_features.text

        from app.database.models import HotelProperty
        alexandria_hotel = db.query(HotelProperty).filter_by(name="Rixos Montaza Alexandria").first()
        alexandria_rooms = get_room_types_by_hotel(db, alexandria_hotel.id)

        for message, reply in answers:
            assert "العلمين" not in reply, message
        for message in ("طب وشرم", "كم نوع غرفة في شرم", "كم نوع", "كل فندق في شرم كم عدد الغرف فيه"):
            reply = next(reply for query, reply in answers if query == message)
            assert str(expected_total) in reply, message
            for _, count in expected_by_hotel.values():
                assert str(count) in reply, message
        catalog = next(reply for query, reply in answers if query == "ايه انواع الغرف في شرم")
        for hotel in hotels:
            assert hotel.name in catalog
            for room in get_room_types_by_hotel(db, hotel.id):
                assert room.name in catalog
        for message in ("ايه الفرق بين انواع الغرف دي", "what advantages of each type", "اشرح المميزات بالعربي"):
            reply = next(reply for query, reply in answers if query == message)
            assert len(reply) > 200
            for room in all_rooms:
                assert room.name in reply, (message, room.name)
        for room in alexandria_rooms:
            assert room.name in city_switch.json()["reply"]
            assert room.name in alexandria_catalog.json()["reply"]
            assert room.name in alexandria_comparison.json()["reply"]
            assert room.name in alexandria_features.json()["reply"]
        assert "Which branch" not in alexandria_comparison.json()["reply"]
        assert "الفروع" not in alexandria_comparison.json()["reply"]
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_compare_all_room_types_uses_every_stored_room_once_without_llm(db, monkeypatch):
    import asyncio
    from app.database.models import HotelProperty
    from app.services import chat_service

    hotel = db.get(HotelProperty, 3)
    rooms = get_room_types_by_hotel(db, hotel.id)

    async def fail_if_llm_used(*args, **kwargs):
        raise AssertionError("Room comparisons must be built from the complete database result")

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fail_if_llm_used)
    reply = asyncio.run(generate_room_reply(db, hotel, "English", "Compare all room types"))
    assert f"Room options ({len(rooms)})" in reply
    for room in rooms:
        assert reply.count(f"• {room.name}") == 1
    assert "not registered" not in reply.casefold()


def test_garden_feature_query_returns_only_matching_rooms_and_no_prices(db):
    import asyncio
    from app.database.models import HotelProperty

    hotel = db.get(HotelProperty, 3)
    rooms = get_room_types_by_hotel(db, hotel.id)
    matching = [room for room in rooms if "garden" in (room.view_type or "").casefold()]
    assert matching
    reply = asyncio.run(generate_room_reply(db, hotel, "English", "Which room has garden view?"))
    assert all(room.name in reply for room in matching)
    assert all(room.name not in reply for room in rooms if room not in matching)
    assert "EGP" not in reply and "base price" not in reply.casefold()
    arabic_reply = asyncio.run(generate_room_reply(db, hotel, "Arabic", "أنهي غرفة بإطلالة على الحديقة؟"))
    assert "إطلالة على الحديقة" in arabic_reply
    assert "EGP" not in arabic_reply


def test_room_feature_listing_has_no_rate_plans(db):
    import asyncio
    from app.database.models import HotelProperty

    hotel = db.get(HotelProperty, 3)
    room = next(room for room in get_room_types_by_hotel(db, hotel.id) if room.name == "Deluxe Room Sea View")
    reply = asyncio.run(generate_room_reply(db, hotel, "English", f"What are the amenities of {room.name}?"))
    assert room.name in reply
    assert "EGP" not in reply and "rate plan" not in reply.casefold()


def test_accessible_deluxe_does_not_match_duplex(db):
    rooms = get_room_types_by_hotel(db, 6)
    accessible = [room for room in rooms if room.name == "Accessible Deluxe Room"]
    assert len(accessible) == 1
    ids, status, _ = resolve_named_room_types("Accessible Deluxe Room", rooms)
    assert status == "matched" and ids == [accessible[0].id]
    ids, status, concept = resolve_named_room_types("Duplex", rooms)
    assert ids == [] and status == "missing" and concept == "Duplex"


def test_duplex_yes_followup_shows_room_options_not_branches(db, monkeypatch):
    from app.services import chat_service

    async def classify(message, conversation_context=None):
        return {
            "intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
            "language": "English", "hotel_reference": "NONE",
        }

    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            first = client.post("/chat/", json={
                "message": "Tell me about Duplex at Rixos Sharm El Sheikh"
            })
            assert first.status_code == 200, first.text
            assert "Would you like" in first.json()["reply"]
            second = client.post("/chat/", json={
                "message": "yeah", "conversation_id": first.json()["conversation_id"]
            })
        assert second.status_code == 200, second.text
        reply = second.json()["reply"]
        assert "Room types listed" in reply
        assert "branches" not in reply.casefold()
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_typoed_hotel_duplex_search_reports_no_record_without_returning_unrelated_rooms(db):
    message = "\u0639\u0627\u064a\u0632\u0629 \u0627\u0639\u0631\u0641 \u063a\u0631\u0641 \u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633 \u0641\u064a \u0633\u064a\u062c\u064a\u062a"
    hotel = find_hotel_in_message(db, message)
    assert hotel is not None and hotel.name == "Rixos Premium Seagate"
    rooms = get_room_types_by_hotel(db, hotel.id)
    room_ids, status, concept = resolve_named_room_types(message, rooms)
    assert room_ids == []
    assert status == "missing"
    assert concept == "Duplex"
    assert all("duplex" not in room.name.casefold() for room in rooms)


def test_room_name_typo_retrieves_only_the_matching_database_record(db):
    rooms = get_room_types_by_hotel(db, 3)
    matches, status, _concept = resolve_named_room_types("Familly Room Gardn View", rooms)
    expected = [room.id for room in rooms if room.name == "Family Room Garden View"]
    assert len(expected) == 1
    assert status == "matched"
    assert matches == expected


def test_amenity_typo_retrieves_only_rooms_with_the_matching_stored_feature(db):
    rooms = get_room_types_by_hotel(db, 3)
    decision, terms = resolve_room_feature_request("Does the room have kitchenettte?", rooms)
    assert decision.status == "matched"
    assert terms
    matched_ids = {
        room.id for room in rooms
        if any(term in terms for term in getattr(room, "indoor_amenities", []) or [])
        or any(term in terms for term in getattr(room, "outdoor_amenities", []) or [])
        or any(getattr(link, "feature", None) and link.feature.name in terms for link in room.feature_links)
    }
    assert matched_ids
    assert len(matched_ids) < len(rooms)


def test_arabic_duplex_request_with_seagate_alias_returns_explicit_no_record(db, monkeypatch):
    from app.services import chat_service

    async def classify(message, conversation_context=None):
        return {
            "intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
            "language": "Arabic", "hotel_reference": "NONE",
        }

    async def fail_if_llm_used(*args, **kwargs):
        raise AssertionError("A database room miss must be answered deterministically")

    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fail_if_llm_used)
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.post("/chat/", json={
                "message": "\u0639\u0627\u064a\u0632\u0629 \u0627\u0639\u0631\u0641 \u063a\u0631\u0641 \u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633 \u0641\u064a \u0633\u064a\u062c\u064a\u062a",
            })
        assert response.status_code == 200, response.text
        reply = response.json()["reply"]
        assert "\u062f\u0648\u0628\u0644\u0643\u0633" in reply
        assert "\u0647\u0644 \u062a\u0631\u064a\u062f" in reply
        assert "Family Room Garden View" not in reply
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_common_transposition_typo_is_high_confidence_but_not_a_database_alias():
    decision = match_aliases("doplex", ["duplex"])
    assert decision.status == "clarify"
    assert decision.confidence >= 0.76


