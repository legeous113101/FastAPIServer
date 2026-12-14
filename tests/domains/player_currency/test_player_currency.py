from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domains.player_currency.models import CurrencyTransaction, PlayerCurrency
from app.models import AuditLog


def create_player(client, player_code="currency-player"):
    response = client.post(
        "/api/v1/players", json={"player_code": player_code, "nickname": "Currency Player"}
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_currency(client, code="coin"):
    response = client.post("/api/v1/currencies", json={"code": code, "name": code.title()})
    assert response.status_code == 201, response.text
    return response.json()


def body(amount, *, operation_id=None, reason="support correction"):
    return {"operation_id": str(operation_id or uuid4()), "amount": amount, "reason": reason}


def test_balance_changes_are_atomic_idempotent_and_audited(client, test_engine):
    player = create_player(client)
    currency = create_currency(client)
    base = f"/api/v1/players/{player['id']}/currencies/{currency['id']}"

    before = client.get(base)
    assert before.status_code == 200
    assert before.json()["balance"] == 0
    initial_list = client.get(f"/api/v1/players/{player['id']}/currencies")
    assert initial_list.status_code == 200
    assert initial_list.json()[0]["balance"] == 0

    operation_id = uuid4()
    grant = client.post(f"{base}/grant", json=body(20, operation_id=operation_id))
    assert grant.status_code == 200, grant.text
    assert (grant.json()["balance_before"], grant.json()["balance_after"]) == (0, 20)
    replay = client.post(f"{base}/grant", json=body(20, operation_id=operation_id))
    assert replay.status_code == 200
    assert replay.json()["id"] == grant.json()["id"]

    mismatch = client.post(f"{base}/grant", json=body(21, operation_id=operation_id))
    assert mismatch.status_code == 409
    consume = client.post(f"{base}/consume", json=body(7))
    assert consume.status_code == 200
    assert (consume.json()["balance_before"], consume.json()["balance_after"]) == (20, 13)
    adjust = client.post(
        f"{base}/adjust",
        json={"operation_id": str(uuid4()), "amount_delta": -3, "reason": "correction"},
    )
    assert adjust.status_code == 200
    assert (adjust.json()["balance_before"], adjust.json()["balance_after"]) == (13, 10)

    balance = client.get(base).json()
    assert balance["balance"] == 10
    assert balance["currency_code"] == "coin"
    history = client.get(f"/api/v1/players/{player['id']}/currency-transactions?page_size=2")
    assert history.status_code == 200
    assert history.json()["total"] == 3
    assert len(history.json()["items"]) == 2
    filtered = client.get(
        f"/api/v1/players/{player['id']}/currency-transactions?transaction_type=consume"
    )
    assert filtered.json()["total"] == 1

    with Session(test_engine) as session:
        entries = list(
            session.scalars(
                select(CurrencyTransaction).where(
                    CurrencyTransaction.player_id == UUID(player["id"])
                )
            )
        )
        audits = list(
            session.scalars(
                select(AuditLog).where(
                    AuditLog.action.like("player_currency.%"),
                    AuditLog.resource_type == "player_currency",
                )
            )
        )
        assert len(entries) == len(audits) == 3
        assert all("password" not in str(audit.new_values).casefold() for audit in audits)
        row = session.scalar(
            select(PlayerCurrency).where(PlayerCurrency.player_id == UUID(player["id"]))
        )
        assert row.balance == 10


def test_invalid_or_insufficient_currency_changes(client):
    player = create_player(client)
    currency = create_currency(client)
    base = f"/api/v1/players/{player['id']}/currencies/{currency['id']}"
    assert client.post(f"{base}/grant", json=body(0)).status_code == 422
    assert (
        client.post(
            f"{base}/adjust",
            json={"operation_id": str(uuid4()), "amount_delta": 0, "reason": "no-op"},
        ).status_code
        == 422
    )
    assert client.post(f"{base}/consume", json=body(1)).status_code == 409
    assert client.get(f"/api/v1/players/{uuid4()}/currencies").status_code == 404
    assert client.get(f"/api/v1/players/{player['id']}/currencies/{uuid4()}").status_code == 404


def test_inactive_currency_can_only_be_drained_and_player_must_be_active(client):
    player = create_player(client)
    currency = create_currency(client)
    base = f"/api/v1/players/{player['id']}/currencies/{currency['id']}"
    assert client.post(f"{base}/grant", json=body(5)).status_code == 200
    assert (
        client.put(f"/api/v1/currencies/{currency['id']}", json={"is_active": False}).status_code
        == 200
    )
    assert client.post(f"{base}/grant", json=body(1)).status_code == 409
    assert (
        client.post(
            f"{base}/adjust",
            json={"operation_id": str(uuid4()), "amount_delta": 1, "reason": "increase"},
        ).status_code
        == 409
    )
    assert client.post(f"{base}/consume", json=body(2)).status_code == 200

    assert (
        client.post(f"/api/v1/players/{player['id']}/ban", json={"reason": "test"}).status_code
        == 200
    )
    assert client.post(f"{base}/consume", json=body(1)).status_code == 409


def test_currency_audit_failure_rolls_back_balance_and_ledger(client, test_engine, monkeypatch):
    from app.domains.player_currency import service

    player = create_player(client)
    currency = create_currency(client)

    def fail_audit(*args, **kwargs):
        raise RuntimeError("audit failure")

    monkeypatch.setattr(service, "append_business_log", fail_audit)
    try:
        response = client.post(
            f"/api/v1/players/{player['id']}/currencies/{currency['id']}/grant", json=body(5)
        )
    except RuntimeError as exc:
        assert str(exc) == "audit failure"
    else:
        assert response.status_code == 500
    with Session(test_engine) as session:
        assert session.scalar(select(PlayerCurrency)) is None
        assert session.scalar(select(CurrencyTransaction)) is None


def test_currency_mutations_require_authentication(unauthenticated_client):
    response = unauthenticated_client.get(f"/api/v1/players/{uuid4()}/currencies")
    assert response.status_code == 401
