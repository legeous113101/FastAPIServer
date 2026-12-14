import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.database import Base, transaction_scope
from app.domains.currency_catalog.models import CurrencyDefinition
from app.domains.player_currency.models import CurrencyTransaction, PlayerCurrency
from app.domains.player_currency.service import consume_currency, grant_currency
from app.exceptions import ConflictError
from app.models import AdminUser, Player


def test_concurrent_currency_operations_serialize_balance_and_first_row_creation():
    database_url = os.getenv("CURRENCY_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip(
            "Set CURRENCY_TEST_DATABASE_URL to a disposable PostgreSQL database ending in _test."
        )
    parsed = make_url(database_url)
    if not parsed.drivername.startswith("postgresql") or not parsed.database.endswith("_test"):
        pytest.fail(
            "Currency concurrency tests require a disposable PostgreSQL database ending in _test."
        )

    schema_name = f"currency_test_{uuid4().hex}"
    admin_engine = create_engine(database_url)
    test_engine = None
    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        test_engine = create_engine(
            database_url, connect_args={"options": f"-csearch_path={schema_name}"}
        )
        Base.metadata.create_all(test_engine)
        admin_id, player_id, currency_id = uuid4(), uuid4(), uuid4()
        with Session(test_engine) as session, transaction_scope(session):
            session.add(
                AdminUser(
                    id=admin_id,
                    username=f"currency-test-{admin_id.hex}",
                    email=f"{admin_id.hex}@example.test",
                )
            )
            session.add(
                Player(
                    id=player_id,
                    player_code=f"currency-test-{player_id.hex}",
                    nickname="Concurrent Player",
                    level=1,
                    status="active",
                )
            )
            session.add(
                CurrencyDefinition(
                    id=currency_id,
                    code=f"currency-test-{currency_id.hex}",
                    name="Concurrent Currency",
                    is_active=True,
                )
            )

        # Concurrent first grants must create only one unique balance row.
        barrier = Barrier(2)

        def grant_one():
            with Session(test_engine) as session, transaction_scope(session):
                barrier.wait(timeout=10)
                return grant_currency(
                    session,
                    player_id,
                    currency_id,
                    operation_id=uuid4(),
                    amount=1,
                    reason="concurrent initial grant",
                    audit=AuditContext(actor_type="admin", actor_id=admin_id),
                )

        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(lambda _: grant_one(), range(2)))
        with Session(test_engine) as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(PlayerCurrency)
                    .where(PlayerCurrency.player_id == player_id)
                )
                == 1
            )
            assert (
                session.scalar(
                    select(PlayerCurrency.balance).where(PlayerCurrency.player_id == player_id)
                )
                == 2
            )

        with Session(test_engine) as session, transaction_scope(session):
            grant_currency(
                session,
                player_id,
                currency_id,
                operation_id=uuid4(),
                amount=3,
                reason="seed balance",
                audit=AuditContext(actor_type="admin", actor_id=admin_id),
            )
        barrier = Barrier(2)

        def consume_four():
            try:
                with Session(test_engine) as session, transaction_scope(session):
                    barrier.wait(timeout=10)
                    return consume_currency(
                        session,
                        player_id,
                        currency_id,
                        operation_id=uuid4(),
                        amount=4,
                        reason="concurrent consume",
                        audit=AuditContext(actor_type="admin", actor_id=admin_id),
                    )
            except ConflictError:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: consume_four(), range(2)))
        assert sum(result is not None for result in results) == 1
        with Session(test_engine) as session:
            remaining = session.scalar(
                select(PlayerCurrency.balance).where(PlayerCurrency.player_id == player_id)
            )
            consumes = session.scalar(
                select(func.count())
                .select_from(CurrencyTransaction)
                .where(
                    CurrencyTransaction.player_id == player_id,
                    CurrencyTransaction.transaction_type == "consume",
                )
            )
        assert remaining == 1
        assert consumes == 1
    finally:
        if test_engine is not None:
            test_engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        admin_engine.dispose()
