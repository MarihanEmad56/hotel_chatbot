"""add airports and transfers, meal plans, physical rooms and facility attributes

Revision ID: f7a2c4d9b1e3
Revises: e4f5a7c91d20
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "f7a2c4d9b1e3"
down_revision: Union[str, Sequence[str], None] = "e4f5a7c91d20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STATUS = "data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')"


def upgrade() -> None:
    op.add_column("hotel_property_facilities", sa.Column("attributes", postgresql.JSONB(), nullable=True))

    op.create_table(
        "hotel_airports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("name_ar", sa.String(150)),
        sa.Column("iata_code", sa.String(3), nullable=False),
        sa.Column("distance_km", sa.Numeric(6, 1)),
        sa.Column("drive_time_minutes", sa.SmallInteger()),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "iata_code", name="uq_hotel_airport_iata"),
        sa.CheckConstraint("distance_km IS NULL OR distance_km > 0", name="ck_hotel_airport_distance"),
        sa.CheckConstraint(STATUS, name="ck_hotel_airport_data_status"),
    )
    op.create_index("ix_hotel_airports_property_id", "hotel_airports", ["property_id"])

    op.create_table(
        "hotel_transfer_options",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("airport_id", sa.Integer(), sa.ForeignKey("hotel_airports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vehicle_type", sa.String(50), nullable=False),
        sa.Column("passenger_capacity", sa.SmallInteger()),
        sa.Column("luggage_capacity", sa.String(100)),
        sa.Column("price_amount", sa.Numeric(10, 2)),
        sa.Column("currency_code", sa.String(3)),
        sa.Column("pricing_basis", sa.String(20), nullable=False, server_default="PER_VEHICLE"),
        sa.Column("one_way", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("advance_notice_hours", sa.SmallInteger()),
        sa.Column("available_24h", sa.Boolean()),
        sa.Column("meet_and_greet", sa.Boolean()),
        sa.Column("child_seat_on_request", sa.Boolean()),
        sa.Column("notes", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("airport_id", "vehicle_type", name="uq_hotel_transfer_vehicle"),
        sa.CheckConstraint("pricing_basis IN ('PER_VEHICLE','PER_PERSON','INCLUDED')", name="ck_hotel_transfer_pricing_basis"),
        sa.CheckConstraint("price_amount IS NULL OR price_amount >= 0", name="ck_hotel_transfer_price"),
        sa.CheckConstraint(STATUS, name="ck_hotel_transfer_data_status"),
    )
    op.create_index("ix_hotel_transfer_options_airport_id", "hotel_transfer_options", ["airport_id"])

    op.create_table(
        "hotel_meal_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("meal_plan_code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_ar", sa.String(100)),
        sa.Column("description", sa.Text()),
        sa.Column("meals_included", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("beverages_included", sa.Text()),
        sa.Column("meal_times", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("restaurants_access", sa.Text()),
        sa.Column("children_policy", sa.Text()),
        sa.Column("dietary_options", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("not_included", sa.Text()),
        sa.Column("description_ar", sa.Text()),
        sa.Column("beverages_included_ar", sa.Text()),
        sa.Column("restaurants_access_ar", sa.Text()),
        sa.Column("children_policy_ar", sa.Text()),
        sa.Column("dietary_options_ar", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("not_included_ar", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "meal_plan_code", name="uq_hotel_meal_plan_code"),
        sa.CheckConstraint(
            "meal_plan_code IN ('ROOM_ONLY','BREAKFAST','HALF_BOARD','FULL_BOARD','ALL_INCLUSIVE')",
            name="ck_hotel_meal_plan_code",
        ),
        sa.CheckConstraint(STATUS, name="ck_hotel_meal_plan_data_status"),
    )
    op.create_index("ix_hotel_meal_plans_property_id", "hotel_meal_plans", ["property_id"])

    op.create_table(
        "hotel_rooms",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("room_type_id", sa.Integer(), sa.ForeignKey("room_types.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("room_number", sa.String(20), nullable=False),
        sa.Column("building", sa.String(50)),
        sa.Column("floor", sa.SmallInteger()),
        sa.Column("status", sa.String(20), nullable=False, server_default="ACTIVE"),
        sa.Column("is_accessible", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "room_number", name="uq_hotel_room_number"),
        sa.CheckConstraint("status IN ('ACTIVE','OUT_OF_SERVICE','RENOVATION')", name="ck_hotel_room_status"),
        sa.CheckConstraint(STATUS, name="ck_hotel_room_data_status"),
    )
    op.create_index("ix_hotel_rooms_property_id", "hotel_rooms", ["property_id"])
    op.create_index("ix_hotel_rooms_room_type_id", "hotel_rooms", ["room_type_id"])


def downgrade() -> None:
    op.drop_table("hotel_rooms")
    op.drop_table("hotel_meal_plans")
    op.drop_table("hotel_transfer_options")
    op.drop_table("hotel_airports")
    op.drop_column("hotel_property_facilities", "attributes")
