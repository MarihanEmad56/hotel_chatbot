
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelProperty(Base):
    __tablename__ = "hotel_properties"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    brand_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_brands.id"),
        nullable=False,
        index=True,
    )

    city_id: Mapped[int] = mapped_column(
        ForeignKey("cities.id"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    address: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    latitude: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    longitude: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 7),
        nullable=True,
    )

    google_maps_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    phone: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    email: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    official_website_url: Mapped[str | None] = mapped_column(String(500))

    data_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="SAMPLE", server_default="SAMPLE"
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    brand = relationship(
        "HotelBrand",
        back_populates="properties",
    )

    city = relationship(
        "City",
        back_populates="properties",
    )

    room_types = relationship(
        "RoomType",
        back_populates="property",
    )

    facility_links = relationship(
        "HotelPropertyFacility",
        back_populates="hotel",
        cascade="all, delete-orphan",
    )

    profile = relationship("HotelProfile", back_populates="hotel", uselist=False, cascade="all, delete-orphan")
    contacts = relationship("HotelContact", back_populates="hotel", cascade="all, delete-orphan")
    restaurants = relationship("HotelRestaurant", back_populates="hotel", cascade="all, delete-orphan")
    policies = relationship("HotelPolicy", back_populates="hotel", cascade="all, delete-orphan")
    faqs = relationship("HotelFAQ", back_populates="hotel", cascade="all, delete-orphan")
    airports = relationship("HotelAirport", back_populates="hotel", cascade="all, delete-orphan", order_by="HotelAirport.id")
    meal_plans = relationship("HotelMealPlan", back_populates="hotel", cascade="all, delete-orphan", order_by="HotelMealPlan.id")
    rooms = relationship("HotelRoom", back_populates="hotel", cascade="all, delete-orphan")
