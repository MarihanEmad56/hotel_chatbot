
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=4000,
        description="The message sent by the customer.",
    )
    conversation_id: str | None = Field(
        default=None,
        description="The conversation identifier, if available.",
    )


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str = Field(
        description="The chatbot response.",
    )
