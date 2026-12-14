"""Create item and currency catalog definitions.

Revision ID: 20261214_07
Revises: 20261213_06
"""

import sqlalchemy as sa
from alembic import op

revision = "20261214_07"
down_revision = "20261213_06"
branch_labels = None
depends_on = None


def _create_catalog_table(table_name: str, unique_name: str, index_name: str) -> None:
    op.create_table(
        table_name,
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code", name=unique_name),
    )
    op.create_index(index_name, table_name, ["is_active"], unique=False)


def upgrade() -> None:
    _create_catalog_table(
        "item_definitions", "uq_item_definitions_code", "ix_item_definitions_is_active"
    )
    _create_catalog_table(
        "currency_definitions", "uq_currency_definitions_code", "ix_currency_definitions_is_active"
    )


def downgrade() -> None:
    op.drop_index("ix_currency_definitions_is_active", table_name="currency_definitions")
    op.drop_table("currency_definitions")
    op.drop_index("ix_item_definitions_is_active", table_name="item_definitions")
    op.drop_table("item_definitions")
