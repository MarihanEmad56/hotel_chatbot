from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

MEAL_TYPES = (
    "BREAKFAST", "LUNCH", "AFTERNOON_SNACKS", "DINNER", "LATE_NIGHT", "KIDS", "ROOM_SERVICE", "SPECIAL_DIET", "THEMED_NIGHTS",
)
SERVICE_STYLES = ("BUFFET", "A_LA_CARTE", "LIVE_COOKING", "SET_MENU", "THEMED_NIGHT", "ROOM_DELIVERY", "GRAB_AND_GO")


class HotelMealOffering(Base):
    """A concrete meal service a hotel runs: what is served, when, where, in which meal plans."""

    __tablename__ = "hotel_meal_offerings"
    __table_args__ = (
        UniqueConstraint("property_id", "meal_type", "name", name="uq_hotel_meal_offering"),
        CheckConstraint("meal_type IN (" + ",".join(f"'{m}'" for m in MEAL_TYPES) + ")", name="ck_hotel_meal_offering_type"),
        CheckConstraint("service_style IN (" + ",".join(f"'{m}'" for m in SERVICE_STYLES) + ")", name="ck_hotel_meal_offering_style"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_meal_offering_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False, index=True)
    restaurant_id: Mapped[int | None] = mapped_column(ForeignKey("hotel_restaurants.id", ondelete="SET NULL"))
    meal_type: Mapped[str] = mapped_column(String(30), nullable=False)
    service_style: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    serving_hours: Mapped[str | None] = mapped_column(String(60))
    serving_days: Mapped[str | None] = mapped_column(String(60))
    menu_highlights: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    menu_highlights_ar: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    dietary_tags: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    included_in_plans: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)   # meal plan codes
    additional_charge: Mapped[bool | None] = mapped_column(Boolean)
    reservation_required: Mapped[bool | None] = mapped_column(Boolean)
    age_note: Mapped[str | None] = mapped_column(Text)
    age_note_ar: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty")
    restaurant = relationship("HotelRestaurant")
