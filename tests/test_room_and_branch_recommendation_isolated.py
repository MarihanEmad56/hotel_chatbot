
"""Isolated regression tests for room ranking and recommendation context."""

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from app.database.models import (
    ChatMessage, City, Conversation, HotelBrand, HotelContact,
    HotelFacility, HotelProfile, HotelProperty, HotelPropertyFacility,
    RoomFeature, RoomType, RoomTypeFeature,
)
from app.services import chat_service
from app.services.booking_context_service import get_booking_context, update_booking_context
from app.services.conversation_understanding import RoomRequirements, parse_room_requirements
from app.services.room_service import search_room_types_by_requirements


@compiles(JSONB, "sqlite")
def compile_jsonb_for_isolated_sqlite(type_, compiler, **kwargs):
    return "JSON"


@pytest.fixture
def isolated_context_db():
    engine = create_engine("sqlite:///:memory:")
    for model in (
        City, HotelBrand, Conversation, HotelProperty, HotelProfile,
        HotelContact, HotelFacility, HotelPropertyFacility, RoomType,
        RoomFeature, RoomTypeFeature, ChatMessage,
    ):
        model.__table__.create(engine)
    with Session(engine, expire_on_commit=False) as db:
        yield db
    engine.dispose()


@pytest.fixture
def isolated_room_catalog(isolated_context_db):
    db = isolated_context_db
    sharm = City(id=1, name="شرم الشيخ", name_en="Sharm El Sheikh", is_active=True)
    alexandria = City(id=2, name="الإسكندرية", name_en="Alexandria", is_active=True)
    cairo = City(id=3, name="القاهرة", name_en="Cairo", is_active=True)
    marsa_alam = City(id=4, name="Marsa Alam", name_en="Marsa Alam", is_active=True)
    brand = HotelBrand(id=1, name="Test Hotels", is_active=True)
    db.add_all([sharm, alexandria, cairo, marsa_alam, brand])
    db.flush()
    hotels = [
        HotelProperty(id=11, brand_id=1, city_id=1, name="Sharm Branch A", is_active=True),
        HotelProperty(id=12, brand_id=1, city_id=1, name="Sharm Branch B", is_active=True),
        HotelProperty(id=21, brand_id=1, city_id=2, name="Alexandria Branch", is_active=True),
    ]
    db.add_all(hotels)
    db.flush()
    rooms = [
        RoomType(id=101, property_id=11, name="Sharm Garden Single", max_adults=1,
                 max_children=0, max_occupancy=1, bedroom_count=1, view_type="Garden", is_active=True),
        RoomType(id=102, property_id=11, name="Sharm Grand Suite", max_adults=2,
                 max_children=1, max_occupancy=3, bedroom_count=1, view_type="Garden", is_active=True),
        RoomType(id=103, property_id=12, name="Sharm Sea Single", max_adults=1,
                 max_children=0, max_occupancy=1, bedroom_count=1, view_type="Sea", is_active=True),
        RoomType(id=201, property_id=21, name="Alexandria Sea Single", max_adults=1,
                 max_children=0, max_occupancy=1, bedroom_count=1, view_type="Sea", is_active=True),
        RoomType(id=202, property_id=21, name="Alexandria Sea Double", max_adults=2,
                 max_children=0, max_occupancy=2, bedroom_count=1, view_type="Sea", is_active=True),
    ]
    db.add_all(rooms)
    db.commit()
    return db


def test_room_price_heading_omits_currency_when_room_has_no_price(isolated_room_catalog):
    db = isolated_room_catalog
    hotel = db.query(HotelProperty).filter(HotelProperty.id == 21).one()

    reply = chat_service.generate_base_price_reply(
        db, hotel, "What's the base price for Alexandria Sea Double?", "English", ""
    )

    assert reply.startswith("Stored room base prices at Alexandria Branch:")
    assert "EGP" not in reply
    assert "Not currently available" in reply


def test_room_price_heading_uses_currency_from_registered_price(isolated_room_catalog):
    db = isolated_room_catalog
    hotel = db.query(HotelProperty).filter(HotelProperty.id == 21).one()
    room = db.query(RoomType).filter(RoomType.id == 202).one()
    room.base_price = Decimal("6250")
    room.base_price_currency_code = "EGP"
    room.base_price_source = "isolated test fixture"
    room.base_price_data_status = "VERIFIED"
    room.base_price_verified_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    db.commit()

    reply = chat_service.generate_base_price_reply(
        db, hotel, "What's the base price for Alexandria Sea Double?", "English", ""
    )

    assert reply.startswith("Stored room base prices at Alexandria Branch (EGP):")
    assert "6,250.00 EGP" in reply


def _conversation(db):
    conversation = Conversation(
        conversation_id=str(uuid4()), status="ACTIVE", booking_context={}
    )
    db.add(conversation)
    db.commit()
    return conversation


@pytest.mark.asyncio
async def test_generate_room_reply_ranks_closest_capacity_in_real_recommendation_path(
    isolated_context_db, monkeypatch
):
    db = isolated_context_db
    conversation = _conversation(db)
    hotel = SimpleNamespace(id=7, name="Alexandria Hotel", city_id=3, city=None, brand=None)
    single = SimpleNamespace(
        id=11, name="Garden Single", property_id=7, is_active=True,
        max_occupancy=1, max_adults=1, max_children=0, bedroom_count=1,
        room_size_sqm=24, base_price=None, view_type="Garden", has_balcony=False,
        has_terrace=False, has_private_pool=False, has_living_area=False,
        has_kitchenette=False, room_category=None, family_features=[], feature_links=[],
        data_status="SAMPLE",
    )
    family = SimpleNamespace(
        id=12, name="Garden Family Suite", property_id=7, is_active=True,
        max_occupancy=4, max_adults=2, max_children=2, bedroom_count=2,
        room_size_sqm=80, base_price=None, view_type="Garden", has_balcony=False,
        has_terrace=False, has_private_pool=False, has_living_area=True,
        has_kitchenette=False, room_category="FAMILY", family_features=[], feature_links=[],
        data_status="SAMPLE",
    )
    requirements_seen = {}

    monkeypatch.setattr(chat_service, "get_room_types_by_hotel", lambda db, hotel_id: [single, family])
    monkeypatch.setattr(chat_service, "load_glossary", lambda db: None)

    def search(db, hotel_id, requirements):
        requirements_seen.update(hotel_id=hotel_id, guests=requirements.guests, view=requirements.view)
        return [single, family]

    monkeypatch.setattr(chat_service, "search_room_types_by_requirements", search)

    async def use_grounded_fallback(**kwargs):
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_grounded_fallback)
    reply = await chat_service.generate_room_reply(
        db, hotel, "Arabic", "انا عيزة اوضة لشخص واحد على الجنينة في اسكندرية",
        conversation_context=[], conversation_id=conversation.conversation_id,
    )

    assert requirements_seen == {"hotel_id": 7, "guests": 1, "view": "garden"}
    assert "Garden Single" in reply
    assert "Garden Family Suite" in reply  # compared, but not selected
    assert reply.index("Garden Single") < reply.index("قارنتها كمان")
    assert get_booking_context(db, conversation.conversation_id)["room_requirements"]["guests"] == 1


def test_update_booking_context_accepts_and_validates_recommendation_preferences(isolated_context_db):
    db = isolated_context_db
    conversation = _conversation(db)
    update_booking_context(db, conversation.conversation_id, {
        "current_topic": "room_recommendation",
        "room_requirements": {"guests": 1, "view": "garden"},
    })
    preferences = {
        "family": True, "couple": False, "pool": False, "sea": False,
        "budget": False, "luxury": False, "size": False, "guests": 4,
        "unsupported": [], "criterion": "BEST_FAMILY",
    }
    saved = update_booking_context(db, conversation.conversation_id, {
        "current_topic": "hotel_recommendation",
        "recommendation_preferences": preferences,
    })
    assert saved["recommendation_preferences"] == preferences
    assert saved["room_requirements"] == {"guests": 1, "view": "garden"}
    with pytest.raises(TypeError):
        update_booking_context(db, conversation.conversation_id, {
            "recommendation_preferences": {"family": "yes"},
        })


def test_branch_comparison_tracks_multiple_preferences_and_service_information():
    prefs = chat_service.parse_recommendation_preferences(
        "أفضل فرع من حيث إطلالة البحر والإمكانيات"
    )
    assert prefs.sea is True
    assert prefs.facilities is True
    assert prefs.criterion == "BEST_FACILITIES"
    assert chat_service.branch_ordinal_index("طب والفرع التاني؟") == 1
    assert chat_service.branch_ordinal_index("الفرع الثاني") == 1
    assert chat_service.branch_ordinal_index("the second branch") == 1


def _ranked_room_recommendation_fixture():
    hotel = SimpleNamespace(id=71, name="Test Hotel", city_id=1, city=None, brand=None)
    rooms = [
        SimpleNamespace(
            id=701, name="Superior", name_ar=None, property_id=71, max_occupancy=1,
            max_adults=1, max_children=0, bedroom_count=1, room_size_sqm=26,
            base_price=None, view_type=None, has_balcony=None, has_terrace=None,
            has_private_pool=None, has_living_area=None, has_kitchenette=None,
            room_category=None, family_features=[], feature_links=[], data_status="SAMPLE",
        ),
        SimpleNamespace(
            id=702, name="Standard Garden View", name_ar=None, property_id=71, max_occupancy=2,
            max_adults=2, max_children=0, bedroom_count=1, room_size_sqm=32,
            base_price=None, view_type="Garden", has_balcony=None, has_terrace=None,
            has_private_pool=None, has_living_area=None, has_kitchenette=None,
            room_category=None, family_features=[], feature_links=[], data_status="SAMPLE",
        ),
        SimpleNamespace(
            id=703, name="Salamlek Grand Suite", name_ar=None, property_id=71, max_occupancy=3,
            max_adults=2, max_children=1, bedroom_count=1, room_size_sqm=80,
            base_price=None, view_type="Garden", has_balcony=None, has_terrace=None,
            has_private_pool=None, has_living_area=None, has_kitchenette=None,
            room_category="SUITE", family_features=[], feature_links=[], data_status="SAMPLE",
        ),
    ]
    return hotel, rooms


@pytest.mark.asyncio
async def test_room_recommendation_rebuilds_original_order_when_model_reverses_candidates(
    isolated_context_db, monkeypatch
):
    hotel, rooms = _ranked_room_recommendation_fixture()
    observed = {}

    monkeypatch.setattr(chat_service, "search_room_types_by_requirements", lambda *_args, **_kwargs: rooms)

    async def reversing_model(**kwargs):
        observed.update(kwargs)
        return (
            "Salamlek Grand Suite is the closest match with a private pool. "
            "I also compared Standard Garden View and Superior."
        )

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", reversing_model)
    reply = await chat_service._room_recommendation_reply(
        isolated_context_db, hotel, rooms, "I need a room for one guest", "English", None, []
    )

    assert observed["additional_data"]["compared_room_ids"] == [701, 702, 703]
    assert observed["room_results"][0]["room_type"].name == "Superior"
    assert reply.startswith("Based on your criteria, the closest match is Superior")
    assert reply.index("Superior") < reply.index("Standard Garden View") < reply.index("Salamlek Grand Suite")
    assert "private pool" not in reply.casefold()


@pytest.mark.asyncio
async def test_room_recommendation_rejects_unrecorded_features_even_when_model_keeps_order(
    isolated_context_db, monkeypatch
):
    hotel, rooms = _ranked_room_recommendation_fixture()
    monkeypatch.setattr(chat_service, "search_room_types_by_requirements", lambda *_args, **_kwargs: rooms)

    async def model_with_invented_reason(**_kwargs):
        return (
            "Superior is first because it is ideal for families and has a private pool and sea view. "
            "Standard Garden View is second, followed by Salamlek Grand Suite."
        )

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", model_with_invented_reason)
    reply = await chat_service._room_recommendation_reply(
        isolated_context_db, hotel, rooms, "I need a room for one guest", "English", None, []
    )

    assert reply.startswith("Based on your criteria, the closest match is Superior")
    assert "private pool" not in reply.casefold()
    assert "sea view" not in reply.casefold()


@pytest.mark.asyncio
async def test_full_branch_comparison_ignores_previous_hotel_and_ranks_sea_with_facilities(
    isolated_context_db, monkeypatch
):
    db = isolated_context_db
    cities = [
        City(id=31, name="Alexandria", name_en="Alexandria", is_active=True),
        City(id=32, name="Cairo", name_en="Cairo", is_active=True),
        City(id=33, name="Hurghada", name_en="Hurghada", is_active=True),
    ]
    brand = HotelBrand(id=31, name="Test Hotels", is_active=True)
    db.add_all([*cities, brand])
    db.flush()
    hotels = [
        HotelProperty(id=31, brand_id=31, city_id=31, name="Largest Area Branch", is_active=True),
        HotelProperty(id=32, brand_id=31, city_id=32, name="Many Facilities Branch", is_active=True),
        HotelProperty(id=33, brand_id=31, city_id=33, name="Sea and Services Branch", is_active=True),
    ]
    db.add_all(hotels)
    db.flush()
    db.add_all([
        HotelProfile(property_id=31),
        HotelProfile(property_id=32),
        HotelProfile(property_id=33, service_information="Airport transfer; spa services"),
        RoomType(id=301, property_id=31, name="Largest Room", max_adults=2,
                 max_children=0, room_size_sqm=140, view_type="Garden", is_active=True),
        RoomType(id=302, property_id=32, name="Facilities Room", max_adults=2,
                 max_children=0, room_size_sqm=55, view_type="Garden", is_active=True),
        RoomType(id=303, property_id=33, name="Sea View Room", max_adults=2,
                 max_children=0, room_size_sqm=32, view_type="Sea", is_active=True),
    ])
    facilities = [
        HotelFacility(id=index, name=f"Facility {index}", code=f"TEST_{index}", is_active=True)
        for index in range(1, 9)
    ]
    db.add_all(facilities)
    db.flush()
    links = [HotelPropertyFacility(property_id=31, facility_id=1)]
    links.extend(HotelPropertyFacility(property_id=32, facility_id=index) for index in range(2, 7))
    links.extend(HotelPropertyFacility(property_id=33, facility_id=index) for index in range(7, 9))
    db.add_all(links)
    db.commit()

    conversation = _conversation(db)
    update_booking_context(db, conversation.conversation_id, {
        "current_hotel_id": 31,
        "current_city_id": 31,
        "current_topic": "hotel_information",
    })
    metrics_requested = []
    actual_metrics = chat_service._hotel_recommendation_metrics

    def track_metrics(session, hotel):
        metrics_requested.append(hotel.id)
        return actual_metrics(session, hotel)

    async def no_agent(**_kwargs):
        return None

    async def classify(*, message, **_kwargs):
        intent = "HOTEL_BRANCH_LIST" if "فروعكم" in message else "HOTEL_GENERAL_INQUIRY"
        return {"intent": intent, "category": "HOTEL", "language": "Arabic", "hotel_reference": "NONE"}

    async def identity_polish(draft, *_args, **_kwargs):
        return draft

    async def forbidden_rag(*_args, **_kwargs):
        raise AssertionError("Structured branch comparison must not call RAG.")

    monkeypatch.setattr(chat_service, "run_agent", no_agent)
    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_brand_in_conversation", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "_hotel_recommendation_metrics", track_metrics)
    monkeypatch.setattr(chat_service, "_polish_customer_reply", identity_polish)
    monkeypatch.setattr(chat_service, "retrieve_evidence", forbidden_rag)

    branches = await chat_service.process_customer_message(db, "اي فروعكم؟", conversation.conversation_id)
    assert all(hotel.name in branches["reply"] for hotel in hotels)

    generic = await chat_service.process_customer_message(db, "أفضل فرع إيه؟", conversation.conversation_id)
    assert "يعتمد على أولوياتك" in generic["reply"]
    assert all(hotel.name in generic["reply"] for hotel in hotels)
    assert "140 م²" not in generic["reply"]  # no branch is declared universally best by area

    metrics_requested.clear()
    sea_facilities = await chat_service.process_customer_message(
        db, "أفضل فرع من حيث إطلالة البحر والإمكانيات؟", conversation.conversation_id
    )
    assert set(metrics_requested) == {31, 32, 33}
    assert sea_facilities["reply"].find("Sea and Services Branch") < sea_facilities["reply"].find("Many Facilities Branch")
    assert "140 م²" not in sea_facilities["reply"]
    saved = get_booking_context(db, conversation.conversation_id)
    assert saved["current_hotel_id"] is None
    assert saved["recommendation_preferences"]["sea"] is True
    assert saved["recommendation_preferences"]["facilities"] is True
    assert saved["last_hotel_ids"] == [33, 32, 31]

    second = await chat_service.process_customer_message(db, "طب والفرع التاني؟", conversation.conversation_id)
    assert "Many Facilities Branch" in second["reply"]
    assert "Sea and Services Branch" not in second["reply"]
    assert get_booking_context(db, conversation.conversation_id)["last_hotel_ids"] == [33, 32, 31]


@pytest.mark.asyncio
async def test_room_then_branch_comparisons_keep_context_and_use_highest_price(
    isolated_context_db, monkeypatch
):
    db = isolated_context_db
    conversation = _conversation(db)
    hotel = SimpleNamespace(id=7, name="Alexandria Hotel", city_id=3, city=None, brand=None)
    garden_single = SimpleNamespace(
        id=11, name="Garden Single", property_id=7, is_active=True,
        max_occupancy=1, max_adults=1, max_children=0, bedroom_count=1,
        room_size_sqm=24, base_price=None, view_type="Garden", has_balcony=False,
        has_terrace=False, has_private_pool=False, has_living_area=False,
        has_kitchenette=False, room_category=None, family_features=[], feature_links=[],
        data_status="SAMPLE",
    )
    garden_suite = SimpleNamespace(
        id=12, name="Garden Family Suite", property_id=7, is_active=True,
        max_occupancy=4, max_adults=2, max_children=2, bedroom_count=2,
        room_size_sqm=80, base_price=None, view_type="Garden", has_balcony=False,
        has_terrace=False, has_private_pool=False, has_living_area=True,
        has_kitchenette=False, room_category="FAMILY", family_features=[], feature_links=[],
        data_status="SAMPLE",
    )
    monkeypatch.setattr(chat_service, "get_room_types_by_hotel", lambda db, hotel_id: [garden_single, garden_suite])
    monkeypatch.setattr(chat_service, "load_glossary", lambda db: None)
    monkeypatch.setattr(chat_service, "search_room_types_by_requirements", lambda db, hotel_id, req: [garden_single, garden_suite])

    async def use_grounded_fallback(**kwargs):
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_grounded_fallback)
    room_reply = await chat_service.generate_room_reply(
        db, hotel, "Arabic", "انا عيزة اوضة لشخص واحد على الجنينة في اسكندرية",
        conversation_context=[], conversation_id=conversation.conversation_id,
    )
    assert "Garden Single" in room_reply
    room_requirements = get_booking_context(db, conversation.conversation_id)["room_requirements"]
    assert room_requirements["guests"] == 1
    assert room_requirements["view"] == "garden"
    chosen = SimpleNamespace(id=1, name="Highest Price Hotel", city_id=1)
    other = SimpleNamespace(id=2, name="Lower Price Hotel", city_id=2)
    metrics = {
        1: {"hotel": chosen, "min_price": 5000, "max_price": 23900, "criterion_value": 23900,
            "average_area": None, "room_count": 0, "sea_count": 0, "garden_count": 0,
            "sea_share": 0, "garden_share": 0, "family_share": 0,
            "private_pool_count": 0, "facility_count": 0, "family_count": 0,
            "kids_club": False, "private_beach": False, "pool": False, "spa": False, "score": 0},
        2: {"hotel": other, "min_price": 4500, "max_price": 7500, "criterion_value": 7500,
            "average_area": None, "room_count": 0, "sea_count": 0, "garden_count": 0,
            "sea_share": 0, "garden_share": 0, "family_share": 0,
            "private_pool_count": 0, "facility_count": 0, "family_count": 0,
            "kids_club": False, "private_beach": False, "pool": False, "spa": False, "score": 0},
    }
    monkeypatch.setattr(chat_service, "_hotel_recommendation_metrics", lambda db, hotel: metrics[hotel.id])
    monkeypatch.setattr(chat_service, "get_hotel_display_name", lambda hotel, language: hotel.name)

    family_reply = chat_service.generate_hotel_recommendation_reply(
        db, [chosen, other], "Arabic", conversation_id=conversation.conversation_id,
        message="أفضل فرع لعائلة من 4 أفراد",
    )
    reply = chat_service.generate_hotel_recommendation_reply(
        db, [chosen, other], "Arabic", conversation_id=conversation.conversation_id,
        message="افضل فرع من حيث اغلى سعر",
    )

    saved = get_booking_context(db, conversation.conversation_id)
    assert "Highest Price Hotel" in reply
    assert "23,900" in reply
    assert family_reply
    assert saved["recommendation_preferences"]["criterion"] == "HIGHEST_PRICE"
    assert saved["recommendation_preferences"]["family"] is True
    assert saved["room_requirements"]["guests"] == 1
    assert saved["room_requirements"]["view"] == "garden"

    lowest_reply = chat_service.generate_hotel_recommendation_reply(
        db, [chosen, other], "Arabic", conversation_id=conversation.conversation_id,
        message="أرخص فرع",
    )
    assert "Lower Price Hotel" in lowest_reply
    assert "4,500" in lowest_reply
    assert get_booking_context(db, conversation.conversation_id)["recommendation_preferences"]["criterion"] == "LOWEST_PRICE"


@pytest.mark.asyncio
async def test_full_message_path_keeps_city_capacity_and_view_scopes_isolated(
    isolated_room_catalog, monkeypatch
):
    db = isolated_room_catalog

    async def no_agent_reply(**kwargs):
        return None

    actual_classifier = chat_service.classify_customer_message

    async def room_classifier(message, conversation_context=None):
        if chat_service.is_room_spec_request(message):
            return await actual_classifier(message, conversation_context)
        return {
            "intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
            "language": "Arabic", "hotel_reference": "CURRENT",
        }

    async def identity_polish(draft, *args, **kwargs):
        return draft
    async def fallback_without_llm(**kwargs):
         return kwargs["fallback_reply"]
    monkeypatch.setattr(chat_service, "run_agent", no_agent_reply)
    monkeypatch.setattr(chat_service, "classify_customer_message", room_classifier)
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *args, **kwargs: None)
    monkeypatch.setattr(chat_service, "room_counts_by_type", lambda *args, **kwargs: {})
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *args, **kwargs: None)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *args, **kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *args, **kwargs: [])
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    monkeypatch.setattr(
    chat_service,
    "try_generate_grounded_reply",
    fallback_without_llm,
)
    first = await chat_service.process_customer_message(db, "عايزة غرفة لفرد واحد في شرم")
    conversation_id = first["conversation"].conversation_id
    assert "Sharm Garden Single" in first["reply"]
    assert "Alexandria" not in first["reply"]
    assert first["reply"].index("Sharm Garden Single") < first["reply"].index("Sharm Grand Suite")

    view_followup = await chat_service.process_customer_message(
        db, "عايزة غرفة بإطلالة على البحر", conversation_id
    )
    assert "Sharm Sea Single" in view_followup["reply"]
    assert "Sharm Garden Single" not in view_followup["reply"]
    saved_before_city = get_booking_context(db, conversation_id)
    assert saved_before_city["current_topic"] == "room_spec_search"
    assert saved_before_city["room_requirements"]["guests"] == 1
    assert saved_before_city["room_requirements"]["view"] == "sea"
    assert chat_service.is_room_recommendation_followup(
        "طب خليها في اسكندرية", saved_before_city
    )
    assert not chat_service.is_room_recommendation_followup(
        "كم فندق في اسكندرية؟", {"current_topic": "new_topic"}
    )
    city_followup = await chat_service.process_customer_message(
        db, "طب خليها في اسكندرية", conversation_id
    )
    assert "Alexandria Sea Single" in city_followup["reply"]
    assert "Sharm" not in city_followup["reply"]
    city_context = get_booking_context(db, conversation_id)
    assert city_context["room_requirements"]["guests"] == 1
    assert city_context["room_requirements"]["view"] == "sea"

    guests_followup = await chat_service.process_customer_message(
        db, "لا خليها لشخصين", conversation_id
    )
    assert "Alexandria Sea Double" in guests_followup["reply"]
    assert "Alexandria Sea Single" not in guests_followup["reply"]
    context = get_booking_context(db, conversation_id)
    assert context["current_city_id"] == 2
    assert context["room_requirements"]["guests"] == 2
    assert context["room_requirements"]["view"] == "sea"

    no_cairo_results = await chat_service.process_customer_message(
        db, "عايزة غرفة لفرد واحد في القاهرة", conversation_id
    )
    assert "القاهرة" in no_cairo_results["reply"]
    assert "Sharm" not in no_cairo_results["reply"]
    assert "Alexandria" not in no_cairo_results["reply"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("edit_message", "changed_field", "changed_value"),
    [
        ("make it two beds", "beds", 2),
        ("خليها سريرين", "beds", 2),
        ("make it for two guests", "guests", 2),
        ("خليها لشخصين", "guests", 2),
        ("make it garden view", "view", "garden"),
        ("خليها بإطلالة جنينة", "view", "garden"),
    ],
)
async def test_full_conversation_merges_explicit_room_criteria_edits(
    isolated_room_catalog, monkeypatch, edit_message, changed_field, changed_value
):
    db = isolated_room_catalog
    sharm_single = db.query(RoomType).filter(RoomType.id == 103).one()
    sharm_single.bed_type = "1 Single Bed"
    alexandria_single = db.query(RoomType).filter(RoomType.id == 201).one()
    alexandria_single.bed_type = "1 Single Bed"
    alexandria_two_bed = RoomType(
        id=203,
        property_id=21,
        name="Alexandria Sea Two Bed Single Room",
        max_adults=1,
        max_children=0,
        max_occupancy=1,
        bedroom_count=1,
        bed_type="2 Single Beds",
        view_type="Sea",
        is_active=True,
    )
    db.add(alexandria_two_bed)
    db.commit()

    async def no_agent_reply(**_kwargs):
        return None

    async def room_classifier(*, message, conversation_context=None):
        return {
            "intent": "HOTEL_ROOM_INQUIRY", "category": "HOTEL",
            "language": "Arabic", "hotel_reference": "CURRENT",
        }

    async def identity_polish(draft, *_args, **_kwargs):
        return draft

    async def fallback_without_llm(**kwargs):
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "run_agent", no_agent_reply)
    monkeypatch.setattr(chat_service, "classify_customer_message", room_classifier)
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "room_counts_by_type", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "find_hotel_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fallback_without_llm)

    first = await chat_service.process_customer_message(
        db,
        "عايزة أوضة: فرد واحد، سرير واحد، غرفة نوم واحدة، إطلالة بحر في شرم الشيخ",
    )
    conversation_id = first["conversation"].conversation_id
    assert "Sharm Sea Single" in first["reply"]
    first_requirements = get_booking_context(db, conversation_id)["room_requirements"]
    assert first_requirements == {
        "guests": 1, "beds": 1, "bedrooms": 1, "view": "sea",
    }

    city_switch = await chat_service.process_customer_message(
        db, "طب خليها في اسكندرية", conversation_id
    )
    assert "Alexandria Sea Single" in city_switch["reply"]
    switched_requirements = get_booking_context(db, conversation_id)["room_requirements"]
    assert switched_requirements == first_requirements

    update_reply = await chat_service.process_customer_message(
        db, edit_message, conversation_id
    )
    assert update_reply["reply"]
    final_context = get_booking_context(db, conversation_id)
    assert final_context["current_city_id"] == 2
    assert final_context["current_hotel_id"] == 21
    expected_requirements = dict(first_requirements)
    expected_requirements[changed_field] = changed_value
    assert final_context["room_requirements"] == expected_requirements

    # A fresh room request has no anaphoric/edit wording and starts a new criteria set.
    await chat_service.process_customer_message(
        db, "I need a room with two beds", conversation_id
    )
    fresh_context = get_booking_context(db, conversation_id)
    assert fresh_context["room_requirements"] == {"beds": 2}


@pytest.mark.asyncio
async def test_hotel_switch_keeps_price_room_and_availability_scoped_to_current_hotel(
    isolated_room_catalog, monkeypatch
):
    db = isolated_room_catalog
    sharm_garden_single = db.query(RoomType).filter(RoomType.id == 101).one()
    sharm_garden_single.base_price = Decimal("4500")
    sharm_garden_single.base_price_currency_code = "EGP"
    sharm_garden_single.base_price_source = "isolated test fixture"
    sharm_garden_single.base_price_data_status = "VERIFIED"
    sharm_garden_single.base_price_verified_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    alexandria_single = db.query(RoomType).filter(RoomType.id == 201).one()
    alexandria_single.bed_type = "1 Single Bed"
    db.commit()

    hotels = {11: db.query(HotelProperty).filter(HotelProperty.id == 11).one(),
              21: db.query(HotelProperty).filter(HotelProperty.id == 21).one()}

    async def no_agent_reply(**_kwargs):
        return None

    async def classify(*, message, conversation_context=None):
        lowered = message.casefold()
        if "availability" in lowered or "available" in lowered:
            intent = "HOTEL_AVAILABILITY_INQUIRY"
        elif "price" in lowered or "how much" in lowered:
            intent = "HOTEL_PRICE_INQUIRY"
        else:
            intent = "HOTEL_ROOM_INQUIRY"
        return {
            "intent": intent, "category": "HOTEL", "language": "English",
            "hotel_reference": "CURRENT",
        }

    def find_hotel(_db=None, message="", **_kwargs):
        lowered = message.casefold()
        if "sharm branch a" in lowered:
            return hotels[11]
        if "alexandria branch" in lowered:
            return hotels[21]
        return None

    async def fallback_without_llm(**kwargs):
        return kwargs["fallback_reply"]

    async def identity_polish(draft, *_args, **_kwargs):
        return draft

    async def forbidden_rag(*_args, **_kwargs):
        raise AssertionError("Structured room, price, and availability turns must not call RAG.")

    monkeypatch.setattr(chat_service, "run_agent", no_agent_reply)
    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", find_hotel)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "room_counts_by_type", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "is_room_recommendation_request", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fallback_without_llm)
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    monkeypatch.setattr(chat_service, "retrieve_evidence", forbidden_rag)

    first = await chat_service.process_customer_message(
        db, "I need a room for one guest with a garden view at Sharm Branch A"
    )
    conversation_id = first["conversation"].conversation_id
    assert "Sharm Garden Single" in first["reply"]
    assert get_booking_context(db, conversation_id)["current_hotel_id"] == 11

    first_price = await chat_service.process_customer_message(
        db, "What's the base price?", conversation_id
    )
    assert "4,500" in first_price["reply"]

    changed_hotel_price = await chat_service.process_customer_message(
        db,
        "What's the price for Alexandria Sea Double at Alexandria Branch?",
        conversation_id,
    )
    context_after_switch = get_booking_context(db, conversation_id)
    assert context_after_switch["current_hotel_id"] == 21
    assert context_after_switch["current_city_id"] == 2
    assert "Alexandria Sea Double" in changed_hotel_price["reply"]
    assert "Sharm Garden Single" not in changed_hotel_price["reply"]
    assert "4,500" not in changed_hotel_price["reply"]

    price_followup = await chat_service.process_customer_message(
        db, "How much is it?", conversation_id
    )
    assert "Alexandria Sea Double" in price_followup["reply"]
    assert "Sharm Garden Single" not in price_followup["reply"]
    assert "4,500" not in price_followup["reply"]

    availability_followup = await chat_service.process_customer_message(
        db, "Is it available?", conversation_id
    )
    assert "availability checks are not offered" in availability_followup["reply"].casefold()
    after_availability = get_booking_context(db, conversation_id)
    assert after_availability["current_hotel_id"] == 21
    assert after_availability["last_room_type_ids"] == [202]

    guest_change = await chat_service.process_customer_message(
        db, "make it for two guests", conversation_id
    )
    final_context = get_booking_context(db, conversation_id)
    assert final_context["current_hotel_id"] == 21
    assert final_context["current_city_id"] == 2
    assert final_context["room_requirements"] == {"guests": 2, "view": "garden"}
    assert "Sharm Garden Single" not in guest_change["reply"]


@pytest.mark.asyncio
async def test_room_price_transport_and_new_room_topic_do_not_reuse_stale_filters_or_prices(
    isolated_room_catalog, monkeypatch
):
    db = isolated_room_catalog
    sharm_room = db.query(RoomType).filter(RoomType.id == 101).one()
    sharm_room.base_price = Decimal("4500")
    sharm_room.base_price_currency_code = "EGP"
    sharm_room.base_price_source = "isolated test fixture"
    sharm_room.base_price_data_status = "VERIFIED"
    sharm_room.base_price_verified_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    db.commit()

    hotels = {
        11: db.query(HotelProperty).filter(HotelProperty.id == 11).one(),
        21: db.query(HotelProperty).filter(HotelProperty.id == 21).one(),
    }
    airport_rows = {
        11: [{
            "name": "Sharm Airport", "name_ar": None, "iata_code": "SSH",
            "distance_km": 12, "drive_time_minutes": 20, "is_primary": True,
            "taxi_fare_min": None, "taxi_fare_max": None,
            "transfer_options": [{
                "vehicle_type": "PRIVATE_CAR", "vehicle_name_ar": None,
                "passenger_capacity": 3, "pricing_basis": "PER_VEHICLE",
                "price_amount": 400, "currency_code": "USD", "one_way": True,
                "round_trip_price": None, "data_status": "VERIFIED",
            }, {
                "vehicle_type": "MINIVAN", "vehicle_name_ar": None,
                "passenger_capacity": 6, "pricing_basis": "PER_VEHICLE",
                "price_amount": 600, "currency_code": "EUR", "one_way": False,
                "round_trip_price": None, "data_status": "VERIFIED",
            }],
        }],
        21: [{
            "name": "Hurghada Airport", "name_ar": None, "iata_code": "HRG",
            "distance_km": 20, "drive_time_minutes": 30, "is_primary": True,
            "taxi_fare_min": None, "taxi_fare_max": None, "transfer_options": [],
        }],
    }

    async def no_agent(**_kwargs):
        return None

    async def classify(*, message, conversation_context=None):
        lowered = message.casefold()
        if "airport" in lowered or "مطار" in message:
            intent = "HOTEL_TRANSPORTATION_INQUIRY"
        elif "price" in lowered or "how much" in lowered or "سعر" in message or "بكام" in message:
            intent = "HOTEL_PRICE_INQUIRY"
        else:
            intent = "HOTEL_ROOM_INQUIRY"
        return {
            "intent": intent, "category": "HOTEL",
            "language": "Arabic" if any("\u0600" <= char <= "\u06ff" for char in message) else "English",
            "hotel_reference": "CURRENT",
        }

    def find_hotel(_db=None, message="", **_kwargs):
        lowered = message.casefold()
        if "sharm branch a" in lowered:
            return hotels[11]
        if "alexandria branch" in lowered:
            return hotels[21]
        return None

    async def fallback_without_llm(**kwargs):
        return kwargs["fallback_reply"]

    async def identity_polish(draft, *_args, **_kwargs):
        return draft

    async def forbidden_rag(*_args, **_kwargs):
        raise AssertionError("Structured room, price, and transportation turns must not call RAG.")

    monkeypatch.setattr(chat_service, "run_agent", no_agent)
    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", find_hotel)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "room_counts_by_type", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "is_room_recommendation_request", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(chat_service, "get_hotel_information", lambda *, hotel_id, **_kwargs: {
        "id": hotel_id, "name": hotels[hotel_id].name, "city": hotels[hotel_id].city.name_en,
        "description": None, "highlights": [], "service_information": None,
    })
    monkeypatch.setattr(chat_service, "get_hotel_policies", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "get_hotel_restaurants", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "search_hotel_faqs", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "get_room_inventory", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "get_hotel_airports", lambda _db, hotel_id: airport_rows[hotel_id])
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", fallback_without_llm)
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    monkeypatch.setattr(chat_service, "retrieve_evidence", forbidden_rag)

    room_request = await chat_service.process_customer_message(
        db, "I need a room for one guest with a garden view at Sharm Branch A"
    )
    conversation_id = room_request["conversation"].conversation_id
    assert "Sharm Garden Single" in room_request["reply"]
    assert get_booking_context(db, conversation_id)["room_requirements"] == {"guests": 1, "view": "garden"}

    acknowledged = await chat_service.process_customer_message(db, "\u062a\u0645\u0627\u0645", conversation_id)
    acknowledged_context = get_booking_context(db, conversation_id)
    assert acknowledged_context["current_hotel_id"] == 11
    assert acknowledged_context["room_requirements"] == {"guests": 1, "view": "garden"}

    # Alternate languages and update one room constraint per turn. Prior constraints stay scoped.
    guest_edit = await chat_service.process_customer_message(
        db, "\u062e\u0644\u064a\u0647\u0627 \u0644\u0634\u062e\u0635\u064a\u0646", conversation_id
    )
    assert get_booking_context(db, conversation_id)["room_requirements"] == {"guests": 2, "view": "garden"}
    bed_edit = await chat_service.process_customer_message(db, "make it two beds", conversation_id)
    assert get_booking_context(db, conversation_id)["room_requirements"] == {
        "guests": 2, "view": "garden", "beds": 2,
    }
    view_edit = await chat_service.process_customer_message(
        db, "\u062e\u0644\u064a \u0627\u0644\u0625\u0637\u0644\u0627\u0644\u0629 \u0628\u062d\u0631", conversation_id
    )
    edited_context = get_booking_context(db, conversation_id)
    assert edited_context["room_requirements"] == {"guests": 2, "view": "sea", "beds": 2}
    assert edited_context["requested_language"] == "Arabic"

    room_price = await chat_service.process_customer_message(db, "What's the base price?", conversation_id)
    assert "4,500" in room_price["reply"]
    assert get_booking_context(db, conversation_id)["current_topic"] == "price"
    assert get_booking_context(db, conversation_id)["requested_language"] == "English"

    airport_followup = await chat_service.process_customer_message(
        db, "طب العربية الخاصة من مطار SSH بكام؟", conversation_id
    )
    assert "Sharm Airport" in airport_followup["reply"]
    assert "400 USD" in airport_followup["reply"]
    assert "للسيارة" in airport_followup["reply"]
    assert "4,500" not in airport_followup["reply"]
    assert get_booking_context(db, conversation_id)["current_topic"] == "transportation"

    minivan_followup = await chat_service.process_customer_message(
        db, "What about the minivan?", conversation_id
    )
    assert "Sharm Airport" in minivan_followup["reply"]
    assert "600 EUR per vehicle round trip" in minivan_followup["reply"]
    transport_context = get_booking_context(db, conversation_id)
    assert transport_context["current_airport_code"] == "SSH"
    assert transport_context["current_vehicle_type"] == "MINIVAN"
    assert transport_context["requested_language"] == "English"

    return_to_rooms = await chat_service.process_customer_message(
        db, "اعرض كل أنواع الغرف في Sharm Branch A", conversation_id
    )
    assert "Sharm Garden Single" in return_to_rooms["reply"]
    assert "Sharm Grand Suite" in return_to_rooms["reply"]
    assert "400 USD" not in return_to_rooms["reply"]
    assert get_booking_context(db, conversation_id)["current_topic"] == "room_catalog"

    short_arabic = await chat_service.process_customer_message(db, "\u0637\u0628 \u062f\u064a\u061f", conversation_id)
    assert get_booking_context(db, conversation_id)["current_hotel_id"] == 11
    assert "400 USD" not in short_arabic["reply"]
    short_english = await chat_service.process_customer_message(
        db, "what about this one?", conversation_id
    )
    assert get_booking_context(db, conversation_id)["current_hotel_id"] == 11
    assert "400 USD" not in short_english["reply"]

    new_hotel_request = await chat_service.process_customer_message(
        db, "Show all room types at Alexandria Branch", conversation_id
    )
    assert "Alexandria Sea Single" in new_hotel_request["reply"]
    assert "Alexandria Sea Double" in new_hotel_request["reply"]
    assert "Sharm" not in new_hotel_request["reply"]
    context_after_switch = get_booking_context(db, conversation_id)
    assert context_after_switch["current_hotel_id"] == 21
    assert context_after_switch["current_topic"] == "room_catalog"
    assert context_after_switch["requested_language"] == "English"

    unavailable_price = await chat_service.process_customer_message(
        db, "What's the base price for Alexandria Sea Double?", conversation_id
    )
    assert "Alexandria Sea Double" in unavailable_price["reply"]
    assert "4,500" not in unavailable_price["reply"]
    assert "Not currently available" in unavailable_price["reply"]


@pytest.mark.asyncio
async def test_meal_and_promotion_followups_remain_scoped_after_hotel_switch(
    isolated_room_catalog, monkeypatch
):
    db = isolated_room_catalog
    sharm_room = db.query(RoomType).filter(RoomType.id == 101).one()
    sharm_room.base_price = Decimal("4500")
    sharm_room.base_price_currency_code = "EGP"
    sharm_room.base_price_source = "isolated test fixture"
    sharm_room.base_price_data_status = "VERIFIED"
    sharm_room.base_price_verified_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    alexandria_room = db.query(RoomType).filter(RoomType.id == 202).one()
    alexandria_room.bed_type = "2 Single Beds"
    db.commit()

    hotels = {
        11: db.query(HotelProperty).filter(HotelProperty.id == 11).one(),
        21: db.query(HotelProperty).filter(HotelProperty.id == 21).one(),
    }
    meal_plans = {
        11: [{
            "code": "BREAKFAST", "name": "Sharm Breakfast Plan", "name_ar": "خطة إفطار شرم",
            "meals_included": ["breakfast"], "meal_times": {}, "beverages_included": None,
            "beverages_included_ar": None, "dietary_options": [], "dietary_options_ar": [],
            "children_policy": None, "children_policy_ar": None,
        }],
        21: [{
            "code": "BREAKFAST", "name": "Alexandria Breakfast Plan", "name_ar": "خطة إفطار الإسكندرية",
            "meals_included": ["breakfast"], "meal_times": {}, "beverages_included": None,
            "beverages_included_ar": None, "dietary_options": [], "dietary_options_ar": [],
            "children_policy": None, "children_policy_ar": None,
        }],
    }
    offers = {
        11: [],
        21: [{
            "name": "Alexandria Spring Offer", "discount_type": "PERCENTAGE",
            "discount_value": "10", "terms_and_conditions": "Minimum stay of two nights.",
            "start_date": "2026-01-01", "end_date": "2026-12-31",
            "eligible_room_types": ["Alexandria Sea Double"], "eligible_rate_plans": [],
            "minimum_stay_nights": 2, "exclusions": None, "combinable": False,
            "data_status": "VERIFIED",
        }],
    }
    generated = []
    meal_lookup_ids = []
    offer_lookup_ids = []
    service_lookup_ids = []

    async def no_agent_reply(**_kwargs):
        return None

    async def classify(*, message, conversation_context=None):
        lowered = message.casefold()
        if "service" in lowered or "spa" in lowered:
            intent = "HOTEL_SERVICE_INQUIRY"
        elif any(term in lowered for term in ("offer", "promotion", "deal", "terms")):
            intent = "HOTEL_PROMOTION_INQUIRY"
        elif any(term in lowered for term in ("meal", "breakfast", "dinner")):
            intent = "HOTEL_MEAL_INQUIRY"
        elif "price" in lowered or "how much" in lowered:
            intent = "HOTEL_PRICE_INQUIRY"
        else:
            intent = "HOTEL_ROOM_INQUIRY"
        return {
            "intent": intent, "category": "HOTEL", "language": "English",
            "hotel_reference": "CURRENT",
        }

    def find_hotel(_db=None, message="", **_kwargs):
        lowered = message.casefold()
        if "sharm branch a" in lowered:
            return hotels[11]
        if "alexandria branch" in lowered:
            return hotels[21]
        return None

    def get_plans(_db, hotel_id):
        meal_lookup_ids.append(hotel_id)
        return meal_plans[hotel_id]

    def get_offerings(_db, hotel_id):
        meal_lookup_ids.append(hotel_id)
        return []

    def get_offers(*, db, hotel_id):
        offer_lookup_ids.append(hotel_id)
        return offers[hotel_id]

    async def grounded_fallback(**kwargs):
        generated.append(kwargs)
        return kwargs["fallback_reply"]

    async def service_reply(*, hotel, **_kwargs):
        service_lookup_ids.append(hotel.id)
        return "Alexandria spa services are listed with advance booking." if hotel.id == 21 else "Sharm services are not listed."

    async def identity_polish(draft, *_args, **_kwargs):
        return draft

    async def no_agent(**_kwargs):
        return None

    async def forbidden_rag(*_args, **_kwargs):
        raise AssertionError("Structured meal, promotion, and price turns must not call RAG.")

    monkeypatch.setattr(chat_service, "run_agent", no_agent)
    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", find_hotel)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_meal_plans", get_plans)
    monkeypatch.setattr(chat_service, "get_meal_offerings", get_offerings)
    monkeypatch.setattr(
        "app.services.hotel_content_service.get_hotel_restaurants",
        lambda *_args, **_kwargs: [],
    )
    monkeypatch.setattr(chat_service, "get_hotel_promotions", get_offers)
    monkeypatch.setattr(chat_service, "generate_hotel_information_reply", service_reply)
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", grounded_fallback)
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    monkeypatch.setattr(chat_service, "room_counts_by_type", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "is_room_recommendation_request", lambda *_args, **_kwargs: False)
    monkeypatch.setattr(chat_service, "retrieve_evidence", forbidden_rag)

    first_price = await chat_service.process_customer_message(
        db, "What's the room price for Sharm Garden Single at Sharm Branch A?"
    )
    conversation_id = first_price["conversation"].conversation_id
    assert "4,500" in first_price["reply"]

    meal_question = await chat_service.process_customer_message(
        db, "What meal plans and prices are listed at Sharm Branch A?", conversation_id
    )
    assert "Sharm Breakfast Plan" in meal_question["reply"]
    assert "4,500" not in meal_question["reply"]
    assert "EGP" not in meal_question["reply"]
    assert not any(item["additional_data"].get("meal_plans") and item["hotel"].id == 11
                   and any("price" in str(plan).casefold() for plan in item["additional_data"]["meal_plans"])
                   for item in generated)

    breakfast_followup = await chat_service.process_customer_message(
        db, "What about breakfast?", conversation_id
    )
    assert "Sharm Breakfast Plan" in breakfast_followup["reply"]
    assert meal_lookup_ids[-2:] == [11, 11]

    offer_question = await chat_service.process_customer_message(
        db, "What offers are available at Alexandria Branch?", conversation_id
    )
    assert "Alexandria Spring Offer" in offer_question["reply"]
    assert "Sharm" not in offer_question["reply"]
    assert "10%" in offer_question["reply"]
    assert get_booking_context(db, conversation_id)["current_hotel_id"] == 21

    terms_followup = await chat_service.process_customer_message(
        db, "What are the terms?", conversation_id
    )
    assert "Alexandria Spring Offer" in terms_followup["reply"]
    assert "Sharm" not in terms_followup["reply"]
    assert offer_lookup_ids == [21, 21]
    assert all(item["terms_and_conditions"] == "Minimum stay of two nights."
               for call in generated if call.get("additional_data", {}).get("answer_type") == "promotions"
               for item in call["additional_data"]["promotions"])

    independent_service = await chat_service.process_customer_message(
        db, "What services are available?", conversation_id
    )
    assert "Alexandria spa services" in independent_service["reply"]
    assert "Alexandria Spring Offer" not in independent_service["reply"]
    assert "10%" not in independent_service["reply"]
    assert service_lookup_ids == [21]
    assert get_booking_context(db, conversation_id)["current_hotel_id"] == 21
    assert get_booking_context(db, conversation_id)["current_topic"] == "hotel_service"

    no_offer_at_sharm = await chat_service.process_customer_message(
        db, "Any active offers at Sharm Branch A?", conversation_id
    )
    assert "Alexandria Spring Offer" not in no_offer_at_sharm["reply"]
    assert "couldn't confirm an active offer" in no_offer_at_sharm["reply"].casefold()
    assert offer_lookup_ids == [21, 21, 11]
    assert get_booking_context(db, conversation_id)["current_hotel_id"] == 11

    changed_hotel_price = await chat_service.process_customer_message(
        db, "What's the price of Alexandria Sea Double?", conversation_id
    )
    assert "Alexandria Sea Double" in changed_hotel_price["reply"]
    assert "4,500" not in changed_hotel_price["reply"]
    assert "Not currently available" in changed_hotel_price["reply"]

    guest_change = await chat_service.process_customer_message(
        db, "make it for two guests", conversation_id
    )
    context_after_guest_change = get_booking_context(db, conversation_id)
    assert context_after_guest_change["current_hotel_id"] == 21
    assert context_after_guest_change["room_requirements"] == {"guests": 2}

    guest_price_followup = await chat_service.process_customer_message(
        db, "What's the price for that room?", conversation_id
    )
    assert "Alexandria Sea Double" in guest_price_followup["reply"]
    assert "4,500" not in guest_price_followup["reply"]

@pytest.mark.asyncio
async def test_airport_transfer_followups_keep_airport_and_vehicle_scoped_to_current_hotel(
    isolated_room_catalog, monkeypatch
):
    db = isolated_room_catalog
    hotels = {
        11: db.query(HotelProperty).filter(HotelProperty.id == 11).one(),
        21: db.query(HotelProperty).filter(HotelProperty.id == 21).one(),
    }

    def transfer(vehicle, amount, currency, basis, *, status="VERIFIED", one_way=True):
        return {
            "vehicle_type": vehicle, "vehicle_name_ar": None,
            "passenger_capacity": 3, "pricing_basis": basis,
            "price_amount": amount, "currency_code": currency,
            "one_way": one_way, "round_trip_price": None,
            "data_status": status,
        }

    airport_data = {
        11: [
            {
                "name": "Sharm International Airport", "name_ar": None,
                "iata_code": "SSH", "distance_km": 12, "drive_time_minutes": 20,
                "is_primary": True, "taxi_fare_min": None, "taxi_fare_max": None,
                "transfer_options": [
                    transfer("PRIVATE_CAR", 400, "USD", "PER_VEHICLE"),
                    transfer("MINIVAN", 600, "EUR", "PER_VEHICLE", one_way=False),
                    transfer("SHARED_SHUTTLE", 35, "GBP", "PER_PERSON"),
                ],
            },
            {
                "name": "Cairo International Airport", "name_ar": None,
                "iata_code": "CAI", "distance_km": 500, "drive_time_minutes": 360,
                "is_primary": False, "taxi_fare_min": None, "taxi_fare_max": None,
                "transfer_options": [transfer("PRIVATE_CAR", 900, "USD", "PER_VEHICLE")],
            },
        ],
        21: [{
            "name": "Hurghada International Airport", "name_ar": None,
            "iata_code": "HRG", "distance_km": 20, "drive_time_minutes": 30,
            "is_primary": True, "taxi_fare_min": None, "taxi_fare_max": None,
            "transfer_options": [
                transfer("PRIVATE_CAR", 1200, "CAD", "PER_PERSON", status="UNVERIFIED"),
            ],
        }],
    }
    airport_lookup_ids = []
    rag_calls = []

    async def no_agent(**_kwargs):
        return None

    async def classify(*, message, conversation_context=None):
        return {
            "intent": "HOTEL_TRANSPORTATION_INQUIRY", "category": "HOTEL",
            "language": "Arabic" if any("\u0600" <= char <= "\u06ff" for char in message) else "English",
            "hotel_reference": "CURRENT",
        }

    def find_hotel(_db=None, message="", **_kwargs):
        lowered = message.casefold()
        if "sharm branch a" in lowered:
            return hotels[11]
        if "alexandria branch" in lowered:
            return hotels[21]
        return None

    def get_airports(_db, hotel_id):
        airport_lookup_ids.append(hotel_id)
        return airport_data[hotel_id]

    def get_hotel(_db=None, hotel_id=None, **kwargs):
        return hotels.get(hotel_id if hotel_id is not None else kwargs.get("hotel_id"))

    async def use_structured_fallback(**kwargs):
        return kwargs["fallback_reply"]

    async def identity_polish(draft, *_args, **_kwargs):
        return draft

    async def forbidden_rag(*_args, **_kwargs):
        rag_calls.append(True)
        raise AssertionError("Structured airport-transfer turns must not call RAG.")

    monkeypatch.setattr(chat_service, "run_agent", no_agent)
    monkeypatch.setattr(chat_service, "classify_customer_message", classify)
    monkeypatch.setattr(chat_service, "find_hotel_in_message", find_hotel)
    monkeypatch.setattr(chat_service, "get_hotel_by_id", get_hotel)
    monkeypatch.setattr(chat_service, "find_brand_in_message", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_match_clarification", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "maybe_explain_features", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(chat_service, "get_hotel_information", lambda *, db, hotel_id: {"hotel_id": hotel_id})
    monkeypatch.setattr(chat_service, "get_hotel_policies", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "get_hotel_restaurants", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "search_hotel_faqs", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(chat_service, "get_room_inventory", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(chat_service, "get_hotel_airports", get_airports)
    monkeypatch.setattr(
        "app.services.hotel_content_service.get_hotel_restaurants",
        lambda *_args, **_kwargs: [],
    )
    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_structured_fallback)
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    monkeypatch.setattr(chat_service, "retrieve_evidence", forbidden_rag)

    airport_question = await chat_service.process_customer_message(
        db, "Which airports are available for Sharm Branch A?"
    )
    conversation_id = airport_question["conversation"].conversation_id
    assert "Sharm International Airport" in airport_question["reply"]
    assert "Cairo International Airport" in airport_question["reply"]

    private_car = await chat_service.process_customer_message(
        db, "How much is the private car from SSH airport?", conversation_id
    )
    assert "400 USD per vehicle one way" in private_car["reply"]
    assert "900" not in private_car["reply"]

    minivan = await chat_service.process_customer_message(
        db, "What about the minivan?", conversation_id
    )
    assert "Sharm International Airport" in minivan["reply"]
    assert "600 EUR per vehicle round trip" in minivan["reply"]
    assert "400" not in minivan["reply"]
    assert "900" not in minivan["reply"]

    shared_bus = await chat_service.process_customer_message(
        db, "طب shared bus بكام؟", conversation_id
    )
    assert "Sharm International Airport" in shared_bus["reply"]
    assert "35 GBP للفرد" in shared_bus["reply"]
    assert "600" not in shared_bus["reply"]
    saved_transport = get_booking_context(db, conversation_id)
    assert saved_transport["current_airport_code"] == "SSH"
    assert saved_transport["current_vehicle_type"] == "SHARED_SHUTTLE"

    short_arabic_followup = await chat_service.process_customer_message(
        db, "طب بكام؟", conversation_id
    )
    assert "Sharm International Airport" in short_arabic_followup["reply"]
    assert "35 GBP للفرد" in short_arabic_followup["reply"]

    short_english_followup = await chat_service.process_customer_message(
        db, "How much is it?", conversation_id
    )
    assert "Sharm International Airport" in short_english_followup["reply"]
    assert "35 GBP per person" in short_english_followup["reply"]

    hotel_switch = await chat_service.process_customer_message(
        db, "Show transfer options for Alexandria Branch.", conversation_id
    )
    assert airport_lookup_ids[-1] == 21
    assert "Hurghada International Airport" in hotel_switch["reply"]
    assert "Sharm International Airport" not in hotel_switch["reply"]
    assert "400" not in hotel_switch["reply"]
    assert "600" not in hotel_switch["reply"]
    changed_context = get_booking_context(db, conversation_id)
    assert changed_context["current_hotel_id"] == 21
    assert changed_context["current_airport_code"] is None
    assert changed_context["current_vehicle_type"] is None

    unverified_followup = await chat_service.process_customer_message(
        db, "How much is the private car at HRG airport?", conversation_id
    )
    assert "price on request" in unverified_followup["reply"]
    assert "1200" not in unverified_followup["reply"]
    assert "CAD" not in unverified_followup["reply"]
    assert "per person" not in unverified_followup["reply"]
    assert "400" not in unverified_followup["reply"]

    unknown_airport = await chat_service.process_customer_message(
        db, "How much is the transfer from Dubai airport?", conversation_id
    )
    assert "1200" not in unknown_airport["reply"]
    assert "400" not in unknown_airport["reply"]
    assert "No matching transfer option" not in unknown_airport["reply"]
    assert airport_lookup_ids.count(11) >= 5
    assert airport_lookup_ids.count(21) >= 4
    assert rag_calls == []


def test_guest_bed_bedroom_requirements_and_city_aliases_are_distinct(isolated_room_catalog):
    db = isolated_room_catalog
    guest_request = parse_room_requirements("غرفة لفرد واحد")
    bed_request = parse_room_requirements("غرفة بسرير واحد")
    bedroom_request = parse_room_requirements("غرفة نوم واحدة")

    assert (guest_request.guests, guest_request.beds, guest_request.bedrooms) == (1, None, None)
    assert (bed_request.guests, bed_request.beds, bed_request.bedrooms) == (None, 1, None)
    assert (bedroom_request.guests, bedroom_request.beds, bedroom_request.bedrooms) == (None, None, 1)
    assert search_room_types_by_requirements(db, 11, bed_request) == []

    assert chat_service.find_city_in_message(db, "عايزة غرفة في شرم").id == 1
    assert chat_service.find_city_in_message(db, "غرفة في اسكندرية").id == 2
    assert chat_service.find_city_in_message(db, "غرفة في القاهرة").id == 3
    assert chat_service.find_city_in_message(db, "غرفة في مرسى علم").id == 4


def test_city_switch_is_a_followup_only_during_room_recommendation():
    message = "طب خليها في اسكندرية"
    saved_recommendation = {
        "current_topic": "room_spec_search",
        "room_requirements": {"guests": 1, "view": "sea"},
    }

    assert chat_service.is_room_recommendation_followup(message, saved_recommendation)
    assert chat_service.is_room_recommendation_followup(
        message, {**saved_recommendation, "current_topic": "room_recommendation"}
    )
    assert chat_service.is_room_recommendation_followup(
        "لا خليها لشخصين", saved_recommendation
    )
    assert not chat_service.is_room_recommendation_followup(message, None)
    assert not chat_service.is_room_recommendation_followup(
        message, {"current_topic": "room_catalog"}
    )
