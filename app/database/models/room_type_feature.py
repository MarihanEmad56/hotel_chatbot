
from sqlalchemy import (
    Boolean,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class RoomTypeFeature(Base):
    __tablename__ = "room_type_features"

    __table_args__ = (
        UniqueConstraint(
            "room_type_id",
            "feature_id",
            name="uq_room_type_feature",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    room_type_id: Mapped[int] = mapped_column(
        ForeignKey("room_types.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    feature_id: Mapped[int] = mapped_column(
        ForeignKey("room_features.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    is_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    conditions: Mapped[str | None] = mapped_column(Text)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    room_type = relationship(
        "RoomType",
        back_populates="feature_links",
    )

    feature = relationship(
        "RoomFeature",
        back_populates="room_type_links",
    )
