"""Add optional password hashes to existing admin users.

Revision ID: 20261210_03
Revises: 20261209_02
"""

import sqlalchemy as sa
from alembic import op

revision = "20261210_03"
down_revision = "20261209_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("admin_users", sa.Column("hashed_password", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("admin_users", "hashed_password")
