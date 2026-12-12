
"""Regression tests for the behaviours seen in the real browser.

The older tests monkeypatch ``classify_customer_message`` and ``try_generate_grounded_reply``,
i.e. exactly the two things that fail in the browser when the model is slow/unavailable.
These tests do NOT patch them: the language model is simply unreachable, which is the
worst case the real chat has to survive.
"""

import asyncio
from types import SimpleNamespace as R

import pytest
from fastapi.testclient import TestClient

from app.database.session import get_db
from app.main import app
from app.services import humanizer_service
from app.services.conversation_understanding import (
    RoomRequirements,
    detect_social_act,
    format_room_match_reply,
    looks_like_arabizi,
    parse_bed_info,
    parse_room_requirements,
    resolve_ordinal,
    search_rooms_by_requirements,
)


@pytest.fixture(autouse=True)
def model_unreachable(monkeypatch):
    async def down(**kwargs):
        raise ConnectionError("model unavailable")

    monkeypatch.setattr("app.services.llm_service.generate_response", down)
    monkeypatch.setattr("app.services.chat_guard_service.generate_response", down)
    monkeypatch.setattr("app.services.llm_response_service.generate_response", down)
    monkeypatch.setattr("app.services.humanizer_service.generate_response", down)


@pytest.fixture
def client(db):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


def _say(client, text, conversation_id=None):
    response = client.post("/chat/", json={"message": text, "conversation_id": conversation_id})
    assert response.status_code == 200, response.text
    return response.json()["reply"], response.json()["conversation_id"]


# --- greetings / thanks are not room searches ------------------------------------

@pytest.mark.parametrize("text,act", [
    ("شكرا", "thanks"), ("شكراً ليك يا باشا", "thanks"), ("مرسي اوي", "thanks"), ("Thanks a lot!", "thanks"),
    ("اهلا", "greeting"), ("السلام عليكم", "greeting"), ("hello", "greeting"), ("ازيك", "how_are_you"),
    ("مع السلامة", "goodbye"),
])
def test_social_messages_are_detected(text, act):
    assert detect_social_act(text) == act


@pytest.mark.parametrize("text", [
    "تمام، عايز اوضة",
    "ok, I want a room",
    "عايز اوضة",
    "شكرا، طب والأسعار كام؟",
    "اهلا عايز اوضة لـ 4 افراد",
    "ايه الفرق بين الغرف",
])
def test_real_requests_are_not_social(text):
    assert detect_social_act(text) is None


def test_thanks_in_a_hotel_conversation_gets_a_human_reply_not_a_room_list(client):
    _, cid = _say(client, "Tell me about Rixos Montaza Alexandria")
    reply, _ = _say(client, "شكرا", cid)
    assert "Two Bedroom" not in reply and "EGP" not in reply and "غرف" not in reply.split("\n")[0][:0]
    assert len(reply) < 160


# --- beds vs bedrooms vs maximum capacity -----------------------------------------

def test_beds_bedrooms_and_capacity_are_parsed_separately():
    assert parse_room_requirements("عايز اوضة بسريرين لـ 4 افراد").to_dict() == {"beds": 2, "guests": 4}
    assert parse_room_requirements("اوضة غرفتين نوم").to_dict() == {"bedrooms": 2}
    assert parse_room_requirements("two bedrooms for 5 guests").to_dict() == {"bedrooms": 2, "guests": 5}
    assert parse_room_requirements("احنا 2 بالغين و 2 اطفال").guests == 4
    assert parse_room_requirements("اوضه بمسبح خاص").private_pool is True


@pytest.mark.parametrize(
    "message",
    [
        "عايزة غرفة ليا أنا بس.",
        "أنا مسافرة لوحدي.",
        "محتاجة أوضة لفرد واحد.",
        "إحنا شخص واحد.",
        "غرفة تكفيني أنا بس.",
        "I need a room just for myself.",
        "I'm travelling alone.",
        "One person, please.",
    ],
)
def test_solo_guest_meaning_sets_only_guest_count(message):
    requirements = parse_room_requirements(message)
    assert requirements.to_dict() == {"guests": 1}


def test_solo_followup_changes_only_guest_count_and_keeps_previous_room_filters():
    from app.services.chat_service import is_spec_followup

    previous = RoomRequirements(beds=2, bedrooms=1, view="garden", private_pool=True)
    followup = "أنا لوحدي"
    assert is_spec_followup(followup)

    updated = parse_room_requirements(followup).merged_over(previous)

    assert updated.to_dict() == {
        "beds": 2,
        "bedrooms": 1,
        "guests": 1,
        "view": "garden",
        "private_pool": True,
    }


def test_bed_count_is_read_from_the_stored_bed_layout():
    assert parse_bed_info("2 Twin Beds").count == 2
    assert parse_bed_info("1 King Bed").count == 1
    assert parse_bed_info("1 King Bed in Main Bedroom and Twin Beds in Second Bedroom", 2).count == 3


def _rooms():
    return [
        R(id=1, name="Deluxe Sea View", name_ar=None, bedroom_count=1, bed_type="1 King Bed", max_adults=3, max_children=1,
          max_occupancy=4, room_size_sqm=42, view_type="Sea View", has_private_pool=False, pool_access_type=None),
        R(id=2, name="Two Bedroom Suite", name_ar=None, bedroom_count=2,
          bed_type="1 King Bed in Main Bedroom and Twin Beds in Second Bedroom", max_adults=5, max_children=2,
          max_occupancy=7, room_size_sqm=78, view_type="Garden View", has_private_pool=False, pool_access_type=None),
    ]


def test_capacity_is_not_confused_with_beds_or_bedrooms():
    outcome = search_rooms_by_requirements(_rooms(), RoomRequirements(guests=6))
    assert [m.room.name for m in outcome.exact] == ["Two Bedroom Suite"]
    outcome = search_rooms_by_requirements(_rooms(), RoomRequirements(bedrooms=2))
    assert [m.room.name for m in outcome.exact] == ["Two Bedroom Suite"]


def test_no_exact_match_explains_the_closest_rooms_instead_of_saying_we_have_none():
    outcome = search_rooms_by_requirements(_rooms(), RoomRequirements(bedrooms=4))
    assert not outcome.exact and outcome.near
    reply = format_room_match_reply(outcome, "Rixos Test", "Arabic")
    assert "أقرب" in reply and "الفرق" in reply and "Two Bedroom Suite" in reply


def test_arabic_reply_does_not_leak_english_bed_wording():
    outcome = search_rooms_by_requirements(_rooms(), RoomRequirements(bedrooms=2))
    reply = format_room_match_reply(outcome, "ريكسوس", "Arabic")
    assert "King Bed" not in reply and "Twin Beds" not in reply


# --- real chat path (model down) ---------------------------------------------------

def test_spec_request_without_a_hotel_searches_every_branch(client):
    reply, cid = _say(client, "عايز اوضة بسريرين لـ 4 افراد")
    assert "أي فندق" not in reply  # not the old "which hotel do you mean?" dead end
    assert "الفرق" in reply or "لقيت" in reply


def test_short_followup_keeps_previous_criteria(client):
    _, cid = _say(client, "Tell me about Rixos Montaza Alexandria")
    first, cid = _say(client, "عايز اوضة غرفتين نوم", cid)
    second, cid = _say(client, "طب ولو لـ 6 افراد؟", cid)
    assert "Two Bedroom Bungalow" in first and "Two Bedroom Bungalow" in second
    assert "سعة 6" in second


def test_egyptian_best_room_is_not_treated_as_best_hotel(client):
    from app.services.chat_service import is_hotel_recommendation_request

    assert not is_hotel_recommendation_request("ايه احسن اوضة لشخص واحد؟")
    assert is_hotel_recommendation_request("ايه احسن فرع في شرم الشيخ؟")


def test_branch_recommendation_uses_the_customers_priorities(client):
    reply, cid = _say(client, "ايه احسن فرع في شرم الشيخ لعيلة؟")
    assert "عيلة" in reply and "أرشحلك" in reply
    why, _ = _say(client, "ليه؟", cid)
    assert "رشّحت" in why


# --- misc ------------------------------------------------------------------------

def test_arabizi_and_ordinals():
    assert looks_like_arabizi("3ayez ghorfa le 4 afrad")
    assert not looks_like_arabizi("I want a room for two")
    assert resolve_ordinal("التانية", 3) == 1
    assert resolve_ordinal("الفندق التاني", 3) is None


def test_polish_never_changes_numbers_or_names(monkeypatch):
    monkeypatch.setenv("LLM_REPLY_MODE", "polish")
    draft = "• Two Bedroom Suite: 2 غرف نوم | 78 م²"

    async def tampered(**kwargs):
        return "الغرفة Two Bedroom Suite فيها 3 غرف نوم و 78 م²"

    monkeypatch.setattr(humanizer_service, "generate_response", tampered)
    out = asyncio.run(humanizer_service.polish_reply(draft, "q", "Arabic", ["Two Bedroom Suite"]))
    assert out == draft

    async def faithful(**kwargs):
        return "عندك Two Bedroom Suite بـ 2 غرف نوم ومساحة 78 م²"

    monkeypatch.setattr(humanizer_service, "generate_response", faithful)
    out = asyncio.run(humanizer_service.polish_reply(draft, "q", "Arabic", ["Two Bedroom Suite"]))
    assert out.startswith("عندك")


# --- the bot must never let a small model write or invent text by default --------------

def test_default_mode_never_calls_the_model_for_replies(client, monkeypatch):
    calls = []

    async def spy(**kwargs):
        calls.append(kwargs.get("system_message", "")[:30])
        raise ConnectionError("down")

    for target in ("app.services.llm_response_service.generate_response", "app.services.humanizer_service.generate_response"):
        monkeypatch.setattr(target, spy)
    reply, cid = _say(client, "السلام عليكم")
    assert reply.startswith("وعليكم السلام")
    _say(client, "ازيك", cid)
    assert calls == []  # greetings are curated text, not model output


def test_unsupported_criteria_are_admitted_not_invented(client):
    reply, _ = _say(client, "ايه احسن فرع من حيث النضافة؟")
    assert "النضافة" in reply and "مش مسجلة" in reply


def test_booking_request_is_guided_not_answered_with_a_hotel_card(client):
    _, cid = _say(client, "Tell me about Rixos Sharm El Sheikh")
    reply, _ = _say(client, "عايز احجز", cid)
    assert "تاريخ الوصول" in reply and "عدد الأفراد" in reply


def test_policy_and_restaurant_questions_use_registered_data(client):
    _, cid = _say(client, "Tell me about Rixos Radamis Sharm El Sheikh")
    pets, cid = _say(client, "بتقبلوا حيوانات اليفة؟", cid)
    assert "غير مسموح" in pets and "Pets" not in pets
    restaurants, _ = _say(client, "في مطاعم؟", cid)
    assert "Blue Planet Kitchen" in restaurants and "مطعم طوال اليوم" in restaurants


def test_two_facilities_in_one_question_are_both_answered(client):
    _, cid = _say(client, "Tell me about Rixos Radamis Sharm El Sheikh")
    reply, _ = _say(client, "في جيم وسبا؟", cid)
    assert "صالة رياضية" in reply and "سبا" in reply


def test_arabic_room_names_have_correct_word_order():
    from app.services.arabic_names import arabic_room_name

    assert arabic_room_name("Deluxe Suite Sea View") == "جناح ديلوكس بإطلالة بحرية"
    assert arabic_room_name("Family Pool Villa") == "فيلا عائلية بمسبح"
    assert arabic_room_name("Two Bedroom Bungalow") == "بنجالو بغرفتي نوم"


# --- regressions from the user's pasted conversation ---------------------------------------

def test_club_prive_in_arabic_is_not_confused_with_rixos_sharm(db):
    from app.services.chat_service import find_hotel_in_message

    assert find_hotel_in_message(db, "هنا كلوب بريفيه باي ريكسوس شرم الشيخ").name.startswith("Club")
    assert find_hotel_in_message(db, "كلوب بريفيه").name.startswith("Club")
    assert find_hotel_in_message(db, "ريكسوس شرم الشيخ").name == "Rixos Sharm El Sheikh"


def test_because_is_not_dinner(client):
    reply, _ = _say(client, "ريكسوس راداميس")
    reply, _ = _say(client, "اشرح المميزات عشان مش فاهمة", _)
    assert "خطط الوجبات" not in reply


def test_pasted_feature_list_is_explained_not_treated_as_a_hotel_name(client):
    reply, _ = _say(client, "اشرح المميزات دي  المميزات: Garden View, Smart Television, Walk-In Shower, Kitchenette, Connecting Rooms")
    assert "سأل" in reply or "ده شرح" in reply
    assert "تلفزيون ذكي" in reply and "دش واسع" in reply and "مطبخ صغير" in reply
    assert "هل تقصد أحد هذين" not in reply


def test_room_name_from_another_hotel_is_not_answered_with_the_wrong_rooms(client):
    _, cid = _say(client, "كلوب بريفيه باي ريكسوس شرم الشيخ")
    reply, _ = _say(client, "Two Bedroom Family Suite", cid)
    assert "مفيش نوع غرفة" in reply and "ريكسوس شرم الشيخ" in reply


def test_bare_english_name_in_an_arabic_chat_gets_an_arabic_reply(client):
    _, cid = _say(client, "كلوب بريفيه باي ريكسوس شرم الشيخ")
    reply, _ = _say(client, "Two Bedroom Pool Villa", cid)
    assert any("\u0600" <= ch <= "\u06ff" for ch in reply)


def test_facilities_always_have_arabic_names(client):
    _, cid = _say(client, "ريكسوس شرم الشيخ")
    reply, _ = _say(client, "ايه المرافق اللي عندكم؟", cid)
    assert "مرفق الفندق" not in reply
