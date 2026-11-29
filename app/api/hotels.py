
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.hotel_service import (
    get_all_hotels,
    get_hotel_by_id,
    get_hotel_information,
)

router = APIRouter(
    prefix="/hotels",
    tags=["Hotels"],
)


@router.get("/")
def list_hotels(db: Session = Depends(get_db)):
    hotels = get_all_hotels(db)

    return [
        {
            "id": hotel.id,
            "name": hotel.name,
            "brand": hotel.brand.name if hotel.brand else None,
            "city": hotel.city.name_en if hotel.city else None,
        }
        for hotel in hotels
    ]


@router.get("/{hotel_id}")
def hotel_details(
    hotel_id: int,
    db: Session = Depends(get_db),
):
    hotel = get_hotel_by_id(db, hotel_id)

    if hotel is None:
        raise HTTPException(
            status_code=404,
            detail="Hotel not found.",
        )

    information = get_hotel_information(db, hotel_id)
    return information
