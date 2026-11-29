from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.room_search_service import search_rooms


router = APIRouter(prefix="/rooms", tags=["Room Catalog"])


def serialize_room_result(item):
    room = item["room_type"]
    hotel = item["hotel"]
    city = item["city"]
    brand = item["brand"]
    verified = bool(room.base_price is not None and room.base_price_currency_code == "EGP"
                    and room.base_price_source and room.base_price_verified_at)
    return {
        "room_type": {
            "id": room.id, "name": room.name, "description": room.description,
            "accommodation_type": room.accommodation_type, "room_category": room.room_category,
            "bedroom_count": room.bedroom_count, "max_adults": room.max_adults,
            "max_children": room.max_children, "room_size_sqm": room.room_size_sqm,
            "bed_type": room.bed_type, "view_type": room.view_type,
            "base_price": room.base_price if verified else None,
            "base_price_currency_code": "EGP" if verified else None,
            "base_price_data_status": room.base_price_data_status if verified else None,
        },
        "hotel": {"id": hotel.id, "name": hotel.name},
        "city": {"id": city.id, "name": city.name_en} if city else None,
        "brand": {"id": brand.id, "name": brand.name} if brand else None,
        "features": [{"id": f.id, "name": f.name, "code": f.code} for f in item["features"]],
    }


@router.get("/search")
def search_room_catalog(
    city_id: int | None = Query(default=None, ge=1),
    hotel_id: int | None = Query(default=None, ge=1),
    accommodation_type: str | None = None,
    room_category: str | None = None,
    bedroom_count: int | None = Query(default=None, ge=1),
    feature_codes: list[str] | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    try:
        results = search_rooms(
            db=db, city_id=city_id, hotel_id=hotel_id,
            accommodation_type=accommodation_type, room_category=room_category,
            bedroom_count=bedroom_count, feature_codes=feature_codes,
            limit=limit, offset=offset,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    return {"total_results": len(results), "results": [serialize_room_result(item) for item in results]}
