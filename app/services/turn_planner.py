"""Turn one customer message into a read plan.

The model is asked one question: which tables should be read to answer this message, and with
which filters. It is not asked what kind of question it is, because nothing downstream cares -
the executor runs whatever plan comes back.

The answer is JSON. It is parsed tolerantly: a model that wraps it in prose, adds a code fence,
or names a source that does not exist still yields a usable plan (unknown sources are dropped
by ``query_plan.parse_plan``). A model that returns nothing usable yields ``failed=True`` and the
caller answers that it cannot confirm, rather than falling back to word matching.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from app.services.llm_service import generate_response
from app.services.query_plan import ReadPlan, describe_sources, parse_plan

logger = logging.getLogger(__name__)

PLANNER_SYSTEM = (
    "انت مساعد بيخطط قراءة من قاعدة بيانات فنادق. مهمتك الوحيدة: تحدد أي جداول تتقرأ وبأي فلاتر "
    "عشان تجاوب على رسالة العميل. متجاوبش على العميل ومتكتبش أي رد، ومتخمنش بيانات."
)

PLANNER_PROMPT = """الجداول المتاحة (source: الفلاتر المسموحة)
{sources}

قواعد:
- ارجع JSON بس، بالشكل ده:
{{"reads": [{{"source": "hotels", "filters": {{"city": "اسكندرية"}}, "why": "سبب قصير"}}],
  "handoff": null, "smalltalk": false}}
- من 0 لـ 4 قراءات. استخدم بس المصادر والفلاتر اللي فوق. سيب الفلتر اللي العميل مذكرهمش.
- فلتر capacity_min = عدد الأفراد المطلوب، bedrooms_min = عدد غرف النوم، view = نوع الإطلالة
  (sea / garden / pool)، bed_kind = نوع السرير (double / twin)، price_max = أقصى سعر،
  private_pool = true لو عايز مسبح خاص.
- لو العميل بيسأل عن فندق معين حط hotel_name، ولو عن مدينة حط city.
- مميزات الغرف أو «إيه اللي في الغرفة» أو خدمات الغرفة أو مساحتها أو سريرها أو إطلالتها
  أو مسبحها الخاص: source = room_types (بيرجع features و indoor و outdoor و highlights
  و includes و description جوه كل صف).
- لو العميل عايز يحجز أو يعدل أو يلغي حجز أو يدفع: {{"reads": [], "handoff": "booking"}}
  (أو modify_booking / cancel_booking / payment حسب الطلب).
- لو الرسالة سلام أو كلام عام مش محتاج بيانات: {{"reads": [], "smalltalk": true}}.
- لو الرسالة عن بيانات الفندق (غرف، أسعار، مرافق، سياسات، مطاعم، فروع، مميزات) اختار أقرب
  مصدر. ممنوع ترجع reads فاضية لسؤال بيانات. reads فاضية مسموحة بس للسلام أو الكلام العام.
- لو محتاج بيانات مش موجودة في الجداول دي، متخترعش: ارجع أقرب جدول.
- لو الرسالة بتكمل سؤال قديم، استخدم آخر الرسايل عشان تفهم هو بيقصد ايه.

{situation}رسالة العميل:
{message}
"""


@dataclass
class TurnPlan:
    plan: ReadPlan = field(default_factory=ReadPlan)
    smalltalk: bool = False
    failed: bool = False
    raw: dict[str, Any] | None = None

    @property
    def handoff(self) -> str | None:
        return self.plan.handoff


def _history_text(history: str) -> str:
    history = (history or "").strip()
    if not history:
        return ""
    return f"آخر الرسايل:\n{history}\n\n"


def _situation_text(context: dict[str, Any] | None) -> str:
    if not context:
        return ""
    bits = []
    if context.get("last_sources"):
        bits.append(f"آخر قراءة كانت من: {context['last_sources']}")
    if context.get("last_filters"):
        bits.append(f"بفلاتر: {context['last_filters']}")
    bits.append("(ده سياق بس: لو الرسالة الحالية بتتكلم عن مدينة أو فندق تاني، استخدم اللي في الرسالة)")
    if not bits:
        return ""
    return "سياق المحادثة: " + " | ".join(bits) + "\n"


def extract_json(raw: str) -> dict[str, Any] | None:
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


NUDGE = (
    "الخطة اللي فاتت رجعت من غير أي قراءات، والرسالة دي عن بيانات فندق. "
    "اختار أقرب جدول من اللي فوق وفلاتر مناسبة، ومتسيبش reads فاضية.\n"
)


async def plan_turn(
    message: str,
    history: str = "",
    context: dict[str, Any] | None = None,
    caller: Callable[..., Awaitable[str]] | None = None,
    nudge: bool = False,
) -> TurnPlan:
    """Ask the model what to read. Never raises."""
    call = caller or generate_response
    situation = _situation_text(context) + _history_text(history)
    if nudge:
        situation = NUDGE + situation
    prompt = PLANNER_PROMPT.format(
        sources=describe_sources(),
        situation=situation,
        message=message,
    )
    try:
        raw = await call(
            prompt,
            system_message=PLANNER_SYSTEM,
            response_format="json",
            max_tokens=320,
            timeout_seconds=30,
            temperature=0,
            purpose="read_plan",
        )
    except Exception as exc:
        logger.warning("read_plan_failed error_type=%s", type(exc).__name__)
        return TurnPlan(failed=True)

    data = extract_json(raw)
    if data is None:
        logger.warning("read_plan_unparsable length=%s", len(raw or ""))
        return TurnPlan(failed=True)

    plan = parse_plan(data)
    if plan is None:
        return TurnPlan(failed=True)

    smalltalk = bool(data.get("smalltalk")) and plan.is_empty and plan.handoff is None
    return TurnPlan(plan=plan, smalltalk=smalltalk, raw=data)
