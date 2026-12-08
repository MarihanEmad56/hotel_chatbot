from sqlalchemy import (
    Boolean,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelFacility(Base):
    __tablename__ = "hotel_facilities"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    code: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        unique=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    category: Mapped[str | None] = mapped_column(String(80))
    name_ar: Mapped[str | None] = mapped_column(String(150))
    description_ar: Mapped[str | None] = mapped_column(Text)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    hotel_links = relationship(
        "HotelPropertyFacility",
        back_populates="facility",
        cascade="all, delete-orphan",
    )
