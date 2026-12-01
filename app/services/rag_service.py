"""RAG layer for the hotel chatbot (version 2).

hotel data -> text chunks -> embeddings (Ollama bge-m3) -> rag_index.json -> retrieval -> friendly answer.

What is new compared to version 1:
  * Searches ALL hotels (no more sticking to the last hotel of the chat).
    If the customer names a city or a hotel, only that city/hotel is searched.
  * Chunks are bilingual (English + Arabic, including Egyptian words like "ع البحر").
  * New chunks: services, room views, restaurants, cleanliness, city summaries,
    all-hotels list, cleanliness ranking.
  * Hybrid search: embeddings + keyword match. If Ollama embeddings fail, keyword search still works.
  * Friendly replies for greetings, thanks, and rude/confused messages (no model needed).
  * Replies in the customer's language (Arabic or English) and never invents facts.
  * Price / booking / offer questions are left to the old exact code path (returns None).
"""
import json
import logging
import math
import os
import re
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import HotelProperty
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
INDEX_PATH = Path(os.getenv("RAG_INDEX_PATH", "rag_index.json"))
RAG_MIN_SCORE = float(os.getenv("RAG_MIN_SCORE", "0.45"))
RAG_TOP_K = int(os.getenv("RAG_TOP_K", "6"))

_INDEX: list[dict] | None = None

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
    t = (text or "").lower()
    t = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", t)
    t = re.sub("[أإآ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("é", "e")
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


# ---------------------------------------------------------- 1) DB -> chunks
def build_chunks(db: Session) -> list[dict]:
    chunks: list[dict] = []
    hotels = db.execute(
        select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
    ).scalars().all()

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
        by_city.setdefault((city_en, city_ar), []).append(f"{h.name} / {name_ar}")

        # --- hotel profile
        if p:
            chunks.append({**meta, "kind": "hotel", "text": (
                f"{head}. Address: {h.address or ''}. Stars: {stars}. {p.description or ''} "
                f"Highlights: {_j(p.highlights)}. Check-in {p.check_in_time or ''}, check-out {p.check_out_time or ''}. "
                f"Reception: {p.reception_hours or ''}. Accessibility: {p.accessibility_information or ''}")})
            if p.service_information:
                chunks.append({**meta, "kind": "services_text", "text": f"{head}. Services and overview / الخدمات: {p.service_information}"})
        else:
            chunks.append({**meta, "kind": "hotel", "text": f"{head}. Address: {h.address or ''}"})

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
            price = f"From {r.base_price:,.0f} {r.base_price_currency_code or 'EGP'} per night (indicative)." if r.base_price else ""
            chunks.append({**meta, "kind": "room", "room_id": r.id, "text": (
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
                chunks.append({**meta, "kind": "cleanliness", "text": (
                    f"{head}. Cleanliness and hygiene / النظافة والتعقيم. Cleanliness score: {score}/10 (sample). {pol.description}")})
            else:
                chunks.append({**meta, "kind": "policy", "text": f"{head}. Policy ({pol.policy_type}): {pol.title}. {pol.description}"})
        for f in h.faqs:
            if f.is_active:
                chunks.append({**meta, "kind": "faq", "text": f"{head}. Q: {f.question} A: {f.answer}"})
        rests = [rs for rs in h.restaurants if rs.is_active]
        if rests:
            chunks.append({**meta, "kind": "restaurant", "text": (
                f"{head}. Restaurants and dining / المطاعم: " + "; ".join(
                    f"{rs.name} ({rs.venue_type}, {rs.cuisine or ''}{', reservation needed' if rs.reservation_required else ''})"
                    for rs in rests))})

    # --- global chunks (hotel_id None)
    g = {"hotel_id": None, "hotel_name": "", "city_en": "", "city_ar": ""}
    chunks.append({**g, "kind": "global", "text": "All hotels / كل الفروع والفنادق: " + "; ".join(overview)})
    for (c_en, c_ar), names in by_city.items():
        chunks.append({**g, "kind": "global_city", "city_en": c_en, "city_ar": c_ar, "text": (
            f"Hotels in {c_en} / الفنادق في {c_ar}: " + "; ".join(names))})
    if view_map:
        chunks.append({**g, "kind": "global", "text": "Which hotels have which room views / مين عنده اطلالة ايه: " + " | ".join(
            f"{v} / {VIEW_AR.get(v, '')}: {_j(hs)}" for v, hs in sorted(view_map.items()))})
    if clean_rank:
        clean_rank.sort(reverse=True)
        chunks.append({**g, "kind": "global_ranking", "text": (
            "Cleanliness ranking, cleanest hotel first / ترتيب النظافة، الأنظف الأول (sample scores out of 10): " + "; ".join(
                f"{n} / {a} = {s}" for s, n, a in clean_rank))})
    return chunks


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
def build_index(db: Session) -> int:
    chunks = build_chunks(db)
    vecs = embed_sync([c["text"] for c in chunks])
    for c, v in zip(chunks, vecs):
        c["vec"] = _norm_vec(v)
    INDEX_PATH.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
    return len(chunks)


def load_index() -> list[dict]:
    global _INDEX
    if _INDEX is None:
        _INDEX = json.loads(INDEX_PATH.read_text(encoding="utf-8")) if INDEX_PATH.exists() else []
        for c in _INDEX:
            c["_tok"] = tokens(c["text"])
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


def detect_scope(message: str):
    m = norm(message)
    hotel_names = {name for alias, name in HOTEL_ALIASES if alias in m}
    if hotel_names:
        return {"hotels": hotel_names, "cities": None}
    found: set = set()
    for alias, cities in CITY_ALIASES:
        if re.search(r"(?<![a-z\u0600-\u06ff])(?:ال|وال|بال|لل|ل|ب|و)?" + re.escape(alias), m):
            found |= set(cities)
    if found:
        return {"hotels": None, "cities": found}
    return {"hotels": None, "cities": None}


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


# ------------------------------------------------------ 5) friendly small talk
def small_talk(message: str, arabic: bool) -> str | None:
    m = norm(message).strip(" ؟?!.,،")
    if re.search(r"غبي|غبيه|حمار|بيئه|زباله|stupid|dumb|idiot|useless|you suck|waste", m):
        return ("أنا آسف لو ما فهمتكش كويس. قولّي تحب تعرف إيه بالظبط (غرف، إطلالات، نظافة، خدمات، مطاعم) وأنا أساعدك."
                if arabic else
                "I'm sorry if I did not get that right. Tell me what you would like to know (rooms, views, cleanliness, services, restaurants) and I will help.")
    if re.fullmatch(r"(شكرا|شكرا جزيلا|مرسي|تسلم|تسلمي|ميرسي|thanks|thank you|thx|ty)( .*)?", m):
        return ("العفو! لو محتاج أي حاجة تانية أنا هنا." if arabic else "You're welcome! I'm here if you need anything else.")
    if re.fullmatch(r"(باي|مع السلامه|سلام|bye|goodbye|see you)", m):
        return ("مع السلامة! نتمنى نشوفك قريب." if arabic else "Goodbye! Hope to see you soon.")
    if re.fullmatch(r"(انت مين|انتي مين|مين انت|who are you|what are you)", m):
        return ("أنا مساعد النزلاء، بساعدك تعرف عن الفروع والغرف والإطلالات والنظافة والخدمات والمطاعم."
                if arabic else
                "I'm the guest assistant. I can help with branches, rooms, views, cleanliness, services and restaurants.")
    if re.fullmatch(r"(ازيك|ازيكم|عامل ايه|عامل اي|عامله ايه|اخبارك ايه|how are you|how are you doing|whats up|what's up)", m):
        return ("الحمد لله تمام! أقدر أساعدك في إيه النهاردة؟" if arabic else "I'm doing well, thank you! How can I help you today?")
    if re.fullmatch(r"(hi|hello|hey|اهلا|اهلا وسهلا|مرحبا|السلام عليكم|صباح الخير|مساء الخير|good morning|good evening)", m):
        return ("أهلاً بيك! تحب تعرف إيه عن الفنادق والغرف؟" if arabic else "Hello! What would you like to know about our hotels and rooms?")
    if re.fullmatch(r"(مش فاهم|مش فاهمه|ايه ده|ايه|what|huh|\?+)", m):
        return ("آسف لو كلامي مكنش واضح. قولي سؤالك تاني بكلمات بسيطة وأنا أرد عليك."
                if arabic else "Sorry if I was not clear. Please ask again in a few simple words and I will answer.")
    return None




# ------------------------------------------- 5b) exact room / price answers
# Rooms and prices come straight from the database (no model, no guessing).
# The hotel / view / bed from the previous messages are remembered by reading
# the recent chat, so a short "بكم" or "how much" keeps the same topic.
SEA_VIEWS = {"Sea View", "Panoramic Sea View", "Beachfront", "Beach Side View"}
GARDEN_VIEWS = {"Garden View", "Park View"}
POOL_VIEWS = {"Pool View", "Lagoon View"}
VIEW_SHORT_AR = {
    "Sea View": "بحرية", "Panoramic Sea View": "بحرية بانورامية", "Beach Side View": "جنب الشاطئ",
    "Beachfront": "على البحر مباشرة", "Garden View": "حديقة", "Park View": "حديقة",
    "Pool View": "مسبح", "Lagoon View": "لاجون", "Resort View": "منتجع",
}

PURE_PRICE = re.compile(r"سعر|اسعار|بكام|بكم|تكلف|كام جنيه|price|prices|cost|how much|tariff")
BOOKING_WORDS = re.compile(
    r"احجز|حجز|book|reserve|reservation|availab|متاح|"
    r"(?<![\u0600-\u06ff])(?:ال)?(?:عرض|عروض|خصم)(?![\u0600-\u06ff])|offer|promo|discount|"
    r"ليله|ليالي|nights?\b|\d+ يوم|يوم \d|تاريخ|\bdate\b|check.?in|check.?out|من \d|الي \d")
ROOM_WORDS = re.compile(r"غرف|اوض|جناح|سويت|room|suite|villa|فيلا|اطلاله|view|سرير|bed|بسرير")
OTHER_TOPIC = re.compile(r"نظاف|نضاف|clean|خدمات|service|facilit|amenit|مطعم|مطاعم|restaurant|سياس|polic|فروع|branches")


def _view_filter(m: str):
    if re.search(r"بحر|\bsea\b|ocean|seaview|beachfront|شاطي", m):
        return SEA_VIEWS, "sea"
    if re.search(r"حديقه|garden|\bpark\b", m):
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


def _scope_from_history(message: str, history) -> dict:
    scope = detect_scope(message)
    if scope["hotels"] or scope["cities"]:
        return scope
    for item in reversed(history or []):
        sc = detect_scope(item.get("content") or "")
        if sc["hotels"] or sc["cities"]:
            return sc
    return scope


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


def structured_room_reply(message: str, history: list[dict] | None) -> str | None:
    from app.database.session import SessionLocal  # local import: keeps import-time light

    m = norm(message)
    arabic = is_arabic(message)
    price_q = bool(PURE_PRICE.search(m))
    if BOOKING_WORDS.search(m) or OTHER_TOPIC.search(m):
        return None
    view_set, view_key = _view_filter(m)
    bed = _bed_filter(m)
    room_q = bool(ROOM_WORDS.search(m))
    if not (price_q or ((view_set or bed) and room_q)):
        return None

    # A short follow-up ("بكم", "how much") keeps the hotel, view and bed of the last messages.
    prev_customer = [x.get("content") or "" for x in (history or []) if x.get("sender_type") == "CUSTOMER"][-3:]
    if price_q and not (view_set or bed) and len(m.split()) <= 5:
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
        if scope["hotels"]:
            hotels = [h for h in hotels if h.name in scope["hotels"]]
        elif scope["cities"]:
            hotels = [h for h in hotels if h.city and h.city.name_en in scope["cities"]]
        else:
            if price_q:
                names = "\n".join(f"- {HOTEL_AR.get(h.name, h.name) if arabic else h.name}" for h in hotels)
                return (("تحبي تعرفي الأسعار في أنهي فرع؟\n" + names) if arabic
                        else ("Which hotel would you like prices for?\n" + names))
        # specific room name asked? (English name or Arabic name inside the message)
        q_tok = tokens(message)
        blocks, total = [], 0
        for h in hotels:
            rooms = [r for r in h.room_types if r.is_active]
            named = [r for r in rooms if norm(r.name) in m or (r.name_ar and norm(r.name_ar) in m)]
            if named:
                rooms = named
            if view_set:
                rooms = [r for r in rooms if (r.view_type or "") in view_set]
            if bed:
                rooms = [r for r in rooms if _room_matches_bed(r, bed)]
            if not rooms:
                continue
            rooms.sort(key=lambda r: (r.base_price is None, r.base_price or 0))
            title = HOTEL_AR.get(h.name, h.name) if arabic else h.name
            lines = [title]
            for i, r in enumerate(rooms[:8], 1):
                name = r.name  # official English room name (machine-translated Arabic names read badly)
                view = r.view_type or ""
                if arabic:
                    price = f"{r.base_price:,.0f} جنيه في الليلة" if r.base_price else "السعر غير متاح"
                    lines.append(f"{i}) {name}\n   السرير: {_bed_text(r.bed_type, True)}\n   الإطلالة: {VIEW_SHORT_AR.get(view, view)}\n   السعر: {price}")
                else:
                    price = f"{r.base_price:,.0f} EGP per night" if r.base_price else "price not available"
                    lines.append(f"{i}) {name}\n   Bed: {_bed_text(r.bed_type, False)}\n   View: {view}\n   Price: {price}")
            if len(rooms) > 8:
                lines.append(f"و {len(rooms) - 8} غرف تانية مناسبة." if arabic else f"And {len(rooms) - 8} more matching rooms.")
            blocks.append("\n".join(lines))
            total += len(rooms)
        if not blocks:
            return ("مفيش غرف مسجلة بالمواصفات دي في الفرع ده. تحبي أدور لك بإطلالة أو سرير تاني؟" if arabic
                    else "I could not find rooms with those details at this hotel. Would you like me to try another view or bed type?")
        if arabic:
            head = "دي الغرف المناسبة:" if (view_set or bed) else "دي الغرف وأسعارها:"
            foot = "الأسعار تقريبية للتجربة (مش رسمية) وممكن تتغير حسب الموسم والعروض."
            if len(blocks) > 1:
                foot += "\nقوليلي أي فرع يهمك وأفصّل أكتر."
        else:
            head = "These rooms match:" if (view_set or bed) else "Rooms and prices:"
            foot = "Prices are indicative sample estimates, not official, and may change with season and offers."
            if len(blocks) > 1:
                foot += "\nTell me which hotel you prefer and I will give more detail."
        return head + "\n\n" + "\n\n".join(blocks) + "\n\n" + foot
    finally:
        db.close()


# ------------------------------------- 5c) exact "room types" list answers
# "What room types do you have?" is answered from the database only (no model),
# so no room name is ever invented and none is missed.
ROOM_LIST_Q = re.compile(
    r"(انواع|نوع|اشكال|تصنيف|فئات|فئه).*(غرف|اوض|جناح|اجنحه|سويت|فيل|بنجل)|"
    r"(غرف|اوض).*(انواع|نوع|اشكال)|"
    r"room types?|types? of (the )?(rooms?|accommodations?|suites?)|kinds? of rooms?|"
    r"what rooms|which rooms|list (of )?(the |all )?(rooms|suites)|rooms (do )?you have|rooms (are )?available|"
    r"(ايه|اي|ايش|ايه هي|اي هي) (هي )?(ال)?(غرف|اوض|اجنحه)|(الغرف|الاوض) (الي|اللي) (عندكم|موجوده|متاحه)|عندكم (غرف|اوض) ايه|"
    r"show (me )?(all )?(the )?rooms|all rooms")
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
# "What is the difference", "compare the branches" and "which branch is best" are
# answered from the database only (cleanliness score, services, views, size, price).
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
SAMPLE_NOTE_AR = "الأرقام دي بيانات تجريبية للمشروع ومش رسمية."
SAMPLE_NOTE_EN = "These figures are sample project data, not official."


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
    out.append(SAMPLE_NOTE_AR if arabic else SAMPLE_NOTE_EN)
    out.append("تحب أقارن لك فرعين بالتحديد أو أقولك الأحسن؟" if arabic
               else "Want me to compare two specific branches or tell you the best one?")
    return "\n".join(out)


def best_branch_from_hotels(hotels, scope: dict, arabic: bool, cleanliness_only: bool = False) -> str:
    sel = _select_hotels(hotels, scope)
    if not sel:
        sel = list(hotels)
    ms = [_hotel_metrics(h) for h in sel]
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
            cl = f"{x['clean']:g}/10" if x["clean"] is not None else "n/a"
            if cleanliness_only:
                out.append(f"{i}) {nm(x)}: cleanliness {cl}")
            else:
                out.append(f"{i}) {nm(x)}\n   Cleanliness {cl}, sea view in {x['sea']} of {x['rooms']} types, {x['n_services']} services")
    out.append("")
    out.append(SAMPLE_NOTE_AR if arabic else SAMPLE_NOTE_EN)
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
    out.append("الأسعار تجريبية استرشادية ومش رسمية." if arabic else "Prices are indicative samples, not official.")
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
    cities_found: set = set()
    for alias, cs in CITY_ALIASES:
        if re.search(r"(?<![a-z\u0600-\u06ff])(?:ال|وال|بال|لل|ل|ب|و)?" + re.escape(alias), m):
            cities_found |= set(cs)
    if is_cmp and (named or cities_found):
        scope = {"hotels": None, "cities": cities_found, "extra_hotels": named}
    elif is_cmp and BRANCH_PLURAL.search(m):
        scope = direct
    else:
        scope = _scope_from_history(message, history)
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
                return room_comparison_from_rooms(asked_by_hotel[0][1][:6], arabic)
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
    (r"سبا|\bspa\b", "SPA"), (r"جيم|نادي رياضي|\bgym\b|fitness", "GYM"),
    (r"مسبح|\bpools?\b|swimming", "SWIMMING_POOL"), (r"شاطي|\bbeach\b", "PRIVATE_BEACH"),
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
    out.append("تحب تفاصيل خدمة معينة؟" if arabic else "Want details about a specific service?")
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
    out.append("")
    out.append(SAMPLE_NOTE_AR if arabic else SAMPLE_NOTE_EN)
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


# ---------------- الأرخص (ضيفي الدالة دي في app/services/rag_service.py)
CHEAP_Q = re.compile(
    r"ارخص|اقل سعر|اقل ثمن|اقل تكلف|اقل ميزاني|الاقل سعر|اوفر|بسعر قليل|سعر قليل|رخيص|بلاش|اقل حاج|"
    r"cheap|lowest|least expensive|minimum|budget|affordable|economical")
PRICEY_Q = re.compile(
    r"اغلي|اغلا|غلي|غالي|غلا|اعلي سعر|اعلا سعر|اعلى سعر|اكتر سعر|اكبر سعر|اعلي ثمن|اغلي حاج|فخم|luxur|"
    r"most expensive|priciest|highest|expensive|top price|premium price")


def structured_cheapest_reply(message: str, history: list[dict] | None) -> str | None:
    m = norm(message)
    pricey = bool(PRICEY_Q.search(m))
    if not (pricey or CHEAP_Q.search(m)) or BOOKING_WORDS.search(m):
        return None
    return extreme_price_reply(message, pricey)


async def llm_price_intent(message: str, history: list[dict] | None) -> str | None:
    """The model only UNDERSTANDS the question: returns 'min', 'max' or None. It never writes the answer."""
    import asyncio
    prompt = (
        "Classify the customer's hotel message. Reply with ONE word only.\n"
        "min = asks for the cheapest / lowest price / best value / least costly room (any wording or dialect)\n"
        "max = asks for the most expensive / highest price / most luxurious room\n"
        "none = anything else\n\n"
        f"Message: {message}\nAnswer:"
    )
    try:
        out = await asyncio.wait_for(
            generate_response(prompt, system_message="You are a strict classifier. Output exactly one word: min, max or none."),
            timeout=10,
        )
    except Exception:
        logger.warning("price_intent_failed")
        return None
    w = (out or "").strip().lower()
    w = re.sub(r"[^a-z]", " ", w).split()
    w = w[0] if w else ""
    return w if w in ("min", "max") else None


def extreme_price_reply(message: str, pricey: bool) -> str | None:
    from app.database.session import SessionLocal

    m = norm(message)
    pick = max if pricey else min
    arabic = is_arabic(message)
    view_set, _ = _view_filter(m)
    bed = _bed_filter(m)
    scope = detect_scope(message)  # الأرخص بيعتمد على الرسالة نفسها، مش على الكلام القديم
    db = SessionLocal()
    try:
        hotels = db.execute(
            select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)
        ).scalars().all()
        if scope["hotels"]:
            hotels = [h for h in hotels if h.name in scope["hotels"]]
        elif scope["cities"]:
            hotels = [h for h in hotels if h.city and h.city.name_en in scope["cities"]]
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
        if arabic:
            out = ("أغلى غرفة عندنا:\n" if pricey else "أرخص غرفة عندنا:\n") + line(r0, h0)
            if len(best_per_hotel) > 1:
                out += ("\n\nأغلى غرفة في باقي الفروع:\n" if pricey else "\n\nأرخص غرفة في باقي الفروع:\n") + "\n".join(line(r, h) for r, h in best_per_hotel[1:])
            out += "\n\nالأسعار تقريبية للتجربة (مش رسمية)."
        else:
            out = ("Most expensive room:\n" if pricey else "Cheapest room:\n") + line(r0, h0)
            if len(best_per_hotel) > 1:
                out += ("\n\nMost expensive in the other hotels:\n" if pricey else "\n\nCheapest in the other hotels:\n") + "\n".join(line(r, h) for r, h in best_per_hotel[1:])
            out += "\n\nPrices are indicative sample estimates, not official."
        return out
    finally:
        db.close()


# ---------------------------------------------- "best room / best branch": ask the criterion first
try:
    from app.database.hotel_extra_data import AMENITY_AR, AMENITY_EN, HOTEL_EXTRA, ROOM_EXTRA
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
    ("family", re.compile(r"عائل|اطفال|عيله|family|kids|children")),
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


def _criterion(m: str):
    for key, rx in CRIT:
        if rx.search(m):
            return key
    return None


def _amen_names(codes, arabic):
    d = AMENITY_AR if arabic else AMENITY_EN
    return [d.get(c, c) for c in codes]


def best_clarify_reply(message: str, history: list[dict] | None) -> str | None:
    """Handles 'best room' / 'best branch': asks for the criterion, then answers from the database."""
    from app.database.session import SessionLocal

    m = norm(message)
    arabic = is_arabic(message)
    if BOOKING_WORDS.search(m):
        return None
    last = _last_assistant_text(history)
    crit = _criterion(m)
    kind = None
    if CLARIFY_AR in last or CLARIFY_EN in last:
        # follow-up to our own question: the customer is answering the criterion
        kind = "branch" if CLARIFY_BR_TAG_AR in last or "[branches]" in last else "room"
        if not crit:
            return None
    else:
        if COMPARE_Q.search(m) or not BEST_ROOM_Q.search(m):
            return None
        is_room = bool(ROOM_ONLY.search(m))
        is_branch = bool(BRANCH_WORDS.search(m) or re.search(r"فرع|branch|hotel", m))
        if not (is_room or is_branch):
            return None
        kind = "room" if is_room else "branch"
        if not crit:
            tag = (CLARIFY_BR_TAG_AR if kind == "branch" else CLARIFY_ROOM_TAG_AR)
            return (CLARIFY_AR + "\n" + tag) if arabic else (CLARIFY_EN + "\n[" + ("branches" if kind == "branch" else "rooms") + "]")
    scope = _scope_from_history(message, history)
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
        if kind == "branch":
            key = BR_KEY[crit]
            rows = []
            for h in sel:
                sc = (HOTEL_EXTRA.get(h.name) or {}).get("ratings", {}).get(key)
                if key == "cleanliness" and sc is None:
                    sc = _hotel_metrics(h)["clean"]
                if sc is not None:
                    rows.append((float(sc), h))
            if not rows:
                return "مفيش بيانات مسجلة للمعيار ده." if arabic else "No recorded data for that criterion."
            rows.sort(key=lambda x: -x[0])
            lines = [f"{i}) {_ar_name(h) if arabic else h.name}: {sc}/10" for i, (sc, h) in enumerate(rows[:3], 1)]
            head = f"أفضل الفروع من حيث {cname}:" if arabic else f"Best branches for {cname}:"
            return head + "\n" + "\n".join(lines) + "\n\n" + note
        # rooms
        items = []
        for h in sel:
            for r in h.room_types:
                if not r.is_active:
                    continue
                ex = ROOM_EXTRA.get((h.name, r.name), {})
                am = ex.get("amenities", [])
                rating = ex.get("room_rating")
                if crit == "clean":
                    hs = (HOTEL_EXTRA.get(h.name) or {}).get("ratings", {}).get("cleanliness") or _hotel_metrics(h)["clean"] or 0
                    val = (float(hs), float(rating or 0))
                    txt_ar = f"نضافة الفرع {hs}/10"
                    txt_en = f"hotel cleanliness {hs}/10"
                elif crit == "amen":
                    val = (len(am), float(rating or 0))
                    txt_ar = f"{len(am)} ميزة: " + "، ".join(_amen_names(am[:6], True))
                    txt_en = f"{len(am)} features: " + ", ".join(_amen_names(am[:6], False))
                elif crit == "price":
                    if not r.base_price:
                        continue
                    val = (float(rating or 0) / float(r.base_price) * 1000, 0)
                    txt_ar = f"{r.base_price:,.0f} جنيه في الليلة، تقييم الغرفة {rating}/10"
                    txt_en = f"{r.base_price:,.0f} EGP per night, room rating {rating}/10"
                elif crit == "view":
                    vs = SEA_VIEWS if (r.view_type or "") in SEA_VIEWS else set()
                    if not vs:
                        continue
                    val = (float(rating or 0), float(r.room_size_sqm or 0))
                    txt_ar = f"إطلالة {VIEW_SHORT_AR.get(r.view_type or '', r.view_type or '')}، تقييم {rating}/10"
                    txt_en = f"{r.view_type}, rating {rating}/10"
                elif crit == "size":
                    val = (float(r.room_size_sqm or 0), 0)
                    txt_ar = f"{r.room_size_sqm:g} متر مربع" if r.room_size_sqm else "المساحة غير مسجلة"
                    txt_en = f"{r.room_size_sqm:g} sqm" if r.room_size_sqm else "size not recorded"
                elif crit == "family":
                    val = ((r.max_adults or 0) + (r.max_children or 0), float(rating or 0))
                    txt_ar = f"تتسع لـ {r.max_adults or 0} بالغين و{r.max_children or 0} أطفال"
                    txt_en = f"sleeps {r.max_adults or 0} adults and {r.max_children or 0} children"
                else:  # luxury
                    val = (float(rating or 0), float(r.base_price or 0))
                    txt_ar = f"تقييم الغرفة {rating}/10، " + (f"{r.base_price:,.0f} جنيه" if r.base_price else "")
                    txt_en = f"room rating {rating}/10"
                items.append((val, h, r, txt_ar, txt_en))
        if not items:
            return "مفيش غرف مسجلة بالمواصفات دي." if arabic else "No matching rooms recorded."
        items.sort(key=lambda x: x[0], reverse=True)
        lines = []
        for i, (val, h, r, ta, te) in enumerate(items[:5], 1):
            hn = _ar_name(h) if arabic else h.name
            lines.append(f"{i}) {r.name} ({hn})\n   " + (ta if arabic else te))
        head = f"أفضل الغرف من حيث {cname}:" if arabic else f"Best rooms for {cname}:"
        return head + "\n\n" + "\n".join(lines) + "\n\n" + note
    finally:
        db.close()


# -------------------------------------------------------------- 6) retrieve
async def retrieve(query: str, current_hotel_id: int | None = None, k: int = RAG_TOP_K):
    index = load_index()
    if not index:
        return [], 0.0, False
    scope = detect_scope(query)
    pool = []
    for c in index:
        if scope["hotels"]:
            if c.get("hotel_name") not in scope["hotels"]:
                continue
        elif scope["cities"]:
            if c.get("city_en") not in scope["cities"]:
                continue
        pool.append(c)
    if not pool:
        pool = index

    q_tok = tokens(query)
    try:
        qv = _norm_vec(await embed_async(query))
    except Exception:
        logger.warning("rag_embedding_failed_using_keywords_only")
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
        cos = _cos(qv, c["vec"]) if (qv and c.get("vec")) else 0.0
        best_cos = max(best_cos, cos)
        lex = (len(q_tok & c["_tok"]) / len(q_tok)) if q_tok else 0.0
        score = (cos if qv else 0.4 * lex) + 0.25 * lex + boosts.get(c["kind"], 0.0)
        if current_hotel_id and c.get("hotel_id") == current_hotel_id and not (scope["hotels"] or scope["cities"]):
            score += 0.03  # small bonus only, never a filter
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


# ------------------------------------------------------------- 7) answering
SYSTEM = (
    "You are the friendly guest assistant of a hotel group. Follow these rules:\n"
    "1. Use ONLY the facts in CONTEXT. Never invent hotels, rooms, services, prices, scores or names.\n"
    "2. Copy hotel and room names exactly as written in CONTEXT. In Arabic answers, use the Arabic name when CONTEXT gives one.\n"
    "3. Answer in the language requested in LANGUAGE. For Arabic use simple, warm Egyptian Arabic. For English use simple, warm English.\n"
    "4. Be short and natural, like a helpful person: give the answer first, then one helpful line if useful. Use a short list only for lists.\n"
    "5. If CONTEXT does not contain the answer, say so kindly and offer what you can help with: branches, rooms, views, cleanliness, services, restaurants.\n"
    "6. Do not say the words 'context' or 'sample'. Only if the customer asks whether the data is official, say it is sample data for a demo.\n"
    "7. Write plain text only: no asterisks, no markdown, no bold. Put each fact on its own short line.\n"
    "8. Never write Chinese or any other language than LANGUAGE (hotel names may stay in English)."
)


async def rag_answer(message: str, history: list[dict] | None = None, hotel_id: int | None = None) -> str | None:
    """Return a reply, or None so the caller uses the old exact flow (prices, booking, offers)."""
    try:
        arabic = is_arabic(message)
        talk = small_talk(message, arabic)
        if talk:
            return talk
        best_r = best_clarify_reply(message, history)
        if best_r:
            return best_r
        cheap = structured_cheapest_reply(message, history)
        if cheap:
            return cheap
        nm = norm(message)
        if (PRICE_WORDS.search(nm) or ROOM_WORDS.search(nm)) and not OTHER_TOPIC.search(nm) \
                and not BEST_ROOM_Q.search(nm) and not COMPARE_Q.search(nm) and not BOOKING_WORDS.search(nm):
            direction = await llm_price_intent(message, history)
            if direction:
                ans = extreme_price_reply(message, direction == "max")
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
        if PRICE_WORDS.search(norm(message)):
            return None  # booking/offers/dates: old exact flow

        top, best, confident = await retrieve(message, hotel_id)
        for s, lex, c in top:
            logger.info("rag_hit score=%.3f kind=%s hotel=%s", s, c["kind"], c.get("hotel_name"))
        if not top or not confident:
            return None
        context = "\n\n".join(f"[{i + 1}] {c['text']}" for i, (_, _, c) in enumerate(top))
        recent = "\n".join(f"{m.get('sender_type')}: {m.get('content')}" for m in (history or [])[-4:])
        prompt = (f"LANGUAGE: {'Arabic (Egyptian)' if arabic else 'English'}\n\nCONTEXT:\n{context}\n\n"
                  f"RECENT CHAT:\n{recent}\n\nCUSTOMER MESSAGE: {message}")
        reply = clean_reply_text(await generate_response(prompt, system_message=SYSTEM))
        if not reply_is_safe(reply, context, message):
            logger.warning("rag_reply_rejected_bad_script_or_word")
            return exact_fallback_reply(message, history)
        return reply
    except Exception:
        logger.exception("rag_failed_falling_back")
        return None
