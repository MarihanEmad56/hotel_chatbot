"""add optional room and rate plan base price

Revision ID: c91b6a11e728
Revises: 8a6f17c09df1
Create Date: 2026-11-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c91b6a11e728"
down_revision: Union[str, Sequence[str], None] = "8a6f17c09df1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("rate_plans", sa.Column("base_price", sa.Numeric(12, 2), nullable=True))
    op.create_check_constraint(
        "ck_rate_plan_base_price_positive", "rate_plans",
        "base_price IS NULL OR base_price > 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_rate_plan_base_price_positive", "rate_plans", type_="check")
    op.drop_column("rate_plans", "base_price")
