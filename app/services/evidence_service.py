"""Retrieve the evidence a plan asks for, from SQL, and record what was not there.

This layer only reads. It takes the plan, fetches exactly the sources the plan named, and keeps
the rows as they are recorded, so the answer layer cannot present a fact the database does not
hold. Anything the plan asked for and the database does not have is recorded in ``missing``
instead of being filled in.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.services.evidence_planner import (
    FACILITIES,
    POLICIES,
    RESTAURANTS,
    ROOMS,
    EvidencePlan,
)

logger = logging.getLogger(__name__)


@dataclass
class EvidenceBundle:
    """The rows an answer may use, plus what the database did not have."""

    plan: EvidencePlan
    hotels: list[Any] = field(default_factory=list)
    rooms: dict[int, list[Any]] = field(default_factory=dict)
    facilities: dict[int, list[Any]] = field(default_factory=dict)
    policies: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    restaurants: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)

    def rooms_for(self, hotel_id: int) -> list[Any]:
        return self.rooms.get(hotel_id, [])

    def facilities_for(self, hotel_id: int) -> list[Any]:
        return self.facilities.get(hotel_id, [])

    def policies_for(self, hotel_id: int) -> list[dict[str, Any]]:
        return self.policies.get(hotel_id, [])

    @property
    def room_count(self) -> int:
        return sum(len(rows) for rows in self.rooms.values())

    def summary(self) -> dict[str, Any]:
        return {
            "sources": list(self.plan.sources),
            "hotels": len(self.hotels),
            "rooms": self.room_count,
            "facilities": sum(len(rows) for rows in self.facilities.values()),
            "policies": sum(len(rows) for rows in self.policies.values()),
            "restaurants": sum(len(rows) for rows in self.restaurants.values()),
            "missing": list(self.missing),
        }


def _gather_rooms(db: Session, hotel_id: int, bundle: EvidenceBundle) -> None:
    from app.services.room_service import get_room_types_by_hotel

    try:
        rows = get_room_types_by_hotel(db=db, hotel_id=hotel_id)
    except Exception as error:
        logger.warning("evidence_rooms_failed hotel_id=%s error_type=%s", hotel_id, type(error).__name__)
        bundle.missing.append(f"rooms:{hotel_id}")
        return
    bundle.rooms[hotel_id] = list(rows or [])
    if not rows:
        bundle.missing.append(f"rooms:{hotel_id}")


def _gather_facilities(db: Session, hotel_id: int, bundle: EvidenceBundle) -> None:
    from app.services.hotel_facility_service import get_hotel_facilities

    try:
        rows = get_hotel_facilities(db=db, hotel_id=hotel_id)
    except Exception as error:
        logger.warning("evidence_facilities_failed hotel_id=%s error_type=%s", hotel_id, type(error).__name__)
        bundle.missing.append(f"facilities:{hotel_id}")
        return
    bundle.facilities[hotel_id] = list(rows or [])
    if not rows:
        bundle.missing.append(f"facilities:{hotel_id}")


def _gather_policies(db: Session, hotel_id: int, bundle: EvidenceBundle) -> None:
    from app.services.hotel_content_service import get_hotel_policies

    try:
        rows = get_hotel_policies(db=db, hotel_id=hotel_id)
    except Exception as error:
        logger.warning("evidence_policies_failed hotel_id=%s error_type=%s", hotel_id, type(error).__name__)
        bundle.missing.append(f"policies:{hotel_id}")
        return
    bundle.policies[hotel_id] = list(rows or [])
    if not rows:
        bundle.missing.append(f"policies:{hotel_id}")


def _gather_restaurants(db: Session, hotel_id: int, bundle: EvidenceBundle) -> None:
    from app.services.hotel_content_service import get_hotel_restaurants

    try:
        rows = get_hotel_restaurants(db=db, hotel_id=hotel_id)
    except Exception as error:
        logger.warning("evidence_restaurants_failed hotel_id=%s error_type=%s", hotel_id, type(error).__name__)
        bundle.missing.append(f"restaurants:{hotel_id}")
        return
    bundle.restaurants[hotel_id] = list(rows or [])
    if not rows:
        bundle.missing.append(f"restaurants:{hotel_id}")


def gather_evidence(
    db: Session,
    plan: EvidencePlan,
    hotels: list[Any],
) -> EvidenceBundle:
    """Fetch exactly what the plan asks for, for every hotel in scope."""
    bundle = EvidenceBundle(plan=plan, hotels=list(hotels or []))
    for hotel in bundle.hotels:
        hotel_id = getattr(hotel, "id", None)
        if hotel_id is None:
            continue
        if plan.needs(ROOMS):
            _gather_rooms(db, hotel_id, bundle)
        if plan.needs(FACILITIES):
            _gather_facilities(db, hotel_id, bundle)
        if plan.needs(POLICIES):
            _gather_policies(db, hotel_id, bundle)
        if plan.needs(RESTAURANTS):
            _gather_restaurants(db, hotel_id, bundle)
    logger.info("evidence_gathered %s", bundle.summary())
    return bundle
