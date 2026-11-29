from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.models import RoomType
from app.database.session import get_db
from app.services.room_service import get_room_type_by_id


router = APIRouter(prefix="/rooms", tags=["Base Pricing"])


@router.get("/{room_type_id}/prices")
def get_room_prices(room_type_id: int, db: Session = Depends(get_db)):
    room = db.get(RoomType, room_type_id)
    if room is not None:
        room = get_room_type_by_id(db, room.property_id, room_type_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room type not found.")
    verified = bool(room.base_price is not None and room.base_price_currency_code == "EGP"
                    and room.base_price_source and room.base_price_verified_at)
    return {
        "room_type_id": room.id,
        "room_type_name": room.name,
        "base_price": room.base_price if verified else None,
        "currency_code": "EGP" if verified else None,
        "status": "AVAILABLE" if verified else "NOT_AVAILABLE",
        "base_price_data_status": room.base_price_data_status if verified else None,
    }
