"""Operational facts are reachable; room totals require sourced inventory evidence."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.database.models import (
    HotelAirport, HotelFacility, HotelMealPlan, HotelProperty, HotelPropertyFacility, HotelRoom, HotelTransferOption, RoomType,
)
from app.database.sample_seed_extended import seed_extended_data
from app.database.session import get_db
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def extended_seed():
    seed_extended_data()  # idempotent


@pytest.fixture(autouse=True)
def model_unreachable(monkeypatch):
    async def down(**kwargs):
        raise ConnectionError("model unavailable")

    for target in (
        "app.services.llm_service.generate_response",
        "app.services.chat_guard_service.generate_response",
        "app.services.llm_response_service.generate_response",
        "app.services.humanizer_service.generate_response",
    ):
        monkeypatch.setattr(target, down)


@pytest.fixture
def client(db):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


def _say(client, text, cid=None):
    response = client.post("/chat/", json={"message": text, "conversation_id": cid})
    assert response.status_code == 200, response.text
    return response.json()["reply"], response.json()["conversation_id"]


# --- data completeness: every branch -------------------------------------------------

def test_every_branch_has_kids_pool_airport_transfer_and_meal_plans(db):
    hotels = db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True))).all()
    assert len(hotels) >= 8
    kids = db.scalar(select(HotelFacility).where(HotelFacility.code == "KIDS_POOL"))
    for hotel in hotels:
        link = db.scalar(select(HotelPropertyFacility).filter_by(property_id=hotel.id, facility_id=kids.id))
        assert link is not None and link.is_available, hotel.name
        assert link.attributes["depth_max_m"] <= 0.8 and link.attributes["adult_supervision_required"] is True
        airports = db.scalars(select(HotelAirport).filter_by(property_id=hotel.id)).all()
        assert any(a.is_primary for a in airports), hotel.name
        assert all(a.distance_km and a.drive_time_minutes for a in airports)
        assert db.scalar(
            select(func.count()).select_from(HotelTransferOption).join(HotelAirport).where(HotelAirport.property_id == hotel.id)
        ) >= 2
        codes = {m.meal_plan_code for m in db.scalars(select(HotelMealPlan).filter_by(property_id=hotel.id))}
        assert codes == {"BREAKFAST", "HALF_BOARD", "FULL_BOARD", "ALL_INCLUSIVE"}, hotel.name


def test_seed_does_not_generate_physical_room_identifiers(db):
    before = db.scalar(select(func.count()).select_from(HotelRoom))
    from app.database.sample_seed_extended import _seed_rooms

    _seed_rooms(db, db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True))).all())
    assert db.scalar(select(func.count()).select_from(HotelRoom)) == before


def test_room_counts_ignore_legacy_sample_room_rows(db):
    from app.services.hotel_operations_service import get_room_inventory

    for hotel in db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True))):
        inventory = get_room_inventory(db, hotel.id)
        if hotel.name == "Rixos Radamis Sharm El Sheikh":
            assert inventory["total_rooms"] == 1642
            assert inventory["counts_complete"] is True
        elif hotel.name == "Rixos Montaza Alexandria":
            assert inventory["total_rooms"] == 0
            assert inventory["types_with_verified_counts"] == 10
            assert inventory["data_status"] == "PARTIAL"
        else:
            assert inventory["total_rooms"] == 0  # SAMPLE unit rows are not verified inventory
            assert inventory["data_status"] == "UNKNOWN"


def test_seed_is_idempotent(db):
    before = db.scalar(select(func.count()).select_from(HotelRoom))
    seed_extended_data()
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(HotelRoom)) == before


# --- reachable from the chat ---------------------------------------------------------------

def test_kids_pool_question_gets_the_kids_pool_not_the_generic_pool(client):
    _, cid = _say(client, "Tell me about Rixos Sharm El Sheikh")
    reply, _ = _say(client, "فيه مسبح اطفال؟", cid)
    assert "مسبح الأطفال" in reply and "0.3" in reply and "منقذ" in reply
    assert "حمام سباحة:" not in reply  # not the whole facility list


def test_airport_distance_and_transfer(client):
    _, cid = _say(client, "Rixos Premium Seagate")
    reply, _ = _say(client, "الفندق ده بعيد عن المطار قد ايه؟ وفي توصيل؟", cid)
    assert "مطار شرم الشيخ الدولي" in reply and "كم" in reply and "EGP" in reply
    reply, _ = _say(client, "is airport pickup available and how much?", cid)
    assert "EGP" in reply and "Sharm El Sheikh International Airport" in reply


def test_meal_plans_are_described_in_the_customers_language(client):
    _, cid = _say(client, "Rixos Premium Seagate")
    reply, _ = _say(client, "ايه انواع الوجبات؟", cid)
    assert "07:00-10:30" in reply and "شامل كل شيء" in reply
    assert "Tea, coffee" not in reply and "vegetarian" not in reply  # Arabic text, not leaked English


def test_how_many_rooms_means_real_rooms_how_many_types_means_types(client):
    _, cid = _say(client, "Rixos Premium Seagate")
    rooms, _ = _say(client, "كام غرفة في الفندق؟", cid)
    assert "420" not in rooms  # the old number was an invented SAMPLE total
    types, _ = _say(client, "how many room types are there?", cid)
    assert "420" not in types


def test_city_level_room_count_shows_physical_totals(client):
    reply, _ = _say(client, "كام غرفة في شرم الشيخ؟")
    assert "1642" in reply
    assert "560" not in reply  # legacy illustrative total


# --- detailed meals and transfers ------------------------------------------------------------

@pytest.fixture(scope="module", autouse=True)
def meals_transfers_seed():
    from app.database.sample_seed_meals_transfers import seed_meals_and_transfers

    seed_meals_and_transfers()


def test_every_branch_has_every_kind_of_meal_service(db):
    from app.database.models import HotelMealOffering

    required = {"BREAKFAST", "LUNCH", "AFTERNOON_SNACKS", "DINNER", "THEMED_NIGHTS", "LATE_NIGHT", "KIDS", "ROOM_SERVICE", "SPECIAL_DIET"}
    for hotel in db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True))):
        rows = db.scalars(select(HotelMealOffering).filter_by(property_id=hotel.id)).all()
        assert required <= {r.meal_type for r in rows}, hotel.name
        assert all(r.menu_highlights and r.menu_highlights_ar and r.serving_hours for r in rows), hotel.name


def test_every_transfer_option_has_operational_detail(db):
    for option in db.scalars(select(HotelTransferOption)).all():
        assert option.round_trip_price and option.free_waiting_minutes and option.cancellation_policy_ar
        assert option.booking_instructions_ar and option.meeting_point_ar and option.vehicle_name_ar


def test_breakfast_lunch_dinner_questions_get_their_own_menus(client):
    _, cid = _say(client, "ريكسوس راداميس")
    breakfast, cid = _say(client, "الفطار فيه ايه؟", cid)
    assert "فول وفلافل" in breakfast and "07:00-10:30" in breakfast and "مشمول في" in breakfast
    dinner, cid = _say(client, "والعشاء؟", cid)
    assert "بوفيه العشاء" in dinner and "ألا كارت" in dinner
    kids, cid = _say(client, "في اكل للاطفال؟", cid)
    assert "نجتس" in kids
    diet, _ = _say(client, "انا نباتي", cid)
    assert "نباتي" in diet and "24 ساعة" in diet


def test_meal_overview_lists_every_meal_type(client):
    _, cid = _say(client, "ريكسوس راداميس")
    reply, _ = _say(client, "ايه نظام الوجبات؟", cid)
    for word in ("الإفطار", "الغداء", "العشاء", "ليالي العشاء الموضوعية", "وجبات الأطفال", "خدمة الغرف", "الإقامة كاملة"[:0] or "خطط الوجبات"):
        assert word in reply


def test_airport_transfer_answer_has_prices_booking_and_cancellation(client):
    _, cid = _say(client, "ريكسوس راداميس")
    reply, _ = _say(client, "في توصيل من المطار؟", cid)
    for word in ("ذهاب وعودة", "انتظار مجاني", "الحجز:", "الإلغاء:", "الدفع:", "تاكسي المطار", "زيادة 20%"):
        assert word in reply
    english, _ = _say(client, "how do I book the airport pickup and what does it cost?", cid)
    assert "round trip" in english and "Cancellation:" in english
