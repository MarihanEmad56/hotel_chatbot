import uuid

import pytest

from app.database.session import SessionLocal
from app.database.models import Conversation
from app.services.booking_context_service import (
    get_booking_context, update_booking_context, clear_booking_context,
)


def test_conversation_context_keeps_hotel_and_room_without_booking_fields():
    db = SessionLocal()
    conversation = Conversation(conversation_id=str(uuid.uuid4()), status="ACTIVE", booking_context={})
    try:
        db.add(conversation); db.commit(); db.refresh(conversation)
        conversation_id = conversation.conversation_id
        saved = update_booking_context(db, conversation_id, {
            "current_hotel_id": 1, "last_room_type_ids": [1, 2], "current_topic": "room_comparison",
        })
        assert saved == {"current_hotel_id": 1, "last_room_type_ids": [1, 2], "current_topic": "room_comparison"}
        assert get_booking_context(db, conversation_id) == saved
        with pytest.raises(ValueError):
            update_booking_context(db, conversation_id, {"check_in": "2027-01-10"})
        assert update_booking_context(db, conversation_id, {"current_room_type_id": 1})["current_hotel_id"] == 1
        assert clear_booking_context(db, conversation_id) == {}
    finally:
        db.delete(conversation); db.commit(); db.close()
