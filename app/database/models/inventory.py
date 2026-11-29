
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Inventory(Base):
    __tablename__ = "inventory"

    __table_args__ = (
        UniqueConstraint(
            "room_type_id",
            "inventory_date",
            name="uq_inventory_room_type_date",
        ),
        CheckConstraint(
            "total_rooms >= 0",
            name="ck_inventory_total_rooms_non_negative",
        ),
        CheckConstraint(
            "available_rooms >= 0",
            name="ck_inventory_available_rooms_non_negative",
        ),
        CheckConstraint(
            "available_rooms <= total_rooms",
            name="ck_inventory_available_not_exceed_total",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    room_type_id: Mapped[int] = mapped_column(
        ForeignKey("room_types.id"),
        nullable=False,
        index=True,
    )

    inventory_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )

    total_rooms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    available_rooms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    room_type = relationship(
        "RoomType",
        back_populates="inventory_records",
    )
