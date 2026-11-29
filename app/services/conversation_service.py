
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Conversation


def create_conversation(db: Session) -> Conversation:
    conversation = Conversation(
        conversation_id=str(uuid4()),
        status="ACTIVE",
    )

    db.add(conversation)
    db.commit()
    db.refresh(conversation)

    return conversation


def get_conversation_by_id(
    db: Session,
    conversation_id: str,
) -> Conversation | None:
    statement = (
        select(Conversation)
        .where(
            Conversation.conversation_id == conversation_id,
        )
    )

    return db.scalars(statement).first()


def get_active_conversation(
    db: Session,
    conversation_id: str,
) -> Conversation | None:
    statement = (
        select(Conversation)
        .where(
            Conversation.conversation_id == conversation_id,
            Conversation.status == "ACTIVE",
        )
    )

    return db.scalars(statement).first()
