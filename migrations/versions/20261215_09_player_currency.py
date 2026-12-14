"""Add player currency balances and immutable transaction ledger.

Revision ID: 20261215_09
Revises: 20261215_08
"""

import sqlalchemy as sa
from alembic import op

revision = "20261215_09"
down_revision = "20261215_08"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "player_currencies",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("player_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("currency_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("balance", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("balance >= 0", name="ck_player_currencies_balance_nonnegative"),
        sa.ForeignKeyConstraint(
            ["currency_id"],
            ["currency_definitions.id"],
            name="fk_player_currencies_currency",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["player_id"], ["players.id"], name="fk_player_currencies_player", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "player_id", "currency_id", name="uq_player_currencies_player_currency"
        ),
    )
    op.create_index("ix_player_currencies_currency_id", "player_currencies", ["currency_id"])

    op.create_table(
        "currency_transactions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("operation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("player_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("currency_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transaction_type", sa.String(length=16), nullable=False),
        sa.Column("amount_delta", sa.BigInteger(), nullable=False),
        sa.Column("balance_before", sa.BigInteger(), nullable=False),
        sa.Column("balance_after", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("operator_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "transaction_type IN ('grant', 'consume', 'adjust')",
            name="ck_currency_transactions_type_allowed",
        ),
        sa.CheckConstraint("amount_delta <> 0", name="ck_currency_transactions_delta_nonzero"),
        sa.CheckConstraint(
            "balance_before >= 0", name="ck_currency_transactions_before_nonnegative"
        ),
        sa.CheckConstraint("balance_after >= 0", name="ck_currency_transactions_after_nonnegative"),
        sa.CheckConstraint(
            "balance_after = balance_before + amount_delta",
            name="ck_currency_transactions_balance_equation",
        ),
        sa.CheckConstraint(
            "transaction_type != 'grant' OR amount_delta > 0",
            name="ck_currency_transactions_grant_positive",
        ),
        sa.CheckConstraint(
            "transaction_type != 'consume' OR amount_delta < 0",
            name="ck_currency_transactions_consume_negative",
        ),
        sa.ForeignKeyConstraint(
            ["currency_id"],
            ["currency_definitions.id"],
            name="fk_currency_transactions_currency",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["admin_users.id"],
            name="fk_currency_transactions_operator",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["player_id"],
            ["players.id"],
            name="fk_currency_transactions_player",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("operation_id", name="uq_currency_transactions_operation_id"),
    )
    op.create_index(
        "ix_currency_transactions_player_created",
        "currency_transactions",
        ["player_id", "created_at"],
    )
    op.create_index(
        "ix_currency_transactions_currency_id", "currency_transactions", ["currency_id"]
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE FUNCTION prevent_currency_transaction_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'currency transactions are append-only';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_currency_transactions_append_only
            BEFORE UPDATE OR DELETE ON currency_transactions
            FOR EACH ROW EXECUTE FUNCTION prevent_currency_transaction_mutation();
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER trg_currency_transactions_append_only ON currency_transactions")
        op.execute("DROP FUNCTION prevent_currency_transaction_mutation()")
    op.drop_index("ix_currency_transactions_currency_id", table_name="currency_transactions")
    op.drop_index("ix_currency_transactions_player_created", table_name="currency_transactions")
    op.drop_table("currency_transactions")
    op.drop_index("ix_player_currencies_currency_id", table_name="player_currencies")
    op.drop_table("player_currencies")
