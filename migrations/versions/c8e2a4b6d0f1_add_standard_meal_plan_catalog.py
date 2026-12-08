"""add standard meal plan catalog independent of hotel availability

Revision ID: c8e2a4b6d0f1
Revises: b2d4f6a8c0e1
Create Date: 2026-12-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "c8e2a4b6d0f1"
down_revision: Union[str, Sequence[str], None] = "b2d4f6a8c0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "meal_plan_types",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("name_ar", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("description_ar", sa.Text(), nullable=False),
        sa.Column("included_meals", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("included_drinks", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("notes", sa.Text()),
        sa.UniqueConstraint("code", name="uq_meal_plan_types_code"),
    )


def downgrade() -> None:
    op.drop_table("meal_plan_types")
