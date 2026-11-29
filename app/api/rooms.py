
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.hotel_service import get_hotel_by_id
from app.services.room_service import get_room_types_by_hotel


router = APIRouter(
    prefix="/hotels",
    tags=["Rooms"],
)


@router.get("/{hotel_id}/rooms")
def list_hotel_rooms(
    hotel_id: int,
    db: Session = Depends(get_db),
):
    hotel = get_hotel_by_id(db, hotel_id)

    if hotel is None:
        raise HTTPException(
            status_code=404,
            detail="Hotel not found.",
        )

    rooms = get_room_types_by_hotel(db, hotel_id)

    return {
        "hotel_id": hotel.id,
        "hotel_name": hotel.name,
        "total_room_types": len(rooms),
        "rooms": [
            {
                "id": room.id,
                "name": room.name,
                "description": room.description,
                "accommodation_type": room.accommodation_type,
                "room_category": room.room_category,
                "bedroom_count": room.bedroom_count,
                "max_adults": room.max_adults,
                "max_children": room.max_children,
                "room_size_sqm": room.room_size_sqm,
                "bed_type": room.bed_type,
                "view_type": room.view_type,
                "has_balcony": room.has_balcony,
                "has_terrace": room.has_terrace,
                "features": [
                    {
                        "name": link.feature.name,
                        "code": link.feature.code,
                    }
                    for link in room.feature_links
                    if link.is_available and link.feature.is_active
                ],
            }
            for room in rooms
        ],
    }
