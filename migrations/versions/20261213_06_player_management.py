"""Add player ban state and management query indexes.

Revision ID: 20261213_06
Revises: 20261213_05
"""

import sqlalchemy as sa
from alembic import op

revision = "20261213_06"
down_revision = "20261213_05"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("players") as batch_op:
        batch_op.add_column(sa.Column("banned_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("ban_reason", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "banned_by",
                sa.Uuid(as_uuid=True),
                sa.ForeignKey(
                    "admin_users.id",
                    ondelete="SET NULL",
                    name="fk_players_banned_by_admin_users",
                ),
                nullable=True,
            )
        )
    op.create_index("ix_players_banned_by", "players", ["banned_by"])
    op.create_index("ix_players_created_at", "players", ["created_at"])
    op.create_index("ix_players_updated_at", "players", ["updated_at"])
    op.create_index("ix_players_registered_at", "players", ["registered_at"])
    op.create_index("ix_players_status_registered_at", "players", ["status", "registered_at"])


def downgrade() -> None:
    op.drop_index("ix_players_status_registered_at", table_name="players")
    op.drop_index("ix_players_registered_at", table_name="players")
    op.drop_index("ix_players_updated_at", table_name="players")
    op.drop_index("ix_players_created_at", table_name="players")
    op.drop_index("ix_players_banned_by", table_name="players")
    with op.batch_alter_table("players") as batch_op:
        batch_op.drop_column("banned_by")
        batch_op.drop_column("ban_reason")
        batch_op.drop_column("banned_at")
