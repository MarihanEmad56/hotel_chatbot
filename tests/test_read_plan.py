"""Tests for the read-plan path: plan -> execute -> write from rows -> validate.

The model is faked here on purpose. What is under test is the machinery around it: that a plan is
parsed safely, that the executor runs whatever plan it is given, that a reply with a number the
rows do not contain is refused, and that the orchestrator has no branch on question type.
"""

from __future__ import annotations

import inspect
import json
import re

import pytest
from sqlalchemy import func, select

from app.database.models import ChatMessage
from app.services.conversation_orchestrator import handle_turn
from app.services.evidence_executor import Evidence, ReadResult, _fold, execute_plan
from app.services.grounded_reply import CANNOT_CONFIRM, validate_answer
from app.services.query_plan import ReadPlan, ReadRequest, parse_plan
from app.services.turn_planner import extract_json


# --------------------------------------------------------------------------- plan parsing


def test_plan_drops_unknown_sources_and_filters():
    plan = parse_plan({
        "reads": [
            {"source": "room_types", "filters": {"city": "الإسكندرية", "capacity_min": "2",
                                                 "made_up_filter": "x", "price_max": "abc"}},
            {"source": "weather", "filters": {}},
            {"source": "hotels", "filters": {"city": "  "}},
        ]
    })
    assert [read.source for read in plan.reads] == ["room_types", "hotels"]
    assert plan.reads[0].filters == {"city": "الإسكندرية", "capacity_min": 2}
    assert plan.reads[1].filters == {}


def test_plan_caps_reads_and_reads_handoff():
    plan = parse_plan({"reads": [{"source": "hotels"} for _ in range(9)]})
    assert len(plan.reads) == 4
    assert parse_plan({"handoff": "booking"}).handoff == "booking"
    assert parse_plan({"handoff": "something else"}).handoff is None


def test_plan_rejects_junk():
    assert parse_plan("nope") is None
    assert parse_plan({"reads": "nope"}) is None
    assert parse_plan({"reads": []}).is_empty


def test_json_extraction_survives_fences_and_prose():
    assert extract_json('```json\n{"reads": []}\n```') == {"reads": []}
    assert extract_json('ماشي، الخطة: {"reads": [], "smalltalk": true} تمام') == {
        "reads": [], "smalltalk": True}
    assert extract_json("") is None
    assert extract_json("مفيش JSON هنا") is None


# --------------------------------------------------------------------------- the validator


def _evidence(*rows, source="room_types"):
    return Evidence(results=(ReadResult(source=source, filters={}, rows=list(rows)),))


def test_validator_blocks_a_number_the_rows_do_not_contain():
    evidence = _evidence({"name": "Family Suite", "max_occupancy": 5, "price": 4200,
                          "data_status": "VERIFIED"})
    assert validate_answer("الجناح العائلي بياخد 5 أفراد وسعره 4200 جنيه.", evidence) == []
    assert validate_answer("الجناح العائلي بياخد 5 أفراد وسعره 3900 جنيه.", evidence)


def test_validator_blocks_an_invented_hotel_name():
    evidence = _evidence({"hotel": "Rixos Montaza Alexandria", "name": "Deluxe Room"})
    known = {"Rixos Montaza Alexandria", "Rixos Sharm El Sheikh"}
    assert validate_answer("عندنا ديلوكس في Rixos Montaza Alexandria.", evidence, known) == []
    assert validate_answer("عندنا ديلوكس في Rixos Sharm El Sheikh.", evidence, known)


def test_validator_blocks_internal_labels():
    evidence = _evidence({"name": "Family Suite", "max_occupancy": 5})
    assert validate_answer("ده رقم SAMPLE.", evidence)


def test_validator_requires_a_caveat_for_sample_numbers():
    evidence = _evidence({"name": "Junior Suite", "max_occupancy": 4, "price": 3300,
                          "data_status": "SAMPLE"})
    assert validate_answer("الجناح جونيور بـ3300 جنيه.", evidence)
    assert validate_answer("الجناح جونيور بـ3300 جنيه استرشادي.", evidence) == []


def test_validator_blocks_empty_replies():
    assert validate_answer("   ", _evidence({"name": "X"})) == ["empty reply"]


# --------------------------------------------------------------------------- the executor


def test_executor_reads_hotels_for_a_city(db):
    plan = ReadPlan(reads=(ReadRequest(source="hotels", filters={"city": "الإسكندرية"}),))
    evidence = execute_plan(db, plan)
    assert evidence.total_rows >= 1
    assert all("الإسكندرية" in (row.get("city") or "") for row in evidence.rows)


def test_executor_applies_room_filters(db):
    plan = ReadPlan(reads=(ReadRequest(
        source="room_types", filters={"city": "شرم الشيخ", "capacity_min": 3}),))
    evidence = execute_plan(db, plan)
    assert evidence.total_rows >= 1
    for row in evidence.rows:
        assert row["max_occupancy"] >= 3


def test_executor_reports_no_rows_instead_of_inventing_them(db):
    plan = ReadPlan(reads=(ReadRequest(
        source="room_types", filters={"city": "شرم الشيخ", "capacity_min": 99}),))
    evidence = execute_plan(db, plan)
    assert evidence.empty
    assert evidence.results[0].note


def test_executor_reports_unknown_sources(db):
    plan = ReadPlan(reads=(ReadRequest(source="hotels", filters={}),))
    evidence = execute_plan(db, plan)
    assert evidence.echo()[0]["count"] == evidence.total_rows


def test_executor_reads_policies_and_restaurants(db):
    plan = ReadPlan(reads=(
        ReadRequest(source="policies", filters={"hotel_name": "Rixos Montaza", "policy_type": "CHECK_IN"}),
        ReadRequest(source="restaurants", filters={"hotel_name": "Rixos Montaza"}),
    ))
    evidence = execute_plan(db, plan)
    sources = [result.source for result in evidence.results]
    assert sources == ["policies", "restaurants"]
    assert evidence.results[0].rows
    assert evidence.results[1].rows


# --------------------------------------------------------------------------- the whole turn


def _planner_returning(payload: dict):
    async def planner(prompt, **kwargs):
        return json.dumps(payload, ensure_ascii=False)
    return planner


def _answerer(text: str):
    async def answerer(prompt, **kwargs):
        return text
    return answerer


@pytest.mark.asyncio
async def test_turn_answers_from_the_rows(db):
    planner = _planner_returning({"reads": [
        {"source": "room_types", "filters": {"city": "الإسكندرية"}}]})

    async def answerer(prompt, **kwargs):
        # the fake model may only use what the prompt shows it
        name = re.search(r"name=([^|\n]+)", prompt)
        return f"عندنا {name.group(1).strip()} بسعر استرشادي."

    result = await handle_turn(db=db, message="عندكم ايه في اسكندرية؟", planner=planner, answerer=answerer)
    assert result is not None
    assert "استرشادي" in result["reply"]
    assert result["evidence"][0]["count"] >= 1


@pytest.mark.asyncio
async def test_turn_refuses_a_reply_the_rows_do_not_support(db):
    planner = _planner_returning({"reads": [
        {"source": "room_types", "filters": {"city": "الإسكندرية"}}]})
    result = await handle_turn(
        db=db,
        message="أرخص أوضة كام؟",
        planner=planner,
        answerer=_answerer("أرخص أوضة عندنا بـ150 جنيه الليلة."),
    )
    assert result["reply"] == CANNOT_CONFIRM


@pytest.mark.asyncio
async def test_turn_says_it_cannot_confirm_when_nothing_was_read(db):
    planner = _planner_returning({"reads": []})
    result = await handle_turn(db=db, message="عندكم سبا؟", planner=planner,
                               answerer=_answerer("أيوه عندنا سبا كبير."))
    assert result["reply"] == CANNOT_CONFIRM


@pytest.mark.asyncio
async def test_a_dead_model_hands_the_turn_to_the_pipeline(db):
    """A model that never answered is an outage, not a grounding decision."""
    async def broken_planner(prompt, **kwargs):
        raise RuntimeError("model down")

    assert await handle_turn(db=db, message="اي فروعكم؟", planner=broken_planner,
                             answerer=_answerer("عندنا 8 فروع.")) is None

    async def junk_planner(prompt, **kwargs):
        return "مش عارف"

    assert await handle_turn(db=db, message="اي فروعكم؟", planner=junk_planner,
                             answerer=_answerer("عندنا 8 فروع.")) is None


@pytest.mark.asyncio
async def test_greeting_and_booking_are_left_to_the_pipeline(db):
    greeting = _planner_returning({"reads": [], "smalltalk": True})
    assert await handle_turn(db=db, message="السلام عليكم", planner=greeting) is None

    booking = _planner_returning({"reads": [], "handoff": "booking"})
    assert await handle_turn(db=db, message="عايزة أحجز", planner=booking) is None


@pytest.mark.asyncio
async def test_a_declined_turn_writes_no_messages(db):
    greeting = _planner_returning({"reads": [], "smalltalk": True})
    before = db.scalar(select(func.count()).select_from(ChatMessage))
    await handle_turn(db=db, message="السلام عليكم", planner=greeting)
    after = db.scalar(select(func.count()).select_from(ChatMessage))
    assert before == after


@pytest.mark.asyncio
async def test_answered_turn_writes_both_messages(db):
    planner = _planner_returning({"reads": [{"source": "hotels", "filters": {"city": "الغردقة"}}]})
    before = db.scalar(select(func.count()).select_from(ChatMessage))
    result = await handle_turn(db=db, message="فنادق الغردقة؟", planner=planner,
                               answerer=_answerer("عندنا فرع واحد في الغردقة."))
    after = db.scalar(select(func.count()).select_from(ChatMessage))
    assert after == before + 2
    assert result["read_plan"]["reads"][0]["source"] == "hotels"


# --------------------------------------------------------------------------- architecture guard


def test_the_orchestrator_has_no_question_type_router():
    import ast

    module = inspect.getmodule(handle_turn)
    tree = ast.parse(inspect.getsource(module))
    banned_modules = {
        "app.services.semantic_turn",
        "app.services.turn_understanding",
        "app.services.evidence_planner",
        "app.services.evidence_service",
        "app.services.room_ranking_service",
        "app.services.branch_comparison_service",
    }
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
    assert not (imported & banned_modules), imported & banned_modules

    called = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    for banned_call in ("decide_turn", "decide_turn_semantic", "plan_for_decision",
                        "plan_evidence", "gather_evidence"):
        assert banned_call not in called, banned_call


def test_evidence_render_is_bounded():
    rows = [{"name": f"Room {index}", "price": index} for index in range(400)]
    evidence = Evidence(results=(ReadResult(source="room_types", filters={}, rows=rows),))
    assert len(evidence.render(max_chars=500)) <= 560


def test_room_rows_carry_the_registered_features(db):
    """"مميزات الغرف" is only answerable if the features reach the model."""
    plan = ReadPlan(reads=(ReadRequest(source="room_types", filters={"city": "الإسكندرية"}),))
    evidence = execute_plan(db, plan)
    assert evidence.total_rows >= 1
    row = evidence.rows[0]
    assert row["features"], row
    assert row["description"], row
    assert row["hotel"] and row["name"]


@pytest.mark.parametrize("source", ["hotels", "room_types", "facilities", "policies", "restaurants"])
def test_every_source_can_be_filtered_by_city(db, source):
    """The city filter is resolved to hotels once, before the per-source query."""
    evidence = execute_plan(db, ReadPlan(reads=(ReadRequest(source=source, filters={"city": "شرم الشيخ"}),)))
    assert evidence.total_rows >= 1, evidence.results[0].note
    for row in evidence.rows:
        if row.get("city"):
            assert "شرم الشيخ" in row["city"]


def test_a_city_with_no_hotels_says_so_instead_of_inventing_rows(db):
    evidence = execute_plan(db, ReadPlan(reads=(ReadRequest(source="room_types", filters={"city": "أسوان"}),)))
    assert evidence.empty
    assert "أسوان" in evidence.results[0].note


@pytest.mark.asyncio
async def test_an_empty_plan_gets_one_retry_before_cannot_confirm(db):
    calls = {"n": 0}

    async def planner(prompt, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return json.dumps({"reads": [], "smalltalk": False}, ensure_ascii=False)
        assert "reads فاضية" in prompt
        return json.dumps({"reads": [{"source": "room_types",
                                      "filters": {"city": "الإسكندرية"}}]}, ensure_ascii=False)

    result = await handle_turn(db=db, message="مميزات غرف اسكندرية اي", planner=planner,
                               answerer=_answerer("غرف اسكندرية فيها سرير كينج وإطلالة."))
    assert calls["n"] == 2
    assert result["reply"] != CANNOT_CONFIRM
    assert result["read_plan"]["reads"][0]["source"] == "room_types"


@pytest.mark.asyncio
async def test_an_empty_plan_twice_is_still_cannot_confirm(db):
    async def planner(prompt, **kwargs):
        return json.dumps({"reads": [], "smalltalk": False}, ensure_ascii=False)

    result = await handle_turn(db=db, message="مميزات غرف اسكندرية اي", planner=planner,
                               answerer=_answerer("فيها جاكوزي."))
    assert result["reply"] == CANNOT_CONFIRM


# --------------------------------------------------------------------------- spelling

def test_fold_makes_arabic_spellings_comparable():
    assert _fold("الإسكندرية") == _fold("اسكندريه")
    assert _fold("الاسكندرية") == _fold("اسكندرية")
    assert _fold("شرم الشيخ") == _fold("شرم الشيخ")
    assert _fold("Alexandria") == _fold("alexandria")


@pytest.mark.parametrize("city", ["الإسكندرية", "اسكندرية", "الاسكندريه", "اسكندرية ", "alexandria", "Alexandria"])
def test_city_filter_matches_every_spelling(db, city):
    """The bug from her live log: the plan said "اسكندرية" and the stored city is "الإسكندرية"."""
    evidence = execute_plan(db, ReadPlan(reads=(ReadRequest(source="room_types", filters={"city": city}),)))
    assert evidence.total_rows >= 1, evidence.results[0].note


def test_city_filter_with_a_space_and_sharm(db):
    evidence = execute_plan(db, ReadPlan(reads=(ReadRequest(source="hotels", filters={"city": "شرم الشيخ"}),)))
    assert evidence.total_rows >= 1
    for row in evidence.rows:
        assert "شرم" in row["city"]


def test_english_city_matches_the_arabic_rows(db):
    arabic = execute_plan(db, ReadPlan(reads=(ReadRequest(source="hotels", filters={"city": "الغردقة"}),)))
    english = execute_plan(db, ReadPlan(reads=(ReadRequest(source="hotels", filters={"city": "Hurghada"}),)))
    assert arabic.total_rows == english.total_rows >= 1
    assert {row["name"] for row in arabic.rows} == {row["name"] for row in english.rows}


def test_hotel_name_filter_accepts_the_arabic_alias(db):
    evidence = execute_plan(db, ReadPlan(reads=(ReadRequest(source="room_types", filters={"hotel_name": "منتزه"}),)))
    assert evidence.total_rows >= 1, evidence.results[0].note
    assert all("Montaza" in row["hotel"] for row in evidence.rows)


def test_view_filter_accepts_an_arabic_word(db):
    evidence = execute_plan(db, ReadPlan(reads=(ReadRequest(
        source="room_types", filters={"city": "الإسكندرية", "view": "بحر"}),)))
    assert evidence.total_rows >= 1
    assert all("sea" in _fold(row["view"]) or "beach" in _fold(row["view"]) for row in evidence.rows)


def test_bed_filter_accepts_an_arabic_word(db):
    evidence = execute_plan(db, ReadPlan(reads=(ReadRequest(
        source="room_types", filters={"city": "الإسكندرية", "bed_kind": "كينج"}),)))
    assert evidence.total_rows >= 1
    assert all("king" in _fold(row["bed_type"]) for row in evidence.rows)


@pytest.mark.asyncio
async def test_the_exact_plan_from_her_live_log_now_reads_rows(db):
    """Regression for the real log line: room_types filtered by city "اسكندرية" returned nothing."""
    planner = _planner_returning({"reads": [{
        "source": "room_types",
        "filters": {"city": "اسكندرية"},
        "why": "للحصول على معلومات عن مميزات الغرف في اسكندرية",
    }]})

    async def answerer(prompt, **kwargs):
        name = re.search(r"name=([^|\n]+)", prompt)
        assert name, prompt[:200]
        return f"{name.group(1).strip()} فيها واي فاي وخزنة."

    result = await handle_turn(db=db, message="ميزات غرف اسكندرية اي", planner=planner, answerer=answerer)
    assert result["evidence"][0]["count"] >= 1
    assert result["reply"] != CANNOT_CONFIRM
