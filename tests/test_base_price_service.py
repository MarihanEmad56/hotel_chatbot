from sqlalchemy import select

from app.database.models import RoomType
from app.services.base_price_service import ensure_sample_room_base_prices
from app.services.chat_service import format_room_base_prices


def test_every_active_room_has_a_persisted_sample_or_verified_price(db):
    rooms = db.scalars(select(RoomType).where(RoomType.is_active.is_(True))).all()
    assert len(rooms) == 87
    prices = format_room_base_prices(db, rooms, "English")
    assert len(prices) == len(rooms)
    for room in rooms:
        assert room.base_price is not None and room.base_price > 0
        assert room.base_price_currency_code == "EGP"
        assert room.base_price_data_status in {"SAMPLE", "VERIFIED"}
        assert room.base_price_source and room.base_price_verified_at
        assert prices[room.id] == room.base_price


def test_sample_base_price_initialization_is_idempotent(db):
    rooms = db.scalars(select(RoomType).where(RoomType.is_active.is_(True))).all()
    snapshot = {room.id: (room.base_price, room.base_price_source, room.base_price_data_status) for room in rooms}
    assert ensure_sample_room_base_prices(db) == 0
    db.flush()
    assert {room.id: (room.base_price, room.base_price_source, room.base_price_data_status) for room in rooms} == snapshot
