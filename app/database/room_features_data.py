"""Bilingual, explicitly illustrative room feature catalog and safe linker."""
from __future__ import annotations

import zlib

from sqlalchemy import select

from app.database.models import RoomFeature, RoomType, RoomTypeFeature


# code, English, Arabic, category, English description, Arabic description
ROOM_FEATURES = [
    ("WIFI", "Wi-Fi", "واي فاي", "Connectivity", "In-room wireless internet (sample).", "إنترنت لاسلكي داخل الغرفة (بيانات تجريبية)."),
    ("AIR_CONDITIONING", "Air conditioning", "تكييف", "Comfort", "Room air conditioning (sample).", "تكييف داخل الغرفة (بيانات تجريبية)."),
    ("SMART_TV", "Television", "تلفزيون", "Entertainment", "In-room television (sample).", "تلفزيون داخل الغرفة (بيانات تجريبية)."),
    ("SAFE", "In-room safe", "خزنة داخل الغرفة", "Comfort", "Personal safe (sample).", "خزنة للأغراض الشخصية (بيانات تجريبية)."),
    ("MINI_BAR", "Minibar", "ميني بار", "Refreshments", "In-room minibar (sample; charges unknown).", "ميني بار داخل الغرفة (تجريبي؛ الرسوم غير معروفة)."),
    ("COFFEE_TEA", "Coffee and tea facilities", "مرافق قهوة وشاي", "Refreshments", "Coffee or tea preparation facilities (sample).", "مرافق لتحضير القهوة أو الشاي (بيانات تجريبية)."),
    ("ESPRESSO_MACHINE", "Espresso machine", "ماكينة إسبريسو", "Refreshments", "Espresso machine (sample).", "ماكينة إسبريسو (بيانات تجريبية)."),
    ("WORK_DESK", "Work desk", "مكتب للعمل", "Furniture", "Work surface in the room (sample).", "سطح مخصص للعمل داخل الغرفة (بيانات تجريبية)."),
    ("BATHROBES", "Bathrobes and slippers", "أرواب ونعال", "Bathroom", "Bathrobes and slippers (sample).", "أرواب ونعال (بيانات تجريبية)."),
    ("HAIR_DRYER", "Hair dryer", "مجفف شعر", "Bathroom", "Hair dryer (sample).", "مجفف شعر (بيانات تجريبية)."),
    ("WALK_IN_SHOWER", "Walk-in shower", "دش منفصل", "Bathroom", "Walk-in shower (sample).", "دش منفصل (بيانات تجريبية)."),
    ("BATHTUB", "Bathtub", "حوض استحمام", "Bathroom", "Bathtub (sample).", "حوض استحمام (بيانات تجريبية)."),
    ("JACUZZI", "Jacuzzi", "جاكوزي", "Bathroom", "Jacuzzi (sample).", "جاكوزي (بيانات تجريبية)."),
    ("BALCONY", "Balcony", "بلكونة", "Outdoor space", "Private balcony (sample).", "بلكونة خاصة (بيانات تجريبية)."),
    ("TERRACE", "Terrace", "تراس", "Outdoor space", "Private terrace (sample).", "تراس خاص (بيانات تجريبية)."),
    ("SEA_VIEW", "Sea view", "إطلالة بحرية", "View", "Sea view (sample).", "إطلالة بحرية (بيانات تجريبية)."),
    ("GARDEN_VIEW", "Garden view", "إطلالة على الحديقة", "View", "Garden view (sample).", "إطلالة على الحديقة (بيانات تجريبية)."),
    ("POOL_VIEW", "Pool view", "إطلالة على المسبح", "View", "Pool view (sample).", "إطلالة على المسبح (بيانات تجريبية)."),
    ("PANORAMIC_VIEW", "Panoramic view", "إطلالة بانورامية", "View", "Panoramic view (sample).", "إطلالة بانورامية (بيانات تجريبية)."),
    ("BEACH_ACCESS", "Beach access", "قرب من الشاطئ", "Location", "Beach access association (sample; distance unknown).", "قرب أو وصول للشاطئ (تجريبي؛ المسافة غير معروفة)."),
    ("BEACHFRONT", "Beachfront setting", "موقع أمام الشاطئ", "Location", "Beachfront setting (sample).", "موقع أمام الشاطئ (بيانات تجريبية)."),
    ("BEACH_FRONT", "Beachfront setting", "موقع أمام الشاطئ", "Location", "Beachfront setting (sample).", "موقع أمام الشاطئ (بيانات تجريبية)."),
    ("SWIM_UP", "Swim-up access", "وصول مباشر لمسبح مشترك", "Pool", "Direct access to a shared pool (sample; not private).", "وصول مباشر لمسبح مشترك (تجريبي؛ ليس مسبحًا خاصًا)."),
    ("PRIVATE_POOL", "Private pool", "مسبح خاص", "Pool", "Private pool (sample).", "مسبح خاص (بيانات تجريبية)."),
    ("LIVING_AREA", "Living area", "منطقة معيشة", "Layout", "Living or sitting area (sample).", "منطقة معيشة أو جلوس (بيانات تجريبية)."),
    ("DINING_AREA", "Dining area", "منطقة طعام", "Layout", "Dining area (sample).", "منطقة لتناول الطعام (بيانات تجريبية)."),
    ("KITCHENETTE", "Kitchenette", "مطبخ صغير", "Kitchen", "Kitchenette (sample).", "مطبخ صغير (بيانات تجريبية)."),
    ("FULL_KITCHEN", "Full kitchen", "مطبخ كامل", "Kitchen", "Full kitchen (sample).", "مطبخ كامل (بيانات تجريبية)."),
    ("WASHING_MACHINE", "Washing machine", "غسالة ملابس", "Appliances", "Washing machine (sample).", "غسالة ملابس (بيانات تجريبية)."),
    ("CONNECTING_ROOMS", "Connecting rooms", "غرف متصلة", "Family", "Connecting-room arrangement (sample; confirmation required).", "ترتيب غرف متصلة (تجريبي؛ يحتاج تأكيدًا)."),
    ("BABY_COT", "Baby cot on request", "سرير رضيع عند الطلب", "Family", "Baby cot request option (sample; availability unknown).", "إمكانية طلب سرير رضيع (تجريبي؛ التوفر غير معروف)."),
    ("ACCESSIBLE_BATHROOM", "Accessible bathroom", "حمام مهيأ لذوي الإعاقة", "Accessibility", "Accessible bathroom (sample).", "حمام مهيأ (بيانات تجريبية)."),
    ("STEP_FREE_ACCESS", "Step-free access", "مدخل دون درجات", "Accessibility", "Step-free access (sample).", "مدخل دون درجات (بيانات تجريبية)."),
    ("KING_BED", "King bed", "سرير كينج", "Beds", "King bed configuration (sample).", "تجهيز سرير كينج (بيانات تجريبية)."),
    ("TWIN_BEDS", "Twin beds", "سريران منفصلان", "Beds", "Twin bed configuration (sample).", "تجهيز سريرين منفصلين (بيانات تجريبية)."),
    ("QUEEN_BED", "Queen bed", "سرير كوين", "Beds", "Queen bed configuration (sample).", "تجهيز سرير كوين (بيانات تجريبية)."),
    ("SOFA_BED", "Sofa bed", "أريكة تتحول لسرير", "Beds", "Sofa bed (sample).", "أريكة تتحول إلى سرير (بيانات تجريبية)."),
    ("EXTRA_BED", "Extra bed option", "إمكانية سرير إضافي", "Beds", "Extra bed option (sample; subject to confirmation).", "إمكانية سرير إضافي (تجريبي؛ تحتاج تأكيدًا)."),
    ("WARDROBE", "Wardrobe", "خزانة ملابس", "Furniture", "Wardrobe and clothing storage (sample).", "خزانة ومساحة لتخزين الملابس (بيانات تجريبية)."),
    ("LOUNGE_SEATING", "Lounge seating", "جلسة جلوس", "Furniture", "Lounge seating (sample).", "جلسة جلوس (بيانات تجريبية)."),
    ("DINING_TABLE", "Dining table", "طاولة طعام", "Furniture", "Dining table (sample).", "طاولة طعام (بيانات تجريبية)."),
    ("BLACKOUT_CURTAINS", "Blackout curtains", "ستائر حاجبة للضوء", "Furniture", "Blackout curtains (sample).", "ستائر حاجبة للضوء (بيانات تجريبية)."),
    ("KETTLE", "Electric kettle", "غلاية كهربائية", "Appliances", "Electric kettle (sample).", "غلاية كهربائية (بيانات تجريبية)."),
    ("REFRIGERATOR", "Refrigerator", "ثلاجة", "Appliances", "Refrigerator (sample).", "ثلاجة (بيانات تجريبية)."),
    ("ELECTRONIC_SAFE", "Electronic safe", "خزنة إلكترونية", "Appliances", "Electronic safe (sample).", "خزنة إلكترونية (بيانات تجريبية)."),
    ("IRON", "Iron and ironing board", "مكواة وطاولة كي", "Appliances", "Iron and ironing board (sample).", "مكواة وطاولة كي (بيانات تجريبية)."),
    ("USB_CHARGING", "Bedside charging ports", "منافذ شحن بجانب السرير", "Connectivity", "Bedside charging ports (sample).", "منافذ شحن بجانب السرير (بيانات تجريبية)."),
    ("DOUBLE_SINK", "Double bathroom sink", "حوضا حمام", "Bathroom", "Double bathroom sink (sample).", "حوضا حمام (بيانات تجريبية)."),
    ("SEPARATE_BATH_SHOWER", "Separate bath and shower", "حوض ودش منفصلان", "Bathroom", "Separate bathtub and shower (sample).", "حوض استحمام ودش منفصلان (بيانات تجريبية)."),
    ("PREMIUM_TOILETRIES", "Personal care amenities", "مستلزمات عناية شخصية", "Bathroom", "Personal care amenities (sample; contents unknown).", "مستلزمات عناية شخصية (تجريبي؛ المحتويات غير معروفة)."),
    ("PRIVATE_ENTRANCE", "Private entrance", "مدخل خاص", "Privacy", "Private entrance (sample).", "مدخل خاص (بيانات تجريبية)."),
    ("GARDEN_SEATING", "Outdoor seating", "جلسة خارجية", "Outdoor space", "Outdoor seating area (sample).", "جلسة خارجية (بيانات تجريبية)."),
    ("FAMILY_LAYOUT", "Family-friendly layout", "توزيع مناسب للعائلة", "Family", "Family-oriented layout (sample; capacity must be checked separately).", "توزيع مناسب للعائلة (تجريبي؛ يجب التحقق من السعة منفصلًا)."),
    ("ADJOINING_BEDROOMS", "Multiple bedrooms", "أكثر من غرفة نوم", "Layout", "Multiple-bedroom layout (sample; room count field is authoritative).", "توزيع يضم عدة غرف نوم (تجريبي؛ عدد الغرف المسجل هو المرجع)."),
    ("WORKSPACE_LIGHTING", "Work lighting", "إضاءة للعمل", "Furniture", "Dedicated work lighting (sample).", "إضاءة مخصصة للعمل (بيانات تجريبية)."),
    ("COFFEE_MACHINE", "Coffee machine", "ماكينة قهوة", "Appliances", "Coffee machine (sample).", "ماكينة قهوة (بيانات تجريبية)."),
    ("TURNDOWN_SERVICE", "Turndown service", "خدمة تجهيز السرير مساءً", "Service", "Turndown service (sample; schedule unknown).", "خدمة تجهيز السرير مساءً (تجريبي؛ المواعيد غير معروفة)."),
    ("HOUSEKEEPING", "Housekeeping", "خدمة تنظيف", "Service", "Housekeeping service (sample; schedule unknown).", "خدمة تنظيف (تجريبي؛ المواعيد غير معروفة)."),
    ("ROOM_SERVICE_OPTION", "In-room dining option", "إمكانية طلب الطعام للغرفة", "Service", "In-room dining option (sample; charges and hours unknown).", "إمكانية طلب الطعام للغرفة (تجريبي؛ الرسوم والمواعيد غير معروفة)."),
    ("LAUNDRY_SERVICE", "Laundry service option", "إمكانية خدمة غسيل الملابس", "Service", "Laundry service option (sample; charges unknown).", "إمكانية خدمة غسيل الملابس (تجريبي؛ الرسوم غير معروفة)."),
]


def _codes_for_room(room) -> set[str]:
    """Deterministically enrich SAMPLE rooms without claiming verified facts."""
    name = room.name.casefold()
    codes = {"WIFI", "AIR_CONDITIONING", "SMART_TV", "SAFE", "MINI_BAR", "COFFEE_TEA", "HAIR_DRYER", "WALK_IN_SHOWER", "WARDROBE", "BLACKOUT_CURTAINS", "KETTLE", "PREMIUM_TOILETRIES", "HOUSEKEEPING"}
    if room.bed_type:
        bed = room.bed_type.casefold()
        codes.add("TWIN_BEDS" if "twin" in bed else "QUEEN_BED" if "queen" in bed else "KING_BED")
    if room.room_category in {"SUITE", "JUNIOR_SUITE", "EXECUTIVE", "PRESIDENTIAL", "ROYAL", "FAMILY"} or room.accommodation_type in {"SUITE", "VILLA", "BUNGALOW", "CHALET"}:
        codes.update({"LIVING_AREA", "LOUNGE_SEATING", "BATHROBES", "ESPRESSO_MACHINE"})
    if room.has_balcony: codes.add("BALCONY")
    if room.has_terrace: codes.update({"TERRACE", "GARDEN_SEATING"})
    if room.has_dining_area: codes.update({"DINING_AREA", "DINING_TABLE"})
    if room.has_kitchenette: codes.update({"KITCHENETTE", "REFRIGERATOR", "KETTLE"})
    if room.accommodation_type == "VILLA" and room.has_kitchenette: codes.add("FULL_KITCHEN")
    if room.has_private_pool: codes.add("PRIVATE_POOL")
    if room.pool_access_type == "SWIM_UP_SHARED": codes.add("SWIM_UP")
    view = (room.view_type or "").casefold()
    if "sea" in view: codes.update({"SEA_VIEW", "PANORAMIC_VIEW" if "panoramic" in view else "SEA_VIEW"})
    if "garden" in view or "park" in view: codes.add("GARDEN_VIEW")
    if "pool" in view: codes.add("POOL_VIEW")
    if room.bedroom_count and room.bedroom_count > 1:
        codes.update({"ADJOINING_BEDROOMS", "CONNECTING_ROOMS", "FAMILY_LAYOUT"})
    if room.room_category == "FAMILY" or "family" in name:
        codes.update({"FAMILY_LAYOUT", "BABY_COT", "SOFA_BED"})
    if "accessible" in name:
        codes.update({"ACCESSIBLE_BATHROOM", "STEP_FREE_ACCESS"})
    if "jacuzzi" in name: codes.update({"JACUZZI", "SEPARATE_BATH_SHOWER"})
    if "beach" in name: codes.add("BEACH_ACCESS")
    if (room.accommodation_type in {"SUITE", "VILLA", "BUNGALOW", "CHALET"}
            and zlib.crc32(room.name.encode("utf-8")) % 5 == 0):
        codes.update({"JACUZZI", "BATHTUB"})

    # Add a stable mix of optional demo details so room categories are varied.
    optional = ["USB_CHARGING", "IRON", "DOUBLE_SINK", "SEPARATE_BATH_SHOWER", "EXTRA_BED", "WORK_DESK", "WORKSPACE_LIGHTING", "COFFEE_MACHINE", "TURNDOWN_SERVICE", "ROOM_SERVICE_OPTION", "LAUNDRY_SERVICE", "PRIVATE_ENTRANCE", "PRIVATE_POOL", "BATHTUB", "QUEEN_BED"]
    offset = zlib.crc32(room.name.encode("utf-8"))
    for step in range(4):
        code = optional[(offset + step * 7) % len(optional)]
        if code != "PRIVATE_POOL" or room.accommodation_type == "VILLA":
            codes.add(code)
    return codes


def seed_room_features(db) -> dict[str, int]:
    """Idempotently add bilingual SAMPLE features and links for active rooms."""
    features: dict[str, RoomFeature] = {}
    added_features = 0
    for code, name, name_ar, category, description, description_ar in ROOM_FEATURES:
        feature = db.scalar(select(RoomFeature).where(RoomFeature.code == code))
        if feature is None:
            feature = RoomFeature(code=code, name=name, name_ar=name_ar, category=category,
                                  description=description, description_ar=description_ar,
                                  data_status="SAMPLE", is_active=True)
            db.add(feature)
            db.flush()
            added_features += 1
        elif feature.data_status != "VERIFIED":
            feature.name, feature.name_ar = name, name_ar
            feature.category = category
            feature.description, feature.description_ar = description, description_ar
            feature.data_status = "SAMPLE"
            feature.is_active = True
        features[code] = feature

    rooms = db.scalars(select(RoomType).order_by(RoomType.property_id, RoomType.name)).all()
    added_links = 0
    for room in rooms:
        if room.data_status == "VERIFIED":
            continue
        existing = {link.feature_id: link for link in room.feature_links}
        for code in _codes_for_room(room):
            feature = features.get(code)
            if feature is None:
                continue
            link = existing.get(feature.id)
            if link is None:
                db.add(RoomTypeFeature(room_type_id=room.id, feature_id=feature.id,
                                       is_available=True, conditions="Illustrative sample; not verified by the hotel.",
                                       data_status="SAMPLE"))
                added_links += 1
            elif link.data_status != "VERIFIED":
                link.is_available = True
                link.conditions = "Illustrative sample; not verified by the hotel."
                link.data_status = "SAMPLE"
    return {"features_added": added_features, "room_feature_links_added": added_links,
            "rooms_with_sample_features": sum(1 for room in rooms if room.data_status != "VERIFIED")}


def main() -> None:
    """Apply only additive room feature catalog changes to the configured DB."""
    from app.database.session import SessionLocal

    db = SessionLocal()
    try:
        stats = seed_room_features(db)
        db.commit()
        print(stats)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
