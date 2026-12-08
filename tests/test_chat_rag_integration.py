from types import SimpleNamespace
import json

import pytest

from app.services import agent_service, chat_service
from app.services.llm_context_service import build_customer_response_context


def _hotel(hotel_id=7, city_id=3):
    return SimpleNamespace(
        id=hotel_id,
        city_id=city_id,
        name=f"Hotel {hotel_id}",
        city=None,
        brand=None,
    )


def _evidence(hotel_id=7, city_id="3", text="The property has a garden."):
    return {
        "text": text,
        "hotel_id": hotel_id,
        "hotel_name": f"Hotel {hotel_id}",
        "city_id": city_id,
        "city_en": "Alexandria",
        "source_type": "hotel_profiles",
        "source_id": str(hotel_id),
        "source_refs": [{"source_type": "hotel_profiles", "source_id": str(hotel_id)}],
        "kind": "services_text",
        "score": 0.9,
    }


def _setup(monkeypatch, *, hotel=None, hotel_info=None, evidence=None):
    hotel = hotel or _hotel()
    hotel_info = hotel_info or {
        "id": hotel.id,
        "name": hotel.name,
        "city": "Alexandria",
        "description": None,
        "highlights": [],
        "service_information": None,
        "phone": None,
        "email": None,
    }
    monkeypatch.setattr(chat_service, "get_hotel_information", lambda **_kwargs: dict(hotel_info))
    monkeypatch.setattr(chat_service, "get_hotel_policies", lambda *_args: [])
    monkeypatch.setattr(chat_service, "get_hotel_restaurants", lambda *_args: [])
    monkeypatch.setattr(chat_service, "search_hotel_faqs", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "get_room_inventory", lambda *_args: {})
    monkeypatch.setattr(chat_service, "get_hotel_airports", lambda *_args: [])
    monkeypatch.setattr(chat_service, "get_hotel_facilities_by_name", lambda **_kwargs: {"facilities": []})
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args: None)
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda *_args: None)
    retrieval_calls = []

    async def retrieve(message, **scope):
        retrieval_calls.append((message, scope))
        return list(evidence or [])

    monkeypatch.setattr(chat_service, "retrieve_evidence", retrieve)
    generated = {}

    async def grounded(**kwargs):
        generated.update(kwargs)
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", grounded)
    monkeypatch.setattr(
        chat_service,
        "format_hotel_overview",
        lambda *_args: "Hotel overview from registered data.",
    )
    return hotel, retrieval_calls, generated


@pytest.mark.asyncio
async def test_descriptive_question_uses_rag_when_sql_description_is_missing(monkeypatch):
    hotel, retrieval_calls, generated = _setup(monkeypatch, evidence=[_evidence()])

    await chat_service.generate_hotel_information_reply(
        db=object(), message="Describe this hotel", language="English",
        intent="HOTEL_GENERAL_INQUIRY", hotel=hotel,
        conversation_context=[{"sender_type": "CUSTOMER", "content": "Tell me about it"}],
        booking_context={"current_hotel_id": hotel.id},
    )

    assert len(retrieval_calls) == 1
    assert retrieval_calls[0][1]["context_hotel_id"] == hotel.id
    assert generated["additional_data"]["rag_evidence"] == [_evidence()]
    assert generated["conversation_context"] == [
        {"sender_type": "CUSTOMER", "content": "Tell me about it"}
    ]


@pytest.mark.asyncio
async def test_review_question_uses_rag_even_when_profile_description_exists(monkeypatch):
    hotel = _hotel()
    info = {
        "id": hotel.id, "name": hotel.name, "city": "Alexandria",
        "description": "A registered hotel profile.", "highlights": [],
        "service_information": None,
    }
    _hotel_value, calls, _generated = _setup(
        monkeypatch, hotel=hotel, hotel_info=info, evidence=[_evidence()]
    )

    await chat_service.generate_hotel_information_reply(
        db=object(), message="What do guests say about it?", language="English",
        intent="HOTEL_REVIEW_INQUIRY", hotel=hotel,
    )

    assert len(calls) == 1


@pytest.mark.asyncio
async def test_sufficient_sql_profile_skips_rag_for_general_question(monkeypatch):
    hotel = _hotel()
    info = {
        "id": hotel.id, "name": hotel.name, "city": "Alexandria",
        "description": "A registered hotel profile.", "highlights": [],
        "service_information": None,
    }
    _hotel_value, calls, _generated = _setup(monkeypatch, hotel=hotel, hotel_info=info)

    await chat_service.generate_hotel_information_reply(
        db=object(), message="Tell me about the hotel", language="English",
        intent="HOTEL_GENERAL_INQUIRY", hotel=hotel,
    )

    assert calls == []


@pytest.mark.asyncio
async def test_explicit_hotel_and_city_scope_override_saved_context(monkeypatch):
    hotel = _hotel(9, 12)
    _hotel_value, calls, _generated = _setup(monkeypatch, hotel=hotel, evidence=[_evidence(9, "12")])
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args: hotel)
    city = SimpleNamespace(id=12)
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda *_args: city)

    await chat_service.generate_hotel_information_reply(
        db=object(), message="Describe Hotel 9 in Cairo", language="English",
        intent="HOTEL_GENERAL_INQUIRY", hotel=hotel,
        booking_context={"current_hotel_id": 7, "current_city_id": 3},
    )

    assert calls[0][1] == {
        "explicit_hotel_id": 9,
        "explicit_city_id": 12,
        "context_hotel_id": None,
        "context_city_id": None,
        "max_evidence": 5,
    }


@pytest.mark.asyncio
async def test_explicit_city_resolved_to_one_hotel_overrides_old_hotel(monkeypatch):
    hotel = _hotel(9, 12)
    _hotel_value, calls, _generated = _setup(monkeypatch, hotel=hotel, evidence=[_evidence(9, "12")])
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda *_args: SimpleNamespace(id=12))

    await chat_service.generate_hotel_information_reply(
        db=object(), message="Tell me about the hotel in Alexandria", language="English",
        intent="HOTEL_GENERAL_INQUIRY", hotel=hotel,
        booking_context={"current_hotel_id": 7, "current_city_id": 3},
    )

    assert calls[0][1]["explicit_hotel_id"] == hotel.id
    assert calls[0][1]["explicit_city_id"] == hotel.city_id
    assert calls[0][1]["context_hotel_id"] is None


@pytest.mark.asyncio
async def test_followup_keeps_valid_hotel_context(monkeypatch):
    hotel, calls, _generated = _setup(monkeypatch, evidence=[_evidence()])

    await chat_service.generate_hotel_information_reply(
        db=object(), message="What else does it offer?", language="English",
        intent="HOTEL_GENERAL_INQUIRY", hotel=hotel,
        booking_context={"current_hotel_id": hotel.id, "current_city_id": hotel.city_id},
    )

    assert calls[0][1]["context_hotel_id"] == hotel.id
    assert calls[0][1]["context_city_id"] == hotel.city_id
    assert calls[0][1]["explicit_hotel_id"] is None


@pytest.mark.asyncio
async def test_cross_hotel_or_city_evidence_is_filtered_before_generation(monkeypatch):
    hotel = _hotel(7, 3)
    wrong_hotel = _evidence(8, "3", "Other hotel evidence.")
    wrong_city = _evidence(7, "4", "Other city evidence.")
    valid = _evidence(7, "3", "Scoped evidence.")
    _hotel_value, _calls, generated = _setup(
        monkeypatch, hotel=hotel, evidence=[wrong_hotel, wrong_city, valid]
    )

    await chat_service.generate_hotel_information_reply(
        db=object(), message="Describe it", language="English",
        intent="HOTEL_GENERAL_INQUIRY", hotel=hotel,
    )

    assert generated["additional_data"]["rag_evidence"] == [valid]


@pytest.mark.asyncio
async def test_structured_policy_question_does_not_call_rag(monkeypatch):
    hotel, calls, _generated = _setup(monkeypatch)

    await chat_service.generate_hotel_information_reply(
        db=object(), message="What is the check in policy?", language="English",
        intent="HOTEL_POLICY_INQUIRY", hotel=hotel,
    )

    assert calls == []


@pytest.mark.asyncio
async def test_structured_transport_question_does_not_call_rag(monkeypatch):
    hotel, calls, generated = _setup(monkeypatch)
    airport = {
        "name": "Sharm El Sheikh International Airport",
        "name_ar": None,
        "iata_code": "SSH",
        "distance_km": 12.0,
        "drive_time_minutes": 20,
        "is_primary": True,
        "taxi_fare_min": None,
        "taxi_fare_max": None,
        "transfer_options": [{
            "vehicle_type": "PRIVATE_CAR", "vehicle_name_ar": None,
            "passenger_capacity": 3, "pricing_basis": "PER_VEHICLE",
            "price_amount": 400.0, "currency_code": "USD", "one_way": True,
            "round_trip_price": None, "data_status": "VERIFIED",
        }],
    }
    other_airport = {
        **airport,
        "name": "Cairo International Airport",
        "iata_code": "CAI",
        "is_primary": False,
        "transfer_options": [{**airport["transfer_options"][0], "price_amount": 900.0}],
    }
    monkeypatch.setattr(chat_service, "get_hotel_airports", lambda *_args: [airport, other_airport])

    await chat_service.generate_hotel_information_reply(
        db=object(), message="How much is the airport private car?", language="English",
        intent="HOTEL_TRANSPORTATION_INQUIRY", hotel=hotel,
        booking_context={
            "current_hotel_id": hotel.id,
            "current_topic": "transportation",
            "current_airport_code": "SSH",
        },
    )

    assert calls == []
    assert [row["iata_code"] for row in generated["additional_data"]["airports"]] == ["SSH"]
    assert [row["vehicle_type"] for row in generated["additional_data"]["airports"][0]["transfer_options"]] == ["PRIVATE_CAR"]
    assert "rag_evidence" not in generated["additional_data"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("options", "expected_available"),
    [
        ([], False),
        ([{
            "vehicle_type": "PRIVATE_CAR", "vehicle_name_ar": None,
            "passenger_capacity": 3, "pricing_basis": "PER_VEHICLE",
            "price_amount": 700.0, "currency_code": "USD", "one_way": True,
            "round_trip_price": 900.0, "data_status": "UNVERIFIED",
        }], False),
        ([{
            "vehicle_type": "PRIVATE_CAR", "vehicle_name_ar": None,
            "passenger_capacity": 3, "pricing_basis": "PER_VEHICLE",
            "price_amount": 700.0, "currency_code": "USD", "one_way": True,
            "round_trip_price": None, "data_status": "SAMPLE",
        }], True),
    ],
)
async def test_transport_context_requires_displayable_options_and_hides_unverified_prices(
    monkeypatch, options, expected_available
):
    hotel, _calls, generated = _setup(monkeypatch)
    airport = {
        "name": "Sharm El Sheikh International Airport", "name_ar": None,
        "iata_code": "SSH", "distance_km": 12.0, "drive_time_minutes": 20,
        "is_primary": True, "taxi_fare_min": None, "taxi_fare_max": None,
        "transfer_options": options,
    }
    monkeypatch.setattr(chat_service, "get_hotel_airports", lambda *_args: [airport])

    await chat_service.generate_hotel_information_reply(
        db=object(), message="Are transfers available?", language="English",
        intent="HOTEL_TRANSPORTATION_INQUIRY", hotel=hotel,
    )

    additional = generated["additional_data"]
    assert additional["verified_transportation_data_available"] is expected_available
    context = json.loads(build_customer_response_context(
        customer_message="Are transfers available?", additional_data=additional
    ))
    assert context["verified_database_facts"]["hotel_transport"]["status"] == (
        "confirmed" if expected_available else "unknown"
    )
    if options and options[0]["data_status"] == "UNVERIFIED":
        visible_option = additional["airports"][0]["transfer_options"][0]
        assert visible_option["price_amount"] is None
        assert visible_option["round_trip_price"] is None


@pytest.mark.asyncio
async def test_missing_rag_evidence_does_not_add_unverified_claims(monkeypatch):
    hotel, _calls, generated = _setup(monkeypatch, evidence=[])

    reply = await chat_service.generate_hotel_information_reply(
        db=object(), message="What is this hotel like?", language="English",
        intent="HOTEL_REVIEW_INQUIRY", hotel=hotel,
    )

    assert "not currently have enough verified information" in reply
    assert "rag_evidence" not in generated["additional_data"]
    assert generated["additional_data"]["verified_information_available"] is False


@pytest.mark.asyncio
async def test_unavailable_rag_keeps_safe_existing_fallback(monkeypatch):
    hotel, _calls, generated = _setup(monkeypatch)

    async def unavailable(*_args, **_kwargs):
        raise OSError("index unavailable")

    monkeypatch.setattr(chat_service, "retrieve_evidence", unavailable)
    reply = await chat_service.generate_hotel_information_reply(
        db=object(), message="What is this hotel like?", language="English",
        intent="HOTEL_REVIEW_INQUIRY", hotel=hotel,
    )

    assert "not currently have enough verified information" in reply
    assert "rag_evidence" not in generated["additional_data"]


@pytest.mark.asyncio
async def test_history_and_booking_context_are_passed_through_unchanged(monkeypatch):
    hotel, _calls, generated = _setup(monkeypatch, evidence=[_evidence()])
    history = [{"sender_type": "CUSTOMER", "content": "Tell me about it"}]
    booking_context = {"current_hotel_id": hotel.id, "current_topic": "hotel_overview"}
    original_history = [dict(item) for item in history]
    original_booking_context = dict(booking_context)

    await chat_service.generate_hotel_information_reply(
        db=object(), message="And what else?", language="English",
        intent="HOTEL_GENERAL_INQUIRY", hotel=hotel,
        conversation_context=history, booking_context=booking_context,
    )

    assert generated["conversation_context"] is history
    assert history == original_history
    assert booking_context == original_booking_context


@pytest.mark.asyncio
async def test_structured_agent_room_search_does_not_call_rag(monkeypatch):
    hotel = _hotel()
    room = SimpleNamespace(id=21, name="Garden Family Room")
    sql_calls = []
    rag_calls = []

    monkeypatch.setattr(agent_service, "_resolve_hotel", lambda *_args: hotel)
    monkeypatch.setattr(
        chat_service,
        "search_room_types_by_requirements",
        lambda db, hotel_id, requirements: (
            sql_calls.append((hotel_id, requirements)) or [room]
        ),
    )
    monkeypatch.setattr(
        chat_service,
        "get_room_types_by_hotel",
        lambda **_kwargs: (_ for _ in ()).throw(
            AssertionError("constrained search must not load the full room catalog")
        ),
    )
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda *_args: hotel.name)
    monkeypatch.setattr(agent_service, "search_rooms_by_requirements", lambda rooms, req: SimpleNamespace(
        exact=[SimpleNamespace(room=room)], possible=[], near=[]
    ))
    monkeypatch.setattr(agent_service, "format_room_match_reply", lambda *_args, **_kwargs: "SQL room result")

    async def retrieve(*_args, **_kwargs):
        rag_calls.append(True)
        return [_evidence()]

    monkeypatch.setattr(chat_service, "retrieve_evidence", retrieve)

    reply, used_hotel = await agent_service._execute(
        db=object(),
        call={"tool": "room_types", "args": {"hotel": "CURRENT", "guests": 4}},
        language="English",
        message="a family room for four guests",
        current_hotel=hotel,
        conversation_id="",
    )

    assert reply == "SQL room result"
    assert used_hotel is hotel
    assert len(sql_calls) == 1
    assert sql_calls[0][0] == hotel.id
    assert sql_calls[0][1].guests == 4
    assert rag_calls == []
