
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class RoomType(Base):
    __tablename__ = "room_types"

    __table_args__ = (
        UniqueConstraint(
            "property_id",
            "name",
            name="uq_room_type_property_name",
        ),
        CheckConstraint(
            "max_adults > 0",
            name="ck_room_type_max_adults_positive",
        ),
        CheckConstraint(
            "max_children >= 0",
            name="ck_room_type_max_children_non_negative",
        ),
        CheckConstraint(
            "room_size_sqm IS NULL OR room_size_sqm > 0",
            name="ck_room_type_room_size_positive",
        ),
        CheckConstraint(
            "reported_unit_count IS NULL OR reported_unit_count >= 0",
            name="ck_room_type_reported_unit_count_non_negative",
        ),
        CheckConstraint(
            "reported_unit_count IS NULL OR (unit_count_source IS NOT NULL AND unit_count_data_status IN ('SAMPLE', 'VERIFIED', 'UNVERIFIED') AND unit_count_verified_at IS NOT NULL)",
            name="ck_room_type_unit_count_provenance",
        ),
        CheckConstraint(
            "base_price IS NULL OR (base_price > 0 AND base_price_currency_code = 'EGP' AND base_price_source IS NOT NULL AND base_price_data_status IN ('SAMPLE', 'VERIFIED') AND base_price_verified_at IS NOT NULL)",
            name="ck_room_type_base_price_provenance",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    property_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_properties.id"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)

    # Optional bilingual enrichment. Existing records remain intact and
    # unknown translations/specifications stay NULL rather than being guessed.
    name_ar: Mapped[str | None] = mapped_column(String(150), nullable=True)

    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_ar: Mapped[str | None] = mapped_column(Text, nullable=True)
    comparison_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    comparison_description_ar: Mapped[str | None] = mapped_column(Text, nullable=True)
    pool_access_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    pool_access_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    pool_access_details_ar: Mapped[str | None] = mapped_column(Text, nullable=True)
    indoor_amenities: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    outdoor_amenities: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    family_features: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    distinguishing_features: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    data_source_reference: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Published number of units of this type. This is a hotel-reported aggregate,
    # not a set of invented HotelRoom identifiers or date-bound availability.
    reported_unit_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit_count_source: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    unit_count_data_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    unit_count_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Customer-facing, date-independent base price. Only verified values belong
    # here; seasonal offers can be modeled separately without altering it.
    base_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    base_price_currency_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    base_price_source: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    base_price_data_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    base_price_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    accommodation_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="ROOM",
    )

    room_category: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    bedroom_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    max_adults: Mapped[int] = mapped_column(Integer, nullable=False)

    max_children: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    room_size_sqm: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 2),
        nullable=True,
    )

    bed_type: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    view_type: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    has_balcony: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    has_terrace: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    bathroom_count: Mapped[int | None] = mapped_column(SmallInteger)
    max_occupancy: Mapped[int | None] = mapped_column(SmallInteger)
    has_living_area: Mapped[bool | None] = mapped_column(Boolean)
    has_dining_area: Mapped[bool | None] = mapped_column(Boolean)
    has_kitchenette: Mapped[bool | None] = mapped_column(Boolean)
    has_private_pool: Mapped[bool | None] = mapped_column(Boolean)
    smoking_policy: Mapped[str | None] = mapped_column(String(80))
    accessibility_information: Mapped[str | None] = mapped_column(Text)
    included_services: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    property = relationship(
        "HotelProperty",
        back_populates="room_types",
    )

    rate_plans = relationship(
        "RatePlan",
        back_populates="room_type",
    )

    inventory_records = relationship(
        "Inventory",
        back_populates="room_type",
    )

    promotion_links = relationship(
        "PromotionRoomType",
        back_populates="room_type",
    )

    feature_links = relationship(
        "RoomTypeFeature",
        back_populates="room_type",
        cascade="all, delete-orphan",
    )
