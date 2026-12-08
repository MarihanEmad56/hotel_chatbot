"""Small, source-backed room facts. Missing facts intentionally stay unknown.

Unit totals below come from the 2025 Rixos Radamis hotel fact sheet. It reports
counts by room type but does not publish room numbers, floors, or building IDs;
we therefore store aggregate counts and create no HotelRoom rows.
"""

RADAMIS_FACTSHEET = "https://cms.joinup.travel/storage/hotel/51702/files_en/Rixos-Radamis-ENG.pdf"
MONTAZA_FACTSHEET = "https://cms.joinup.travel/storage/hotel/48013/files_en/Rixos-Montaza-Alexandria.pdf"

# Exact room-type labels and unit counts as printed in the fact sheet (page 7).
# Counts are published hotel aggregates, not date-specific availability.
REPORTED_ROOM_COUNTS = {
    "Rixos Montaza Alexandria": {
        "Deluxe Room Park View (Nariman)": 100,
        "Deluxe Room Sea View (Nariman)": 136,
        "Premium Room Beach Access": 50,
        "King Fouad Premium Room Sea View": 68,
        "Deluxe Suite Park View": 15,
        "Deluxe Suite Sea View": 15,
        "Family Duplex Suite": 34,
        "Salamlek Palace Grand Suite": 6,
        "Salamlek Palace Royal Suite": 8,
        "Club Superior Room": 94,
    },
    "Rixos Radamis Sharm El Sheikh": {
        "Superior Room Tirana": 346,
        "Family Room Tirana": 72,
        "Junior Suite Tirana": 35,
        "Superior Room Blue Planet": 113,
        "Family Room Blue Planet": 263,
        "Junior Suite Blue Planet": 10,
        "Senior Suite Blue Planet": 14,
        "2 Bedroom Deluxe Suite": 12,
        "Superior Room Beach Side": 154,
        "Deluxe Room Beach Side": 331,
        "Premium Room Beach Side": 196,
        "Junior Suite Beach Side": 32,
        "Senior Suite Beach Side": 7,
        "Executive Suite Beach Side": 47,
        "Queen Suite Beach Side": 6,
        "Presidential Suite Beach Side": 2,
        "Royal Suite Beach Side": 2,
    },
}
ROOM_COUNT_SOURCE_BY_HOTEL = {
    "Rixos Montaza Alexandria": MONTAZA_FACTSHEET,
    "Rixos Radamis Sharm El Sheikh": RADAMIS_FACTSHEET,
}


def apply_reported_room_counts(db, hotels, *, verified_at):
    """Attach documented aggregate counts to exact type names; never guess-match."""
    from sqlalchemy import select

    from app.database.models import RoomType

    by_name = {hotel.name: hotel for hotel in hotels}
    updated = 0
    for hotel_name, type_counts in REPORTED_ROOM_COUNTS.items():
        hotel = by_name.get(hotel_name)
        if hotel is None:
            continue
        for type_name, count in type_counts.items():
            room_type = db.scalar(select(RoomType).where(
                RoomType.property_id == hotel.id,
                RoomType.name == type_name,
                RoomType.is_active.is_(True),
            ))
            if room_type is None:
                continue
            # Preserve any verified count already entered from a newer source.
            if room_type.unit_count_data_status == "VERIFIED":
                continue
            room_type.reported_unit_count = count
            room_type.unit_count_source = ROOM_COUNT_SOURCE_BY_HOTEL[hotel_name]
            room_type.unit_count_data_status = "VERIFIED"
            room_type.unit_count_verified_at = verified_at
            updated += 1
    return {"verified_room_type_counts": updated}
