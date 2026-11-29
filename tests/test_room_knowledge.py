from types import SimpleNamespace

from app.database.models import RoomType
from app.services.chat_service import (
    _room_has_private_pool,
    _room_has_swim_up,
)
from app.services.llm_context_service import serialize_room
from app.database.sample_seed import _room_specs


def test_room_schema_has_bilingual_comparison_and_provenance_fields():
    columns = RoomType.__table__.columns
    assert {"name_ar", "description_ar", "comparison_description_ar"} <= set(columns.keys())
    assert {"data_source_reference", "verified_at", "pool_access_type"} <= set(columns.keys())


def test_room_pool_access_types_keep_private_and_shared_swim_up_distinct():
    private = SimpleNamespace(pool_access_type="PRIVATE_POOL", feature_links=[])
    swim_up = SimpleNamespace(pool_access_type="SWIM_UP_SHARED", feature_links=[])
    shared = SimpleNamespace(pool_access_type="SHARED_POOL_ACCESS", feature_links=[])

    assert _room_has_private_pool(private)
    assert not _room_has_swim_up(private)
    assert _room_has_swim_up(swim_up)
    assert not _room_has_private_pool(swim_up)
    assert not _room_has_private_pool(shared)
    assert not _room_has_swim_up(shared)


def test_room_name_does_not_create_private_pool_fact():
    villa = SimpleNamespace(name="Private Pool Villa", has_private_pool=None, feature_links=[])
    swim_up_name = SimpleNamespace(name="Swim-up Suite", has_private_pool=None, feature_links=[])

    assert not _room_has_private_pool(villa)
    assert not _room_has_swim_up(swim_up_name)


def test_sample_seed_marks_synthetic_room_facts_and_shared_swim_up():
    swim_up = _room_specs(3, "Swim-Up Junior Suite", None)
    private_villa = _room_specs(7, "Private Pool Villa", None)

    assert swim_up["data_status"] == "SAMPLE"
    assert "not official" in swim_up["data_source_reference"]
    assert swim_up["pool_access_type"] == "SWIM_UP_SHARED"
    assert "not a private pool" in swim_up["pool_access_details"]
    assert private_villa["pool_access_type"] == "PRIVATE_POOL"


def test_bilingual_room_knowledge_is_serialized_without_losing_unknowns():
    room = SimpleNamespace(
        name="Lagoon Suite",
        name_ar="جناح البحيرة",
        description="A sample English description.",
        description_ar="وصف تجريبي.",
        pool_access_type="SWIM_UP_SHARED",
        pool_access_details="Direct access to a shared pool.",
        data_source_reference="SAMPLE seed",
        max_adults=2,
        max_children=1,
        room_size_sqm=None,
    )

    result = serialize_room(room)

    assert result["name_ar"] == "جناح البحيرة"
    assert result["description_ar"] == "وصف تجريبي."
    assert result["pool_access_type"] == "SWIM_UP_SHARED"
    assert result["data_source_reference"] == "SAMPLE seed"
    assert result["room_size_sqm"] is None


def test_room_price_comparison_names_rooms_with_no_saved_rates(db, monkeypatch):
    from types import SimpleNamespace
    from app.database.models import HotelProperty
    from app.services import chat_service
    from app.services.room_service import get_room_types_by_hotel

    hotel = db.query(HotelProperty).filter_by(name="Rixos Premium Seagate").one()
    rooms = get_room_types_by_hotel(db, hotel.id)
    monkeypatch.setattr(
        chat_service,
        "get_room_types_by_hotel",
        lambda db, hotel_id: rooms,
    )
    monkeypatch.setattr(db, "scalars", lambda *args, **kwargs: SimpleNamespace(all=lambda: []))

    reply = chat_service.build_room_price_comparison_reply(
        db=db,
        hotel=hotel,
        language="English",
    )

    assert all(room.name in reply for room in rooms)
    assert reply.count("Base price: not available in the database") == len(rooms)
    assert "SAMPLE" not in reply
    assert "night" not in reply.casefold()
