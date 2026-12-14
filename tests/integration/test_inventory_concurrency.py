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
from app.domains.item_catalog.models import ItemDefinition
from app.domains.player_inventory.models import InventoryTransaction, PlayerInventory
from app.domains.player_inventory.service import grant_item, remove_item
from app.exceptions import ConflictError
from app.models import AdminUser, Player


def test_concurrent_removals_cannot_overdraw_inventory():
    database_url = os.getenv("INVENTORY_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip(
            "Set INVENTORY_TEST_DATABASE_URL to a disposable PostgreSQL database ending in _test."
        )

    parsed = make_url(database_url)
    if not parsed.drivername.startswith("postgresql") or not parsed.database.endswith("_test"):
        pytest.fail(
            "Inventory concurrency tests require a disposable PostgreSQL database ending in _test."
        )

    schema_name = f"inventory_test_{uuid4().hex}"
    admin_engine = create_engine(database_url)
    test_engine = None
    try:
        with admin_engine.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        test_engine = create_engine(
            database_url, connect_args={"options": f"-csearch_path={schema_name}"}
        )
        Base.metadata.create_all(test_engine)

        admin_id = uuid4()
        player_id = uuid4()
        item_id = uuid4()
        with Session(test_engine) as session, transaction_scope(session):
            session.add(
                AdminUser(
                    id=admin_id,
                    username=f"inventory-test-{admin_id.hex}",
                    email=f"{admin_id.hex}@example.test",
                )
            )
            session.add(
                Player(
                    id=player_id,
                    player_code=f"inventory-test-{player_id.hex}",
                    nickname="Concurrent Player",
                    level=1,
                    status="active",
                )
            )
            session.add(
                ItemDefinition(
                    id=item_id,
                    code=f"inventory-test-{item_id.hex}",
                    name="Concurrent Item",
                    is_active=True,
                    is_stackable=True,
                    max_stack=100,
                )
            )
            grant_item(
                session,
                player_id,
                item_id,
                operation_id=uuid4(),
                quantity=5,
                reason="concurrency fixture",
                audit=AuditContext(actor_type="admin", actor_id=admin_id),
            )

        barrier = Barrier(2)

        def remove_four():
            try:
                with Session(test_engine) as session, transaction_scope(session):
                    barrier.wait(timeout=10)
                    return remove_item(
                        session,
                        player_id,
                        item_id,
                        operation_id=uuid4(),
                        quantity=4,
                        reason="concurrent removal",
                        audit=AuditContext(actor_type="admin", actor_id=admin_id),
                    )
            except ConflictError:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: remove_four(), range(2)))

        assert sum(result is not None for result in results) == 1
        with Session(test_engine) as session:
            remaining = session.scalar(
                select(func.coalesce(func.sum(PlayerInventory.quantity), 0)).where(
                    PlayerInventory.player_id == player_id,
                    PlayerInventory.item_id == item_id,
                )
            )
            removals = session.scalar(
                select(func.count())
                .select_from(InventoryTransaction)
                .where(
                    InventoryTransaction.player_id == player_id,
                    InventoryTransaction.transaction_type == "remove",
                )
            )
        assert remaining == 1
        assert removals == 1
    finally:
        if test_engine is not None:
            test_engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        admin_engine.dispose()
