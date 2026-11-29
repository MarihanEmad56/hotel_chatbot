from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class HotelFAQ(Base):
    __tablename__ = "hotel_faqs"
    __table_args__ = (
        UniqueConstraint("property_id", "language", "question", name="uq_hotel_faq_question"),
        Index("ix_hotel_faqs_property_category", "property_id", "category"),
        CheckConstraint("language IN ('en','ar')", name="ck_hotel_faq_language"),
        CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_faq_data_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    property_id: Mapped[int | None] = mapped_column(ForeignKey("hotel_properties.id", ondelete="CASCADE"))
    language: Mapped[str] = mapped_column(String(5), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    hotel = relationship("HotelProperty", back_populates="faqs")
