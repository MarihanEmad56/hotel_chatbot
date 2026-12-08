"""store sourced unit counts by room type

Revision ID: d6f8a0b2c4e1
Revises: 0972c83492f6
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d6f8a0b2c4e1"
down_revision: Union[str, Sequence[str], None] = "0972c83492f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("room_types", sa.Column("reported_unit_count", sa.Integer(), nullable=True))
    op.add_column("room_types", sa.Column("unit_count_source", sa.String(1000), nullable=True))
    op.add_column("room_types", sa.Column("unit_count_data_status", sa.String(20), nullable=True))
    op.add_column("room_types", sa.Column("unit_count_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_room_type_reported_unit_count_non_negative",
        "room_types",
        "reported_unit_count IS NULL OR reported_unit_count >= 0",
    )
    op.create_check_constraint(
        "ck_room_type_unit_count_provenance",
        "room_types",
        "reported_unit_count IS NULL OR (unit_count_source IS NOT NULL AND unit_count_data_status IN ('SAMPLE', 'VERIFIED', 'UNVERIFIED') AND unit_count_verified_at IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_room_type_unit_count_provenance", "room_types", type_="check")
    op.drop_constraint("ck_room_type_reported_unit_count_non_negative", "room_types", type_="check")
    op.drop_column("room_types", "unit_count_verified_at")
    op.drop_column("room_types", "unit_count_data_status")
    op.drop_column("room_types", "unit_count_source")
    op.drop_column("room_types", "reported_unit_count")
