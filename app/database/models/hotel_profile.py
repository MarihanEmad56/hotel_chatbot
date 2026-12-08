from datetime import time

from sqlalchemy import CheckConstraint, ForeignKey, SmallInteger, String, Text, Time
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelProfile(Base):
    __tablename__ = "hotel_profiles"
    __table_args__ = (
        CheckConstraint("star_rating IS NULL OR star_rating BETWEEN 1 AND 5", name="ck_hotel_profile_star_rating"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_profile_data_status"),
    )

    property_id: Mapped[int] = mapped_column(ForeignKey("hotel_properties.id", ondelete="CASCADE"), primary_key=True)
    description: Mapped[str | None] = mapped_column(Text)
    hotel_category: Mapped[str | None] = mapped_column(String(80))
    star_rating: Mapped[int | None] = mapped_column(SmallInteger)
    highlights: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    description_ar: Mapped[str | None] = mapped_column(Text)
    highlights_ar: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    check_in_time: Mapped[time | None] = mapped_column(Time)
    check_out_time: Mapped[time | None] = mapped_column(Time)
    reception_hours: Mapped[str | None] = mapped_column(String(100))
    accessibility_information: Mapped[str | None] = mapped_column(Text)
    service_information: Mapped[str | None] = mapped_column(Text)
    website_url: Mapped[str | None] = mapped_column(String(500))
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty", back_populates="profile")
