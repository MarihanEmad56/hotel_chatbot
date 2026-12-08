from sqlalchemy import func, select

from app.database.models import RoomFeature, RoomType, RoomTypeFeature
from app.database.room_features_data import seed_room_features


def test_room_feature_seed_covers_every_active_sample_room_idempotently(db):
    first = seed_room_features(db)
    db.flush()
    sample_rooms = db.scalars(
        select(RoomType).where(RoomType.data_status != "VERIFIED")
    ).all()
    assert sample_rooms
    assert all(room.feature_links for room in sample_rooms)
    assert all(
        link.data_status == "SAMPLE"
        and link.feature.data_status == "SAMPLE"
        and link.feature.name_ar
        for room in sample_rooms
        for link in room.feature_links
        if link.is_available
    )

    link_count = db.scalar(select(func.count()).select_from(RoomTypeFeature))
    second = seed_room_features(db)
    db.flush()
    assert second["features_added"] == 0
    assert second["room_feature_links_added"] == 0
    assert db.scalar(select(func.count()).select_from(RoomTypeFeature)) == link_count
    assert first["rooms_with_sample_features"] == len(sample_rooms)


def test_room_feature_catalog_is_bilingual_and_separate_from_hotel_facilities(db):
    seed_room_features(db)
    db.flush()
    features = db.scalars(select(RoomFeature).where(RoomFeature.is_active.is_(True))).all()
    assert len(features) >= 50
    assert all(feature.name and feature.name_ar and feature.category for feature in features)
    assert {"BALCONY", "JACUZZI", "PRIVATE_POOL", "TWIN_BEDS", "BATHROBES"} <= {
        feature.code for feature in features
    }
