from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.database.models.room_type import RoomType
from app.services import agent_service
from app.services.room_service import search_room_types_by_requirements
from app.services.conversation_understanding import (
    RoomRequirements,
    parse_recommendation_preferences,
    parse_room_requirements,
)


@compiles(JSONB, "sqlite")
def compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


@pytest.fixture
def sqlite_room_db():
    engine = create_engine("sqlite:///:memory:")
    RoomType.__table__.create(engine)
    with Session(engine) as db:
        rows = [
            RoomType(id=1, property_id=10, name="Garden Single", max_adults=1, max_children=0,
                     max_occupancy=1, room_size_sqm=Decimal("24"), bed_type="1 King Bed",
                     view_type="Garden", bedroom_count=1),
            RoomType(id=2, property_id=10, name="Garden Family Suite", max_adults=2, max_children=2,
                     max_occupancy=4, room_size_sqm=Decimal("80"), bed_type="2 Twin Beds",
                     view_type="Garden", bedroom_count=1),
            RoomType(id=3, property_id=10, name="Sea Single", max_adults=1, max_children=0,
                     max_occupancy=1, room_size_sqm=Decimal("20"), bed_type="Single Bed",
                     view_type="Sea", bedroom_count=1),
            RoomType(id=4, property_id=10, name="Unspecified Garden", max_adults=2, max_children=0,
                     max_occupancy=2, room_size_sqm=Decimal("32"), view_type="Garden", bedroom_count=1),
            RoomType(id=5, property_id=11, name="Other Hotel Garden", max_adults=1, max_children=0,
                     max_occupancy=1, room_size_sqm=Decimal("18"), bed_type="1 King Bed",
                     view_type="Garden", bedroom_count=1),
        ]
        db.add_all(rows)
        db.commit()
        yield db
    engine.dispose()


def test_latest_branch_criteria_are_explicit_and_not_sticky():
    sequence = [
        ("إيه أفضل فرع؟", "BEST_OVERALL"),
        ("أفضل فرع من حيث الإطلالة؟", "VIEW_UNSPECIFIED"),
        ("أفضل فرع من حيث الإمكانيات؟", "BEST_FACILITIES"),
        ("أفضل فرع من حيث أغلى سعر؟", "HIGHEST_PRICE"),
        ("أفضل فرع من حيث أرخص سعر؟", "LOWEST_PRICE"),
        ("أفضل فرع من حيث الإطلالة البحرية؟", "BEST_SEA_VIEW"),
        ("أفضل فرع من حيث إطلالة الحديقة؟", "BEST_GARDEN_VIEW"),
        ("أكبر غرف", "BEST_ROOM_SIZE"),
        ("أفضل فرع للعائلات", "BEST_FAMILY"),
    ]
    assert [parse_recommendation_preferences(text).criterion for text, _ in sequence] == [want for _, want in sequence]


@pytest.mark.parametrize("message", ["أفضل فرع للعائلات", "أفضل فندق للعائلة", "أنسب فرع للأسرة"])
def test_arabic_family_branch_phrases_use_best_family_without_changing_general_best(message):
    assert parse_recommendation_preferences(message).criterion == "BEST_FAMILY"
    assert parse_recommendation_preferences("إيه أفضل فرع؟").criterion == "BEST_OVERALL"


def test_room_constraints_are_independent_and_parsed_from_followups():
    first = parse_room_requirements("عايزة أوضة بسرير في إسكندرية ع الجنينة")
    second = parse_room_requirements("أنا عايزة أوضة لشخص واحد")
    assert first.beds == 1
    assert first.view == "garden"
    assert second.guests == 1
    assert second.beds is None and second.bedrooms is None
    merged = second.merged_over(first)
    assert (merged.guests, merged.beds, merged.view, merged.bedrooms) == (1, 1, "garden", None)


def test_sql_filters_capacity_view_beds_and_hotel_before_ranking(sqlite_room_db):
    req = RoomRequirements(guests=1, beds=1, view="garden")
    rooms = search_room_types_by_requirements(sqlite_room_db, hotel_id=10, requirements=req)
    assert [room.id for room in rooms] == [1]


def test_sql_does_not_confuse_people_beds_bedrooms_or_unknown_beds(sqlite_room_db):
    one_person_garden = search_room_types_by_requirements(
        sqlite_room_db, 10, RoomRequirements(guests=1, view="garden")
    )
    assert {room.id for room in one_person_garden} == {1, 2, 4}
    one_bedroom = search_room_types_by_requirements(
        sqlite_room_db, 10, RoomRequirements(bedrooms=1)
    )
    assert {room.id for room in one_bedroom} == {1, 2, 3, 4}
    one_bed = search_room_types_by_requirements(
        sqlite_room_db, 10, RoomRequirements(beds=1)
    )
    assert {room.id for room in one_bed} == {1, 3}


@pytest.mark.parametrize(
    "message, expected",
    [
        ("room for 1 guest, 1 bed, 1 bedroom, garden view", {1}),
        ("one guest needs a single bed and one bedroom with garden view", {1}),
    ],
)
def test_room_spec_phrasings_are_resolved_then_filtered_by_sql(sqlite_room_db, message, expected):
    requirements = parse_room_requirements(message)
    assert (requirements.guests, requirements.beds, requirements.bedrooms, requirements.view) == (
        1, 1, 1, "garden"
    )
    rooms = search_room_types_by_requirements(sqlite_room_db, hotel_id=10, requirements=requirements)
    assert {room.id for room in rooms} == expected


def test_agent_room_requirements_keep_saved_dimensions_when_guest_changes(monkeypatch):
    from app.services import booking_context_service

    monkeypatch.setattr(
        booking_context_service,
        "get_booking_context",
        lambda *_args: {
            "current_topic": "room_spec",
            "room_requirements": {"beds": 2, "bedrooms": 1, "view": "sea"},
        },
    )

    requirements = agent_service._room_requirements_for_call(
        db=object(), args={}, message="a room for 2 guests", conversation_id="conversation-1"
    )

    assert (requirements.guests, requirements.beds, requirements.bedrooms, requirements.view) == (
        2, 2, 1, "sea"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "room for 1 guest, 1 bed, 1 bedroom, garden view",
        "one guest needs a single bed and one bedroom with garden view",
    ],
)
async def test_agent_room_types_uses_sql_before_ranking_and_never_loads_full_catalog(
    sqlite_room_db, monkeypatch, message,
):
    from types import SimpleNamespace

    hotel = SimpleNamespace(id=10, city_id=4, name="SQL Hotel")
    monkeypatch.setattr(agent_service, "_resolve_hotel", lambda *_args: hotel)
    from app.services import chat_service
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda *_args: hotel.name)
    monkeypatch.setattr(chat_service, "get_room_types_by_hotel", lambda **_kwargs: (_ for _ in ()).throw(
        AssertionError("constrained agent room search must not load the full room catalog")
    ))

    reply, used_hotel = await agent_service._execute(
        db=sqlite_room_db,
        call={"tool": "room_types", "args": {"hotel": "CURRENT"}},
        language="English",
        message=message,
        current_hotel=hotel,
        conversation_id="",
    )

    assert used_hotel is hotel
    assert "Garden Single" in reply
    assert "Garden Family Suite" not in reply
    assert "Sea Single" not in reply


def test_database_search_excludes_wrong_view_capacity_and_other_property(sqlite_room_db):
    rooms = search_room_types_by_requirements(
        sqlite_room_db, 10, RoomRequirements(guests=1, view="garden", beds=1)
    )
    assert all(room.property_id == 10 and room.view_type == "Garden" for room in rooms)
    assert all(room.max_occupancy >= 1 for room in rooms)
from types import SimpleNamespace

from app.services import chat_service


def _metric(hotel, *, min_price, max_price, facilities, sea=0, garden=0, area=50, family=0):
    return {
        "hotel": hotel, "room_count": 2, "average_area": area, "areas": [],
        "sea_count": sea, "sea_share": sea / 2, "garden_count": garden,
        "garden_share": garden / 2, "private_pool_count": 0,
        "family_count": family, "family_share": family / 2,
        "min_price": min_price, "max_price": max_price,
        "facility_count": facilities, "kids_club": False, "private_beach": False,
        "pool": False, "spa": False,
    }


def test_recommendation_recalculates_from_each_latest_criterion(monkeypatch):
    rixos = SimpleNamespace(id=1, name="Rixos Radamis", city_id=1)
    club = SimpleNamespace(id=2, name="Club Privé")
    alamein = SimpleNamespace(id=3, name="Rixos Alamein")
    data = {
        1: _metric(rixos, min_price=6800, max_price=12000, facilities=2, sea=2),
        2: _metric(club, min_price=23900, max_price=23900, facilities=5, sea=1),
        3: _metric(alamein, min_price=4500, max_price=7500, facilities=1, garden=2),
    }
    monkeypatch.setattr(chat_service, "_hotel_recommendation_metrics", lambda db, hotel: data[hotel.id])
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda hotel, language: hotel.name)
    hotels = [rixos, club, alamein]
    highest = chat_service.generate_hotel_recommendation_reply(None, hotels, "Arabic", message="أغلى فرع؟")
    lowest = chat_service.generate_hotel_recommendation_reply(None, hotels, "Arabic", message="أرخص فرع؟")
    facilities = chat_service.generate_hotel_recommendation_reply(None, hotels, "Arabic", message="أفضل فرع من حيث الإمكانيات؟")
    assert "Club" in highest and "23,900" in highest
    assert "Alamein" in lowest and "4,500" in lowest
    assert "Club" in facilities and "5 مرافق" in facilities
import pytest

from app.services import chat_guard_service


@pytest.mark.asyncio
@pytest.mark.parametrize("message", [
    "إيه أفضل فرع؟",
    "أفضل فرع من حيث الإطلالة؟",
    "أفضل فرع من حيث الإمكانيات؟",
    "أفضل فرع من حيث أغلى سعر؟",
    "أفضل فرع من حيث أرخص سعر؟",
])
async def test_branch_comparison_uses_local_classifier_without_ollama(monkeypatch, message):
    async def fail_if_called(**kwargs):
        raise AssertionError("Ollama should not be called for an explicit branch comparison")
    monkeypatch.setattr(chat_guard_service, "generate_response", fail_if_called)
    result = await chat_guard_service.classify_customer_message(message, [])
    assert result["intent"] == "HOTEL_GENERAL_INQUIRY"
from types import SimpleNamespace

from app.services.chat_service import _room_match_rank
from app.services.conversation_understanding import RoomMatch


def test_room_recommendation_prefers_capacity_fit_then_smaller_area():
    req = RoomRequirements(guests=1, view="garden")
    compact = SimpleNamespace(max_occupancy=1, max_adults=1, max_children=0,
                              room_size_sqm=24, base_price=5000, name="Compact")
    royal = SimpleNamespace(max_occupancy=4, max_adults=2, max_children=2,
                            room_size_sqm=84, base_price=20000, name="Royal Suite")
    assert _room_match_rank(RoomMatch(room=compact), req) < _room_match_rank(RoomMatch(room=royal), req)

def test_followup_updates_criterion_but_retains_other_saved_preferences(monkeypatch):
    radamis = SimpleNamespace(id=1, name="Rixos Radamis", city_id=1)
    club = SimpleNamespace(id=2, name="Club Prive", city_id=1)
    data = {
        1: _metric(radamis, min_price=6000, max_price=12000, facilities=2, family=1),
        2: _metric(club, min_price=10000, max_price=23900, facilities=5, family=0),
    }
    saved_updates = {}
    monkeypatch.setattr(chat_service, "_hotel_recommendation_metrics", lambda db, hotel: data[hotel.id])
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda hotel, language: hotel.name)
    monkeypatch.setattr(chat_service, "get_booking_context", lambda db, conversation_id: {
        "current_topic": "hotel_recommendation",
        "recommendation_preferences": {"family": True, "criterion": "BEST_FAMILY"},
    })
    monkeypatch.setattr(chat_service, "update_booking_context", lambda db, conversation_id, updates: saved_updates.update(updates))
    reply = chat_service.generate_hotel_recommendation_reply(
        object(), [radamis, club], "Arabic", conversation_id="test", message="أعلى سعر؟"
    )
    assert "Rixos Radamis" in reply
    assert saved_updates["recommendation_preferences"]["family"] is True
    assert saved_updates["recommendation_preferences"]["criterion"] == "HIGHEST_PRICE"
import asyncio


def test_city_room_search_uses_sql_constraints_and_merges_followup(monkeypatch):
    hotel = SimpleNamespace(id=10, city_id=4, name="Alexandria Branch")
    room = SimpleNamespace(id=31, name="Garden Single", name_ar=None, property_id=10, max_occupancy=1,
                           max_adults=1, max_children=0, room_size_sqm=24,
                           bedroom_count=1, bed_type="1 King Bed", view_type="Garden", base_price=None)
    saved = {"current_topic": "room_spec_search", "last_hotel_ids": [10],
             "room_requirements": {"beds": 1, "view": "garden"}}
    updates = {}
    observed = {}
    monkeypatch.setattr(chat_service, "get_booking_context", lambda db, conversation_id: saved)
    monkeypatch.setattr(chat_service, "find_city_in_message", lambda db, message: None)
    def search_sql(db, hotel_id, req):
        observed.update(hotel_id=hotel_id, requirements=req)
        return [room]
    monkeypatch.setattr(chat_service, "search_room_types_by_requirements", search_sql)
    monkeypatch.setattr(chat_service, "get_room_types_by_hotel", lambda db, hotel_id: [room])
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda hotel, language: hotel.name)
    monkeypatch.setattr(chat_service, "update_booking_context", lambda db, conversation_id, values: updates.update(values))
    async def polish(draft, *args, **kwargs): return draft
    monkeypatch.setattr(chat_service, "polish_reply", polish)
    asyncio.run(chat_service.generate_spec_search_across_hotels(
        db=object(), hotels=[hotel], req=RoomRequirements(guests=1), language="Arabic",
        message="أنا عايزة أوضة لشخص واحد", conversation_id="test", conversation_context=[]
    ))
    assert observed["hotel_id"] == 10
    assert (observed["requirements"].guests, observed["requirements"].beds,
            observed["requirements"].view) == (1, 1, "garden")
    assert updates["room_requirements"] == {"beds": 1, "guests": 1, "view": "garden"}
