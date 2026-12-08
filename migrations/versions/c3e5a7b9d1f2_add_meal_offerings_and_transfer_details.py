"""add detailed meal offerings and richer airport-transfer data

Revision ID: c3e5a7b9d1f2
Revises: b2d4f6a8c0e1
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "c3e5a7b9d1f2"
down_revision: Union[str, Sequence[str], None] = "b2d4f6a8c0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TYPES = ("BREAKFAST", "LUNCH", "AFTERNOON_SNACKS", "DINNER", "LATE_NIGHT", "KIDS", "ROOM_SERVICE", "SPECIAL_DIET", "THEMED_NIGHTS")
STYLES = ("BUFFET", "A_LA_CARTE", "LIVE_COOKING", "SET_MENU", "THEMED_NIGHT", "ROOM_DELIVERY", "GRAB_AND_GO")


def upgrade() -> None:
    op.create_table(
        "hotel_meal_offerings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("restaurant_id", sa.Integer(), sa.ForeignKey("hotel_restaurants.id", ondelete="SET NULL")),
        sa.Column("meal_type", sa.String(30), nullable=False),
        sa.Column("service_style", sa.String(20), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("name_ar", sa.String(150)),
        sa.Column("description", sa.Text()),
        sa.Column("description_ar", sa.Text()),
        sa.Column("serving_hours", sa.String(60)),
        sa.Column("serving_days", sa.String(60)),
        sa.Column("menu_highlights", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("menu_highlights_ar", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("dietary_tags", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("included_in_plans", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("additional_charge", sa.Boolean()),
        sa.Column("reservation_required", sa.Boolean()),
        sa.Column("age_note", sa.Text()),
        sa.Column("age_note_ar", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "meal_type", "name", name="uq_hotel_meal_offering"),
        sa.CheckConstraint("meal_type IN (" + ",".join(f"'{m}'" for m in TYPES) + ")", name="ck_hotel_meal_offering_type"),
        sa.CheckConstraint("service_style IN (" + ",".join(f"'{m}'" for m in STYLES) + ")", name="ck_hotel_meal_offering_style"),
        sa.CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_meal_offering_data_status"),
    )
    op.create_index("ix_hotel_meal_offerings_property_id", "hotel_meal_offerings", ["property_id"])

    op.add_column("hotel_airports", sa.Column("notes_ar", sa.Text()))
    op.add_column("hotel_airports", sa.Column("taxi_fare_min", sa.Numeric(10, 2)))
    op.add_column("hotel_airports", sa.Column("taxi_fare_max", sa.Numeric(10, 2)))
    for name, type_ in (
        ("vehicle_name_ar", sa.String(80)), ("description", sa.Text()), ("description_ar", sa.Text()),
        ("round_trip_price", sa.Numeric(10, 2)), ("free_waiting_minutes", sa.SmallInteger()),
        ("night_surcharge_percent", sa.SmallInteger()), ("night_surcharge_hours", sa.String(20)),
        ("flight_tracking", sa.Boolean()), ("meeting_point", sa.Text()), ("meeting_point_ar", sa.Text()),
        ("cancellation_policy", sa.Text()), ("cancellation_policy_ar", sa.Text()),
        ("booking_instructions", sa.Text()), ("booking_instructions_ar", sa.Text()),
        ("departure_lead_minutes", sa.SmallInteger()), ("payment_methods", sa.String(200)), ("payment_methods_ar", sa.String(200)),
    ):
        op.add_column("hotel_transfer_options", sa.Column(name, type_))


def downgrade() -> None:
    for name in (
        "payment_methods_ar", "payment_methods", "departure_lead_minutes", "booking_instructions_ar", "booking_instructions",
        "cancellation_policy_ar", "cancellation_policy", "meeting_point_ar", "meeting_point", "flight_tracking",
        "night_surcharge_hours", "night_surcharge_percent", "free_waiting_minutes", "round_trip_price",
        "description_ar", "description", "vehicle_name_ar",
    ):
        op.drop_column("hotel_transfer_options", name)
    for name in ("taxi_fare_max", "taxi_fare_min", "notes_ar"):
        op.drop_column("hotel_airports", name)
    op.drop_table("hotel_meal_offerings")
