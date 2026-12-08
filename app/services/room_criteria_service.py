"""Extract natural-language room preferences and evaluate them against records.

The language model only turns a guest utterance into a small validated filter
object. This module owns context updates, schema validation and factual matching;
it never lets model-generated room facts reach a customer.
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import Boolean, Integer, Numeric, SmallInteger, String, Text

from app.database.models import RoomType
from app.services.fuzzy_matching_service import normalize_search_text
from app.services.llm_service import generate_response
from app.services.room_search_service import search_rooms


CRITERIA_SYSTEM_MESSAGE = """
Extract every independent room preference from the customer's latest message.
Understand Egyptian Arabic, Modern Standard Arabic, and English, including casual
spelling. Never omit a clearly stated constraint merely because another constraint
is easier to map. Return only JSON with exactly: mode, criteria, remove_fields,
ambiguous, clarification.
mode is ADD when the guest adds preferences to existing filters, REPLACE when the
guest changes the requested room, REMOVE when they ask to drop a filter, or NONE
when no room-search preference is expressed. Do not treat bedroom count as bed count.
King is one bed; twin beds are two separate beds. Never infer a database fact.
Map only to the allowed fields and operators supplied by the application. For
unknown requested values use the closest canonical database value only when clear;
otherwise set ambiguous and ask one short clarification. criteria is a list of
{field, operator, value, label}; operators are eq, contains, gte, lte. For a request
Any stated quantity of physical beds, including one bed or a single bed, uses the
virtual field bed_count with the requested quantity. A stated bed style (king,
queen, twin, or single) uses bed_type; do not substitute style for count or infer
bedroom_count from bed_count. For example, a room request specifying both one bed
and a sea view must produce both a bed_count criterion and a view_type criterion.
Use feature_text only for a named amenity that has no dedicated field. Do not return
hotel, date, or price filters.
"""

CRITERIA_AUDIT_SYSTEM_MESSAGE = """
Audit the message against the proposed structured room criteria. Identify every
clearly expressed room requirement or preference that the proposal missed. Return
only JSON with one key, criteria, containing missing {field, operator, value,
label} objects. Return an empty list when the proposal covers the message. Do not
repeat criteria already represented, infer unstated requirements, treat a bedroom
as a bed, or include hotel, date, or price filters. Use only the allowed fields
and operators in the supplied payload. A physical bed quantity is bed_count; a
style such as king or twin is bed_type. A view such as sea view is view_type.
"""


OPERATORS = {"eq", "contains", "gte", "lte"}
VIRTUAL_FIELDS = {"feature_text", "bed_count"}
NON_SEARCH_FIELDS = {
    "id", "property_id", "name", "name_ar", "base_price",
    "base_price_currency_code", "base_price_source", "base_price_data_status",
    "base_price_verified_at", "data_status", "data_source_reference", "verified_at",
    "is_active",
}


def _column_kind(column) -> str | None:
    sql_type = column.type
    if isinstance(sql_type, Boolean):
        return "boolean"
    if isinstance(sql_type, (Integer, SmallInteger)):
        return "integer"
    if isinstance(sql_type, Numeric):
        return "number"
    if isinstance(sql_type, (String, Text)):
        return "text"
    try:
        if column.type.python_type in {list, dict}:
            return "list or text"
    except (AttributeError, NotImplementedError):
        pass
    return None


SEARCHABLE_COLUMN_KINDS = {
    column.name: _column_kind(column)
    for column in RoomType.__table__.columns
    if column.name not in NON_SEARCH_FIELDS and _column_kind(column) is not None
}
SEARCHABLE_FIELDS = set(SEARCHABLE_COLUMN_KINDS) | VIRTUAL_FIELDS


CRITERIA_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "mode": {"type": "string", "enum": ["ADD", "REPLACE", "REMOVE", "NONE"]},
        "criteria": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string", "enum": sorted(SEARCHABLE_FIELDS)},
                    "operator": {"type": "string", "enum": sorted(OPERATORS)},
                    "value": {"anyOf": [{"type": "string"}, {"type": "number"}, {"type": "boolean"}]},
                    "label": {"type": "string"},
                },
                "required": ["field", "operator", "value", "label"],
                "additionalProperties": False,
            },
        },
        "remove_fields": {"type": "array", "items": {"type": "string", "enum": sorted(SEARCHABLE_FIELDS)}},
        "ambiguous": {"type": "boolean"},
        "clarification": {"type": "string"},
    },
    "required": ["mode", "criteria", "remove_fields", "ambiguous", "clarification"],
    "additionalProperties": False,
}

CRITERIA_AUDIT_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {"criteria": CRITERIA_RESPONSE_SCHEMA["properties"]["criteria"]},
    "required": ["criteria"],
    "additionalProperties": False,
}


def _schema_description() -> dict[str, str]:
    result = dict(SEARCHABLE_COLUMN_KINDS)
    result["feature_text"] = "text from confirmed features and amenities"
    result["bed_count"] = "number of physical beds, derived only from bed_type text"
    return result


def _valid_criterion(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    field = raw.get("field")
    operator = raw.get("operator")
    value = raw.get("value")
    if field not in SEARCHABLE_FIELDS or operator not in OPERATORS or value is None:
        return None
    column_kind = SEARCHABLE_COLUMN_KINDS.get(field)
    if column_kind in {"integer", "number"} or field == "bed_count":
        if operator not in {"eq", "gte", "lte"}:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if column_kind == "integer" or field == "bed_count":
            if int(value) != value:
                return None
            value = int(value)
        else:
            value = float(value)
        if value < 0:
            return None
        if field in {"bedroom_count", "bathroom_count", "bed_count"} and value == 0:
            return None
        if field == "room_size_sqm" and value <= 0:
            return None
    elif field in {"has_balcony", "has_terrace", "has_living_area", "has_dining_area",
                   "has_kitchenette", "has_private_pool"}:
        if not isinstance(value, bool):
            return None
    elif not isinstance(value, str):
        return None
    if field in {"has_balcony", "has_terrace", "has_living_area", "has_dining_area",
                 "has_kitchenette", "has_private_pool"} and operator != "eq":
        return None
    label = raw.get("label")
    if not isinstance(label, str) or not label.strip():
        label = field.replace("_", " ")
    return {"field": field, "operator": operator, "value": value, "label": label[:80]}


def _merge_criteria(existing: list[dict], updates: list[dict], mode: str) -> list[dict]:
    if mode == "REPLACE":
        base = []
    else:
        base = list(existing or [])
    if mode == "REMOVE":
        fields = {item["field"] for item in updates}
        return [item for item in base if item.get("field") not in fields]
    for item in updates:
        # A new value for the same attribute replaces the old value; unrelated
        # attributes remain conjunctive, as guests expect from follow-ups.
        base = [old for old in base if old.get("field") != item["field"]]
        base.append(item)
    return base


async def extract_room_criteria(
    message: str,
    existing_criteria: list[dict] | None = None,
    available_values: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Convert a guest request to validated structured criteria; fail closed."""
    prompt = {
        "allowed_fields_and_types": _schema_description(),
        "available_database_values": available_values or {},
        "existing_room_criteria": existing_criteria or [],
        "latest_customer_message": message,
    }
    try:
        raw = json.loads(await generate_response(
            prompt=json.dumps(prompt, ensure_ascii=False),
            system_message=CRITERIA_SYSTEM_MESSAGE,
            response_format=CRITERIA_RESPONSE_SCHEMA,
            temperature=0.35,
            max_tokens=128,
            purpose="room_criteria_extraction",
        ))
        if not isinstance(raw, dict):
            return {"status": "invalid", "criteria": existing_criteria or []}
        mode = raw.get("mode")
        if mode not in {"ADD", "REPLACE", "REMOVE", "NONE"}:
            return {"status": "invalid", "criteria": existing_criteria or []}
        parsed = [item for item in (_valid_criterion(value) for value in raw.get("criteria", [])) if item]
        if mode in {"ADD", "REPLACE"} and parsed:
            # A short semantic coverage pass catches constraints omitted by a
            # small local model without adding phrase-to-filter rules.
            audit_payload = {
                "allowed_fields_and_types": _schema_description(),
                "available_database_values": available_values or {},
                "proposed_criteria": parsed,
                "latest_customer_message": message,
            }
            try:
                audit = json.loads(await generate_response(
                    prompt=json.dumps(audit_payload, ensure_ascii=False),
                    system_message=CRITERIA_AUDIT_SYSTEM_MESSAGE,
                    response_format=CRITERIA_AUDIT_RESPONSE_SCHEMA,
                    temperature=0.35,
                    max_tokens=96,
                    purpose="room_criteria_audit",
                ))
                missing = [
                    item for item in
                    (_valid_criterion(value) for value in audit.get("criteria", []))
                    if item
                ] if isinstance(audit, dict) else []
                known = {(item["field"], item["operator"], str(item["value"])) for item in parsed}
                parsed.extend(
                    item for item in missing
                    if (item["field"], item["operator"], str(item["value"])) not in known
                )
            except Exception:
                # Retain the valid primary extraction if the optional audit
                # request fails or returns malformed JSON.
                pass
        remove_fields = raw.get("remove_fields") or []
        if mode == "REMOVE":
            parsed.extend({"field": field, "operator": "eq", "value": "__remove__", "label": field}
                          for field in remove_fields if field in SEARCHABLE_FIELDS)
        combined = _merge_criteria(existing_criteria or [], parsed, mode)
        ambiguous = bool(raw.get("ambiguous"))
        clarification = raw.get("clarification")
        return {
            "status": "ambiguous" if ambiguous else "ok",
            "criteria": combined,
            "clarification": clarification if isinstance(clarification, str) else None,
            "has_new_criteria": bool(parsed),
        }
    except Exception:
        return {"status": "failed", "criteria": existing_criteria or []}


def _physical_bed_count(bed_type: Any) -> int | None:
    """Parse counts only when the stored bed description supports them."""
    text = normalize_search_text(str(bed_type or ""))
    if not text:
        return None
    total = 0
    found = False
    for match in re.finditer(r"(?:(\d+)\s+)?(king|queen|twin|single)\s+beds?\b", text):
        quantity = int(match.group(1)) if match.group(1) else (2 if match.group(2) == "twin" else 1)
        total += quantity
        found = True
    return total if found else None


def _room_feature_text(room) -> str:
    values = []
    for field in SEARCHABLE_FIELDS - VIRTUAL_FIELDS:
        if field in {"base_price", "base_price_currency_code", "data_status"}:
            continue
        value = getattr(room, field, None)
        if value is None or value is False:
            continue
        if isinstance(value, (list, tuple)):
            values.extend(str(part) for part in value if part)
        elif value is True:
            values.append(field.replace("_", " "))
        else:
            values.append(str(value))
    for link in getattr(room, "feature_links", []) or []:
        feature = getattr(link, "feature", None)
        if link.is_available and feature and feature.is_active:
            values.extend(str(getattr(feature, key, "") or "") for key in ("name", "code", "description"))
    return normalize_search_text(" ".join(values))


def _criterion_result(room, criterion: dict) -> str:
    field, op, wanted = criterion["field"], criterion["operator"], criterion["value"]
    if field == "bed_count":
        actual = _physical_bed_count(getattr(room, "bed_type", None))
    elif field == "feature_text":
        actual = _room_feature_text(room)
    else:
        actual = getattr(room, field, None)
        if field == "has_private_pool" and actual is None:
            access = getattr(room, "pool_access_type", None)
            if access in {"PRIVATE_POOL", "SWIM_UP_SHARED", "SHARED_POOL_ACCESS"}:
                actual = access == "PRIVATE_POOL"
        if actual is None and field in {"has_balcony", "has_terrace", "has_living_area",
                                        "has_dining_area", "has_kitchenette", "has_private_pool"}:
            evidence_terms = {
                "has_balcony": ("balcony",),
                "has_terrace": ("terrace",),
                "has_living_area": ("living area", "living room"),
                "has_dining_area": ("dining area", "dining room"),
                "has_kitchenette": ("kitchenette",),
                "has_private_pool": ("private pool", "private swimming pool"),
            }[field]
            text = _room_feature_text(room)
            if any(normalize_search_text(term) in text for term in evidence_terms):
                actual = True
        if actual is None and field in {"view_type", "bed_type"}:
            text = _room_feature_text(room)
            requested = normalize_search_text(str(wanted))
            tokens = {"king", "queen", "twin", "single"}
            requested_beds = set(requested.split()) & tokens
            if field == "bed_type" and requested_beds and requested_beds & set(text.split()):
                actual = str(wanted)
            elif field == "view_type" and requested and requested in text:
                actual = str(wanted)
    if actual is None:
        return "unknown"
    if isinstance(actual, bool):
        if op != "eq":
            return "mismatch"
        return "match" if actual is wanted else "mismatch"
    if isinstance(actual, (int, float)):
        try:
            target = float(wanted)
        except (TypeError, ValueError):
            return "mismatch"
        number = float(actual)
        matched = number == target if op == "eq" else number >= target if op == "gte" else number <= target if op == "lte" else False
        return "match" if matched else "mismatch"
    actual_text = normalize_search_text(str(actual))
    wanted_text = normalize_search_text(str(wanted))
    if not actual_text:
        return "unknown"
    if op == "eq":
        # Exact categorical matching prevents King/Twin and view categories
        # from becoming interchangeable through loose substring matching.
        matched = actual_text == wanted_text
        if field == "view_type":
            matched = actual_text == wanted_text or bool(wanted_text and wanted_text in actual_text)
        elif field == "bed_type":
            bed_terms = {"king", "queen", "twin", "single"}
            requested_bed = set(wanted_text.split()) & bed_terms
            matched = actual_text == wanted_text or bool(requested_bed & (set(actual_text.split()) & bed_terms))
    elif op == "contains":
        matched = wanted_text in actual_text
    else:
        return "mismatch"
    return "match" if matched else "mismatch"


def evaluate_room_criteria(rooms: list, criteria: list[dict]) -> dict[str, list]:
    confirmed, uncertain, alternatives = [], [], []
    for room in rooms:
        outcomes = [_criterion_result(room, item) for item in criteria]
        if outcomes and all(value == "match" for value in outcomes):
            confirmed.append(room)
        elif "mismatch" not in outcomes:
            uncertain.append(room)
        else:
            alternatives.append(room)
    return {"matches": confirmed, "unknown": uncertain, "alternatives": alternatives}


def search_room_criteria(
    db,
    criteria: list[dict],
    hotel_id: int | None = None,
    city_id: int | None = None,
) -> dict[str, list]:
    """Load every active room record from PostgreSQL, then apply all filters.

    ``search_rooms`` has a deliberately bounded page size. Continue paging until
    the database returns a short page so large catalogs cannot silently lose
    matches at the old 100-room boundary.
    """
    page_size = 100
    offset = 0
    rooms = []
    while True:
        records = search_rooms(
            db=db, hotel_id=hotel_id, city_id=city_id,
            limit=page_size, offset=offset,
        )
        rooms.extend(row["room_type"] for row in records)
        if len(records) < page_size:
            break
        offset += page_size
    return evaluate_room_criteria(rooms, criteria)


def looks_like_room_criteria_request(message: str, rooms: list) -> bool:
    """Broad eligibility gate; actual criteria and meaning come from the LLM."""
    text = normalize_search_text(message)
    if not text:
        return False
    if re.search(r"\d|\b(?:one|two|three|four|five|single|double)\b|[\u0660-\u0669]", text):
        return True
    if re.search(r"\b(?:want|need|looking for|with|has|have|should have|must have|prefer|like|fit|accommodate|includes?|features?|comes? with|accessible|smoking)\b|"
                 r"\u0639\u0627\u064a\u0632(?:\u0629|\u0647)?|\u0645\u062d\u062a\u0627\u062c|\u0645\u062d\u062a\u0627\u062c\u064a\u0646|\u0645\u0645\u0643\u0646|\u0628\u0633\u0631\u064a\u0631|\u0628\u0625\u0637\u0644\u0627\u0644\u0629|\u0641\u064a\u0647\u0627|\u064a\u0643\u0648\u0646|\u0639\u0627\u0648\u0632(?:\u0629|\u0647)?|\u064a\u0646\u0627\u0633\u0628|\u064a\u0633\u0627\u0639\u062f", text):
        return True
    if re.search(r"\b(?:balcon(?:y|ies)|terrace|twin|king|queen|single|beds?|bedrooms?|bathrooms?|sea|garden|pool|kitchenette|adults?|children|sqm|square meters?|larger|bigger|spacious|size)\b|"
                 r"\u0634\u0631\u0641\u0629|\u062a\u0631\u0627\u0633|\u062a\u0648\u064a\u0646|\u0633\u0631\u064a\u0631|\u062d\u0645\u0627\u0645|\u0628\u062d\u0631|\u062d\u062f\u064a\u0642\u0629|\u0645\u0633\u0628\u062d|\u0645\u0637\u0628\u062e|\u0628\u0644\u0643\u0648\u0646\u0629", text):
        return True
    for room in rooms:
        for field in SEARCHABLE_FIELDS - VIRTUAL_FIELDS:
            value = getattr(room, field, None)
            normalized_value = normalize_search_text(value) if isinstance(value, str) else ""
            if normalized_value in {"room", "rooms", "suite", "suites", "hotel", "standard", "deluxe"}:
                continue
            if len(normalized_value) > 2:
                if f" {normalized_value} " in f" {text} ":
                    return True
        if re.search(r"\b(?:balcon(?:y|ies)|terrace|twin|king|queen|single|beds?|bedrooms?|bathrooms?|sea|garden|pool|kitchenette|adults?|children|sqm|square meters?)\b|"
                     r"\u0634\u0631\u0641\u0629|\u062a\u0631\u0627\u0633|\u062a\u0648\u064a\u0646|\u0633\u0631\u064a\u0631|\u062d\u0645\u0627\u0645|\u0628\u062d\u0631|\u062d\u062f\u064a\u0642\u0629|\u0645\u0633\u0628\u062d|\u0645\u0637\u0628\u062e|\u0628\u0644\u0643\u0648\u0646\u0629", text):
            return True
    return False


def available_room_values(rooms: list) -> dict[str, list[str]]:
    values = {}
    for field in ("bed_type", "view_type", "pool_access_type", "room_category", "accommodation_type", "smoking_policy"):
        values[field] = sorted({str(getattr(room, field)) for room in rooms if getattr(room, field, None)})
    return values


def single_confirmed_catalog_criterion(message: str, rooms: list, matched_terms: list[str]) -> dict | None:
    """Resolve one already-confirmed catalog term to its unique model field."""
    if len(matched_terms) != 1:
        return None
    term = normalize_search_text(matched_terms[0])
    if not term:
        return None
    direct_fields = []
    for field in SEARCHABLE_COLUMN_KINDS:
        for room in rooms:
            value = getattr(room, field, None)
            values = value if isinstance(value, (list, tuple)) else [value]
            if any(normalize_search_text(str(item)) == term for item in values if item is not None):
                direct_fields.append(field)
                break
    preferred_fields = ("bed_type", "view_type", "pool_access_type", "room_category", "accommodation_type")
    field = next((candidate for candidate in preferred_fields if candidate in direct_fields), None)
    if field is None and len(direct_fields) == 1:
        field = direct_fields[0]
    if field is not None:
        if field == "bed_type" and not re.search(
            r"\b(?:king|queen|twin|single)\b|\u0643\u064a\u0646\u062c|\u062a\u0648\u064a\u0646|\u0643\u064a\u0646\u063a",
            normalize_search_text(message),
        ):
            # A bare bed quantity is not a bed type; leave it to the LLM's
            # virtual bed_count extraction instead of silently selecting Twin.
            return None
        return {"field": field, "operator": "eq", "value": matched_terms[0], "label": field.replace("_", " ")}

    boolean_labels = {
        "balcony": "has_balcony", "terrace": "has_terrace",
        "living area": "has_living_area", "dining area": "has_dining_area",
        "kitchenette": "has_kitchenette", "private pool": "has_private_pool",
    }
    field = boolean_labels.get(term)
    if field:
        return {"field": field, "operator": "eq", "value": True, "label": field.replace("_", " ")}
    return None


def has_additional_criteria_signal(message: str, primary_field: str) -> bool:
    text = normalize_search_text(message)
    if re.search(r"\d|\b(?:one|two|three|four|five|single|double)\b|[\u0660-\u0669]|\b(?:and|plus|also)\b|\u0648\u0643\u0645\u0627\u0646", text):
        return True
    field_signals = {
        "bed_type": r"\b(?:bathrooms?|bedrooms?|view|balcony|terrace|pool|kitchenette|adults?|children|sqm|size)\b|\u062d\u0645\u0627\u0645|\u0627\u0637\u0644\u0627\u0644\u0629|\u0634\u0631\u0641\u0629|\u0645\u0633\u0628\u062d",
        "view_type": r"\b(?:beds?|bedrooms?|bathrooms?|balcony|terrace|pool|kitchenette|adults?|children|sqm|size|king|twin|queen|single)\b|\u0633\u0631\u064a\u0631|\u062d\u0645\u0627\u0645|\u0634\u0631\u0641\u0629|\u0645\u0633\u0628\u062d",
        "bedroom_count": r"\b(?:beds?|bathrooms?|view|balcony|terrace|pool|kitchenette|adults?|children|sqm|size)\b|\u0633\u0631\u064a\u0631|\u062d\u0645\u0627\u0645|\u0627\u0637\u0644\u0627\u0644\u0629|\u0634\u0631\u0641\u0629|\u0645\u0633\u0628\u062d",
    }
    pattern = field_signals.get(primary_field)
    return bool(pattern and re.search(pattern, text))


def format_criteria_reply(result: dict, criteria: list[dict], language: str) -> str:
    properties = {getattr(getattr(room, "property", None), "id", None) for room in result["matches"]}
    show_property = len(properties) > 1
    def room_label(room):
        hotel = getattr(room, "property", None)
        return f"{hotel.name} — {room.name}" if show_property and hotel else room.name
    names = [room_label(room) for room in result["matches"]]
    unknown_names = [room_label(room) for room in result["unknown"]]
    selected = result["matches"]
    if language == "Arabic":
        if names:
            answer = "\u0644\u0642\u064a\u062a \u0627\u0644\u0623\u0646\u0648\u0627\u0639 \u0627\u0644\u0645\u0633\u062c\u0644\u0629 \u0627\u0644\u0644\u064a \u0628\u062a\u0646\u0627\u0633\u0628 \u0637\u0644\u0628\u0643: " + "\u060c ".join(names) + "."
        elif unknown_names:
            answer = "\u0645\u0644\u0642\u064a\u062a\u0634 \u062a\u0637\u0627\u0628\u0642\u064b\u0627 \u0645\u0624\u0643\u062f\u064b\u0627\u061b \u0628\u064a\u0627\u0646\u0627\u062a \u0628\u0639\u0636 \u0627\u0644\u063a\u0631\u0641 \u0645\u0634 \u0643\u0627\u0645\u0644\u0629: " + "\u060c ".join(unknown_names[:4]) + "."
        else:
            answer = "\u0645\u0641\u064a\u0634 \u063a\u0631\u0641\u0629 \u0642\u062f\u0631\u062a \u0623\u0624\u0643\u062f \u0625\u0646\u0647\u0627 \u062a\u062d\u0642\u0642 \u0643\u0644 \u0627\u0644\u0645\u0648\u0627\u0635\u0641\u0627\u062a \u0627\u0644\u0644\u064a \u0637\u0644\u0628\u062a\u0647\u0627."
    else:
        if names:
            answer = "These registered room types match what you described: " + ", ".join(names) + "."
        elif unknown_names:
            answer = "I couldn't confirm an exact match because some room details are missing from the records. These room types have incomplete details: " + ", ".join(unknown_names[:4]) + "."
        else:
            answer = "I couldn't confirm a room matching all of those preferences in the current records."
    view_criterion = next((item for item in criteria if item.get("field") == "view_type"), None)
    if selected and view_criterion:
        actual_views = {normalize_search_text(str(getattr(room, "view_type", "") or "")) for room in selected}
        actual_views.discard("")
        if len(actual_views) == 1:
            actual_view = next(iter(actual_views))
            if language == "Arabic":
                translated_views = {
                    "garden view": "\u0625\u0637\u0644\u0627\u0644\u0629 \u0639\u0644\u0649 \u0627\u0644\u062d\u062f\u064a\u0642\u0629",
                    "sea view": "\u0625\u0637\u0644\u0627\u0644\u0629 \u0628\u062d\u0631\u064a\u0629",
                    "panoramic sea view": "\u0625\u0637\u0644\u0627\u0644\u0629 \u0628\u0627\u0646\u0648\u0631\u0627\u0645\u064a\u0629 \u0639\u0644\u0649 \u0627\u0644\u0628\u062d\u0631",
                    "pool view": "\u0625\u0637\u0644\u0627\u0644\u0629 \u0639\u0644\u0649 \u0627\u0644\u0645\u0633\u0628\u062d",
                    "park view": "\u0625\u0637\u0644\u0627\u0644\u0629 \u0639\u0644\u0649 \u0627\u0644\u0645\u0646\u062a\u0632\u0647",
                }
                translated = translated_views.get(actual_view)
                if translated and translated not in answer:
                    answer += " " + translated + "."
    if selected:
        # Present real stored attributes side by side so the guest can compare
        # the complete result set. Missing values remain explicitly unknown.
        fields = (
            ("room_size_sqm", "\u0627\u0644\u0645\u0633\u0627\u062d\u0629", "size"),
            ("bed_type", "\u0627\u0644\u0633\u0631\u064a\u0631", "beds"),
            ("view_type", "\u0627\u0644\u0625\u0637\u0644\u0627\u0644\u0629", "view"),
            ("room_category", "\u0627\u0644\u0641\u0626\u0629", "category"),
            ("bedroom_count", "\u0639\u062f\u062f \u0627\u0644\u063a\u0631\u0641\u0627\u062a", "bedrooms"),
            ("bathroom_count", "\u0627\u0644\u062d\u0645\u0627\u0645\u0627\u062a", "bathrooms"),
            ("has_balcony", "\u0628\u0644\u0643\u0648\u0646\u0629", "balcony"),
            ("has_terrace", "\u062a\u0631\u0627\u0633", "terrace"),
        )
        detail_lines = []
        for field, ar_label, en_label in fields:
            values = [getattr(room, field, None) for room in selected]
            if not any(value is not None for value in values):
                continue
            if all(value == values[0] for value in values) and len(values) > 1:
                continue
            label = ar_label if language == "Arabic" else en_label
            cells = []
            for room, value in zip(selected, values):
                if value is None:
                    shown = "\u063a\u064a\u0631 \u0645\u062a\u0627\u062d" if language == "Arabic" else "not listed"
                elif isinstance(value, bool):
                    shown = (("\u0646\u0639\u0645" if value else "\u0644\u0627") if language == "Arabic"
                             else ("yes" if value else "no"))
                else:
                    shown = str(value) + (" m\u00b2" if field == "room_size_sqm" else "")
                cells.append(f"{room.name}: {shown}")
            detail_lines.append(f"- {label}: " + "; ".join(cells))
        if detail_lines:
            answer += "\n" + "\n".join(detail_lines)
        if any(getattr(room, "data_status", "SAMPLE") != "VERIFIED" for room in selected):
            qualifier = (
                "\n\u062a\u0646\u0628\u064a\u0647: \u0628\u0639\u0636 \u0628\u064a\u0627\u0646\u0627\u062a \u0627\u0644\u063a\u0631\u0641 \u0644\u0645 \u064a\u062a\u0645 \u062a\u0623\u0643\u064a\u062f\u0647\u0627 \u0645\u0646 \u0627\u0644\u0641\u0646\u062f\u0642."
                if language == "Arabic" else
                "\nNote: Some room data has not been verified by the hotel."
            )
            answer += qualifier
    return answer
