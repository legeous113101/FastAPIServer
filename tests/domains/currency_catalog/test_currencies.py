from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.currency_catalog.models import CurrencyDefinition
from app.models import AuditLog


def test_currency_definition_crud_and_audit(client, test_engine):
    created = client.post(
        "/api/v1/currencies",
        json={"code": "soft_gold", "name": "Soft Gold", "description": "Earned in game"},
    )
    assert created.status_code == 201
    currency = created.json()
    currency_id = UUID(currency["id"])
    assert currency["is_active"] is True

    listed = client.get("/api/v1/currencies")
    assert listed.status_code == 200
    assert [entry["id"] for entry in listed.json()] == [str(currency_id)]
    assert client.get(f"/api/v1/currencies/{currency_id}").json()["code"] == "soft_gold"

    updated = client.put(
        f"/api/v1/currencies/{currency_id}", json={"name": "Gold", "is_active": False}
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Gold"
    assert updated.json()["is_active"] is False

    with Session(test_engine) as session:
        update_log = session.scalar(
            select(AuditLog).where(
                AuditLog.action == "currency.update", AuditLog.resource_id == currency_id
            )
        )
        assert update_log.old_values["name"] == "Soft Gold"
        assert update_log.new_values["name"] == "Gold"

    assert client.delete(f"/api/v1/currencies/{currency_id}").status_code == 204
    assert client.get(f"/api/v1/currencies/{currency_id}").status_code == 404
    with Session(test_engine) as session:
        assert session.get(CurrencyDefinition, currency_id) is None


def test_currency_code_is_unique_and_validated(client):
    assert (
        client.post(
            "/api/v1/currencies", json={"code": "premium_gem", "name": "Premium Gem"}
        ).status_code
        == 201
    )
    duplicate = client.post("/api/v1/currencies", json={"code": "premium_gem", "name": "Duplicate"})
    assert duplicate.status_code == 409
    assert (
        client.post("/api/v1/currencies", json={"code": " ", "name": "Invalid"}).status_code == 422
    )
