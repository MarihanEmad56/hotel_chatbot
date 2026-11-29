
import asyncio

from app.database.session import SessionLocal
from app.services.chat_service import process_customer_message


SCENARIOS = [
    {
        "name": "اختبار اختيار الفرع عند ذكر اسم Rixos فقط",
        "messages": [
            "عايز أعرف معلومات عن فندق ريكسوس",
        ],
    },
    {
        "name": "اختبار اختيار فرع شرم الشيخ باللغة العربية",
        "messages": [
            "عايز أعرف معلومات عن ريكسوس شرم الشيخ",
            "هل عنده مطعم؟",
            "طيب وأسعاره كام؟",
        ],
    },
    {
        "name": "اختبار كتابة منتزة",
        "messages": [
            "عايز أعرف معلومات عن ريكسوس منتزة",
            "هل عنده مطعم؟",
        ],
    },
    {
        "name": "اختبار كتابة المنتزه",
        "messages": [
            "عايز أعرف معلومات عن ريكسوس المنتزه",
        ],
    },
    {
        "name": "اختبار اسم الفرع باللغة الإنجليزية",
        "messages": [
            "Tell me about Rixos Sharm El Sheikh",
            "Does it have a restaurant?",
        ],
    },
    {
        "name": "اختبار تغيير الفرع أثناء المحادثة",
        "messages": [
            "عايز أعرف معلومات عن ريكسوس شرم الشيخ",
            "هل عنده مطعم؟",
            "أقصد ريكسوس منتزة",
            "هل عنده مطعم؟",
        ],
    },
]


async def run_scenario(db, scenario):
    conversation_id = None

    print("\n" + "=" * 80)
    print("SCENARIO:", scenario["name"])
    print("=" * 80)

    for message in scenario["messages"]:
        print("\nCUSTOMER:", message)

        result = await process_customer_message(
            db=db,
            message=message,
            conversation_id=conversation_id,
        )

        conversation = result["conversation"]
        conversation_id = conversation.conversation_id

        print("ASSISTANT:", result["reply"])
        print("CONVERSATION ID:", conversation_id)


async def main():
    db = SessionLocal()

    try:
        for scenario in SCENARIOS:
            try:
                await run_scenario(db, scenario)
            except Exception as error:
                print("\nSCENARIO ERROR:", scenario["name"])
                print(type(error).__name__ + ":", str(error))

    finally:
        db.close()

    print("\n" + "=" * 80)
    print("ALL SCENARIOS FINISHED")
    print("=" * 80)


if __name__ == "__main__":
    asyncio.run(main())
