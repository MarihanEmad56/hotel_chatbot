import json

from app.services.llm_context_service import build_customer_response_context
from app.services.llm_response_service import validate_customer_answer


def test_sample_data_status_remains_internal_context_metadata():
    serialized = build_customer_response_context(
        customer_message="Tell me about the hotel",
        hotel={"id": 1, "name": "Example Property", "data_status": "SAMPLE", "profile_data_status": "SAMPLE"},
    )
    assert json.loads(serialized)["sample_data_present"] is True


def test_sample_facts_are_not_blocked_or_qualified_for_customer():
    context = {"language": "English", "current_customer_message": "What is the hotel like?",
               "sample_data_present": True, "verified_database_facts": {}}
    validate_customer_answer("The hotel details are listed.", context)


def test_arabic_sample_room_facts_need_no_customer_warning():
    context = {"language": "Arabic", "current_customer_message": "إيه مميزات الغرف؟",
               "sample_data_present": True, "verified_database_facts": {}}
    validate_customer_answer("الغرف فيها بلكونة.", context)
