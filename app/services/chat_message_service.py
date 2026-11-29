
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import ChatMessage, Conversation


def save_message(
    db: Session,
    conversation: Conversation,
    sender_type: str,
    content: str,
) -> ChatMessage:
    if sender_type not in {"CUSTOMER", "ASSISTANT"}:
        raise ValueError(
            "sender_type must be CUSTOMER or ASSISTANT."
        )

    if not content or not content.strip():
        raise ValueError("Message content cannot be empty.")

    message = ChatMessage(
        conversation_id=conversation.id,
        sender_type=sender_type,
        content=content.strip(),
    )

    db.add(message)

    conversation.updated_at = func.now()

    db.commit()
    db.refresh(message)

    return message


def get_conversation_messages(
    db: Session,
    conversation_id: int,
) -> list[ChatMessage]:
    statement = (
        select(ChatMessage)
        .where(
            ChatMessage.conversation_id == conversation_id,
        )
        .order_by(
            ChatMessage.created_at,
            ChatMessage.id,
        )
    )

    return db.scalars(statement).all()
