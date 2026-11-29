
from app.database.session import SessionLocal
from app.services.hotel_service import (
    get_all_hotels,
    get_hotel_by_id,
)


def test_get_all_hotels():
    db = SessionLocal()
    try:
        hotels = get_all_hotels(db)

        assert len(hotels) > 0

        for hotel in hotels:
            assert hotel.is_active is True
            assert hotel.brand is not None
            assert hotel.city is not None

    finally:
        db.close()


def test_get_hotel_by_id():
    db = SessionLocal()
    try:
        hotel = get_hotel_by_id(db, hotel_id=1)

        assert hotel is not None
        assert hotel.id == 1
        assert hotel.is_active is True
        assert hotel.brand is not None
        assert hotel.city is not None

    finally:
        db.close()


def test_get_hotel_by_invalid_id():
    db = SessionLocal()
    try:
        hotel = get_hotel_by_id(db, hotel_id=999999)

        assert hotel is None

    finally:
        db.close()
