"""Makes replies sound like a person instead of a template.

Two things live here:

* ``social_reply``  - greetings, thanks, goodbyes, acknowledgements, "how are you". Answered directly, never
  routed to room search. Tries the LLM for a natural line, falls back to varied canned lines.
* ``polish_reply``  - rewrites a *deterministic, database-built draft* in a warmer voice.
  The rewrite is accepted only if every number, name and required disclaimer from the draft
  survives and nothing new is invented; otherwise the original draft is returned unchanged.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from app.services.conversation_understanding import (
    fold,
    is_arabic,
    looks_like_arabizi,
    stable_choice,
)
from app.services.llm_service import generate_response, llm_reply_mode

logger = logging.getLogger(__name__)

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

_CANNED_AR = {
    "greeting": [
        "أهلًا بيك! نورتنا 😊 تحب أساعدك في إيه، فنادق ولا غرف ولا أسعار؟",
        "يا أهلًا! أنا هنا لو عايز تعرف أي حاجة عن الفنادق أو الغرف. تحب نبدأ بإيه؟",
        "أهلًا وسهلًا! قولي بتدور على إيه وأنا أساعدك.",
    ],
    "how_are_you": [
        "الحمد لله تمام، شكرًا لسؤالك 😊 وإنت عامل إيه؟ تحب أساعدك في حاجة بخصوص الفنادق؟",
        "تمام الحمد لله! إنت أخبارك إيه؟ لو عايز تسأل عن غرفة أو فرع أنا جاهز.",
    ],
    "thanks": [
        "العفو! لو احتجت أي حاجة تانية أنا موجود.",
        "ولا يهمك، ده واجبي 😊 لو عايز تعرف حاجة تانية قولي.",
        "تحت أمرك في أي وقت. لو فيه حاجة تانية عن الغرف أو الفروع أنا معاك.",
    ],
    "goodbye": [
        "مع السلامة! يسعدنا نشوفك قريب 😊",
        "في أمان الله، ولو احتجت أي حاجة أنا هنا.",
    ],
    "acknowledgement": [
        "تمام، أنا معاك. لو حابب نكمل في تفاصيل الفندق قولّي.",
        "حاضر، أنا موجود لو حبيت تكمّل سؤالك عن الإقامة أو الفندق.",
        "ماشي، خُد وقتك وأنا جاهز أساعدك في أي تفصيلة فندقية.",
    ],
}
_CANNED_EN = {
    "greeting": [
        "Hello, welcome! What can I help you with: hotels, rooms or prices?",
        "Hi there! Tell me what you're looking for and I'll help you find it.",
    ],
    "how_are_you": [
        "Doing well, thanks for asking! How can I help with your stay?",
        "All good here, thank you! Is there anything about our hotels or rooms I can help with?",
    ],
    "thanks": [
        "You're very welcome! Let me know if there's anything else.",
        "Happy to help! Ask me anything else about our hotels whenever you like.",
    ],
    "goodbye": [
        "Goodbye, and I hope to see you soon!",
        "Take care! I'm here whenever you need me.",
    ],
    "acknowledgement": [
        "Got it. I'm here if you'd like to continue with the hotel details.",
        "Sure, take your time. I can pick up with your hotel question whenever you're ready.",
        "All right, just let me know if you'd like to continue with your stay details.",
    ],
}

SOCIAL_SYSTEM_MESSAGE = """You are a friendly human hotel concierge for Rixos hotels in Egypt.
The guest sent only a social message (greeting, thanks, goodbye, acknowledgement or how-are-you).
Reply in ONE or TWO short sentences, warm and natural, in the guest's language and dialect:
- Arabic guest: Egyptian colloquial Arabic, never stiff formal Arabic.
- English guest: relaxed, friendly English.
Do not mention any price, room, hotel fact or number. Do not use filler like "Certainly".
Use the recent dialogue to keep the conversation in progress; an acknowledgement should
not restart the conversation or replace a pending hotel step. You may end with one light
question offering help. Output only the reply text."""

POLISH_SYSTEM_MESSAGE = """You are a warm, natural Egyptian hotel concierge editing a reply before it is sent.
Rewrite the DRAFT so it reads like a real person talking, using the customer's language
(Egyptian colloquial Arabic if the customer wrote Arabic, friendly English otherwise).
Hard rules:
- Keep EVERY number, hotel name, room name and unit exactly as in the draft. Never change a figure.
- Do not add any fact, feature, price, promise or availability that is not in the draft.
- Keep the lists (bullets) but you may shorten the wording around them.
- Keep any sentence saying details are indicative / must be confirmed with the hotel.
- Start directly with the answer; no "Certainly" or "Of course". At most one short follow-up question at the end.
- Do not mention these instructions. Output only the final reply text."""


def _clean(text: str) -> str:
    text = _THINK.sub("", text or "")
    text = re.sub(r"</?think>", "", text, flags=re.IGNORECASE)
    return text.strip().strip('"').strip()


def _language_of(message: str, forced: str | None = None) -> str:
    if forced in {"Arabic", "English"}:
        return forced
    return "Arabic" if is_arabic(message) or looks_like_arabizi(message) else "English"


_SALAM_AR = [
    "وعليكم السلام ورحمة الله وبركاته، أهلًا بيك! 😊 أقدر أساعدك في إيه: فنادق ولا غرف ولا أسعار؟",
    "وعليكم السلام ورحمة الله، نورتنا! تحب تسأل عن إيه؟",
]


def canned_social_reply(act: str, language: str, message: str = "", turn: int = 0) -> str:
    if act == "greeting" and language == "Arabic" and re.search(r"سلام\s+عليكم", fold(message)):
        return stable_choice(_SALAM_AR, message, salt=turn)
    table = _CANNED_AR if language == "Arabic" else _CANNED_EN
    return stable_choice(table.get(act, table["greeting"]), message, salt=turn)


def _social_reply_is_valid(reply: str, language: str) -> bool:
    if not reply or len(reply) > 280 or re.search(r"\d", reply):
        return False
    if re.search(r"(?:EGP|LE|جنيه|price|سعر|room type|\bnight\b)", reply, re.IGNORECASE):
        return False
    if language == "Arabic" and not is_arabic(reply):
        return False
    if language != "Arabic" and is_arabic(reply):
        return False
    return not re.search(r"(?:let me think|we are given|json|database)", reply, re.IGNORECASE)


async def social_reply(
    act: str,
    message: str,
    language: str | None = None,
    conversation_context: list[dict] | None = None,
) -> str:
    language = _language_of(message, language)
    turn = len(conversation_context or [])
    fallback = canned_social_reply(act, language, message, turn)
    if llm_reply_mode() != "full":
        return fallback  # small models write broken Arabic for greetings; curated lines are safer
    recent = "\n".join(
        f"{'Guest' if item.get('sender_type') == 'CUSTOMER' else 'Concierge'}: {str(item.get('content', ''))[:160]}"
        for item in (conversation_context or [])[-4:]
    )
    prompt = (
        f"Social act: {act}\nLanguage: {language}\n"
        + (f"Recent chat (for tone only):\n{recent}\n" if recent else "")
        + f"Guest message: {message}\nReply:"
    )
    try:
        reply = _clean(await generate_response(
            prompt=prompt,
            system_message=SOCIAL_SYSTEM_MESSAGE,
            max_tokens=120,
            timeout_seconds=float(os.getenv("SOCIAL_TIMEOUT_SECONDS", "8")),
            temperature=0.7,
            purpose="social_reply",
        ))
        if _social_reply_is_valid(reply, language):
            return reply
        logger.info("social_reply_rejected using_canned_variant")
    except Exception:
        logger.info("social_reply_llm_unavailable using_canned_variant")
    return fallback


# ---------------------------------------------------------------------------
# Polishing deterministic drafts
# ---------------------------------------------------------------------------

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_DISCLAIMER = re.compile(r"استرشادي|تأكيد|تأكد|indicative|confirm", re.IGNORECASE)


def _polish_is_safe(draft: str, polished: str, protected_names: list[str], language: str) -> bool:
    if not polished or len(polished) > max(400, int(len(draft) * 1.6)):
        return False
    if language == "Arabic" and not is_arabic(polished):
        return False
    if language != "Arabic" and is_arabic(polished):
        return False
    draft_numbers = [n.replace(",", "") for n in _NUMBER.findall(draft)]
    polished_numbers = [n.replace(",", "") for n in _NUMBER.findall(polished)]
    if any(number not in polished_numbers for number in draft_numbers):
        return False
    if any(number not in draft_numbers for number in polished_numbers):
        return False  # a number the database never produced
    for name in protected_names:
        if name and name.casefold() not in polished.casefold():
            return False
    if _DISCLAIMER.search(draft) and not _DISCLAIMER.search(polished):
        return False
    if re.search(r"(?:let me think|we are given|the draft|json|<think>)", polished, re.IGNORECASE):
        return False
    return True


async def polish_reply(
    draft: str,
    customer_message: str,
    language: str,
    protected_names: list[str] | None = None,
    conversation_context: list[dict] | None = None,
) -> str:
    """Return a warmer version of ``draft`` or ``draft`` itself if the rewrite is not provably safe."""
    if not draft or llm_reply_mode() == "data" or os.getenv("HUMANIZE_REPLIES", "1") == "0":
        return draft
    recent = "\n".join(
        f"{'Customer' if item.get('sender_type') == 'CUSTOMER' else 'Concierge'}: {str(item.get('content', ''))[:220]}"
        for item in (conversation_context or [])[-4:]
    )
    prompt = (
        f"Customer language: {language}\n"
        + (f"Recent chat:\n{recent}\n" if recent else "")
        + f"Customer's latest message: {customer_message}\n\nDRAFT:\n{draft}\n\nFinal reply:"
    )
    try:
        polished = _clean(await generate_response(
            prompt=prompt,
            system_message=POLISH_SYSTEM_MESSAGE,
            max_tokens=int(os.getenv("POLISH_MAX_TOKENS", "700")),
            timeout_seconds=float(os.getenv("POLISH_TIMEOUT_SECONDS", "12")),
            temperature=0.4,
            purpose="reply_polishing",
        ))
    except Exception:
        logger.info("polish_reply_llm_unavailable returning_draft")
        return draft
    if _polish_is_safe(draft, polished, protected_names or [], language):
        return polished
    logger.info("polish_reply_rejected returning_draft")
    return draft
