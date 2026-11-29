
from sqlalchemy import (
    ForeignKey,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class PromotionRoomType(Base):
    __tablename__ = "promotion_room_types"

    __table_args__ = (
        UniqueConstraint(
            "promotion_id",
            "room_type_id",
            name="uq_promotion_room_type",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id"),
        nullable=False,
        index=True,
    )

    room_type_id: Mapped[int] = mapped_column(
        ForeignKey("room_types.id"),
        nullable=False,
        index=True,
    )

    promotion = relationship(
        "Promotion",
        back_populates="room_type_links",
    )

    room_type = relationship(
        "RoomType",
        back_populates="promotion_links",
    )
