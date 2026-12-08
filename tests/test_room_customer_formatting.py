from types import SimpleNamespace

from app.database.models import RoomType
from app.services import chat_service
from app.services.chat_service import format_room_details_fallback, resolve_named_room_types
from app.services.fuzzy_matching_service import DUPLEX_ALIASES, match_aliases


def test_room_details_explain_missing_fields_without_sample_warning():
    room = SimpleNamespace(
        id=17, name="Deluxe Room Sea View", name_ar=None, room_size_sqm=42,
        max_adults=2, max_occupancy=None, bed_type=None, view_type="Sea View",
        bedroom_count=None, bathroom_count=None, has_balcony=None, has_terrace=None,
        pool_access_type=None, indoor_amenities=[], outdoor_amenities=[], feature_links=[],
        data_status="SAMPLE", data_source_reference="private-source-id",
    )
    answer = format_room_details_fallback([room], "English")
    assert "42" in answer and "Sea View" in answer
    assert "not recorded" in answer.casefold()
    assert "SAMPLE" not in answer and "not confirmed by the hotel" not in answer.casefold()
    assert "private-source-id" not in answer and "Category:" not in answer


def test_verified_room_with_missing_facts_does_not_receive_invented_values():
    room = SimpleNamespace(
        id=18, name="Junior Suite", name_ar=None, room_size_sqm=None,
        max_adults=2, max_occupancy=None, max_children=0, bed_type=None,
        view_type=None, bedroom_count=None, bathroom_count=None,
        has_balcony=None, has_terrace=None, has_living_area=None,
        has_dining_area=None, has_kitchenette=None, has_private_pool=None,
        pool_access_type=None, indoor_amenities=[], outdoor_amenities=[],
        family_features=[], distinguishing_features=[], included_services=[],
        feature_links=[], data_status="VERIFIED",
    )
    answer = format_room_details_fallback([room], "English")
    assert "size: not recorded" in answer.casefold()
    assert "view: not recorded" in answer.casefold()
    assert "bed configuration: not recorded" in answer.casefold()
    assert "Private pool: not recorded" in answer
    assert "sample" not in answer.casefold()


def test_duplex_spellings_resolve_without_substitution():
    for spelling in ("Duplex", "Dublex", "Dupleks", "Duplx"):
        assert match_aliases(spelling, DUPLEX_ALIASES).status == "matched"
    room = SimpleNamespace(id=1, name="Two Bedroom Family Suite", name_ar=None, room_category="SUITE")
    ids, status, concept = resolve_named_room_types("tell me more about dublex rooms", [room])
    assert ids == [] and status == "missing" and concept == "Duplex"


def test_room_base_price_fields_are_optional_and_room_scoped():
    assert RoomType.__table__.c.base_price.nullable is True
    assert RoomType.__table__.c.base_price_source.nullable is True
    assert RoomType.__table__.c.base_price_verified_at.nullable is True


def test_named_room_price_reply_hides_legacy_sample_plan_prices(monkeypatch):
    room = SimpleNamespace(
        id=1, property_id=9, name="Deluxe Room Sea View", name_ar=None,
        base_price=None, base_price_currency_code=None, base_price_source=None,
        base_price_verified_at=None,
    )
    other = SimpleNamespace(
        id=2, property_id=9, name="Family Room Garden View", name_ar=None,
        base_price=None, base_price_currency_code=None, base_price_source=None,
        base_price_verified_at=None,
    )
    class Result:
        def all(self): return []
    class DB:
        def scalars(self, statement): return Result()
    monkeypatch.setattr(chat_service, "get_room_types_by_hotel", lambda db, hotel_id: [room, other])
    monkeypatch.setattr(chat_service, "get_booking_context", lambda db, conversation_id: {})
    monkeypatch.setattr(chat_service, "update_booking_context", lambda db, conversation_id, updates: updates)
    answer = chat_service.generate_base_price_reply(
        DB(), SimpleNamespace(id=9), "how much is Deluxe Room Sea View?", "English", "conversation"
    )
    assert "Deluxe Room Sea View" in answer
    assert "Family Room Garden View" not in answer
    assert "Not currently available" in answer
    assert "SAMPLE" not in answer and "night" not in answer.casefold()
    assert "indicative" not in answer.casefold() and "experimental" not in answer.casefold()


def test_room_comparison_summary_reports_actual_differences_only():
    from types import SimpleNamespace
    from app.services.chat_service import format_room_comparison_fallback

    def room(name, area, capacity, view):
        return SimpleNamespace(
            id=area, name=name, room_size_sqm=area, max_adults=capacity,
            max_occupancy=None, bed_type=None, view_type=view,
            bedroom_count=None, bathroom_count=None, feature_links=[],
            indoor_amenities=[], outdoor_amenities=[],
        )

    reply = format_room_comparison_fallback([
        room("Deluxe Room", 35, 2, "Garden View"),
        room("Deluxe Suite", 55, 3, "Sea View"),
    ], "English")
    assert "Summary of differences" in reply
    assert "Area:" in reply and "35" in reply and "55" in reply
    assert "Maximum capacity:" in reply and "2" in reply and "3" in reply
    assert "unlisted features are not assumed" not in reply
    assert "\u0644\u0627 \u062a\u0638\u0647\u0631 \u0645\u064a\u0632\u0629 \u063a\u064a\u0631 \u0645\u062f\u0631\u062c\u0629" not in reply
