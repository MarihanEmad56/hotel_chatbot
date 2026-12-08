"""Explains what room features mean ("Walk-In Shower", "Kitchenette", "Connecting Rooms"...).

The explanations are stored in the database (room_features.name_ar / description_ar and the English
description), so the bot explains from data instead of guessing. Features the customer pasted into the
chat are matched by name; otherwise the features of the rooms just discussed are explained.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import RoomFeature, RoomType
from app.services.conversation_understanding import fold

# English feature name -> Arabic name; refreshed from the database whenever the glossary is loaded
FEATURE_AR_BY_NAME: dict[str, str] = {}

_VERB = re.compile(
    r"اشرح|شرح|وضح|فسر|يعني\s+(?:ايه|اي)|معني|معنى|مش\s+فاهم|مش\s+فاهمه|مفهمتش|"
    r"\bexplain\b|\bwhat\s+(?:does|do)\b.*\bmean\b|\bwhat\s+is\b|\bwhat\s+are\b|\bdon'?t\s+understand\b",
    re.IGNORECASE,
)
# "explain what they MEAN" (as opposed to "list/translate the features", which the room reply handles)
_MEANING = re.compile(
    r"مش\s+فاهم|مش\s+فاهمه|مفهمتش|مفهمش|يعني\s+(?:ايه|اي)|معني|معنى|بتعمل\s+ايه|"
    r"\bwhat\s+(?:does|do)\b.*\bmean\b|\bdon'?t\s+understand\b|\bwhat\s+is\s+(?:a|an|the)\b",
    re.IGNORECASE,
)
_SUBJECT = re.compile(r"مميزات|ميزه|ميزة|خصائص|المزايا|مزايا|features?|amenit(?:y|ies)", re.IGNORECASE)


def load_glossary(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(RoomFeature).where(RoomFeature.is_active.is_(True))).all()
    glossary = [{
        "code": r.code, "name": r.name, "name_ar": r.name_ar,
        "description": r.description, "description_ar": r.description_ar,
    } for r in rows]
    FEATURE_AR_BY_NAME.clear()
    FEATURE_AR_BY_NAME.update({g["name"]: g["name_ar"] for g in glossary if g["name_ar"]})
    return glossary


def is_feature_explanation_request(message: str) -> bool:
    text = fold(message)
    return bool(_VERB.search(message or "") or _VERB.search(text)) and bool(_SUBJECT.search(text) or _SUBJECT.search(message or ""))


def find_features_in_text(glossary: list[dict[str, Any]], message: str) -> list[dict[str, Any]]:
    """Features whose English or Arabic name appears in the message (longest names first)."""
    lowered = (message or "").casefold()
    folded = fold(message)
    found: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for item in sorted(glossary, key=lambda g: -len(g["name"])):
        english = item["name"].casefold()
        arabic = fold(item["name_ar"]) if item.get("name_ar") else ""
        if (re.search(rf"(?<![a-z]){re.escape(english)}(?![a-z])", lowered)) or (arabic and arabic in folded):
            if item["name"] not in seen_names:
                seen_names.add(item["name"])
                found.append(item)
    return found


def features_of_rooms(db: Session, room_ids: list[int], glossary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_name = {g["name"]: g for g in glossary}
    names: list[str] = []
    for room in db.scalars(select(RoomType).where(RoomType.id.in_(room_ids))).all():
        for link in getattr(room, "feature_links", None) or []:
            feature = getattr(link, "feature", None)
            if getattr(link, "is_available", False) and feature is not None and feature.name not in names:
                names.append(feature.name)
    return [by_name[n] for n in names if n in by_name]


def explain_features_reply(features: list[dict[str, Any]], language: str) -> str:
    arabic = language == "Arabic"
    if not features:
        return ""
    lines = ["ده شرح المميزات اللي سألت عنها:" if arabic else "Here is what these features mean:"]
    for item in features[:30]:
        if arabic:
            title = f"{item['name']} — {item['name_ar']}" if item.get("name_ar") else item["name"]
            body = item.get("description_ar") or item.get("description") or ""
        else:
            title = item["name"]
            body = item.get("description") or ""
        lines.append(f"• {title}: {body}".rstrip(": "))
    lines.append(
        "تحب أشرحلك مميزات غرفة تانية ولا أقارن بين الغرف؟" if arabic
        else "Want me to explain another room's features or compare the rooms?"
    )
    return "\n".join(lines)


def ask_which_room(language: str) -> str:
    return (
        "تقصد مميزات أنهي غرفة؟ اكتبلي اسم الغرفة (أو انسخ المميزات اللي مش فاهمها) وأنا أشرحها."
        if language == "Arabic" else
        "Which room's features do you mean? Send the room name (or paste the features) and I'll explain them."
    )


def maybe_explain_features(db: Session, message: str, language: str, booking_context: dict[str, Any]) -> str | None:
    glossary = load_glossary(db)
    mentioned = find_features_in_text(glossary, message)
    asked = is_feature_explanation_request(message)
    meaning = bool(_MEANING.search(message or "") or _MEANING.search(fold(message)))
    if len(mentioned) >= 2 or (mentioned and asked):
        return explain_features_reply(mentioned, language)
    ids = list(booking_context.get("last_room_type_ids") or [])
    if booking_context.get("current_room_type_id"):
        ids = [booking_context["current_room_type_id"]]
    wants_translation = bool(re.search(r"بالعربي|بالعربى|بالعربيه|in\s+arabic", message or "", re.IGNORECASE))
    # "explain the features" right after rooms were listed means "explain what they mean"
    # ("... بالعربي" asks for the per-room list instead, which the room reply produces).
    if not (asked and (meaning or (ids and not wants_translation))):
        return None
    if ids:
        features = features_of_rooms(db, ids, glossary)
        if features:
            return explain_features_reply(features, language)
    return ask_which_room(language)
