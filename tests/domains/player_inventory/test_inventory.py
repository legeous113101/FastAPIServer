from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domains.player_inventory.models import InventoryTransaction, PlayerInventory
from app.models import AuditLog


def create_player(client, player_code="inventory-player"):
    response = client.post(
        "/api/v1/players", json={"player_code": player_code, "nickname": "Inventory Player"}
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_item(client, *, code="potion", is_stackable=True, max_stack=None):
    payload = {"code": code, "name": code.title(), "is_stackable": is_stackable}
    if max_stack is not None:
        payload["max_stack"] = max_stack
    response = client.post("/api/v1/items", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def operation_body(quantity, *, operation_id=None, reason="support grant"):
    return {
        "operation_id": str(operation_id or uuid4()),
        "quantity": quantity,
        "reason": reason,
    }


def test_grant_remove_adjust_and_history_are_audited_atomically(client, test_engine):
    player = create_player(client)
    item = create_item(client, max_stack=10)
    base = f"/api/v1/players/{player['id']}/inventory/items/{item['id']}"

    granted = client.post(f"{base}/grant", json=operation_body(25))
    assert granted.status_code == 200
    grant_record = granted.json()
    assert grant_record["transaction_type"] == "grant"
    assert grant_record["quantity_delta"] == 25
    assert (grant_record["balance_before"], grant_record["balance_after"]) == (0, 25)

    detail = client.get(f"/api/v1/players/{player['id']}/inventory/items/{item['id']}")
    assert detail.status_code == 200
    assert detail.json()["total_quantity"] == 25
    assert [stack["quantity"] for stack in detail.json()["stacks"]] == [10, 10, 5]

    removed = client.post(f"{base}/remove", json=operation_body(7, reason="refund"))
    assert removed.status_code == 200
    assert (removed.json()["balance_before"], removed.json()["balance_after"]) == (25, 18)

    adjusted = client.post(
        f"{base}/adjust",
        json={"operation_id": str(uuid4()), "quantity_delta": 3, "reason": "correction"},
    )
    assert adjusted.status_code == 200
    assert (adjusted.json()["balance_before"], adjusted.json()["balance_after"]) == (18, 21)

    history = client.get(f"/api/v1/players/{player['id']}/inventory/history?page_size=2")
    assert history.status_code == 200
    assert history.json()["total"] == 3
    assert history.json()["page_size"] == 2
    assert len(history.json()["items"]) == 2
    filtered = client.get(
        f"/api/v1/players/{player['id']}/inventory/history?transaction_type=remove"
    )
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["quantity_delta"] == -7

    with Session(test_engine) as session:
        transactions = list(
            session.scalars(
                select(InventoryTransaction).where(
                    InventoryTransaction.player_id == UUID(player["id"])
                )
            )
        )
        logs = list(
            session.scalars(
                select(AuditLog).where(
                    AuditLog.action.like("player.inventory.%"),
                    AuditLog.resource_id == UUID(player["id"]),
                )
            )
        )
    assert len(transactions) == len(logs) == 3
    assert all(transaction.operator_id is not None for transaction in transactions)
    assert {log.action for log in logs} == {
        "player.inventory.grant",
        "player.inventory.remove",
        "player.inventory.adjust",
    }


def test_inventory_grant_is_idempotent_and_operation_id_payload_is_bound(client, test_engine):
    player = create_player(client)
    item = create_item(client)
    operation_id = uuid4()
    payload = operation_body(5, operation_id=operation_id)
    endpoint = f"/api/v1/players/{player['id']}/inventory/items/{item['id']}/grant"

    first = client.post(endpoint, json=payload)
    retry = client.post(endpoint, json=payload)
    assert first.status_code == retry.status_code == 200
    assert first.json()["id"] == retry.json()["id"]
    assert (
        client.get(f"/api/v1/players/{player['id']}/inventory/items/{item['id']}").json()[
            "total_quantity"
        ]
        == 5
    )

    reused = client.post(endpoint, json=operation_body(6, operation_id=operation_id))
    assert reused.status_code == 409
    with Session(test_engine) as session:
        assert (
            session.scalar(
                select(InventoryTransaction.id).where(
                    InventoryTransaction.operation_id == operation_id
                )
            )
            is not None
        )
        assert (
            session.scalar(
                select(AuditLog.id).where(
                    AuditLog.action == "player.inventory.grant",
                    AuditLog.resource_id == UUID(player["id"]),
                )
            )
            is not None
        )


def test_non_stackable_items_create_one_unit_per_inventory_row(client):
    player = create_player(client)
    item = create_item(client, code="unique_relic", is_stackable=False)
    assert item["is_stackable"] is False
    assert item["max_stack"] == 1

    response = client.post(
        f"/api/v1/players/{player['id']}/inventory/items/{item['id']}/grant",
        json=operation_body(3),
    )
    assert response.status_code == 200
    detail = client.get(f"/api/v1/players/{player['id']}/inventory/items/{item['id']}").json()
    assert detail["total_quantity"] == 3
    assert [stack["quantity"] for stack in detail["stacks"]] == [1, 1, 1]
    assert len({stack["stack_index"] for stack in detail["stacks"]}) == 3


def test_insufficient_quantity_inactive_item_and_stack_rule_change_are_rejected(client):
    player = create_player(client)
    item = create_item(client, max_stack=5)
    base = f"/api/v1/players/{player['id']}/inventory/items/{item['id']}"
    assert client.post(f"{base}/grant", json=operation_body(4)).status_code == 200
    assert client.post(f"{base}/remove", json=operation_body(5)).status_code == 409
    assert client.put(f"/api/v1/items/{item['id']}", json={"max_stack": 3}).status_code == 409
    assert (
        client.put(f"/api/v1/items/{item['id']}", json={"is_stackable": False}).status_code == 409
    )

    assert client.put(f"/api/v1/items/{item['id']}", json={"is_active": False}).status_code == 200
    assert client.post(f"{base}/grant", json=operation_body(1)).status_code == 409
    assert client.post(f"{base}/remove", json=operation_body(1)).status_code == 200


def test_validation_missing_resources_and_foreign_keys(client):
    player = create_player(client)
    missing_id = uuid4()
    unknown = client.post(
        f"/api/v1/players/{player['id']}/inventory/items/{missing_id}/grant",
        json=operation_body(1),
    )
    bad_quantity = client.post(
        f"/api/v1/players/{player['id']}/inventory/items/{missing_id}/grant",
        json=operation_body(0),
    )
    assert unknown.status_code == 404
    assert bad_quantity.status_code == 422

    item = create_item(client)
    assert client.delete(f"/api/v1/players/{player['id']}").status_code == 204
    # A player without inventory remains deletable.
    player_with_inventory = create_player(client, player_code="referenced-player")
    assert (
        client.post(
            f"/api/v1/players/{player_with_inventory['id']}/inventory/items/{item['id']}/grant",
            json=operation_body(1),
        ).status_code
        == 200
    )
    assert client.delete(f"/api/v1/players/{player_with_inventory['id']}").status_code == 409
    assert client.delete(f"/api/v1/items/{item['id']}").status_code == 409


def test_inventory_write_failure_rolls_back_inventory_ledger_and_audit(
    client, test_engine, monkeypatch
):
    from app.domains.player_inventory import service

    player = create_player(client)
    item = create_item(client)
    append = service.append_business_log

    def invalid_audit(*args, **kwargs):
        entry = append(*args, **kwargs)
        entry.actor_type = "invalid"
        return entry

    monkeypatch.setattr(service, "append_business_log", invalid_audit)
    response = client.post(
        f"/api/v1/players/{player['id']}/inventory/items/{item['id']}/grant",
        json=operation_body(2),
    )
    assert response.status_code == 500
    with Session(test_engine) as session:
        assert session.scalar(select(func.count()).select_from(PlayerInventory)) == 0
        assert session.scalar(select(func.count()).select_from(InventoryTransaction)) == 0
        assert (
            session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "player.inventory.grant")
            )
            == 0
        )


def test_inventory_api_requires_authentication(unauthenticated_client):
    response = unauthenticated_client.get(f"/api/v1/players/{uuid4()}/inventory")
    assert response.status_code == 401
