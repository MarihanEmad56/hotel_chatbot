"""add Arabic names and explanations for room features and hotel facilities

Revision ID: b2d4f6a8c0e1
Revises: ee5175a3741b
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b2d4f6a8c0e1"
down_revision: Union[str, Sequence[str], None] = "ee5175a3741b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("room_features", "hotel_facilities"):
        op.add_column(table, sa.Column("name_ar", sa.String(150), nullable=True))
        op.add_column(table, sa.Column("description_ar", sa.Text(), nullable=True))


def downgrade() -> None:
    for table in ("hotel_facilities", "room_features"):
        op.drop_column(table, "description_ar")
        op.drop_column(table, "name_ar")
