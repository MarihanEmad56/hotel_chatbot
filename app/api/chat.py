import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.chat import ChatRequest, ChatResponse

from app.services.chat_service import process_customer_message
from app.services.conversation_service import get_conversation_by_id
from app.services.conversation_service import get_active_conversation
from app.services.chat_message_service import get_conversation_messages


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/chat",
    tags=["Chat"],
)


@router.post("/", response_model=ChatResponse)
def send_message(
    request: ChatRequest,
    db: Session = Depends(get_db),
):
    try:
        if request.conversation_id and get_active_conversation(
            db=db,
            conversation_id=request.conversation_id,
        ) is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")

        result = asyncio.run(process_customer_message(
            db=db,
            message=request.message,
            conversation_id=request.conversation_id,
        ))

        return ChatResponse(
            conversation_id=result["conversation"].conversation_id,
            reply=result["reply"],
        )

    except HTTPException:
        raise
    except ValueError as error:
        if "Conversation not found" in str(error):
            raise HTTPException(status_code=404, detail="Conversation not found.")
        logger.exception("Chat request validation/value error")
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )
    except Exception:
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=503,
            detail="The concierge is temporarily unavailable. Please try again shortly.",
        )


@router.get("/{conversation_id}/messages")
def get_chat_history(
    conversation_id: str,
    db: Session = Depends(get_db),
):
    conversation = get_conversation_by_id(
        db=db,
        conversation_id=conversation_id,
    )

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found.",
        )

    messages = get_conversation_messages(
        db=db,
        conversation_id=conversation.id,
    )

    return {
        "conversation_id": conversation.conversation_id,
        "status": conversation.status,
        "total_messages": len(messages),
        "messages": [
            {
                "id": message.id,
                "sender_type": message.sender_type,
                "content": message.content,
                "created_at": message.created_at,
            }
            for message in messages
        ],
    }
