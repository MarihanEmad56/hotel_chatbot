
import asyncio

from app.services.chat_guard_service import (
    classify_customer_message,
)


TEST_MESSAGES = [
    "رقم تليفون فندق ريكسوس المنتزه إيه؟",
    "ما هو البريد الإلكتروني للفندق؟",
    "ممكن تبعتلي موقع الفندق على الخريطة؟",
    "فين عنوان الفندق؟",
    "What is the hotel phone number?",
    "What is the hotel email address?",
    "Where is the hotel located?",
    "اكتب إعلان عن الفندق",
]


async def main():
    for message in TEST_MESSAGES:
        result = await classify_customer_message(message)

        print(f"\nMessage: {message}")
        print(f"Intent: {result['intent']}")
        print(f"Category: {result['category']}")
        print(f"Language: {result['language']}")
        print("-" * 50)


if __name__ == "__main__":
    asyncio.run(main())
