from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, SmallInteger, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelRoom(Base):
    """One physical room (unit). A RoomType is the category; this is each real room of it."""

    __tablename__ = "hotel_rooms"
    __table_args__ = (
        UniqueConstraint("property_id", "room_number", name="uq_hotel_room_number"),
        CheckConstraint("status IN ('ACTIVE','OUT_OF_SERVICE','RENOVATION')", name="ck_hotel_room_status"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_room_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    room_type_id: Mapped[int] = mapped_column(
        ForeignKey("room_types.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    room_number: Mapped[str] = mapped_column(String(20), nullable=False)
    building: Mapped[str | None] = mapped_column(String(50))
    floor: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE")
    is_accessible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty", back_populates="rooms")
    room_type = relationship("RoomType")
