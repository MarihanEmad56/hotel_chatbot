"""expand hotel data for concierge samples and official replacement

Revision ID: b714c2d93a10
Revises: 4769306bdeb9
Create Date: 2026-11-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "b714c2d93a10"
down_revision: Union[str, Sequence[str], None] = "4769306bdeb9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "hotel_contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_type", sa.String(30), nullable=False),
        sa.Column("label", sa.String(100)),
        sa.Column("contact_value", sa.String(500), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "contact_type", "contact_value", name="uq_hotel_contact_value"),
        sa.CheckConstraint("contact_type IN ('PHONE','EMAIL','WEBSITE','WHATSAPP','OTHER')", name="ck_hotel_contact_type"),
        sa.CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_contact_data_status"),
    )
    op.create_index("ix_hotel_contacts_property_id", "hotel_contacts", ["property_id"])
    op.execute("""
        INSERT INTO hotel_contacts (property_id, contact_type, label, contact_value, is_primary, data_status)
        SELECT id, 'PHONE', 'Seed contact; not officially verified', phone, true, 'SAMPLE'
        FROM hotel_properties WHERE phone IS NOT NULL
    """)
    op.execute("""
        INSERT INTO hotel_contacts (property_id, contact_type, label, contact_value, is_primary, data_status)
        SELECT id, 'EMAIL', 'Seed contact; not officially verified', email, true, 'SAMPLE'
        FROM hotel_properties WHERE email IS NOT NULL
    """)
    op.execute("UPDATE hotel_properties SET phone = NULL, email = NULL")

    op.add_column("hotel_properties", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))
    op.add_column("hotel_properties", sa.Column("official_website_url", sa.String(500), nullable=True))
    op.create_check_constraint("ck_hotel_property_data_status", "hotel_properties", "data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')")

    op.create_table(
        "hotel_profiles",
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("hotel_category", sa.String(80)),
        sa.Column("star_rating", sa.SmallInteger()),
        sa.Column("highlights", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("check_in_time", sa.Time()),
        sa.Column("check_out_time", sa.Time()),
        sa.Column("reception_hours", sa.String(100)),
        sa.Column("accessibility_information", sa.Text()),
        sa.Column("service_information", sa.Text()),
        sa.Column("website_url", sa.String(500)),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.CheckConstraint("star_rating IS NULL OR star_rating BETWEEN 1 AND 5", name="ck_hotel_profile_star_rating"),
        sa.CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_profile_data_status"),
    )

    op.add_column("hotel_facilities", sa.Column("category", sa.String(80)))
    op.add_column("hotel_facilities", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))
    op.add_column("hotel_property_facilities", sa.Column("location", sa.String(150)))
    op.add_column("hotel_property_facilities", sa.Column("operating_hours", postgresql.JSONB()))
    op.add_column("hotel_property_facilities", sa.Column("reservation_required", sa.Boolean()))
    op.add_column("hotel_property_facilities", sa.Column("additional_charge", sa.Boolean()))
    op.add_column("hotel_property_facilities", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))

    op.add_column("room_types", sa.Column("bathroom_count", sa.SmallInteger()))
    op.add_column("room_types", sa.Column("max_occupancy", sa.SmallInteger()))
    op.add_column("room_types", sa.Column("has_living_area", sa.Boolean()))
    op.add_column("room_types", sa.Column("has_dining_area", sa.Boolean()))
    op.add_column("room_types", sa.Column("has_kitchenette", sa.Boolean()))
    op.add_column("room_types", sa.Column("has_private_pool", sa.Boolean()))
    op.add_column("room_types", sa.Column("smoking_policy", sa.String(80)))
    op.add_column("room_types", sa.Column("accessibility_information", sa.Text()))
    op.add_column("room_types", sa.Column("included_services", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("room_types", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))
    op.alter_column("room_types", "has_balcony", existing_type=sa.Boolean(), nullable=True, server_default=None)
    op.alter_column("room_types", "has_terrace", existing_type=sa.Boolean(), nullable=True, server_default=None)
    op.execute("UPDATE room_types SET has_balcony = NULL, has_terrace = NULL WHERE description ILIKE '%DEMO DATA%'")
    op.create_check_constraint("ck_room_type_data_status", "room_types", "data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')")
    op.create_check_constraint("ck_room_type_max_occupancy", "room_types", "max_occupancy IS NULL OR max_occupancy >= max_adults")
    op.create_check_constraint("ck_room_type_bathrooms", "room_types", "bathroom_count IS NULL OR bathroom_count > 0")

    op.add_column("room_features", sa.Column("category", sa.String(80)))
    op.add_column("room_features", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))
    op.add_column("room_type_features", sa.Column("conditions", sa.Text()))
    op.add_column("room_type_features", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))

    op.add_column("rate_plans", sa.Column("minimum_stay_nights", sa.SmallInteger(), nullable=False, server_default="1"))
    op.add_column("rate_plans", sa.Column("maximum_occupancy", sa.SmallInteger()))
    op.add_column("rate_plans", sa.Column("included_services", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("rate_plans", sa.Column("conditions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("rate_plans", sa.Column("modification_policy", sa.Text()))
    op.add_column("rate_plans", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))
    op.add_column("daily_rates", sa.Column("season_code", sa.String(40)))
    op.add_column("daily_rates", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))
    op.add_column("inventory", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))
    op.add_column("promotions", sa.Column("minimum_stay_nights", sa.SmallInteger()))
    op.add_column("promotions", sa.Column("exclusions", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("promotions", sa.Column("combinable", sa.Boolean()))
    op.add_column("promotions", sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"))

    op.create_table(
        "hotel_restaurants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(150), nullable=False),
        sa.Column("venue_type", sa.String(50), nullable=False),
        sa.Column("cuisine", sa.String(100)),
        sa.Column("description", sa.Text()),
        sa.Column("location", sa.String(150)),
        sa.Column("operating_hours", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("meal_periods", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("reservation_required", sa.Boolean()),
        sa.Column("additional_charge", sa.Boolean()),
        sa.Column("dress_code", sa.String(150)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "name", name="uq_hotel_restaurant_name"),
        sa.CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_restaurant_data_status"),
    )
    op.create_index("ix_hotel_restaurants_property_id", "hotel_restaurants", ["property_id"])

    op.create_table(
        "hotel_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=False),
        sa.Column("policy_type", sa.String(50), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("conditions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("valid_from", sa.Date()),
        sa.Column("valid_to", sa.Date()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "policy_type", "title", name="uq_hotel_policy_title"),
        sa.CheckConstraint("valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from", name="ck_hotel_policy_date_range"),
        sa.CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_policy_data_status"),
    )
    op.create_index("ix_hotel_policies_property_type", "hotel_policies", ["property_id", "policy_type"])

    op.create_table(
        "hotel_faqs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_id", sa.Integer(), sa.ForeignKey("hotel_properties.id", ondelete="CASCADE"), nullable=True),
        sa.Column("language", sa.String(5), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("data_status", sa.String(20), nullable=False, server_default="SAMPLE"),
        sa.UniqueConstraint("property_id", "language", "question", name="uq_hotel_faq_question"),
        sa.CheckConstraint("language IN ('en','ar')", name="ck_hotel_faq_language"),
        sa.CheckConstraint("data_status IN ('SAMPLE','VERIFIED','UNVERIFIED')", name="ck_hotel_faq_data_status"),
    )
    op.create_index("ix_hotel_faqs_property_category", "hotel_faqs", ["property_id", "category"])


def downgrade() -> None:
    # Restore legacy contact columns from the preserved contact rows before
    # removing the normalized contact table.
    op.execute("""
        UPDATE hotel_properties hp SET phone = c.contact_value
        FROM hotel_contacts c WHERE c.property_id = hp.id AND c.contact_type = 'PHONE'
        AND c.label = 'Seed contact; not officially verified'
    """)
    op.execute("""
        UPDATE hotel_properties hp SET email = c.contact_value
        FROM hotel_contacts c WHERE c.property_id = hp.id AND c.contact_type = 'EMAIL'
        AND c.label = 'Seed contact; not officially verified'
    """)
    op.drop_index("ix_hotel_faqs_property_category", table_name="hotel_faqs")
    op.drop_table("hotel_faqs")
    op.drop_index("ix_hotel_policies_property_type", table_name="hotel_policies")
    op.drop_table("hotel_policies")
    op.drop_index("ix_hotel_restaurants_property_id", table_name="hotel_restaurants")
    op.drop_table("hotel_restaurants")
    op.drop_constraint("ck_room_type_bathrooms", "room_types", type_="check")
    op.drop_constraint("ck_room_type_max_occupancy", "room_types", type_="check")
    op.drop_constraint("ck_room_type_data_status", "room_types", type_="check")
    for table, columns in {
        "hotel_properties": ["official_website_url", "data_status"],
        "hotel_facilities": ["category", "data_status"],
        "hotel_property_facilities": ["location", "operating_hours", "reservation_required", "additional_charge", "data_status"],
        "room_types": ["bathroom_count", "max_occupancy", "has_living_area", "has_dining_area", "has_kitchenette", "has_private_pool", "smoking_policy", "accessibility_information", "included_services", "data_status"],
        "room_features": ["category", "data_status"],
        "room_type_features": ["conditions", "data_status"],
        "rate_plans": ["minimum_stay_nights", "maximum_occupancy", "included_services", "conditions", "modification_policy", "data_status"],
        "daily_rates": ["season_code", "data_status"],
        "inventory": ["data_status"],
        "promotions": ["minimum_stay_nights", "exclusions", "combinable", "data_status"],
    }.items():
        for column in reversed(columns):
            op.drop_column(table, column)
    op.alter_column("room_types", "has_balcony", existing_type=sa.Boolean(), nullable=False, server_default=sa.false())
    op.alter_column("room_types", "has_terrace", existing_type=sa.Boolean(), nullable=False, server_default=sa.false())
    op.drop_constraint("ck_hotel_property_data_status", "hotel_properties", type_="check")
    op.drop_table("hotel_profiles")
    op.drop_index("ix_hotel_contacts_property_id", table_name="hotel_contacts")
    op.drop_table("hotel_contacts")
