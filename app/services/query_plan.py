"""A read plan: what the model asked to read, written as data.

The model does not return a question type here. It returns reads - a source, the filters it
wants applied, and why - and the executor runs them. Nothing in this file knows what a "branch
question" or a "room question" is; it only knows which sources exist and which filters each one
accepts.

Sources are data tables, not answer handlers. Adding a source means adding a query, not adding a
branch to a router.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MAX_READS = 4

# source -> the filters it accepts. Anything else the model sends is dropped, so a creative
# model cannot invent a filter that would silently do nothing.
SOURCES: dict[str, tuple[str, ...]] = {
    "hotels": ("city", "hotel_name", "brand"),
    "room_types": (
        "city", "hotel_name", "capacity_min", "bedrooms_min",
        "view", "private_pool", "bed_kind", "price_max",
    ),
    "facilities": ("city", "hotel_name"),
    "policies": ("city", "hotel_name", "policy_type"),
    "restaurants": ("city", "hotel_name"),
}

# Requests that belong to a multi-step flow the assistant must not improvise.
HANDOFFS = frozenset({"booking", "modify_booking", "cancel_booking", "payment"})

_TEXT_FILTERS = frozenset({"city", "hotel_name", "brand", "view", "bed_kind", "policy_type"})
_INT_FILTERS = frozenset({"capacity_min", "bedrooms_min", "price_max"})
_BOOL_FILTERS = frozenset({"private_pool"})


@dataclass(frozen=True)
class ReadRequest:
    source: str
    filters: dict[str, Any] = field(default_factory=dict)
    why: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"source": self.source, "filters": dict(self.filters), "why": self.why}


@dataclass(frozen=True)
class ReadPlan:
    reads: tuple[ReadRequest, ...] = ()
    handoff: str | None = None

    @property
    def is_empty(self) -> bool:
        return not self.reads

    def sources(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(read.source for read in self.reads))

    def to_dict(self) -> dict[str, Any]:
        return {
            "reads": [read.to_dict() for read in self.reads],
            "handoff": self.handoff,
        }


def _clean_filters(source: str, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    allowed = SOURCES[source]
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        name = str(key).strip().lower()
        if name not in allowed:
            continue
        if name in _TEXT_FILTERS:
            text = str(value).strip() if value is not None else ""
            if text:
                cleaned[name] = text
        elif name in _INT_FILTERS:
            try:
                number = int(float(value))
            except (TypeError, ValueError):
                continue
            if number >= 0:
                cleaned[name] = number
        elif name in _BOOL_FILTERS:
            cleaned[name] = bool(value)
    return cleaned


def parse_plan(data: Any) -> ReadPlan | None:
    """Read the plan out of a model answer. Returns None when there is nothing usable."""
    if not isinstance(data, dict):
        return None

    handoff = data.get("handoff")
    if isinstance(handoff, str) and handoff.strip().lower() in HANDOFFS:
        return ReadPlan(reads=(), handoff=handoff.strip().lower())

    raw_reads = data.get("reads")
    if raw_reads is None:
        raw_reads = []
    if not isinstance(raw_reads, list):
        return None

    reads: list[ReadRequest] = []
    for item in raw_reads[:MAX_READS]:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "").strip().lower()
        if source not in SOURCES:
            continue
        reads.append(
            ReadRequest(
                source=source,
                filters=_clean_filters(source, item.get("filters")),
                why=str(item.get("why") or "")[:200],
            )
        )
    return ReadPlan(reads=tuple(reads))


def describe_sources() -> str:
    """The sources and filters, for the prompt. Built from SOURCES so the two cannot drift."""
    lines = []
    for source, filters in SOURCES.items():
        lines.append(f"- {source}: filters {', '.join(filters)}")
    return "\n".join(lines)


def self_test() -> int:
    """Offline check of the parser: no database, no model."""
    cases = [
        ({"reads": [{"source": "hotels", "filters": {"city": "شرم الشيخ"}}]}, 1, None),
        ({"reads": [{"source": "nope"}, {"source": "policies", "filters": {"policy_type": "CHECK_IN"}}]}, 1, None),
        ({"handoff": "booking"}, 0, "booking"),
        ({"reads": []}, 0, None),
        ("not a dict", None, None),
    ]
    failures = 0
    for payload, expected_reads, expected_handoff in cases:
        plan = parse_plan(payload)
        if expected_reads is None:
            ok = plan is None
        else:
            ok = plan is not None and len(plan.reads) == expected_reads and plan.handoff == expected_handoff
        print(("PASS " if ok else "FAIL ") + str(payload)[:60])
        if not ok:
            failures += 1
    print(f"{len(cases) - failures}/{len(cases)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(self_test())
