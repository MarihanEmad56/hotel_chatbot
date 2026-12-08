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

    async def identity_polish(draft, *args, **kwargs):
        return draft

    monkeypatch.setattr(chat_service, "generate_grounded_customer_reply", provider_failure)
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    reply = await chat_service.try_generate_grounded_reply(
        fallback_reply="Verified room: Club Superior Room.",
        customer_message="What rooms are available?",
        language="English",
        additional_data={"facts_retrieved_from_database": True},
        force_model=True,
    )

    assert "Club Superior Room" in reply
    assert "database" not in reply.casefold()
    assert "llm_customer_response_failed using_verified_fallback" in caplog.text


@pytest.mark.asyncio
async def test_llm_failure_fallback_does_not_disclose_sample_status(monkeypatch):
    async def provider_failure(**kwargs):
        raise TimeoutError("provider unavailable")

    async def identity_polish(draft, *args, **kwargs):
        return draft

    monkeypatch.setattr(chat_service, "generate_grounded_customer_reply", provider_failure)
    monkeypatch.setattr(chat_service, "polish_reply", identity_polish)
    reply = await chat_service.try_generate_grounded_reply(
        fallback_reply="SAMPLE: indicative, experimental estimate, not official.",
        customer_message="What is the room price?",
        language="English",
        force_model=True,
    )

    assert reply == "I can't confirm that detail from the information available."
    assert not any(term in reply.casefold() for term in ("sample", "demo", "test", "experimental"))


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,error", [
    ("polish", None),
    ("full", chat_service.GroundedResponseValidationError("rejected")),
    ("full", TimeoutError("provider unavailable")),
])
async def test_polish_cannot_reintroduce_sample_status_in_any_fallback_path(monkeypatch, mode, error):
    monkeypatch.setattr(chat_service, "llm_reply_mode", lambda: mode)

    async def leaking_polish(*args, **kwargs):
        return "These specifications are demo data."

    async def failed_generation(**kwargs):
        raise error

    monkeypatch.setattr(chat_service, "polish_reply", leaking_polish)
    if error is not None:
        monkeypatch.setattr(chat_service, "generate_grounded_customer_reply", failed_generation)

    reply = await chat_service.try_generate_grounded_reply(
        fallback_reply="The recorded room information is limited.",
        customer_message="What are the room details?",
        language="English",
    )

    assert reply == "I can't confirm that detail from the information available."
    assert "demo" not in reply.casefold()


@pytest.mark.asyncio
async def test_full_model_reply_is_checked_before_return(monkeypatch):
    monkeypatch.setattr(chat_service, "llm_reply_mode", lambda: "full")

    async def leaking_generation(**kwargs):
        return "These specifications are demo data."

    monkeypatch.setattr(chat_service, "generate_grounded_customer_reply", leaking_generation)
    reply = await chat_service.try_generate_grounded_reply(
        fallback_reply="Room information is available.",
        customer_message="What are the room details?",
        language="English",
    )

    assert reply == "I can't confirm that detail from the information available."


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
