"""Deterministic understanding of how real guests write (Egyptian Arabic, Arabizi, English).

Nothing in this module calls an LLM or the database, so it behaves identically in
tests and in the browser. It answers four questions the LLM classifier used to
get wrong or never asked:

1. Is the message just a greeting / thanks / goodbye (not a hotel request)?
2. Is the customer typing Arabic in Latin letters ("3ayez ogha ...")?
3. What room specification did the customer ask for? Bedrooms, beds and maximum
   capacity are three different things and are parsed separately.
4. Which rooms match, which are close, and exactly how do they differ?
"""

from __future__ import annotations

import re
import unicodedata
import zlib
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Iterable

from app.services.arabic_names import bilingual_room_name
from app.services.customer_localization_service import localize_catalog_term, unknown_arabic_record

# ---------------------------------------------------------------------------
# Text folding
# ---------------------------------------------------------------------------

_DIGIT_TABLE = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789",
)


def fold(value: str | None) -> str:
    """Normalise a customer message for *matching only* (never for display).

    Egyptians freely mix ة/ه, أ/ا/إ and ى/ي, so all of them are folded here.
    """
    text = unicodedata.normalize("NFKC", str(value or "")).casefold().translate(_DIGIT_TABLE)
    out: list[str] = []
    for ch in text:
        if ch == "\u0640" or unicodedata.combining(ch) or "\u064b" <= ch <= "\u065f" or ch == "\u0670":
            continue
        out.append({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}.get(ch, ch))
    text = "".join(out)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def is_arabic(text: str | None) -> bool:
    return bool(re.search(r"[\u0600-\u06ff]", str(text or "")))


# ---------------------------------------------------------------------------
# Arabizi (Arabic typed with Latin letters)
# ---------------------------------------------------------------------------

_ARABIZI_TOKENS = {
    "3ayez", "3ayz", "3ayza", "3ayzeen", "3awez", "3awz", "3ayes", "ayz", "ayez", "aiz", "ayza",
    "3andkom", "3andak", "3andokom", "3ndkom",
    "ghorfa", "ghorfah", "ghurfa", "ghoraf", "ogha", "oda", "odah", "oda", "ozah", "owda", "ouda", "odet",
    "fondo2", "fonduq", "fando2", "fandaq",
    "kam", "bekam", "bkam", "be kam", "sa3r", "se3r", "as3ar", "as3ar",
    "ezay", "ezayak", "ezzayak", "ezayek", "fen", "feen", "eh", "eih", "ehh", "leh", "lih", "ya3ni",
    "ahsan", "a7san", "a7sn", "afdal", "afdal", "afdl", "fare3", "far3", "fro3", "fro3",
    "sar2er", "sarir", "sareer", "asera", "sar4er", "sareeren",
    "shokran", "shukran", "mersi", "merci", "tamam", "tmam", "mashi", "mesh", "msh", "mesh",
    "dlw2ty", "dlwa2ty", "delwa2ty", "delwaqty", "bokra", "elnaharda", "enharda",
    "7aga", "haga", "7agat", "7ag", "kol", "kolo", "bs", "bas", "elly", "ely", "elli", "da", "dah", "dy", "di", "dol",
    "ma3", "ma3a", "bel", "bi", "fe", "fi", "men", "3ala", "3la", "3shan", "3lshan",
    "ah", "aywa", "ayoa", "la2", "la", "mashy", "ya", "bashmohandes", "basha",
    "7agz", "7agez", "ha7gez", "7agzy", "7aga", "hagz",
    "ow3a", "ofa", "sa7ba", "so7ab", "afrad", "fard", "ashkhas", "shakhs",
    "tefl", "atfal", "tefla", "3eela", "3ela", "3a2ela",
    "ba7r", "bahr", "bahry", "7amam", "pool", "mas7a", "masbah", "masba7",
}
_ARABIZI_DIGIT_WORDS = re.compile(r"(?<![a-z0-9])[a-z]*[2356789][a-z]+[a-z0-9]*|(?<![a-z0-9])[a-z]+[2356789][a-z]*", re.I)


def looks_like_arabizi(text: str | None) -> bool:
    """True when a Latin-script message is clearly Egyptian Arabic ("3ayez ghorfa le 4 afrad")."""
    raw = str(text or "")
    if is_arabic(raw):
        return False
    tokens = re.findall(r"[a-z0-9]+", raw.casefold())
    if len(tokens) < 2:
        return False
    hits = sum(1 for token in tokens if token in _ARABIZI_TOKENS)
    digit_letter = sum(
        1 for token in tokens
        if re.search(r"[a-z]", token) and re.search(r"[2356789]", token) and not re.fullmatch(r"\d+(?:st|nd|rd|th)", token)
    )
    return hits >= 2 or digit_letter >= 1 and hits >= 1 or (digit_letter >= 2)


# ---------------------------------------------------------------------------
# Social acts: greetings, thanks, goodbyes
# ---------------------------------------------------------------------------

_THANKS = (
    r"شكرا(?:\s+(?:جزيلا|كتير|ليك|ليكي|ليكم|لك|لكم|جدا|يا\s+\w+))?|شكرا|متشكر\w*|مشكور\w*|تسلم\w*(?:\s+ايد\w*)?|"
    r"الف\s+شكر|الف\s+الف\s+شكر|ميرسي\w*|مرسي\w*|كتر\s+خيرك\w*|جزاك\s+الله\s+خيرا|جزاكم\s+الله\s+خيرا|"
    r"بارك\s+الله\s+فيك\w*|يعطيك\s+العافيه|الله\s+يكرمك\w*|ربنا\s+يخليك\w*|يخليك|"
    r"thanks?(?:\s+a\s+lot|\s+so\s+much)?|thank\s+you(?:\s+(?:so\s+much|very\s+much))?|thx|tysm|ty|much\s+appreciated|appreciate\s+it|cheers|"
    r"shokran|shukran|mersi|merci"
)
_GOODBYE = (
    r"مع\s+السلامه|في\s+امان\s+الله|الي\s+اللقاء|الى\s+اللقاء|باي(?:\s+باي)?|يلا\s+سلام|سلام\s+عليكم\s+ورحمه|"
    r"تصبح\s+علي\s+خير|تصبحوا\s+علي\s+خير|يلا\s+باي|"
    r"bye(?:\s+bye)?|good\s?bye|see\s+you(?:\s+(?:later|soon))?|good\s+night|take\s+care|talk\s+later|ttyl"
)
_HOW_ARE_YOU = (
    r"ازيك\w*|ازاي\s+حالك\w*|عامل\s+(?:ايه|اي)|عامله\s+(?:ايه|اي)|اخبارك(?:\s+ايه|\s+اي)?|اخبارك\w*|ايه\s+الاخبار|ايه\s+اخبارك|"
    r"how\s+are\s+you(?:\s+doing)?|how\s+r\s+u|how\s+is\s+it\s+going|how's\s+it\s+going|what'?s\s+up|whats\s+up|sup|"
    r"ezayak|ezayek|ezzayak|3amel\s+eh|3amel\s+eih|enta\s+ezay"
)
_GREETING = (
    r"السلام\s+عليكم(?:\s+ورحمه\s+الله(?:\s+وبركاته)?)?|سلام\s+عليكم|سلام|اهلا(?:\s+وسهلا)?(?:\s+بيك\w*)?|اهلين|يا\s+هلا|هلا(?:\s+والله)?|مرحبا(?:\s+بيك\w*)?|مراحب|"
    r"هاي|هاى|هالو|هلو|صباح\s+(?:الخير|النور|الفل|الورد)|مسا(?:ء)?\s+(?:الخير|النور|الفل|الورد)|نورت\w*|"
    r"hello|hi+|hey+|heya|hiya|yo|howdy|greetings|good\s+(?:morning|afternoon|evening)|morning|evening|"
    r"ahlan|ahlan\s+wa\s+sahlan|salam|salam\s+alaykom|marhaba|sabah\s+el\s+kheir|masa2\s+el\s+kheir"
)
_ACKNOWLEDGEMENT = (
    r"تمام|حاضر|ماشي|موافق(?:ه)?|اتفقنا|حسنا|حسنًا|اوكي|اوك|اه|ايوه|ايوا|اها|"
    r"yes|yeah|yep|yup|ok(?:ay)?|all\s+right|alright|sure|got\s+it|understood|sounds\s+good|great|fine"
)
_FILLER = {
    "يا", "باشا", "بيه", "استاذ", "استاذه", "فندق", "ليك", "ليكي", "ليكم", "لك", "لكم", "جدا", "اوي", "كتير", "خالص", "بجد", "يارب",
    "ان", "شاء", "الله", "ربنا", "وانت", "وانتي", "وانتم", "بخير", "الحمد", "لله", "كويس", "كويسه", "تمام", "طيب", "طب", "و", "انا", "انت",
    "ok", "okay", "so", "much", "very", "a", "lot", "you", "there", "again", "all", "everyone", "team", "friend", "man", "bro", "sir", "madam",
    "حبيبي", "حبيبتي", "غالي", "قمر", "يا", "صاحبي", "معلم", "يسطا", "دكتور", "هانم", "فنادق", "ريكسوس", "rixos", "كده", "دلوقتي", "للمره", "المره", "دي",
    "على", "علي", "كل", "حاجه", "حاجة", "المساعده", "مساعدتك", "مساعدتكم", "تعبتك", "تعبتكم", "ولا", "يعني", "والله", "فعلا", "برضو", "ايضا", "و", "كمان",
}

_SOCIAL_PATTERNS = (
    ("thanks", re.compile(rf"(?<![\w])(?:{_THANKS})(?![\w])")),
    ("goodbye", re.compile(rf"(?<![\w])(?:{_GOODBYE})(?![\w])")),
    ("how_are_you", re.compile(rf"(?<![\w])(?:{_HOW_ARE_YOU})(?![\w])")),
    ("greeting", re.compile(rf"(?<![\w])(?:{_GREETING})(?![\w])")),
    ("acknowledgement", re.compile(rf"(?<![\w])(?:{_ACKNOWLEDGEMENT})(?![\w])")),
)


def detect_social_act(message: str | None) -> str | None:
    """Return a social act only when no real question or request remains.

    A message such as "شكرا، طب والأسعار كام؟" returns None because content words remain.
    Plain confirmations are detected here; Chat keeps them on a pending hotel step
    when the preceding assistant turn asked the customer to confirm something.
    """
    text = fold(message)
    if not text or len(text.split()) > 9:
        return None
    found: list[str] = []
    remainder = f" {text} "
    for name, pattern in _SOCIAL_PATTERNS:
        if pattern.search(remainder):
            found.append(name)
            remainder = pattern.sub(" ", remainder)
    if not found:
        return None
    leftovers = [token for token in remainder.split() if token not in _FILLER]
    if leftovers:
        return None
    for name in ("thanks", "goodbye", "how_are_you", "greeting", "acknowledgement"):
        if name in found:
            return name
    return None


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------

_WORD_NUMBERS = {
    "واحد": 1, "واحده": 1, "وحده": 1, "اتنين": 2, "تنين": 2, "اثنين": 2, "اثنان": 2, "اثنتين": 2, "ثنتين": 2,
    "ثلاثه": 3, "تلاته": 3, "ثلاث": 3, "تلات": 3, "اربعه": 4, "اربع": 4, "خمسه": 5, "خمس": 5, "سته": 6, "ست": 6,
    "سبعه": 7, "سبع": 7, "ثمانيه": 8, "تمانيه": 8, "ثمان": 8, "تمان": 8, "تسعه": 9, "تسع": 9, "عشره": 10, "عشر": 10,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_NUM = r"(\d{1,2}|" + "|".join(sorted(map(re.escape, _WORD_NUMBERS), key=len, reverse=True)) + r")"
_PFX = r"(?<![\w])[بلو]?"


def _to_int(token: str) -> int | None:
    token = token.strip()
    if token.isdigit():
        return int(token)
    return _WORD_NUMBERS.get(token)


def _first_number(pattern: str, text: str, group: int = 1) -> int | None:
    match = re.search(pattern, text)
    if not match:
        return None
    value = _to_int(match.group(group))
    return value if value and 0 < value <= 30 else None


def _expresses_solo_occupancy(text: str) -> bool:
    """Recognize solo occupancy from meaning cues, not complete sentence forms."""
    direct_solo = re.search(
        r"(?<![\w])(?:لوحدي|وحدي|solo|alone|by\s+myself|on\s+my\s+own|"
        r"single\s+travell?er)(?![\w])",
        text,
    )
    arabic_self_only = re.search(
        r"(?<![\w])(?:ليا|لي|لنفسي|نفسي|انا)\s+(?:انا\s+)?(?:بس|فقط)(?![\w])",
        text,
    )
    english_self_only = re.search(
        r"(?<![\w])(?:just|only|solely)\s+(?:for\s+)?(?:me|myself|my\s+own)(?![\w])|"
        r"(?<![\w])(?:me|myself|my\s+own)\s+(?:only|alone)(?![\w])",
        text,
    )
    return bool(direct_solo or arabic_self_only or english_self_only)


# ---------------------------------------------------------------------------
# Room requirements: bedrooms vs beds vs maximum capacity
# ---------------------------------------------------------------------------

_BED_KINDS = (
    ("king", r"king|كينج|كنج"),
    ("queen", r"queen|كوين"),
    ("twin", r"twin|توين|منفصل\w*"),
    ("double", r"double|دبل|مزدوج"),
    ("single", r"single|سنجل|مفرد"),
)


@dataclass
class RoomRequirements:
    bedrooms: int | None = None     # غرف النوم
    beds: int | None = None         # عدد الأسرّة
    bed_kind: str | None = None     # king / twin / double / queen / single
    guests: int | None = None       # السعة المطلوبة (إجمالي الأفراد)
    adults: int | None = None
    children: int | None = None
    view: str | None = None         # sea / garden / pool
    private_pool: bool = False

    def is_empty(self) -> bool:
        return not any((self.bedrooms, self.beds, self.bed_kind, self.guests, self.adults, self.children, self.view, self.private_pool))

    def merged_over(self, previous: "RoomRequirements | None") -> "RoomRequirements":
        """Keep the previous turn's criteria and let new values override them."""
        if previous is None:
            return self
        values = asdict(previous)
        for key, value in asdict(self).items():
            if value not in (None, False):
                values[key] = value
        return RoomRequirements(**values)

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in asdict(self).items() if value not in (None, False)}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "RoomRequirements | None":
        if not data:
            return None
        allowed = {name for name in cls.__dataclass_fields__}
        return cls(**{key: value for key, value in data.items() if key in allowed})


_PERSON = r"(?:افراد|فرد|اشخاص|شخص|نفر|انفار|ضيوف|ضيف|ناس|people|persons?|guests?|pax|ppl|travell?ers?)"
_ROOM_WORD = r"(?:غرفه|غرف|اوضه|اوض|اوضتين|غرفتين|روم|rooms?|suite|suites|جناح|اجنحه|فيلا|فيلات|villa|villas|شاليه)"


def parse_room_requirements(message: str | None) -> RoomRequirements:
    text = fold(message)
    req = RoomRequirements()
    if not text:
        return req

    # -- bedrooms (غرف النوم) ------------------------------------------------
    if re.search(r"(?<![\w])(?:غرفتين|غرفتان|اوضتين|اوضتان)\s+نوم", text):
        req.bedrooms = 2
    else:
        req.bedrooms = (
            _first_number(rf"{_PFX}{_NUM}\s*(?:غرف|غرفه|اوض|اوضه)?\s*نوم(?![\w])", text)
            or _first_number(rf"(?<![\w]){_NUM}[\s-]*(?:bed\s*rooms?|bedrooms?|br|bdrm|bdr)(?![\w])", text)
            or _first_number(rf"(?<![\w])bed\s*rooms?\s*[:=]?\s*{_NUM}(?![\w])", text)
        )
        if req.bedrooms is None and re.search(r"(?<![\w])(?:غرفه|اوضه)\s+نوم\s+(?:واحده|واحد|وحده)", text):
            req.bedrooms = 1

    # -- beds (الأسرّة) ---------------------------------------------------------
    if re.search(r"(?<![\w])[بل]?(?:سريرين|سريران)(?![\w])", text):
        req.beds = 2
    else:
        req.beds = (
            _first_number(rf"{_PFX}{_NUM}\s*(?:اسره|سرير|سراير|beds?)(?![\w])", text)
            or _first_number(rf"(?<![\w])(?:اسره|سراير|beds?)\s*[:=]?\s*{_NUM}(?![\w])", text)
        )
        if req.beds is None and re.search(r"(?<![\w])[بل]?سرير\s+(?:واحد|كبير|كينج|كنج|دبل|كوين|سنجل)", text):
            req.beds = 1
    for kind, pattern in _BED_KINDS:
        if re.search(rf"(?<![\w]){pattern}(?![\w])", text):
            req.bed_kind = kind
            break
    single_bed_count = bool(re.search(r"(?<![\w])single\s+bed(?![\w])", text))
    if req.beds is None and single_bed_count:
        # "Single bed" expresses one bed; "single room" alone must not become
        # a bed-count requirement.
        req.beds = 1
    if single_bed_count and req.bed_kind == "single":
        # Here "single bed" is a count phrase, not a single-size bed filter.
        req.bed_kind = None
    if req.beds is None and re.search(r"(?<![\w])(?:ب)?سرير(?![\w])", text):
        # Arabic singular "bed" (including colloquial "بسرير"). The plural
        # forms سريرين / سريران do not match this word boundary.
        req.beds = 1
    if req.bed_kind == "twin" and req.beds is None:
        req.beds = 2

    # -- guests / maximum capacity (السعة) ----------------------------------
    req.guests = (
        _first_number(rf"{_PFX}{_NUM}\s*{_PERSON}(?![\w])", text)
        or _first_number(rf"(?<![\w])(?:احنا|we\s+are|we\s+re|party\s+of|group\s+of|family\s+of|عيله\s+من|عائله\s+من|مجموعه\s+من|عددنا)\s*{_NUM}(?![\w])", text)
        or _first_number(rf"(?<![\w])(?:تسع|تستوعب|تكفي|تكفيني|تنفع|sleeps|fits|accommodates?|capacity\s+of|max(?:imum)?(?:\s+capacity)?)\s+(?:ل|لـ|for)?\s*{_NUM}(?![\w])", text)
        or _first_number(rf"(?:^|\s)(?:ل|for)\s*{_NUM}\s*$", text)
    )
    if req.guests is None and re.search(r"(?<![\w])[لب]?(?:شخصين|فردين|نفرين|ضيفين|شخصان|فردان)(?![\w])", text):
        req.guests = 2
    req.adults = _first_number(rf"{_PFX}{_NUM}\s*(?:بالغين|بالغ|كبار|adults?)(?![\w])", text)
    req.children = _first_number(rf"{_PFX}{_NUM}\s*(?:اطفال|طفل|عيال|ولاد|اولاد|صغار|kids?|children|child)(?![\w])", text) \
        or _first_number(rf"(?<![\w])(?:اطفال|kids?|children)\s*[:=]?\s*{_NUM}(?![\w])", text)
    if req.children is None:
        if re.search(r"(?<![\w])(?:طفلين|ولدين|بنتين)(?![\w])", text):
            req.children = 2
        elif re.search(r"(?<![\w])(?:و|مع|plus|and|with)\s*(?:طفل|ولد|بنت|child|kid)(?![\w])", text):
            req.children = 1
    if req.adults and req.children is not None:
        req.guests = req.adults + req.children  # "2 adults and 2 children" means 4 guests
    if req.guests is None and re.search(
        r"(?<![\w])(?:لوحدي|وحدي|solo|alone|by\s+myself|just\s+me|single\s+traveller|single\s+traveler|"
        r"ل?(?:شخص|فرد|ضيف|نفر)\s+واحد)(?![\w])",
        text,
    ):
        req.guests = 1
    if req.guests is None and _expresses_solo_occupancy(text):
        req.guests = 1
    if req.guests is None and re.search(
        r"(?<![\w])(?:انا\s+و(?:زوجتي|مراتي|خطيبتي|زوجي|جوزي|حبيبتي)|couple|honeymoon|شهر\s+العسل|هنمون)(?![\w])", text
    ):
        req.guests = 2

    # -- view / private pool ------------------------------------------------
    if re.search(r"(?<![\w])[بل]?(?:مسبح|حمام\s+سباحه|بيسين)\s+(?:خاص|خصوصي)(?![\w])|private\s+(?:swimming\s+)?pool", text):
        req.private_pool = True
    if re.search(r"(?:علي|على|اطلاله|مطله?|تطل|مواجه\w*|view)\s*(?:علي|على)?\s*(?:ال)?(?:بحر|sea|ocean)|(?:بحر\w*|sea|ocean)\s+view|sea\s*view", text):
        req.view = "sea"
    elif re.search(r"(?:اطلاله|مطله?|تطل|view)\s*(?:علي|على)?\s*(?:ال)?(?:حديقه|جنينه|garden)|garden\s+view", text):
        req.view = "garden"
    elif re.search(r"(?:اطلاله|مطله?|تطل)\s*(?:علي|على)?\s*(?:ال)?(?:مسبح|pool)|pool\s+view", text):
        req.view = "pool"
    elif re.search(r"(?<![\w])(?:ع|على)\s+(?:ال)?(?:جنينه|حديقه)(?![\w])", text):
        # Common Egyptian shorthand: "ع الجنينة" means garden-facing.
        req.view = "garden"
    return req


def mentions_room(message: str | None) -> bool:
    return bool(re.search(rf"(?<![\w]){_ROOM_WORD}(?![\w])|(?<![\w])(?:اوضتي|غرفتي)", fold(message)))


def is_room_feature_question(message: str | None) -> bool:
    """Identify questions whose subject is room features rather than hotel facilities."""
    text = fold(message)
    room_subject = mentions_room(message) or bool(re.search(
        r"(?<![\w])(?:ال)?(?:غرفه|غرف|اوضه|اوض|جناح|اجنحه)(?![\w])", text
    ))
    feature_terms = bool(re.search(
        r"features?|amenities|attributes|specifications?|differences?|"
        r"مميزات|ميزات|خصائص|مواصفات|الفرق|قارن|تفاصيل",
        text,
    ))
    return room_subject and feature_terms


def is_room_spec_request(message: str | None) -> bool:
    """A room request that carries at least one concrete specification."""
    req = parse_room_requirements(message)
    return not req.is_empty() and (mentions_room(message) or bool(req.bedrooms or req.beds or req.bed_kind))


# ---------------------------------------------------------------------------
# Ordinals ("the second one", "التانية", "الأخيرة")
# ---------------------------------------------------------------------------

_ORDINALS = (
    (0, r"(?:ال)?اول(?:ي|ا|ه)?(?:نيه)?|first|1st"),
    (1, r"(?:ال)?تاني(?:ه)?|(?:ال)?ثاني(?:ه)?|second|2nd"),
    (2, r"(?:ال)?تالت(?:ه)?|(?:ال)?ثالث(?:ه)?|third|3rd"),
    (3, r"(?:ال)?رابع(?:ه)?|fourth|4th"),
    (-1, r"(?:ال)?اخير(?:ه)?|اخر\s+واحد(?:ه)?|last(?:\s+one)?"),
)


def resolve_ordinal(message: str | None, count: int) -> int | None:
    """Index of the item the customer points at, or None. Never fires for hotels/branches."""
    text = fold(message)
    if count <= 0 or re.search(r"(?<![\w])(?:ال)?(?:فندق|فرع|فنادق|فروع)(?![\w])|(?<![\w])(?:hotel|branch|property)(?![\w])", text):
        return None
    for index, pattern in _ORDINALS:
        if re.search(rf"(?<![\w])(?:{pattern})(?![\w])", text):
            real = count - 1 if index == -1 else index
            return real if 0 <= real < count else None
    return None


# ---------------------------------------------------------------------------
# Reading a room's real numbers
# ---------------------------------------------------------------------------

@dataclass
class BedInfo:
    count: int
    approximate: bool = False


def parse_bed_info(bed_type: str | None, bedroom_count: int | None = None) -> BedInfo | None:
    """Count beds from the stored description ("1 King Bed and Twin Beds in Additional Bedrooms")."""
    if not bed_type:
        return None
    total = 0
    known = False
    approximate = False
    for segment in re.split(r"\band\b|,|&|\+", str(bed_type).casefold()):
        segment = segment.strip()
        if not segment:
            continue
        numbered = re.match(r"(\d+)\s*(?:x\s*)?[a-z\- ]*?beds?\b", segment)
        if numbered:
            total += int(numbered.group(1))
            known = True
        elif re.search(r"\btwin beds\b", segment):
            beds = 2
            if "additional" in segment:
                approximate = True
                if bedroom_count and bedroom_count > 1:
                    beds = 2 * (bedroom_count - 1)
            total += beds
            known = True
        elif "bed" in segment:
            total += 1
            known = True
    return BedInfo(total, approximate) if known else None


def room_capacity(room: Any) -> int | None:
    """Maximum guests the room holds (not beds, not bedrooms)."""
    occupancy = getattr(room, "max_occupancy", None)
    if occupancy:
        return int(occupancy)
    adults = getattr(room, "max_adults", None)
    if adults:
        return int(adults) + int(getattr(room, "max_children", 0) or 0)
    return None


def _has_private_pool(room: Any) -> bool:
    return bool(getattr(room, "has_private_pool", None)) or getattr(room, "pool_access_type", None) == "PRIVATE_POOL"


def _view_matches(room: Any, view: str) -> bool | None:
    text = fold(" ".join(str(getattr(room, field, "") or "") for field in ("view_type", "name")))
    if not getattr(room, "view_type", None):
        return None
    keys = {"sea": ("sea", "بحر", "ocean", "beach", "lagoon"), "garden": ("garden", "park", "حديقه"), "pool": ("pool", "مسبح")}[view]
    return any(key in text for key in keys)


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

@dataclass
class RoomMatch:
    room: Any
    satisfied: list[str] = field(default_factory=list)
    mismatches: list[tuple[str, Any, Any]] = field(default_factory=list)  # (dimension, wanted, actual)
    unknown: list[str] = field(default_factory=list)
    distance: float = 0.0

    @property
    def exact(self) -> bool:
        return not self.mismatches and not self.unknown

    @property
    def possible(self) -> bool:
        return not self.mismatches and bool(self.unknown)


@dataclass
class RoomSearchOutcome:
    requirements: RoomRequirements
    exact: list[RoomMatch]
    possible: list[RoomMatch]
    near: list[RoomMatch]
    others: int


def evaluate_room(room: Any, req: RoomRequirements) -> RoomMatch:
    match = RoomMatch(room=room)
    capacity = room_capacity(room)
    bedrooms = getattr(room, "bedroom_count", None)
    bed_info = parse_bed_info(getattr(room, "bed_type", None), bedrooms)

    if req.bedrooms is not None:
        if bedrooms is None:
            match.unknown.append("bedrooms")
        elif bedrooms == req.bedrooms:
            match.satisfied.append("bedrooms")
        else:
            match.mismatches.append(("bedrooms", req.bedrooms, bedrooms))
            match.distance += abs(bedrooms - req.bedrooms)
    if req.beds is not None:
        if bed_info is None:
            match.unknown.append("beds")
        elif bed_info.count == req.beds:
            match.satisfied.append("beds")
        else:
            match.mismatches.append(("beds", req.beds, bed_info.count))
            match.distance += abs(bed_info.count - req.beds) * 0.5
    if req.bed_kind:
        stored = str(getattr(room, "bed_type", "") or "").casefold()
        if not stored:
            match.unknown.append("bed_kind")
        elif req.bed_kind in stored:
            match.satisfied.append("bed_kind")
        else:
            match.mismatches.append(("bed_kind", req.bed_kind, getattr(room, "bed_type", None)))
            match.distance += 0.5
    if req.guests is not None:
        if capacity is None:
            match.unknown.append("capacity")
        elif capacity >= req.guests:
            match.satisfied.append("capacity")
        else:
            match.mismatches.append(("capacity", req.guests, capacity))
            match.distance += (req.guests - capacity)
    if req.adults is not None:
        if getattr(room, "max_adults", None) is None:
            match.unknown.append("adults")
        elif room.max_adults >= req.adults:
            match.satisfied.append("adults")
        else:
            match.mismatches.append(("adults", req.adults, room.max_adults))
            match.distance += req.adults - room.max_adults
    if req.children is not None:
        if getattr(room, "max_children", None) is None:
            match.unknown.append("children")
        elif room.max_children >= req.children:
            match.satisfied.append("children")
        else:
            match.mismatches.append(("children", req.children, room.max_children))
            match.distance += req.children - room.max_children
    if req.view:
        verdict = _view_matches(room, req.view)
        if verdict is None:
            match.unknown.append("view")
        elif verdict:
            match.satisfied.append("view")
        else:
            match.mismatches.append(("view", req.view, getattr(room, "view_type", None)))
            match.distance += 1
    if req.private_pool:
        if _has_private_pool(room):
            match.satisfied.append("private_pool")
        else:
            match.mismatches.append(("private_pool", True, False))
            match.distance += 1
    return match


def search_rooms_by_requirements(rooms: Iterable[Any], req: RoomRequirements, near_limit: int = 3) -> RoomSearchOutcome:
    matches = [evaluate_room(room, req) for room in rooms]
    exact = [m for m in matches if m.exact]
    possible = [m for m in matches if m.possible]
    rest = sorted(
        (m for m in matches if m.mismatches),
        # accessible rooms are not a sensible "closest alternative" unless the guest asked for one
        key=lambda m: (m.distance, "accessible" in str(getattr(m.room, "name", "")).casefold(), -len(m.satisfied), str(getattr(m.room, "name", ""))),
    )
    near = rest[:near_limit] if not exact and not possible else []
    shown = len(exact) + len(possible) + len(near)
    return RoomSearchOutcome(req, exact, possible, near, max(0, len(matches) - shown))


# ---------------------------------------------------------------------------
# Customer-facing text (deterministic draft; the humanizer may reword it)
# ---------------------------------------------------------------------------

_BED_KIND_AR = {"king": "كينج", "queen": "كوين", "twin": "توين (سريرين منفصلين)", "double": "دبل", "single": "سنجل"}
_VIEW_AR = {"sea": "إطلالة بحرية", "garden": "إطلالة على الحديقة", "pool": "إطلالة على المسبح"}
_VIEW_EN = {"sea": "a sea view", "garden": "a garden view", "pool": "a pool view"}


def describe_requirements(req: RoomRequirements, arabic: bool) -> str:
    parts: list[str] = []
    if arabic:
        if req.bedrooms: parts.append(f"{req.bedrooms} غرف نوم" if req.bedrooms > 2 else ("غرفة نوم واحدة" if req.bedrooms == 1 else "غرفتين نوم"))
        if req.beds: parts.append(f"{req.beds} أسرّة" if req.beds > 2 else ("سرير واحد" if req.beds == 1 else "سريرين"))
        if req.bed_kind: parts.append(f"سرير {_BED_KIND_AR[req.bed_kind]}")
        if req.guests: parts.append(f"سعة {req.guests} {_people_ar(req.guests)}")
        if req.adults: parts.append(f"{req.adults} بالغين")
        if req.children: parts.append(f"{req.children} أطفال")
        if req.view: parts.append(_VIEW_AR[req.view])
        if req.private_pool: parts.append("مسبح خاص")
        return "، ".join(parts)
    if req.bedrooms: parts.append(f"{req.bedrooms} bedroom{'s' if req.bedrooms != 1 else ''}")
    if req.beds: parts.append(f"{req.beds} bed{'s' if req.beds != 1 else ''}")
    if req.bed_kind: parts.append(f"a {req.bed_kind} bed")
    if req.guests: parts.append(f"room for {req.guests} guests")
    if req.adults: parts.append(f"{req.adults} adults")
    if req.children: parts.append(f"{req.children} children")
    if req.view: parts.append(_VIEW_EN[req.view])
    if req.private_pool: parts.append("a private pool")
    return ", ".join(parts)



_VIEW_TRANSLATIONS_AR = (
    ("panoramic sea view", "إطلالة بحرية بانورامية"), ("sea view", "إطلالة بحرية"), ("beach side view", "إطلالة جانبية على الشاطئ"),
    ("beachfront", "على الشاطئ مباشرة"), ("garden view", "إطلالة على الحديقة"), ("park view", "إطلالة على الحديقة العامة"),
    ("pool view", "إطلالة على المسبح"), ("lagoon view", "إطلالة على اللاجون"), ("resort view", "إطلالة على المنتجع"),
)


def view_text(value: str | None, arabic: bool) -> str | None:
    if not value:
        return None
    if not arabic:
        return str(value)
    return localize_catalog_term(str(value), "Arabic") or unknown_arabic_record("view")


def bed_text(value: str | None, arabic: bool) -> str | None:
    """Render a stored bed layout; unknown wording is acknowledged without copying English."""
    if not value:
        return None
    if not arabic:
        return str(value)
    text = str(value)
    replacements = (
        (r"(\d+)\s*King Beds?", lambda m: f"{m.group(1)} \u0633\u0631\u064a\u0631 \u0643\u064a\u0646\u062c"),
        (r"(\d+)\s*Queen Beds?", lambda m: f"{m.group(1)} \u0633\u0631\u064a\u0631 \u0643\u0648\u064a\u0646"),
        (r"(\d+)\s*Double Beds?", lambda m: f"{m.group(1)} \u0633\u0631\u064a\u0631 \u0645\u0632\u062f\u0648\u062c"),
        (r"(\d+)\s*Single Beds?", lambda m: f"{m.group(1)} \u0633\u0631\u064a\u0631 \u0645\u0641\u0631\u062f"),
        (r"(\d+)\s*Twin Beds?", lambda m: f"{m.group(1)} \u0633\u0631\u064a\u0631\u0627\u0646 \u0645\u0646\u0641\u0635\u0644\u0627\u0646"),
        (r"Twin Beds", "\u0633\u0631\u064a\u0631\u0627\u0646 \u0645\u0646\u0641\u0635\u0644\u0627\u0646"),
        (r"in Additional Bedrooms", "\u0641\u064a \u063a\u0631\u0641 \u0627\u0644\u0646\u0648\u0645 \u0627\u0644\u0625\u0636\u0627\u0641\u064a\u0629"),
        (r"in Main Bedroom", "\u0641\u064a \u063a\u0631\u0641\u0629 \u0627\u0644\u0646\u0648\u0645 \u0627\u0644\u0631\u0626\u064a\u0633\u064a\u0629"),
        (r"in Second Bedroom", "\u0641\u064a \u063a\u0631\u0641\u0629 \u0627\u0644\u0646\u0648\u0645 \u0627\u0644\u062b\u0627\u0646\u064a\u0629"),
        (r"\band\b", "\u0648"),
    )
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text if not re.search(r"[A-Za-z]", text) else unknown_arabic_record("feature")


def _people_ar(count: int) -> str:
    return "فرد" if count == 1 or count >= 11 else "أفراد"


def _children_ar(count: int) -> str:
    return "طفل" if count == 1 or count >= 11 else "أطفال"


def _room_line(room: Any, arabic: bool, price_text: str | None = None) -> str:
    name = bilingual_room_name(room.name, "Arabic" if arabic else "English")
    bedrooms = getattr(room, "bedroom_count", None)
    bed_info = parse_bed_info(getattr(room, "bed_type", None), bedrooms)
    capacity = room_capacity(room)
    adults, children = getattr(room, "max_adults", None), getattr(room, "max_children", None)
    size = getattr(room, "room_size_sqm", None)
    facts: list[str] = []
    if arabic:
        if bedrooms: facts.append(f"{bedrooms} غرفة نوم" if bedrooms == 1 else f"{bedrooms} غرف نوم")
        if bed_info:
            kind = f" ({bed_text(room.bed_type, True)})" if getattr(room, "bed_type", None) else ""
            facts.append(f"{bed_info.count} {'سرير' if bed_info.count == 1 else 'أسرّة'}{kind}")
        if capacity:
            detail = f" ({adults} بالغين + {children} {_children_ar(children)})" if adults and children else ""
            facts.append(f"السعة القصوى {capacity} {_people_ar(capacity)}{detail}")
        if size: facts.append(f"{float(size):g} م²")
        if getattr(room, "view_type", None): facts.append(view_text(room.view_type, True))
        if _has_private_pool(room): facts.append("مسبح خاص")
    else:
        if bedrooms: facts.append(f"{bedrooms} bedroom{'s' if bedrooms != 1 else ''}")
        if bed_info:
            kind = f" ({room.bed_type})" if getattr(room, "bed_type", None) else ""
            facts.append(f"{bed_info.count} bed{'s' if bed_info.count != 1 else ''}{kind}")
        if capacity:
            detail = f" ({adults} adults + {children} children)" if adults and children else ""
            facts.append(f"max capacity {capacity} guests{detail}")
        if size: facts.append(f"{float(size):g} m²")
        if getattr(room, "view_type", None): facts.append(str(room.view_type))
        if _has_private_pool(room): facts.append("private pool")
    if price_text:
        facts.append(price_text)
    return f"• {name}: " + " | ".join(facts)


def _difference_text(match: RoomMatch, arabic: bool) -> str:
    notes: list[str] = []
    for dimension, wanted, actual in match.mismatches:
        if arabic:
            notes.append({
                "bedrooms": f"غرف النوم {actual} بدل {wanted}",
                "beds": f"عدد الأسرّة {actual} بدل {wanted}",
                "bed_kind": "نوع السرير مختلف",
                "capacity": f"السعة القصوى {actual} بدل {wanted}",
                "adults": f"البالغين لحد {actual} بدل {wanted}",
                "children": f"الأطفال لحد {actual} بدل {wanted}",
                "view": "الإطلالة مش زي المطلوب",
                "private_pool": "مفيهاش مسبح خاص",
            }[dimension])
        else:
            notes.append({
                "bedrooms": f"{actual} bedrooms instead of {wanted}",
                "beds": f"{actual} beds instead of {wanted}",
                "bed_kind": "a different bed type",
                "capacity": f"max capacity {actual} instead of {wanted}",
                "adults": f"up to {actual} adults instead of {wanted}",
                "children": f"up to {actual} children instead of {wanted}",
                "view": "a different view",
                "private_pool": "no private pool",
            }[dimension])
    return ("، " if arabic else ", ").join(notes)


def _how_they_differ(matches: list[RoomMatch], arabic: bool) -> str | None:
    if len(matches) < 2:
        return None
    rooms = [m.room for m in matches]
    notes: list[str] = []
    sizes = {float(r.room_size_sqm) for r in rooms if getattr(r, "room_size_sqm", None)}
    views = {str(r.view_type) for r in rooms if getattr(r, "view_type", None)}
    caps = {room_capacity(r) for r in rooms if room_capacity(r)}
    pools = {_has_private_pool(r) for r in rooms}
    if arabic:
        if len(sizes) > 1: notes.append(f"المساحة من {min(sizes):g} لـ {max(sizes):g} م²")
        if len(views) > 1: notes.append("الإطلالة بتختلف")
        if len(caps) > 1: notes.append(f"السعة القصوى من {min(caps)} لـ {max(caps)}")
        if len(pools) > 1: notes.append("بعضها فيه مسبح خاص وبعضها لأ")
        return ("الفرق بينهم: " + "، ".join(notes) + ".") if notes else None
    if len(sizes) > 1: notes.append(f"size ranges from {min(sizes):g} to {max(sizes):g} m²")
    if len(views) > 1: notes.append("views differ")
    if len(caps) > 1: notes.append(f"maximum capacity ranges from {min(caps)} to {max(caps)}")
    if len(pools) > 1: notes.append("only some have a private pool")
    return ("How they differ: " + "; ".join(notes) + ".") if notes else None


def format_room_match_reply(
    outcome: RoomSearchOutcome,
    hotel_name: str,
    language: str,
    prices: dict[int, str] | None = None,
    limit: int = 5,
) -> str:
    arabic = language == "Arabic"
    req = outcome.requirements
    wanted = describe_requirements(req, arabic)
    price_for = lambda room: (prices or {}).get(room.id)
    lines: list[str] = []
    clarifier_needed = sum(1 for v in (req.bedrooms, req.beds, req.guests) if v) >= 1

    if outcome.exact or outcome.possible:
        matches = (outcome.exact + outcome.possible)[:limit]
        if arabic:
            head = f"في {hotel_name} " + (
                f"الأنواع المطابقة لطلبك ({wanted}) عددها {len(matches)}:"
                if len(matches) > 1 else f"فيه نوع واحد مطابق لطلبك ({wanted}):"
            )
        else:
            head = f"At {hotel_name} " + (
                f"{len(matches)} room types fit what you asked for ({wanted}):"
                if len(matches) > 1 else f"one room type fits what you asked for ({wanted}):"
            )
        lines.append(head)
        lines += [_room_line(m.room, arabic, price_for(m.room)) for m in matches]
        unsure = [m for m in outcome.possible if m in matches]
        if unsure:
            names = "، ".join(m.room.name for m in unsure)
            lines.append(
                f"ملحوظة: بعض التفاصيل مش مسجلة لـ {names}، فلازم تتأكد منها مع الفندق." if arabic
                else f"Note: some details are not recorded for {names}, so please confirm them with the hotel."
            )
        diff = _how_they_differ(matches, arabic)
        if diff:
            lines.append(diff)
    elif outcome.near:
        if arabic:
            lines.append(f"مفيش نوع غرفة في {hotel_name} مطابق بالظبط لـ ({wanted}). أقرب الخيارات:")
        else:
            lines.append(f"No room type at {hotel_name} matches exactly ({wanted}). The closest options are:")
        for match in outcome.near:
            lines.append(_room_line(match.room, arabic, price_for(match.room)))
            lines.append(("   الفرق: " if arabic else "   Difference: ") + _difference_text(match, arabic))
    else:
        return (
            f"معنديش في {hotel_name} غرف مسجلة أقدر أقارنها بطلبك ({wanted})." if arabic
            else f"I have no registered rooms at {hotel_name} that I can compare with your request ({wanted})."
        )

    if clarifier_needed and (req.beds or req.bedrooms) and req.guests:
        lines.append(
            "تنبيه: عدد الأسرّة غير عدد غرف النوم، وغير السعة القصوى (أقصى عدد ضيوف تقدر تستضيفهم الغرفة)." if arabic
            else "Reminder: the number of beds is different from the number of bedrooms and from the maximum capacity (the most guests a room can host)."
        )
    if outcome.others and (outcome.exact or outcome.possible):
        lines.append(
            f"وفيه أنواع تانية ({outcome.others}) مش مطابقة لطلبك، تحب أقارنها بيك؟" if arabic
            else f"There are {outcome.others} other room types that don't fit; want me to compare them?"
        )
    elif outcome.near:
        lines.append(
            "الأهم عندك إيه: عدد الأفراد ولا عدد غرف النوم ولا الأسرّة؟ وأنا أرتبلك الأنسب." if arabic
            else "What matters most to you: guest count, bedrooms or beds? I'll narrow it down."
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Hotel recommendation preferences
# ---------------------------------------------------------------------------

class ComparisonCriterion(str, Enum):
    BEST_OVERALL = "BEST_OVERALL"
    BEST_SEA_VIEW = "BEST_SEA_VIEW"
    BEST_GARDEN_VIEW = "BEST_GARDEN_VIEW"
    BEST_FACILITIES = "BEST_FACILITIES"
    LOWEST_PRICE = "LOWEST_PRICE"
    HIGHEST_PRICE = "HIGHEST_PRICE"
    BEST_ROOM_SIZE = "BEST_ROOM_SIZE"
    BEST_FAMILY = "BEST_FAMILY"
    VIEW_UNSPECIFIED = "VIEW_UNSPECIFIED"


@dataclass
class RecommendationPreferences:
    family: bool = False
    couple: bool = False
    pool: bool = False
    sea: bool = False
    budget: bool = False
    luxury: bool = False
    size: bool = False
    facilities: bool = False
    guests: int | None = None
    unsupported: list[str] = field(default_factory=list)  # criteria the database does not hold
    criterion: ComparisonCriterion | None = None


def parse_recommendation_preferences(message: str | None) -> RecommendationPreferences:
    text = fold(message)
    req = parse_room_requirements(message)
    prefs = RecommendationPreferences(guests=req.guests)
    if re.search(r"\b(?:most expensive|highest price|priciest|most costly)\b|(?:اغلي|اعلي سعر)", text):
        prefs.criterion = ComparisonCriterion.HIGHEST_PRICE
    elif re.search(r"\b(?:cheapest|lowest price|least expensive)\b|(?:ارخص|اقل سعر)", text):
        prefs.criterion = ComparisonCriterion.LOWEST_PRICE
    elif re.search(r"\b(?:facilities|amenities|equipment)\b|(?:امكانيات|مرافق|تجهيزات)", text):
        prefs.criterion = ComparisonCriterion.BEST_FACILITIES
    elif re.search(r"\b(?:garden view|view of the garden)\b|(?:اطلاله.*(?:ال)?جنينه|اطلاله.*حديقه|على الجنينة|على الحديقة)", text):
        prefs.criterion = ComparisonCriterion.BEST_GARDEN_VIEW
    elif re.search(r"\b(?:sea view|view of the sea)\b|(?:اطلاله.*بحر|على البحر)", text):
        prefs.criterion = ComparisonCriterion.BEST_SEA_VIEW
    elif re.search(r"\b(?:view|scenery)\b|(?:اطلاله|الاطلاله)", text):
        prefs.criterion = ComparisonCriterion.VIEW_UNSPECIFIED
    elif re.search(r"\b(?:largest|most spacious|biggest rooms?)\b|(?:اكبر|اوسع|مساحه الغرف)", text):
        prefs.criterion = ComparisonCriterion.BEST_ROOM_SIZE
    elif re.search(r"(?:عايله|عايلات)", text):
        # fold() maps Arabic hamza-on-ya to ya, so العائلات becomes العايلات.
        prefs.criterion = ComparisonCriterion.BEST_FAMILY
    elif re.search(r"\b(?:best for families|family branches?)\b|(?:عائله|عائلات|اسره)", text):
        prefs.criterion = ComparisonCriterion.BEST_FAMILY
    elif re.search(r"\b(?:best|better|recommend)\b|(?:افضل|احسن|انسب|ارشح)", text) and re.search(
        r"\b(?:branch|branches|hotel|hotels|property|properties)\b|(?:فرع|فروع|فنادق|فندق)", text
    ):
        prefs.criterion = ComparisonCriterion.BEST_OVERALL
    prefs.family = bool(re.search(r"(?<![\w])[لبو]?(?:عيله|عائله|اطفال|ولاد|اولاد|اسره|family|families|kids|children|child)(?![\w])", text)) or bool(req.children)
    prefs.couple = bool(re.search(r"(?<![\w])[لبو]?(?:زوجتي|مراتي|خطيبتي|جوزي|زوجي|honeymoon|couple|romantic|رومانسي\w*|شهر\s+العسل|هنمون)(?![\w])", text))
    prefs.pool = bool(re.search(r"(?<![\w])[لبو]?(?:مسبح|مسابح|حمام\s+سباحه|بيسين|pool|swim\w*)(?![\w])", text)) or req.private_pool
    prefs.sea = bool(re.search(r"(?<![\w])[لبو]?(?:بحر|البحر|شاطي|ساحل|sea|beach|ocean)(?![\w])", text)) or req.view == "sea"
    prefs.facilities = bool(re.search(
        r"\b(?:facilities|amenities|equipment)\b|"
        r"(?:\u0627\u0645\u0643\u0627\u0646\u064a\u0627\u062a|\u0645\u0631\u0627\u0641\u0642|\u062a\u062c\u0647\u064a\u0632\u0627\u062a)",
        text,
    ))
    prefs.budget = bool(re.search(r"(?<![\w])[لبو]?(?:ارخص|رخيص\w*|اقتصادي\w*|ميزانيه|توفير|cheap\w*|budget|affordable|value)(?![\w])", text))
    prefs.luxury = bool(re.search(r"(?<![\w])[لبو]?(?:فخم\w*|فاخر\w*|رفاهيه|luxury|luxurious|premium|vip|5\s*stars?)(?![\w])", text))
    prefs.size = bool(re.search(r"(?<![\w])[لبو]?(?:واسع\w*|مساحه|كبير\w*|spacious|large|big)(?![\w])", text))
    if req.guests and req.guests >= 4:
        prefs.family = True
    if re.search(r"(?<![\w])[لبو]?(?:ال)?(?:نضاف\w*|نظاف\w*|clean\w*|hygien\w*)(?![\w])", text):
        prefs.unsupported.append("cleanliness")
    if re.search(r"(?<![\w])[لبو]?(?:ال)?(?:تقييم\w*|ريفيو\w*|اراء|آراء|reviews?|ratings?|rated)(?![\w])", text):
        prefs.unsupported.append("reviews")
    if re.search(r"(?<![\w])[لبو]?(?:ال)?(?:خدمه|موظف\w*|تعامل|staff|service\s+quality)(?![\w])", text):
        prefs.unsupported.append("service")
    return prefs


# ---------------------------------------------------------------------------
# Small helpers shared by the humanizer and the router
# ---------------------------------------------------------------------------

def stable_choice(options: list[str], seed_text: str, salt: int = 0) -> str:
    """Pick a variant deterministically so the same user gets variety but tests stay stable."""
    return options[(zlib.crc32((seed_text or "").encode("utf-8")) + salt) % len(options)]

difference_text = _difference_text
