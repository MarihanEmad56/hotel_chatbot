from app.database.session import SessionLocal
from app.services.room_service import (
    get_room_types_by_hotel,
    get_room_type_by_id,
)


def test_get_room_types_by_hotel():
    db = SessionLocal()
    try:
        rooms = get_room_types_by_hotel(db, hotel_id=1)

        assert len(rooms) == 13

        for room in rooms:
            assert room.property_id == 1
            assert room.is_active is True

    finally:
        db.close()


def test_get_room_type_by_id():
    db = SessionLocal()
    try:
        room = get_room_type_by_id(
            db,
            hotel_id=1,
            room_type_id=1,
        )

        assert room is not None
        assert room.id == 1
        assert room.property_id == 1
        assert room.is_active is True

    finally:
        db.close()


def test_get_room_type_by_invalid_id():
    db = SessionLocal()
    try:
        room = get_room_type_by_id(
            db,
            hotel_id=1,
            room_type_id=999999,
        )

        assert room is None

    finally:
        db.close()