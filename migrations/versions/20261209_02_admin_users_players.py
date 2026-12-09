"""Add game administration users and players.

Revision ID: 20261209_02
Revises: 20261209_01
"""

import sqlalchemy as sa
from alembic import op

revision = "20261209_02"
down_revision = "20261209_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_users",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_admin_users_email"),
        sa.UniqueConstraint("username", name="uq_admin_users_username"),
    )
    op.create_table(
        "players",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("player_code", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("nickname", sa.String(length=100), nullable=False),
        sa.Column("level", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False
        ),
        sa.Column(
            "registered_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("level >= 1", name="ck_players_level_min_1"),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'banned')", name="ck_players_status_allowed"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("player_code", name="uq_players_player_code"),
    )


def downgrade() -> None:
    op.drop_table("players")
    op.drop_table("admin_users")
