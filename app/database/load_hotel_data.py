"""Load the detailed HOTEL records from the centralized data module.

Use ``python -m app.database.load_all_hotel_data`` for the complete ordered load.
This module remains available when only the HOTEL profile details need loading.

Existing VERIFIED records are not overwritten. Records absent from the source
are retained in the database.
Hotels and room types are matched by NAME. A hotel or room that does not exist
yet in the database is skipped with a warning (create it with seed.py first).
"""
from __future__ import annotations

from datetime import time

from sqlalchemy import select

from app.database.hotel_data import FACILITIES, HOTELS
from app.database.models import (
    HotelFacility, HotelFAQ, HotelPolicy, HotelProfile, HotelProperty,
    HotelPropertyFacility, HotelRestaurant, RoomFeature, RoomType,
    RoomTypeFeature,
)
from app.database.session import SessionLocal

VIEW_FEATURES = {
    "Sea View": ["SEA_VIEW"], "Panoramic Sea View": ["SEA_VIEW", "PANORAMIC_VIEW"],
    "Beach Side View": ["SEA_VIEW"], "Beachfront": ["SEA_VIEW", "BEACHFRONT"],
    "Garden View": ["GARDEN_VIEW"], "Park View": ["GARDEN_VIEW"],
    "Pool View": ["POOL_VIEW"], "Lagoon View": ["POOL_VIEW"],
}
FEATURE_INFO = {
    "SEA_VIEW": ("Sea View", "View", "Sea-facing outlook from the accommodation."),
    "GARDEN_VIEW": ("Garden View", "View", "Outlook over landscaped gardens."),
    "POOL_VIEW": ("Pool View", "View", "Outlook over a pool area."),
    "PANORAMIC_VIEW": ("Panoramic View", "View", "Wide coastal or resort outlook."),
    "BEACHFRONT": ("Beachfront Setting", "Location", "Accommodation directly beside the beach."),
}
VIEW_CODES = set(FEATURE_INFO)


def _t(value):
    if not value:
        return None
    h, m = value.split(":")[:2]
    return time(int(h), int(m))


def _upsert(db, model, keys, values):
    obj = db.scalar(select(model).filter_by(**keys))
    if obj is None:
        obj = model(**keys, **values)
        db.add(obj)
    else:
        if getattr(obj, "data_status", None) == "VERIFIED":
            return obj
        for k, v in values.items():
            setattr(obj, k, v)
    db.flush()
    return obj


def main():
    db = SessionLocal()
    stats = {"hotels": 0, "rooms": 0, "faqs": 0, "policies": 0,
             "restaurants": 0, "services": 0}
    warnings = []
    try:
        # facility catalog
        facs = {}
        for code, f in FACILITIES.items():
            facs[code] = _upsert(db, HotelFacility, {"code": code}, {
                "name": f["name"], "category": f.get("category"),
                "description": f.get("description"), "is_active": True,
                "data_status": "SAMPLE"})
        # view features
        feats = {x.code: x for x in db.scalars(select(RoomFeature)).all()}
        for code, (name, cat, desc) in FEATURE_INFO.items():
            if code not in feats:
                feats[code] = _upsert(db, RoomFeature, {"code": code}, {
                    "name": name, "category": cat, "description": desc,
                    "is_active": True, "data_status": "SAMPLE"})

        for h in HOTELS:
            hotel = db.scalar(select(HotelProperty).where(HotelProperty.name == h["name"]))
            if hotel is None:
                warnings.append(f"Hotel not found, skipped: {h['name']}")
                continue
            hid, status = hotel.id, h.get("data_status", "SAMPLE")
            stats["hotels"] += 1

            # profile
            p = h.get("profile")
            if p:
                _upsert(db, HotelProfile, {"property_id": hid}, {
                    "description": p.get("description"), "hotel_category": p.get("category"),
                    "star_rating": p.get("star_rating"), "highlights": p.get("highlights", []),
                    "check_in_time": _t(p.get("check_in")), "check_out_time": _t(p.get("check_out")),
                    "reception_hours": p.get("reception_hours"),
                    "accessibility_information": p.get("accessibility"),
                    "service_information": p.get("services_text"),
                    "website_url": p.get("website"), "data_status": status})

            # services
            for s in h.get("services", []):
                if s["code"] not in facs:
                    warnings.append(f"{h['name']}: unknown service code {s['code']}")
                    continue
                fid = facs[s["code"]].id
                _upsert(db, HotelPropertyFacility, {"property_id": hid, "facility_id": fid}, {
                    "description": s.get("description"), "location": s.get("location"),
                    "operating_hours": s.get("hours"),
                    "reservation_required": s.get("reservation_required"),
                    "additional_charge": s.get("extra_charge"),
                    "is_available": s.get("available", True), "data_status": status})
                stats["services"] += 1

            # restaurants
            names = []
            for r in h.get("restaurants", []):
                names.append(r["name"])
                _upsert(db, HotelRestaurant, {"property_id": hid, "name": r["name"]}, {
                    "venue_type": r.get("type") or "Restaurant", "cuisine": r.get("cuisine"),
                    "description": r.get("description"), "location": r.get("location"),
                    "operating_hours": r.get("hours") or {}, "meal_periods": r.get("meal_periods") or [],
                    "reservation_required": r.get("reservation_required"),
                    "additional_charge": r.get("extra_charge"), "dress_code": r.get("dress_code"),
                    "is_active": True, "data_status": status})
                stats["restaurants"] += 1

            # policies (cleanliness score is kept inside the CLEANLINESS policy)
            titles = []
            for x in h.get("policies", []):
                cond = dict(x.get("conditions") or {})
                if x["type"] == "CLEANLINESS" and h.get("cleanliness_score") is not None:
                    cond["cleanliness_score"] = h["cleanliness_score"]
                    cond["scale"] = 10
                titles.append((x["type"], x["title"]))
                _upsert(db, HotelPolicy, {"property_id": hid, "policy_type": x["type"], "title": x["title"]}, {
                    "description": x["description"], "conditions": cond,
                    "is_active": True, "data_status": status})
                stats["policies"] += 1

            # FAQs
            seen = set()
            for lang, category, q, a in h.get("faqs", []):
                seen.add((lang, q))
                _upsert(db, HotelFAQ, {"property_id": hid, "language": lang, "question": q}, {
                    "category": category, "answer": a, "is_active": True, "data_status": status})
                stats["faqs"] += 1

            # rooms
            for r in h.get("rooms", []):
                room = db.scalar(select(RoomType).where(
                    RoomType.property_id == hid, RoomType.name == r["name"]))
                if room is None:
                    warnings.append(f"{h['name']}: room not found, skipped: {r['name']}")
                    continue
                room.name_ar = r.get("name_ar")
                room.description = r.get("description")
                room.description_ar = r.get("description_ar")
                room.view_type = r.get("view")
                if r.get("bed"):
                    room.bed_type = r["bed"]
                if r.get("size_sqm") is not None:
                    room.room_size_sqm = r["size_sqm"]
                if r.get("max_adults") is not None:
                    room.max_adults = r["max_adults"]
                if r.get("max_children") is not None:
                    room.max_children = r["max_children"]
                if r.get("balcony") is not None:
                    room.has_balcony = r["balcony"]
                room.data_status = status
                wanted = {feats[c].id for c in VIEW_FEATURES.get(r.get("view"), [])}
                allview = {feats[c].id for c in VIEW_CODES if c in feats}
                for fid in wanted:
                    _upsert(db, RoomTypeFeature, {"room_type_id": room.id, "feature_id": fid}, {
                        "is_available": True, "data_status": status})
                stats["rooms"] += 1

        db.commit()
        print("DONE:", stats)
        for w in warnings:
            print("WARNING:", w)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
