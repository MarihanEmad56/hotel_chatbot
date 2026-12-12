"""One path for every data question: plan a read, run it, let the model answer from the rows.

There is no branch on the kind of question here. ``handle_turn`` does the same four things for a
branch question, a room question, a price question or a question about check-in time:

    plan  ->  read  ->  write from the rows  ->  check the reply against the rows

If the reply cannot be checked against what was read, the customer gets the "cannot confirm" line
and nothing else. The old per-subject router (``semantic_turn``, ``turn_understanding``,
``evidence_planner``, ``_room_answer``, ``_branch_answer``) is no longer on this path.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Awaitable, Callable

from sqlalchemy.orm import Session

from app.services.booking_context_service import get_booking_context, update_booking_context
from app.services.chat_message_service import save_message
from app.services.evidence_executor import execute_plan
from app.services.grounded_reply import CANNOT_CONFIRM, write_answer
from app.services.turn_planner import plan_turn

logger = logging.getLogger(__name__)

MAX_HISTORY_TURNS = 6


def _language(message: str, conversation_context: list[dict] | None) -> str:
    from app.services.chat_service import infer_language

    return infer_language(message, conversation_context)


def _history_text(conversation_context: list[Any] | None) -> str:
    lines: list[str] = []
    for row in (conversation_context or [])[-MAX_HISTORY_TURNS:]:
        if isinstance(row, dict):
            sender = row.get("sender_type") or row.get("role") or ""
            content = row.get("content") or row.get("message") or ""
        else:
            sender = getattr(row, "sender_type", "")
            content = getattr(row, "content", "")
        if not content:
            continue
        who = "العميل" if str(sender).upper().startswith("CUSTOMER") else "البوت"
        lines.append(f"{who}: {content}")
    return "\n".join(lines)


def _known_hotel_names(db: Session) -> set[str]:
    from app.services.hotel_service import get_all_hotels

    try:
        return {hotel.name for hotel in get_all_hotels(db) if hotel.name}
    except Exception:  # a name check that fails must not block the answer
        logger.warning("hotel_name_list_failed")
        return set()


def _remember(db: Session, conversation_id: str, plan, language: str) -> None:
    """Keep only what the next turn needs: the language and what was last read."""
    sources = ", ".join(plan.sources()) if plan is not None else ""
    filters = ""
    if plan is not None and plan.reads:
        filters = json.dumps([read.filters for read in plan.reads], ensure_ascii=False)
    update_booking_context(db, conversation_id, {
        "requested_language": language,
        "last_sources": sources or None,
        "last_filters": filters or None,
    })


async def handle_turn(
    db: Session,
    message: str,
    conversation_id: str | None = None,
    *,
    planner: Callable[..., Awaitable[Any]] | None = None,
    answerer: Callable[..., Awaitable[Any]] | None = None,
) -> dict[str, Any] | None:
    """Plan, read, answer, check. Returns ``None`` only when another flow owns the turn."""
    if not message or not message.strip():
        return None

    from app.services.chat_service import (
        get_or_create_conversation,
        get_previous_conversation_context,
    )

    conversation = get_or_create_conversation(db=db, conversation_id=conversation_id)
    context = get_booking_context(db, conversation.conversation_id)
    conversation_context = get_previous_conversation_context(
        db=db,
        conversation_id=conversation.id,
        current_message_id=0,
    )
    language = _language(message, conversation_context)
    history = _history_text(conversation_context)

    turn = await plan_turn(
        message,
        history=history,
        context=context,
        caller=planner,
    )

    # A greeting or chit-chat is not a data question: the existing pipeline answers it.
    if turn.smalltalk:
        return None

    # Booking, changing, cancelling and paying are multi-step flows the pipeline already runs.
    if turn.handoff:
        logger.info("turn_handoff flow=%s", turn.handoff)
        return None

    # An empty plan for something that is not chit-chat is usually the model failing to map the
    # question to a source, not a real absence of data: give it one more pass with the sources
    # spelled out before we tell the customer we cannot confirm.
    if turn.plan.is_empty and not turn.smalltalk:
        turn = await plan_turn(
            message,
            history=history,
            context=context,
            caller=planner,
            nudge=True,
        )
        if turn.smalltalk or turn.handoff:
            return None
        if turn.failed:
            logger.warning("turn_plan_failed_on_retry falling back to the pipeline")
            return None

    # The model did not answer at all (down, slow, or unusable JSON). That is an infrastructure
    # failure, not a grounding decision: hand the turn to the existing pipeline instead of
    # answering "cannot confirm" to a customer whose bot is simply offline. A plan that came back
    # with no reads is different - the model did answer, and the reply is still "cannot confirm".
    if turn.failed:
        logger.warning("turn_plan_failed falling back to the pipeline")
        return None

    evidence = execute_plan(db, turn.plan)
    if evidence is not None and not evidence.empty:
        answer = await write_answer(
            message,
            evidence,
            known_names=_known_hotel_names(db),
            history=history,
            caller=answerer,
        )
        reply = answer.text if answer.ok else CANNOT_CONFIRM
        if not answer.ok:
            logger.warning(
                "turn_ungrounded plan=%s violations=%s",
                turn.plan.to_dict(),
                answer.violations[:4],
            )
    else:
        # Nothing was read (or the planner failed): the model gets an empty evidence block and
        # must say it cannot confirm. No keyword fallback, by the product decision.
        reply = CANNOT_CONFIRM
        logger.warning("turn_no_evidence plan=%s", turn.plan.to_dict())

    customer_message = save_message(
        db=db,
        conversation=conversation,
        sender_type="CUSTOMER",
        content=message,
    )
    assistant_message = save_message(
        db=db,
        conversation=conversation,
        sender_type="ASSISTANT",
        content=reply,
    )
    _remember(db, conversation.conversation_id, turn.plan, language)
    logger.info(
        "turn_answered sources=%s rows=%s",
        turn.plan.sources(),
        evidence.total_rows if evidence is not None else 0,
    )
    return {
        "conversation": conversation,
        "customer_message": customer_message,
        "assistant_message": assistant_message,
        "reply": reply,
        "read_plan": turn.plan.to_dict(),
        "evidence": evidence.echo() if evidence is not None else [],
    }
