
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.database.models import City, RoomFeature


router = APIRouter(
    tags=["Reference Data"],
)


@router.get("/cities")
def list_cities(
    db: Session = Depends(get_db),
):
    statement = (
        select(City)
        .order_by(City.name_en)
    )

    cities = db.scalars(statement).all()

    return {
        "total_cities": len(cities),
        "cities": [
            {
                "id": city.id,
                "name_en": city.name_en,
            }
            for city in cities
        ],
    }


@router.get("/room-features")
def list_room_features(
    db: Session = Depends(get_db),
):
    statement = (
        select(RoomFeature)
        .where(RoomFeature.is_active.is_(True))
        .order_by(RoomFeature.name)
    )

    features = db.scalars(statement).all()

    return {
        "total_features": len(features),
        "features": [
            {
                "id": feature.id,
                "name": feature.name,
                "code": feature.code,
                "description": feature.description,
            }
            for feature in features
        ],
    }
