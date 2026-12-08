from types import SimpleNamespace

import pytest

from app.services import agent_service, chat_service, hotel_operations_service
from app.services.hotel_operations_service import (
    _format_transfer_price,
    _names_unmatched_airport,
    detect_transport_vehicle_type,
    format_transport_reply,
    get_hotel_airports,
    resolve_transport_selection,
)


def _option(vehicle_type, *, price=100, currency="USD", basis="PER_VEHICLE", one_way=True,
            round_trip=None, status="VERIFIED"):
    return {
        "vehicle_type": vehicle_type,
        "vehicle_name_ar": None,
        "passenger_capacity": 3,
        "pricing_basis": basis,
        "price_amount": price,
        "currency_code": currency,
        "one_way": one_way,
        "round_trip_price": round_trip,
        "data_status": status,
    }


def _airport(code, name, options):
    return {
        "name": name,
        "name_ar": None,
        "iata_code": code,
        "distance_km": 12.0,
        "drive_time_minutes": 20,
        "is_primary": code == "SSH",
        "taxi_fare_min": None,
        "taxi_fare_max": None,
        "transfer_options": options,
    }


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("private car", "PRIVATE_CAR"),
        ("minivan", "MINIVAN"),
        ("shared bus", "SHARED_SHUTTLE"),
        ("shared shuttle", "SHARED_SHUTTLE"),
        ("العربية الخاصة", "PRIVATE_CAR"),
    ],
)
def test_vehicle_phrases_resolve_to_exact_transfer_types(phrase, expected):
    assert detect_transport_vehicle_type(phrase) == expected


def test_selected_airport_and_private_car_are_retained_for_followup():
    airports = [
        _airport("SSH", "Sharm El Sheikh International Airport", [
            _option("PRIVATE_CAR"), _option("MINIVAN"), _option("SHARED_SHUTTLE"),
        ]),
        _airport("CAI", "Cairo International Airport", [_option("PRIVATE_CAR", price=900)]),
    ]
    prior = {
        "current_hotel_id": 41,
        "current_topic": "transportation",
        "current_airport_code": "SSH",
        "current_vehicle_type": None,
    }

    selected, code, vehicle = resolve_transport_selection(
        airports, "How much is the private car?", prior, 41
    )

    assert code == "SSH"
    assert vehicle == "PRIVATE_CAR"
    assert [airport["iata_code"] for airport in selected] == ["SSH"]
    assert [option["vehicle_type"] for option in selected[0]["transfer_options"]] == ["PRIVATE_CAR"]


def test_explicit_airport_choice_is_saved_for_the_next_vehicle_price_question():
    airports = [
        _airport("SSH", "Sharm El Sheikh International Airport", [
            _option("PRIVATE_CAR", price=400), _option("MINIVAN", price=600),
        ]),
        _airport("CAI", "Cairo International Airport", [_option("PRIVATE_CAR", price=900)]),
    ]
    first, code, vehicle = resolve_transport_selection(
        airports, "What transfers are available at SSH airport?", {}, 41
    )
    assert code == "SSH"
    assert vehicle is None
    assert [row["iata_code"] for row in first] == ["SSH"]

    cairo, cairo_code, _ = resolve_transport_selection(airports, "Cairo airport", {}, 41)
    assert cairo_code == "CAI"
    assert [row["iata_code"] for row in cairo] == ["CAI"]

    followup, code, vehicle = resolve_transport_selection(
        airports,
        "طب العربية الخاصة بكام؟",
        {"current_hotel_id": 41, "current_topic": "transportation", "current_airport_code": code},
        41,
    )
    assert code == "SSH"
    assert vehicle == "PRIVATE_CAR"
    assert [row["iata_code"] for row in followup] == ["SSH"]
    assert [option["price_amount"] for option in followup[0]["transfer_options"]] == [400]


def test_vehicle_type_is_kept_for_followup_and_all_types_map_to_their_sql_code():
    airports = [_airport("SSH", "Sharm Airport", [
        _option("PRIVATE_CAR"), _option("MINIVAN"), _option("SHARED_SHUTTLE"),
    ])]
    for phrase, expected in (
        ("private car price", "PRIVATE_CAR"),
        ("minivan price", "MINIVAN"),
        ("shared bus price", "SHARED_SHUTTLE"),
    ):
        selected, _, vehicle = resolve_transport_selection(airports, phrase, {}, 41)
        assert vehicle == expected
        assert [item["vehicle_type"] for item in selected[0]["transfer_options"]] == [expected]

    followup, _, vehicle = resolve_transport_selection(
        airports,
        "How much is it?",
        {"current_hotel_id": 41, "current_topic": "transportation", "current_vehicle_type": "MINIVAN"},
        41,
    )
    assert vehicle == "MINIVAN"
    assert [item["vehicle_type"] for item in followup[0]["transfer_options"]] == ["MINIVAN"]


def test_hotel_change_does_not_reuse_previous_airport_or_vehicle():
    new_hotel_airports = [
        _airport("HRG", "Hurghada International Airport", [_option("PRIVATE_CAR", price=250, currency="EUR")]),
    ]
    selected, code, vehicle = resolve_transport_selection(
        new_hotel_airports,
        "How much is it?",
        {"current_hotel_id": 41, "current_topic": "transportation", "current_airport_code": "SSH", "current_vehicle_type": "MINIVAN"},
        42,
    )
    assert code is None and vehicle is None
    assert [item["iata_code"] for item in selected] == ["HRG"]
    assert [item["vehicle_type"] for item in selected[0]["transfer_options"]] == ["PRIVATE_CAR"]


@pytest.mark.parametrize(
    "message",
    [
        "What is the transfer price from Cairo airport?",
        "ما سعر النقل من مطار دبي؟",
    ],
)
def test_unlisted_explicit_airport_does_not_fall_back_to_saved_airport(message):
    airports = [
        _airport("SSH", "Sharm El Sheikh International Airport", [_option("PRIVATE_CAR", price=400)]),
        _airport("HRG", "Hurghada International Airport", [_option("MINIVAN", price=900)]),
    ]
    selected, code, vehicle = resolve_transport_selection(
        airports,
        message,
        {"current_hotel_id": 41, "current_topic": "transportation", "current_airport_code": "SSH"},
        41,
    )
    assert code is None
    assert vehicle is None
    assert selected == []
    reply = format_transport_reply(selected, "Hotel", "English")
    assert "400" not in reply
    assert "900" not in reply


@pytest.mark.parametrize(
    "message",
    [
        "How far is the airport from the hotel?",
        "Do you offer airport pickup?",
        "Is airport transfer available?",
        "Show airport transfers for Alexandria Branch.",
        "List airport transfer options for Alexandria Branch.",
        "\u0627\u0639\u0631\u0636\u0648\u0627 \u0627\u0646\u062a\u0642\u0627\u0644\u0627\u062a \u0627\u0644\u0645\u0637\u0627\u0631 \u0644\u0641\u0631\u0639 \u0627\u0644\u0625\u0633\u0643\u0646\u062f\u0631\u064a\u0629.",
        "الفندق ده بعيد عن المطار قد ايه؟",
        "هل فيه توصيل من المطار؟",
        "عندكم استقبال من المطار؟",
    ],
)
def test_general_airport_questions_keep_registered_hotel_airports(message):
    airports = [
        _airport("SSH", "Sharm El Sheikh International Airport", [_option("PRIVATE_CAR", price=400)]),
        _airport("CAI", "Cairo International Airport", [_option("MINIVAN", price=900)]),
    ]
    assert _names_unmatched_airport(message) is False
    selected, code, _vehicle = resolve_transport_selection(airports, message, {}, 41)
    assert code is None
    assert [item["iata_code"] for item in selected] == ["SSH", "CAI"]
    reply = format_transport_reply(selected, "Hotel", "English")
    assert "400" in reply
    assert "900" in reply


def test_chat_clears_transport_context_when_hotel_changes(monkeypatch):
    previous = {
        "current_hotel_id": 41,
        "current_airport_code": "SSH",
        "current_vehicle_type": "PRIVATE_CAR",
    }
    saved = {}
    monkeypatch.setattr(chat_service, "get_booking_context", lambda *_args: previous)
    monkeypatch.setattr(
        chat_service,
        "update_booking_context",
        lambda _db, _conversation_id, updates: saved.update(updates),
    )
    conversation = SimpleNamespace(conversation_id="chat-context")
    new_hotel = SimpleNamespace(id=42, city_id=3)

    chat_service._save_followup_entities(
        object(), conversation, new_hotel, "HOTEL_GENERAL_INQUIRY", "Tell me about it", "English"
    )

    assert saved["current_hotel_id"] == 42
    assert saved["current_airport_code"] is None
    assert saved["current_vehicle_type"] is None


@pytest.mark.asyncio
async def test_agent_clears_transport_context_when_hotel_changes(monkeypatch):
    new_hotel = SimpleNamespace(id=42, city_id=3, name="Hotel 42", city=None, brand=None)
    state = {
        "current_hotel_id": 41,
        "current_airport_code": "SSH",
        "current_vehicle_type": "PRIVATE_CAR",
    }
    async def plan_new_hotel(*_args):
        return ([{"tool": "hotel_overview", "args": {"hotel": "Hotel 42"}}], "English")

    async def hotel_reply(**_kwargs):
        return "Hotel facts."

    async def polish_reply(reply, *_args, **_kwargs):
        return reply

    monkeypatch.setattr(agent_service, "agent_enabled", lambda: True)
    monkeypatch.setattr(agent_service, "detect_social_act", lambda *_args: None)
    monkeypatch.setattr(agent_service, "pipeline_owns", lambda *_args: False)
    monkeypatch.setattr(agent_service, "plan", plan_new_hotel)
    monkeypatch.setattr(agent_service, "_resolve_hotel", lambda *_args: new_hotel)
    monkeypatch.setattr(chat_service, "is_room_recommendation_request", lambda *_args: False)
    monkeypatch.setattr(chat_service, "get_all_hotels", lambda **_kwargs: [new_hotel])
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda *_args: "Hotel 42")
    monkeypatch.setattr(
        chat_service,
        "generate_hotel_information_reply",
        hotel_reply,
    )
    monkeypatch.setattr(
        "app.services.booking_context_service.update_booking_context",
        lambda _db, _conversation_id, updates: state.update(updates),
    )
    monkeypatch.setattr("app.services.humanizer_service.polish_reply", polish_reply)

    await agent_service._run_agent_internal(
        object(), "Tell me about Hotel 42", "agent-context", [],
        {"current_hotel_id": 41, "current_airport_code": "SSH", "current_vehicle_type": "PRIVATE_CAR"},
    )

    assert state["current_hotel_id"] == 42
    assert state["current_airport_code"] is None
    assert state["current_vehicle_type"] is None


@pytest.mark.parametrize(
    ("option", "expected_parts"),
    [
        (_option("PRIVATE_CAR", currency="USD", basis="PER_PERSON", one_way=True), ("USD", "per person", "one way")),
        (_option("MINIVAN", currency="EUR", basis="PER_VEHICLE", one_way=False), ("EUR", "per vehicle", "round trip")),
        (_option("PRIVATE_CAR", round_trip=None), ("one way",)),
        (_option("PRIVATE_CAR", round_trip=0), ("round trip: 0",)),
        (_option("PRIVATE_CAR", round_trip=350), ("round trip: 350",)),
    ],
)
def test_prices_use_database_currency_basis_direction_and_round_trip(option, expected_parts):
    reply = _format_transfer_price(option, arabic=False)
    for part in expected_parts:
        assert part in reply
    assert "EGP" not in reply


def test_missing_and_unverified_prices_are_never_rendered_as_amounts():
    assert _format_transfer_price(_option("PRIVATE_CAR", price=None, round_trip=None), False) == "price on request"
    unverified = _option("PRIVATE_CAR", price=777, round_trip=999, status="UNVERIFIED")
    assert "777" not in _format_transfer_price(unverified, False)
    assert "999" not in _format_transfer_price(unverified, False)
    assert _format_transfer_price(_option("PRIVATE_CAR", price=777, status="SAMPLE"), False).startswith("777 USD")
    assert "100.5 USD" in _format_transfer_price(_option("PRIVATE_CAR", price=100.5), False)

    raw = [_airport("SSH", "Sharm Airport", [_option("PRIVATE_CAR", price=777, status="UNVERIFIED")])]
    selected, _, _ = resolve_transport_selection(raw, "airport transfer", {}, 41)
    assert selected[0]["transfer_options"][0]["data_status"] == "UNVERIFIED"
    assert selected[0]["transfer_options"][0]["price_amount"] is None


def test_unmatched_vehicle_does_not_fall_back_to_another_vehicle_price():
    airports = [_airport("SSH", "Sharm Airport", [_option("MINIVAN", price=222)])]
    selected, _, vehicle = resolve_transport_selection(airports, "private car price", {}, 41)
    assert vehicle == "PRIVATE_CAR"
    assert selected[0]["transfer_options"] == []
    assert "No matching transfer option" in format_transport_reply(selected, "Hotel", "English")
    assert "222" not in format_transport_reply(selected, "Hotel", "English")


def test_sql_airport_lookup_is_scoped_to_requested_hotel():
    def row(hotel_id, code, price):
        option = SimpleNamespace(
            vehicle_name_ar=None, description=None, description_ar=None, round_trip_price=None,
            free_waiting_minutes=None, night_surcharge_percent=None, night_surcharge_hours=None,
            flight_tracking=None, meeting_point=None, meeting_point_ar=None, cancellation_policy=None,
            cancellation_policy_ar=None, booking_instructions=None, booking_instructions_ar=None,
            departure_lead_minutes=None, payment_methods=None, payment_methods_ar=None,
            vehicle_type="PRIVATE_CAR", passenger_capacity=3, luggage_capacity=None,
            price_amount=price, currency_code="USD", pricing_basis="PER_VEHICLE", one_way=True,
            advance_notice_hours=None, available_24h=None, meet_and_greet=None,
            child_seat_on_request=None, notes=None, data_status="VERIFIED", is_active=True,
        )
        return SimpleNamespace(
            property_id=hotel_id, name=f"Airport {code}", name_ar=None, iata_code=code,
            distance_km=10, drive_time_minutes=15, is_primary=True, notes=None, notes_ar=None,
            taxi_fare_min=None, taxi_fare_max=None, data_status="VERIFIED", transfer_options=[option],
        )

    class Result:
        def __init__(self, values):
            self.values = values

        def all(self):
            return self.values

    class FakeDb:
        def __init__(self, rows):
            self.rows = rows

        def scalars(self, statement):
            sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
            assert f"hotel_airports.property_id = {self.rows[0].property_id}" in sql
            return Result(self.rows)

    first = get_hotel_airports(FakeDb([row(41, "SSH", 100)]), 41)
    second = get_hotel_airports(FakeDb([row(42, "HRG", 200)]), 42)
    assert [(item["iata_code"], item["transfer_options"][0]["price_amount"]) for item in first] == [("SSH", 100.0)]
    assert [(item["iata_code"], item["transfer_options"][0]["price_amount"]) for item in second] == [("HRG", 200.0)]


@pytest.mark.asyncio
async def test_agent_uses_same_filters_and_does_not_call_rag(monkeypatch):
    hotel = SimpleNamespace(id=41, city_id=3, name="Hotel 41")
    airports = [
        _airport("SSH", "Sharm El Sheikh International Airport", [_option("PRIVATE_CAR", price=400)]),
        _airport("CAI", "Cairo International Airport", [_option("PRIVATE_CAR", price=900)]),
    ]
    saved_context = {
        "current_hotel_id": 41,
        "current_topic": "transportation",
        "current_airport_code": "SSH",
    }
    updates = {}
    rag_calls = []
    monkeypatch.setattr(agent_service, "_resolve_hotel", lambda *_args: hotel)
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda *_args: "Hotel 41")
    monkeypatch.setattr(hotel_operations_service, "get_hotel_airports", lambda *_args: airports)
    monkeypatch.setattr("app.services.booking_context_service.get_booking_context", lambda *_args: saved_context)
    monkeypatch.setattr(
        "app.services.booking_context_service.update_booking_context",
        lambda _db, _conversation_id, values: updates.update(values),
    )
    monkeypatch.setattr(chat_service, "retrieve_evidence", lambda *_args, **_kwargs: rag_calls.append(True))

    reply, used_hotel = await agent_service._execute(
        object(),
        {"tool": "airport_transfers", "args": {"hotel": "CURRENT"}},
        "English",
        "How much is the private car?",
        hotel,
        "conversation-1",
    )

    assert used_hotel is hotel
    assert "400 USD" in reply
    assert "900" not in reply
    assert updates["current_hotel_id"] == 41
    assert updates["current_airport_code"] == "SSH"
    assert updates["current_vehicle_type"] == "PRIVATE_CAR"
    assert rag_calls == []
