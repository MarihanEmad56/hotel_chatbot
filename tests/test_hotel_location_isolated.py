from types import SimpleNamespace

import pytest

from app.services import agent_service, chat_service
from app.services.hotel_operations_service import (
    format_location_reply,
    hotel_map_url,
    is_hotel_location_request,
)


@pytest.mark.parametrize(
    ("name", "latitude", "longitude", "saved_url"),
    [
        ("Rixos Montaza Alexandria", 31.287009, 30.021379, "31.2870090,30.0213790"),
        ("Rixos Premium Alamein", 30.8563296, 28.9520377, "30.8563296,28.9520377"),
        ("Rixos Premium Seagate", 28.0382366483, 34.4313179836, "28.0382366483,34.4313179836"),
        ("Rixos Premium Magawish Suites & Villas", 27.1466395, 33.829953, "27.1466395,33.8299530"),
        ("Rixos Radamis Sharm El Sheikh", 28.007392215954837, 34.427579167889725, "28.0073922,34.4275792"),
        ("Rixos Sharm El Sheikh", 28.02963, 34.43805, "28.0296300,34.4380500"),
        ("Club Privé by Rixos Sharm El Sheikh", 28.0072645, 34.427572, "28.0072645,34.4275720"),
    ],
)
def test_all_seven_registered_hotel_locations_use_their_saved_map_link(name, latitude, longitude, saved_url):
    info = {
        "latitude": latitude,
        "longitude": longitude,
        "google_maps_url": f"https://www.google.com/maps/search/?api=1&query={saved_url}",
    }
    reply = format_location_reply(info, name, [], "English")

    assert hotel_map_url(info) == info["google_maps_url"]
    assert info["google_maps_url"] in reply


def _hotel(hotel_id, name, city_name, city_name_en):
    city = SimpleNamespace(id=hotel_id, name=city_name, name_en=city_name_en)
    return SimpleNamespace(
        id=hotel_id,
        name=name,
        city_id=hotel_id,
        city=city,
        brand=None,
        address=None,
        latitude=None,
        longitude=None,
        google_maps_url=None,
        phone=None,
        email=None,
    )


def _install_chat_pipeline_mocks(monkeypatch, hotels, cities, initial_context):
    """Install read-only fakes for the real chat pipeline and return its state/run helper."""
    by_id = {hotel.id: hotel for hotel in hotels}
    state = dict(initial_context)
    hotel_info = {
        hotel.id: {
            "id": hotel.id,
            "name": hotel.name,
            "city": hotel.city.name_en,
            "address": f"Registered address for {hotel.name}",
            "latitude": 28.0 + hotel.id / 1000,
            "longitude": 34.0 + hotel.id / 1000,
            "google_maps_url": f"https://maps.example/hotel-{hotel.id}",
        }
        for hotel in hotels
    }

    def find_city(_db=None, message="", **kwargs):
        message = kwargs.get("message", message)
        text = message.casefold()
        if "شرم الشيخ" in message or "sharm" in text:
            return cities["sharm"]
        if "العلمين الجديدة" in message or "new alamein" in text:
            return cities["new_alamein"]
        if "العلمين" in message or "alamein" in text:
            return cities["alamein"]
        return None

    def find_hotel(_db=None, message="", **kwargs):
        message = kwargs.get("message", message)
        text = message.casefold()
        return next((hotel for hotel in hotels if hotel.name.casefold() in text), None)

    async def forbidden(*_args, **_kwargs):
        raise AssertionError("A clear location turn must not call a classifier, response LLM, or RAG.")

    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args, **_kwargs: dict(state))

    def update_context(_db=None, _conversation_id=None, updates=None, **kwargs):
        updates = kwargs.get("updates", updates) or {}
        state.update(updates)
        return dict(state)

    monkeypatch.setattr(chat_service, "update_booking_context", update_context)
    monkeypatch.setattr(chat_service, "find_city_in_message", find_city)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", find_hotel)
    monkeypatch.setattr(chat_service, "get_all_hotels", lambda *_args, **_kwargs: hotels)
    monkeypatch.setattr(
        chat_service,
        "get_hotels_by_city",
        lambda _db=None, city_id=None, **kwargs: [
            hotel for hotel in hotels if hotel.city_id == kwargs.get("city_id", city_id)
        ],
    )
    monkeypatch.setattr(chat_service, "get_hotel_by_id", lambda _db, hotel_id: by_id.get(hotel_id))
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args: [])
    monkeypatch.setattr(chat_service, "get_brand_hotels_in_message_city", lambda **_kwargs: [])
    monkeypatch.setattr(chat_service, "find_brand_in_conversation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_hotel_in_conversation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "classify_customer_message", forbidden)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", forbidden)
    monkeypatch.setattr(chat_service, "retrieve_evidence", forbidden)
    monkeypatch.setattr(
        chat_service,
        "get_hotel_information",
        lambda _db=None, hotel_id=None, **kwargs: dict(hotel_info[kwargs.get("hotel_id", hotel_id)]),
    )
    monkeypatch.setattr(chat_service, "get_hotel_airports", lambda *_args: [])
    monkeypatch.setattr(
        chat_service,
        "save_message",
        lambda *, content, **_kwargs: SimpleNamespace(content=content),
    )

    async def run(message):
        conversation = SimpleNamespace(id=41, conversation_id="fake-conversation")
        return await chat_service._run_pipeline(
            object(), message, conversation, SimpleNamespace(id=99), [], 0.0
        )

    return state, run


def _location_catalog():
    sharm = SimpleNamespace(id=1, name="شرم الشيخ", name_en="Sharm El Sheikh")
    new_alamein = SimpleNamespace(id=2, name="العلمين الجديدة", name_en="New Alamein")
    alamein = SimpleNamespace(id=8, name="العلمين", name_en="Alamein")
    cities = {"sharm": sharm, "new_alamein": new_alamein, "alamein": alamein}
    hotels = [
        _hotel(3, "Rixos Premium Seagate", sharm.name, sharm.name_en),
        _hotel(5, "Rixos Radamis Sharm El Sheikh", sharm.name, sharm.name_en),
        _hotel(6, "Rixos Sharm El Sheikh", sharm.name, sharm.name_en),
        _hotel(7, "Club Privé by Rixos Sharm El Sheikh", sharm.name, sharm.name_en),
        _hotel(2, "Rixos Premium Alamein", new_alamein.name, new_alamein.name_en),
        _hotel(8, "Rixos Alamein", alamein.name, alamein.name_en),
    ]
    for hotel in hotels:
        city = sharm if hotel.id in {3, 5, 6, 7} else new_alamein if hotel.id == 2 else alamein
        hotel.city = city
        hotel.city_id = city.id
    return hotels, cities


ARABIC_LOCATION_PHRASES = [
    "ابعتلي اللوكيشن",
    "ممكن اللوكيشن؟",
    "فين اللوكيشن؟",
    "عايزة موقع الفندق",
    "ابعت الموقع",
    "ممكن تبعتلي مكان الفندق؟",
    "عايزة العنوان",
    "الفندق فين؟",
]


def test_ambiguous_fragments_are_not_forced_into_hotel_location_flow():
    assert not is_hotel_location_request("فين؟")
    assert not is_hotel_location_request("ابعتلي")
    assert not is_hotel_location_request("Where?")


@pytest.mark.parametrize("message", ARABIC_LOCATION_PHRASES)
def test_arabic_location_phrasings_take_the_mocked_chat_pipeline_without_llm(monkeypatch, message):
    hotels, cities = _location_catalog()
    selected = next(hotel for hotel in hotels if hotel.id == 5)
    _state, run = _install_chat_pipeline_mocks(
        monkeypatch,
        hotels,
        cities,
        {"current_hotel_id": selected.id, "current_city_id": selected.city_id, "current_topic": "hotel_overview"},
    )

    result = pytest.importorskip("asyncio").run(run(message))

    assert "Rixos Radamis Sharm El Sheikh" in result["reply"]
    assert "https://maps.example/hotel-5" in result["reply"]


@pytest.mark.parametrize("message", ARABIC_LOCATION_PHRASES + [
    "Where is Rixos Radamis?",
    "Send me the hotel location",
    "Could you share the map?",
])
@pytest.mark.asyncio
async def test_agent_skips_planner_for_clear_location_phrases(monkeypatch, message):
    async def forbidden_plan(*_args, **_kwargs):
        raise AssertionError("The Agent planner must be bypassed for clear location requests.")

    monkeypatch.setattr(agent_service, "plan", forbidden_plan)

    result = await agent_service._run_agent_internal(
        db=object(),
        message=message,
        conversation_id="fake-conversation",
        conversation_context=[],
        booking_context={"current_hotel_id": 5},
    )

    assert result is None


@pytest.mark.parametrize(
    ("city_message", "expected_names"),
    [
        ("فين شرم الشيخ؟", ("Seagate", "Radamis", "Club Privé")),
        ("فين العلمين؟", ("Rixos Alamein", "Rixos Premium Alamein")),
    ],
)
@pytest.mark.asyncio
async def test_pending_city_location_does_not_fall_back_to_previous_hotel(monkeypatch, city_message, expected_names):
    hotels, cities = _location_catalog()
    previous_hotel = next(hotel for hotel in hotels if hotel.id == 3)
    state, run = _install_chat_pipeline_mocks(
        monkeypatch,
        hotels,
        cities,
        {"current_hotel_id": previous_hotel.id, "current_city_id": previous_hotel.city_id, "current_topic": "hotel_overview"},
    )

    first = await run(city_message)
    assert "تقصد أنهي فرع؟" in first["reply"]
    assert state["pending_intent"] == "HOTEL_LOCATION_INQUIRY"
    assert state["pending_message"] == city_message
    assert state["current_hotel_id"] == previous_hotel.id

    followup = await run("ابعتلي اللوكيشن")

    assert "تقصد أنهي فرع؟" in followup["reply"]
    assert "maps.example" not in followup["reply"]
    assert state["pending_intent"] == "HOTEL_LOCATION_INQUIRY"
    assert state["pending_message"] == city_message
    assert state["current_hotel_id"] == previous_hotel.id


@pytest.mark.asyncio
async def test_explicit_radamis_location_overrides_seagate_context_in_chat_pipeline(monkeypatch):
    hotels, cities = _location_catalog()
    seagate = next(hotel for hotel in hotels if hotel.id == 3)
    radamis = next(hotel for hotel in hotels if hotel.id == 5)
    state, run = _install_chat_pipeline_mocks(
        monkeypatch,
        hotels,
        cities,
        {"current_hotel_id": seagate.id, "current_city_id": seagate.city_id, "current_topic": "hotel_overview"},
    )

    result = await run("عايزة موقع Rixos Radamis Sharm El Sheikh")

    assert "Rixos Radamis Sharm El Sheikh" in result["reply"]
    assert "https://maps.example/hotel-5" in result["reply"]
    assert "https://maps.example/hotel-3" not in result["reply"]
    assert state["current_hotel_id"] == radamis.id
    assert state["current_city_id"] == radamis.city_id
    assert state["current_topic"] == "hotel_location"


def test_location_formatter_uses_stored_url_and_shows_hotel_and_address():
    info = {
        "city": "New Alamein",
        "address": "Kilo 107 North Coastal Road",
        "latitude": 30.8,
        "longitude": 28.9,
        "google_maps_url": "https://maps.example/official-hotel-pin",
    }

    reply = format_location_reply(info, "Rixos Premium Alamein", [], "English")

    assert "Rixos Premium Alamein" in reply
    assert "Kilo 107 North Coastal Road" in reply
    assert "https://maps.example/official-hotel-pin" in reply
    assert hotel_map_url(info) == info["google_maps_url"]


def test_location_formatter_builds_link_only_from_a_complete_valid_pair():
    info = {"latitude": "28.0072645", "longitude": "34.4275720", "address": "Nabq Bay"}
    expected = "https://www.google.com/maps/search/?api=1&query=28.0072645,34.4275720"
    assert hotel_map_url(info) == expected
    assert expected in format_location_reply(info, "Club Privé by Rixos Sharm El Sheikh", [], "English")

    missing = {"latitude": 30.8, "longitude": None, "address": None}
    assert hotel_map_url(missing) is None
    reply = format_location_reply(missing, "Rixos Alamein", [], "English")
    assert "Rixos Alamein" in reply
    assert "No address is recorded" in reply
    assert "No map location is recorded" in reply
    assert "maps.google" not in reply
    assert "30.8" not in reply


def test_radamis_and_club_prive_keep_distinct_saved_map_links():
    radamis = {
        "latitude": 28.007392215954837,
        "longitude": 34.427579167889725,
        "google_maps_url": "https://maps.example/radamis",
    }
    club_prive = {
        "latitude": 28.0072645,
        "longitude": 34.427572,
        "google_maps_url": "https://maps.example/club-prive",
    }

    radamis_reply = format_location_reply(radamis, "Rixos Radamis Sharm El Sheikh", [], "English")
    prive_reply = format_location_reply(club_prive, "Club Privé by Rixos Sharm El Sheikh", [], "English")

    assert "https://maps.example/radamis" in radamis_reply
    assert "https://maps.example/club-prive" not in radamis_reply
    assert "https://maps.example/club-prive" in prive_reply
    assert "https://maps.example/radamis" not in prive_reply


@pytest.mark.asyncio
async def test_location_intent_routes_to_deterministic_pipeline_and_avoids_rag(monkeypatch):
    assert is_hotel_location_request("Where is the hotel? ")
    assert is_hotel_location_request("ممكن العنوان؟")
    assert agent_service.pipeline_owns("Send me the map location", {})

    hotel = _hotel(2, "Rixos Premium Alamein", "العلمين الجديدة", "New Alamein")
    info = {
        "id": hotel.id,
        "name": hotel.name,
        "city": "New Alamein",
        "address": "Kilo 107 North Coastal Road",
        "latitude": 30.8563296,
        "longitude": 28.9520377,
        "google_maps_url": None,
    }

    async def forbidden(*_args, **_kwargs):
        raise AssertionError("Location requests must not invoke RAG or the LLM.")

    monkeypatch.setattr(chat_service, "get_hotel_information", lambda **_kwargs: dict(info))
    monkeypatch.setattr(chat_service, "get_hotel_airports", lambda *_args: [])
    monkeypatch.setattr(chat_service, "retrieve_evidence", forbidden)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", forbidden)

    reply = await chat_service.generate_hotel_information_reply(
        db=object(), message="Where is the hotel?", language="English",
        intent="HOTEL_LOCATION_INQUIRY", hotel=hotel,
    )
    assert hotel.name in reply
    assert "Kilo 107 North Coastal Road" in reply
    assert "30.8563296,28.9520377" in reply


def test_generic_alamein_location_asks_for_branch_but_specific_new_alamein_does_not(monkeypatch):
    alamein = _hotel(8, "Rixos Alamein", "العلمين", "Alamein")
    new_alamein = _hotel(2, "Rixos Premium Alamein", "العلمين الجديدة", "New Alamein")
    monkeypatch.setattr(chat_service, "get_hotels_by_city", lambda _db, city_id: [new_alamein] if city_id == 2 else [alamein])
    monkeypatch.setattr(chat_service, "get_all_hotels", lambda **_kwargs: [alamein, new_alamein])

    generic = chat_service.get_location_city_candidates(object(), new_alamein.city, "فين العلمين؟")
    specific = chat_service.get_location_city_candidates(object(), new_alamein.city, "فين New Alamein؟")

    assert {hotel.id for hotel in generic} == {2, 8}
    assert [hotel.id for hotel in specific] == [2]
    clarification = chat_service.generate_branch_choices_reply(generic, "Arabic", "العلمين")
    assert "1." in clarification and "2." in clarification
    assert "تقصد أنهي فرع؟" in clarification


def test_sharm_city_location_remains_ambiguous_and_explicit_hotel_beats_context(monkeypatch):
    sharm_hotels = [
        _hotel(3, "Rixos Premium Seagate", "شرم الشيخ", "Sharm El Sheikh"),
        _hotel(5, "Rixos Radamis Sharm El Sheikh", "شرم الشيخ", "Sharm El Sheikh"),
        _hotel(6, "Rixos Sharm El Sheikh", "شرم الشيخ", "Sharm El Sheikh"),
        _hotel(7, "Club Privé by Rixos Sharm El Sheikh", "شرم الشيخ", "Sharm El Sheikh"),
    ]
    monkeypatch.setattr(chat_service, "get_hotels_by_city", lambda *_args, **_kwargs: sharm_hotels)
    monkeypatch.setattr(chat_service, "get_all_hotels", lambda **_kwargs: sharm_hotels)

    city_matches = chat_service.get_location_city_candidates(
        object(), sharm_hotels[0].city, "فين شرم الشيخ؟"
    )
    selected = chat_service.select_location_hotel(
        sharm_hotels[1], city_matches, sharm_hotels[0],
        explicit_city=True, allow_context=True,
    )
    ambiguous = chat_service.select_location_hotel(
        None, city_matches, sharm_hotels[0], explicit_city=True, allow_context=True,
    )
    followup = chat_service.select_location_hotel(
        None, [], sharm_hotels[0], explicit_city=False, allow_context=True,
    )

    assert len(city_matches) == 4
    assert selected is sharm_hotels[1]
    assert ambiguous is None
    assert followup is sharm_hotels[0]


@pytest.mark.asyncio
async def test_agent_location_tool_uses_the_same_formatter_and_hotel_specific_url(monkeypatch):
    hotel = _hotel(5, "Rixos Radamis Sharm El Sheikh", "شرم الشيخ", "Sharm El Sheikh")
    info = {
        "city": "Sharm El Sheikh",
        "address": "Nabq Bay, 46619 Sharm El Sheikh, South Sinai",
        "latitude": 28.007392215954837,
        "longitude": 34.427579167889725,
        "google_maps_url": "https://maps.example/radamis-pin",
        "phone": None,
        "email": None,
    }
    monkeypatch.setattr(agent_service, "_resolve_hotel", lambda *_args: hotel)
    monkeypatch.setattr(chat_service, "get_hotel_information", lambda **_kwargs: dict(info))
    from app.services import hotel_operations_service as ops
    monkeypatch.setattr(ops, "get_hotel_airports", lambda *_args: [])

    result, selected = await agent_service._execute(
        object(),
        {"tool": "contact_location", "args": {"hotel": "CURRENT"}},
        "English",
        "Where is it?",
        hotel,
        "isolated-location-test",
    )

    expected = format_location_reply(info, hotel.name, [], "English")
    assert selected is hotel
    assert result.startswith(expected)
    assert "https://maps.example/radamis-pin" in result


@pytest.mark.asyncio
async def test_multiturn_location_facility_service_and_policy_context_stays_with_selected_hotel(monkeypatch):
    hotels, cities = _location_catalog()
    seagate = next(hotel for hotel in hotels if hotel.id == 3)
    radamis = next(hotel for hotel in hotels if hotel.id == 5)
    seagate.brand = SimpleNamespace(name="Rixos")
    radamis.brand = SimpleNamespace(name="Rixos")
    state, run = _install_chat_pipeline_mocks(
        monkeypatch,
        hotels,
        cities,
        {"current_hotel_id": seagate.id, "current_city_id": seagate.city_id, "current_topic": "hotel_overview"},
    )

    infos = {
        seagate.id: {
            "id": seagate.id, "name": seagate.name, "city": "Sharm El Sheikh",
            "address": "Seagate registered address", "latitude": 28.0, "longitude": 34.0,
            "google_maps_url": "https://maps.example/seagate", "description": None,
            "highlights": [], "service_information": "Seagate spa appointments: 09:00-18:00.",
            "service_information_ar": "مواعيد سبا سيجيت من 09:00 إلى 18:00.",
        },
        radamis.id: {
            "id": radamis.id, "name": radamis.name, "city": "Sharm El Sheikh",
            "address": "Radamis registered address", "latitude": 28.01, "longitude": 34.01,
            "google_maps_url": "https://maps.example/radamis", "description": None,
            "highlights": [], "service_information": "Radamis spa appointments: 10:00-16:00.",
            "service_information_ar": "مواعيد سبا راداميس من 10:00 إلى 16:00.",
        },
    }
    facilities = {
        seagate.id: [{
            "name": "Swimming Pool", "code": "SWIMMING_POOL", "is_available": True,
            "description": None, "location": "Main building", "operating_hours": {"daily": "08:00-20:00"},
            "attributes": {"heated": True}, "additional_charge": False,
            "reservation_required": False,
        }],
        radamis.id: [{
            "name": "Swimming Pool", "code": "SWIMMING_POOL", "is_available": False,
            "description": None, "location": None, "operating_hours": {},
            "attributes": {}, "additional_charge": None, "reservation_required": False,
        }, {
            "name": "Spa", "code": "SPA", "is_available": True,
            "description": None, "location": "Wellness building",
            "operating_hours": {"daily": "10:00-16:00"},
            "attributes": {}, "additional_charge": None, "reservation_required": True,
        }],
    }
    airports = {
        seagate.id: [{
            "name": "Sharm El Sheikh International Airport", "name_ar": "مطار شرم الشيخ",
            "iata_code": "SSH", "distance_km": 12.0, "drive_time_minutes": 20,
            "is_primary": True, "transfer_options": [],
        }],
        radamis.id: [{
            "name": "Sharm El Sheikh International Airport", "name_ar": "مطار شرم الشيخ",
            "iata_code": "SSH", "distance_km": 25.0, "drive_time_minutes": 35,
            "is_primary": True, "transfer_options": [],
        }],
    }
    policies = {
        seagate.id: [{
            "policy_type": "CANCELLATION", "title": "Cancellation", "title_ar": "الإلغاء",
            "description": "Seagate cancellation terms are not registered.",
            "description_ar": "شروط إلغاء سيجيت غير مسجلة.",
        }],
        radamis.id: [
            {
                "policy_type": "CANCELLATION", "title": "Cancellation", "title_ar": "الإلغاء",
                "description": "Radamis cancellation is free up to 48 hours before arrival.",
                "description_ar": "يمكن إلغاء حجز راداميس مجانًا حتى 48 ساعة قبل الوصول.",
            },
            {
                "policy_type": "CHECK_IN", "title": "Check-in", "title_ar": "تسجيل الوصول",
                "description": "Radamis check-in starts at 15:00.",
                "description_ar": "يبدأ تسجيل الوصول في راداميس الساعة 15:00.",
            },
        ],
    }

    async def classify(*, message, conversation_context=None):
        text = message.casefold()
        if "airport" in text or "مطار" in message:
            intent = "HOTEL_TRANSPORTATION_INQUIRY"
        elif "policy" in text or "cancellation" in text or "check-in" in text or "التسجيل" in message:
            intent = "HOTEL_POLICY_INQUIRY"
        elif "facilit" in text or "pool" in text or "مسبح" in message:
            intent = "HOTEL_FACILITY_INQUIRY"
        else:
            intent = "HOTEL_SERVICE_INQUIRY"
        return {
            "intent": intent, "category": "HOTEL",
            "language": "Arabic" if any("\u0600" <= char <= "\u06ff" for char in message) else "English",
            "hotel_reference": "CURRENT",
        }

    async def grounded_with_registered_service(*, fallback_reply, customer_message, language, hotel=None, **kwargs):
        text = customer_message.casefold()
        if hotel and ("service" in text or "spa" in text or "سبا" in customer_message):
            key = "service_information_ar" if language == "Arabic" else "service_information"
            return hotel.get(key) or fallback_reply
        return fallback_reply

    def get_facilities(*, db, hotel_name):
        match = next(hotel for hotel in hotels if hotel.name == hotel_name)
        return {"hotel_id": match.id, "hotel_name": match.name, "facilities": facilities[match.id]}

    def get_policies(_db, hotel_id):
        return policies[hotel_id]

    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(
        chat_service,
        "get_hotel_by_id",
        lambda _db=None, hotel_id=None, **kwargs: next(
            (hotel for hotel in hotels if hotel.id == kwargs.get("hotel_id", hotel_id)), None
        ),
    )
    monkeypatch.setattr(chat_service, "get_hotel_information", lambda *, hotel_id, **_kwargs: dict(infos[hotel_id]))
    monkeypatch.setattr(chat_service, "get_hotel_facilities_by_name", get_facilities)
    monkeypatch.setattr(chat_service, "get_hotel_policies", get_policies)
    monkeypatch.setattr(chat_service, "get_hotel_restaurants", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "search_hotel_faqs", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "get_room_inventory", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "get_hotel_airports", lambda _db, hotel_id: airports[hotel_id])
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", grounded_with_registered_service)

    location = await run("Where is Rixos Premium Seagate?")
    assert "Seagate registered address" in location["reply"]
    assert "https://maps.example/seagate" in location["reply"]
    assert state["current_hotel_id"] == seagate.id

    nearest_airport = await run("وإيه أقرب مطار؟")
    assert "مطار شرم الشيخ" in nearest_airport["reply"]
    assert "12 كم" in nearest_airport["reply"]
    assert state["current_hotel_id"] == seagate.id

    facility_list = await run("What facilities are available at Seagate?")
    assert "Swimming Pool: Available" in facility_list["reply"]

    pool_followup = await run("Is the pool heated?")
    assert "The pool is heated" in pool_followup["reply"]
    assert "08:00-20:00" in pool_followup["reply"]
    assert "Radamis" not in pool_followup["reply"]

    service_question = await run("What services are available at Rixos Radamis Sharm El Sheikh?")
    assert "Radamis spa appointments: 10:00-16:00" in service_question["reply"]
    assert "Seagate" not in service_question["reply"]
    assert state["current_hotel_id"] == radamis.id
    assert state["current_topic"] == "hotel_service"

    service_followup = await run("ومواعيد السبا؟")
    assert "المواعيد: 10:00-16:00" in service_followup["reply"]
    assert "09:00-18:00" not in service_followup["reply"]

    cancellation = await run("What is the cancellation policy?")
    assert "Radamis cancellation is free up to 48 hours" in cancellation["reply"]
    assert "Seagate" not in cancellation["reply"]

    check_in_followup = await run("ووقت التسجيل؟")
    assert "يبدأ تسجيل الوصول في راداميس الساعة 15:00" in check_in_followup["reply"]
    assert state["current_hotel_id"] == radamis.id

    missing_pet_policy = await run("What is the pet policy?")
    assert "pet" not in missing_pet_policy["reply"].casefold()
    assert "Radamis cancellation" not in missing_pet_policy["reply"]
    assert state["current_hotel_id"] == radamis.id

    location_followup = await run("ممكن تبعتلي اللوكيشن؟")
    assert "Radamis registered address" in location_followup["reply"]
    assert "https://maps.example/radamis" in location_followup["reply"]
    assert "maps.example/seagate" not in location_followup["reply"]
