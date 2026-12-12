
import json

from app.services.llm_context_service import build_customer_response_context


def test_rag_evidence_reaches_model_context_with_provenance():
    evidence = [
        {
            "text": "The property has a garden.",
            "hotel_id": 7,
            "hotel_name": "Example Hotel",
            "city_id": 3,
            "city_en": "Alexandria",
            "source_type": "hotel_profiles",
            "source_id": 42,
            "source_refs": [
                {"source_type": "hotel_profiles", "source_id": 42}
            ],
            "kind": "services_text",
            "score": 0.91,
        }
    ]

    serialized = build_customer_response_context(
        customer_message="Does the hotel have a garden?",
        hotel={
            "id": 7,
            "name": "Example Hotel",
            "city": "Alexandria",
        },
        additional_data={"rag_evidence": evidence},
    )

    context = json.loads(serialized)
    rag = context["retrieved_knowledge_evidence"]

    assert rag["status"] == "available"
    assert len(rag["items"]) == 1

    item = rag["items"][0]
    assert item["text"] == "The property has a garden."
    assert item["hotel_id"] == 7
    assert item["city_id"] == 3
    assert item["source_type"] == "hotel_profiles"
    assert item["source_id"] == "42"
    assert item["source_refs"] == [
        {"source_type": "hotel_profiles", "source_id": "42"}
    ]


def test_invalid_rag_evidence_is_not_passed_to_model():
    evidence = [
        {"text": "Missing source information"},
        {
            "text": "Valid evidence",
            "source_type": "hotel_profiles",
            "source_id": 10,
        },
        {
            "text": "Empty evidence",
            "source_type": "hotel_profiles",
            "source_id": 11,
        },
    ]

    serialized = build_customer_response_context(
        customer_message="Tell me about the hotel.",
        hotel={"id": 7, "name": "Example Hotel"},
        additional_data={"rag_evidence": evidence},
    )

    context = json.loads(serialized)
    items = context["retrieved_knowledge_evidence"]["items"]

    assert len(items) == 2
    assert all(item["text"].strip() for item in items)


def test_context_marks_rag_as_not_retrieved_when_empty():
    serialized = build_customer_response_context(
        customer_message="Tell me about the hotel.",
        hotel={"id": 7, "name": "Example Hotel"},
        additional_data={"rag_evidence": []},
    )

    context = json.loads(serialized)

    assert context["retrieved_knowledge_evidence"] == {
        "status": "not_retrieved",
        "items": [],
    }
