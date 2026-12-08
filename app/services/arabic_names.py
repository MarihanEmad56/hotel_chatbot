"""Arabic display names for room types and hotel vocabulary.

The previous word-by-word replacement produced broken Arabic ("ديلوكس جناح بإطلالة على البحر",
"عائلي بإطلالة على المسبح جناح", "غرفتا نوم Bungalow"). Arabic puts the noun first and the
adjectives after it, with gender agreement, so names are parsed into
[noun] [bedrooms] [adjectives] [bed] [view] and rebuilt in that order.
Proper names such as Nariman, Tirana or Blue Planet are kept as they are.
"""

from __future__ import annotations

import re

from app.database.hotel_data import _NOUNS, _ADJECTIVES, _TAILS, _BEDROOMS, _VIEWS, _BEDS, _PHRASE_NOUNS

# noun -> (arabic, feminine?)
# adjective -> (feminine, masculine)
# words that describe the unit's setting; they follow the bedrooms ("فيلا بغرفتي نوم بمسبح")


def arabic_room_name(name: str) -> str:
    """Arabic form of an English room-type name; unknown words stay as typed."""
    original = str(name or "").strip()
    if not original:
        return original
    text = " " + re.sub(r"\s+", " ", original.casefold()) + " "
    leftovers_source = " " + re.sub(r"\s+", " ", original) + " "

    def take(phrase: str) -> bool:
        nonlocal text
        pattern = rf"(?<![\w-]){re.escape(phrase)}(?![\w-])"
        if re.search(pattern, text):
            text = re.sub(pattern, " ", text, count=1)
            return True
        return False

    bedrooms = next((ar for key, ar in _BEDROOMS.items() if take(key)), None)
    views = [ar for key, ar in _VIEWS if take(key)]
    beds = [ar for key, ar in _BEDS if take(key)]
    noun_ar, feminine = None, True
    for key, (ar, fem) in _NOUNS.items():
        if take(key):
            noun_ar, feminine = ar, fem
            break
    adjectives = []
    accessible = []
    for key, (fem_form, masc_form) in _ADJECTIVES.items():
        if take(key):
            form = fem_form if feminine else masc_form
            (accessible if key == "accessible" else adjectives).append(form)
    tails = [ar for key, ar in _TAILS.items() if take(key)]

    # whatever is left (Nariman, Tirana, Blue Planet, Salamlek Palace...) stays in its original spelling
    remaining_words = text.split()
    kept: list[str] = []
    for word in re.findall(r"[^\s()]+|\([^)]*\)", leftovers_source):
        if word.strip("()").casefold() in set(remaining_words):
            kept.append(word)
    proper = " ".join(kept).strip()

    if noun_ar is None:
        return original  # not a recognisable accommodation name
    parts = [noun_ar] + adjectives + ([bedrooms] if bedrooms else []) + tails + accessible + beds + views
    result = " ".join(parts)
    return f"{result} ({proper.strip('()')})" if proper else result


def bilingual_room_name(name: str, language: str) -> str:
    """"Deluxe Suite Sea View (جناح ديلوكس بإطلالة بحرية)" for Arabic, the plain name otherwise."""
    if language != "Arabic":
        return name
    translated = arabic_room_name(name)
    # The proper-name part (Nariman, Tirana...) is already visible in the English name.
    translated = re.sub(r"\s*\([^)]*\)\s*$", "", translated).strip()
    return name if translated in ("", name) else f"{name} ({translated})"
