from sqlalchemy import (
    Boolean,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB

from app.database.base import Base


class HotelPropertyFacility(Base):
    __tablename__ = "hotel_property_facilities"

    __table_args__ = (
        UniqueConstraint(
            "property_id",
            "facility_id",
            name="uq_hotel_property_facility",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    property_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_properties.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    facility_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_facilities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    is_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    location: Mapped[str | None] = mapped_column(String(150))
    operating_hours: Mapped[dict | None] = mapped_column(JSONB)
    reservation_required: Mapped[bool | None] = mapped_column(Boolean)
    additional_charge: Mapped[bool | None] = mapped_column(Boolean)
    # Structured details (e.g. pool depth, age range) so the bot never has to guess them.
    attributes: Mapped[dict | None] = mapped_column(JSONB)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship(
        "HotelProperty",
        back_populates="facility_links",
    )

    facility = relationship(
        "HotelFacility",
        back_populates="hotel_links",
    )
