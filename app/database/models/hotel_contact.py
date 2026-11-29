from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelContact(Base):
    __tablename__ = "hotel_contacts"
    __table_args__ = (
        UniqueConstraint("property_id", "contact_type", "contact_value", name="uq_hotel_contact_value"),
        CheckConstraint("contact_type IN ('PHONE','EMAIL','WEBSITE','WHATSAPP','OTHER')", name="ck_hotel_contact_type"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_contact_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_id: Mapped[int] = mapped_column(ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False, index=True)
    contact_type: Mapped[str] = mapped_column(String(30), nullable=False)
    label: Mapped[str | None] = mapped_column(String(100))
    contact_value: Mapped[str] = mapped_column(String(500), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty", back_populates="contacts")
