from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.item_catalog.models import ItemDefinition
from app.models import AuditLog


def test_item_catalog_crud_and_audit(client, test_engine):
    created = client.post(
        "/api/v1/items",
        json={"code": " health_potion ", "name": " Health Potion ", "description": "Restores HP"},
    )
    assert created.status_code == 201
    item = created.json()
    item_id = UUID(item["id"])
    assert item["code"] == "health_potion"
    assert item["name"] == "Health Potion"
    assert item["is_active"] is True

    listed = client.get("/api/v1/items")
    assert listed.status_code == 200
    assert [entry["id"] for entry in listed.json()] == [str(item_id)]
    assert client.get(f"/api/v1/items/{item_id}").json()["description"] == "Restores HP"

    updated = client.put(
        f"/api/v1/items/{item_id}",
        json={"name": "Potion", "description": None, "is_active": False},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Potion"
    assert updated.json()["description"] is None
    assert updated.json()["is_active"] is False

    with Session(test_engine) as session:
        logs = list(
            session.scalars(
                select(AuditLog)
                .where(AuditLog.resource_type == "item_definition", AuditLog.resource_id == item_id)
                .order_by(AuditLog.created_at, AuditLog.action)
            )
        )
    assert [entry.action for entry in logs] == ["item.create", "item.update"]
    assert logs[1].old_values["name"] == "Health Potion"
    assert logs[1].new_values["name"] == "Potion"

    deleted = client.delete(f"/api/v1/items/{item_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/items/{item_id}").status_code == 404
    with Session(test_engine) as session:
        assert session.get(ItemDefinition, item_id) is None
        assert (
            session.scalar(
                select(AuditLog.id).where(
                    AuditLog.action == "item.delete", AuditLog.resource_id == item_id
                )
            )
            is not None
        )


def test_item_code_is_unique_and_request_fields_are_validated(client):
    assert client.post("/api/v1/items", json={"code": "gem", "name": "Gem"}).status_code == 201
    duplicate = client.post("/api/v1/items", json={"code": "gem", "name": "Another Gem"})
    assert duplicate.status_code == 409

    blank_code = client.post("/api/v1/items", json={"code": "  ", "name": "Bad"})
    extra = client.post("/api/v1/items", json={"code": "unknown", "name": "Bad", "arbitrary": {}})
    assert blank_code.status_code == 422
    assert extra.status_code == 422


def test_item_update_rejects_stable_code_and_empty_changes(client):
    item = client.post("/api/v1/items", json={"code": "stable", "name": "Stable"}).json()
    assert client.put(f"/api/v1/items/{item['id']}", json={"code": "changed"}).status_code == 422
    assert client.put(f"/api/v1/items/{item['id']}", json={}).status_code == 400
