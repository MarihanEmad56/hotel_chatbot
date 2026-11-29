"""track provenance for room-plan base prices

Revision ID: d2a64f1b7c09
Revises: c91b6a11e728
Create Date: 2026-11-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2a64f1b7c09"
down_revision: Union[str, Sequence[str], None] = "c91b6a11e728"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("rate_plans", sa.Column("base_price_currency_code", sa.String(3), nullable=True))
    op.add_column("rate_plans", sa.Column("base_price_source", sa.String(30), nullable=True))
    op.add_column("rate_plans", sa.Column("base_price_data_status", sa.String(20), nullable=True))
    op.add_column("rate_plans", sa.Column("base_price_created_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(sa.text("""
        UPDATE rate_plans
        SET base_price_currency_code = 'EGP',
            base_price_source = CASE WHEN upper(data_status) = 'VERIFIED' THEN 'DATABASE' ELSE 'DEFAULT_SAMPLE' END,
            base_price_data_status = upper(data_status),
            base_price_created_at = now()
        WHERE base_price IS NOT NULL
    """))
    op.create_check_constraint(
        "ck_rate_plan_base_price_provenance", "rate_plans",
        "base_price IS NULL OR (base_price_currency_code = 'EGP' AND base_price_source IS NOT NULL AND base_price_data_status IN ('SAMPLE', 'VERIFIED') AND base_price_created_at IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_rate_plan_base_price_provenance", "rate_plans", type_="check")
    op.drop_column("rate_plans", "base_price_created_at")
    op.drop_column("rate_plans", "base_price_data_status")
    op.drop_column("rate_plans", "base_price_source")
    op.drop_column("rate_plans", "base_price_currency_code")
