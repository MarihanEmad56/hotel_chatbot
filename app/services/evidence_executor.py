"""Runs a read plan against the database and returns rows.

One code path, whatever the question. The executor applies the filters the model asked for and
returns the rows it found. It does not decide what the answer is, it does not pick a reply, and
it has no branch on the kind of question - if a new question needs a new table, a new query is
added to ``_QUERIES``; the flow around it does not change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.services import hotel_content_service, hotel_facility_service, hotel_service, room_service
from app.services.fuzzy_matching_service import normalize_search_text
from app.services.query_plan import ReadPlan, ReadRequest

MAX_ROWS_PER_SOURCE = 60
SAMPLE_STATUS = "SAMPLE"

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


@dataclass
class ReadResult:
    source: str
    filters: dict[str, Any]
    rows: list[dict[str, Any]] = field(default_factory=list)
    note: str = ""

    def echo(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "filters": dict(self.filters),
            "count": len(self.rows),
            "note": self.note,
        }


@dataclass
class Evidence:
    """Everything the model is allowed to use when it writes the answer."""

    results: tuple[ReadResult, ...] = ()
    truncated: bool = False

    @property
    def rows(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for result in self.results:
            out.extend(result.rows)
        return out

    @property
    def total_rows(self) -> int:
        return sum(len(result.rows) for result in self.results)

    @property
    def empty(self) -> bool:
        return self.total_rows == 0

    def echo(self) -> list[dict[str, Any]]:
        return [result.echo() for result in self.results]

    def render(self, max_chars: int = 9000) -> str:
        """The evidence as text for the answer prompt."""
        if not self.results:
            return "(no reads were requested)"
        blocks: list[str] = []
        budget = max_chars
        for result in self.results:
            header = f"### {result.source} ({len(result.rows)} rows)"
            if result.filters:
                header += f" filters={result.filters}"
            lines = [header]
            budget -= len(header) + 1
            if result.note:
                lines.append(f"note: {result.note}")
                budget -= len(result.note) + 1
            shown = 0
            for row in result.rows:
                parts = [f"{key}={_fmt(value)}" for key, value in row.items() if value not in (None, "", [])]
                line = "- " + " | ".join(parts)
                if len(line) + 1 > budget - 40:
                    break
                lines.append(line)
                budget -= len(line) + 1
                shown += 1
            if shown < len(result.rows):
                lines.append(f"... {len(result.rows) - shown} more rows not shown")
            blocks.append("\n".join(lines))
            if budget <= 40:
                break
        return "\n\n".join(blocks)

    def sample_numbers(self) -> set[str]:
        """Numbers that come only from rows whose data_status is SAMPLE."""
        sample: set[str] = set()
        confirmed: set[str] = set()
        for result in self.results:
            for row in result.rows:
                target = sample if str(row.get("data_status") or "").upper() == SAMPLE_STATUS else confirmed
                for key, value in row.items():
                    if key == "data_status":
                        continue
                    target |= _numbers_in(value)
        return sample - confirmed

    def numbers(self) -> set[str]:
        """Every number that appears in the evidence, normalised for comparison."""
        found: set[str] = set()
        for result in self.results:
            found.add(_norm_number(len(result.rows)))
            for row in result.rows:
                for value in row.values():
                    for number in _numbers_in(value):
                        found.add(number)
        found.discard("")
        return found

    def names(self) -> set[str]:
        """Names the reply is allowed to mention, lowercased."""
        found: set[str] = set()
        for result in self.results:
            for row in result.rows:
                for key in ("name", "name_ar", "hotel", "city"):
                    value = row.get(key)
                    if isinstance(value, str) and value.strip():
                        found.add(value.strip().casefold())
        return found


MAX_LIST_ITEMS = 8
MAX_TEXT_CHARS = 200


def _names(values: Any) -> list[str]:
    """Keep a readable slice of a JSON list of names."""
    if not values:
        return []
    out: list[str] = []
    for value in values:
        if isinstance(value, dict):
            name = value.get("name") or value.get("name_ar") or value.get("label")
        else:
            name = value
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
        if len(out) >= MAX_LIST_ITEMS:
            break
    return out


def _feature_names(room: Any) -> list[str]:
    """The room's registered feature links, which is what a features question is about."""
    out: list[str] = []
    for link in getattr(room, "feature_links", None) or []:
        feature = getattr(link, "feature", None)
        name = getattr(feature, "name", None)
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
        if len(out) >= MAX_LIST_ITEMS:
            break
    return out


def _short(text: Any, limit: int = MAX_TEXT_CHARS) -> str | None:
    if not isinstance(text, str):
        return None
    clean = " ".join(text.split())
    if not clean:
        return None
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _fmt(value: Any) -> str:
    if isinstance(value, Decimal):
        value = float(value)
        if value == int(value):
            return str(int(value))
        return f"{value:.2f}".rstrip("0").rstrip(".")
    if isinstance(value, (list, tuple)):
        return ", ".join(_fmt(item) for item in value)
    return str(value)


def _numbers_in(value: Any) -> set[str]:
    if isinstance(value, bool) or value is None:
        return set()
    if isinstance(value, (int, float, Decimal)):
        return {_norm_number(value)}
    if isinstance(value, (list, tuple)):
        found: set[str] = set()
        for item in value:
            found |= _numbers_in(item)
        return found
    if isinstance(value, str):
        return {_norm_number(match) for match in re.findall(r"\d+(?:[.,]\d+)?", value.translate(_ARABIC_DIGITS))}
    return set()


def _norm_number(value: Any) -> str:
    text = str(value).translate(_ARABIC_DIGITS).replace(",", "").strip()
    try:
        number = float(text)
    except (TypeError, ValueError):
        return text
    if number == int(number):
        return str(int(number))
    return f"{number:.4f}".rstrip("0").rstrip(".")


# --------------------------------------------------------------------------- spelling

# The customer writes "اسكندرية", the database holds "الإسكندرية", and the model passes whichever
# it read in the message. Comparing the raw strings drops every hotel, and the bot then answers
# "cannot confirm" about a city it does have. Fold both sides before comparing.
_ARTICLE = re.compile(r"(^|\s)ال")


def _fold(value: Any) -> str:
    if value is None:
        return ""
    text = normalize_search_text(str(value)).replace("ة", "ه")
    text = _ARTICLE.sub(r"\1", text)
    return " ".join(text.split())


def _fold_hit(haystack: Any, needle: Any) -> bool:
    """True when one folded string contains the other, in either direction."""
    left = _fold(haystack)
    right = _fold(needle)
    if not right:
        return True
    return right in left or left in right


# Filter vocabularies, not question routing: the model may send a view or bed word in Arabic and
# the column is in English. These maps translate the value of one filter.
VIEW_ALIASES: dict[str, tuple[str, ...]] = {
    "sea": ("sea", "seaview", "بحر", "بحري", "بحريه"),
    "garden": ("garden", "park", "حديقه", "جنينة", "جنينه", "بارك"),
    "pool": ("pool", "مسبح", "بسين"),
    "beach": ("beach", "شاطئ", "شاطي", "شاطئيه"),
    "city": ("city", "مدينه"),
}

BED_ALIASES: dict[str, tuple[str, ...]] = {
    "king": ("king", "كينج", "كينغ"),
    "queen": ("queen", "كوين"),
    "double": ("double", "دبل", "دوبل"),
    "twin": ("twin", "توين", "سريرين"),
    "single": ("single", "سنجل", "مفرد"),
}


def _canonical_keys(value: str, aliases: dict[str, tuple[str, ...]]) -> set[str]:
    """Map whatever the model sent onto the vocabulary the column uses."""
    fold = _fold(value)
    keys: set[str] = set()
    for canonical, words in aliases.items():
        for word in words:
            folded = _fold(word)
            if folded and (folded == fold or folded in fold):
                keys.add(canonical)
    return keys


def _hotel_name_spellings(value: str) -> set[str]:
    """The spellings a customer may use for one hotel, from the project's own alias table."""
    fold = _fold(value)
    spellings = {_fold(value)}
    try:
        from app.services.rag_service import HOTEL_ALIASES
    except Exception:  # an import problem must not break the read
        HOTEL_ALIASES = ()
    for alias, name in HOTEL_ALIASES:
        folded_alias = _fold(alias)
        if folded_alias and (folded_alias in fold or fold in folded_alias):
            spellings.add(_fold(name))
    return {item for item in spellings if item}


# --------------------------------------------------------------------------- hotel lookup


def _hotel_dict(hotel) -> dict[str, Any]:
    city = getattr(hotel, "city", None)
    brand = getattr(hotel, "brand", None)
    return {
        "name": hotel.name,
        "brand": getattr(brand, "name", None),
        "city": getattr(city, "name", None),
        "city_en": getattr(city, "name_en", None),
        "address": hotel.address,
        "phone": hotel.phone,
        "email": hotel.email,
        "website": hotel.official_website_url,
        "maps": hotel.google_maps_url,
        "latitude": hotel.latitude,
        "longitude": hotel.longitude,
        "data_status": hotel.data_status,
    }


def resolve_hotels(db: Session, filters: dict[str, Any], cache: dict[tuple, list]) -> list:
    """Which hotels this read is about. Empty filters means every active hotel."""
    key = (
        _fold(filters.get("city")),
        _fold(filters.get("hotel_name")),
        _fold(filters.get("brand")),
    )
    if key in cache:
        return cache[key]

    hotels = list(hotel_service.get_all_hotels(db))
    city = filters.get("city")
    name = filters.get("hotel_name")
    brand = filters.get("brand")

    if city:
        hotels = [
            hotel for hotel in hotels
            if _fold_hit(getattr(getattr(hotel, "city", None), "name", ""), city)
            or _fold_hit(getattr(getattr(hotel, "city", None), "name_en", ""), city)
        ]
    if name:
        spellings = _hotel_name_spellings(name)
        hotels = [
            hotel for hotel in hotels
            if any(spelling and _fold_hit(hotel.name, spelling) for spelling in spellings)
        ]
    if brand:
        hotels = [
            hotel for hotel in hotels
            if _fold_hit(getattr(getattr(hotel, "brand", None), "name", ""), brand)
        ]
    cache[key] = hotels
    return hotels


# --------------------------------------------------------------------------- per-source queries


def _read_hotels(db: Session, read: ReadRequest, hotels: list) -> ReadResult:
    rows = [_hotel_dict(hotel) for hotel in hotels]
    return ReadResult(source=read.source, filters=read.filters, rows=rows[:MAX_ROWS_PER_SOURCE],
                      note=_cap_note(rows))


def _read_room_types(db: Session, read: ReadRequest, hotels: list) -> ReadResult:
    filters = read.filters
    capacity_min = filters.get("capacity_min")
    bedrooms_min = filters.get("bedrooms_min")
    view = filters.get("view") or ""
    bed_kind = filters.get("bed_kind") or ""
    view_keys = _canonical_keys(view, VIEW_ALIASES) if view else set()
    bed_keys = _canonical_keys(bed_kind, BED_ALIASES) if bed_kind else set()
    private_pool = filters.get("private_pool")
    price_max = filters.get("price_max")

    rows: list[dict[str, Any]] = []
    for hotel in hotels:
        for room in room_service.get_room_types_by_hotel(db, hotel.id):
            capacity = room.max_occupancy
            if capacity is None:
                capacity = (room.max_adults or 0) + (room.max_children or 0)
            if capacity_min is not None and capacity < capacity_min:
                continue
            if bedrooms_min is not None and (room.bedroom_count or 1) < bedrooms_min:
                continue
            if view:
                row_view = _fold(room.view_type)
                if view_keys:
                    if not any(item in row_view for item in view_keys):
                        continue
                elif not _fold_hit(row_view, view):
                    continue
            if bed_kind:
                row_bed = _fold(room.bed_type)
                if bed_keys:
                    if not any(item in row_bed for item in bed_keys):
                        continue
                elif not _fold_hit(row_bed, bed_kind):
                    continue
            if private_pool and not room.has_private_pool:
                continue
            if price_max is not None:
                if room.base_price is None or float(room.base_price) > float(price_max):
                    continue
            row = {
                "hotel": hotel.name,
                "name": room.name,
                "name_ar": room.name_ar,
                "type": room.accommodation_type,
                "category": room.room_category,
                "max_occupancy": capacity,
                "max_adults": room.max_adults,
                "max_children": room.max_children,
                "bedrooms": room.bedroom_count,
                "bed_type": room.bed_type,
                "view": room.view_type,
                "size_sqm": room.room_size_sqm,
                "bathrooms": room.bathroom_count,
                "private_pool": room.has_private_pool,
                "pool_access": room.pool_access_type,
                "balcony": room.has_balcony,
                "terrace": room.has_terrace,
                "kitchenette": room.has_kitchenette,
                "living_area": room.has_living_area,
                "features": _feature_names(room),
                "indoor": _names(room.indoor_amenities),
                "outdoor": _names(room.outdoor_amenities),
                "family": _names(room.family_features),
                "highlights": _names(room.distinguishing_features),
                "includes": _names(room.included_services),
                "description": _short(room.description or room.description_ar),
                "price": room.base_price,
                "currency": room.base_price_currency_code,
                "data_status": room.data_status,
            }
            rows.append(row)
    return ReadResult(source=read.source, filters=dict(filters), rows=rows[:MAX_ROWS_PER_SOURCE],
                      note=_empty_note(rows, read, hotels) or _cap_note(rows))


def _read_facilities(db: Session, read: ReadRequest, hotels: list) -> ReadResult:
    rows: list[dict[str, Any]] = []
    for hotel in hotels:
        for link in hotel_facility_service.get_hotel_facilities(db, hotel.id):
            facility = getattr(link, "facility", None)
            name = getattr(facility, "name", None)
            if not name:
                continue
            rows.append({
                "hotel": hotel.name,
                "name": name,
                "name_ar": getattr(facility, "name_ar", None),
                "available": getattr(link, "is_available", None),
                "details": getattr(link, "details", None),
            })
    return ReadResult(source=read.source, filters=dict(read.filters), rows=rows[:MAX_ROWS_PER_SOURCE],
                      note=_empty_note(rows, read, hotels) or _cap_note(rows))


def _read_policies(db: Session, read: ReadRequest, hotels: list) -> ReadResult:
    policy_type = read.filters.get("policy_type")
    rows: list[dict[str, Any]] = []
    for hotel in hotels:
        for policy in hotel_content_service.get_hotel_policies(db, hotel.id, policy_type):
            rows.append({
                "hotel": hotel.name,
                "policy_type": policy.get("policy_type"),
                "title": policy.get("title"),
                "title_ar": policy.get("title_ar"),
                "description": policy.get("description"),
                "description_ar": policy.get("description_ar"),
                "conditions": policy.get("conditions"),
                "data_status": policy.get("data_status"),
            })
    return ReadResult(source=read.source, filters=dict(read.filters), rows=rows[:MAX_ROWS_PER_SOURCE],
                      note=_empty_note(rows, read, hotels) or _cap_note(rows))


def _read_restaurants(db: Session, read: ReadRequest, hotels: list) -> ReadResult:
    rows: list[dict[str, Any]] = []
    for hotel in hotels:
        for venue in hotel_content_service.get_hotel_restaurants(db, hotel.id):
            rows.append({
                "hotel": hotel.name,
                "name": venue.get("name"),
                "venue_type": venue.get("venue_type"),
                "cuisine": venue.get("cuisine"),
                "cuisine_ar": venue.get("cuisine_ar"),
                "hours": venue.get("operating_hours"),
                "meal_periods": venue.get("meal_periods"),
                "reservation_required": venue.get("reservation_required"),
                "additional_charge": venue.get("additional_charge"),
                "data_status": venue.get("data_status"),
            })
    return ReadResult(source=read.source, filters=dict(read.filters), rows=rows[:MAX_ROWS_PER_SOURCE],
                      note=_empty_note(rows, read, hotels) or _cap_note(rows))


_QUERIES: dict[str, Callable[[Session, ReadRequest, list], ReadResult]] = {
    "hotels": _read_hotels,
    "room_types": _read_room_types,
    "facilities": _read_facilities,
    "policies": _read_policies,
    "restaurants": _read_restaurants,
}


def _empty_note(rows: list[dict[str, Any]], read: ReadRequest, hotels: list) -> str:
    if rows:
        return ""
    if not hotels:
        return f"no hotel matched {read.filters}"
    names = ", ".join(hotel.name for hotel in hotels[:5])
    return f"no {read.source} row matched {read.filters or 'no filters'} for {names}"


def _cap_note(rows: list[dict[str, Any]]) -> str:
    if len(rows) > MAX_ROWS_PER_SOURCE:
        return f"showing first {MAX_ROWS_PER_SOURCE} of {len(rows)} rows"
    return ""


def execute_plan(db: Session, plan: ReadPlan) -> Evidence:
    """Run every read in the plan. Never raises on an unknown source; it reports it instead."""
    cache: dict[tuple, list] = {}
    results: list[ReadResult] = []
    truncated = False
    for read in plan.reads:
        query = _QUERIES.get(read.source)
        if query is None:
            results.append(ReadResult(source=read.source, filters=dict(read.filters),
                                      note="unknown source"))
            continue
        hotels = resolve_hotels(db, read.filters, cache)
        result = query(db, read, hotels)
        if result.rows and len(result.rows) >= MAX_ROWS_PER_SOURCE:
            truncated = True
        results.append(result)
    return Evidence(results=tuple(results), truncated=truncated)
