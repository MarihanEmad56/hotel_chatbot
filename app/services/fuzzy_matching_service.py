# """Conservative multilingual text normalization and fuzzy entity matching.

# This module deliberately uses only the Python standard library. Exact and
# explicit alias matches are preferred; fuzzy matches require a high score and
# clear separation from the next candidate before they can select a record.
# """

# from __future__ import annotations

# import re
# import unicodedata
# from dataclasses import dataclass
# from difflib import SequenceMatcher
# from typing import Iterable, Sequence


# FUZZY_AUTO_THRESHOLD = 0.88
# FUZZY_CLARIFY_THRESHOLD = 0.76
# FUZZY_MIN_MARGIN = 0.08

# # Explicit Arabic transliterations and common spelling variants. Aliases are
# # search metadata only; they never create or modify room/property records.
# DUPLEX_ALIASES = (
#     "duplex", "dublex", "dupleks", "duplx", "duplix", "duplex room",
#     "duplex suite", "dublex room", "dupleks room", "doplex", "duplexx",
#     "duplexs", "dubleks", "duplux", "duplix room", "duplix suite",
#     "\u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633", "\u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633 \u0631\u0648\u0645",
#     "\u063a\u0631\u0641\u0647 \u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633",
#     "\u062f\u0628\u0644\u0648\u0643\u0633", "\u062f\u0648\u0628\u0644\u064a\u0643\u0633", "\u062f\u0648 \u0628\u0644\u0643\u0633",
#     "دوبلكس", "دبلوكس", "دوبليكس", "دو بلكس", "دوبلكس روم",
#     "غرفة دوبلكس", "غرفه دوبلكس", "غرفة الدوبلكس", "غرف الدوبلكس",
#     "جناح دوبلكس", "سويت دوبلكس", "سويت الدوبلكس",
# )

# HOSPITALITY_ALIASES = {
#     "private_pool": ("private pool", "private swimming pool", "مسبح خاص", "مسبح خصوصي", "حمام سباحة خاص", "بيسين خاص"),
#     "swim_up": ("swim up", "swim-up", "swimup", "shared pool access", "direct pool access", "وصول مباشر للمسبح", "وصول مباشر لحمام السباحة", "غرفة على المسبح"),
#     "all_inclusive": ("all inclusive", "allinclusive", "all-inclusve", "all inclussive", "شامل كليا", "شامل كلياً", "إقامة شاملة"),
#     "half_board": ("half board", "halfboard", "نصف إقامة", "نصف اقامة"),
#     "full_board": ("full board", "fullboard", "إقامة كاملة", "اقامة كاملة"),
#     "breakfast": ("breakfast", "breakfest", "brekfast", "فطور", "إفطار", "افطار"),
#     "room_only": ("room only", "roomonly", "without meals", "بدون وجبات"),
#     "restaurant": ("restaurant", "restaurants", "resturant", "restraunt", "مطعم", "مطاعم"),
#     "pool": ("pool", "pools", "swimming pool", "swiming pool", "swimmming pool", "مسبح", "مسابح", "حمام سباحة", "بيسين"),
#     "spa": ("spa", "سبا", "السبا"),
#     "gym": ("gym", "gymm", "fitness center", "جيم", "صالة رياضية"),
# }

# HOSPITALITY_ALIASES.update({
#     "minibar": ("minibar", "mini bar", "mini-bar", "mini baar", "minibarr", "\u0645\u064a\u0646\u064a \u0628\u0627\u0631"),
#     "wifi": ("wifi", "wi fi", "wi-fi", "wireless internet", "\u0648\u0627\u064a \u0641\u0627\u064a", "\u0648\u0627\u064a\u0641\u0627\u064a"),
#     "air_conditioning": ("air conditioning", "aircondition", "air con", "aircon", "ac", "a/c", "\u062a\u0643\u064a\u064a\u0641"),
#     "balcony": ("balcony", "balconey", "\u0634\u0631\u0641\u0629", "\u0628\u0644\u0643\u0648\u0646\u0629"),
#     "terrace": ("terrace", "terrase", "\u062a\u0631\u0627\u0633", "\u0634\u0631\u0641\u0629"),
#     "sea_view": ("sea view", "seaview", "ocean view", "\u0625\u0637\u0644\u0627\u0644\u0629 \u0628\u062d\u0631\u064a\u0629", "\u0627\u0637\u0644\u0627\u0644\u0629 \u0628\u062d\u0631\u064a\u0629"),
#     "garden_view": ("garden view", "gardenview", "garden", "\u062d\u062f\u064a\u0642\u0629", "\u0625\u0637\u0644\u0627\u0644\u0629 \u062d\u062f\u064a\u0642\u0629", "\u0627\u0637\u0644\u0627\u0644\u0629 \u062d\u062f\u064a\u0642\u0629", "\u0627\u0637\u0644\u0627\u0644\u0629 \u0639\u0644\u0649 \u0627\u0644\u062d\u062f\u064a\u0642\u0629"),
#     "kitchenette": ("kitchenette", "kitchenettee", "kitchen", "\u0645\u0637\u0628\u062e \u0635\u063a\u064a\u0631"),
#     "connecting_rooms": ("connecting rooms", "connected rooms", "\u063a\u0631\u0641 \u0645\u062a\u0635\u0644\u0629"),
# })


# @dataclass(frozen=True)
# class Match:
#     candidate: str
#     confidence: float
#     method: str


# @dataclass(frozen=True)
# class MatchDecision:
#     status: str  # "matched", "clarify", or "none"
#     candidate: str | None = None
#     confidence: float = 0.0
#     method: str | None = None
#     alternatives: tuple[str, ...] = ()


# def normalize_search_text(value: str | None) -> str:
#     """Normalize search spelling while preserving meaningful Arabic letters."""
#     text = unicodedata.normalize("NFKC", str(value or "")).casefold()
#     normalized: list[str] = []
#     for char in text:
#         if char == "\u0640":  # tatweel
#             continue
#         if unicodedata.combining(char) or "\u064b" <= char <= "\u065f" or char == "\u0670":
#             continue
#         normalized.append({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي"}.get(char, char))
#     text = "".join(normalized)
#     text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
#     return " ".join(text.split())


# def _ratio(left: str, right: str) -> float:
#     return SequenceMatcher(None, left, right, autojunk=False).ratio()


# def _phrase_present(query: str, phrase: str) -> bool:
#     return bool(phrase and f" {phrase} " in f" {query} ")


# def _phrase_score(query: str, phrase: str) -> tuple[float, str]:
#     if not query or not phrase:
#         return 0.0, "none"
#     if query == phrase:
#         return 1.0, "normalized_exact"
#     if _phrase_present(query, phrase):
#         return 0.99, "phrase"

#     query_tokens = query.split()
#     phrase_tokens = phrase.split()
#     # Token matching is only appropriate for distinctive words; generic
#     # hospitality words must not select records by themselves.
#     generic = {"hotel", "hotels", "room", "rooms", "suite", "suites", "the", "by", "and", "في", "من", "غرف", "غرفة", "فندق"}
#     useful_phrase_tokens = [t for t in phrase_tokens if t not in generic and len(t) >= 3]
#     if not useful_phrase_tokens:
#         return 0.0, "none"

#     token_scores = []
#     for token in useful_phrase_tokens:
#         if token in query_tokens:
#             token_scores.append(1.0)
#             continue
#         if len(token) < 4:
#             token_scores.append(0.0)
#             continue
#         token_scores.append(max((_ratio(token, q) for q in query_tokens if len(q) >= 3), default=0.0))
#     score = sum(token_scores) / len(token_scores)
#     if score == 1.0:
#         return 0.97, "token"
#     if score >= FUZZY_CLARIFY_THRESHOLD:
#         return score, "fuzzy_token"

#     # A whole-phrase comparison catches transpositions and spacing variation
#     # without letting one shared word trigger a multiword entity.
#     if len(query_tokens) <= 5:
#         return _ratio(query, phrase), "fuzzy_phrase"
#     return 0.0, "none"


# def match_aliases(query: str, aliases: Iterable[str]) -> MatchDecision:
#     """Match one search query against aliases for a single entity."""
#     normalized_query = normalize_search_text(query)
#     best: Match | None = None
#     for alias in aliases:
#         normalized_alias = normalize_search_text(alias)
#         score, method = _phrase_score(normalized_query, normalized_alias)
#         if best is None or score > best.confidence:
#             best = Match(str(alias), score, method)
#     if best is None or best.confidence < FUZZY_CLARIFY_THRESHOLD:
#         return MatchDecision("none")
#     if best.method in {"phrase", "normalized_exact", "token"} or best.confidence >= FUZZY_AUTO_THRESHOLD:
#         return MatchDecision("matched", best.candidate, best.confidence, best.method)
#     return MatchDecision("clarify", best.candidate, best.confidence, best.method, (best.candidate,))


# def rank_entities(query: str, entities: Sequence[tuple[str, Iterable[str]]]) -> MatchDecision:
#     """Resolve query among entities; ambiguous close scores require clarification."""
#     ranked: list[Match] = []
#     for entity_id, aliases in entities:
#         result = match_aliases(query, aliases)
#         if result.status != "none":
#             ranked.append(Match(entity_id, result.confidence, result.method or "none"))
#     if not ranked:
#         return MatchDecision("none")
#     ranked.sort(key=lambda item: item.confidence, reverse=True)
#     best = ranked[0]
#     tied = [item for item in ranked if best.confidence - item.confidence < FUZZY_MIN_MARGIN]
#     if len(tied) > 1:
#         return MatchDecision("clarify", None, best.confidence, best.method, tuple(item.candidate for item in tied))
#     if best.confidence >= FUZZY_AUTO_THRESHOLD:
#         return MatchDecision("matched", best.candidate, best.confidence, best.method)
#     if best.confidence >= FUZZY_CLARIFY_THRESHOLD:
#         return MatchDecision("clarify", best.candidate, best.confidence, best.method, (best.candidate,))
#     return MatchDecision("none")


"""Conservative multilingual text normalization and fuzzy entity matching.

This module deliberately uses only the Python standard library. Exact and
explicit alias matches are preferred; fuzzy matches require a high score and
clear separation from the next candidate before they can select a record.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable, Sequence


FUZZY_AUTO_THRESHOLD = 0.88
FUZZY_CLARIFY_THRESHOLD = 0.76
FUZZY_MIN_MARGIN = 0.08

# Explicit Arabic transliterations and common spelling variants. Aliases are
# search metadata only; they never create or modify room/property records.
DUPLEX_ALIASES = (
    "duplex", "dublex", "dupleks", "duplx", "duplix", "duplex room",
    "duplex suite", "dublex room", "dupleks room", "doplex", "duplexx",
    "duplexs", "dubleks", "duplux", "duplix room", "duplix suite",
    "\u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633", "\u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633 \u0631\u0648\u0645",
    "\u063a\u0631\u0641\u0647 \u0627\u0644\u062f\u0648\u0628\u0644\u0643\u0633",
    "\u062f\u0628\u0644\u0648\u0643\u0633", "\u062f\u0648\u0628\u0644\u064a\u0643\u0633", "\u062f\u0648 \u0628\u0644\u0643\u0633",
    "دوبلكس", "دبلوكس", "دوبليكس", "دو بلكس", "دوبلكس روم",
    "غرفة دوبلكس", "غرفه دوبلكس", "غرفة الدوبلكس", "غرف الدوبلكس",
    "جناح دوبلكس", "سويت دوبلكس", "سويت الدوبلكس",
)

HOSPITALITY_ALIASES = {
    "private_pool": ("private pool", "private swimming pool", "مسبح خاص", "مسبح خصوصي", "حمام سباحة خاص", "بيسين خاص"),
    "swim_up": ("swim up", "swim-up", "swimup", "shared pool access", "direct pool access", "وصول مباشر للمسبح", "وصول مباشر لحمام السباحة", "غرفة على المسبح"),
    "all_inclusive": ("all inclusive", "allinclusive", "all-inclusve", "all inclussive", "شامل كليا", "شامل كلياً", "إقامة شاملة"),
    "half_board": ("half board", "halfboard", "نصف إقامة", "نصف اقامة"),
    "full_board": ("full board", "fullboard", "إقامة كاملة", "اقامة كاملة"),
    "breakfast": ("breakfast", "breakfest", "brekfast", "فطور", "إفطار", "افطار"),
    "room_only": ("room only", "roomonly", "without meals", "بدون وجبات"),
    "restaurant": ("restaurant", "restaurants", "resturant", "restraunt", "مطعم", "مطاعم"),
    "pool": ("pool", "pools", "swimming pool", "swiming pool", "swimmming pool", "مسبح", "مسابح", "حمام سباحة", "بيسين"),
    "spa": ("spa", "سبا", "السبا"),
    "gym": ("gym", "gymm", "fitness center", "جيم", "صالة رياضية"),
}

HOSPITALITY_ALIASES.update({
    "minibar": ("minibar", "mini bar", "mini-bar", "mini baar", "minibarr", "\u0645\u064a\u0646\u064a \u0628\u0627\u0631"),
    "wifi": ("wifi", "wi fi", "wi-fi", "wireless internet", "\u0648\u0627\u064a \u0641\u0627\u064a", "\u0648\u0627\u064a\u0641\u0627\u064a"),
    "air_conditioning": ("air conditioning", "aircondition", "air con", "aircon", "ac", "a/c", "\u062a\u0643\u064a\u064a\u0641"),
    "balcony": ("balcony", "balconey", "\u0634\u0631\u0641\u0629", "\u0628\u0644\u0643\u0648\u0646\u0629"),
    "terrace": ("terrace", "terrase", "\u062a\u0631\u0627\u0633", "\u0634\u0631\u0641\u0629"),
    "sea_view": ("sea view", "seaview", "ocean view", "إطلالة بحرية", "اطلالة بحرية", "ع البحر", "على البحر", "علي البحر", "مطلة على البحر", "فيو البحر", "اطلالة على البحر", "بحر"),
    "king_bed": ("1 king bed", "king bed", "king", "سرير واحد", "سرير كبير", "سرير دبل", "كينج", "بسرير واحد"),
    "twin_beds": ("twin beds", "twin bed", "twin", "سريرين", "سرير توين", "توين"),
    "garden_view": ("garden view", "gardenview", "garden", "\u062d\u062f\u064a\u0642\u0629", "\u0625\u0637\u0644\u0627\u0644\u0629 \u062d\u062f\u064a\u0642\u0629", "\u0627\u0637\u0644\u0627\u0644\u0629 \u062d\u062f\u064a\u0642\u0629", "\u0627\u0637\u0644\u0627\u0644\u0629 \u0639\u0644\u0649 \u0627\u0644\u062d\u062f\u064a\u0642\u0629"),
    "kitchenette": ("kitchenette", "kitchenettee", "kitchen", "\u0645\u0637\u0628\u062e \u0635\u063a\u064a\u0631"),
    "connecting_rooms": ("connecting rooms", "connected rooms", "\u063a\u0631\u0641 \u0645\u062a\u0635\u0644\u0629"),
})


@dataclass(frozen=True)
class Match:
    candidate: str
    confidence: float
    method: str


@dataclass(frozen=True)
class MatchDecision:
    status: str  # "matched", "clarify", or "none"
    candidate: str | None = None
    confidence: float = 0.0
    method: str | None = None
    alternatives: tuple[str, ...] = ()


def normalize_search_text(value: str | None) -> str:
    """Normalize search spelling while preserving meaningful Arabic letters."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    normalized: list[str] = []
    for char in text:
        if char == "\u0640":  # tatweel
            continue
        if unicodedata.combining(char) or "\u064b" <= char <= "\u065f" or char == "\u0670":
            continue
        normalized.append({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي"}.get(char, char))
    text = "".join(normalized)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _ratio(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def _phrase_present(query: str, phrase: str) -> bool:
    return bool(phrase and f" {phrase} " in f" {query} ")


def _phrase_score(query: str, phrase: str) -> tuple[float, str]:
    if not query or not phrase:
        return 0.0, "none"
    if query == phrase:
        return 1.0, "normalized_exact"
    if _phrase_present(query, phrase):
        return 0.99, "phrase"

    query_tokens = query.split()
    phrase_tokens = phrase.split()
    # Token matching is only appropriate for distinctive words; generic
    # hospitality words must not select records by themselves.
    generic = {"hotel", "hotels", "room", "rooms", "suite", "suites", "the", "by", "and", "في", "من", "غرف", "غرفة", "فندق"}
    useful_phrase_tokens = [t for t in phrase_tokens if t not in generic and len(t) >= 3]
    if not useful_phrase_tokens:
        return 0.0, "none"

    token_scores = []
    for token in useful_phrase_tokens:
        if token in query_tokens:
            token_scores.append(1.0)
            continue
        if len(token) < 4:
            token_scores.append(0.0)
            continue
        token_scores.append(max((_ratio(token, q) for q in query_tokens if len(q) >= 3), default=0.0))
    score = sum(token_scores) / len(token_scores)
    if score == 1.0:
        return 0.97, "token"
    if score >= FUZZY_CLARIFY_THRESHOLD:
        return score, "fuzzy_token"

    # A whole-phrase comparison catches transpositions and spacing variation
    # without letting one shared word trigger a multiword entity.
    if len(query_tokens) <= 5:
        return _ratio(query, phrase), "fuzzy_phrase"
    return 0.0, "none"


def match_aliases(query: str, aliases: Iterable[str]) -> MatchDecision:
    """Match one search query against aliases for a single entity."""
    normalized_query = normalize_search_text(query)
    best: Match | None = None
    for alias in aliases:
        normalized_alias = normalize_search_text(alias)
        score, method = _phrase_score(normalized_query, normalized_alias)
        if best is None or score > best.confidence:
            best = Match(str(alias), score, method)
    if best is None or best.confidence < FUZZY_CLARIFY_THRESHOLD:
        return MatchDecision("none")
    if best.method in {"phrase", "normalized_exact", "token"} or best.confidence >= FUZZY_AUTO_THRESHOLD:
        return MatchDecision("matched", best.candidate, best.confidence, best.method)
    return MatchDecision("clarify", best.candidate, best.confidence, best.method, (best.candidate,))


def rank_entities(query: str, entities: Sequence[tuple[str, Iterable[str]]]) -> MatchDecision:
    """Resolve query among entities; ambiguous close scores require clarification."""
    ranked: list[Match] = []
    for entity_id, aliases in entities:
        result = match_aliases(query, aliases)
        if result.status != "none":
            ranked.append(Match(entity_id, result.confidence, result.method or "none"))
    if not ranked:
        return MatchDecision("none")
    ranked.sort(key=lambda item: item.confidence, reverse=True)
    best = ranked[0]
    tied = [item for item in ranked if best.confidence - item.confidence < FUZZY_MIN_MARGIN]
    if len(tied) > 1:
        return MatchDecision("clarify", None, best.confidence, best.method, tuple(item.candidate for item in tied))
    if best.confidence >= FUZZY_AUTO_THRESHOLD:
        return MatchDecision("matched", best.candidate, best.confidence, best.method)
    if best.confidence >= FUZZY_CLARIFY_THRESHOLD:
        return MatchDecision("clarify", best.candidate, best.confidence, best.method, (best.candidate,))
    return MatchDecision("none")
