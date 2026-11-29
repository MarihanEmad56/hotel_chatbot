"""Persistence helpers for stable room-level base prices."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import HotelProperty, RoomType


HOTEL_TIER_MULTIPLIERS = {
    1: Decimal("1.12"), 2: Decimal("1.35"), 3: Decimal("1.28"),
    4: Decimal("1.24"), 5: Decimal("1.22"), 6: Decimal("1.18"),
    7: Decimal("1.55"), 8: Decimal("1.08"),
}
CATEGORY_BASE_EGP = {
    "STANDARD": Decimal("4200"), "SUPERIOR": Decimal("5400"),
    "DELUXE": Decimal("6800"), "PREMIUM": Decimal("8200"),
    "FAMILY": Decimal("10500"), "JUNIOR_SUITE": Decimal("9800"),
    "SUITE": Decimal("12800"), "EXECUTIVE": Decimal("15500"),
    "PRESIDENTIAL": Decimal("28500"), "ROYAL": Decimal("36000"),
    "VILLA": Decimal("26500"), "BUNGALOW": Decimal("18500"),
}


def _sample_price(room: RoomType, hotel: HotelProperty) -> Decimal:
    category = str(room.room_category or "DELUXE").upper()
    base = CATEGORY_BASE_EGP.get(category, Decimal("6800"))
    base *= HOTEL_TIER_MULTIPLIERS.get(hotel.id, Decimal("1.10"))
    base *= Decimal(str(1 + 0.14 * max(0, (room.bedroom_count or 1) - 1)))

    area = Decimal(str(room.room_size_sqm)) if room.room_size_sqm else None
    if area:
        # Area gently differentiates rooms within the same category; clip
        # the adjustment so incomplete or unusual specs cannot dominate.
        area_factor = Decimal("0.82") + min(max(area, Decimal("25")), Decimal("100")) / Decimal("200")
        base *= area_factor
    view = str(room.view_type or "").casefold()
    if any(term in view for term in ("sea", "beach", "panoramic")):
        base *= Decimal("1.12")
    elif "pool" in view:
        base *= Decimal("1.06")
    if room.has_private_pool or room.pool_access_type == "PRIVATE_POOL":
        base *= Decimal("1.20")
    elif "swim" in str(room.pool_access_type or "").casefold() or "swim-up" in room.name.casefold():
        base *= Decimal("1.10")
    if room.data_status == "VERIFIED":
        base *= Decimal("1.15")
    # Round to a customer-readable EGP increment while retaining variation.
    return (base / Decimal("100")).quantize(Decimal("1")) * Decimal("100")


def ensure_sample_room_base_prices(db: Session) -> int:
    """Fill missing active room prices once; leave every existing price intact."""
    rows = db.execute(
        select(RoomType, HotelProperty)
        .join(HotelProperty, HotelProperty.id == RoomType.property_id)
        .where(RoomType.is_active.is_(True), RoomType.base_price.is_(None))
        .order_by(RoomType.id)
    ).all()
    changed = 0
    now = datetime.now(timezone.utc)
    for room, hotel in rows:
        room.base_price = _sample_price(room, hotel).quantize(Decimal("0.01"))
        room.base_price_currency_code = "EGP"
        room.base_price_source = "SAMPLE_ESTIMATE_PENDING_OFFICIAL_RATE"
        room.base_price_data_status = "SAMPLE"
        room.base_price_verified_at = now
        changed += 1
    if changed:
        db.flush()
    return changed


def set_room_base_price(
    db: Session, room_type_id: int, amount, source: str,
    data_status: str = "VERIFIED", verified_at: datetime | None = None,
) -> RoomType:
    """Persist an explicitly supplied room base price with provenance."""
    try:
        price = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError("A valid base price is required.") from error
    if not price.is_finite() or price <= 0:
        raise ValueError("Base price must be a positive amount.")
    source = str(source or "").strip()
    status = str(data_status or "").strip().upper()
    if not source or status not in {"SAMPLE", "VERIFIED"}:
        raise ValueError("A source and SAMPLE or VERIFIED status are required.")
    room = db.get(RoomType, room_type_id)
    if room is None or not room.is_active:
        raise ValueError("An active room type was not found.")
    room.base_price = price.quantize(Decimal("0.01"))
    room.base_price_currency_code = "EGP"
    room.base_price_source = source
    room.base_price_data_status = status
    room.base_price_verified_at = verified_at or datetime.now(timezone.utc)
    db.flush()
    return room
