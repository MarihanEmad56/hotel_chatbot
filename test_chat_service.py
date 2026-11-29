
import asyncio

from app.database.session import SessionLocal
from app.services.chat_service import process_customer_message


async def main():
    db = SessionLocal()
    conversation_id = None

    tests = [
        "عايز أعرف معلومات عن فندق Rixos Montaza Alexandria",
        "عايز أعرف معلومات عن الفندق التاني",
        "أقصد Rixos Sharm El Sheikh",
        "هل عنده مطعم؟",
        "طيب وأسعاره كام؟",
    ]

    try:
        for message in tests:
            print("\n" + "=" * 70)
            print("CUSTOMER:", message)

            result = await process_customer_message(
                db=db,
                message=message,
                conversation_id=conversation_id,
            )

            conversation = result["conversation"]
            conversation_id = conversation.conversation_id

            print("ASSISTANT:", result["reply"])
            print("CONVERSATION ID:", conversation_id)

    finally:
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
