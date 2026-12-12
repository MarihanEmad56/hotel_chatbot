"""Decide which evidence an answer needs, before anything is retrieved.

The planner works from what the turn means - the subject the model read, the operation the
customer wants, and the constraints the conversation holds - and returns the sources an answer
must be built from. It never looks at the customer's exact words, so a new phrasing needs no new
code, and it is not a handler per question: one policy maps every subject and operation onto the
same small set of sources.

The plan is also the honest limit of an answer: a reply may only use what its plan retrieved, so
a comparison of facilities cannot quietly fall back to room size.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

BRANCHES = "branches"
ROOMS = "rooms"
FACILITIES = "facilities"
POLICIES = "policies"
RESTAURANTS = "restaurants"

SOURCES = frozenset({BRANCHES, ROOMS, FACILITIES, POLICIES, RESTAURANTS})

# Criteria that can only be answered from facility records, and from policy records.
_FACILITY_CRITERIA = frozenset({"facilities", "pool", "private_pool", "family", "sea_view", "garden_view"})
_POLICY_CRITERIA = frozenset({"cleanliness"})


@dataclass(frozen=True)
class EvidencePlan:
    """What an answer needs, and why."""

    sources: tuple[str, ...] = ()
    reason: str = "this layer does not answer this subject"

    def needs(self, source: str) -> bool:
        return source in self.sources

    @property
    def is_empty(self) -> bool:
        return not self.sources

    def to_dict(self) -> dict[str, Any]:
        return {"sources": list(self.sources), "reason": self.reason}


_EMPTY = EvidencePlan()


def plan_evidence(
    subject: str,
    operation: str = "answer",
    criteria: dict[str, Any] | None = None,
) -> EvidencePlan:
    """Return the evidence sources an answer to this subject needs."""
    criteria = criteria or {}
    wants_facilities = any(criteria.get(key) for key in _FACILITY_CRITERIA)
    wants_policies = any(criteria.get(key) for key in _POLICY_CRITERIA)

    if subject in {"room_request", "room_best"}:
        sources = [ROOMS]
        if wants_facilities or operation == "compare":
            sources.append(FACILITIES)
        if wants_policies:
            sources.append(POLICIES)
        return EvidencePlan(tuple(sources), "a room question is answered from room records")

    if subject == "room_explore":
        return EvidencePlan((ROOMS, FACILITIES), "explaining room types needs rooms and their facilities")

    if subject == "branch_list":
        return EvidencePlan((BRANCHES,), "listing branches needs the branch records only")

    if subject in {"branch_compare", "branch_best"}:
        sources = [BRANCHES, ROOMS]
        if wants_facilities or subject == "branch_compare":
            sources.append(FACILITIES)
        if wants_policies:
            sources.append(POLICIES)
        return EvidencePlan(
            tuple(sources),
            "comparing branches needs the branches, their rooms and the criteria being compared",
        )

    if subject == "facilities":
        return EvidencePlan((FACILITIES,), "a facilities question is answered from facility records")

    if subject == "policy":
        return EvidencePlan((POLICIES,), "a policy question is answered from policy records")

    if subject == "dining":
        return EvidencePlan((RESTAURANTS,), "a dining question is answered from restaurant records")

    if subject in {"price", "availability", "booking"}:
        return EvidencePlan((BRANCHES, ROOMS), "prices and availability come from branch and room records")

    return _EMPTY


def plan_for_decision(topic: str, criteria: dict[str, Any] | None = None) -> EvidencePlan:
    """The same plan, derived from a rule-router topic when the model was unavailable.

    The fallback path still gets a plan, so an answer never depends on which router produced it.
    """
    mapping = {
        "room_request": ("room_request", "recommend"),
        "room_best": ("room_best", "recommend"),
        "room_explore": ("room_explore", "explain"),
        "branch_list": ("branch_list", "list"),
        "branch_best": ("branch_best", "recommend"),
        "branch_compare": ("branch_compare", "compare"),
    }
    pair = mapping.get(str(topic))
    if pair is None:
        return _EMPTY
    return plan_evidence(pair[0], pair[1], criteria)
