import pytest

from app.services import chat_service
from app.services import llm_response_service
from app.services.hotel_service import get_hotel_information, get_hotel_by_id


@pytest.mark.asyncio
async def test_hotel_information_response_is_grounded_in_database(db, monkeypatch):
    hotel = get_hotel_by_id(db, hotel_id=1)
    information = get_hotel_information(db, hotel_id=1)
    assert hotel is not None
    assert information is not None

    async def use_grounded_fallback(**kwargs):
        return kwargs["fallback_reply"]

    monkeypatch.setattr(chat_service, "try_generate_grounded_reply", use_grounded_fallback)
    reply = await chat_service.generate_hotel_information_reply(
        db=db,
        message=f"Tell me about {hotel.name}",
        language="English",
        intent="HOTEL_GENERAL_INQUIRY",
        hotel=hotel,
    )

    assert hotel.name in reply
    assert information["city"] in reply
    if information["phone"]:
        assert information["phone"] in reply


@pytest.mark.asyncio
async def test_llm_failure_uses_logged_customer_safe_fallback(monkeypatch, caplog):
    async def provider_failure(**kwargs):
        raise TimeoutError("provider unavailable")

    monkeypatch.setattr(chat_service, "generate_grounded_customer_reply", provider_failure)
    reply = await chat_service.try_generate_grounded_reply(
        fallback_reply="Verified room: Club Superior Room.",
        customer_message="What rooms are available?",
        language="English",
        additional_data={"facts_retrieved_from_database": True},
    )

    assert "Club Superior Room" in reply
    assert "database" not in reply.casefold()
    assert "llm_customer_response_fallback reason=generation_failed" in caplog.text


@pytest.mark.asyncio
async def test_response_generation_rejects_unconfirmed_availability(monkeypatch):
    async def unsupported_claim(**kwargs):
        return '{"answer":"All rooms are available for booking."}'

    monkeypatch.setattr(llm_response_service, "generate_response", unsupported_claim)
    context = '{"room_results":[{"room":{"name":"Club Superior Room"},"availability":null}]}'

    with pytest.raises(ValueError, match="claimed availability"):
        await llm_response_service.generate_customer_response(
            customer_message="What room types are available?",
            context=context,
            language="English",
        )


@pytest.mark.asyncio
async def test_response_generation_rejects_unstructured_analysis(monkeypatch):
    async def analysis_in_answer(**kwargs):
        return '{"answer":"We are given a list of rooms. First, I need to analyze it."}'

    monkeypatch.setattr(llm_response_service, "generate_response", analysis_in_answer)

    with pytest.raises(ValueError, match="analysis instead of an answer"):
        await llm_response_service.generate_customer_response(
            customer_message="What room types are listed?",
            context='{"room_results":[]}',
            language="English",
        )
