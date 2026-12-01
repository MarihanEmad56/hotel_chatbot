
from typing import Any

from sqlalchemy.orm import Session

from app.database.models import Conversation


BOOKING_CONTEXT_FIELDS = {
    "current_hotel_id",
    "current_city_id",
    "last_room_type_ids",
    "last_hotel_ids",
    "room_search_criteria",
    "current_room_type_id",
    "current_service_code",
    "current_topic",
    "requested_language",
    "pending_intent",
    "pending_message",
    "pending_brand_name",
}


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
