from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, Numeric, SmallInteger, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelAirport(Base):
    """An airport a guest may arrive through, with its distance to one hotel."""

    __tablename__ = "hotel_airports"
    __table_args__ = (
        UniqueConstraint("property_id", "iata_code", name="uq_hotel_airport_iata"),
        CheckConstraint("distance_km IS NULL OR distance_km > 0", name="ck_hotel_airport_distance"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_airport_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    name_ar: Mapped[str | None] = mapped_column(String(150))
    iata_code: Mapped[str] = mapped_column(String(3), nullable=False)
    distance_km: Mapped[Decimal | None] = mapped_column(Numeric(6, 1))
    drive_time_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    notes_ar: Mapped[str | None] = mapped_column(Text)
    taxi_fare_min: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    taxi_fare_max: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty", back_populates="airports")
    transfer_options = relationship(
        "HotelTransferOption", back_populates="airport", cascade="all, delete-orphan",
        order_by="HotelTransferOption.id",
    )


class HotelTransferOption(Base):
    """A way to get from an airport to the hotel (private car, shuttle, ...)."""

    __tablename__ = "hotel_transfer_options"
    __table_args__ = (
        UniqueConstraint("airport_id", "vehicle_type", name="uq_hotel_transfer_vehicle"),
        CheckConstraint("pricing_basis IN ('PER_VEHICLE','PER_PERSON','INCLUDED')", name="ck_hotel_transfer_pricing_basis"),
        CheckConstraint("price_amount IS NULL OR price_amount >= 0", name="ck_hotel_transfer_price"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_transfer_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    airport_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_airports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    vehicle_type: Mapped[str] = mapped_column(String(50), nullable=False)       # PRIVATE_CAR, MINIVAN, SHARED_SHUTTLE, VIP
    passenger_capacity: Mapped[int | None] = mapped_column(SmallInteger)
    luggage_capacity: Mapped[str | None] = mapped_column(String(100))
    price_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    pricing_basis: Mapped[str] = mapped_column(String(20), nullable=False, default="PER_VEHICLE")
    one_way: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    advance_notice_hours: Mapped[int | None] = mapped_column(SmallInteger)
    available_24h: Mapped[bool | None] = mapped_column(Boolean)
    meet_and_greet: Mapped[bool | None] = mapped_column(Boolean)
    child_seat_on_request: Mapped[bool | None] = mapped_column(Boolean)
    notes: Mapped[str | None] = mapped_column(Text)
    vehicle_name_ar: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    description_ar: Mapped[str | None] = mapped_column(Text)
    round_trip_price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    free_waiting_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    night_surcharge_percent: Mapped[int | None] = mapped_column(SmallInteger)
    night_surcharge_hours: Mapped[str | None] = mapped_column(String(20))
    flight_tracking: Mapped[bool | None] = mapped_column(Boolean)
    meeting_point: Mapped[str | None] = mapped_column(Text)
    meeting_point_ar: Mapped[str | None] = mapped_column(Text)
    cancellation_policy: Mapped[str | None] = mapped_column(Text)
    cancellation_policy_ar: Mapped[str | None] = mapped_column(Text)
    booking_instructions: Mapped[str | None] = mapped_column(Text)
    booking_instructions_ar: Mapped[str | None] = mapped_column(Text)
    departure_lead_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    payment_methods: Mapped[str | None] = mapped_column(String(200))
    payment_methods_ar: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    airport = relationship("HotelAirport", back_populates="transfer_options")
