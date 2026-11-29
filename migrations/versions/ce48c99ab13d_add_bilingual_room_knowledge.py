"""add bilingual room knowledge and provenance fields

Revision ID: ce48c99ab13d
Revises: b714c2d93a10
Create Date: 2026-11-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "ce48c99ab13d"
down_revision: Union[str, Sequence[str], None] = "b714c2d93a10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable text fields preserve the distinction between unknown and false.
    for name, type_ in (
        ("name_ar", sa.String(150)),
        ("description_ar", sa.Text()),
        ("comparison_description", sa.Text()),
        ("comparison_description_ar", sa.Text()),
        ("pool_access_details", sa.Text()),
        ("pool_access_details_ar", sa.Text()),
        ("data_source_reference", sa.String(1000)),
        ("verified_at", sa.DateTime(timezone=True)),
    ):
        op.add_column("room_types", sa.Column(name, type_, nullable=True))

    op.add_column(
        "room_types",
        sa.Column("pool_access_type", sa.String(30), nullable=True),
    )
    op.create_check_constraint(
        "ck_room_type_pool_access_type",
        "room_types",
        "pool_access_type IS NULL OR pool_access_type IN "
        "('NONE','PRIVATE_POOL','SWIM_UP_SHARED','SHARED_POOL_ACCESS')",
    )

    for name in (
        "indoor_amenities",
        "outdoor_amenities",
        "family_features",
        "distinguishing_features",
    ):
        op.add_column(
            "room_types",
            sa.Column(
                name,
                postgresql.JSONB(astext_type=sa.Text()),
                nullable=False,
                server_default=sa.text("'[]'::jsonb"),
            ),
        )


def downgrade() -> None:
    op.drop_constraint("ck_room_type_pool_access_type", "room_types", type_="check")
    for name in (
        "distinguishing_features",
        "family_features",
        "outdoor_amenities",
        "indoor_amenities",
        "pool_access_type",
        "verified_at",
        "data_source_reference",
        "pool_access_details_ar",
        "pool_access_details",
        "comparison_description_ar",
        "comparison_description",
        "description_ar",
        "name_ar",
    ):
        op.drop_column("room_types", name)
