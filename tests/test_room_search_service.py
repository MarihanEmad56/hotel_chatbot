import inspect

from fastapi.testclient import TestClient

from app.database.session import SessionLocal
from app.main import app
from app.services.room_search_service import search_rooms


def test_search_rooms_is_catalog_only_and_scopes_to_hotel():
    db = SessionLocal()
    try:
        results = search_rooms(db=db, hotel_id=1)
        assert results
        assert all(item["hotel"].id == 1 and item["room_type"].is_active for item in results)
        assert all(item["availability"] is None and item["prices"] == [] for item in results)
    finally:
        db.close()


def test_catalog_search_has_no_date_or_occupancy_inputs():
    parameters = inspect.signature(search_rooms).parameters
    assert not {"check_in", "check_out", "adults", "children", "only_available"}.intersection(parameters)


def test_public_api_exposes_no_stay_date_or_availability_routes():
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()
    assert "/rooms/{room_type_id}/availability" not in schema["paths"]
    assert "/rooms/check-requested" not in schema["paths"]
    search_params = {item["name"] for item in schema["paths"]["/rooms/search"]["get"]["parameters"]}
    price_params = {item["name"] for item in schema["paths"]["/rooms/{room_type_id}/prices"]["get"]["parameters"]}
    assert not {"check_in", "check_out", "only_available"}.intersection(search_params)
    assert not {"check_in", "check_out"}.intersection(price_params)
