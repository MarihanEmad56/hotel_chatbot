from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelRestaurant(Base):
    __tablename__ = "hotel_restaurants"
    __table_args__ = (
        UniqueConstraint("property_id", "name", name="uq_hotel_restaurant_name"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_restaurant_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    venue_type: Mapped[str] = mapped_column(String(50), nullable=False)
    cuisine: Mapped[str | None] = mapped_column(String(100))
    venue_type_ar: Mapped[str | None] = mapped_column(String(80))
    cuisine_ar: Mapped[str | None] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(150))
    operating_hours: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    meal_periods: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    reservation_required: Mapped[bool | None] = mapped_column(Boolean)
    additional_charge: Mapped[bool | None] = mapped_column(Boolean)
    dress_code: Mapped[str | None] = mapped_column(String(150))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty", back_populates="restaurants")
