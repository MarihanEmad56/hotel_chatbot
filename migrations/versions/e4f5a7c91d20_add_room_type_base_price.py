"""add a verified date-independent base price to room types

Revision ID: e4f5a7c91d20
Revises: d2a64f1b7c09
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4f5a7c91d20"
down_revision: Union[str, Sequence[str], None] = "d2a64f1b7c09"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("room_types", sa.Column("base_price", sa.Numeric(12, 2), nullable=True))
    op.add_column("room_types", sa.Column("base_price_currency_code", sa.String(3), nullable=True))
    op.add_column("room_types", sa.Column("base_price_source", sa.String(1000), nullable=True))
    op.add_column("room_types", sa.Column("base_price_data_status", sa.String(20), nullable=True))
    op.add_column("room_types", sa.Column("base_price_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_room_type_base_price_provenance",
        "room_types",
        "base_price IS NULL OR (base_price > 0 AND base_price_currency_code = 'EGP' AND base_price_source IS NOT NULL AND base_price_data_status IN ('SAMPLE', 'VERIFIED') AND base_price_verified_at IS NOT NULL)",
    )


def downgrade() -> None:
    # This only removes columns introduced by this revision; existing room data
    # and all rate-plan/date records remain untouched.
    op.drop_constraint("ck_room_type_base_price_provenance", "room_types", type_="check")
    op.drop_column("room_types", "base_price_verified_at")
    op.drop_column("room_types", "base_price_data_status")
    op.drop_column("room_types", "base_price_source")
    op.drop_column("room_types", "base_price_currency_code")
    op.drop_column("room_types", "base_price")
