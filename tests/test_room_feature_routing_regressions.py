import asyncio

import pytest

from app.services import agent_service, chat_guard_service, chat_service, room_service
from app.services.feature_glossary_service import FEATURE_AR_BY_NAME
from app.services.hotel_service import get_hotel_by_name
from app.services.llm_service import generate_response


ROOM_FEATURE_QUESTIONS = (
    "إيه مميزات غرف اسكندرية؟",
    "إيه مميزات الغرف؟",
    "مميزات كل غرفة إيه؟",
    "إيه الفرق بين الغرف؟",
    "What are the features of Alexandria rooms?",
    "Tell me the amenities of each room.",
)


def test_room_feature_wording_has_local_room_intent_and_skips_ollama(monkeypatch):
    async def unexpected_llm_call(**kwargs):
        raise AssertionError("clear room feature question should use local intent rules")

    monkeypatch.setattr(chat_guard_service, "generate_response", unexpected_llm_call)
    for message in ROOM_FEATURE_QUESTIONS:
        result = asyncio.run(chat_guard_service.classify_customer_message(message))
        assert result["intent"] == "HOTEL_ROOM_INQUIRY", message
        assert result["category"] == "HOTEL", message
        assert not chat_service.is_hotel_features_followup(message), message
        assert chat_service.is_room_feature_question(message), message


def test_explicit_hotel_facilities_and_pool_questions_stay_facility_intent(monkeypatch):
    async def unexpected_llm_call(**kwargs):
        raise AssertionError("clear hotel facility question should use local intent rules")

    monkeypatch.setattr(chat_guard_service, "generate_response", unexpected_llm_call)
    for message in ("إيه مرافق الفندق في اسكندرية؟", "هل الفندق فيه حمام سباحة؟"):
        result = asyncio.run(chat_guard_service.classify_customer_message(message))
        assert result["intent"] == "HOTEL_FACILITY_INQUIRY", message


def test_private_pool_room_request_stays_room_intent_without_facility_lookup(monkeypatch):
    async def unexpected_llm_call(**kwargs):
        raise AssertionError("explicit room feature should not need an LLM classifier")

    monkeypatch.setattr(chat_guard_service, "generate_response", unexpected_llm_call)
    message = "إيه الغرف اللي فيها Private Pool؟"
    result = asyncio.run(chat_guard_service.classify_customer_message(message))
    assert result["intent"] == "HOTEL_ROOM_INQUIRY"
    assert not chat_service.is_hotel_features_followup(message)


def test_room_reply_reads_only_room_types_and_their_feature_links(db, monkeypatch):
    hotel = get_hotel_by_name(db, "Rixos Montaza Alexandria")
    assert hotel is not None
    actual_lookup = room_service.get_room_types_by_hotel
    room_service_calls = []

    def track_room_service(*, db, hotel_id):
        room_service_calls.append(hotel_id)
        return actual_lookup(db, hotel_id)

    def fail_facility_lookup(*args, **kwargs):
        raise AssertionError("room feature request must never query hotel facilities")

    monkeypatch.setattr(chat_service, "get_room_types_by_hotel", track_room_service)
    monkeypatch.setattr(chat_service, "get_hotel_facilities_by_name", fail_facility_lookup)
    rooms = actual_lookup(db, hotel.id)
    reply = asyncio.run(chat_service.generate_room_reply(
        db=db,
        hotel=hotel,
        language="Arabic",
        message="إيه مميزات غرف اسكندرية؟",
        conversation_context=[],
        conversation_id=None,
    ))

    assert hotel.id in room_service_calls
    assert all(room.name in reply for room in rooms), repr(reply)
    expected_features = [
        (link.feature.name_ar or FEATURE_AR_BY_NAME.get(link.feature.name) or link.feature.name)
        for room in rooms for link in room.feature_links
        if link.is_available and link.feature and link.feature.is_active
    ]
    assert expected_features and any(feature in reply for feature in expected_features)
    assert "تنبيه: البيانات التالية تجريبية (SAMPLE) وليست معلومات مؤكدة من الفندق." in reply
    assert "الشاطئ الخاص: متاح" not in reply
    assert "المرافق المسجلة" not in reply


def test_sample_room_feature_warning_is_before_feature_data():
    from types import SimpleNamespace

    feature = SimpleNamespace(
        id=1, code="BALCONY", name="Balcony", name_ar="بلكونة",
        description="sample balcony", description_ar="بلكونة تجريبية",
        is_active=True, data_status="SAMPLE",
    )
    room = SimpleNamespace(
        id=1, name="Deluxe Room", name_ar="غرفة ديلوكس", data_status="VERIFIED",
        room_size_sqm=None, max_adults=2, max_occupancy=2, max_children=0,
        bed_type="King", view_type=None, bedroom_count=1, bathroom_count=1,
        has_balcony=None, has_terrace=None, has_living_area=None, has_dining_area=None,
        has_kitchenette=None, has_private_pool=None, pool_access_type=None,
        indoor_amenities=[], outdoor_amenities=[], family_features=[],
        distinguishing_features=[], included_services=[], feature_links=[
            SimpleNamespace(is_available=True, data_status="SAMPLE", feature=feature),
        ],
    )
    reply = chat_service.format_room_feature_reply(
        [room], SimpleNamespace(name="Example Hotel", name_ar="فندق تجريبي"), "Arabic"
    )
    warning = "تنبيه: البيانات التالية تجريبية (SAMPLE) وليست معلومات مؤكدة من الفندق."
    assert reply.startswith(warning)
    assert reply.index(warning) < reply.index(chr(0x0634) + chr(0x0631) + chr(0x0641) + chr(0x0629))


def test_facility_names_are_translated_by_code_and_unknown_names_are_neutral():
    assert chat_service.get_facility_arabic_name({"code": "ROOM_SERVICE", "name": "In-Room Dining"}) == "خدمة تناول الطعام داخل الغرفة"
    assert chat_service.get_facility_arabic_name({"code": "BUSINESS_CENTER", "name": "Business Centre"}) == "مركز الأعمال"
    unknown = chat_service.get_facility_arabic_name({"code": "UNMAPPED_CODE", "name": "Unmapped label"})
    assert "اسم المرفق غير متوفر" in unknown
    assert "UNMAPPED_CODE" in unknown
    assert unknown != "مرفق الفندق"
    stored_generic = chat_service.get_facility_arabic_name({
        "code": "ANOTHER_UNKNOWN", "name": "Unknown", "name_ar": "مرفق الفندق",
    })
    assert stored_generic == "اسم المرفق غير متوفر (ANOTHER_UNKNOWN)"

    known_codes = (
        "ROOM_SERVICE", "CONCIERGE", "LAUNDRY", "MEETING_ROOMS", "ENTERTAINMENT",
        "WIFI_HOTEL", "HOUSEKEEPING", "MEDICAL", "SHOP", "BUSINESS_CENTER",
    )
    labels = [chat_service.get_facility_arabic_name({"code": code, "name": code}) for code in known_codes]
    assert len(labels) == len(set(labels))
    assert "مرفق الفندق" not in labels


def test_llm_timing_log_has_purpose_and_outcome(monkeypatch, caplog):
    import httpx
    from app.services import llm_service

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"message": {"content": "ok"}}

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(llm_service, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(llm_service, "OLLAMA_MODEL", "qwen2.5:7b-instruct")
    monkeypatch.setattr(httpx, "AsyncClient", Client)
    caplog.set_level("INFO", logger="app.services.llm_service")
    assert asyncio.run(generate_response("prompt", purpose="intent_classification")) == "ok"
    assert "llm_call_complete purpose=intent_classification provider=ollama model=qwen2.5:7b-instruct status=success" in caplog.text

    class TimeoutClient(Client):
        async def post(self, *args, **kwargs):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "AsyncClient", TimeoutClient)
    with pytest.raises(httpx.TimeoutException):
        asyncio.run(generate_response("prompt", purpose="agent_planning"))
    assert "llm_call_complete purpose=agent_planning provider=ollama model=qwen2.5:7b-instruct status=timeout" in caplog.text


def test_agent_bypasses_planner_for_clear_room_feature_question(monkeypatch, caplog):
    async def unexpected_plan(*args, **kwargs):
        raise AssertionError("the agent planner should be bypassed for this clear room query")

    monkeypatch.setattr(agent_service, "plan", unexpected_plan)
    caplog.set_level("INFO", logger="app.services.agent_service")
    result = asyncio.run(agent_service.run_agent(
        db=None,
        message="إيه مميزات غرف اسكندرية؟",
        conversation_id="test-conversation",
        conversation_context=[],
        booking_context={},
    ))
    assert result is None
    assert "agent_stage_complete status=fallback" in caplog.text


def test_process_entrypoint_logs_full_duration_without_database_io(monkeypatch, caplog):
    async def fake_impl(db, message, conversation_id=None):
        return {"reply": "ok"}

    monkeypatch.setattr(chat_service, "_process_customer_message_impl", fake_impl)
    caplog.set_level("INFO", logger="app.services.chat_service")
    result = asyncio.run(chat_service.process_customer_message(None, "hello"))
    assert result["reply"] == "ok"
    assert "chat_request_complete status=success duration_ms=" in caplog.text
