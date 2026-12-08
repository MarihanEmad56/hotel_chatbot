"""merge airport transfer and meal plan migrations

Revision ID: 0972c83492f6
Revises: c3e5a7b9d1f2, c8e2a4b6d0f1
Create Date: 2026-12-06 15:16:39.594618

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0972c83492f6'
down_revision: Union[str, Sequence[str], None] = ('c3e5a7b9d1f2', 'c8e2a4b6d0f1')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
