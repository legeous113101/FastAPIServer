"""Baseline the existing documents table without replacing user data.

Revision ID: 20261209_01
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "20261209_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The original application created this table with create_all(). Keep an
    # existing table and its rows; create it only for a clean installation.
    if "documents" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "documents",
            sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
            sa.Column("title", sa.String(length=200), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_documents_title", "documents", ["title"], unique=False)


def downgrade() -> None:
    # The baseline predates migration tracking for local data; retain its rows.
    pass
