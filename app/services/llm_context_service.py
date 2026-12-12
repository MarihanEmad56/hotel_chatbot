
import json
import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any


# =========================================================
# 1. General serialization helpers
# =========================================================

def _get_attribute(
    source: Any,
    key: str,
    default: Any = None,
) -> Any:
    """
    Read a value from either a dictionary or an object.
    """
    if source is None:
        return default

    if isinstance(source, dict):
        return source.get(key, default)

    return getattr(source, key, default)


def _serialize_value(value: Any) -> Any:
    """
    Convert common Python values into JSON-compatible values.
    """
    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, dict):
        return {
            str(key): _serialize_value(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):
        return [
            _serialize_value(item)
            for item in value
        ]

    if isinstance(value, (str, int, float, bool)) or value is None:
        return value

    return str(value)


# =========================================================
# 2. Hotel serialization
# =========================================================

def serialize_hotel(hotel: Any) -> dict | None:
    if hotel is None:
        return None

    brand = _get_attribute(hotel, "brand")
    city = _get_attribute(hotel, "city")
    profile = _get_attribute(hotel, "profile")

    brand_name = (
        _get_attribute(brand, "name")
        if brand is not None
        else _get_attribute(hotel, "brand")
    )

    city_name = (
        _get_attribute(city, "name")
        if city is not None
        else _get_attribute(hotel, "city")
    )

    city_id = _get_attribute(hotel, "city_id")
    if city_id is None and city is not None and not isinstance(city, str):
        city_id = _get_attribute(city, "id")

    return {
        "id": _serialize_value(_get_attribute(hotel, "id")),
        "city_id": _serialize_value(city_id),
        "name": _serialize_value(_get_attribute(hotel, "name")),
        "brand": _serialize_value(brand_name),
        "city": _serialize_value(city_name),
        "address": _serialize_value(_get_attribute(hotel, "address")),
        "phone": _serialize_value(_get_attribute(hotel, "phone")),
        "email": _serialize_value(_get_attribute(hotel, "email")),
        "latitude": _serialize_value(_get_attribute(hotel, "latitude")),
        "longitude": _serialize_value(_get_attribute(hotel, "longitude")),
        "google_maps_url": _serialize_value(
            _get_attribute(hotel, "google_maps_url")
        ),
        "official_website_url": _serialize_value(
            _get_attribute(hotel, "official_website_url")
            or _get_attribute(profile, "website_url")
        ),
        "sample_contacts": _serialize_value(
            _get_attribute(hotel, "sample_contacts", [])
        ),
        "description": _serialize_value(
            _get_attribute(profile, "description")
            or _get_attribute(hotel, "description")
        ),
        "hotel_category": _serialize_value(
            _get_attribute(profile, "hotel_category")
            or _get_attribute(hotel, "hotel_category")
        ),
        "star_rating": _serialize_value(
            _get_attribute(profile, "star_rating")
            or _get_attribute(hotel, "star_rating")
        ),
        "highlights": _serialize_value(
            _get_attribute(
                profile,
                "highlights",
                _get_attribute(hotel, "highlights", []),
            )
        ),
        "check_in_time": _serialize_value(
            _get_attribute(profile, "check_in_time")
            or _get_attribute(hotel, "check_in_time")
        ),
        "check_out_time": _serialize_value(
            _get_attribute(profile, "check_out_time")
            or _get_attribute(hotel, "check_out_time")
        ),
        "reception_hours": _serialize_value(
            _get_attribute(profile, "reception_hours")
            or _get_attribute(hotel, "reception_hours")
        ),
        "accessibility_information": _serialize_value(
            _get_attribute(profile, "accessibility_information")
            or _get_attribute(hotel, "accessibility_information")
        ),
        "service_information": _serialize_value(
            _get_attribute(profile, "service_information")
            or _get_attribute(hotel, "service_information")
        ),
        "data_status": _serialize_value(
            _get_attribute(hotel, "data_status", "UNVERIFIED")
        ),
        "profile_data_status": _serialize_value(
            _get_attribute(
                profile,
                "data_status",
                _get_attribute(hotel, "profile_data_status", "UNVERIFIED"),
            )
        ),
    }


# =========================================================
# 3. Room features serialization
# =========================================================

def serialize_features(features: Any) -> list[dict]:
    if not features:
        return []

    serialized = []

    for item in features:
        feature = _get_attribute(item, "feature", item)

        if feature is None:
            continue

        serialized.append({
            "id": _serialize_value(_get_attribute(feature, "id")),
            "name": _serialize_value(_get_attribute(feature, "name")),
            "code": _serialize_value(_get_attribute(feature, "code")),
            "description": _serialize_value(
                _get_attribute(feature, "description")
            ),
            "category": _serialize_value(
                _get_attribute(feature, "category")
            ),
            "data_status": _serialize_value(
                _get_attribute(feature, "data_status", "UNVERIFIED")
            ),
        })

    return serialized


# =========================================================
# 4. Room serialization
# =========================================================

def serialize_room(room: Any) -> dict | None:
    if room is None:
        return None

    return {
        "id": _serialize_value(_get_attribute(room, "id")),
        "name": _serialize_value(_get_attribute(room, "name")),
        "name_ar": _serialize_value(_get_attribute(room, "name_ar")),
        "description": _serialize_value(
            _get_attribute(room, "description")
        ),
        "description_ar": _serialize_value(
            _get_attribute(room, "description_ar")
        ),
        "comparison_description": _serialize_value(
            _get_attribute(room, "comparison_description")
        ),
        "comparison_description_ar": _serialize_value(
            _get_attribute(room, "comparison_description_ar")
        ),
        "pool_access_type": _serialize_value(
            _get_attribute(room, "pool_access_type")
        ),
        "pool_access_details": _serialize_value(
            _get_attribute(room, "pool_access_details")
        ),
        "pool_access_details_ar": _serialize_value(
            _get_attribute(room, "pool_access_details_ar")
        ),
        "indoor_amenities": _serialize_value(
            _get_attribute(room, "indoor_amenities", [])
        ),
        "outdoor_amenities": _serialize_value(
            _get_attribute(room, "outdoor_amenities", [])
        ),
        "family_features": _serialize_value(
            _get_attribute(room, "family_features", [])
        ),
        "distinguishing_features": _serialize_value(
            _get_attribute(room, "distinguishing_features", [])
        ),
        "data_source_reference": _serialize_value(
            _get_attribute(room, "data_source_reference")
        ),
        "verified_at": _serialize_value(
            _get_attribute(room, "verified_at")
        ),
        "accommodation_type": _serialize_value(
            _get_attribute(room, "accommodation_type")
        ),
        "room_category": _serialize_value(
            _get_attribute(room, "room_category")
        ),
        "bedroom_count": _serialize_value(
            _get_attribute(room, "bedroom_count")
        ),
        "max_adults": _serialize_value(
            _get_attribute(room, "max_adults")
        ),
        "max_children": _serialize_value(
            _get_attribute(room, "max_children")
        ),
        "room_size_sqm": _serialize_value(
            _get_attribute(room, "room_size_sqm")
        ),
        "bed_type": _serialize_value(
            _get_attribute(room, "bed_type")
        ),
        "view_type": _serialize_value(
            _get_attribute(room, "view_type")
        ),
        "has_balcony": _serialize_value(
            _get_attribute(room, "has_balcony")
        ),
        "has_terrace": _serialize_value(
            _get_attribute(room, "has_terrace")
        ),
        "bathroom_count": _serialize_value(
            _get_attribute(room, "bathroom_count")
        ),
        "max_occupancy": _serialize_value(
            _get_attribute(room, "max_occupancy")
        ),
        "has_living_area": _serialize_value(
            _get_attribute(room, "has_living_area")
        ),
        "has_dining_area": _serialize_value(
            _get_attribute(room, "has_dining_area")
        ),
        "has_kitchenette": _serialize_value(
            _get_attribute(room, "has_kitchenette")
        ),
        "has_private_pool": _serialize_value(
            _get_attribute(room, "has_private_pool")
        ),
        "smoking_policy": _serialize_value(
            _get_attribute(room, "smoking_policy")
        ),
        "accessibility_information": _serialize_value(
            _get_attribute(room, "accessibility_information")
        ),
        "included_services": _serialize_value(
            _get_attribute(room, "included_services", [])
        ),
        "data_status": _serialize_value(
            _get_attribute(room, "data_status", "UNVERIFIED")
        ),
    }


# =========================================================
# 5. Availability serialization
# =========================================================

def serialize_availability(availability: Any) -> Any:
    if availability is None:
        return None

    if isinstance(availability, dict):
        return _serialize_value(availability)

    fields = [
        "is_available",
        "available_rooms",
        "check_in",
        "check_out",
        "nights",
        "rooms_required",
        "requested_rooms",
        "reason",
    ]

    result = {}

    for field in fields:
        value = _get_attribute(availability, field)

        if value is not None:
            result[field] = _serialize_value(value)

    return result or _serialize_value(availability)


# =========================================================
# 6. Price and rate plan serialization
# =========================================================

def serialize_prices(prices: Any) -> list[dict]:
    if not prices:
        return []

    serialized = []

    for item in prices:
        rate_plan = _get_attribute(item, "rate_plan")
        price = _get_attribute(item, "price")

        if rate_plan is None:
            continue

        if price is None:
            price = {}

        daily_rates = _get_attribute(price, "daily_rates", [])

        serialized_daily_rates = []

        for daily_rate in daily_rates or []:
            serialized_daily_rates.append({
                "date": _serialize_value(
                    _get_attribute(daily_rate, "rate_date")
                ),
                "price": _serialize_value(
                    _get_attribute(daily_rate, "price")
                ),
                "currency_code": _serialize_value(
                    _get_attribute(daily_rate, "currency_code")
                ),
            })

        serialized.append({
            "rate_plan": {
                "id": _serialize_value(
                    _get_attribute(rate_plan, "id")
                ),
                "name": _serialize_value(
                    _get_attribute(rate_plan, "name")
                ),
                "code": _serialize_value(
                    _get_attribute(rate_plan, "code")
                ),
                "description": _serialize_value(
                    _get_attribute(rate_plan, "description")
                ),
                "meal_plan": _serialize_value(
                    _get_attribute(rate_plan, "meal_plan")
                ),
                "cancellation_policy": _serialize_value(
                    _get_attribute(rate_plan, "cancellation_policy")
                ),
                "free_cancellation_before_hours": _serialize_value(
                    _get_attribute(
                        rate_plan,
                        "free_cancellation_before_hours",
                    )
                ),
                "cancellation_fee_type": _serialize_value(
                    _get_attribute(rate_plan, "cancellation_fee_type")
                ),
                "cancellation_fee_percentage": _serialize_value(
                    _get_attribute(
                        rate_plan,
                        "cancellation_fee_percentage",
                    )
                ),
                "cancellation_fee_amount": _serialize_value(
                    _get_attribute(
                        rate_plan,
                        "cancellation_fee_amount",
                    )
                ),
                "no_show_fee_percentage": _serialize_value(
                    _get_attribute(
                        rate_plan,
                        "no_show_fee_percentage",
                    )
                ),
                "requires_prepayment": _serialize_value(
                    _get_attribute(rate_plan, "requires_prepayment")
                ),
                "minimum_stay_nights": _serialize_value(
                    _get_attribute(rate_plan, "minimum_stay_nights")
                ),
                "maximum_occupancy": _serialize_value(
                    _get_attribute(rate_plan, "maximum_occupancy")
                ),
                "included_services": _serialize_value(
                    _get_attribute(rate_plan, "included_services", [])
                ),
                "conditions": _serialize_value(
                    _get_attribute(rate_plan, "conditions", {})
                ),
                "modification_policy": _serialize_value(
                    _get_attribute(rate_plan, "modification_policy")
                ),
                "data_status": _serialize_value(
                    _get_attribute(rate_plan, "data_status", "UNVERIFIED")
                ),
            },
            "price": {
                "nights": _serialize_value(
                    _get_attribute(price, "nights")
                ),
                "currency_code": _serialize_value(
                    _get_attribute(price, "currency_code")
                ),
                "total_price": _serialize_value(
                    _get_attribute(price, "total_price")
                ),
                "data_status": _serialize_value(
                    _get_attribute(
                        price,
                        "data_status",
                        _get_attribute(rate_plan, "data_status", "UNVERIFIED"),
                    )
                ),
                "daily_rates": serialized_daily_rates,
            },
        })

    return serialized


# =========================================================
# 7. Complete room search result serialization
# =========================================================

def serialize_room_search_result(item: Any) -> dict:
    room = _get_attribute(item, "room_type")
    hotel = _get_attribute(item, "hotel")
    city = _get_attribute(item, "city")
    brand = _get_attribute(item, "brand")

    features = _get_attribute(item, "features", [])
    availability = _get_attribute(item, "availability")
    prices = _get_attribute(item, "prices", [])

    result = {
        "hotel": serialize_hotel(hotel),
        "room": serialize_room(room),
        "city": _serialize_value(
            _get_attribute(city, "name", city)
        ),
        "brand": _serialize_value(
            _get_attribute(brand, "name", brand)
        ),
        "features": serialize_features(features),
        "availability": serialize_availability(availability),
        "prices": serialize_prices(prices),
    }

    return result


# =========================================================
# 8. Hotel facilities serialization
# =========================================================

def serialize_hotel_facilities(facilities: Any) -> list[dict]:
    if not facilities:
        return []

    serialized = []

    for item in facilities:
        if isinstance(item, dict):
            # Supports the flat dictionary returned by
            # get_hotel_facilities_by_name().
            facility = item.get("facility")

            if isinstance(facility, dict):
                name = facility.get("name")
                code = facility.get("code")
                description = (
                    item.get("description")
                    or facility.get("description")
                )
            else:
                name = item.get("name")
                code = item.get("code")
                description = item.get("description")

            is_available = item.get("is_available")

        else:
            # Supports SQLAlchemy HotelPropertyFacility objects.
            facility = _get_attribute(item, "facility")

            if facility is None:
                continue

            name = _get_attribute(facility, "name")
            code = _get_attribute(facility, "code")
            description = (
                _get_attribute(item, "description")
                or _get_attribute(facility, "description")
            )
            is_available = _get_attribute(item, "is_available")

        if name is None:
            continue

        serialized.append({
            "name": _serialize_value(name),
            "code": _serialize_value(code),
            "description": _serialize_value(description),
            "is_available": _serialize_value(is_available),
            "category": _serialize_value(
                _get_attribute(item, "category")
            ),
            "location": _serialize_value(
                _get_attribute(item, "location")
            ),
            "operating_hours": _serialize_value(
                _get_attribute(item, "operating_hours")
            ),
            "reservation_required": _serialize_value(
                _get_attribute(item, "reservation_required")
            ),
            "additional_charge": _serialize_value(
                _get_attribute(item, "additional_charge")
            ),
            "attributes": _serialize_value(
                _get_attribute(item, "attributes")
            ),
            "data_status": _serialize_value(
                _get_attribute(item, "data_status", "UNVERIFIED")
            ),
        })

    return serialized


# =========================================================
# 9. Main context builder
# =========================================================

def build_llm_context(
    *,
    customer_message: str,
    conversation_history: Any = None,
    booking_context: Any = None,
    hotel: Any = None,
    room_results: Any = None,
    hotel_facilities: Any = None,
    additional_data: Any = None,
) -> str:
    """
    Build a JSON string containing the factual context
    required by the customer response language model.

    The returned string can be passed directly to
    generate_customer_response(context=...).
    """

    serialized_history = []

    for item in conversation_history or []:
        if isinstance(item, dict):
            sender = item.get("sender_type")
            content = item.get("content")
        else:
            sender = _get_attribute(item, "sender_type")
            content = _get_attribute(item, "content")

        serialized_history.append({
            "sender_type": _serialize_value(sender),
            "content": _serialize_value(content),
        })

    serialized_rooms = [
        serialize_room_search_result(item)
        for item in (room_results or [])
    ]

    context = {
        "customer_message": customer_message,
        "conversation_history": serialized_history,
        "booking_context": _serialize_value(
            booking_context or {}
        ),
        "hotel": serialize_hotel(hotel),
        "room_results": serialized_rooms,
        "hotel_facilities": serialize_hotel_facilities(
            hotel_facilities
        ),
        "additional_data": _serialize_value(
            additional_data or {}
        ),
    }

    return json.dumps(
        context,
        ensure_ascii=False,
        indent=2,
    )


# =========================================================
# 10. Customer context helpers
# =========================================================

def _customer_hotel_identity(hotel: Any) -> dict | None:
    if hotel is None:
        return None

    if isinstance(hotel, dict):
        identity = {
            key: _serialize_value(hotel.get(key))
            for key in (
                "id",
                "city_id",
                "name",
                "brand",
                "city",
                "data_status",
                "profile_data_status",
            )
            if hotel.get(key) is not None
        }
        return identity or None

    raw = serialize_hotel(hotel) or {}

    identity = {
        key: raw.get(key)
        for key in (
            "id",
            "city_id",
            "name",
            "brand",
            "city",
            "data_status",
            "profile_data_status",
        )
        if raw.get(key) is not None
    }

    # city_id may live on the ORM object even when serialize_hotel omits it.
    if identity.get("city_id") is None:
        city_id = _get_attribute(hotel, "city_id")

        if city_id is None:
            city_obj = _get_attribute(hotel, "city")

            if city_obj is not None and not isinstance(city_obj, str):
                city_id = _get_attribute(city_obj, "id")

        if city_id is not None:
            identity["city_id"] = _serialize_value(city_id)

    return identity or None


def _customer_room_record(item: Any) -> dict | None:
    room = (
        _get_attribute(item, "room_type")
        or _get_attribute(item, "room")
    )

    if room is None:
        return None

    description = _get_attribute(room, "description")

    internal_quality_note = (
        isinstance(description, str)
        and "demo data" in description.casefold()
    )

    room_features = serialize_features(
        _get_attribute(item, "features", [])
    )

    details = {}

    for field in (
        "accommodation_type",
        "room_category",
        "bedroom_count",
        "max_adults",
        "max_children",
        "room_size_sqm",
        "bed_type",
        "view_type",
        "has_balcony",
        "has_terrace",
        "bathroom_count",
        "max_occupancy",
        "has_living_area",
        "has_dining_area",
        "has_kitchenette",
        "has_private_pool",
        "smoking_policy",
        "accessibility_information",
        "included_services",
        "pool_access_type",
        "pool_access_details",
        "pool_access_details_ar",
        "description_ar",
        "indoor_amenities",
        "outdoor_amenities",
        "family_features",
        "distinguishing_features",
        "comparison_description",
        "comparison_description_ar",
        "unit_count",
    ):
        value = _get_attribute(room, field)

        if value is not None:
            details[field] = _serialize_value(value)

    # An internal quality marker invalidates that description,
    # not unrelated structured columns or independently linked features.
    if description and not internal_quality_note:
        details["description"] = _serialize_value(description)

    all_detail_fields = (
        "accommodation_type",
        "room_category",
        "bedroom_count",
        "max_adults",
        "max_children",
        "room_size_sqm",
        "bed_type",
        "view_type",
        "has_balcony",
        "has_terrace",
        "description",
        "description_ar",
    )

    unconfirmed_details = [
        field
        for field in all_detail_fields
        if field not in details
    ]

    availability = serialize_availability(
        _get_attribute(item, "availability")
    )

    prices = serialize_prices(
        _get_attribute(item, "prices", [])
    )

    return {
        "name": _serialize_value(
            _get_attribute(room, "name")
        ),
        "name_ar": _serialize_value(
            _get_attribute(room, "name_ar")
        ),
        "property": _serialize_value(
            _get_attribute(
                _get_attribute(item, "hotel"),
                "name",
            )
        ),
        "data_status": _serialize_value(
            _get_attribute(room, "data_status", "UNVERIFIED")
        ),
        "verified_features": room_features,
        "features_status": (
            "confirmed" if room_features else "unknown"
        ),
        "verified_details": details,
        "unconfirmed_details": unconfirmed_details,
        "details_status": (
            "from_database"
            if details or room_features
            else "unknown"
        ),
        "availability": {
            "status": (
                "confirmed"
                if isinstance(availability, dict)
                and availability.get("is_available") is not None
                else "unknown"
            ),
            "result": availability,
        },
        "pricing": {
            "status": "confirmed" if prices else "unknown",
            "results": prices,
        },
    }


# =========================================================
# 11. RAG evidence serialization and validation
# =========================================================

def _serialize_rag_supporting_evidence(
    items: Any,
    hotel: Any = None,
) -> list[dict]:
    """
    Prepare validated, hotel-scoped RAG passages for the response model.

    A passage must have:
    - Non-empty descriptive text.
    - A valid source_type.
    - A valid source_id.

    Passages belonging to another confirmed hotel or city are rejected.

    RAG is restricted to descriptive and knowledge claims.
    Structured commercial facts must come from the database.
    """

    if not items:
        return []

    scope_hotel_id = _get_attribute(hotel, "id")
    scope_city_id = _get_attribute(hotel, "city_id")

    if scope_city_id is None:
        city_obj = _get_attribute(hotel, "city")

        if city_obj is not None and not isinstance(city_obj, str):
            scope_city_id = _get_attribute(city_obj, "id")

    serialized: list[dict] = []

    for item in items:
        if not isinstance(item, dict):
            continue

        text = item.get("text")
        source_type = item.get("source_type")
        source_id = item.get("source_id")

        # Reject passages without usable text.
        if not isinstance(text, str) or not text.strip():
            continue

        # Reject passages without provenance.
        if not isinstance(source_type, str) or not source_type.strip():
            continue

        if source_id is None or not str(source_id).strip():
            continue

        item_hotel_id = item.get("hotel_id")

        # Reject evidence belonging to another hotel.
        if (
            scope_hotel_id is not None
            and item_hotel_id is not None
            and str(item_hotel_id) != str(scope_hotel_id)
        ):
            continue

        item_city_id = item.get("city_id")

        # Reject evidence belonging to another city.
        if (
            scope_city_id is not None
            and item_city_id is not None
            and str(item_city_id) != str(scope_city_id)
        ):
            continue

        # Normalize source references.
        source_refs = []

        for ref in item.get("source_refs") or []:
            if not isinstance(ref, dict):
                continue

            ref_type = ref.get("source_type")
            ref_id = ref.get("source_id")

            if (
                isinstance(ref_type, str)
                and ref_type.strip()
                and ref_id is not None
                and str(ref_id).strip()
            ):
                source_refs.append({
                    "source_type": ref_type.strip(),
                    "source_id": str(ref_id).strip(),
                })

        serialized.append({
            "text": text.strip()[:2000],
            "hotel_id": _serialize_value(item_hotel_id),
            "hotel_name": _serialize_value(item.get("hotel_name")),
            "city_id": _serialize_value(item_city_id),
            "city_en": _serialize_value(item.get("city_en")),
            "source_type": source_type.strip(),
            "source_id": str(source_id).strip(),
            "source_refs": source_refs,
            "kind": _serialize_value(item.get("kind")),
            "score": _serialize_value(item.get("score")),
        })

    return serialized


# =========================================================
# 12. Customer response context builder
# =========================================================

def build_customer_response_context(
    *,
    customer_message: str,
    conversation_history: Any = None,
    booking_context: Any = None,
    hotel: Any = None,
    room_results: Any = None,
    hotel_facilities: Any = None,
    additional_data: Any = None,
) -> str:
    """
    Serialize concise dialogue context and customer-safe DB facts.

    RAG evidence is exposed separately through
    retrieved_knowledge_evidence, while the existing
    rag_supporting_evidence field is retained for compatibility.
    """

    dialogue = []

    for item in conversation_history or []:
        sender = _get_attribute(item, "sender_type", "UNKNOWN")
        content = _get_attribute(item, "content", "")

        # Keep BOTH sides for resolving references such as
        # "the second one" and "why?".
        # Assistant text is dialogue only;
        # verified_database_facts remains the source of facts.
        if sender == "CUSTOMER" and content:
            dialogue.append({
                "role": "customer",
                "message": str(content)[-400:],
            })

        elif sender == "ASSISTANT" and content:
            dialogue.append({
                "role": "assistant",
                "message": str(content)[:500],
            })

    room_records = [
        result
        for result in (
            _customer_room_record(item)
            for item in (room_results or [])
        )
        if result is not None
    ]

    facilities = serialize_hotel_facilities(hotel_facilities)
    extra = additional_data or {}

    if _get_attribute(extra, "catalog_only"):
        room_records = [
            {
                key: item.get(key)
                for key in ("property", "name", "data_status")
                if item.get(key) is not None
            }
            for item in room_records
        ]

    hotel_catalog = (
        _get_attribute(extra, "registered_hotels")
        or _get_attribute(extra, "registered_branches")
        or _get_attribute(extra, "matching_branches")
        or []
    )

    policy_records = (
        _get_attribute(extra, "hotel_policies")
        or _get_attribute(extra, "policies")
        or []
    )

    promotion_records = _get_attribute(extra, "promotions") or []
    transport_airports = _get_attribute(extra, "airports") or []

    from app.services.hotel_operations_service import (
        has_displayable_transfer_options,
    )

    transport_available = has_displayable_transfer_options(
        transport_airports
    )

    room_feature_query = _get_attribute(extra, "room_feature_query")

    rag_supporting_evidence = _serialize_rag_supporting_evidence(
        _get_attribute(extra, "rag_evidence"),
        hotel,
    )

    stay_preferences = {}

    for field in (
        "check_in",
        "check_out",
        "adults",
        "children",
        "rooms",
    ):
        value = _get_attribute(booking_context, field)

        if value is not None:
            stay_preferences[field] = _serialize_value(value)

    def fact_status(data: Any) -> str:
        return "confirmed" if data else "unknown"

    serialized_hotel = serialize_hotel(hotel) or {}

    context = {
        "task": (
            _get_attribute(extra, "answer_type")
            or _get_attribute(extra, "search_type")
            or "hotel_information"
        ),
        "current_customer_message": customer_message,
        "language": (
            "Arabic"
            if re.search(r"[\u0600-\u06ff]", customer_message)
            else "English"
        ),
        "relevant_conversation_history": dialogue[-15:],
        "confirmed_hotel": _customer_hotel_identity(hotel),

        # Independent RAG evidence contract.
        "retrieved_knowledge_evidence": {
            "status": (
                "available"
                if rag_supporting_evidence
                else "not_retrieved"
            ),
            "items": rag_supporting_evidence,
        },

        "stay_preferences": stay_preferences,
        "sample_data_present": _contains_sample_data({
            "hotel": serialized_hotel,
            "rooms": room_records,
            "facilities": facilities,
            "additional": extra,
        }),

        "verified_database_facts": {
            "hotel_profile": serialized_hotel or {
                "status": "unknown"
            },

            "hotel_contact": {
                "official_website": serialized_hotel.get(
                    "official_website_url"
                ),
                "phone": serialized_hotel.get("phone"),
                "email": serialized_hotel.get("email"),
                "sample_contacts": (
                    _get_attribute(hotel, "sample_contacts")
                    or [
                        {
                            "type": _get_attribute(
                                contact,
                                "contact_type",
                            ),
                            "value": _get_attribute(
                                contact,
                                "contact_value",
                            ),
                            "data_status": _get_attribute(
                                contact,
                                "data_status",
                                "UNVERIFIED",
                            ),
                        }
                        for contact in (
                            _get_attribute(hotel, "contacts", []) or []
                        )
                        if _get_attribute(
                            contact,
                            "data_status",
                        ) == "SAMPLE"
                    ]
                ),
                "google_maps_url": serialized_hotel.get(
                    "google_maps_url"
                ),
                "data_status": serialized_hotel.get(
                    "data_status",
                    "UNVERIFIED",
                ),
            },

            "hotel_catalog": {
                "status": (
                    "confirmed" if hotel_catalog else "unknown"
                ),
                "items": [
                    {
                        key: hotel_item.get(key)
                        for key in ("name", "city")
                        if hotel_item.get(key)
                    }
                    for hotel_item in hotel_catalog
                    if isinstance(hotel_item, dict)
                ],
            },

            "room_catalog": {
                "status": fact_status(room_records),
                "specifications_status": (
                    "unknown"
                    if room_records
                    and all(
                        item.get("details_status") == "unknown"
                        for item in room_records
                    )
                    else "confirmed"
                ),
                "items": room_records,
            },

            "room_feature_query": (
                _serialize_value(room_feature_query)
                if room_feature_query
                else {"status": "unknown"}
            ),

            # Retained for compatibility with existing consumers.
            "rag_supporting_evidence": {
                "status": (
                    "confirmed"
                    if rag_supporting_evidence
                    else "unknown"
                ),
                "usage": "descriptive_and_knowledge_only",
                "items": rag_supporting_evidence,
            },

            "hotel_facilities": {
                "status": fact_status(facilities),
                "items": facilities,
            },

            "hotel_dining": {
                "status": fact_status(
                    (_get_attribute(extra, "restaurants") or [])
                    + (_get_attribute(extra, "meal_plans") or [])
                ),
                "restaurants": _serialize_value(
                    _get_attribute(extra, "restaurants") or []
                ),
                "meal_plans": _serialize_value(
                    _get_attribute(extra, "meal_plans") or []
                ),
                "items": _serialize_value(
                    _get_attribute(extra, "restaurants") or []
                ),
            },

            "hotel_transport": {
                "status": (
                    "confirmed" if transport_available else "unknown"
                ),
                "airports": _serialize_value(transport_airports),
            },

            "room_inventory": {
                "status": fact_status(
                    _get_attribute(extra, "room_inventory") or {}
                ),
                "details": _serialize_value(
                    _get_attribute(extra, "room_inventory") or {}
                ),
            },

            "hotel_faqs": {
                "status": fact_status(
                    _get_attribute(extra, "faqs") or []
                ),
                "items": _serialize_value(
                    _get_attribute(extra, "faqs") or []
                ),
            },

            "pricing": {
                "status": (
                    "confirmed"
                    if any(
                        (room.get("pricing") or {}).get("results")
                        for room in room_records
                    )
                    else "unknown"
                )
            },

            "availability": {
                "status": (
                    "confirmed"
                    if any(
                        (room.get("availability") or {}).get("status")
                        == "confirmed"
                        for room in room_records
                    )
                    else "unknown"
                )
            },

            "promotions": {
                "status": (
                    "confirmed"
                    if _get_attribute(extra, "promotions_checked")
                    else fact_status(promotion_records)
                ),
                "items": _serialize_value(promotion_records),
            },

            "hotel_policies": {
                "status": fact_status(policy_records),
                "items": _serialize_value(policy_records),
            },
        },

        "backend_result_metadata": {
            key: _serialize_value(_get_attribute(extra, key))
            for key in (
                "requested_facility",
                "facility_information_found",
                "requested_information",
                "missing_fields",
                "invalid_dates",
                "invalid_guest_counts",
                "registered_room_count",
                "matching_branches",
                "customer_must_select_branch",
                "search_type",
                "nights",
                "rooms_requested",
                "currency",
                "availability_summary",
                "reservation_created",
                "reservation_confirmed",
                "response_type",
            )
            if _get_attribute(extra, key) is not None
        },
    }

    return json.dumps(
        context,
        ensure_ascii=False,
        separators=(",", ":"),
    )


# =========================================================
# 13. Sample data detection
# =========================================================

def _contains_sample_data(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            (
                key == "data_status"
                and str(item).upper() == "SAMPLE"
            )
            or _contains_sample_data(item)
            for key, item in value.items()
        )

    if isinstance(value, (list, tuple)):
        return any(
            _contains_sample_data(item)
            for item in value
        )

    return False
