"""Add item stack rules and player inventory ledger.

Revision ID: 20261215_08
Revises: 20261214_07
"""

import sqlalchemy as sa
from alembic import op

revision = "20261215_08"
down_revision = "20261214_07"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("item_definitions") as batch_op:
        batch_op.add_column(
            sa.Column("is_stackable", sa.Boolean(), server_default=sa.text("true"), nullable=False)
        )
        batch_op.add_column(
            sa.Column("max_stack", sa.Integer(), server_default=sa.text("9999"), nullable=False)
        )
        batch_op.create_check_constraint("ck_item_definitions_max_stack_positive", "max_stack >= 1")
        batch_op.create_check_constraint(
            "ck_item_definitions_non_stackable_max_one", "is_stackable OR max_stack = 1"
        )

    op.create_table(
        "player_inventory",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("player_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("item_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("stack_index", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("stack_index >= 0", name="ck_player_inventory_stack_index_nonnegative"),
        sa.CheckConstraint("quantity >= 1", name="ck_player_inventory_quantity_positive"),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["item_definitions.id"],
            name="fk_player_inventory_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["player_id"], ["players.id"], name="fk_player_inventory_player", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "player_id", "item_id", "stack_index", name="uq_player_inventory_player_item_stack"
        ),
    )
    op.create_index("ix_player_inventory_item_id", "player_inventory", ["item_id"])

    op.create_table(
        "inventory_transactions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("operation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("player_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("item_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transaction_type", sa.String(length=16), nullable=False),
        sa.Column("quantity_delta", sa.Integer(), nullable=False),
        sa.Column("balance_before", sa.Integer(), nullable=False),
        sa.Column("balance_after", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("operator_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "transaction_type IN ('grant', 'remove', 'adjust')",
            name="ck_inventory_transactions_type_allowed",
        ),
        sa.CheckConstraint("quantity_delta <> 0", name="ck_inventory_transactions_delta_nonzero"),
        sa.CheckConstraint(
            "balance_before >= 0", name="ck_inventory_transactions_before_nonnegative"
        ),
        sa.CheckConstraint(
            "balance_after >= 0", name="ck_inventory_transactions_after_nonnegative"
        ),
        sa.CheckConstraint(
            "balance_after = balance_before + quantity_delta",
            name="ck_inventory_transactions_balance_equation",
        ),
        sa.CheckConstraint(
            "transaction_type != 'grant' OR quantity_delta > 0",
            name="ck_inventory_transactions_grant_positive",
        ),
        sa.CheckConstraint(
            "transaction_type != 'remove' OR quantity_delta < 0",
            name="ck_inventory_transactions_remove_negative",
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["item_definitions.id"],
            name="fk_inventory_transactions_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["admin_users.id"],
            name="fk_inventory_transactions_operator",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["player_id"],
            ["players.id"],
            name="fk_inventory_transactions_player",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("operation_id", name="uq_inventory_transactions_operation_id"),
    )
    op.create_index(
        "ix_inventory_transactions_player_created",
        "inventory_transactions",
        ["player_id", "created_at"],
    )
    op.create_index("ix_inventory_transactions_item_id", "inventory_transactions", ["item_id"])

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE FUNCTION prevent_inventory_transaction_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'inventory transactions are append-only';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER trg_inventory_transactions_append_only
            BEFORE UPDATE OR DELETE ON inventory_transactions
            FOR EACH ROW EXECUTE FUNCTION prevent_inventory_transaction_mutation();
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER trg_inventory_transactions_append_only ON inventory_transactions")
        op.execute("DROP FUNCTION prevent_inventory_transaction_mutation()")
    op.drop_index("ix_inventory_transactions_item_id", table_name="inventory_transactions")
    op.drop_index("ix_inventory_transactions_player_created", table_name="inventory_transactions")
    op.drop_table("inventory_transactions")
    op.drop_index("ix_player_inventory_item_id", table_name="player_inventory")
    op.drop_table("player_inventory")
    with op.batch_alter_table("item_definitions") as batch_op:
        batch_op.drop_constraint("ck_item_definitions_non_stackable_max_one", type_="check")
        batch_op.drop_constraint("ck_item_definitions_max_stack_positive", type_="check")
        batch_op.drop_column("max_stack")
        batch_op.drop_column("is_stackable")
