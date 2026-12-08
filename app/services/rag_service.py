"""RAG layer for the hotel chatbot (version 3).

hotel data -> text chunks -> embeddings (Ollama bge-m3) -> rag_index.json -> retrieval -> friendly answer.

What is new in version 3 (the "understand, don't memorise" fixes):
  * ONE tolerant text cleaner (`norm`): glued letters, stretched letters, hamza/ya/ta marbuta, diacritics.
  * ONE fuzzy matcher (`fuzzy_word_hit`, Damerau-Levenshtein) used for city AND hotel names, so
    "فالغردقة" / "فاالغردقة" / "الغرقدة" / "hurgada" / "sharem" all resolve without a hand-written alias each.
  * ONE rule for when the chat history may be used (`history_allowed`). A greeting, an off-topic
    question, a "where are your branches" question or a complete "best hotel" question NEVER inherits
    a city/hotel from the old messages. A real follow-up ("them", "فيهم", "طب في العلمين") does,
    and then it covers EVERY item of the previous answer (no fixed [:3]).
  * Small talk is detected by meaning (categories + leftover words), not by exact sentences, in every language.
  * Off-topic questions get a polite "I only answer about hotels" in the language of the question.
  * The model (Qwen) reads the message FIRST: small talk / off topic / intent / city / hotel.
    Its output is only used to choose WHAT to look up; every name, number and price still comes from the database.
  * No "None/10": missing scores are skipped or shown as "not recorded".
"""
import json
import hashlib
import logging
import math
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    City,
    HotelFAQ,
    HotelFacility,
    HotelPolicy,
    HotelProfile,
    HotelProperty,
    HotelPropertyFacility,
    HotelRestaurant,
    RoomFeature,
    RoomType,
    RoomTypeFeature,
)
from app.services.llm_service import generate_response

# Arabic words for views and facilities
VIEW_AR = {
    "Sea View": "إطلالة بحرية (ع البحر)",
    "Panoramic Sea View": "إطلالة بانورامية على البحر",
    "Beach Side View": "إطلالة على الشاطئ (جنب البحر)",
    "Beachfront": "على البحر مباشرة",
    "Garden View": "إطلالة على الحديقة",
    "Park View": "إطلالة على الحديقة الكبيرة",
    "Pool View": "إطلالة على المسبح",
    "Lagoon View": "إطلالة على اللاجون",
    "Resort View": "إطلالة على المنتجع",
}

FACILITY_AR = {
    "SWIMMING_POOL": "مسابح", "KIDS_POOL": "مسبح أطفال", "PRIVATE_BEACH": "شاطئ خاص",
    "BEACH_CLUB": "بيتش كلوب", "SPA": "سبا", "GYM": "جيم", "KIDS_CLUB": "نادي أطفال",
    "WATER_SPORTS": "رياضات مائية", "ENTERTAINMENT": "ترفيه ليلي", "AQUA_PARK": "أكوا بارك",
    "RESTAURANT": "مطاعم وبارات", "ROOM_SERVICE": "خدمة غرف", "CONCIERGE": "كونسيرج",
    "LAUNDRY": "مغسلة", "AIRPORT_TRANSFER": "توصيل من وإلى المطار", "PARKING": "ركن سيارات",
    "MEETING_ROOMS": "قاعات اجتماعات", "SHUTTLE": "شاتل داخلي", "SPORTS_COURTS": "ملاعب",
    "LIBRARY_LOUNGE": "لاونج للقراءة", "WIFI_HOTEL": "واي فاي مجاني",
    "HOUSEKEEPING": "نظافة يومية للغرف", "MEDICAL": "دكتور تحت الطلب",
    "SHOP": "محل هدايا", "BUSINESS_CENTER": "بيزنس سنتر", "BABYSITTING": "رعاية أطفال",
    "DIVING_CENTER": "غطس وسنوركلينج",
    "INDOOR_POOL": "مسبح داخلي", "CONFERENCE_FACILITIES": "قاعات مؤتمرات",
}

logger = logging.getLogger(__name__)

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
# Dimensions are checked separately from the model name; equal dimensions do
# not establish that vectors came from the same embedding model.
EMBEDDING_DIMENSIONS = {"bge-m3": 1024}
INDEX_PATH = Path(os.getenv("RAG_INDEX_PATH", "rag_index.json"))
RAG_MIN_SCORE = float(os.getenv("RAG_MIN_SCORE", "0.45"))
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "6"))

_INDEX: list[dict] | None = None

CITY_AR = {
    "Alexandria": "الإسكندرية", "Alamein": "العلمين", "New Alamein": "العلمين الجديدة",
    "Sharm El Sheikh": "شرم الشيخ", "Hurghada": "الغردقة",
}

HOTEL_AR = {
    "Club Privé by Rixos Sharm El Sheikh": "كلوب بريفيه باي ريكسوس شرم الشيخ",
    "Rixos Alamein": "ريكسوس العلمين",
    "Rixos Montaza Alexandria": "ريكسوس المنتزه الإسكندرية",
    "Rixos Premium Alamein": "ريكسوس بريميوم العلمين الجديدة",
    "Rixos Premium Magawish Suites & Villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاز",
    "Rixos Premium Seagate": "ريكسوس بريميوم سيجيت",
    "Rixos Radamis Sharm El Sheikh": "ريكسوس راداميس شرم الشيخ",
    "Rixos Sharm El Sheikh": "ريكسوس شرم الشيخ",
}


# ---------------------------------------------------------------- helpers
def norm(text: str) -> str:
    """Tolerant cleaner used for EVERY comparison in this file.

    lower-case, no diacritics/tatweel, one form of alef/ya/ta marbuta, and:
      "فاالغردقة" -> "فالغردقه"   (doubled alef)
      "ككككددة"   -> "كددة"      (3+ repeated letters collapse to one)
      "hiii"      -> "hi"
    Digits are never collapsed (1000 stays 1000)."""
    t = (text or "").lower()
    t = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", t)
    t = re.sub("[أإآ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("é", "e")
    t = re.sub(r"ا{2,}", "ا", t)
    t = re.sub(r"([^\W\d_])\1{2,}", r"\1", t)
    return t


def is_arabic(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06ff]", text or ""))


def _j(v):
    return ", ".join(str(x) for x in v) if v else ""


def _yn(v):
    return "yes / ايوه" if v else "no / لا"


STOP = set("""the a an is are of in at on to for and or do does you your have has what which how can i me my we
with there any want need please about hotel hotels rixos room rooms ايه فين هل في فيه عايز عايزه عندكم عندك
من علي على الي اللي ده دي دا انا انت لو ممكن كام ايه""".split())


def tokens(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9\u0600-\u06ff]+", norm(text)):
        w = re.sub(r"^(ال|وال|بال)", "", w) if is_arabic(w) else w
        if w in STOP or len(w) < (2 if is_arabic(w) else 3):
            continue
        out.add(w)
    return out


# ------------------------------------------------ fuzzy word matching (typos + glued letters)
def _dl(a: str, b: str) -> int:
    """Damerau-Levenshtein distance: one typo, one missing/extra letter or one swapped pair = 1."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if not la or not lb:
        return max(la, lb)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            c = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[la][lb]


_AR_PREFIXES = ("وبال", "وال", "بال", "فال", "كال", "لل", "ال", "و", "ب", "ف", "ل", "ك")  # longest first
# English words that are one typo away from a place name but are NOT a place name.
COMMON_LATIN = {"share", "charm", "sharp", "shark", "shame", "shard", "price", "prime", "pride",
                "drive", "privy", "prove", "alert", "flex", "apex", "alexa"}


def _word_variants(w: str):
    yield w
    for p in _AR_PREFIXES:
        if w.startswith(p) and len(w) - len(p) >= 3:
            yield w[len(p):]


def _default_tol(alias: str) -> int:
    n = len(alias)
    if re.search(r"[a-z]", alias):
        return 0 if n <= 5 else (1 if n <= 7 else 2)
    return 0 if n <= 4 else (1 if n <= 6 else 2)


def fuzzy_word_hit(word: str, alias: str, tol: int | None = None) -> bool:
    """True when `word` is `alias` with typos / glued Arabic prefixes / extra letters glued around it."""
    tol = _default_tol(alias) if tol is None else tol
    L = len(alias)
    if re.search(r"[a-z]", alias):
        if word in COMMON_LATIN and word != alias:
            return False
        return abs(len(word) - L) <= tol and _dl(word, alias) <= tol
    for v in _word_variants(word):
        if abs(len(v) - L) <= tol and _dl(v, alias) <= tol:
            return True
    if L >= 5:  # alias sitting inside a longer word: "فاالغردقة", "بالمنتزهه"
        for size in (L - 1, L, L + 1):
            for i in range(0, len(word) - size + 1):
                if _dl(word[i:i + size], alias) <= tol:
                    return True
    return False


# (alias, cities, tolerance) - tolerance None = automatic from the length of the alias
FUZZY_CITY_WORDS = [
    ("غردقه", {"Hurghada"}, None), ("hurghada", {"Hurghada"}, None),
    ("اسكندريه", {"Alexandria"}, None), ("سكندريه", {"Alexandria"}, None),
    ("alexandria", {"Alexandria"}, None), ("alex", {"Alexandria"}, None),
    ("شرم", {"Sharm El Sheikh"}, None), ("sharm", {"Sharm El Sheikh"}, 1),
    ("علمين", {"Alamein", "New Alamein"}, None), ("alamein", {"Alamein", "New Alamein"}, None),
]
FUZZY_HOTEL_WORDS = [
    ("montaza", "Rixos Montaza Alexandria", None), ("منتزه", "Rixos Montaza Alexandria", None),
    ("seagate", "Rixos Premium Seagate", None), ("سيجيت", "Rixos Premium Seagate", None),
    ("magawish", "Rixos Premium Magawish Suites & Villas", None), ("مجاويش", "Rixos Premium Magawish Suites & Villas", None),
    ("radamis", "Rixos Radamis Sharm El Sheikh", None), ("راداميس", "Rixos Radamis Sharm El Sheikh", None),
    ("prive", "Club Privé by Rixos Sharm El Sheikh", 0), ("بريفيه", "Club Privé by Rixos Sharm El Sheikh", None),
]


def _word_hits(w: str):
    hotels, cities = set(), set()
    for alias, name, tol in FUZZY_HOTEL_WORDS:
        if fuzzy_word_hit(w, alias, tol):
            hotels.add(name)
    for alias, cs, tol in FUZZY_CITY_WORDS:
        if fuzzy_word_hit(w, alias, tol):
            cities |= set(cs)
    return hotels, cities


def _fuzzy_scope(m: str):
    """Typo/glue tolerant hotel or city detection on an already normalised message."""
    hotels, cities = set(), set()
    words = re.findall(r"[a-z\u0600-\u06ff]{3,}", m)
    for w in words:
        h, c = _word_hits(w)
        hotels |= h
        cities |= c
    if hotels:
        return {"hotels": hotels, "cities": None}
    if cities:
        if cities == {"Alamein", "New Alamein"} and any(w == "new" or fuzzy_word_hit(w, "جديده") for w in words):
            cities = {"New Alamein"}
        return {"hotels": None, "cities": cities}
    return None


# ---------------------------------------------------------- 1) DB -> chunks
def _source_ref(source_type: str, source_id) -> dict[str, str]:
    return {"source_type": source_type, "source_id": str(source_id)}


def _document_source(source_type: str, source_id, language="mixed") -> dict:
    return {
        "source_type": source_type,
        "source_id": str(source_id),
        "source_refs": [_source_ref(source_type, source_id)],
        "chunk_index": 0,
        "language": language,
    }


def _attach_source_metadata(chunks: list[dict], hotels: list) -> list[dict]:
    """Attach references to aggregates; direct records carry IDs when generated."""
    hotels_by_id = {hotel.id: hotel for hotel in hotels}

    def refs_for_hotel(hotel):
        refs = [_source_ref("hotel_properties", hotel.id)]
        if hotel.profile:
            refs.append(_source_ref("hotel_profiles", hotel.profile.property_id))
        if hotel.city:
            refs.append(_source_ref("cities", hotel.city.id))
        return refs

    def finish(chunk, source_type, source_id, refs=None, language="mixed"):
        chunk.update({
            "source_type": source_type,
            "source_id": str(source_id),
            "source_refs": sorted(
                { (ref["source_type"], ref["source_id"]): ref for ref in (refs or [_source_ref(source_type, source_id)]) }.values(),
                key=lambda ref: (ref["source_type"], ref["source_id"]),
            ),
            "chunk_index": 0,
            "language": language,
        })
        return chunk

    for chunk in chunks:
        kind = chunk.get("kind")
        hotel_id = chunk.get("hotel_id")
        hotel = hotels_by_id.get(hotel_id) if hotel_id is not None else None
        text = chunk.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("RAG source produced an empty document.")

        if kind == "global":
            if text.startswith("All hotels"):
                refs = [ref for hotel_row in hotels for ref in refs_for_hotel(hotel_row)]
                finish(chunk, "derived:hotel_directory", "all_active_hotels", refs)
            elif text.startswith("Which hotels"):
                refs = [ref for hotel_row in hotels for ref in refs_for_hotel(hotel_row)]
                refs.extend(_source_ref("room_types", room.id) for hotel_row in hotels
                            for room in hotel_row.room_types if room.is_active)
                finish(chunk, "derived:global_view_directory", "all_active_room_views", refs)
            else:
                raise ValueError("Unrecognized global RAG document.")
            continue

        if kind == "global_city":
            city = next((hotel_row.city for hotel_row in hotels
                         if hotel_row.city and str(hotel_row.city.id) == str(chunk.get("city_id"))), None)
            if city is None:
                raise ValueError("City summary has no matching source city.")
            refs = [_source_ref("cities", city.id)]
            refs.extend(_source_ref("hotel_properties", hotel_row.id) for hotel_row in hotels
                        if hotel_row.city_id == city.id)
            finish(chunk, "derived:city_hotel_directory", city.id, refs)
            continue

        if kind == "global_ranking":
            ranking_rows = [
                (hotel_row, policy) for hotel_row in hotels for policy in hotel_row.policies
                if policy.is_active and policy.policy_type == "CLEANLINESS"
                and (policy.conditions or {}).get("cleanliness_score") is not None
            ]
            finish(chunk, "derived:cleanliness_ranking", "active_cleanliness_policies",
                   [_source_ref("hotel_policies", policy.id) for _hotel_row, policy in ranking_rows] +
                   [_source_ref("hotel_properties", hotel_row.id) for hotel_row, _policy in ranking_rows])
            continue

        if hotel is None:
            raise ValueError(f"RAG document kind {kind!r} has no matching hotel source.")

        if kind == "hotel":
            finish(chunk, "hotel_properties", chunk.get("source_id", hotel.id), refs_for_hotel(hotel))
        elif kind == "services_text":
            if hotel.profile is None:
                raise ValueError("Service text has no matching hotel profile.")
            finish(chunk, "hotel_profiles", chunk.get("source_id", hotel.profile.property_id),
                   [_source_ref("hotel_profiles", hotel.profile.property_id)])
        elif kind == "services":
            links = [link for link in hotel.facility_links if link.is_available and link.facility]
            refs = refs_for_hotel(hotel) + [ref for link in links for ref in (
                _source_ref("hotel_property_facilities", link.id),
                _source_ref("hotel_facilities", link.facility.id),
            )]
            finish(chunk, "derived:hotel_facility_summary", f"hotel:{hotel.id}", refs)
        elif kind == "room":
            room = next((row for row in hotel.room_types if row.id == chunk.get("room_id") and row.is_active), None)
            if room is None:
                raise ValueError("Room document has no matching active room type.")
            if chunk.get("source_type") != "room_types" or str(chunk.get("source_id")) != str(room.id):
                raise ValueError("Room document is missing its directly assigned room type ID.")
            refs = [_source_ref("room_types", room.id), _source_ref("hotel_properties", hotel.id)]
            refs.extend(_source_ref("room_type_features", link.id) for link in room.feature_links
                        if link.is_available and link.feature)
            refs.extend(_source_ref("room_features", link.feature.id) for link in room.feature_links
                        if link.is_available and link.feature)
            finish(chunk, "room_types", room.id, refs)
        elif kind == "views":
            rooms = [room for room in hotel.room_types if room.is_active]
            finish(chunk, "derived:hotel_room_views", f"hotel:{hotel.id}",
                   refs_for_hotel(hotel) +
                   [_source_ref("room_types", room.id) for room in rooms])
        elif kind in {"policy", "cleanliness"}:
            source_id = chunk.get("source_id")
            if chunk.get("source_type") != "hotel_policies" or source_id is None:
                raise ValueError(f"{kind} document is missing its directly assigned policy ID.")
            finish(chunk, "hotel_policies", source_id)
        elif kind == "faq":
            source_id = chunk.get("source_id")
            if chunk.get("source_type") != "hotel_faqs" or source_id is None:
                raise ValueError("FAQ document is missing its directly assigned FAQ ID.")
            finish(chunk, "hotel_faqs", source_id, language=chunk.get("language", "mixed"))
        elif kind == "restaurant":
            restaurants = [restaurant for restaurant in hotel.restaurants if restaurant.is_active]
            finish(chunk, "derived:hotel_restaurant_summary", f"hotel:{hotel.id}",
                   refs_for_hotel(hotel) +
                   [_source_ref("hotel_restaurants", restaurant.id) for restaurant in restaurants])
        else:
            raise ValueError(f"Unsupported RAG document kind {kind!r}.")
    return chunks


def build_chunks(db: Session) -> list[dict]:
    chunks: list[dict] = []
    hotels = db.execute(
        select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
    ).scalars().all()
    if not hotels:
        raise RuntimeError("No active hotel source records; refusing to reconcile the RAG index.")

    overview, by_city, view_map, clean_rank = [], {}, {}, []

    for h in hotels:
        city_en = h.city.name_en if h.city else ""
        city_ar = h.city.name if h.city else ""
        name_ar = HOTEL_AR.get(h.name, "")
        head = f"Hotel: {h.name} / {name_ar} ({city_en} / {city_ar})"
        meta = {"hotel_id": h.id, "hotel_name": h.name, "city_en": city_en, "city_ar": city_ar}
        p = h.profile
        stars = p.star_rating if p else ""

        overview.append(f"{h.name} / {name_ar} - {city_en} / {city_ar} - {stars} stars")
        by_city.setdefault((h.city_id, city_en, city_ar), []).append(f"{h.name} / {name_ar}")

        # --- hotel profile
        if p:
            chunks.append({**meta, **_document_source("hotel_properties", h.id), "kind": "hotel", "text": (
                f"{head}. Address: {h.address or ''}. Stars: {stars}. {p.description or ''} "
                f"Highlights: {_j(p.highlights)}. Check-in {p.check_in_time or ''}, check-out {p.check_out_time or ''}. "
                f"Reception: {p.reception_hours or ''}. Accessibility: {p.accessibility_information or ''}")})
            if p.service_information:
                chunks.append({**meta, "kind": "services_text", "text": f"{head}. Services and overview / الخدمات: {p.service_information}"})
        else:
            chunks.append({**meta, **_document_source("hotel_properties", h.id), "kind": "hotel", "text": f"{head}. Address: {h.address or ''}"})

        # --- facilities / services
        fac_lines = []
        for l in h.facility_links:
            if not l.is_available or not l.facility:
                continue
            f = l.facility
            ar = FACILITY_AR.get(f.code, "")
            extra = []
            if l.additional_charge:
                extra.append("extra charge / بمصاريف إضافية")
            if l.reservation_required:
                extra.append("reservation needed / محتاج حجز")
            fac_lines.append(f"{f.name} / {ar}" + (f" ({'; '.join(extra)})" if extra else ""))
        if fac_lines:
            chunks.append({**meta, "kind": "services", "text": (
                f"{head}. Services and facilities / الخدمات والمرافق (pool مسبح, beach شاطئ, spa سبا, gym جيم, wifi واي فاي, "
                f"kids club نادي أطفال, parking جراج, airport transfer توصيل): " + "; ".join(fac_lines))})

        # --- rooms + views
        views_here: dict[str, list[str]] = {}
        for r in h.room_types:
            if not r.is_active:
                continue
            view = r.view_type or "Resort View"
            view_ar = VIEW_AR.get(view, "")
            views_here.setdefault(view, []).append(r.name)
            feats = [lk.feature.name for lk in r.feature_links if lk.is_available and lk.feature]
            price = f"From {r.base_price:,.0f} {r.base_price_currency_code or 'EGP'} per night." if r.base_price else ""
            chunks.append({**meta, **_document_source("room_types", r.id), "kind": "room", "room_id": r.id, "text": (
                f"{head}. Room: {r.name} / {r.name_ar or ''}. Type: {r.accommodation_type}, {r.room_category or ''}. "
                f"Bed / السرير: {r.bed_type or ''} ({'سريرين منفصلين / two single beds' if 'twin' in (r.bed_type or '').lower() else 'سرير واحد كبير / one big bed'}). View / الإطلالة: {view} / {view_ar}. Size: {r.room_size_sqm or ''} sqm. "
                f"Max adults {r.max_adults}, max children {r.max_children}. Balcony: {_yn(r.has_balcony)}. Terrace: {_yn(r.has_terrace)}. "
                f"Private pool: {_yn(r.has_private_pool)}. {price} Features: {_j(feats)}. "
                f"{r.description or ''} {r.description_ar or ''}")})
        if views_here:
            lines = []
            for v, names in sorted(views_here.items()):
                lines.append(f"{v} / {VIEW_AR.get(v, '')}: {len(names)} rooms ({_j(names[:6])}{'...' if len(names) > 6 else ''})")
                view_map.setdefault(v, []).append(f"{h.name} ({len(names)} rooms)")
            chunks.append({**meta, "kind": "views", "text": (
                f"{head}. Room views available / الإطلالات المتاحة (sea view إطلالة بحرية ع البحر, garden حديقة, pool مسبح): " + "; ".join(lines))})

        # --- policies, cleanliness, FAQs, restaurants
        for pol in h.policies:
            if not pol.is_active:
                continue
            if pol.policy_type == "CLEANLINESS":
                score = (pol.conditions or {}).get("cleanliness_score")
                if score is not None:
                    clean_rank.append((float(score), h.name, name_ar))
                # never write "None/10" into the text the model reads
                score_txt = f"Cleanliness score: {float(score):g}/10. " if score is not None else ""
                chunks.append({**meta, **_document_source("hotel_policies", pol.id), "kind": "cleanliness", "text": (
                    f"{head}. Cleanliness and hygiene / النظافة والتعقيم. {score_txt}{pol.description}")})
            else:
                chunks.append({**meta, **_document_source("hotel_policies", pol.id), "kind": "policy", "text": f"{head}. Policy ({pol.policy_type}): {pol.title}. {pol.description}"})
        for f in h.faqs:
            if f.is_active:
                chunks.append({**meta, **_document_source("hotel_faqs", f.id, f.language), "kind": "faq", "text": f"{head}. Q: {f.question} A: {f.answer}"})
        rests = [rs for rs in h.restaurants if rs.is_active]
        if rests:
            chunks.append({**meta, "kind": "restaurant", "text": (
                f"{head}. Restaurants and dining / المطاعم: " + "; ".join(
                    f"{rs.name} ({rs.venue_type}, {rs.cuisine or ''}{', reservation needed' if rs.reservation_required else ''})"
                    for rs in rests))})

    # --- global chunks (hotel_id None)
    g = {"hotel_id": None, "hotel_name": "", "city_en": "", "city_ar": ""}
    chunks.append({**g, "kind": "global", "text": "All hotels / كل الفروع والفنادق: " + "; ".join(overview)})
    for (city_id, c_en, c_ar), names in by_city.items():
        chunks.append({**g, "kind": "global_city", "city_id": city_id, "city_en": c_en, "city_ar": c_ar, "text": (
            f"Hotels in {c_en} / الفنادق في {c_ar}: " + "; ".join(names))})
    if view_map:
        chunks.append({**g, "kind": "global", "text": "Which hotels have which room views / مين عنده اطلالة ايه: " + " | ".join(
            f"{v} / {VIEW_AR.get(v, '')}: {_j(hs)}" for v, hs in sorted(view_map.items()))})
    if clean_rank:
        clean_rank.sort(reverse=True)
        chunks.append({**g, "kind": "global_ranking", "text": (
            "Cleanliness ranking, cleanest hotel first / ترتيب النظافة، الأنظف الأول (scores out of 10): " + "; ".join(
                f"{n} / {a} = {s}" for s, n, a in clean_rank))})
    return _attach_source_metadata(chunks, hotels)


# ------------------------------------------------------------ 2) embeddings
def embed_sync(texts: list[str]) -> list[list[float]]:
    out = []
    for i in range(0, len(texts), 16):
        r = httpx.post(f"{OLLAMA_URL}/api/embed", json={"model": EMBED_MODEL, "input": texts[i:i + 16]}, timeout=600)
        r.raise_for_status()
        out.extend(r.json()["embeddings"])
    return out


async def embed_async(text: str) -> list[float]:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(f"{OLLAMA_URL}/api/embed", json={"model": EMBED_MODEL, "input": [text]})
        r.raise_for_status()
        return r.json()["embeddings"][0]


def _norm_vec(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b))


# ---------------------------------------------------------- 3) build / load
def _document_key(document: dict) -> tuple[str, str, int, str]:
    required = ("source_type", "source_id", "chunk_index", "language")
    if any(document.get(key) is None for key in required):
        raise ValueError("RAG document is missing stable source identity metadata.")
    if not isinstance(document["source_type"], str) or not document["source_type"]:
        raise ValueError("RAG source_type must be a non-empty string.")
    if not isinstance(document["source_id"], (str, int)) or not str(document["source_id"]):
        raise ValueError("RAG source_id must be a non-empty string or integer.")
    if isinstance(document["chunk_index"], bool) or not isinstance(document["chunk_index"], int) or document["chunk_index"] < 0:
        raise ValueError("RAG chunk_index must be a non-negative integer.")
    if not isinstance(document["language"], str) or not document["language"]:
        raise ValueError("RAG language must be a non-empty string.")
    if not isinstance(document.get("text"), str) or not document["text"].strip():
        raise ValueError("RAG document text must be non-empty.")
    refs = document.get("source_refs")
    if not isinstance(refs, list) or not refs:
        raise ValueError("RAG document must include at least one source reference.")
    for ref in refs:
        if not isinstance(ref, dict) or not ref.get("source_type") or not ref.get("source_id"):
            raise ValueError("RAG source_refs contain an invalid source reference.")
    return (document["source_type"], str(document["source_id"]), document["chunk_index"], document["language"])


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_INDEXED_SOURCE_TABLES = (
    "hotel_properties", "hotel_profiles", "cities", "room_types",
    "room_type_features", "room_features", "hotel_policies", "hotel_faqs",
    "hotel_restaurants", "hotel_property_facilities", "hotel_facilities",
)


def _read_source_inventory(db: Session) -> dict:
    """Independently query all eligible indexed rows for completeness checks."""
    active_property = HotelProperty.is_active.is_(True)
    records = {table: set() for table in _INDEXED_SOURCE_TABLES}
    expected_documents: set[tuple[str, str, str, int, str]] = set()
    expected_derived_documents: set[tuple[str, str, str, int, str]] = set()

    property_ids = db.scalars(select(HotelProperty.id).where(active_property)).all()
    records["hotel_properties"] = {str(value) for value in property_ids}
    expected_documents.update(("hotel", "hotel_properties", str(value), 0, "mixed") for value in property_ids)
    if property_ids:
        expected_derived_documents.add(
            ("global", "derived:hotel_directory", "all_active_hotels", 0, "mixed")
        )

    profile_rows = db.execute(
        select(HotelProfile.property_id, HotelProfile.service_information)
        .join(HotelProperty, HotelProfile.property_id == HotelProperty.id)
        .where(active_property)
    ).all()
    for property_id, service_information in profile_rows:
        records["hotel_profiles"].add(str(property_id))
        if service_information:
            expected_documents.add(("services_text", "hotel_profiles", str(property_id), 0, "mixed"))

    city_ids = db.scalars(
        select(City.id).join(HotelProperty, HotelProperty.city_id == City.id).where(active_property)
    ).all()
    records["cities"] = {str(value) for value in city_ids}
    expected_derived_documents.update(
        ("global_city", "derived:city_hotel_directory", str(value), 0, "mixed")
        for value in city_ids
    )

    room_rows = db.execute(
        select(RoomType.id, RoomType.property_id).join(HotelProperty, RoomType.property_id == HotelProperty.id)
        .where(active_property, RoomType.is_active.is_(True))
    ).all()
    records["room_types"] = {str(room_id) for room_id, _property_id in room_rows}
    expected_documents.update(("room", "room_types", str(room_id), 0, "mixed") for room_id, _property_id in room_rows)
    if room_rows:
        expected_derived_documents.add(
            ("global", "derived:global_view_directory", "all_active_room_views", 0, "mixed")
        )
    expected_derived_documents.update(
        ("views", "derived:hotel_room_views", f"hotel:{property_id}", 0, "mixed")
        for property_id in {property_id for _room_id, property_id in room_rows}
    )

    feature_rows = db.execute(
        select(RoomTypeFeature.id, RoomTypeFeature.feature_id)
        .join(RoomFeature, RoomFeature.id == RoomTypeFeature.feature_id)
        .join(RoomType, RoomType.id == RoomTypeFeature.room_type_id)
        .join(HotelProperty, HotelProperty.id == RoomType.property_id)
        .where(active_property, RoomType.is_active.is_(True), RoomTypeFeature.is_available.is_(True))
    ).all()
    records["room_type_features"] = {str(link_id) for link_id, _feature_id in feature_rows}
    records["room_features"] = {str(feature_id) for _link_id, feature_id in feature_rows}

    policy_rows = db.execute(
        select(HotelPolicy.id, HotelPolicy.policy_type, HotelPolicy.conditions)
        .join(HotelProperty, HotelPolicy.property_id == HotelProperty.id)
        .where(active_property, HotelPolicy.is_active.is_(True))
    ).all()
    records["hotel_policies"] = {str(policy_id) for policy_id, _policy_type, _conditions in policy_rows}
    expected_documents.update(
        ("cleanliness" if policy_type == "CLEANLINESS" else "policy",
         "hotel_policies", str(policy_id), 0, "mixed")
        for policy_id, policy_type, _conditions in policy_rows
    )
    if any(policy_type == "CLEANLINESS" and (conditions or {}).get("cleanliness_score") is not None
           for _policy_id, policy_type, conditions in policy_rows):
        expected_derived_documents.add(
            ("global_ranking", "derived:cleanliness_ranking", "active_cleanliness_policies", 0, "mixed")
        )

    faq_rows = db.execute(
        select(HotelFAQ.id, HotelFAQ.language)
        .join(HotelProperty, HotelFAQ.property_id == HotelProperty.id)
        .where(active_property, HotelFAQ.is_active.is_(True))
    ).all()
    records["hotel_faqs"] = {str(faq_id) for faq_id, _language in faq_rows}
    expected_documents.update(
        ("faq", "hotel_faqs", str(faq_id), 0, language) for faq_id, language in faq_rows
    )

    restaurant_rows = db.execute(
        select(HotelRestaurant.id, HotelRestaurant.property_id).join(HotelProperty, HotelRestaurant.property_id == HotelProperty.id)
        .where(active_property, HotelRestaurant.is_active.is_(True))
    ).all()
    records["hotel_restaurants"] = {str(restaurant_id) for restaurant_id, _property_id in restaurant_rows}
    expected_derived_documents.update(
        ("restaurant", "derived:hotel_restaurant_summary", f"hotel:{property_id}", 0, "mixed")
        for property_id in {property_id for _restaurant_id, property_id in restaurant_rows}
    )

    facility_rows = db.execute(
        select(HotelPropertyFacility.id, HotelPropertyFacility.facility_id, HotelPropertyFacility.property_id)
        .join(HotelFacility, HotelFacility.id == HotelPropertyFacility.facility_id)
        .join(HotelProperty, HotelProperty.id == HotelPropertyFacility.property_id)
        .where(active_property, HotelPropertyFacility.is_available.is_(True))
    ).all()
    records["hotel_property_facilities"] = {str(link_id) for link_id, _facility_id, _property_id in facility_rows}
    records["hotel_facilities"] = {str(facility_id) for _link_id, facility_id, _property_id in facility_rows}
    expected_derived_documents.update(
        ("services", "derived:hotel_facility_summary", f"hotel:{property_id}", 0, "mixed")
        for property_id in {property_id for _link_id, _facility_id, property_id in facility_rows}
    )

    return {
        "records": records,
        "documents": expected_documents,
        "derived_documents": expected_derived_documents,
    }


def _reconcile_source_documents(documents: list[dict], inventory: dict) -> None:
    """Require exact row-reference and one-document-per-record reconciliation."""
    keys = [_document_key(document) for document in documents]
    if len(keys) != len(set(keys)):
        raise RuntimeError("Source reconciliation produced duplicate document identities.")

    actual_records = {table: set() for table in _INDEXED_SOURCE_TABLES}
    unexpected_tables: set[str] = set()
    actual_documents = set()
    actual_derived_documents = []
    for document in documents:
        identity = (document["kind"], document["source_type"], str(document["source_id"]),
                    document["chunk_index"], document["language"])
        if str(document["source_type"]).startswith("derived:"):
            actual_derived_documents.append(identity)
        else:
            actual_documents.add(identity)
        for ref in document["source_refs"]:
            table = ref["source_type"]
            if table not in actual_records:
                unexpected_tables.add(table)
            else:
                actual_records[table].add(str(ref["source_id"]))

    missing = {
        table: sorted(inventory["records"].get(table, set()) - actual_records[table])
        for table in _INDEXED_SOURCE_TABLES
        if inventory["records"].get(table, set()) != actual_records[table]
    }
    extra = {
        table: sorted(actual_records[table] - inventory["records"].get(table, set()))
        for table in _INDEXED_SOURCE_TABLES
        if actual_records[table] - inventory["records"].get(table, set())
    }
    missing_documents = inventory["documents"] - actual_documents
    extra_documents = actual_documents - inventory["documents"]
    expected_derived_documents = inventory.get("derived_documents", set())
    actual_derived_set = set(actual_derived_documents)
    missing_derived_documents = expected_derived_documents - actual_derived_set
    unexpected_derived_documents = actual_derived_set - expected_derived_documents
    duplicate_derived_documents = sorted(
        identity for identity in actual_derived_set
        if actual_derived_documents.count(identity) > 1
    )
    if (missing or extra or missing_documents or extra_documents or unexpected_tables
            or missing_derived_documents or unexpected_derived_documents or duplicate_derived_documents):
        raise RuntimeError(
            "RAG source reconciliation failed: "
            f"missing_records={missing}, extra_records={extra}, "
            f"missing_documents={sorted(missing_documents)}, "
            f"extra_documents={sorted(extra_documents)}, unexpected_tables={sorted(unexpected_tables)}, "
            f"missing_derived_documents={sorted(missing_derived_documents)}, "
            f"unexpected_derived_documents={sorted(unexpected_derived_documents)}, "
            f"duplicate_derived_documents={duplicate_derived_documents}"
        )


def _read_source_snapshot(db: Session) -> list[dict]:
    """Read the complete source graph in one read-only PostgreSQL snapshot."""
    if db.in_transaction():
        raise RuntimeError("Indexing requires a fresh database session for a consistent read-only snapshot.")
    with db.begin():
        connection = db.connection()
        connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        documents = build_chunks(db)
        if not documents:
            raise RuntimeError("Source reconciliation returned no documents; preserving the existing index.")
        inventory = _read_source_inventory(db)
        _reconcile_source_documents(documents, inventory)
        return documents


def _valid_vector(vector) -> bool:
    return (isinstance(vector, list) and bool(vector)
            and all(not isinstance(value, bool) and isinstance(value, (int, float))
                    and math.isfinite(value) for value in vector))


def _validated_query_vector(vector, index: list[dict]) -> list[float]:
    if not _valid_vector(vector):
        raise ValueError("query embedding must be a non-empty vector of finite numbers")

    indexed_dimensions = {
        len(document["vec"])
        for document in index
        if document.get("_vector_compatible") and _valid_vector(document.get("vec"))
    }
    expected_dimension = EMBEDDING_DIMENSIONS.get(EMBED_MODEL)
    if expected_dimension is None:
        if len(indexed_dimensions) != 1:
            raise ValueError("cannot verify query embedding dimension for the configured model")
        expected_dimension = next(iter(indexed_dimensions))
    elif indexed_dimensions and indexed_dimensions != {expected_dimension}:
        raise ValueError("compatible indexed vectors do not match the configured model dimension")

    if len(vector) != expected_dimension:
        raise ValueError(
            f"query embedding dimension {len(vector)} does not match expected dimension {expected_dimension}"
        )
    return _norm_vec(vector)


def _read_existing_index() -> list[dict]:
    if not INDEX_PATH.exists():
        return []
    with INDEX_PATH.open("r", encoding="utf-8") as index_file:
        documents = json.load(index_file)
    if not isinstance(documents, list):
        raise ValueError("Existing RAG index must be a JSON document list.")
    if any(not isinstance(document, dict) for document in documents):
        raise ValueError("Existing RAG index contains a non-object document.")
    return documents


def _prepare_index_documents(source_documents: list[dict], existing: list[dict]) -> list[dict]:
    """Reuse only exact text/model matches; legacy vectors are always re-embedded."""
    by_key: dict[tuple[str, str, int, str], dict] = {}
    for document in existing:
        try:
            key = _document_key(document)
        except (KeyError, TypeError, ValueError):
            continue  # Legacy records have no stable key and cannot safely be reused.
        if key in by_key:
            raise ValueError("Existing RAG index contains duplicate document identities.")
        by_key[key] = document

    prepared: list[dict] = []
    to_embed: list[dict] = []
    for source in source_documents:
        document = dict(source)
        key = _document_key(document)
        content_hash = _content_hash(document["text"])
        previous = by_key.get(key)
        reusable = bool(
            previous
            and previous.get("content_hash") == content_hash
            and previous.get("embedding_model") == EMBED_MODEL
            and _valid_vector(previous.get("vec"))
            and previous.get("embedding_dimension") == len(previous["vec"])
        )
        document["content_hash"] = content_hash
        if reusable:
            document["vec"] = previous["vec"]
            document["embedding_model"] = EMBED_MODEL
            document["embedding_dimension"] = len(previous["vec"])
            document["indexed_at"] = previous.get("indexed_at") or datetime.now(timezone.utc).isoformat()
        else:
            document["embedding_model"] = EMBED_MODEL
            document["indexed_at"] = datetime.now(timezone.utc).isoformat()
            to_embed.append(document)
        prepared.append(document)

    vectors = embed_sync([document["text"] for document in to_embed]) if to_embed else []
    if len(vectors) != len(to_embed):
        raise ValueError("Embedding service returned a different number of vectors than requested.")
    expected_dimension = None
    for document in prepared:
        vector = document.get("vec")
        if vector is not None:
            if not _valid_vector(vector):
                raise ValueError("RAG index contains an invalid embedding vector.")
            dimension = len(vector)
            if expected_dimension is not None and dimension != expected_dimension:
                raise ValueError("RAG index contains inconsistent embedding dimensions.")
            expected_dimension = dimension
    for document, vector in zip(to_embed, vectors):
        if not _valid_vector(vector):
            raise ValueError("Embedding service returned an invalid vector.")
        dimension = len(vector)
        if expected_dimension is not None and dimension != expected_dimension:
            raise ValueError("Embedding model returned a vector with an inconsistent dimension.")
        expected_dimension = dimension
        document["vec"] = _norm_vec(vector)
        document["embedding_dimension"] = dimension

    # Reject serialization hazards before creating a backup or replacing the index.
    json.dumps(prepared, ensure_ascii=False, allow_nan=False)
    return prepared


def _create_index_backup() -> Path | None:
    if not INDEX_PATH.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = INDEX_PATH.with_name(f"{INDEX_PATH.name}.backup-{stamp}")
    created = False
    try:
        with INDEX_PATH.open("rb") as source:
            with backup.open("xb") as destination:
                created = True
                shutil.copyfileobj(source, destination)
                destination.flush()
                os.fsync(destination.fileno())
    except Exception:
        if created:
            try:
                backup.unlink()
            except FileNotFoundError:
                pass
        raise
    return backup


def _replace_index_file(source: Path, target: Path) -> None:
    os.replace(source, target)


def _write_index_atomically(documents: list[dict]) -> None:
    payload = json.dumps(documents, ensure_ascii=False, allow_nan=False)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(INDEX_PATH.parent),
            prefix=f".{INDEX_PATH.name}.", suffix=".tmp", delete=False,
        ) as temporary:
            temp_path = Path(temporary.name)
            temporary.write(payload)
            temporary.flush()
            os.fsync(temporary.fileno())
        _create_index_backup()
        _replace_index_file(temp_path, INDEX_PATH)
        temp_path = None
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass


def build_index(db: Session) -> int:
    """Explicitly refresh the derived index; never called from application startup."""
    source_documents = _read_source_snapshot(db)
    existing = _read_existing_index()
    prepared = _prepare_index_documents(source_documents, existing)
    _write_index_atomically(prepared)
    global _INDEX
    _INDEX = None
    return len(prepared)


def load_index() -> list[dict]:
    global _INDEX
    if _INDEX is None:
        _INDEX = json.loads(INDEX_PATH.read_text(encoding="utf-8")) if INDEX_PATH.exists() else []
        for c in _INDEX:
            c["_tok"] = tokens(c["text"])
            vector = c.get("vec")
            c["_vector_compatible"] = bool(
                c.get("embedding_model") == EMBED_MODEL
                and c.get("embedding_dimension") == (len(vector) if isinstance(vector, list) else None)
                and _valid_vector(vector)
            )
    return _INDEX


# ------------------------------------------------- 4) which hotel / city?
CITY_ALIASES = [  # longest first
    ("new alamein", {"New Alamein"}), ("العلمين الجديده", {"New Alamein"}), ("علمين الجديده", {"New Alamein"}),
    ("alamein", {"Alamein", "New Alamein"}), ("علمين", {"Alamein", "New Alamein"}),
    ("alexandria", {"Alexandria"}), ("alex", {"Alexandria"}), ("اسكندريه", {"Alexandria"}), ("سكندريه", {"Alexandria"}),
    ("sharm", {"Sharm El Sheikh"}), ("شرم", {"Sharm El Sheikh"}),
    ("hurghada", {"Hurghada"}), ("غردقه", {"Hurghada"}),
]
HOTEL_ALIASES = [  # (alias, hotel name)
    ("montaza", "Rixos Montaza Alexandria"), ("منتزه", "Rixos Montaza Alexandria"),
    ("premium alamein", "Rixos Premium Alamein"), ("بريميوم العلمين", "Rixos Premium Alamein"),
    ("seagate", "Rixos Premium Seagate"), ("سيجيت", "Rixos Premium Seagate"),
    ("magawish", "Rixos Premium Magawish Suites & Villas"), ("مجاويش", "Rixos Premium Magawish Suites & Villas"),
    ("radamis", "Rixos Radamis Sharm El Sheikh"), ("راداميس", "Rixos Radamis Sharm El Sheikh"),
    ("prive", "Club Privé by Rixos Sharm El Sheikh"), ("بريفيه", "Club Privé by Rixos Sharm El Sheikh"),
]
_CITY_PREFIX = r"(?:ال|وال|بال|فال|كال|لل|ل|ب|و|ف)?"
_LETTER = r"a-z\u0600-\u06ff"


def _city_rx(alias: str):
    return re.compile(r"(?<![" + _LETTER + r"])" + _CITY_PREFIX + re.escape(alias) + r"(?![" + _LETTER + r"])")


def _hotels_in_message(m: str) -> set:
    """Every hotel named in the message. The longest name wins, so
    "كلوب بريفيه باي ريكسوس شرم الشيخ" is not also read as "ريكسوس شرم الشيخ"."""
    pairs = [(norm(a), n) for a, n in HOTEL_ALIASES]
    pairs += [(norm(ar), en) for en, ar in HOTEL_AR.items()]
    pairs += [(norm(en), en) for en in HOTEL_AR]
    pairs = [(a, n) for a, n in pairs if a]
    pairs.sort(key=lambda x: -len(x[0]))
    text, found = m, set()
    for alias, name in pairs:
        pos = text.find(alias)
        while pos >= 0:
            found.add(name)
            text = text[:pos] + (" " * len(alias)) + text[pos + len(alias):]
            pos = text.find(alias)
    return found


def detect_scope(message: str):
    """Hotel / city named IN THIS MESSAGE (never from the history).

    Order: exact hotel names -> typo-tolerant hotel words -> exact city (with glued prefixes)
    -> typo-tolerant city words. So "فالغردقة", "فاالغردقة", "الغرقدة", "hurgada", "sharem" all work."""
    m = norm(message)
    hotel_names = _hotels_in_message(m)
    if hotel_names:
        return {"hotels": hotel_names, "cities": None}
    fz = _fuzzy_scope(m)
    if fz and fz["hotels"]:
        return fz
    for alias, cities in CITY_ALIASES:  # longest first: first match wins, so "العلمين الجديدة" is not also "العلمين"
        if _city_rx(alias).search(m):
            return {"hotels": None, "cities": set(cities)}
    if fz:
        return fz
    return {"hotels": None, "cities": None}


def _cities_in_message(m: str) -> set:
    """All cities named (exact or fuzzy), for "compare Sharm and Hurghada"."""
    out: set = set()
    for alias, cs in CITY_ALIASES:
        if _city_rx(alias).search(m):
            out |= set(cs)
    fz = _fuzzy_scope(m)
    if fz and fz["cities"]:
        out |= set(fz["cities"])
    return out


KIND_HINTS = [
    (r"نظاف|نضاف|نضيف|clean|hygien|housekeep|تعقيم", {"cleanliness": 0.25, "global_ranking": 0.45}),
    (r"اطلاله|إطلاله|ع البحر|علي البحر|على البحر|بحر|view|sea|garden|حديقه|مسبح.*اطلاله|pool view", {"views": 0.25, "room": 0.05, "global": 0.1}),
    (r"خدمات|خدمه|مرافق|service|facilit|amenit|واي فاي|wifi|wi-fi|spa|سبا|جيم|gym|beach|شاطي|مسبح|pool|اطفال|kids|parking|جراج|مطار|airport", {"services": 0.25, "faq": 0.05}),
    (r"مطعم|مطاعم|اكل|restaurant|dining|food|breakfast|فطار", {"restaurant": 0.25}),
    (r"فروع|فرع|branches|branch|which hotels|list|كل الفنادق|افضل|احسن|best|recommend|انظف|cleanest|top", {"global": 0.2, "global_city": 0.15, "global_ranking": 0.1}),
    (r"سياس|policy|policies|check.?in|check.?out|الغاء|cancel|pets|حيوان|smok|تدخين", {"policy": 0.2}),
]

PRICE_WORDS = re.compile(
    r"سعر|اسعار|بكام|بكم|تكلف|كام جنيه|price|prices|cost|how much|rate|rates|tariff|"
    r"احجز|حجز|book|reserve|reservation|availab|متاح.*(يوم|تاريخ|ليل)|عرض|عروض|خصم|offer|promo|discount|"
    r"ليله|ليالي|nights?\b")


# ------------------------------------------- is this about hotels at all? (on normalised text)
STRONG_DOMAIN = re.compile(
    r"فندق|فنادق|فرع|فروع|منتجع|ريزورت|غرف|اوض|جناح|اجنحه|سويت|فيلا|فيلات|سرير|اطلال|بلكون|تراس|"
    r"حجز|احجز|عرض|عروض|خصم|سعر|اسعار|بكام|بكم|تكلف|ليله|ليالي|نظاف|نضاف|خدمات|مرافق|مطعم|مطاعم|فطار|"
    r"مسبح|شاطي|سبا|جيم|واي ?فاي|وايفاي|انترنت|مطار|ريكسوس|الغاء|سياس|تشيك|نزيل|نجوم|تدخين|حيوان|ماساج|ساونا|جاكوزي|باركينج|"
    r"غداء|عشاء|افطار|اقامه|ريسبشن|استقبال|عنوان|موقع|لوكيشن|"
    r"\b(?:hotels?|rooms?|suites?|villas?|bungalows?|rixos|branch(?:es)?|resort|spa|gym|pool|beach|restaurants?|"
    r"breakfast|dinner|reservation|check-?in|check-?out|nights?|guests?|stay|view|beds?|balcony|terrace|"
    r"amenit\w*|facilit\w*|services?|clean\w*|wifi|wi-fi|internet|airport|parking|prices?|rates?|offers?|"
    r"discounts?|cheap\w*|expensive|polic(?:y|ies)|cancel\w*|location|address|phone|smok\w*|pets?|massage|sauna|lunch|reception)\b")
WEAK_DOMAIN = re.compile(
    r"كام|بكام|بكم|ارخص|اغلي|اغلا|افضل|احسن|انسب|ارشح|رخيص|غالي|قارن|الفرق|بحر|اطفال|ضيف|ترتيب|"
    r"\b(?:best|cheap\w*|compare|comparison|difference|recommend\w*|how much|cost|book|reserve|kids|children|sea|rank(?:ing)?|"
    r"ocean|family|sleeps?)\b")
HOTEL_DOMAIN = re.compile(STRONG_DOMAIN.pattern + "|" + WEAK_DOMAIN.pattern)  # kept for old callers

# "where are your branches / how many branches / list the branches": an overview, never about the old city
OVERVIEW_Q = re.compile(
    r"(فين|وين|اين|where).{0,25}(فروع|فرع|فنادق|فندق|branches|branch|hotels|hotel|locations|location|مدن|cities)|"
    r"(فروع|فرع|فنادق|branches|hotels|locations|مدن|cities).{0,25}(فين|وين|اين|where)|"
    r"(كل|جميع|all|list|اسماء|قائمه|اعرض|وريني|show( me)?)\s*(ال)?(فروع|فنادق|branches|hotels)|"
    r"(ايه|اي|which|what)\s*(ال)?(فروع|فنادق|مدن|branches|hotels|cities)|فروعكم|your (?:branches|hotels|locations)")
GLOBAL_CUE = re.compile(
    r"كل (?:ال)?(?:فروع|فنادق)|اي فرع|اي فندق|في كل|بشكل عام|بصفه عامه|"
    r"\ball (?:the |your )?(?:hotels|branches)|\bany (?:hotel|branch)|\bevery\b|\boverall\b|in general")
# real follow-up wording: it points back at the previous answer
REF_CUE = re.compile(
    r"فيهم|منهم|بينهم|عنهم|بتوعهم|مميزاتهم|تفاصيلهم|الاتنين|كلهم|\bهما\b|دول|\bدي\b|\bده\b|\bدا\b|فيها\b|عنها|عنه\b|"
    r"بتاعه|بتاعها|سعرها|سعره|مميزاتها|نفس|اللي (?:كنا|قلت|فات)|زي ما|كمان|برضو|"
    r"\b(?:them|those|these|it|its|their|that one|this one|there|same|both|also)\b|what about|how about|and in\b")
REF_PLURAL = re.compile(
    r"فيهم|منهم|بينهم|عنهم|بتوعهم|مميزاتهم|تفاصيلهم|الاتنين|كلهم|\bهما\b|دول|الفروع دي|الفنادق دي|"
    r"\b(?:them|those|these|their|both|all of)\b")
FOLLOW_START = re.compile(r"^(?:طب|طيب|وبعدين|ثم|اه و|وكمان|و كمان|و |and |then |so |what about|how about)")
# a complete question that stands on its own ("best hotel", "cheapest branch")
COMPLETE_Q = re.compile(
    r"(افضل|احسن|اغلي|اغلا|ارخص|انظف|انسب|best|cheapest|cleanest|top|most expensive)\s*(?:ال)?\s*(فرع|فندق|فروع|فنادق|hotel|branch|hotels|branches)")


def history_allowed(message: str) -> bool:
    """ONE rule for when old messages may supply a hotel/city.

    NO  : "where are your branches", "all hotels", a complete "best hotel" question.
    YES : the message points back ("them", "فيهم", "طب في العلمين", "ايه مميزاتهم").
    Else: only a short fragment ("بكام", "والخدمات") continues the thread; a full question does not."""
    m = norm(message)
    if OVERVIEW_Q.search(m) or GLOBAL_CUE.search(m):
        return False
    if REF_CUE.search(m) or FOLLOW_START.search(m):
        return True
    if COMPLETE_Q.search(m):
        return False
    return len(re.findall(r"\w+", m)) <= 4


def _scope_from_history(message: str, history) -> dict:
    """Scope named in the message; otherwise (only if `history_allowed`) the scope of the nearest of the
    last 4 messages. A previous answer that listed N hotels gives all N, never a fixed first 3."""
    own = detect_scope(message)
    if own["hotels"] or own["cities"] or not history_allowed(message):
        return own
    for item in reversed((history or [])[-4:]):
        sc = detect_scope(item.get("content") or "")
        if sc["hotels"] or sc["cities"]:
            return sc
    return own


def looks_offtopic(message: str) -> bool:
    """No hotel word, no city/hotel, no follow-up wording at all (used when the model is not available)."""
    m = norm(message)
    sc = detect_scope(message)
    return not (STRONG_DOMAIN.search(m) or WEAK_DOMAIN.search(m) or sc["hotels"] or sc["cities"]
                or REF_CUE.search(m) or FOLLOW_START.search(m))


OFFTOPIC_AR = "أنا مساعد مخصص للرد على أسئلة الفنادق والغرف بس. لو عندك أي استفسار عن الفروع أو الغرف أو الأسعار أنا موجود."
OFFTOPIC_EN = "I can only answer questions about our hotels and rooms. If you have any question about our branches, rooms or prices, I'm happy to help."


def offtopic_reply(arabic: bool) -> str:
    return OFFTOPIC_AR if arabic else OFFTOPIC_EN


# ------------------------------------------------------ 5) friendly small talk (by meaning, any language)
_TALK = [  # order matters: each match is removed so the leftover words can be counted
    ("rude", re.compile(r"غبي|غبيه|حمار|بيئه|زباله|stupid|dumb|idiot|useless|you suck|waste")),
    ("about", re.compile(r"انت مين|انتي مين|مين انت|اسمك ايه|اسمك اي|ايه اسمك|\bwho are you\b|\bwhat are you\b|what is your name|"
                         r"whats your name|your name|بتعمل(?:ي)? ايه|بتعمل(?:ي)? اي\b|تقدر تعمل ايه|تقدر تساعدني|تساعدني في ايه|"
                         r"what can you do|how can you help|can you help me")),
    ("how", re.compile(r"ازيك|ازيكم|ازي حالك|عامل(?:ه)? ايه|عامل(?:ه)? اي\b|عاملين ايه|اخبارك|ايه الاخبار|ايه اخبارك|كيف حالك|"
                       r"كيفك|شلونك|how are you|how r u|how are u|hows it going|how is it going|what.?s up|whats up|"
                       r"how do you do|como estas|que tal|comment ca va|comment allez|wie gehts|wie geht|come stai|tudo bem")),
    ("thanks", re.compile(r"شكرا|شكر|مرسي|ميرسي|تسلم|تسلمي|thanks|thank you|thx|\bty\b|gracias|merci|danke|grazie|obrigad[oa]|shukran")),
    ("bye", re.compile(r"مع السلامه|باي|\bbye\b|goodbye|see you|adios|au revoir|tschuss|arrivederci|tchau|الي اللقاء")),
    ("greeting", re.compile(r"السلام عليكم|سلام عليكم|وعليكم السلام|وعليكم|اهلا|اهلين|مرحبا|مرحبتين|هلا|هاي|صباح الخير|صباح النور|"
                            r"مساء الخير|مساء النور|صباح الفل|صباح الورد|صباح القشطه|مساء الفل|\bhello\b|\bhi\b|\bhey\b|good (?:morning|evening|afternoon|night)|hola|"
                            r"buenos dias|buenas tardes|buenas noches|buenas|bonjour|bonsoir|salut|\bhallo\b|guten (?:tag|morgen|abend)|"
                            r"ciao|buongiorno|\bola\b|bom dia|boa tarde|boa noite|\bhej\b|merhaba|selam|namaste|konnichiwa|ni hao|"
                            r"nihao|你好|您好|привет|здравствуйте|こんにちは|안녕하세요|안녕|\bsalam\b|\bhowdy\b|greetings|\bsup\b|"
                            r"\byo\b|\bsalaam\b|marhaba|\bسلام\b")),
    ("ack", re.compile(r"تمام|ماشي|حلو|كويس|جميل|ممتاز|اوكي|اوك|\bok\b|okay|\bnice\b|\bgreat\b|\bcool\b|\bgood\b|perfect|برافو|عظيم|طيب")),
]
_TALK_FILLER = set("""يا ايوه اه طب طيب يعني ده دي كده اوي جدا خالص بقي انت انتي انتو انتم ان شاء الله والله you there so well dear
بيك بيكم ليك ليكم لك لكم كلكم جميعا فندم يافندم باشا استاذ استاذه the my friend bro صديقي كتير كثير very much a lot and و
are is u r am i im بقى يارب ربنا بخير""".split())

_TALK_ORDER = ["rude", "about", "thanks", "bye", "greeting+how", "how", "greeting", "ack", "laugh"]
_TALK_TEXT = {
    "rude": ("أنا آسف لو ما فهمتكش كويس. قولّي تحب تعرف إيه بالظبط (غرف، إطلالات، نظافة، خدمات، مطاعم) وأنا أساعدك.",
             "I'm sorry if I did not get that right. Tell me what you would like to know (rooms, views, cleanliness, services, restaurants) and I will help."),
    "about": ("أنا مساعد النزلاء، بساعدك تعرف عن الفروع والغرف والإطلالات والنظافة والخدمات والمطاعم. جرب تسأل مثلاً: أرخص غرفة في شرم.",
              "I'm the guest assistant. I can help with branches, rooms, views, cleanliness, services and restaurants. Try: cheapest room in Sharm."),
    "thanks": ("العفو! لو محتاج أي حاجة تانية أنا هنا.", "You're welcome! I'm here if you need anything else."),
    "bye": ("مع السلامة! نتمنى نشوفك قريب.", "Goodbye! Hope to see you soon."),
    "greeting+how": ("أهلاً بيك! الحمد لله تمام، شكراً لسؤالك. أقدر أساعدك في إيه عن الفنادق والغرف؟",
                     "Hello! I'm doing well, thank you. How can I help you with our hotels and rooms today?"),
    "how": ("الحمد لله تمام، شكراً لسؤالك! أقدر أساعدك في إيه النهاردة؟", "I'm doing well, thank you! How can I help you today?"),
    "greeting": ("أهلاً بيك! تحب تعرف إيه عن الفنادق والغرف؟", "Hello! What would you like to know about our hotels and rooms?"),
    "ack": ("تمام! لو عندك أي سؤال عن أي فرع أو غرفة أنا موجود.", "Great! Ask me anything about our branches or rooms."),
    "laugh": ("😊 أقدر أساعدك في إيه؟", "😊 What can I help you with?"),
}


def talk_reply(cats, arabic: bool) -> str | None:
    cats = set(cats or [])
    if "greeting" in cats and "how" in cats:
        cats.add("greeting+how")
    for key in _TALK_ORDER:
        if key in cats:
            return _TALK_TEXT[key][0 if arabic else 1]
    return None


def small_talk(message: str, arabic: bool) -> str | None:
    """Greetings / how are you / thanks / bye / who are you, in ANY language, by meaning.

    The message is small talk when every word of it is explained by chit-chat categories (leftover
    words <= 1). Anything with a hotel word, a city, or a real question stays out ("hello what is the
    capital of france" is NOT small talk). Never reads the chat history, so a greeting after a Sharm
    conversation cannot bring Sharm back."""
    raw = (message or "").strip()
    if re.fullmatch(r"(ه{2,}|lol|haha+|[😂🙂😊😁😄\s]+)", raw.lower()):
        return talk_reply({"laugh"}, arabic)
    m = norm(raw).strip(" ؟?!.,،:;")
    if not m or len(m.split()) > 8:
        return None
    sc = detect_scope(raw)
    if STRONG_DOMAIN.search(m) or WEAK_DOMAIN.search(m) or sc["hotels"] or sc["cities"]:
        return None
    cats, rest = set(), m
    for cat, rx in _TALK:
        if rx.search(rest):
            cats.add(cat)
            rest = rx.sub(" ", rest)
    left = [w for w in re.findall(r"\w+", rest) if w not in _TALK_FILLER]
    if not cats or len(left) > 1:
        return None
    return talk_reply(cats, arabic)


MODEL_TALK_TO_CAT = {"greeting": "greeting", "how_are_you": "how", "thanks": "thanks", "bye": "bye",
                     "about_bot": "about", "chitchat": "ack"}

_BRAND_WORDS = {"rixos", "ريكسوس", "sheikh", "الشيخ", "premium", "بريميوم", "suites", "villas", "سويتس", "فيلاز", "club", "كلوب"}


def _alias_words(kind: str, value: str) -> set:
    ws: set = set()
    if kind == "hotel":
        ws |= {norm(a) for a, n in HOTEL_ALIASES if n == value and " " not in a}
        for txt in (value, HOTEL_AR.get(value, "")):
            ws |= {w for w in re.findall(r"[a-z\u0600-\u06ff]{4,}", norm(txt)) if w not in _BRAND_WORDS}
    else:
        ws |= {a for a, cs in CITY_ALIASES if value in cs and " " not in a}
        for txt in (value, CITY_AR.get(value, "")):
            ws |= {w for w in re.findall(r"[a-z\u0600-\u06ff]{4,}", norm(txt)) if w not in _BRAND_WORDS}
    return ws


def _model_scope_plausible(m: str, kind: str, value: str) -> bool:
    """The model may repair a badly spelled name, but it must still look like something the guest wrote."""
    words = re.findall(r"[a-z\u0600-\u06ff]{3,}", m)
    for a in _alias_words(kind, value):
        for w in words:
            if fuzzy_word_hit(w, a, max(2, int(0.6 * len(a)))):
                return True
    return False


def adopt_model_scope(message: str, u: dict | None, arabic: bool) -> str:
    """If the code found no hotel/city in the message but the model read one (a hard typo),
    append its canonical name so every later layer works on the repaired question.
    Never for overview questions or follow-ups, and only when it looks like what was typed."""
    if not u:
        return message
    m = norm(message)
    sc = detect_scope(message)
    if sc["hotels"] or sc["cities"] or OVERVIEW_Q.search(m) or GLOBAL_CUE.search(m) or u.get("follow_up"):
        return message
    hotel, city = u.get("hotel"), u.get("city")
    if hotel in HOTEL_AR and _model_scope_plausible(m, "hotel", hotel):
        return f"{message} {HOTEL_AR[hotel] if arabic else hotel}"
    if city in CITY_AR and _model_scope_plausible(m, "city", city):
        return f"{message} {CITY_AR[city] if arabic else city}"
    return message


# ------------------------------------------- 5b) exact room / price answers
# Rooms and prices come straight from the database (no model, no guessing).
SEA_VIEWS = {"Sea View", "Panoramic Sea View", "Beachfront", "Beach Side View"}
GARDEN_VIEWS = {"Garden View", "Park View"}
POOL_VIEWS = {"Pool View", "Lagoon View"}
VIEW_SHORT_AR = {
    "Sea View": "بحرية", "Panoramic Sea View": "بحرية بانورامية", "Beach Side View": "جنب الشاطئ",
    "Beachfront": "على البحر مباشرة", "Garden View": "حديقة", "Park View": "حديقة",
    "Pool View": "مسبح", "Lagoon View": "لاجون", "Resort View": "منتجع",
}

PURE_PRICE = re.compile(r"سعر|اسعار|بكام|بكم|تكلف|كام جنيه|كام في الليله|تعمل\s*كم|تعمل\s*كام|بتعمل\s*كام|بتعمل\s*كم|عامل\s*كام|عامل\s*كم|price|prices|cost|how much|tariff")
BOOKING_WORDS = re.compile(
    r"احجز|حجز|book|reserve|reservation|availab|متاح|"
    r"(?<![\u0600-\u06ff])(?:ال)?(?:عرض|عروض|خصم)(?![\u0600-\u06ff])|offer|promo|discount|"
    r"ليله|ليالي|nights?\b|\d+ يوم|يوم \d|تاريخ|\bdate\b|check.?in|check.?out|من \d|الي \d")
ROOM_WORDS = re.compile(r"غرف|اوض|جناح|سويت|room|suite|villa|فيلا|اطلاله|view|سرير|bed|بسرير")
OTHER_TOPIC = re.compile(r"نظاف|نضاف|clean|خدمات|service|facilit|amenit|مطعم|مطاعم|restaurant|سياس|polic|فروع|branches")


def _view_filter(m: str):
    if re.search(r"بحر|\bsea\b|ocean|seaview|beachfront|شاطي", m):
        return SEA_VIEWS, "sea"
    if re.search(r"حديقه|جنينه|جنين|جاردن|بستان|garden|\bpark\b", m):
        return GARDEN_VIEWS, "garden"
    if re.search(r"(مسبح|pool|لاجون|lagoon).*(اطلاله|view|مطل)|(اطلاله|view|مطل).*(مسبح|pool|لاجون|lagoon)", m):
        return POOL_VIEWS, "pool"
    return None, None


def _bed_filter(m: str):
    if re.search(r"سريرين|توين|twin|two beds|separate beds", m):
        return "twin"
    if re.search(r"سرير واحد|بسرير واحد|سرير كبير|كينج|كنج|\bking\b|single bed|one bed|1 bed|double bed|دبل", m):
        return "king"
    return None


def _balcony_filter(m: str) -> bool:
    return bool(re.search(r"بلكونه|بالكونه|بلكون|balcony|تراس|terrace", m))


def _bed_text(bed: str, arabic: bool) -> str:
    b = (bed or "").strip()
    low = b.lower()
    if not arabic:
        return b
    if low == "1 king bed":
        return "سرير كينج واحد"
    if low == "2 twin beds":
        return "سريرين منفصلين"
    if "twin" in low and "king" in low:
        return "سرير كينج + سريرين منفصلين (غرف نوم متعددة)"
    return b


def _room_matches_bed(r, bed: str) -> bool:
    low = (r.bed_type or "").lower()
    if bed == "twin":
        return "twin" in low
    return low.strip() == "1 king bed"


def structured_room_reply(message: str, history: list[dict] | None, require_constraint: bool = False) -> str | None:
    from app.database.session import SessionLocal  # local import: keeps import-time light

    m = norm(message)
    arabic = is_arabic(message)
    price_q = bool(PURE_PRICE.search(m))
    if BOOKING_WORDS.search(m) or OTHER_TOPIC.search(m):
        return None
    view_set, view_key = _view_filter(m)
    bed = _bed_filter(m)
    balcony = _balcony_filter(m)
    room_q = bool(ROOM_WORDS.search(m))
    if require_constraint and not (view_set or bed or balcony):
        return None
    if not (price_q or ((view_set or bed or balcony) and room_q)):
        return None

    # A short follow-up ("بكم", "how much") keeps the hotel, view and bed of the last messages.
    prev_customer = [x.get("content") or "" for x in (history or []) if x.get("sender_type") == "CUSTOMER"][-3:]
    if price_q and not (view_set or bed) and len(m.split()) <= 5 and history_allowed(message):
        for old in reversed(prev_customer):
            om = norm(old)
            v, k = _view_filter(om)
            b = _bed_filter(om)
            if v or b:
                view_set, view_key = v, k
                bed = bed or b
                break
    scope = _scope_from_history(message, history)

    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        if scope.get("hotels"):
            hotels = [h for h in hotels if h.name in scope["hotels"]]
        elif scope.get("cities"):
            hotels = [h for h in hotels if h.city and h.city.name_en in scope["cities"]]
        else:
            if price_q and not (view_set or bed or balcony):
                names = "\n".join(f"- {HOTEL_AR.get(h.name, h.name) if arabic else h.name}" for h in hotels)
                return (("تحبي تعرفي الأسعار في أنهي فرع؟\n" + names) if arabic
                        else ("Which hotel would you like prices for?\n" + names))
        blocks, total = [], 0
        wide = not (scope["hotels"] or scope["cities"])
        for h in hotels:
            rooms = [r for r in h.room_types if r.is_active]
            named = [r for r in rooms if norm(r.name) in m or (r.name_ar and norm(r.name_ar) in m)]
            if named:
                rooms = named
            if view_set:
                rooms = [r for r in rooms if (r.view_type or "") in view_set]
            if bed:
                rooms = [r for r in rooms if _room_matches_bed(r, bed)]
            if balcony:
                rooms = [r for r in rooms if getattr(r, "has_balcony", False)]
            if not rooms:
                continue
            rooms.sort(key=lambda r: (0 if (bed == "twin" and (r.bed_type or "").lower().strip() == "2 twin beds") else 1,
                                     r.base_price is None, r.base_price or 0))
            hidden = 0
            if wide and len(rooms) > 3:  # all hotels are shown; a long list per hotel is cut, and SAID so
                hidden = len(rooms) - 3
                rooms = rooms[:3]
            title = HOTEL_AR.get(h.name, h.name) if arabic else h.name
            lines = [title]
            for i, r in enumerate(rooms[:8], 1):
                name = r.name  # official English room name (machine-translated Arabic names read badly)
                view = r.view_type or ""
                bal_ar = "أيوه" if getattr(r, "has_balcony", False) else "لأ"
                if arabic:
                    price = f"{r.base_price:,.0f} جنيه في الليلة" if r.base_price else "السعر غير متاح"
                    lines.append(f"{i}) {name}\n   السرير: {_bed_text(r.bed_type, True)}\n   الإطلالة: {VIEW_SHORT_AR.get(view, view)}\n   بلكونة: {bal_ar}\n   السعر: {price}")
                else:
                    price = f"{r.base_price:,.0f} EGP per night" if r.base_price else "price not available"
                    lines.append(f"{i}) {name}\n   Bed: {_bed_text(r.bed_type, False)}\n   View: {view}\n   Balcony: {'yes' if getattr(r, 'has_balcony', False) else 'no'}\n   Price: {price}")
            more = hidden + max(len(rooms) - 8, 0)
            if more:
                lines.append(f"و {more} غرف تانية مناسبة في الفرع ده." if arabic else f"And {more} more matching rooms at this hotel.")
            blocks.append("\n".join(lines))
            total += len(rooms)
        if not blocks:
            return ("مفيش غرف مسجلة بالمواصفات دي. تحبي أجربلك من غير البلكونة أو بإطلالة تانية؟" if arabic
                    else "I could not find rooms with those details. Want me to try without the balcony, or with another view?")
        if arabic:
            head = "دي الغرف المناسبة:" if (view_set or bed or balcony) else "دي الغرف وأسعارها:"
            foot = "الأسعار تقريبية للتجربة (مش رسمية) وممكن تتغير حسب الموسم والعروض."
            if len(blocks) > 1:
                foot += "\nقوليلي أي فرع يهمك وأفصّل أكتر."
        else:
            head = "These rooms match:" if (view_set or bed or balcony) else "Rooms and prices:"
            foot = ""
            if len(blocks) > 1:
                foot += "\nTell me which hotel you prefer and I will give more detail."
        return head + "\n\n" + "\n\n".join(blocks) + "\n\n" + foot
    finally:
        db.close()


# ------------------------------------- 5c) exact "room types" list answers
ROOM_LIST_Q = re.compile(
    r"(انواع|نوع|اشكال|تصنيف|فئات|فئه).*(غرف|اوض|جناح|اجنحه|سويت|فيل|بنجل)|"
    r"(غرف|اوض).*(انواع|نوع|اشكال)|"
    r"room types?|types? of (the )?(rooms?|accommodations?|suites?)|kinds? of rooms?|"
    r"what rooms|which rooms|list (of )?(the |all )?(rooms|suites)|rooms (do )?you have|rooms (are )?available|"
    r"(ايه|اي|ايش|ايه هي|اي هي) (هي )?(ال)?(غرف|اوض|اجنحه)|(الغرف|الاوض) (الي|اللي) (عندكم|موجوده|متاحه)|عندكم (غرف|اوض) ايه|"
    r"show (me )?(all )?(the )?rooms|all rooms|"
    r"كام\s*(غرفه|غرف|اوضه|اوض|نوع|انواع)|how many (rooms|room types|types)")
ACCOM_ORDER = ["ROOM", "SUITE", "VILLA", "BUNGALOW", "OTHER"]
ACCOM_TITLE_AR = {"ROOM": "غرف", "SUITE": "أجنحة", "VILLA": "فيلات", "BUNGALOW": "بنجلوهات", "OTHER": "أنواع تانية"}
ACCOM_TITLE_EN = {"ROOM": "Rooms", "SUITE": "Suites", "VILLA": "Villas", "BUNGALOW": "Bungalows", "OTHER": "Other"}


def _accom_kind(r) -> str:
    low = (r.name or "").lower()
    if "bungalow" in low:
        return "BUNGALOW"
    if "villa" in low:
        return "VILLA"
    if "suite" in low:
        return "SUITE"
    t = (r.accommodation_type or "ROOM").upper()
    return t if t in ACCOM_ORDER else ("ROOM" if t == "ROOM" else "OTHER")


def _short_bed_ar(bed: str) -> str:
    low = (bed or "").lower()
    if low.strip() == "1 king bed":
        return "سرير كينج"
    if low.strip() == "2 twin beds":
        return "سريرين"
    return "غرف نوم متعددة"


def _short_bed_en(bed: str) -> str:
    low = (bed or "").lower()
    if low.strip() == "1 king bed":
        return "king bed"
    if low.strip() == "2 twin beds":
        return "twin beds"
    return "multiple bedrooms"


def _group_rooms(rooms) -> dict:
    groups: dict[str, list] = {}
    for r in sorted(rooms, key=lambda x: x.id or 0):
        groups.setdefault(_accom_kind(r), []).append(r)
    return groups


def room_types_reply_from_hotels(hotels, scope: dict, arabic: bool) -> str:
    """Pure function: builds the answer from hotel objects (easy to test)."""
    hotels = list(hotels)
    if scope.get("hotels"):
        hotels = [h for h in hotels if h.name in scope["hotels"]]
    elif scope.get("cities"):
        hotels = [h for h in hotels if h.city and h.city.name_en in scope["cities"]]
    else:
        names = "\n".join(f"- {HOTEL_AR.get(h.name, h.name) if arabic else h.name}" for h in hotels)
        return (("تحب تعرف أنواع الغرف في أنهي فرع؟\n" + names) if arabic
                else ("Which hotel would you like the room types for?\n" + names))
    hotels = [h for h in hotels if any(r.is_active for r in h.room_types)]
    if not hotels:
        return ("مفيش أنواع غرف مسجلة للفرع ده." if arabic else "I could not find room types for this hotel.")

    if len(hotels) > 1:  # several hotels in the city: short summary, ask which one
        lines = ["في أكتر من فرع. عدد أنواع الغرف في كل فرع:" if arabic
                 else "There is more than one hotel. Number of room types in each:"]
        for h in hotels:
            n = len([r for r in h.room_types if r.is_active])
            title = HOTEL_AR.get(h.name, h.name) if arabic else h.name
            lines.append(f"- {title}: {n} نوع" if arabic else f"- {title}: {n} types")
        lines.append("قولي أي فرع وأعرض لك كل الأنواع." if arabic else "Tell me which hotel and I will list all the types.")
        return "\n".join(lines)

    h = hotels[0]
    rooms = [r for r in h.room_types if r.is_active]
    groups = _group_rooms(rooms)
    title = HOTEL_AR.get(h.name, h.name) if arabic else h.name
    out = [(f"{title} فيه {len(rooms)} نوع غرف:" if arabic else f"{title} has {len(rooms)} room types:")]
    for kind in ACCOM_ORDER:
        items = groups.get(kind)
        if not items:
            continue
        out.append("")
        out.append((ACCOM_TITLE_AR[kind] if arabic else ACCOM_TITLE_EN[kind]) + f" ({len(items)}):")
        for r in items:
            view = r.view_type or ""
            if arabic:
                out.append(f"- {r.name}: {_short_bed_ar(r.bed_type)}، إطلالة {VIEW_SHORT_AR.get(view, view)}")
            else:
                out.append(f"- {r.name}: {_short_bed_en(r.bed_type)}, {view.lower()}")
    out.append("")
    out.append("تحب أفصّل لك نوع معين أو أقولك الأسعار؟" if arabic
               else "Would you like details or prices for any of these?")
    return "\n".join(out)


def _prev_customer_text(history) -> str:
    for item in reversed(history or []):
        if item.get("sender_type") == "CUSTOMER":
            return item.get("content") or ""
    return ""


REFER = re.compile(r"مميزات|ميزات|تفاصيل|مواصفات|features|details|amenities|فيها ايه|ايه فيها|"
                    r"سعرها|سعره|بكام|مساحتها|بتتسع|صور|نفس|اللي كنا|اللي قلت|عنها|عنه|عنهم|بتاعه|بتاعها|"
                    r"how much is it|its price|price of it|what about it|its features|tell me more")


def _room_detail_text(h, r, arabic: bool) -> str:
    view = r.view_type or ""
    ex = ROOM_EXTRA.get((h.name, r.name)) or {}
    am = ex.get("amenities") or []
    rating = ex.get("room_rating")
    if arabic:
        out = [f"{r.name} في {HOTEL_AR.get(h.name, h.name)}:"]
        out.append(f"- السرير: {_bed_text(r.bed_type, True)}")
        out.append(f"- الإطلالة: {VIEW_SHORT_AR.get(view, view)}")
        if r.room_size_sqm:
            out.append(f"- المساحة: {float(r.room_size_sqm):g} متر")
        out.append(f"- بتتسع لـ {r.max_adults or 0} كبار و{r.max_children or 0} أطفال")
        out.append(f"- بلكونة: {'أيوه' if getattr(r, 'has_balcony', False) else 'لأ'}")
        if am:
            out.append("- المميزات: " + "، ".join(_amen_names(am[:8], True)))
        if rating:
            out.append(f"- تقييم الغرفة: {rating}/10")
        if r.base_price:
            out.append(f"- السعر: {r.base_price:,.0f} جنيه في الليلة")
        out.append("")
        return "\n".join(out)
    out = [f"{r.name} at {h.name}:"]
    out.append(f"- Bed: {_bed_text(r.bed_type, False)}")
    out.append(f"- View: {view}")
    if r.room_size_sqm:
        out.append(f"- Size: {float(r.room_size_sqm):g} sqm")
    out.append(f"- Sleeps {r.max_adults or 0} adults and {r.max_children or 0} children")
    out.append(f"- Balcony: {'yes' if getattr(r, 'has_balcony', False) else 'no'}")
    if am:
        out.append("- Features: " + ", ".join(_amen_names(am[:8], False)))
    if rating:
        out.append(f"- Room rating: {rating}/10")
    if r.base_price:
        out.append(f"- Price: {r.base_price:,.0f} EGP per night")
    out.append("")
    return "\n".join(out)


def resolve_reference_reply(message: str, history) -> str | None:
    """'ايه مميزاتها' / 'ايه مميزاتهم' -> the room(s) or hotel(s) of the last answer.

    A plural follow-up covers EVERY item the last answer listed (no fixed [:3])."""
    from app.database.session import SessionLocal

    m = norm(message)
    if len(m.split()) > 8 or not REFER.search(m):
        return None
    _own = detect_scope(message)
    if _own["hotels"] or _own["cities"]:
        return None  # "تفاصيل فرع شرم" names its own branch: it is not a reference to the last answer
    said = [norm(x.get("content") or "") for x in (history or []) if x.get("sender_type") != "CUSTOMER"]
    said = [t for t in reversed(said) if t][:3]
    if not said:
        return None
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        plural = bool(REF_PLURAL.search(m))
        arabic = is_arabic(message)
        for text in said:
            hits = []
            for h in hotels:
                for r in h.room_types:
                    if not r.is_active:
                        continue
                    nm = norm(r.name)
                    pos = text.find(nm)
                    if pos < 0:
                        continue
                    near_h, near_p = h, -1
                    for hh in hotels:
                        if not any(x.name == r.name and x.is_active for x in hh.room_types):
                            continue
                        for hn in (hh.name, HOTEL_AR.get(hh.name, hh.name)):
                            hp = text.rfind(norm(hn), 0, pos)
                            if hp > near_p:
                                near_p, near_h = hp, hh
                    hits.append((pos, -len(nm), r, near_h, nm))
            # "Superior Room" inside "Premium Superior Room" is the same mention, not a second room
            hits = [x for x in hits if not any(
                y[4] != x[4] and x[4] in y[4] and y[0] <= x[0] and y[0] + len(y[4]) >= x[0] + len(x[4]) for y in hits)]
            hits.sort(key=lambda x: (x[0], x[1]))
            seen, picked = set(), []
            for _, _, r, h, _ in hits:
                if (h.name, r.name) in seen:
                    continue
                seen.add((h.name, r.name))
                picked.append((r, h))
            if picked:
                if plural and len(picked) > 1:
                    return "\n\n".join(_room_detail_text(h, r, arabic) for r, h in picked)
                r0, h0 = picked[0]
                return _room_detail_text(h0, r0, arabic)
            named = [h for h in hotels if h.name in _hotels_in_message(text)]
            if len(named) > 1 and plural:
                return _branch_detail_from(named, arabic)
            if named:
                h0 = named[0]
                rooms = [r for r in h0.room_types if r.is_active]
                return room_types_reply_from_hotels([h0], {"hotels": {h0.name}, "cities": None}, arabic) if rooms else None
        return None
    finally:
        db.close()


def _strip_scope(text: str) -> str:
    """Remove hotel and city names (exact OR misspelled) from a normalized sentence, so only its intent is left."""
    t = text or ""
    pairs = sorted(list(HOTEL_ALIASES) + list(CITY_ALIASES), key=lambda x: -len(x[0]))
    for alias, _ in pairs:
        t = re.sub(r"(?<![" + _LETTER + r"])(?:في|ف|ب|و|ال|وال|بال|فال|كال|لل|ل)?\s*" + re.escape(alias), " ", t)
    words = [w for w in t.split() if not any(_word_hits(w))]
    return re.sub(r"\s+", " ", " ".join(words)).strip()


def _deterministic_answer(message: str, history) -> str | None:
    for fn in (structured_cheapest_reply, best_clarify_reply, structured_compare_best_reply,
               structured_services_clean_reply, structured_room_reply, structured_room_types_reply):
        try:
            r = fn(message, history)
        except Exception:
            logger.exception("deterministic_handler_failed %s", getattr(fn, "__name__", "?"))
            r = None
        if r:
            return r
    return None


def followup_scope_reply(message: str, history) -> str | None:
    """A short reply that only changes the branch ("طب في العلمين") keeps the previous question."""
    m = norm(message)
    if len(m.split()) > 7:
        return None
    if re.search(r"مميزات|تفاصيل|مواصفات|features|details|amenities", m):
        return None
    if OVERVIEW_Q.search(m):
        return None
    scope = detect_scope(message)
    if not (scope.get("hotels") or scope.get("cities")):
        return None
    prev = _prev_customer_text(history)
    if not prev:
        return None
    base = _strip_scope(norm(prev))
    merged = (base + " " + m).strip()
    if norm(merged) == m:
        return None
    return _deterministic_answer(merged, history)


DETAILS_Q = re.compile(r"تفاصيل|details|tell me about|عرفني عن|قولي عن|قوليلي عن|احكيلي عن|معلومات عن|info about|information about")


def explicit_details_reply(message: str, history) -> str | None:
    """"قولي تفاصيل فرع شرم" / "tell me about Hurghada": the guest asked for details AND named the place.
    A stray word like "غالي" in the same sentence does not turn it into a price question."""
    m = norm(message)
    if not DETAILS_Q.search(m):
        return None
    if (ROOM_ONLY.search(m) or PURE_PRICE.search(m) or BOOKING_WORDS.search(m) or COMPARE_Q.search(m)
            or BEST_Q.search(m) or CLEAN_Q.search(m) or SERVICES_Q.search(m) or CHEAP_Q.search(m)):
        return None
    return branch_detail_reply(message, history)


BARE_PRICE_Q = re.compile(r"^(?:و|طب|طيب)?\s*(?:بكام|بكم|كام|السعر|سعره|سعرها|سعر|الاسعار|اسعار|"
                           r"price|cost|how much)\b")


def _first_room_in_text(text: str, hotels):
    """First room name mentioned in an answer, with the hotel its name points at."""
    best = None
    for h in hotels:
        hpos = -1
        for hn in (h.name, HOTEL_AR.get(h.name, h.name)):
            p = text.find(norm(hn))
            if p >= 0 and (hpos < 0 or p < hpos):
                hpos = p
        for r in h.room_types:
            if not r.is_active:
                continue
            nm = norm(r.name)
            pos = text.find(nm)
            if pos < 0:
                continue
            dist = abs(hpos - pos) if hpos >= 0 else 10 ** 6
            cand = (pos, dist, -len(nm), r, h)
            if best is None or cand[:3] < best[:3]:
                best = cand
    return (best[3], best[4]) if best else (None, None)


def bare_price_followup_reply(message: str, history) -> str | None:
    """A bare "بكم" / "وبكام الليلة" / "how much" keeps the thread."""
    m = norm(message).strip(" ?؟.!،")
    toks = m.split()
    if not toks or len(toks) > 4 or not BARE_PRICE_Q.match(m):
        return None
    if ROOM_ONLY.search(m) or BRANCH_WORDS.search(m) or OTHER_TOPIC.search(m):
        return None
    if re.search(r"احجز|حجز|book|reserve|availab|متاح|عرض|عروض|خصم|offer|promo|discount", m):
        return None
    scope_now = detect_scope(message)
    if scope_now.get("hotels") or scope_now.get("cities"):
        return None
    arabic = is_arabic(message)
    said = [norm(x.get("content") or "") for x in (history or []) if x.get("sender_type") != "CUSTOMER"]
    said = [t for t in reversed(said) if t][:2]
    prev = _prev_customer_text(history)

    if said:
        from app.database.session import SessionLocal

        db = SessionLocal()
        try:
            hotels = db.execute(
                select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
            ).scalars().all()
            for text in said:
                r, h = _first_room_in_text(text, hotels)
                if r is not None and r.base_price:
                    name_ar = HOTEL_AR.get(h.name, h.name)
                    if arabic:
                        return (f"{r.name} في {name_ar}: {r.base_price:,.0f} جنيه في الليلة\n\n"
                                "الأسعار تقريبية للتجربة (مش رسمية).")
                    return (f"{r.name} at {h.name}: {r.base_price:,.0f} EGP per night\n\n"
                            "")
        finally:
            db.close()

    if prev:
        pscope = detect_scope(prev)
        if pscope.get("hotels") or pscope.get("cities"):
            ans = _deterministic_answer((norm(prev).strip() + " " + m).strip(), history)
            if ans:
                return ans
    return None


# ------------------- branch overview: "فروعكم فين" / "كام فرع" / "where are your hotels" (never uses the history)
BRANCH_COUNT_Q = re.compile(r"(كام|عدد|how many)\s*(فرع|فروع|فندق|فنادق|branch|branches|hotel|hotels)|"
                             r"(فرع|فروع|فنادق|branches|hotels).*(كام|عدد|how many)|"
                             r"اسماء (الفنادق|الفروع)|قائمه (الفنادق|الفروع)|list of (hotels|branches)|hotel names")


def _count_ar(n: int, kind: str) -> str:
    one, two, many = {"فرع": ("فرع واحد", "فرعين", "فروع"), "مدينة": ("مدينة واحدة", "مدينتين", "مدن")}[kind]
    return one if n == 1 else (two if n == 2 else f"{n} {many}")


def branches_text(hotels, arabic: bool, scope: dict | None = None) -> str:
    """Every branch (of the named city/hotel, else ALL) grouped by city. Always from the database."""
    hotels = list(hotels)
    scope = scope or {}
    sel = _select_hotels(hotels, scope) if (scope.get("hotels") or scope.get("cities")) else hotels
    if not sel:
        sel = hotels
    groups: dict = {}
    for h in sel:
        c_en = h.city.name_en if h.city else ""
        c_ar = CITY_AR.get(c_en) or (h.city.name if h.city else "")
        groups.setdefault((c_en, c_ar), []).append(h)
    n, k = len(sel), len(groups)
    if arabic:
        head = f"عندنا {_count_ar(n, 'فرع')} في {_count_ar(k, 'مدينة')}:"
    else:
        head = f"We have {n} hotel{'s' if n != 1 else ''} in {k} cit{'ies' if k != 1 else 'y'}:"
    out = [head]
    for (c_en, c_ar), hs in groups.items():
        out.append("")
        out.append((c_ar or c_en) + ":" if arabic else (c_en or c_ar) + ":")
        out.extend("- " + (HOTEL_AR.get(h.name, h.name) if arabic else h.name) for h in hs)
    out.append("")
    return "\n".join(out)


def structured_branch_count_reply(message: str, history: list[dict] | None) -> str | None:
    from app.database.session import SessionLocal

    m = norm(message)
    if not (OVERVIEW_Q.search(m) or BRANCH_COUNT_Q.search(m)) or ROOM_ONLY.search(m):
        return None
    if (PURE_PRICE.search(m) or BOOKING_WORDS.search(m) or BEST_Q.search(m) or COMPARE_Q.search(m)
            or CHEAP_Q.search(m) or PRICEY_Q.search(m) or CLEAN_Q.search(m)):
        return None
    arabic = is_arabic(message)
    scope = detect_scope(message)  # only a city/hotel typed in THIS message narrows it; the history never does
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        if not hotels:
            return None
        return branches_text(hotels, arabic, scope)
    finally:
        db.close()


def structured_room_types_reply(message: str, history: list[dict] | None) -> str | None:
    from app.database.session import SessionLocal

    m = norm(message)
    if not ROOM_LIST_Q.search(m):
        return None
    if PURE_PRICE.search(m) or BOOKING_WORDS.search(m) or OTHER_TOPIC.search(m):
        return None
    view_set, _ = _view_filter(m)
    if view_set or _bed_filter(m):
        return None  # filtered questions use the filtered room/price answer
    scope = _scope_from_history(message, history)
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        return room_types_reply_from_hotels(hotels, scope, is_arabic(message))
    finally:
        db.close()


# ------------------------- 5d) exact branch comparison / best branch answers
COMPARE_Q = re.compile(r"الفرق|فرق|فروقات|قارن|مقارن|يختلف|اختلاف|compare|comparison|difference|differ|\bvs\b|versus")
BEST_Q = re.compile(r"احسن|افضل|انسب|انظف|ارشح|رشحلي|ترشح|best|top\b|recommend|cleanest|nicest|better")
BRANCH_WORDS = re.compile(r"فرع|فروع|فندق|فنادق|منتجع|ريزورت|مكان|hotel|hotels|branch|branches|resort|property|properties|place")
BRANCH_PLURAL = re.compile(r"فروع|الفروع|فنادق|branches|hotels|بينهم|between them|each other")
ROOM_ONLY_Q = re.compile(r"غرف|غرفه|اوض|جناح|سويت|room|suite|villa|فيلا|سرير|bed")
CLEAN_Q = re.compile(r"نظاف|نضاف|انظف|clean|hygien")

SERVICE_SHORT_AR = {
    "SWIMMING_POOL": "مسابح", "KIDS_POOL": "مسبح أطفال", "PRIVATE_BEACH": "شاطئ", "BEACH_CLUB": "بيتش كلوب",
    "SPA": "سبا", "GYM": "جيم", "KIDS_CLUB": "نادي أطفال", "WATER_SPORTS": "رياضات مائية",
    "AQUA_PARK": "أكوا بارك", "RESTAURANT": "مطاعم", "WIFI_HOTEL": "واي فاي", "AIRPORT_TRANSFER": "توصيل مطار",
}
SERVICE_SHORT_EN = {
    "SWIMMING_POOL": "pools", "KIDS_POOL": "kids pool", "PRIVATE_BEACH": "beach", "BEACH_CLUB": "beach club",
    "SPA": "spa", "GYM": "gym", "KIDS_CLUB": "kids club", "WATER_SPORTS": "water sports",
    "AQUA_PARK": "aqua park", "RESTAURANT": "restaurants", "WIFI_HOTEL": "wifi", "AIRPORT_TRANSFER": "airport transfer",
}
SAMPLE_NOTE_AR = ""
SAMPLE_NOTE_EN = ""


def _hotel_metrics(h) -> dict:
    rooms = [r for r in h.room_types if r.is_active]
    clean = None
    for pol in h.policies:
        if pol.is_active and pol.policy_type == "CLEANLINESS":
            sc = (pol.conditions or {}).get("cleanliness_score")
            if sc is not None:
                clean = float(sc)
    areas = [float(r.room_size_sqm) for r in rooms if r.room_size_sqm]
    prices = [float(r.base_price) for r in rooms if r.base_price]
    views: dict[str, int] = {}
    for r in rooms:
        v = r.view_type or "Resort View"
        views[v] = views.get(v, 0) + 1
    sea = sum(1 for r in rooms if (r.view_type or "") in SEA_VIEWS)
    garden = sum(1 for r in rooms if (r.view_type or "") in GARDEN_VIEWS)
    pool = sum(1 for r in rooms if (r.view_type or "") in POOL_VIEWS)
    codes = [l.facility.code for l in h.facility_links if l.is_available and l.facility]
    stars = h.profile.star_rating if h.profile else None
    return {
        "hotel": h, "name": h.name, "city_en": h.city.name_en if h.city else "", "city_ar": h.city.name if h.city else "",
        "clean": clean, "rooms": len(rooms), "area_min": min(areas) if areas else None,
        "area_max": max(areas) if areas else None, "price_min": min(prices) if prices else None,
        "price_max": max(prices) if prices else None, "sea": sea, "garden": garden, "pool": pool,
        "services": codes, "n_services": len(set(codes)), "stars": stars,
    }


def _ar_name(h) -> str:
    return HOTEL_AR.get(h.name, h.name)


def _metric_lines(x: dict, arabic: bool, with_services: bool) -> list[str]:
    out = []
    if arabic:
        out.append(f"النظافة: {x['clean']:g} من 10" if x["clean"] is not None else "النظافة: مش مسجلة")
        a = (f"، المساحة من {x['area_min']:g} لـ {x['area_max']:g} م²" if x["area_min"] else "")
        out.append(f"الغرف: {x['rooms']} نوع{a}")
        views = []
        if x["sea"]:
            views.append(f"بحر ({x['sea']})")
        if x["garden"]:
            views.append(f"حديقة ({x['garden']})")
        if x["pool"]:
            views.append(f"مسبح ({x['pool']})")
        out.append("الإطلالات: " + ("، ".join(views) if views else "مش مسجلة"))
        if x["price_min"]:
            out.append(f"الأسعار: من {x['price_min']:,.0f} لـ {x['price_max']:,.0f} جنيه في الليلة")
        out.append(f"عدد الخدمات: {x['n_services']}")
        if with_services:
            names = [SERVICE_SHORT_AR[c] for c in dict.fromkeys(x["services"]) if c in SERVICE_SHORT_AR]
            if names:
                out.append("أهم الخدمات: " + "، ".join(names[:8]))
    else:
        out.append(f"Cleanliness: {x['clean']:g} out of 10" if x["clean"] is not None else "Cleanliness: not recorded")
        a = (f", size {x['area_min']:g} to {x['area_max']:g} sqm" if x["area_min"] else "")
        out.append(f"Rooms: {x['rooms']} types{a}")
        views = []
        if x["sea"]:
            views.append(f"sea ({x['sea']})")
        if x["garden"]:
            views.append(f"garden ({x['garden']})")
        if x["pool"]:
            views.append(f"pool ({x['pool']})")
        out.append("Views: " + (", ".join(views) if views else "not recorded"))
        if x["price_min"]:
            out.append(f"Prices: {x['price_min']:,.0f} to {x['price_max']:,.0f} EGP per night")
        out.append(f"Number of services: {x['n_services']}")
        if with_services:
            names = [SERVICE_SHORT_EN[c] for c in dict.fromkeys(x["services"]) if c in SERVICE_SHORT_EN]
            if names:
                out.append("Main services: " + ", ".join(names[:8]))
    return out


def _select_hotels(hotels, scope: dict):
    hotels = list(hotels)
    if "extra_hotels" in scope:
        extra = scope["extra_hotels"] or set()
        return [h for h in hotels if (h.city and h.city.name_en in (scope.get("cities") or set())) or h.name in extra]
    if scope.get("hotels"):
        return [h for h in hotels if h.name in scope["hotels"]]
    if scope.get("cities"):
        extra = scope.get("extra_hotels") or set()
        return [h for h in hotels if (h.city and h.city.name_en in scope["cities"]) or h.name in extra]
    return hotels


def branch_comparison_from_hotels(hotels, scope: dict, arabic: bool) -> str:
    sel = _select_hotels(hotels, scope)
    if len(sel) < 2:
        sel = list(hotels)  # one hotel (or none) named: compare all branches
    ms = [_hotel_metrics(h) for h in sel]
    few = len(ms) <= 3
    out = [("الفرق بين الفروع حسب البيانات المسجلة:" if arabic else "Branch comparison from the recorded data:")]
    for x in ms:
        out.append("")
        city = x["city_ar"] if arabic else x["city_en"]
        out.append(f"{_ar_name(x['hotel']) if arabic else x['name']} ({city})")
        out.extend("- " + l for l in _metric_lines(x, arabic, few))
    out.append("")
    out.append("تحب أقارن لك فرعين بالتحديد أو أقولك الأحسن؟" if arabic
               else "Want me to compare two specific branches or tell you the best one?")
    return "\n".join(out)


def _branch_detail_from(sel, arabic: bool) -> str:
    ms = [_hotel_metrics(h) for h in sel]
    out = []
    for x in ms:
        city = x["city_ar"] if arabic else x["city_en"]
        out.append(f"{_ar_name(x['hotel']) if arabic else x['name']} ({city})")
        out.extend("- " + l for l in _metric_lines(x, arabic, len(ms) <= 3))
    return "\n".join(out).strip()


def branch_detail_reply(message: str, history) -> str | None:
    """"ايه اللي عندكم في الغردقة" / "قوليلي عن مجاويش": details of the named branch or city."""
    from app.database.session import SessionLocal

    scope = detect_scope(message)
    if not (scope.get("hotels") or scope.get("cities")):
        return None
    arabic = is_arabic(message)
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        sel = _select_hotels(hotels, scope)
        if not sel:
            return None
        return _branch_detail_from(sel, arabic)
    finally:
        db.close()


def best_branch_from_hotels(hotels, scope: dict, arabic: bool, cleanliness_only: bool = False) -> str:
    sel = _select_hotels(hotels, scope)
    if not sel:
        sel = list(hotels)
    ms = [_hotel_metrics(h) for h in sel]
    if cleanliness_only:  # a hotel with no recorded score is not ranked as if it had 0
        ms = [x for x in ms if x["clean"] is not None] or ms
    max_sv = max((x["n_services"] for x in ms), default=0) or 1
    for x in ms:
        c = (x["clean"] or 0) / 10
        sea = (x["sea"] / x["rooms"]) if x["rooms"] else 0
        sv = x["n_services"] / max_sv
        x["score"] = c if cleanliness_only else (c + sea + sv) / 3
    ms.sort(key=lambda x: (-x["score"], x["name"]))
    top = ms[0]
    nm = (lambda x: _ar_name(x["hotel"]) if arabic else x["name"])
    out = []
    if arabic:
        out.append(("أنظف فرع حسب درجة النظافة المسجلة: " if cleanliness_only else "أحسن فرع حسب النظافة والإطلالات والخدمات: ") + nm(top))
    else:
        out.append(("Cleanest branch by recorded cleanliness score: " if cleanliness_only else "Best branch by cleanliness, views and services: ") + nm(top))
    out.append("")
    for i, x in enumerate(ms, 1):
        if arabic:
            cl = f"{x['clean']:g}/10" if x["clean"] is not None else "مش مسجلة"
            if cleanliness_only:
                out.append(f"{i}) {nm(x)}: النظافة {cl}")
            else:
                out.append(f"{i}) {nm(x)}\n   النظافة {cl}، بحر في {x['sea']} من {x['rooms']} نوع، {x['n_services']} خدمة")
        else:
            cl = f"{x['clean']:g}/10" if x["clean"] is not None else "not recorded"
            if cleanliness_only:
                out.append(f"{i}) {nm(x)}: cleanliness {cl}")
            else:
                out.append(f"{i}) {nm(x)}\n   Cleanliness {cl}, sea view in {x['sea']} of {x['rooms']} types, {x['n_services']} services")
    out.append("")
    if not cleanliness_only:
        out.append("الترتيب بيجمع النظافة ونسبة الغرف ع البحر وعدد الخدمات بوزن متساوي." if arabic
                   else "The ranking weighs cleanliness, share of sea-view rooms and number of services equally.")
    out.append("قوليلي لو أولويتك حاجة معينة (نظافة، بحر، أطفال) وأرتبهم على أساسها." if arabic
               else "Tell me if one thing matters most (cleanliness, sea, kids) and I will rank on that.")
    return "\n".join(out)


def room_comparison_from_rooms(rooms, arabic: bool) -> str:
    out = [("المقارنة بين الغرف دي:" if arabic else "Comparing these rooms:")]
    for r in rooms:
        view = r.view_type or ""
        out.append("")
        out.append(r.name)
        if arabic:
            out.append(f"- السرير: {_bed_text(r.bed_type, True)}")
            out.append(f"- الإطلالة: {VIEW_SHORT_AR.get(view, view)}")
            if r.room_size_sqm:
                out.append(f"- المساحة: {float(r.room_size_sqm):g} م²")
            out.append(f"- السعة: {r.max_adults} كبار، {r.max_children} أطفال")
            if r.base_price:
                out.append(f"- السعر: {r.base_price:,.0f} جنيه في الليلة")
        else:
            out.append(f"- Bed: {_bed_text(r.bed_type, False)}")
            out.append(f"- View: {view}")
            if r.room_size_sqm:
                out.append(f"- Size: {float(r.room_size_sqm):g} sqm")
            out.append(f"- Capacity: {r.max_adults} adults, {r.max_children} children")
            if r.base_price:
                out.append(f"- Price: {r.base_price:,.0f} EGP per night")
    out.append("")
    return "\n".join(out)


def _last_assistant_text(history) -> str:
    for item in reversed(history or []):
        if item.get("sender_type") != "CUSTOMER":
            return item.get("content") or ""
    return ""


def structured_compare_best_reply(message: str, history: list[dict] | None) -> str | None:
    from app.database.session import SessionLocal

    m = norm(message)
    if PURE_PRICE.search(m) or BOOKING_WORDS.search(m):
        return None
    arabic = is_arabic(message)
    is_cmp = bool(COMPARE_Q.search(m))
    is_best = bool(BEST_Q.search(m)) and bool(BRANCH_WORDS.search(m) or CLEAN_Q.search(m))
    if not (is_cmp or is_best):
        return None
    if is_best and not is_cmp and re.search(r"غرف|اوض|room|suite|جناح|سويت", m) and not CLEAN_Q.search(m):
        return None  # "best room" is a different question
    if is_best and not is_cmp and _view_filter(m)[0]:
        return None
    direct = detect_scope(message)
    named = set(direct["hotels"] or set())
    for alias, name in HOTEL_ALIASES:
        if alias in m:
            named.add(name)
    cities_found = _cities_in_message(m)
    if is_cmp and (named or cities_found):
        scope = {"hotels": None, "cities": cities_found, "extra_hotels": named}
    elif is_cmp and BRANCH_PLURAL.search(m):
        scope = direct
    else:
        scope = _scope_from_history(message, history)  # a complete "best hotel" question gets no old scope
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        if is_cmp:
            qh = _select_hotels(hotels, scope) if (named or cities_found) else _select_hotels(hotels, _scope_from_history(message, history))
            asked_by_hotel = []
            for h in qh:
                found = [r for r in h.room_types if r.is_active and (norm(r.name) in m or (r.name_ar and norm(r.name_ar) in m))]
                names = [norm(r.name) for r in found]
                found = [r for r in found if not any(n != norm(r.name) and norm(r.name) in n for n in names)]
                if len(found) >= 2:
                    asked_by_hotel.append((h, found))
            if len(asked_by_hotel) == 1:
                return room_comparison_from_rooms(asked_by_hotel[0][1][:8], arabic)
            if len(asked_by_hotel) > 1:
                lst = "\n".join("- " + (_ar_name(h) if arabic else h.name) for h, _ in asked_by_hotel)
                return (("الغرف دي موجودة في أكتر من فرع. تحبي أقارنهم في أنهي فرع؟\n" + lst) if arabic
                        else ("These rooms exist in more than one hotel. Which hotel should I compare them in?\n" + lst))
            branch_asked = bool(re.search(r"فرع|فروع|فندق|فنادق|hotel|branch", m))
            if not branch_asked:
                # "what is the difference between them" right after a room list: compare those rooms
                last = _last_assistant_text(history)
                lm = norm(last)
                if re.search(r"السرير:|bed:", lm):
                    best_list: list = []
                    for h in _select_hotels(hotels, scope):
                        found = [r for r in h.room_types if r.is_active and norm(r.name) in lm]
                        names = [norm(r.name) for r in found]
                        found = [r for r in found if not any(n != norm(r.name) and norm(r.name) in n for n in names)]
                        if len(found) > len(best_list):
                            best_list = found
                    if 2 <= len(best_list) <= 8:
                        return room_comparison_from_rooms(best_list, arabic)
                elif ROOM_ONLY_Q.search(m):
                    return None  # old exact room-comparison flow
            return branch_comparison_from_hotels(hotels, scope, arabic)
        return best_branch_from_hotels(hotels, scope, arabic, cleanliness_only=bool(CLEAN_Q.search(m)))
    finally:
        db.close()


# ----------------------- 5e) exact services / cleanliness answers (no model)
SERVICES_Q = re.compile(r"خدمات|مرافق|services|facilities|facility|amenit|ايه المتوفر|متوفر عندكم|what do you offer")
FACILITY_ASK = [
    (r"(حمام|مسبح|pool).{0,12}(اطفال|kids|children)|(اطفال|kids|children).{0,12}(حمام|مسبح|pool)", "KIDS_POOL"),
    (r"(?<![\u0600-\u06ff])(?:ال)?سبا(?![\u0600-\u06ff])|\bspa\b", "SPA"), (r"جيم|نادي رياضي|\bgym\b|fitness", "GYM"),
    (r"مسبح|حمام سباحه|\bpools?\b|swimming", "SWIMMING_POOL"), (r"شاطي|\bbeach\b", "PRIVATE_BEACH"),
    (r"نادي اطفال|كيدز|kids club|اطفال", "KIDS_CLUB"), (r"واي فاي|وايفاي|wifi|wi-fi|internet|انترنت", "WIFI_HOTEL"),
    (r"مطار|airport", "AIRPORT_TRANSFER"), (r"جراج|ركن|باركينج|parking", "PARKING"),
    (r"رياضات مائيه|water ?sports|غطس|diving", "WATER_SPORTS"),
]


def _fac_name(code: str, fac, arabic: bool) -> str:
    if arabic:
        return FACILITY_AR.get(code) or getattr(fac, "name", code)
    return getattr(fac, "name", None) or code


def services_reply_from_hotels(hotels, scope: dict, arabic: bool, message: str) -> str:
    m = norm(message)
    sel = _select_hotels(hotels, scope)
    no_scope = not (scope.get("hotels") or scope.get("cities") or scope.get("extra_hotels"))
    asked = [code for pat, code in FACILITY_ASK if re.search(pat, m)]
    if no_scope and not asked:
        names = "\n".join(f"- {_ar_name(h) if arabic else h.name}" for h in hotels)
        return (("تحب تعرف الخدمات في أنهي فرع؟\n" + names) if arabic else ("Which hotel would you like the services for?\n" + names))
    out = []
    if asked:
        code = asked[0]
        label = FACILITY_AR.get(code, code) if arabic else code.replace("_", " ").title()
        have, miss = [], []
        for h in sel:
            ok = any(l.is_available and l.facility and l.facility.code == code for l in h.facility_links)
            (have if ok else miss).append(h)
        nm = (lambda h: _ar_name(h) if arabic else h.name)
        if arabic:
            out.append(f"{label}:")
            if have:
                out.append("متوفر في:")
                out.extend("- " + nm(h) for h in have)
            if miss:
                out.append("مش مسجل في:")
                out.extend("- " + nm(h) for h in miss)
        else:
            out.append(f"{label}:")
            if have:
                out.append("Available at:")
                out.extend("- " + nm(h) for h in have)
            if miss:
                out.append("Not listed at:")
                out.extend("- " + nm(h) for h in miss)
        return "\n".join(out)
    if len(sel) > 3:
        sel_names = "\n".join(f"- {_ar_name(h) if arabic else h.name}" for h in sel)
        return (("في أكتر من فرع. قولي أي فرع تحبي تعرفي خدماته:\n" + sel_names) if arabic
                else ("There are several hotels. Tell me which one you want the services for:\n" + sel_names))
    for h in sel:
        seen, names = set(), []
        for l in h.facility_links:
            if l.is_available and l.facility and l.facility.code not in seen:
                seen.add(l.facility.code)
                names.append(_fac_name(l.facility.code, l.facility, arabic))
        out.append((f"خدمات {_ar_name(h)}:" if arabic else f"Services at {h.name}:"))
        out.extend("- " + n for n in names)
        out.append("")
    return "\n".join(out)


def cleanliness_reply_from_hotels(hotels, scope: dict, arabic: bool) -> str:
    sel = _select_hotels(hotels, scope)
    out = [("النظافة حسب الدرجات المسجلة (من 10):" if arabic else "Cleanliness scores (out of 10):")]
    ms = sorted((_hotel_metrics(h) for h in sel), key=lambda x: (-(x["clean"] or 0), x["name"]))
    for x in ms:
        n = _ar_name(x["hotel"]) if arabic else x["name"]
        sc = f"{x['clean']:g}" if x["clean"] is not None else ("مش مسجلة" if arabic else "not recorded")
        out.append(f"- {n}: {sc}")
    if len(ms) == 1:
        for pol in ms[0]["hotel"].policies:
            if pol.is_active and pol.policy_type == "CLEANLINESS" and pol.description:
                out.append("")
                out.append(pol.description)
    return "\n".join(out)


def structured_services_clean_reply(message: str, history: list[dict] | None) -> str | None:
    from app.database.session import SessionLocal

    m = norm(message)
    if PURE_PRICE.search(m) or BOOKING_WORDS.search(m) or COMPARE_Q.search(m) or BEST_Q.search(m):
        return None
    is_clean = bool(CLEAN_Q.search(m))
    is_serv = bool(SERVICES_Q.search(m))
    asked_fac = any(re.search(p, m) for p, _ in FACILITY_ASK)
    if asked_fac and not is_serv:
        # "is there a spa?" style question; skip view/room filters ("pool view", "sea view room")
        if re.search(r"اطلاله|view|غرف|room|suite|جناح", m) or not re.search(r"فيه|عندكم|متوفر|هل|يوجد|\bhave\b|\bis there\b|\bdo you\b|available|موجود", m):
            asked_fac = False
    if not (is_clean or is_serv or asked_fac):
        return None
    arabic = is_arabic(message)
    scope = _scope_from_history(message, history)
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        if is_clean:
            return cleanliness_reply_from_hotels(hotels, scope, arabic)
        return services_reply_from_hotels(hotels, scope, arabic, message)
    finally:
        db.close()


# ------------------------------------------- 7b) output safety filter
ALLOWED_LATIN = {"egp", "wifi", "spa", "vip", "sqm", "gym", "ok", "aqua", "park", "kids", "club", "sea", "view", "king", "twin"}


def clean_reply_text(text: str) -> str:
    text = re.sub(r"\*+", "", text or "")
    text = re.sub(r"(?m)^\s*#{1,6}\s*", "", text)
    text = re.sub(r"(?m)^\s*[•·]\s*", "- ", text)
    return text.strip()


def reply_is_safe(reply: str, context: str, message: str) -> bool:
    """False when the model wrote another script (Russian, Chinese, ...) or a made-up Latin word."""
    if not reply or not reply.strip():
        return False
    for ch in reply:
        o = ord(ch)
        if (0x0400 <= o <= 0x052F) or (0x3040 <= o <= 0x30FF) or (0x3400 <= o <= 0x9FFF) or (0xAC00 <= o <= 0xD7AF) \
                or (0x0E00 <= o <= 0x0E7F) or (0x0900 <= o <= 0x097F) or (0x0590 <= o <= 0x05FF):
            return False
    if is_arabic(message):
        known = set(re.findall(r"[a-z]{3,}", norm(context + " " + message)))
        for w in re.findall(r"[A-Za-z]{3,}", reply):
            lw = norm(w)
            if lw not in known and lw not in ALLOWED_LATIN:
                return False
    return True


def exact_fallback_reply(message: str, history: list[dict] | None) -> str | None:
    """Used when the model answer is rejected: a plain exact answer from the database."""
    from app.database.session import SessionLocal

    arabic = is_arabic(message)
    scope = _scope_from_history(message, history)
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        return branch_comparison_from_hotels(hotels, scope, arabic)
    finally:
        db.close()


# ---------------- الأرخص / الأغلى
CHEAP_Q = re.compile(
    r"ارخص|اقل سعر|اقل ثمن|اقل تكلف|اقل ميزاني|الاقل سعر|اوفر|بسعر قليل|سعر قليل|رخيص|بلاش|اقل حاج|"
    r"cheap|lowest|least expensive|minimum|budget|affordable|economical")
PRICEY_Q = re.compile(
    r"اغلي|اغلا|غلي|غالي|غلا|اعلي سعر|اعلا سعر|اعلى سعر|اكتر سعر|اكبر سعر|اعلي ثمن|اغلي حاج|فخم|luxur|"
    r"most expensive|priciest|highest|expensive|top price|premium price")


def _top_branch_name(crit: str):
    from app.database.session import SessionLocal

    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        rows = _branch_scores(crit, hotels, True)
        return rows[0][1].name if rows else None
    finally:
        db.close()


OR_CUE = re.compile(r"ولا\b|\bاو\b|\bor\b|\bvs\b|\bversus\b")


def _place_groups(m: str) -> set:
    """Distinct places (hotels or city groups) named in a normalised message."""
    groups = set()
    for alias, cs in CITY_ALIASES:
        if _city_rx(alias).search(m):
            groups.add(frozenset(cs))
    for w in re.findall(r"[a-z\u0600-\u06ff]{3,}", m):
        h, c = _word_hits(w)
        groups |= {("h", n) for n in h}
        if c:
            groups.add(frozenset(c))
    groups |= {("h", n) for n in _hotels_in_message(m)}
    sets = [g for g in groups if isinstance(g, frozenset)]
    return {g for g in groups if not (isinstance(g, frozenset) and any(g < o for o in sets))}


def structured_cheapest_reply(message: str, history: list[dict] | None) -> str | None:
    m = norm(message)
    pricey = bool(PRICEY_Q.search(m))
    if not (pricey or CHEAP_Q.search(m)) or BOOKING_WORDS.search(m):
        return None
    if OR_CUE.search(m) and len(_place_groups(m)) >= 2:  # "المنتزه اغلى ولا الغردقة": only the places named
        named = set(detect_scope(message)["hotels"] or set())
        view_set, _ = _view_filter(m)
        return extreme_price_from({"hotels": None, "cities": _cities_in_message(m), "extra_hotels": named},
                                  view_set, _bed_filter(m), pricey, is_arabic(message))
    # "ارخص غرفة في افضل فرع من حيث المساحة" = اول اختار الفرع بالمعيار، وبعدين الاغلى/الارخص جواه
    crit_nb = next((k for k, rx in CRIT if k != "price" and rx.search(m)), None)  # "ارخص" كلمة سعر مش معيار
    if BEST_ROOM_Q.search(m) and re.search(r"فرع|فروع|فندق|branch|hotel", m) and crit_nb:
        top = _top_branch_name(crit_nb)
        if top:
            view_set, _ = _view_filter(m)
            return extreme_price_from({"hotels": {top}, "cities": None}, view_set, _bed_filter(m), pricey, is_arabic(message))
    # "ارخص غرفة فيهم / في الفروع دي" = كل الفروع اللي اتذكرت في آخر رد (كلها، مش أول 3)
    own = detect_scope(message)
    if not (own["hotels"] or own["cities"]) and REF_CUE.search(m):
        sc = _scope_from_history(message, history)
        if sc["hotels"] or sc["cities"]:
            view_set, _ = _view_filter(m)
            return extreme_price_from(sc, view_set, _bed_filter(m), pricey, is_arabic(message))
    return extreme_price_reply(message, pricey)


UNDERSTAND_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": ["small_talk", "off_topic", "cheapest", "priciest", "best", "compare",
                                              "list_rooms", "room_details", "branch_details", "count_branches", "other"]},
        "talk": {"type": "string", "enum": ["greeting", "how_are_you", "thanks", "bye", "about_bot", "chitchat", "none"]},
        "follow_up": {"type": "boolean"},
        "target": {"type": "string", "enum": ["room", "branch", "none"]},
        "criterion": {"type": "string", "enum": ["cleanliness", "amenities", "price", "view", "size",
                                                 "family", "luxury", "none"]},
        "city": {"type": "string", "enum": ["none"] + list(CITY_AR)},
        "hotel": {"type": "string", "enum": ["none"] + list(HOTEL_AR)},
        "room": {"type": "string"},
        "view": {"type": "string", "enum": ["sea", "garden", "pool", "none"]},
        "bed": {"type": "string", "enum": ["king", "twin", "none"]},
        "balcony": {"type": "string", "enum": ["yes", "no", "any"]},
    },
    "required": ["intent", "talk", "follow_up", "target", "criterion", "city", "hotel", "room", "view", "bed", "balcony"],
}
CRIT_FROM_MODEL = {"cleanliness": "clean", "amenities": "amen", "price": "price", "view": "view",
                   "size": "size", "family": "family", "luxury": "luxury"}


_UNDERSTAND_CACHE: dict = {}


async def llm_understand(message: str, history: list[dict] | None) -> dict | None:
    key = (message, len(history or []))
    if key in _UNDERSTAND_CACHE:
        return _UNDERSTAND_CACHE[key]
    res = await _llm_understand_raw(message, history)
    if res is not None:
        if len(_UNDERSTAND_CACHE) > 200:
            _UNDERSTAND_CACHE.clear()
        _UNDERSTAND_CACHE[key] = res
    return res


async def _llm_understand_raw(message: str, history: list[dict] | None) -> dict | None:
    """The model only UNDERSTANDS the question (any wording or dialect). It never writes the answer."""
    import asyncio
    recent = "\n".join(f"{x.get('sender_type')}: {x.get('content')}" for x in (history or [])[-2:])
    prompt = (
        "A hotel guest wrote a message to a hotel-group assistant. The guest writes Egyptian Arabic, formal Arabic or English, "
        "often with spelling mistakes and glued letters. Read it and output JSON saying what they want.\n"
        "intent: small_talk (greeting, how are you, thanks, bye, chit-chat), "
        "off_topic (nothing to do with hotels, rooms, prices, services or bookings: capitals, jokes, recipes, sport, news...), "
        "cheapest (lowest price), priciest (highest price), best (which one is best or recommended), "
        "compare (the difference between rooms or between branches), list_rooms (what room types exist), "
        "room_details (features of a room), branch_details (what a branch has: rooms, views, prices, services), "
        "count_branches (how many branches, OR where the branches are, OR list all branches), "
        "other (about hotels but none of the above).\n"
        "talk: only for small_talk: greeting, how_are_you, thanks, bye, about_bot, chitchat. Otherwise none.\n"
        "follow_up: true ONLY if the message points back at the previous answer (them, those, it, same, 'and in X?', "
        "'ايه مميزاتهم'). A complete question on its own is false.\n"
        "target: room, branch or none.\n"
        "criterion: for best, what it is measured by, else none.\n"
        f"hotel: the branch the guest wrote IN THIS MESSAGE, even misspelled or with extra letters, exactly one of: none, {', '.join(HOTEL_AR)}.\n"
        f"city: the city the guest wrote IN THIS MESSAGE, even misspelled or with extra letters "
        f"(for example فاالغردقة, الغرقدة, hurgada all mean Hurghada), exactly one of: none, {', '.join(CITY_AR)}.\n"
        "If the message names no branch or city, hotel and city MUST be none. Never copy them from the recent chat.\n"
        "room: the room name they mean if they named one, else an empty string.\n"
        "view: sea, garden, pool or none. bed: king, twin or none. balcony: yes, no or any.\n"
        "Use the recent chat only to decide follow_up and what the guest refers to.\n\n"
        f"Recent chat:\n{recent}\n\nGuest message: {message}"
    )
    try:
        out = await generate_response(
            prompt,
            system_message="You classify hotel questions. Output JSON only.",
            response_format=UNDERSTAND_SCHEMA,
            timeout_seconds=12,
            purpose="rag_intent_classification",
        )
        data = json.loads(out)
    except Exception:
        logger.warning("understand_failed")
        return None
    return data if isinstance(data, dict) else None


def answer_from_understanding(u: dict, message: str, history=None) -> str | None:
    """The model decided WHAT is being asked; the database decides the answer.

    Numbers, names and prices always come from the database, never from the model,
    so a wrong reading can only pick the wrong answer, never invent a price."""
    from app.database.session import SessionLocal

    arabic = is_arabic(message)
    m = norm(message)
    own = detect_scope(message)
    if own["hotels"] or own["cities"]:
        scope = own
    elif history_allowed(message):  # a real follow-up: every hotel/city the last answer talked about
        scope = _scope_from_history(message, history)
    else:
        scope = {"hotels": None, "cities": None}
    has_scope = bool(scope["hotels"] or scope["cities"])
    view_set = {"sea": SEA_VIEWS, "garden": GARDEN_VIEWS, "pool": POOL_VIEWS}.get(u.get("view") or "none")
    bed = u.get("bed") if u.get("bed") in ("king", "twin") else None
    intent = u.get("intent")

    if intent in ("cheapest", "priciest"):
        return extreme_price_from(scope, view_set, bed, intent == "priciest", arabic)
    if intent in (None, "other", "small_talk", "off_topic"):
        return None
    if intent in ("branch_details", "room_details") and not has_scope:
        return None

    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        sel = _select_hotels(hotels, scope)
        if not sel:
            return None

        if intent == "count_branches":
            return branches_text(hotels, arabic, own)  # only a city typed in this message narrows the list

        if intent == "list_rooms":
            return room_types_reply_from_hotels(hotels, scope, arabic)

        if intent == "room_details":
            rname = norm(u.get("room") or "")
            if rname:
                for hh in sel:
                    for r in hh.room_types:
                        if r.is_active and norm(r.name) == rname:
                            return _room_detail_text(hh, r, arabic)
                for hh in sel:
                    for r in hh.room_types:
                        if r.is_active and (rname in norm(r.name) or norm(r.name) in rname):
                            return _room_detail_text(hh, r, arabic)
            return _branch_detail_from(sel, arabic)

        if intent == "branch_details":
            return _branch_detail_from(sel, arabic)

        if intent == "best":
            kind = "branch" if u.get("target") == "branch" else "room"
            crit = CRIT_FROM_MODEL.get(u.get("criterion"))
            return best_clarify_reply(message, history, force=(kind, crit))

        if intent == "compare":
            if u.get("target") == "room":
                return None
            return branch_comparison_from_hotels(hotels, scope, arabic)
        return None
    finally:
        db.close()


def extreme_price_reply(message: str, pricey: bool) -> str | None:
    m = norm(message)
    view_set, _ = _view_filter(m)
    return extreme_price_from(detect_scope(message), view_set, _bed_filter(m), pricey, is_arabic(message))


def extreme_price_from(scope, view_set, bed, pricey: bool, arabic: bool) -> str | None:
    """Cheapest / priciest room per branch, from explicit inputs (used by the model layer)."""
    from app.database.session import SessionLocal

    pick = max if pricey else min
    scope = scope or {}
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        if scope.get("hotels") or scope.get("cities") or "extra_hotels" in scope:
            hotels = _select_hotels(hotels, scope)
        best_per_hotel = []
        for h in hotels:
            rooms = [r for r in h.room_types if r.is_active and r.base_price]
            if view_set:
                rooms = [r for r in rooms if (r.view_type or "") in view_set]
            if bed:
                rooms = [r for r in rooms if _room_matches_bed(r, bed)]
            if rooms:
                best_per_hotel.append((pick(rooms, key=lambda r: r.base_price), h))
        if not best_per_hotel:
            return ("مفيش غرف مسجلة بالمواصفات دي." if arabic else "I could not find matching rooms.")
        best_per_hotel.sort(key=lambda x: x[0].base_price, reverse=pricey)
        r0, h0 = best_per_hotel[0]

        def line(r, h):
            title = HOTEL_AR.get(h.name, h.name) if arabic else h.name
            if arabic:
                return f"{title}: {r.name} ({_bed_text(r.bed_type, True)}، {VIEW_SHORT_AR.get(r.view_type or '', r.view_type or '')}) بسعر {r.base_price:,.0f} جنيه في الليلة"
            return f"{title}: {r.name} ({_bed_text(r.bed_type, False)}, {r.view_type or ''}) at {r.base_price:,.0f} EGP per night"

        # A city with more than one branch (شرم، العلمين) answers branch by branch,
        # the same way a single-branch city (اسكندرية، الغردقة) answers in one line.
        if (scope.get("cities") and len(scope["cities"]) <= 2 and not scope.get("hotels")
                and not scope.get("extra_hotels") and len(best_per_hotel) > 1):
            city_en = next((h.city.name_en for _, h in best_per_hotel if h.city and h.city.name_en), "")
            city_ar = CITY_AR.get(city_en) or next(
                (h.city.name for _, h in best_per_hotel if h.city and h.city.name), city_en)
            if arabic:
                head = (f"أغلى غرفة في كل فرع في {city_ar}:" if pricey
                        else f"أرخص غرفة في كل فرع في {city_ar}:")
            else:
                head = (f"Most expensive room in each hotel in {city_en}:" if pricey
                        else f"Cheapest room in each hotel in {city_en}:")
            return head + "\n\n" + "\n".join(line(r, h) for r, h in best_per_hotel) + \
                ("\n\nالأسعار تقريبية للتجربة (مش رسمية)." if arabic else "\n\n")

        if arabic:
            out = ("أغلى غرفة عندنا:\n" if pricey else "أرخص غرفة عندنا:\n") + line(r0, h0)
            if len(best_per_hotel) > 1:
                out += ("\n\nأغلى غرفة في باقي الفروع:\n" if pricey else "\n\nأرخص غرفة في باقي الفروع:\n") + "\n".join(line(r, h) for r, h in best_per_hotel[1:])
            out += "\n\nالأسعار تقريبية للتجربة (مش رسمية)."
        else:
            out = ("Most expensive room:\n" if pricey else "Cheapest room:\n") + line(r0, h0)
            if len(best_per_hotel) > 1:
                out += ("\n\nMost expensive in the other hotels:\n" if pricey else "\n\nCheapest in the other hotels:\n") + "\n".join(line(r, h) for r, h in best_per_hotel[1:])
            out += "\n\n"
        return out
    finally:
        db.close()


# ---------------------------------------------- "best room / best branch": ask the criterion first
try:
    from app.database.hotel_data import AMENITY_AR, AMENITY_EN, HOTEL_EXTRA, ROOM_EXTRA
except Exception:  # the extra data file is optional
    AMENITY_AR, AMENITY_EN, HOTEL_EXTRA, ROOM_EXTRA = {}, {}, {}, {}

BEST_ROOM_Q = re.compile(r"احسن|افضل|انسب|ارشح|رشحلي|ترشح|best|top\b|recommend|nicest|better")
ROOM_ONLY = re.compile(r"غرف|اوض|جناح|سويت|room|suite|villa|فيلا")
CRIT = [
    ("clean", re.compile(r"نظاف|نضاف|انظف|clean|hygien")),
    ("amen", re.compile(r"امكانيات|امكانيه|خدمات|مرافق|مميزات|تجهيز|amenit|facilit|service|feature|equipment")),
    ("price", re.compile(r"سعر|اسعار|رخيص|ارخص|ميزاني|قيمه|value|price|cheap|budget")),
    ("view", re.compile(r"اطلاله|view|بحر|sea")),
    ("size", re.compile(r"مساح|كبير|واسع|size|big|spacious|large")),
    ("family", re.compile(r"عائل|اطفال|عيله|famil|kids|children")),
    ("luxury", re.compile(r"فخام|فخم|luxur|vip|رفاهي")),
]
CLARIFY_AR = "تحبي الأفضل من حيث إيه؟ النضافة، الإمكانيات والخدمات، السعر، الإطلالة، المساحة، ولا مناسبة للعائلات؟"
CLARIFY_EN = "Best in terms of what? Cleanliness, amenities, price, view, size, or family-friendliness?"
CLARIFY_ROOM_TAG_AR, CLARIFY_BR_TAG_AR = "(للغرف)", "(للفروع)"
CRIT_NAME_AR = {"clean": "النضافة", "amen": "الإمكانيات", "price": "السعر", "view": "الإطلالة",
                "size": "المساحة", "family": "العائلات", "luxury": "الفخامة"}
CRIT_NAME_EN = {"clean": "cleanliness", "amen": "amenities", "price": "price", "view": "view",
                "size": "size", "family": "family-friendliness", "luxury": "luxury"}
BR_KEY = {"clean": "cleanliness", "amen": "facilities", "price": "value", "view": "location",
          "size": "facilities", "family": "family", "luxury": "service"}
SHOW_ALL_Q = re.compile(r"كلهم|كلها|الترتيب كله|ترتيب|\ball\b|\branking\b|\brank\b|full list")


def _criterion(m: str):
    for key, rx in CRIT:
        if rx.search(m):
            return key
    return None


def _criteria(m: str) -> list:
    """ALL criteria named in the message ("من حيث الإطلالة والمساحة" -> ["view", "size"])."""
    return [key for key, rx in CRIT if rx.search(m)]


def _amen_names(codes, arabic):
    d = AMENITY_AR if arabic else AMENITY_EN
    return [d.get(c, c) for c in codes]


def _branch_scores(crit: str, hotels, arabic: bool):
    """[(score, hotel, text)] best first. Every score comes from the real data of that criterion;
    a hotel with no data for the criterion is left out (never shown as None or 0)."""
    out = []
    for h in hotels:
        rooms = [r for r in h.room_types if r.is_active]
        ex = (HOTEL_EXTRA.get(h.name) or {}).get("ratings", {})
        if crit == "clean":
            v = ex.get("cleanliness")
            if v is None:
                v = _hotel_metrics(h)["clean"]
            if v is None:
                continue
            t = (f"نضافة {float(v):g}/10" if arabic else f"cleanliness {float(v):g}/10")
        elif crit == "amen":
            v = ex.get("facilities")
            n = _hotel_metrics(h)["n_services"]
            if v is None and not n:
                continue
            v = float(v) if v is not None else 0.0
            if v:
                t = (f"تقييم الإمكانيات {v:g}/10، {n} خدمة" if arabic else f"facilities {v:g}/10, {n} services")
            else:
                t = (f"{n} خدمة" if arabic else f"{n} services")
                v = n / 100.0
        elif crit == "price":
            ps = [float(r.base_price) for r in rooms if r.base_price]
            if not ps:
                continue
            v = -min(ps)
            t = (f"الأسعار تبدأ من {min(ps):,.0f} جنيه" if arabic else f"prices start at {min(ps):,.0f} EGP")
        elif crit == "view":
            sea = [r for r in rooms if (r.view_type or "") in SEA_VIEWS]
            if not rooms:
                continue
            v = (len(sea), len(sea) / max(len(rooms), 1))  # 0 sea-view rooms is real data: ranked last, not hidden
            t = (f"{len(sea)} غرفة بإطلالة بحرية من {len(rooms)}" if arabic else f"{len(sea)} sea-view rooms of {len(rooms)}")
        elif crit == "size":
            ar = [float(r.room_size_sqm) for r in rooms if r.room_size_sqm]
            if not ar:
                continue
            v = sum(ar) / len(ar)
            t = (f"متوسط مساحة الغرف {v:.0f} م²، أكبر غرفة {max(ar):g} م²" if arabic
                 else f"average room size {v:.0f} sqm, largest {max(ar):g} sqm")
        elif crit == "family":
            fam = [r for r in rooms if (r.max_adults or 0) + (r.max_children or 0) >= 4]
            v = (len(fam), max([(r.max_adults or 0) + (r.max_children or 0) for r in rooms] or [0]))
            if not rooms:
                continue
            t = (f"{len(fam)} أنواع غرف بتتسع لـ 4 أشخاص أو أكتر، أكبر غرفة تتسع لـ {v[1]}" if arabic
                 else f"{len(fam)} room types sleep 4+, largest sleeps {v[1]}")
        else:  # luxury
            ps = [float(r.base_price) for r in rooms if r.base_price]
            if not ps:
                continue
            v = sum(ps) / len(ps)
            t = (f"متوسط سعر الغرفة {v:,.0f} جنيه في الليلة" if arabic else f"average room price {v:,.0f} EGP per night")
        out.append((v, h, t))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


def best_clarify_reply(message: str, history: list[dict] | None, force: tuple | None = None,
                       scope_override: dict | None = None) -> str | None:
    """Handles 'best room' / 'best branch': asks for the criterion, then answers from the database."""
    from app.database.session import SessionLocal

    m = norm(message)
    arabic = is_arabic(message)
    if BOOKING_WORDS.search(m):
        return None
    last = _last_assistant_text(history)
    crit = _criterion(m)
    kind = None
    if not force and (CHEAP_Q.search(m) or PRICEY_Q.search(m)) and re.search(r"فرع|فروع|فندق|branch|hotel", m):
        return None  # "ارخص غرفة في افضل فرع..." بتتحل في دالة الاسعار
    if force:
        kind, crit = force
        if not crit:
            crit = _criterion(m)  # the model gave no criterion but the guest wrote one ("انظف", "cleanest")
        if not crit:
            tag = (CLARIFY_BR_TAG_AR if kind == "branch" else CLARIFY_ROOM_TAG_AR)
            return (CLARIFY_AR + "\n" + tag) if arabic else (CLARIFY_EN + "\n[" + ("branches" if kind == "branch" else "rooms") + "]")
    elif CLARIFY_AR in last or CLARIFY_EN in last:
        # follow-up to our own question: the customer is answering the criterion
        kind = "branch" if CLARIFY_BR_TAG_AR in last or "[branches]" in last else "room"
        if not crit:
            return None
    else:
        clean_room = bool(CLEAN_Q.search(m)) and bool(ROOM_ONLY.search(m))
        if COMPARE_Q.search(m) or not (BEST_ROOM_Q.search(m) or clean_room):
            return None
        is_room = bool(ROOM_ONLY.search(m))
        is_branch = bool(BRANCH_WORDS.search(m) or re.search(r"فرع|branch|hotel", m))
        if not (is_room or is_branch):
            return None
        kind = "room" if is_room else "branch"
        if not crit:
            tag = (CLARIFY_BR_TAG_AR if kind == "branch" else CLARIFY_ROOM_TAG_AR)
            return (CLARIFY_AR + "\n" + tag) if arabic else (CLARIFY_EN + "\n[" + ("branches" if kind == "branch" else "rooms") + "]")
    # city/hotel typed now, else (only for a real follow-up) the one(s) of the last answer. A complete
    # "best hotel" question never inherits the 3 hotels of a previous ranking.
    scope = scope_override if scope_override is not None else _scope_from_history(message, history)
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        sel = _select_hotels(hotels, scope)
        if not sel:
            sel = hotels
        cname = (CRIT_NAME_AR if arabic else CRIT_NAME_EN)[crit]
        note = SAMPLE_NOTE_AR if arabic else SAMPLE_NOTE_EN
        show_all = bool(SHOW_ALL_Q.search(m))
        if kind == "branch":
            crits = _criteria(m)
            if len(crits) > 1:  # two or more criteria: rank by the sum of the positions, show each one's own data
                per = {c: _branch_scores(c, sel, arabic) for c in crits}
                common = [h for h in sel if all(any(x[1] is h for x in per[c]) for c in crits)]
                if common:
                    pos = {c: {id(x[1]): i for i, x in enumerate(per[c])} for c in crits}
                    txt = {c: {id(x[1]): x[2] for x in per[c]} for c in crits}
                    common.sort(key=lambda h: sum(pos[c][id(h)] for c in crits))
                    names = [(CRIT_NAME_AR if arabic else CRIT_NAME_EN)[c] for c in crits]
                    joined = (" و".join(names) if arabic else " and ".join(names))
                    lines = []
                    for i, h in enumerate(common, 1):
                        detail = "\n   ".join(f"{(CRIT_NAME_AR if arabic else CRIT_NAME_EN)[c]}: {txt[c][id(h)]}" for c in crits)
                        lines.append(f"{i}) {_ar_name(h) if arabic else h.name}\n   {detail}")
                    head = (f"أفضل الفروع من حيث {joined}:" if arabic else f"Best branches for {joined}:")
                    how = ("الترتيب بيجمع مركز الفرع في كل معيار بوزن متساوي." if arabic
                           else "The ranking adds up each hotel's position in every criterion, equal weight.")
                    return head + "\n" + "\n".join(lines) + "\n\n" + how + "\n" + note
            rows = _branch_scores(crit, sel, arabic)
            if not rows:
                return "مفيش بيانات مسجلة للمعيار ده." if arabic else "No recorded data for that criterion."
            limit = len(rows)  # all ranked branches (at most 8), nothing hidden
            lines = [f"{i}) {_ar_name(h) if arabic else h.name}: {t}" for i, (v, h, t) in enumerate(rows[:limit], 1)]
            head = f"أفضل الفروع من حيث {cname}:" if arabic else f"Best branches for {cname}:"
            tail = ""
            if len(rows) > limit:
                tail = (f"\n(في {len(rows) - limit} فروع تانية، قولي \"الترتيب كله\" لو عايزه.)" if arabic
                        else f"\n({len(rows) - limit} more hotels are ranked; say \"full ranking\" to see them all.)")
            return head + "\n" + "\n".join(lines) + tail + "\n\n" + note
        # rooms
        def room_item(c, h, r):
            """(sort value, Arabic text, English text) of ONE room for ONE criterion, or None when the data is missing."""
            ex = ROOM_EXTRA.get((h.name, r.name), {})
            am = ex.get("amenities", [])
            rating = ex.get("room_rating")
            if c == "clean":
                hs = (HOTEL_EXTRA.get(h.name) or {}).get("ratings", {}).get("cleanliness")
                if hs is None:
                    hs = _hotel_metrics(h)["clean"]
                if hs is None:
                    return None  # no recorded cleanliness: skip, never show "None/10" or "0/10"
                return ((float(hs), float(rating or 0)), f"نضافة الفرع {float(hs):g}/10", f"hotel cleanliness {float(hs):g}/10")
            if c == "amen":
                return ((len(am), float(rating or 0)), f"{len(am)} ميزة: " + "، ".join(_amen_names(am[:6], True)),
                        f"{len(am)} features: " + ", ".join(_amen_names(am[:6], False)))
            if c == "price":
                if not r.base_price:
                    return None
                return ((float(rating or 0) / float(r.base_price) * 1000, 0),
                        f"{r.base_price:,.0f} جنيه في الليلة" + (f"، تقييم الغرفة {rating}/10" if rating else ""),
                        f"{r.base_price:,.0f} EGP per night" + (f", room rating {rating}/10" if rating else ""))
            if c == "view":
                if (r.view_type or "") not in SEA_VIEWS:
                    return None
                return ((float(rating or 0), float(r.room_size_sqm or 0)),
                        f"إطلالة {VIEW_SHORT_AR.get(r.view_type or '', r.view_type or '')}" + (f"، تقييم {rating}/10" if rating else ""),
                        f"{r.view_type}" + (f", rating {rating}/10" if rating else ""))
            if c == "size":
                if not r.room_size_sqm:
                    return None
                return ((float(r.room_size_sqm), 0), f"{r.room_size_sqm:g} متر مربع", f"{r.room_size_sqm:g} sqm")
            if c == "family":
                return (((r.max_adults or 0) + (r.max_children or 0), float(rating or 0)),
                        f"تتسع لـ {r.max_adults or 0} بالغين و{r.max_children or 0} أطفال",
                        f"sleeps {r.max_adults or 0} adults and {r.max_children or 0} children")
            # luxury
            return ((float(rating or 0), float(r.base_price or 0)),
                    (f"تقييم الغرفة {rating}/10، " if rating else "") + (f"{r.base_price:,.0f} جنيه في الليلة" if r.base_price else ""),
                    (f"room rating {rating}/10" if rating else "") + (f", {r.base_price:,.0f} EGP per night" if r.base_price else ""))

        crits = _criteria(m)
        crits = crits if len(crits) > 1 else [crit]
        per = {}
        for c in crits:
            lst = []
            for h in sel:
                for r in h.room_types:
                    if not r.is_active:
                        continue
                    it = room_item(c, h, r)
                    if it:
                        lst.append((it[0], h, r, it[1], it[2]))
            lst.sort(key=lambda x: x[0], reverse=True)
            per[c] = lst

        if len(crits) > 1:  # two or more criteria: sum of the room's positions, each criterion's own data under it
            common = [(h, r) for h in sel for r in h.room_types
                      if r.is_active and all(any(x[2] is r for x in per[c]) for c in crits)]
            if common:
                pos = {c: {id(x[2]): i for i, x in enumerate(per[c])} for c in crits}
                txt = {c: {id(x[2]): (x[3], x[4]) for x in per[c]} for c in crits}
                common.sort(key=lambda hr: sum(pos[c][id(hr[1])] for c in crits))
                limit = len(common) if show_all else 5
                cn = CRIT_NAME_AR if arabic else CRIT_NAME_EN
                lines = []
                for i, (h, r) in enumerate(common[:limit], 1):
                    detail = "\n   ".join(f"{cn[c]}: {txt[c][id(r)][0 if arabic else 1]}" for c in crits)
                    lines.append(f"{i}) {r.name} ({_ar_name(h) if arabic else h.name})\n   {detail}")
                joined = (" و".join(cn[c] for c in crits) if arabic else " and ".join(cn[c] for c in crits))
                head = f"أفضل الغرف من حيث {joined}:" if arabic else f"Best rooms for {joined}:"
                how = ("الترتيب بيجمع مركز الغرفة في كل معيار بوزن متساوي." if arabic
                       else "The ranking adds up each room's position in every criterion, equal weight.")
                tail = ""
                if len(common) > limit:
                    tail = (f"\n(وفي {len(common) - limit} غرف تانية مرتبة، قولي \"الترتيب كله\" لو عايزها.)" if arabic
                            else f"\n({len(common) - limit} more rooms are ranked; say \"full ranking\" to see them all.)")
                return head + "\n\n" + "\n".join(lines) + tail + "\n\n" + how + "\n" + note

        items = per[crit]
        if not items:
            return "مفيش غرف مسجلة بالمواصفات دي." if arabic else "No matching rooms recorded."
        limit = len(items) if show_all else 5
        lines = []
        for i, (val, h, r, ta, te) in enumerate(items[:limit], 1):
            hn = _ar_name(h) if arabic else h.name
            lines.append(f"{i}) {r.name} ({hn})\n   " + (ta if arabic else te))
        head = f"أفضل الغرف من حيث {cname}:" if arabic else f"Best rooms for {cname}:"
        return head + "\n\n" + "\n".join(lines) + "\n\n" + note
    finally:
        db.close()


def show_all_ranking_reply(message: str, history) -> str | None:
    """"ممكن الترتيب كله" / "full ranking" right after a top-3 / top-5 ranking: the same ranking, all of it.
    The city/hotel is taken from what the GUEST asked, not from the 3 hotels the ranking printed."""
    m = norm(message)
    if not SHOW_ALL_Q.search(m) or len(m.split()) > 6:
        return None
    last = _last_assistant_text(history)
    first = last.split("\n")[0] if last else ""
    if first.startswith("أفضل الفروع من حيث") or first.startswith("Best branches for"):
        kind = "branch"
    elif first.startswith("أفضل الغرف من حيث") or first.startswith("Best rooms for"):
        kind = "room"
    else:
        return None
    names = CRIT_NAME_AR if re.search(r"[\u0600-\u06ff]", first) else CRIT_NAME_EN
    crit = next((k for k, v in names.items() if v in first), None)
    if not crit:
        return None
    scope = {"hotels": None, "cities": None}
    for item in reversed((history or [])[-6:]):
        if item.get("sender_type") == "CUSTOMER":
            sc = detect_scope(item.get("content") or "")
            if sc["hotels"] or sc["cities"]:
                scope = sc
                break
    return best_clarify_reply(message, history, force=(kind, crit), scope_override=scope)


# -------------------------------------------------------------- 6) retrieve
def _city_names_by_id(index: list[dict]) -> dict[str, set[str]]:
    names: dict[str, set[str]] = {}
    for document in index:
        city_name = document.get("city_en")
        if not isinstance(city_name, str) or not city_name:
            continue
        city_ids = {
            str(ref.get("source_id"))
            for ref in document.get("source_refs", [])
            if isinstance(ref, dict) and ref.get("source_type") == "cities" and ref.get("source_id") is not None
        }
        if document.get("kind") == "global_city" and document.get("city_id") is not None:
            city_ids.add(str(document["city_id"]))
        for city_id in city_ids:
            names.setdefault(city_id, set()).add(city_name)
    return names


def _document_matches_city_id(document: dict, city_id: int | str, city_names: dict[str, set[str]]) -> bool:
    wanted_id = str(city_id)
    if str(document.get("city_id")) == wanted_id:
        return True

    names = city_names.get(wanted_id, set())
    if len(names) == 1 and document.get("city_en") in names:
        return True

    referenced_city_ids = {
        str(ref.get("source_id"))
        for ref in document.get("source_refs", [])
        if isinstance(ref, dict) and ref.get("source_type") == "cities" and ref.get("source_id") is not None
    }
    # A multi-city aggregate (such as the global hotel directory) must not
    # enter a city-scoped result merely because it references that city.
    return referenced_city_ids == {wanted_id}


async def retrieve(
    query: str,
    current_hotel_id: int | None = None,
    k: int = RAG_TOP_K,
    current_city_id: int | None = None,
    *,
    explicit_hotel_id: int | None = None,
    explicit_city_id: int | None = None,
):
    index = load_index()
    if not index:
        return [], 0.0, False
    scope = detect_scope(query)
    city_names = _city_names_by_id(index) if current_city_id is not None or explicit_city_id is not None else {}
    pool = []
    for c in index:
        if explicit_hotel_id is not None:
            if str(c.get("hotel_id")) != str(explicit_hotel_id):
                continue
        elif explicit_city_id is not None:
            if not _document_matches_city_id(c, explicit_city_id, city_names):
                continue
        elif scope["hotels"]:
            if c.get("hotel_name") not in scope["hotels"]:
                continue
        elif scope["cities"]:
            if c.get("city_en") not in scope["cities"]:
                continue
        elif current_hotel_id is not None:
            if str(c.get("hotel_id")) != str(current_hotel_id):
                continue
        elif current_city_id is not None:
            if not _document_matches_city_id(c, current_city_id, city_names):
                continue
        pool.append(c)
    explicitly_scoped = bool(
        explicit_hotel_id is not None or explicit_city_id is not None
        or scope["hotels"] or scope["cities"]
        or current_hotel_id is not None or current_city_id is not None
    )
    if not pool and explicitly_scoped:
        return [], 0.0, False
    if not pool:
        pool = index

    q_tok = tokens(query)
    try:
        qv = _validated_query_vector(await embed_async(query), pool)
    except Exception as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        logger.warning("rag_query_embedding_invalid_or_unavailable_using_keywords_only: %s", reason)
        qv = None

    m = norm(query)
    boosts: dict[str, float] = {}
    for pattern, kinds in KIND_HINTS:
        if re.search(pattern, m):
            for kind, b in kinds.items():
                boosts[kind] = max(boosts.get(kind, 0), b)

    scored = []
    best_cos = 0.0
    for c in pool:
        cos = _cos(qv, c["vec"]) if (qv and c.get("_vector_compatible")) else 0.0
        best_cos = max(best_cos, cos)
        lex = (len(q_tok & c["_tok"]) / len(q_tok)) if q_tok else 0.0
        score = (cos if qv else 0.4 * lex) + 0.25 * lex + boosts.get(c["kind"], 0.0)
        scored.append((score, lex, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    top, faq_count = [], 0
    for item in scored:  # at most 2 FAQ chunks so they do not crowd out facts
        if item[2]["kind"] == "faq":
            if faq_count >= 2:
                continue
            faq_count += 1
        top.append(item)
        if len(top) >= k:
            break
    confident = (best_cos >= RAG_MIN_SCORE) if qv else (top[0][1] >= 0.34 if top else False)
    return top, (best_cos if qv else (top[0][1] if top else 0.0)), confident


async def retrieve_evidence(
    query: str,
    *,
    explicit_hotel_id: int | None = None,
    explicit_city_id: int | None = None,
    context_hotel_id: int | None = None,
    context_city_id: int | None = None,
    max_evidence: int = 5,
) -> list[dict]:
    """Return bounded, source-attributed evidence under resolved chat scope.

    Explicit IDs represent the latest user turn and take precedence over
    persisted conversation context. When neither is supplied, retrieve() may
    still apply a scope detected in the query itself.
    """
    if isinstance(max_evidence, bool) or not isinstance(max_evidence, int):
        raise ValueError("max_evidence must be an integer.")
    limit = min(max(0, max_evidence), 10)
    if not limit:
        return []

    results, _score, confident = await retrieve(
        query,
        current_hotel_id=context_hotel_id,
        current_city_id=context_city_id,
        explicit_hotel_id=explicit_hotel_id,
        explicit_city_id=explicit_city_id,
        k=limit,
    )
    if not confident:
        return []

    scoped_city_id = None
    query_scope = detect_scope(query)
    if explicit_hotel_id is None:
        if explicit_city_id is not None:
            scoped_city_id = str(explicit_city_id)
        elif not query_scope["hotels"] and query_scope["cities"]:
            matching_city_ids = [
                city_id for city_id, names in _city_names_by_id(load_index()).items()
                if names & query_scope["cities"]
            ]
            if len(matching_city_ids) == 1:
                scoped_city_id = matching_city_ids[0]
        elif not query_scope["hotels"] and context_hotel_id is None and context_city_id is not None:
            scoped_city_id = str(context_city_id)

    evidence = []
    for score, _lexical_score, document in results[:limit]:
        refs = [
            {"source_type": ref["source_type"], "source_id": str(ref["source_id"])}
            for ref in document.get("source_refs", [])
            if isinstance(ref, dict) and ref.get("source_type") and ref.get("source_id") is not None
        ]
        city_ids = sorted({
            str(ref["source_id"]) for ref in refs if ref["source_type"] == "cities"
        })
        city_id = document.get("city_id")
        if city_id is None and len(city_ids) == 1:
            city_id = city_ids[0]
        if city_id is None and scoped_city_id is not None:
            city_id = scoped_city_id
        evidence.append({
            "text": document["text"],
            "hotel_id": document.get("hotel_id"),
            "hotel_name": document.get("hotel_name"),
            "city_id": str(city_id) if city_id is not None else None,
            "city_en": document.get("city_en"),
            "source_type": document["source_type"],
            "source_id": str(document["source_id"]),
            "source_refs": refs,
            "kind": document["kind"],
            "score": score,
        })
    return evidence


# ------------------------------------------------------------- 7) answering
SYSTEM = (
    "You are the friendly guest assistant of a hotel group. Follow these rules:\n"
    "1. Use ONLY the facts in CONTEXT. Never invent hotels, rooms, services, prices, scores or names.\n"
    "2. Copy hotel and room names exactly as written in CONTEXT. In Arabic answers, use the Arabic name when CONTEXT gives one.\n"
    "3. Answer in the language requested in LANGUAGE. For Arabic use simple, warm Egyptian Arabic. For English use simple, warm English.\n"
    "4. Be short and natural, like a helpful person: give the answer first, then one helpful line if useful. Use a short list only for lists.\n"
    "5. If CONTEXT does not contain the answer, say so kindly and offer what you can help with: branches, rooms, views, cleanliness, services, restaurants.\n"
    "6. Do not expose internal data provenance or implementation details.\n"
    "7. Write plain text only: no asterisks, no markdown, no bold. Put each fact on its own short line.\n"
    "8. Never write Chinese or any other language than LANGUAGE (hotel names may stay in English).\n"
    "9. Never write a score or number that is missing or None in CONTEXT; just leave it out."
)


async def rag_answer(message: str, history: list[dict] | None = None, hotel_id: int | None = None) -> str | None:
    """Return a reply, or None so the caller uses the old exact flow (prices, booking, offers).

    Order of understanding:
      1. small talk by meaning (no history, no model needed)
      2. the model reads the message FIRST: small talk / off topic / intent / a hard-typo city or hotel
      3. branch overview ("where are your branches") - never uses the history
      4. the exact database layers (history only when `history_allowed`)
      5. the model's intent dispatched to the database, then RAG retrieval as the last resort"""
    try:
        history = history or []
        arabic = is_arabic(message)
        talk = small_talk(message, arabic)
        if talk:
            return talk

        nm = norm(message)
        sc_own = detect_scope(message)
        has_own = bool(sc_own["hotels"] or sc_own["cities"])
        strong = bool(STRONG_DOMAIN.search(nm))
        weak = bool(WEAK_DOMAIN.search(nm))
        followish = bool(REF_CUE.search(nm) or FOLLOW_START.search(nm))
        standalone = not (strong or has_own or followish)  # nothing in it points at hotels or at the chat

        # ---- the model understands FIRST, the code then looks in the database ----
        u0 = await llm_understand(message, history)
        if u0:
            logger.info("understood_first %s", u0)
            it = u0.get("intent")
            if it == "small_talk" and standalone and not weak:
                t = talk_reply({MODEL_TALK_TO_CAT.get(u0.get("talk"), "greeting")}, arabic)
                if t:
                    return t
            if it in ("small_talk", "off_topic", "other") and standalone and not weak and not u0.get("follow_up"):
                return offtopic_reply(arabic)
        elif standalone and not weak:  # model unavailable: no hotel word, no city, no follow-up wording
            return offtopic_reply(arabic)
        message = adopt_model_scope(message, u0, arabic)  # model repaired a hard typo in a city/hotel name
        nm = norm(message)

        overview = structured_branch_count_reply(message, history)
        if overview:
            return overview
        full_rank = show_all_ranking_reply(message, history)
        if full_rank:
            return full_rank
        details = explicit_details_reply(message, history)
        if details:
            return details
        bprice = bare_price_followup_reply(message, history)
        if bprice:
            return bprice
        follow = followup_scope_reply(message, history)
        if follow:
            return follow
        ref = resolve_reference_reply(message, history)
        if ref:
            return ref
        constrained = structured_room_reply(message, history, require_constraint=True)
        if constrained:
            return constrained
        best_r = best_clarify_reply(message, history)
        if best_r:
            return best_r
        cheap = structured_cheapest_reply(message, history)
        if cheap:
            return cheap
        hotelish = (PRICE_WORDS.search(nm) or ROOM_WORDS.search(nm) or BRANCH_WORDS.search(nm)
                    or BEST_ROOM_Q.search(nm) or COMPARE_Q.search(nm))
        if hotelish and not OTHER_TOPIC.search(nm) and not BOOKING_WORDS.search(nm) and u0:
            it = u0.get("intent")
            if it in ("cheapest", "priciest"):
                ans = extreme_price_reply(message, it == "priciest")
                if ans:
                    return ans
            if it == "best":
                kind = "branch" if u0.get("target") == "branch" else "room"
                ans = best_clarify_reply(message, history, force=(kind, CRIT_FROM_MODEL.get(u0.get("criterion"))))
                if ans:
                    return ans
        cmp_reply = structured_compare_best_reply(message, history)
        if cmp_reply:
            return cmp_reply
        sc_reply = structured_services_clean_reply(message, history)
        if sc_reply:
            return sc_reply
        exact = structured_room_reply(message, history)
        if exact:
            return exact
        types = structured_room_types_reply(message, history)
        if types:
            return types
        if PRICE_WORDS.search(nm):
            return None  # booking/offers/dates: old exact flow

        # Everything the fast layer above could not place: the model said what is being asked,
        # the code answers from the database.
        if u0:
            try:
                understood = answer_from_understanding(u0, message, history)
            except Exception:
                logger.exception("understanding_dispatch_failed")
                understood = None
            if understood:
                return understood

        nm2 = nm
        short_follow = len(nm2.split()) <= 7 and not PURE_PRICE.search(nm2) and not BOOKING_WORDS.search(nm2)
        if (REFER.search(nm2) and len(nm2.split()) <= 8 and not OTHER_TOPIC.search(nm2)
                and not COMPARE_Q.search(nm2) and not BEST_Q.search(nm2)):
            return ("مش عارف أحدد الغرفة اللي تقصدها. اكتبي اسم الغرفة أو الفرع وأنا أقولك تفاصيلها." if arabic
                    else "I could not tell which room you mean. Send the room or hotel name and I will give the details.")
        top, best, confident = await retrieve(message, hotel_id)
        for s, lex, c in top:
            logger.info("rag_hit score=%.3f kind=%s hotel=%s", s, c["kind"], c.get("hotel_name"))
        if not top or not confident:
            if looks_offtopic(message):
                return offtopic_reply(arabic)
            if not OTHER_TOPIC.search(nm2):
                detail = branch_detail_reply(message, history)
                if detail:
                    return detail
            if (short_follow and not OTHER_TOPIC.search(nm2) and not COMPARE_Q.search(nm2)
                    and not BEST_Q.search(nm2) and not BRANCH_WORDS.search(nm2)):
                return ("مش متأكد إني فهمت قصدك. تقصد أنواع الغرف، ولا الأسعار، ولا تفاصيل الفرع؟" if arabic
                        else "I am not sure what you mean. Room types, prices, or details about the hotel?")
            return None
        context = "\n\n".join(f"[{i + 1}] {c['text']}" for i, (_, _, c) in enumerate(top))
        recent = "\n".join(f"{x.get('sender_type')}: {x.get('content')}" for x in history[-4:])
        prompt = (f"LANGUAGE: {'Arabic (Egyptian)' if arabic else 'English'}\n\nCONTEXT:\n{context}\n\n"
                  f"RECENT CHAT:\n{recent}\n\nCUSTOMER MESSAGE: {message}")
        reply = clean_reply_text(await generate_response(
            prompt, system_message=SYSTEM, purpose="rag_answer_generation"
        ))
        if not reply_is_safe(reply, context, message):
            logger.warning("rag_reply_rejected_bad_script_or_word")
            return exact_fallback_reply(message, history)
        return reply
    except Exception:
        logger.exception("rag_failed_falling_back")
        return None
