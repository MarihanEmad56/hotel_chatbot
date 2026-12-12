
from typing import Any

from sqlalchemy.orm import Session

from app.database.models import Conversation


BOOKING_CONTEXT_FIELDS = {
    "current_hotel_id",
    "current_city_id",
    "last_room_type_ids",
    "last_hotel_ids",
    "current_room_type_id",
    "current_service_code",
    "current_meal_type",
    "current_restaurant_name",
    "current_airport_code",
    "current_vehicle_type",
    "current_feature_query",
    "comparison_hotel_ids",
    "previous_hotel_id",
    "current_topic",
    "requested_language",
    "last_sources",
    "last_filters",
    "pending_intent",
    "pending_message",
    "pending_brand_name",
    "room_requirements",
    "recommendation_preferences",
}


RECOMMENDATION_PREFERENCE_FIELDS = {
    "family",
    "couple",
    "pool",
    "sea",
    "budget",
    "luxury",
    "size",
    "guests",
    "unsupported",
    "criterion",
    "facilities",
}


RECOMMENDATION_CRITERIA = {
    "BEST_OVERALL",
    "BEST_SEA_VIEW",
    "BEST_GARDEN_VIEW",
    "BEST_FACILITIES",
    "LOWEST_PRICE",
    "HIGHEST_PRICE",
    "BEST_ROOM_SIZE",
    "BEST_FAMILY",
    "VIEW_UNSPECIFIED",
}


def _validate_recommendation_preferences(value: Any) -> None:
    if not isinstance(value, dict):
        raise TypeError("recommendation_preferences must be a dictionary.")

    unknown = set(value) - RECOMMENDATION_PREFERENCE_FIELDS
    if unknown:
        raise ValueError(
            f"Unsupported recommendation preference fields: {sorted(unknown)}"
        )

    for field in RECOMMENDATION_PREFERENCE_FIELDS - {
        "guests",
        "unsupported",
        "criterion",
    }:
        if field in value and not isinstance(value[field], bool):
            raise TypeError(
                f"recommendation_preferences.{field} must be a boolean."
            )

    guests = value.get("guests")
    if guests is not None and (
        isinstance(guests, bool)
        or not isinstance(guests, int)
        or guests < 0
    ):
        raise TypeError(
            "recommendation_preferences.guests must be a non-negative integer or None."
        )

    unsupported = value.get("unsupported")
    if unsupported is not None and (
        not isinstance(unsupported, list)
        or any(not isinstance(item, str) for item in unsupported)
    ):
        raise TypeError(
            "recommendation_preferences.unsupported must be a list of strings."
        )

    criterion = value.get("criterion")
    if criterion is not None and criterion not in RECOMMENDATION_CRITERIA:
        raise ValueError(
            "recommendation_preferences.criterion is not supported."
        )


def get_booking_context(
    db: Session,
    conversation_id: str,
) -> dict[str, Any]:
    """Return the saved hotel, room, and topic context for a conversation."""

    conversation = (
        db.query(Conversation)
        .filter(
            Conversation.conversation_id == conversation_id,
            Conversation.status == "ACTIVE",
        )
        .first()
    )

    if conversation is None:
        return {}

    return dict(conversation.booking_context or {})


def update_booking_context(
    db: Session,
    conversation_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Update supplied hotel and room context, preserving prior selections."""

    if not isinstance(updates, dict):
        raise TypeError("updates must be a dictionary.")

    invalid_fields = set(updates) - BOOKING_CONTEXT_FIELDS

    if invalid_fields:
        raise ValueError(
            f"Unsupported booking context fields: {sorted(invalid_fields)}"
        )

    if "recommendation_preferences" in updates:
        _validate_recommendation_preferences(
            updates["recommendation_preferences"]
        )

    conversation = (
        db.query(Conversation)
        .filter(
            Conversation.conversation_id == conversation_id,
            Conversation.status == "ACTIVE",
        )
        .with_for_update()
        .first()
    )

    if conversation is None:
        raise ValueError("Active conversation was not found.")

    current_context = dict(conversation.booking_context or {})

    for field, value in updates.items():
        current_context[field] = value

    conversation.booking_context = current_context

    db.commit()
    db.refresh(conversation)

    return dict(conversation.booking_context)


def clear_booking_context(
    db: Session,
    conversation_id: str,
) -> dict[str, Any]:
    """
    Clear all saved booking/search criteria for an active conversation.
    """

    conversation = (
        db.query(Conversation)
        .filter(
            Conversation.conversation_id == conversation_id,
            Conversation.status == "ACTIVE",
        )
        .with_for_update()
        .first()
    )

    if conversation is None:
        raise ValueError("Active conversation was not found.")

    conversation.booking_context = {}

    db.commit()
    db.refresh(conversation)

    return dict(conversation.booking_context)
