from datetime import datetime, timezone
from uuid import UUID

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, transaction_scope
from app.domains.currency_catalog.models import CurrencyDefinition
from app.domains.item_catalog.models import ItemDefinition
from app.domains.player_currency.models import CurrencyTransaction, PlayerCurrency
from app.domains.player_inventory.models import InventoryTransaction, PlayerInventory
from app.models import AuditLog, Player
from app.synthetic_data.cli import ensure_nonproduction_enabled
from app.synthetic_data.generator import generate_dataset

AS_OF = datetime(2026, 12, 15, tzinfo=timezone.utc)


def add_catalog(session):
    session.add_all(
        [
            ItemDefinition(
                id=UUID("00000000-0000-0000-0000-000000000101"),
                code="potion",
                name="Potion",
                is_active=True,
                is_stackable=True,
                max_stack=10,
            ),
            ItemDefinition(
                id=UUID("00000000-0000-0000-0000-000000000102"),
                code="sword",
                name="Sword",
                is_active=True,
                is_stackable=False,
                max_stack=1,
            ),
            CurrencyDefinition(
                id=UUID("00000000-0000-0000-0000-000000000201"),
                code="gold",
                name="Gold",
                is_active=True,
            ),
            CurrencyDefinition(
                id=UUID("00000000-0000-0000-0000-000000000202"),
                code="gem",
                name="Gem",
                is_active=True,
            ),
        ]
    )


def test_generator_creates_consistent_seeded_player_assets_and_history(test_engine):
    with Session(test_engine) as session, transaction_scope(session):
        add_catalog(session)
        report = generate_dataset(
            session,
            players_count=40,
            seed=143,
            dataset_key="phase3e-demo",
            as_of=AS_OF,
        )
        assert report.players == 40
        assert report.inventory_operations > 40
        assert report.currency_operations > 40

    with Session(test_engine) as session:
        players = list(
            session.scalars(
                select(Player).where(Player.player_code.like("synthetic-phase3e-demo-%"))
            )
        )
        assert len(players) == 40
        assert {player.status for player in players} == {"active", "suspended", "banned"}
        assert all(player.registered_at.replace(tzinfo=timezone.utc) < AS_OF for player in players)
        assert all(
            player.status != "banned"
            or (player.banned_at is not None and player.ban_reason is not None)
            for player in players
        )

        stacks = list(
            session.scalars(
                select(PlayerInventory).where(
                    PlayerInventory.player_id.in_([player.id for player in players])
                )
            )
        )
        item_definitions = {item.id: item for item in session.scalars(select(ItemDefinition))}
        for stack in stacks:
            item = item_definitions[stack.item_id]
            assert 1 <= stack.quantity <= item.max_stack
            if not item.is_stackable:
                assert stack.quantity == 1

        inventory_transactions = list(
            session.scalars(
                select(InventoryTransaction)
                .where(InventoryTransaction.player_id.in_([player.id for player in players]))
                .order_by(InventoryTransaction.created_at, InventoryTransaction.id)
            )
        )
        inventory_chains = {}
        for entry in inventory_transactions:
            key = (entry.player_id, entry.item_id)
            previous = inventory_chains.get(key, 0)
            assert entry.balance_before == previous
            assert entry.balance_after == entry.balance_before + entry.quantity_delta
            inventory_chains[key] = entry.balance_after
        stack_totals = {}
        for stack in stacks:
            key = (stack.player_id, stack.item_id)
            stack_totals[key] = stack_totals.get(key, 0) + stack.quantity
        assert stack_totals == {key: value for key, value in inventory_chains.items() if value > 0}

        currency_transactions = list(
            session.scalars(
                select(CurrencyTransaction)
                .where(CurrencyTransaction.player_id.in_([player.id for player in players]))
                .order_by(CurrencyTransaction.created_at, CurrencyTransaction.id)
            )
        )
        currency_chains = {}
        transaction_types = set()
        for entry in currency_transactions:
            key = (entry.player_id, entry.currency_id)
            previous = currency_chains.get(key, 0)
            assert entry.balance_before == previous
            assert entry.balance_after == entry.balance_before + entry.amount_delta
            assert entry.balance_after >= 0
            currency_chains[key] = entry.balance_after
            transaction_types.add(entry.transaction_type)
        balances = {
            (row.player_id, row.currency_id): row.balance
            for row in session.scalars(
                select(PlayerCurrency).where(
                    PlayerCurrency.player_id.in_([player.id for player in players])
                )
            )
        }
        assert balances == currency_chains
        assert {"grant", "consume", "adjust"}.issubset(transaction_types)

        assert session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(
                AuditLog.action.like("player.inventory.%")
                | AuditLog.action.like("player_currency.%")
            )
        ) == len(inventory_transactions) + len(currency_transactions)


def test_generator_dry_run_and_duplicate_key_do_not_write_more_rows(test_engine):
    with Session(test_engine) as session, transaction_scope(session):
        add_catalog(session)
        report = generate_dataset(
            session,
            players_count=5,
            seed=22,
            dataset_key="preview",
            as_of=AS_OF,
            dry_run=True,
        )
        assert report.dry_run
        assert session.scalar(select(func.count()).select_from(Player)) == 0
        generate_dataset(
            session,
            players_count=5,
            seed=22,
            dataset_key="preview",
            as_of=AS_OF,
        )

    with Session(test_engine) as session, transaction_scope(session):
        before = session.scalar(select(func.count()).select_from(Player))
        with pytest.raises(ValueError, match="already exists"):
            generate_dataset(
                session,
                players_count=5,
                seed=22,
                dataset_key="preview",
                as_of=AS_OF,
            )
        assert session.scalar(select(func.count()).select_from(Player)) == before


def test_fixed_seed_and_as_of_reproduce_business_data_ids_and_timeline(test_engine):
    def generate_and_snapshot(engine):
        with Session(engine) as session, transaction_scope(session):
            add_catalog(session)
            report = generate_dataset(
                session,
                players_count=8,
                seed=73,
                dataset_key="reproducible",
                as_of=AS_OF,
            )
        with Session(engine) as session:
            players = list(session.scalars(select(Player).order_by(Player.player_code)))
            inventory = list(
                session.scalars(
                    select(InventoryTransaction).order_by(InventoryTransaction.operation_id)
                )
            )
            currencies = list(
                session.scalars(
                    select(CurrencyTransaction).order_by(CurrencyTransaction.operation_id)
                )
            )
            stacks = list(
                session.scalars(
                    select(PlayerInventory).order_by(
                        PlayerInventory.player_id,
                        PlayerInventory.item_id,
                        PlayerInventory.stack_index,
                    )
                )
            )
            balances = list(
                session.scalars(
                    select(PlayerCurrency).order_by(
                        PlayerCurrency.player_id, PlayerCurrency.currency_id
                    )
                )
            )
            snapshot = (
                tuple(
                    (
                        p.id,
                        p.player_code,
                        p.email,
                        p.nickname,
                        p.level,
                        p.status,
                        p.registered_at,
                        p.last_login_at,
                        p.banned_at,
                        p.ban_reason,
                    )
                    for p in players
                ),
                tuple(
                    (
                        t.id,
                        t.operation_id,
                        t.player_id,
                        t.item_id,
                        t.transaction_type,
                        t.quantity_delta,
                        t.balance_before,
                        t.balance_after,
                        t.created_at,
                    )
                    for t in inventory
                ),
                tuple(
                    (
                        t.id,
                        t.operation_id,
                        t.player_id,
                        t.currency_id,
                        t.transaction_type,
                        t.amount_delta,
                        t.balance_before,
                        t.balance_after,
                        t.created_at,
                    )
                    for t in currencies
                ),
                tuple(
                    (
                        s.id,
                        s.player_id,
                        s.item_id,
                        s.stack_index,
                        s.quantity,
                        s.created_at,
                        s.updated_at,
                    )
                    for s in stacks
                ),
                tuple(
                    (b.id, b.player_id, b.currency_id, b.balance, b.created_at, b.updated_at)
                    for b in balances
                ),
            )
        return report, snapshot

    first_report, first_snapshot = generate_and_snapshot(test_engine)
    second_engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(second_engine)
        second_report, second_snapshot = generate_and_snapshot(second_engine)
    finally:
        Base.metadata.drop_all(second_engine)
        second_engine.dispose()
    assert first_report.inventory_operations == second_report.inventory_operations
    assert first_report.currency_operations == second_report.currency_operations
    assert first_snapshot == second_snapshot


def test_generator_rolls_back_all_rows_when_generation_fails(test_engine, monkeypatch):
    from app.synthetic_data import generator

    with Session(test_engine) as session, transaction_scope(session):
        add_catalog(session)

    def fail_after_player_creation(*args, **kwargs):
        raise RuntimeError("forced failure")

    monkeypatch.setattr(generator, "grant_currency", fail_after_player_creation)
    with (
        Session(test_engine) as session,
        pytest.raises(RuntimeError, match="forced failure"),
        transaction_scope(session),
    ):
        generate_dataset(
            session,
            players_count=3,
            seed=3,
            dataset_key="rollback",
            as_of=AS_OF,
        )

    with Session(test_engine) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(Player)
                .where(Player.player_code.like("synthetic-rollback-%"))
            )
            == 0
        )
        assert session.scalar(select(func.count()).select_from(InventoryTransaction)) == 0
        assert session.scalar(select(func.count()).select_from(AuditLog)) == 0


@pytest.mark.parametrize(
    ("app_env", "enabled"),
    [("production", True), ("staging", True), ("development", False), ("test", False)],
)
def test_synthetic_generation_is_disabled_outside_explicit_dev_test_opt_in(app_env, enabled):
    with pytest.raises(ValueError):
        ensure_nonproduction_enabled(app_env, enabled)


def test_synthetic_generation_requires_explicit_nonproduction_opt_in():
    ensure_nonproduction_enabled("development", True)
    ensure_nonproduction_enabled("test", True)


def test_generator_itself_refuses_production_before_querying_database(test_engine, monkeypatch):
    from app.synthetic_data import generator

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "synthetic_data_enabled", True)
    with Session(test_engine) as session, pytest.raises(ValueError, match="only in development"):
        generator.generate_dataset(
            session,
            players_count=1,
            seed=1,
            dataset_key="blocked-direct-call",
            as_of=AS_OF,
        )


def test_cli_environment_guard_runs_before_database_access(monkeypatch):
    from app.synthetic_data import cli

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "synthetic_data_enabled", True)

    class ForbiddenSessionFactory:
        def begin(self):
            raise AssertionError("database must not be accessed before the environment guard")

    monkeypatch.setattr(cli, "SessionLocal", ForbiddenSessionFactory())
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--seed", "1", "--dataset-key", "blocked"])
    assert exc_info.value.code == 2
