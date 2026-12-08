import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from app.services import rag_service


def _doc(source_id="faq-1", text="FAQ text", **overrides):
    document = {
        "hotel_id": 1,
        "hotel_name": "Hotel One",
        "city_en": "Alexandria",
        "city_ar": "Alexandria AR",
        "kind": "faq",
        "text": text,
        "source_type": "hotel_faqs",
        "source_id": source_id,
        "source_refs": [{"source_type": "hotel_faqs", "source_id": str(source_id)}],
        "chunk_index": 0,
        "language": "en",
    }
    document.update(overrides)
    return document


def _hotel_graph():
    city = SimpleNamespace(id=5, name_en="Alexandria", name="Alexandria AR")
    profile = SimpleNamespace(property_id=1, star_rating=5, service_information="Concierge")
    feature = SimpleNamespace(id=11, name="Balcony feature")
    feature_link = SimpleNamespace(id=21, is_available=True, feature=feature)
    room = SimpleNamespace(id=31, is_active=True, feature_links=[feature_link])
    policy_clean = SimpleNamespace(
        id=41, is_active=True, policy_type="CLEANLINESS", title="Hygiene",
        description="Clean rooms", conditions={"cleanliness_score": 9},
    )
    policy_regular = SimpleNamespace(
        id=42, is_active=True, policy_type="CHECK_IN", title="Check-in",
        description="Check in at 3 PM", conditions={},
    )
    faq = SimpleNamespace(id=51, is_active=True, language="ar", question="Qar", answer="Aar")
    restaurant = SimpleNamespace(id=61, is_active=True)
    facility = SimpleNamespace(id=71)
    facility_link = SimpleNamespace(id=72, is_available=True, facility=facility)
    hotel = SimpleNamespace(
        id=1, city_id=5, city=city, profile=profile, room_types=[room],
        policies=[policy_clean, policy_regular], faqs=[faq], restaurants=[restaurant],
        facility_links=[facility_link],
    )
    return hotel


def test_source_metadata_has_stable_row_ids_and_aggregate_refs():
    hotel = _hotel_graph()
    chunks = [
        {"kind": "hotel", "hotel_id": 1, "text": "Hotel facts"},
        {"kind": "services_text", "hotel_id": 1, "text": "Service facts"},
        {"kind": "services", "hotel_id": 1, "text": "Facility facts"},
        {"kind": "room", "hotel_id": 1, "room_id": 31,
         **rag_service._document_source("room_types", 31), "text": "Room facts"},
        {"kind": "views", "hotel_id": 1, "text": "Hotel view facts"},
        {"kind": "cleanliness", "hotel_id": 1,
         **rag_service._document_source("hotel_policies", 41), "text": "Cleanliness score: 9/10. Clean rooms"},
        {"kind": "policy", "hotel_id": 1,
         **rag_service._document_source("hotel_policies", 42), "text": "Policy (CHECK_IN): Check-in. Check in at 3 PM"},
        {"kind": "faq", "hotel_id": 1,
         **rag_service._document_source("hotel_faqs", 51, "ar"), "text": "Q: Qar A: Aar"},
        {"kind": "restaurant", "hotel_id": 1, "text": "Restaurant summary"},
        {"kind": "global", "hotel_id": None, "text": "All hotels"},
        {"kind": "global", "hotel_id": None, "text": "Which hotels"},
        {"kind": "global_city", "hotel_id": None, "city_id": 5, "city_en": "Alexandria",
         "city_ar": "Alexandria AR", "text": "City hotels"},
        {"kind": "global_ranking", "hotel_id": None, "text": "Ranking"},
    ]

    result = rag_service._attach_source_metadata(chunks, [hotel])
    by_kind = {(item["kind"], item.get("source_type")): item for item in result}

    assert by_kind[("room", "room_types")]["source_id"] == "31"
    assert by_kind[("faq", "hotel_faqs")]["source_id"] == "51"
    assert by_kind[("faq", "hotel_faqs")]["language"] == "ar"
    facility_refs = by_kind[("services", "derived:hotel_facility_summary")]["source_refs"]
    assert {tuple(ref.values()) for ref in facility_refs} == {
        ("cities", "5"), ("hotel_facilities", "71"),
        ("hotel_profiles", "1"), ("hotel_properties", "1"),
        ("hotel_property_facilities", "72"),
    }
    assert by_kind[("global_city", "derived:city_hotel_directory")]["source_id"] == "5"
    ranking_refs = by_kind[("global_ranking", "derived:cleanliness_ranking")]["source_refs"]
    assert {tuple(ref.values()) for ref in ranking_refs} == {
        ("hotel_policies", "41"), ("hotel_properties", "1")
    }
    assert all(item["chunk_index"] == 0 for item in result)
    assert rag_service._document_key(result[0]) == rag_service._document_key(dict(result[0]))


def _source_inventory(records=None, documents=()):
    return {
        "records": {
            table: set((records or {}).get(table, set()))
            for table in rag_service._INDEXED_SOURCE_TABLES
        },
        "documents": set(documents),
        "derived_documents": set(),
    }


def _direct_doc(kind, source_type, source_id, text, language="mixed"):
    return {
        "hotel_id": 1,
        "kind": kind,
        "text": text,
        **rag_service._document_source(source_type, source_id, language),
    }


def _retrieval_doc(
    hotel_id=1, hotel_name="Hotel One", city_en="Alexandria", city_id="10",
    text="pool hotel info", source_refs=None,
):
    return {
        "kind": "hotel",
        "text": text,
        "hotel_id": hotel_id,
        "hotel_name": hotel_name,
        "city_en": city_en,
        "city_id": city_id,
        "vec": [0.0] * 1024,
        "embedding_model": "bge-m3",
        "embedding_dimension": 1024,
        "_vector_compatible": True,
        "_tok": rag_service.tokens(text),
        "source_type": "hotel_properties",
        "source_id": str(hotel_id),
        "source_refs": source_refs or [
            {"source_type": "hotel_properties", "source_id": str(hotel_id)},
            {"source_type": "cities", "source_id": str(city_id)},
        ],
        "chunk_index": 0,
        "language": "mixed",
    }


def _patch_query_embedding(monkeypatch, vector):
    async def fake_embed(_query):
        return vector

    monkeypatch.setattr(rag_service, "embed_async", fake_embed)


@pytest.mark.asyncio
async def test_explicit_city_scope_with_no_matches_returns_no_unrelated_documents(monkeypatch):
    monkeypatch.setattr(rag_service, "load_index", lambda: [_retrieval_doc()])
    monkeypatch.setattr(rag_service, "detect_scope", lambda _query: {"hotels": None, "cities": {"Cairo"}})

    async def unexpected_embedding(_query):
        raise AssertionError("empty scoped result should return before embedding")

    monkeypatch.setattr(rag_service, "embed_async", unexpected_embedding)

    assert await rag_service.retrieve("hotel in Cairo") == ([], 0.0, False)


@pytest.mark.asyncio
async def test_explicit_hotel_scope_with_no_matches_returns_no_unrelated_documents(monkeypatch):
    monkeypatch.setattr(rag_service, "load_index", lambda: [_retrieval_doc()])
    monkeypatch.setattr(rag_service, "detect_scope", lambda _query: {"hotels": {"Other Hotel"}, "cities": None})

    async def unexpected_embedding(_query):
        raise AssertionError("empty scoped result should return before embedding")

    monkeypatch.setattr(rag_service, "embed_async", unexpected_embedding)

    assert await rag_service.retrieve("Other Hotel") == ([], 0.0, False)


@pytest.mark.asyncio
async def test_unscoped_query_retrieves_normally(monkeypatch):
    document = _retrieval_doc()
    monkeypatch.setattr(rag_service, "load_index", lambda: [document])
    monkeypatch.setattr(rag_service, "detect_scope", lambda _query: {"hotels": None, "cities": None})
    _patch_query_embedding(monkeypatch, [1.0] * 1024)
    cosine_calls = []

    def fake_cosine(query_vector, document_vector):
        cosine_calls.append((len(query_vector), len(document_vector)))
        return 0.9

    monkeypatch.setattr(rag_service, "_cos", fake_cosine)

    top, score, confident = await rag_service.retrieve("pool", k=3)

    assert len(top) == 1 and top[0][2] is document
    assert score == 0.9
    assert confident is True
    assert cosine_calls == [(1024, 1024)]


@pytest.mark.asyncio
async def test_current_hotel_id_is_a_hard_scope(monkeypatch):
    first = _retrieval_doc(hotel_id=1, hotel_name="Hotel One")
    second = _retrieval_doc(hotel_id=2, hotel_name="Hotel Two")
    monkeypatch.setattr(rag_service, "load_index", lambda: [first, second])
    monkeypatch.setattr(rag_service, "detect_scope", lambda _query: {"hotels": None, "cities": None})
    _patch_query_embedding(monkeypatch, [1.0] * 1024)
    monkeypatch.setattr(rag_service, "_cos", lambda _query, _document: 0.8)

    top, _score, _confident = await rag_service.retrieve("pool", current_hotel_id=1)

    assert [item[2]["hotel_id"] for item in top] == [1]


@pytest.mark.parametrize("vector", [
    [],
    [1.0, float("nan")],
    [1.0, float("inf")],
    [1.0, "not-a-number"],
    [1.0] * 1023,
])
@pytest.mark.asyncio
async def test_invalid_query_embeddings_use_keyword_fallback_without_cosine(monkeypatch, caplog, vector):
    document = _retrieval_doc(text="pool")
    monkeypatch.setattr(rag_service, "load_index", lambda: [document])
    monkeypatch.setattr(rag_service, "detect_scope", lambda _query: {"hotels": None, "cities": None})
    _patch_query_embedding(monkeypatch, vector)

    def unexpected_cosine(_query_vector, _document_vector):
        raise AssertionError("invalid query vector must not reach cosine scoring")

    monkeypatch.setattr(rag_service, "_cos", unexpected_cosine)

    top, _score, confident = await rag_service.retrieve("pool")

    assert len(top) == 1 and top[0][2] is document
    assert confident is True
    assert "rag_query_embedding_invalid_or_unavailable_using_keywords_only" in caplog.text


@pytest.mark.asyncio
async def test_valid_1024_query_embedding_is_used_for_cosine(monkeypatch):
    document = _retrieval_doc()
    monkeypatch.setattr(rag_service, "load_index", lambda: [document])
    monkeypatch.setattr(rag_service, "detect_scope", lambda _query: {"hotels": None, "cities": None})
    _patch_query_embedding(monkeypatch, [1.0] * 1024)
    calls = []

    def fake_cosine(query_vector, document_vector):
        calls.append((len(query_vector), len(document_vector)))
        return 0.91

    monkeypatch.setattr(rag_service, "_cos", fake_cosine)

    top, score, confident = await rag_service.retrieve("pool")

    assert len(top) == 1
    assert score == 0.91
    assert confident is True
    assert calls == [(1024, 1024)]


def _patch_evidence_retrieval(monkeypatch, documents):
    monkeypatch.setattr(rag_service, "load_index", lambda: documents)
    monkeypatch.setattr(
        rag_service, "detect_scope",
        lambda _query: {"hotels": None, "cities": None},
    )
    _patch_query_embedding(monkeypatch, [1.0] * 1024)
    monkeypatch.setattr(rag_service, "_cos", lambda _query, _document: 0.9)


@pytest.mark.asyncio
async def test_retrieve_evidence_hard_filters_by_explicit_city_id(monkeypatch):
    alexandria = _retrieval_doc(city_id="10")
    profile_text = _retrieval_doc(
        city_id=None, text="hotel service details",
        source_refs=[{"source_type": "hotel_profiles", "source_id": "1"}],
    )
    profile_text["kind"] = "services_text"
    profile_text["source_type"] = "hotel_profiles"
    profile_text["source_id"] = "1"
    cairo = _retrieval_doc(hotel_id=2, hotel_name="Hotel Two", city_en="Cairo", city_id="20")
    global_directory = _retrieval_doc(
        hotel_id=None, hotel_name="", city_en="", city_id=None, text="all hotels",
        source_refs=[
            {"source_type": "cities", "source_id": "10"},
            {"source_type": "cities", "source_id": "20"},
        ],
    )
    global_directory["kind"] = "global"
    global_directory["source_type"] = "derived:hotel_directory"
    global_directory["source_id"] = "all_active_hotels"
    _patch_evidence_retrieval(monkeypatch, [alexandria, profile_text, cairo, global_directory])

    evidence = await rag_service.retrieve_evidence("pool", explicit_city_id=10)

    assert evidence
    assert all(item["city_id"] == "10" and item["city_en"] == "Alexandria" for item in evidence)
    assert all(item["hotel_id"] == 1 for item in evidence)
    assert any(item["source_type"] == "hotel_profiles" and item["city_id"] == "10" for item in evidence)


@pytest.mark.asyncio
async def test_retrieve_evidence_hard_filters_by_explicit_hotel_id(monkeypatch):
    first = _retrieval_doc(hotel_id=1)
    second = _retrieval_doc(hotel_id=2, hotel_name="Hotel Two", city_en="Cairo", city_id="20")
    _patch_evidence_retrieval(monkeypatch, [first, second])

    evidence = await rag_service.retrieve_evidence("pool", explicit_hotel_id=2)

    assert evidence
    assert all(item["hotel_id"] == 2 and item["hotel_name"] == "Hotel Two" for item in evidence)


@pytest.mark.asyncio
async def test_explicit_scope_overrides_previous_conversation_scope(monkeypatch):
    first = _retrieval_doc(hotel_id=1, city_id="10")
    second = _retrieval_doc(hotel_id=2, hotel_name="Hotel Two", city_en="Cairo", city_id="20")
    _patch_evidence_retrieval(monkeypatch, [first, second])

    city_evidence = await rag_service.retrieve_evidence(
        "pool", explicit_city_id=20, context_hotel_id=1,
    )
    hotel_evidence = await rag_service.retrieve_evidence(
        "pool", explicit_hotel_id=2, context_city_id=10,
    )

    assert city_evidence and all(item["city_id"] == "20" for item in city_evidence)
    assert hotel_evidence and all(item["hotel_id"] == 2 for item in hotel_evidence)


@pytest.mark.parametrize("scope", [
    {"explicit_hotel_id": 999},
    {"explicit_city_id": 999},
])
@pytest.mark.asyncio
async def test_empty_scoped_evidence_never_returns_unrelated_documents(monkeypatch, scope):
    _patch_evidence_retrieval(monkeypatch, [_retrieval_doc()])

    evidence = await rag_service.retrieve_evidence("pool", **scope)

    assert evidence == []


@pytest.mark.asyncio
async def test_retrieve_evidence_preserves_source_metadata_and_is_bounded(monkeypatch):
    document = _retrieval_doc()
    _patch_evidence_retrieval(monkeypatch, [document] * 3)

    evidence = await rag_service.retrieve_evidence("pool", max_evidence=2)

    assert len(evidence) == 2
    assert all(item["text"] == document["text"] for item in evidence)
    assert all(item["source_type"] == document["source_type"] for item in evidence)
    assert all(item["source_id"] == document["source_id"] for item in evidence)
    assert all(item["source_refs"] == document["source_refs"] for item in evidence)
    assert all(item["hotel_id"] == 1 and item["city_id"] == "10" for item in evidence)


@pytest.mark.asyncio
async def test_unscoped_retrieve_behavior_is_unchanged_with_evidence_helper(monkeypatch):
    first = _retrieval_doc(hotel_id=1)
    second = _retrieval_doc(hotel_id=2, hotel_name="Hotel Two", city_en="Cairo", city_id="20")
    _patch_evidence_retrieval(monkeypatch, [first, second])

    retrieved, _score, _confident = await rag_service.retrieve("pool", k=5)
    evidence = await rag_service.retrieve_evidence("pool", max_evidence=5)

    assert {item[2]["hotel_id"] for item in retrieved} == {1, 2}
    assert {item["hotel_id"] for item in evidence} == {1, 2}


class _BuildChunksResult:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def all(self):
        return self.rows


class _BuildChunksSession:
    def __init__(self, hotel):
        self.hotel = hotel

    def execute(self, _statement):
        return _BuildChunksResult([self.hotel])


def _build_chunks_hotel(*, faqs=(), policies=()):
    city = SimpleNamespace(id=5, name_en="Alexandria", name="Alexandria AR")
    profile = SimpleNamespace(
        property_id=1, star_rating=5, description="Description", highlights=[],
        check_in_time=None, check_out_time=None, reception_hours=None,
        accessibility_information=None, service_information=None,
    )
    return SimpleNamespace(
        id=1, city_id=5, city=city, name="Hotel One", address=None, profile=profile,
        facility_links=[], room_types=[], policies=list(policies), faqs=list(faqs), restaurants=[],
    )


def test_build_chunks_assigns_distinct_ids_to_duplicate_faq_text():
    hotel = _build_chunks_hotel(faqs=[
        SimpleNamespace(id=51, is_active=True, language="en", question="Same?", answer="Same."),
        SimpleNamespace(id=52, is_active=True, language="en", question="Same?", answer="Same."),
    ])

    result = rag_service.build_chunks(_BuildChunksSession(hotel))
    faq_documents = [document for document in result if document["kind"] == "faq"]

    assert len(faq_documents) == 2
    assert faq_documents[0]["text"] == faq_documents[1]["text"]
    assert [document["source_id"] for document in faq_documents] == ["51", "52"]
    assert [document["source_refs"] for document in faq_documents] == [
        [{"source_type": "hotel_faqs", "source_id": "51"}],
        [{"source_type": "hotel_faqs", "source_id": "52"}],
    ]


def test_build_chunks_assigns_distinct_ids_to_duplicate_policy_text():
    hotel = _build_chunks_hotel(policies=[
        SimpleNamespace(id=41, is_active=True, policy_type="CHECK_IN", title="Same", description="Same."),
        SimpleNamespace(id=42, is_active=True, policy_type="CHECK_IN", title="Same", description="Same."),
    ])

    result = rag_service.build_chunks(_BuildChunksSession(hotel))
    policy_documents = [document for document in result if document["kind"] == "policy"]

    assert len(policy_documents) == 2
    assert policy_documents[0]["text"] == policy_documents[1]["text"]
    assert [document["source_id"] for document in policy_documents] == ["41", "42"]
    assert [document["source_refs"] for document in policy_documents] == [
        [{"source_type": "hotel_policies", "source_id": "41"}],
        [{"source_type": "hotel_policies", "source_id": "42"}],
    ]


@pytest.mark.parametrize("identity", [
    ("global", "derived:hotel_directory", "all_active_hotels", 0, "mixed"),
    ("global", "derived:global_view_directory", "all_active_room_views", 0, "mixed"),
    ("global_city", "derived:city_hotel_directory", "5", 0, "mixed"),
    ("global_ranking", "derived:cleanliness_ranking", "active_cleanliness_policies", 0, "mixed"),
    ("services", "derived:hotel_facility_summary", "hotel:1", 0, "mixed"),
    ("views", "derived:hotel_room_views", "hotel:1", 0, "mixed"),
    ("restaurant", "derived:hotel_restaurant_summary", "hotel:1", 0, "mixed"),
])
def test_reconciliation_rejects_each_missing_derived_document_type(identity):
    inventory = _source_inventory()
    inventory["derived_documents"] = {identity}

    with pytest.raises(RuntimeError, match="missing_derived_documents="):
        rag_service._reconcile_source_documents([], inventory)


def test_reconciliation_rejects_unexpected_derived_document():
    docs = [
        _direct_doc("hotel", "hotel_properties", 1, "Hotel facts"),
        {
            "kind": "global", "text": "Unexpected", "source_type": "derived:unexpected",
            "source_id": "unexpected", "source_refs": [
                {"source_type": "hotel_properties", "source_id": "1"}
            ], "chunk_index": 0, "language": "mixed",
        },
    ]
    inventory = _source_inventory(
        {"hotel_properties": {"1"}},
        {("hotel", "hotel_properties", "1", 0, "mixed")},
    )

    with pytest.raises(RuntimeError, match="unexpected_derived_documents=.*derived:unexpected"):
        rag_service._reconcile_source_documents(docs, inventory)


def test_reconciliation_rejects_duplicate_derived_document():
    derived = {
        "kind": "global", "text": "All hotels", "source_type": "derived:hotel_directory",
        "source_id": "all_active_hotels", "source_refs": [
            {"source_type": "hotel_properties", "source_id": "1"}
        ], "chunk_index": 0, "language": "mixed",
    }
    inventory = _source_inventory(
        {"hotel_properties": {"1"}},
        {("hotel", "hotel_properties", "1", 0, "mixed")},
    )
    inventory["derived_documents"] = {
        ("global", "derived:hotel_directory", "all_active_hotels", 0, "mixed")
    }

    with pytest.raises(RuntimeError, match="duplicate document identities"):
        rag_service._reconcile_source_documents(
            [_direct_doc("hotel", "hotel_properties", 1, "Hotel facts"), derived, dict(derived)],
            inventory,
        )


def test_successful_but_incomplete_source_read_aborts_without_replacing_index(tmp_path, monkeypatch):
    index_path = tmp_path / "rag_index.json"
    original = b"existing index bytes"
    index_path.write_bytes(original)
    monkeypatch.setattr(rag_service, "INDEX_PATH", index_path)
    docs = [
        _direct_doc("hotel", "hotel_properties", 1, "Hotel facts"),
        _direct_doc("faq", "hotel_faqs", 51, "FAQ one", "en"),
    ]
    expected_direct = {
        ("hotel", "hotel_properties", "1", 0, "mixed"),
        ("faq", "hotel_faqs", "51", 0, "en"),
        ("faq", "hotel_faqs", "52", 0, "en"),
    }
    inventory = _source_inventory(
        {"hotel_properties": {"1"}, "hotel_faqs": {"51", "52"}}, expected_direct
    )

    class FakeConnection:
        @staticmethod
        def exec_driver_sql(_statement):
            pass

    class FakeSession:
        @staticmethod
        def in_transaction():
            return False

        @staticmethod
        def begin():
            return nullcontext()

        @staticmethod
        def connection():
            return FakeConnection()

    monkeypatch.setattr(rag_service, "build_chunks", lambda _db: docs)
    monkeypatch.setattr(rag_service, "_read_source_inventory", lambda _db: inventory)

    with pytest.raises(RuntimeError, match="source reconciliation failed"):
        rag_service.build_index(FakeSession())

    assert index_path.read_bytes() == original


def test_reconciliation_rejects_source_record_missing_its_document():
    docs = [_direct_doc("hotel", "hotel_properties", 1, "Hotel facts")]
    inventory = _source_inventory(
        {"hotel_properties": {"1"}, "room_types": {"31"}},
        {("hotel", "hotel_properties", "1", 0, "mixed"),
         ("room", "room_types", "31", 0, "mixed")},
    )

    with pytest.raises(RuntimeError, match="missing_records=.*room_types"):
        rag_service._reconcile_source_documents(docs, inventory)


def test_content_hash_is_stable_and_changes_with_document_text():
    original = rag_service._content_hash("hotel description")
    assert original == rag_service._content_hash("hotel description")
    assert original != rag_service._content_hash("updated hotel description")


def test_incremental_update_reuses_matching_model_vector_and_removes_stale(tmp_path, monkeypatch):
    index_path = tmp_path / "rag_index.json"
    old = _doc(text="unchanged", vec=[0.6, 0.8], content_hash=rag_service._content_hash("unchanged"),
               embedding_model="model-a", embedding_dimension=2, indexed_at="old-time")
    stale = _doc("stale", "removed", vec=[1.0, 0.0], content_hash=rag_service._content_hash("removed"),
                 embedding_model="model-a", embedding_dimension=2, indexed_at="old-time")
    index_path.write_text(json.dumps([old, stale]), encoding="utf-8")
    monkeypatch.setattr(rag_service, "INDEX_PATH", index_path)
    monkeypatch.setattr(rag_service, "EMBED_MODEL", "model-a")
    monkeypatch.setattr(rag_service, "_read_source_snapshot", lambda _db: [_doc(text="unchanged"), _doc("new", "changed")])
    embedded = []

    def fake_embed(texts):
        embedded.extend(texts)
        return [[0.0, 1.0] for _ in texts]

    monkeypatch.setattr(rag_service, "embed_sync", fake_embed)
    assert rag_service.build_index(object()) == 2

    indexed = json.loads(index_path.read_text(encoding="utf-8"))
    assert embedded == ["changed"]
    assert [item["source_id"] for item in indexed] == ["faq-1", "new"]
    assert indexed[0]["vec"] == [0.6, 0.8]
    assert indexed[0]["indexed_at"] == "old-time"
    assert indexed[1]["embedding_model"] == "model-a"
    assert indexed[1]["embedding_dimension"] == 2
    assert indexed[1]["content_hash"] == rag_service._content_hash("changed")
    assert list(tmp_path.glob("rag_index.json.backup-*"))


def test_vector_is_not_reused_when_embedding_model_changes(tmp_path, monkeypatch):
    index_path = tmp_path / "rag_index.json"
    old = _doc(text="same", vec=[1.0, 0.0], content_hash=rag_service._content_hash("same"),
               embedding_model="old-model", embedding_dimension=2)
    index_path.write_text(json.dumps([old]), encoding="utf-8")
    monkeypatch.setattr(rag_service, "INDEX_PATH", index_path)
    monkeypatch.setattr(rag_service, "EMBED_MODEL", "new-model")
    monkeypatch.setattr(rag_service, "_read_source_snapshot", lambda _db: [_doc(text="same")])
    calls = []
    monkeypatch.setattr(rag_service, "embed_sync", lambda texts: (calls.extend(texts) or [[0.0, 1.0]]))

    rag_service.build_index(object())

    assert calls == ["same"]
    assert json.loads(index_path.read_text(encoding="utf-8"))[0]["embedding_model"] == "new-model"


@pytest.mark.parametrize("failure", ["source", "embedding", "validation", "file_replace"])
def test_failures_leave_existing_index_bytes_unchanged(tmp_path, monkeypatch, failure):
    index_path = tmp_path / "rag_index.json"
    original = json.dumps([_doc("prior", "prior document")], separators=(",", ":")).encode("utf-8")
    index_path.write_bytes(original)
    monkeypatch.setattr(rag_service, "INDEX_PATH", index_path)
    monkeypatch.setattr(rag_service, "EMBED_MODEL", "test-model")

    if failure == "source":
        def incomplete_source(_db):
            raise RuntimeError("source query failed midway")
        monkeypatch.setattr(rag_service, "_read_source_snapshot", incomplete_source)
    elif failure == "validation":
        monkeypatch.setattr(rag_service, "_read_source_snapshot", lambda _db: [{"kind": "faq", "text": "bad"}])
    else:
        monkeypatch.setattr(rag_service, "_read_source_snapshot", lambda _db: [_doc("new", "new document")])
        if failure == "embedding":
            def failed_embedding(_texts):
                raise RuntimeError("embedding failed")
            monkeypatch.setattr(rag_service, "embed_sync", failed_embedding)
        else:
            def failed_replace(_source, _target):
                raise OSError("simulated atomic replace failure")
            monkeypatch.setattr(rag_service, "_replace_index_file", failed_replace)
            monkeypatch.setattr(rag_service, "embed_sync", lambda texts: [[0.0, 1.0] for _ in texts])

    with pytest.raises((RuntimeError, ValueError, OSError)):
        rag_service.build_index(object())

    assert index_path.read_bytes() == original
    if failure == "file_replace":
        backups = list(tmp_path.glob("rag_index.json.backup-*"))
        assert len(backups) == 1
        assert backups[0].read_bytes() == original


def test_temporary_file_write_failure_leaves_existing_index_unchanged(tmp_path, monkeypatch):
    index_path = tmp_path / "rag_index.json"
    original = json.dumps([_doc("prior", "prior document")]).encode("utf-8")
    index_path.write_bytes(original)
    monkeypatch.setattr(rag_service, "INDEX_PATH", index_path)
    monkeypatch.setattr(rag_service, "EMBED_MODEL", "test-model")
    monkeypatch.setattr(rag_service, "_read_source_snapshot", lambda _db: [_doc("new", "new document")])
    monkeypatch.setattr(rag_service, "embed_sync", lambda _texts: [[0.0, 1.0]])

    class FailedTemporaryFile:
        name = str(tmp_path / "failed-write.tmp")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def write(self, _payload):
            raise OSError("simulated temporary-file write failure")

        def flush(self):
            pass

        def fileno(self):
            return 0

    monkeypatch.setattr(rag_service.tempfile, "NamedTemporaryFile", lambda **_kwargs: FailedTemporaryFile())
    with pytest.raises(OSError, match="temporary-file write failure"):
        rag_service.build_index(object())

    assert index_path.read_bytes() == original
    assert not list(tmp_path.glob("rag_index.json.backup-*"))


def test_loaded_legacy_vector_is_not_used_for_semantic_similarity(tmp_path, monkeypatch):
    index_path = tmp_path / "rag_index.json"
    legacy = _doc(text="legacy", vec=[1.0, 0.0])
    legacy.pop("embedding_model", None)
    legacy.pop("embedding_dimension", None)
    index_path.write_text(json.dumps([legacy]), encoding="utf-8")
    monkeypatch.setattr(rag_service, "INDEX_PATH", index_path)
    monkeypatch.setattr(rag_service, "EMBED_MODEL", "bge-m3")
    monkeypatch.setattr(rag_service, "_INDEX", None)

    loaded = rag_service.load_index()

    assert loaded[0]["_vector_compatible"] is False


def test_legacy_vectors_without_model_metadata_are_reembedded(tmp_path, monkeypatch):
    index_path = tmp_path / "rag_index.json"
    legacy = _doc(text="same", vec=[1.0, 0.0])
    for key in ("source_type", "source_id", "source_refs", "chunk_index", "language"):
        legacy.pop(key, None)
    index_path.write_text(json.dumps([legacy]), encoding="utf-8")
    monkeypatch.setattr(rag_service, "INDEX_PATH", index_path)
    monkeypatch.setattr(rag_service, "EMBED_MODEL", "bge-m3")
    monkeypatch.setattr(rag_service, "_read_source_snapshot", lambda _db: [_doc(text="same")])
    calls = []
    monkeypatch.setattr(rag_service, "embed_sync", lambda texts: (calls.extend(texts) or [[0.0, 1.0]]))

    rag_service.build_index(object())

    assert calls == ["same"]
