"""record provenance for existing generated room samples

Revision ID: 8a6f17c09df1
Revises: ce48c99ab13d
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op


revision: str = "8a6f17c09df1"
down_revision: Union[str, Sequence[str], None] = "ce48c99ab13d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The local SAMPLE room attributes were produced by the project's sample
    # generator. Record that provenance without changing hotel facts or rows.
    op.execute(
        "UPDATE room_types SET data_source_reference = "
        "'SAMPLE_SEED:_room_specs; synthetic demo values, not official hotel data' "
        "WHERE data_status = 'SAMPLE' AND data_source_reference IS NULL"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE room_types SET data_source_reference = NULL "
        "WHERE data_source_reference = "
        "'SAMPLE_SEED:_room_specs; synthetic demo values, not official hotel data'"
    )
