
import asyncio

from app.services.chat_guard_service import classify_customer_message


async def main():
    context = [
        {
            "sender_type": "CUSTOMER",
            "content": "ما رقم تليفون فندق Rixos Montaza Alexandria؟",
        },
        {
            "sender_type": "ASSISTANT",
            "content": "رقم الهاتف هو ...",
        },
        {
            "sender_type": "CUSTOMER",
            "content": "أنا عايز أعرف معلومات عن الفندق التاني",
        },
        {
            "sender_type": "ASSISTANT",
            "content": "تقصد أنهي فندق تاني؟",
        },
    ]

    tests = [
        "هل عنده مطعم؟",
        "طيب وأسعاره كام؟",
        "أقصد Rixos Sharm El Sheikh",
    ]

    for message in tests:
        result = await classify_customer_message(
            message=message,
            conversation_context=context,
        )

        print("\nMessage:", message)
        print("Classification:", result)


if __name__ == "__main__":
    asyncio.run(main())


async def test_classifier_falls_back_with_conversation_context(monkeypatch):
    async def unavailable(**kwargs):
        raise ConnectionError("model unavailable")

    monkeypatch.setattr("app.services.chat_guard_service.generate_response", unavailable)
    result = await classify_customer_message(
        "What room types are available there?",
        [{"sender_type": "CUSTOMER", "content": "Tell me about Rixos Montaza Alexandria"}],
    )

    assert result["intent"] == "HOTEL_ROOM_INQUIRY"
    assert result["category"] == "HOTEL"
    assert result["hotel_reference"] == "CURRENT"


async def test_classifier_fallback_does_not_misclassify_unrelated_request(monkeypatch):
    async def unavailable(**kwargs):
        raise ConnectionError("model unavailable")

    monkeypatch.setattr("app.services.chat_guard_service.generate_response", unavailable)
    result = await classify_customer_message("Write me a poem about the moon")

    assert result["category"] == "OUT_OF_SCOPE"


async def test_classifier_fallback_detects_arabic_room_follow_up(monkeypatch):
    async def unavailable(**kwargs):
        raise ConnectionError("model unavailable")

    monkeypatch.setattr("app.services.chat_guard_service.generate_response", unavailable)
    result = await classify_customer_message(
        "ما أنواع الغرف المتاحة هناك؟",
        [{"sender_type": "CUSTOMER", "content": "أخبرني عن Rixos Montaza Alexandria"}],
    )

    assert result["language"] == "Arabic"
    assert result["intent"] == "HOTEL_ROOM_INQUIRY"
    assert result["hotel_reference"] == "CURRENT"
