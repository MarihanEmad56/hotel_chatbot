"""The model writes the answer, then a deterministic check decides whether it may be sent.

Two steps, and both matter:

1. ``write_answer`` gives the model the question, the rows that were read, and nothing else, and
   asks for a short Egyptian-Arabic reply. The model is free to phrase it however it likes -
   there is no template here.
2. ``validate_answer`` reads the reply back and blocks it if it contains a number or a hotel name
   that is not in the rows. A reply that fails twice is not sent: the caller sends the "cannot
   confirm" line instead.

This is the whole safety story of the redesign. The model may only say what it read.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.services.evidence_executor import Evidence, _norm_number, _numbers_in
from app.services.llm_service import generate_response

logger = logging.getLogger(__name__)

CANNOT_CONFIRM = "مش قادر أتأكد من المعلومة دي من البيانات اللي عندي."

_FORBIDDEN_LABELS = ("SAMPLE", "UNVERIFIED", "data_status")

# A value the database itself marks as sample is not a fact yet. The reply may still mention it,
# but only with a word that tells the customer it is indicative.
_HEDGES = (
    "استرشادي", "استرشادية", "تقريبي", "تقريبية", "يتأكد", "بيتأكد",
    "مش نهائي", "غير مؤكد", "قابل للتغيير", "مبدئي", "مبدئية",
)

ANSWER_SYSTEM = (
    "انت موظف حجوزات في مجموعة فنادق، بترد على عميل بالمصري. "
    "قواعدك: ترد بس من البيانات اللي جتلك في الرسالة، ومتقولش أي رقم أو اسم فندق أو اسم غرفة "
    "مش موجود فيها. ممنوع تخترع سعر أو مسافة أو ميعاد. "
    "لو البيانات مش فيها الإجابة، قول بصراحة إنك مش قادر تأكد المعلومة دي. "
    "أي صف مكتوب فيه data_status=SAMPLE معناه إن القيمة استرشادية: تقدر تذكرها بس لازم تقول "
    "إنها استرشادية أو إنها بتتأكد عند الحجز، وممنوع تكتب كلمة SAMPLE أو UNVERIFIED. "
    "خلي الرد قصير وطبيعي زي ما موظف بيكلم عميل، من غير ترحيب طويل ومن غير تكرار السؤال."
)

_REPAIR_SYSTEM = (
    ANSWER_SYSTEM
    + " الرد اللي كتبته قبل كده فيه حاجات مش موجودة في البيانات، وانت هتصلحها دلوقتي."
)


@dataclass
class AnswerResult:
    text: str
    violations: list[str] = field(default_factory=list)
    attempts: int = 0
    grounded: bool = False
    raw: str = ""

    @property
    def ok(self) -> bool:
        return self.grounded


def _prompt(question: str, evidence: Evidence, history: str = "") -> str:
    parts = []
    if history:
        parts.append(f"آخر الرسايل:\n{history}")
    parts.append(f"رسالة العميل:\n{question}")
    parts.append(f"البيانات المسموح لك تستخدمها (اتقريت من قاعدة البيانات):\n{evidence.render()}")
    if evidence.empty:
        parts.append(
            "مفيش أي صف رجع من قاعدة البيانات للسؤال ده. متخمنش، ومتقولش أي معلومة من دماغك."
        )
    parts.append("اكتب الرد النهائي للعميل دلوقتي.")
    return "\n\n".join(parts)


def validate_answer(text: str, evidence: Evidence, known_names: set[str] | None = None) -> list[str]:
    """Return the reasons this reply may not be sent. Empty list means it is grounded."""
    problems: list[str] = []
    clean = (text or "").strip()
    if not clean:
        return ["empty reply"]

    for label in _FORBIDDEN_LABELS:
        if label.lower() in clean.lower():
            problems.append(f"internal label leaked: {label}")

    allowed_numbers = evidence.numbers()
    for number in sorted(_numbers_in(clean)):
        if number not in allowed_numbers:
            problems.append(f"number not in evidence: {number}")

    sample_numbers = evidence.sample_numbers()
    used_sample = [number for number in _numbers_in(clean) if number in sample_numbers]
    if used_sample and not any(hedge in clean for hedge in _HEDGES):
        problems.append("unverified sample number stated as fact: " + ", ".join(sorted(used_sample)[:3]))

    allowed_names = evidence.names()
    if known_names:
        lowered = clean.casefold()
        for name in known_names:
            key = name.strip().casefold()
            if len(key) < 4 or key in allowed_names:
                continue
            if key in lowered:
                problems.append(f"hotel name not in evidence: {name}")
    return problems


async def write_answer(
    question: str,
    evidence: Evidence,
    known_names: set[str] | None = None,
    history: str = "",
    caller: Callable[..., Awaitable[str]] | None = None,
) -> AnswerResult:
    """Ask the model for the reply and refuse to return one that is not in the evidence."""
    call = caller or generate_response
    result = AnswerResult(text="", raw="")

    async def _ask(prompt: str, system: str) -> str:
        return await call(
            prompt,
            system_message=system,
            max_tokens=420,
            timeout_seconds=45,
            temperature=0.2,
            purpose="grounded_answer",
        )

    base_prompt = _prompt(question, evidence, history)
    for attempt in (1, 2):
        result.attempts = attempt
        try:
            raw = await _ask(base_prompt if attempt == 1 else _repair_prompt(base_prompt, result.violations),
                             ANSWER_SYSTEM if attempt == 1 else _REPAIR_SYSTEM)
        except Exception as exc:  # a dead model must not make the bot mute
            logger.warning("grounded answer call failed: %s", exc)
            result.violations = [f"model call failed: {exc}"]
            continue
        result.raw = raw or ""
        text = _clean(raw)
        problems = validate_answer(text, evidence, known_names)
        result.text = text
        result.violations = problems
        if not problems:
            result.grounded = True
            return result

    logger.info("grounded answer rejected after %s attempts: %s", result.attempts, result.violations)
    return result


def _repair_prompt(base_prompt: str, violations: list[str]) -> str:
    listed = json.dumps(violations, ensure_ascii=False)
    return (
        f"{base_prompt}\n\n"
        f"الرد اللي كتبته فيه حاجات مش موجودة في البيانات: {listed}\n"
        "اكتب الرد تاني، ومتستخدمش أي رقم أو اسم مش في البيانات. "
        "لو مش قادر تجاوب من البيانات، قول إنك مش قادر تأكد المعلومة."
    )


def _clean(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"^(الرد|رد|Answer)\s*[:：]\s*", "", text, flags=re.IGNORECASE)
    return text.strip().strip('"').strip()


def self_test() -> int:
    """A tiny offline check that the validator does what the design says it does."""
    from app.services.evidence_executor import ReadResult

    evidence = Evidence(results=(
        ReadResult(source="room_types", filters={}, rows=[
            {"hotel": "Steigenberger Alcazar", "name": "Family Suite", "max_occupancy": 5,
             "price": 4200, "data_status": "VERIFIED"},
            {"hotel": "Steigenberger Alcazar", "name": "Deluxe Room", "max_occupancy": 2,
             "price": 2100, "data_status": "VERIFIED"},
            {"hotel": "Steigenberger Alcazar", "name": "Junior Suite", "max_occupancy": 4,
             "price": 3300, "data_status": "SAMPLE"},
        ]),
    ))
    names = {"Steigenberger Alcazar", "Rixos Sharm"}
    cases = [
        ("عندنا جناح عائلي بياخد 5 أفراد بـ4200 جنيه.", 0),
        ("عندنا جناح عائلي بياخد 5 أفراد بـ3900 جنيه.", 1),
        ("Rixos Sharm عنده جناح عائلي.", 1),
        ("السعر 2100 جنيه للغرفة الديلوكس.", 0),
        ("ده سعر SAMPLE مش مؤكد.", 1),
        ("الجناح جونيور بياخد 4 أفراد بـ3300 جنيه.", 1),
        ("الجناح جونيور بياخد 4 أفراد وسعره 3300 جنيه استرشادي.", 0),
    ]
    failures = 0
    for text, expected in cases:
        found = validate_answer(text, evidence, names)
        ok = len(found) == expected
        print(("PASS " if ok else "FAIL ") + text + (" -> " + "; ".join(found) if found else ""))
        if not ok:
            failures += 1
    print(f"{len(cases) - failures}/{len(cases)} passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(self_test())
