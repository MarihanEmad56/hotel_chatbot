from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelMealPlan(Base):
    """What a meal basis (breakfast, half board, ...) actually includes at one hotel."""

    __tablename__ = "hotel_meal_plans"
    __table_args__ = (
        UniqueConstraint("property_id", "meal_plan_code", name="uq_hotel_meal_plan_code"),
        CheckConstraint(
            "meal_plan_code IN ('ROOM_ONLY','BREAKFAST','HALF_BOARD','FULL_BOARD','ALL_INCLUSIVE')",
            name="ck_hotel_meal_plan_code",
        ),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_meal_plan_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    meal_plan_code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    meals_included: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)      # ["breakfast", "dinner"]
    beverages_included: Mapped[str | None] = mapped_column(Text)
    meal_times: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)          # {"breakfast": "07:00-10:30"}
    restaurants_access: Mapped[str | None] = mapped_column(Text)
    children_policy: Mapped[str | None] = mapped_column(Text)
    dietary_options: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)     # ["vegetarian", "halal"]
    not_included: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    beverages_included_ar: Mapped[str | None] = mapped_column(Text)
    restaurants_access_ar: Mapped[str | None] = mapped_column(Text)
    children_policy_ar: Mapped[str | None] = mapped_column(Text)
    dietary_options_ar: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    not_included_ar: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty", back_populates="meal_plans")
