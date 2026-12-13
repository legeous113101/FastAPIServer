from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.models import AuditLog, Permission, Player, Role
from app.schemas import PlayerCreate
from app.security import create_access_token
from app.services import players
from app.services.audit_logs import AuditLogWriteError
from tests.test_rbac import create_admin_with_roles, token_client


def test_business_mutations_record_allowlisted_snapshots(client, test_engine):
    created = client.post(
        "/api/v1/players", json={"player_code": "audit-player", "nickname": "Before"}
    )
    assert created.status_code == 201
    player_id = UUID(created.json()["id"])
    updated = client.put(f"/api/v1/players/{player_id}", json={"nickname": "After"})
    assert updated.status_code == 200
    assert client.delete(f"/api/v1/players/{player_id}").status_code == 204

    with Session(test_engine) as session:
        logs = list(
            session.scalars(
                select(AuditLog)
                .where(AuditLog.resource_type == "player", AuditLog.resource_id == player_id)
                .order_by(AuditLog.created_at, AuditLog.action)
            )
        )
    assert {log.action for log in logs} == {"player.create", "player.update", "player.delete"}
    updated_log = next(log for log in logs if log.action == "player.update")
    assert updated_log.old_values["nickname"] == "Before"
    assert updated_log.new_values["nickname"] == "After"
    assert all(log.actor_type == "admin" and log.actor_id for log in logs)


def test_business_change_rolls_back_when_its_audit_row_cannot_commit(test_engine, monkeypatch):
    from app.services import audit_logs as audit_service

    append = audit_service.append_business_log

    def invalid_audit_row(*args, **kwargs):
        row = append(*args, **kwargs)
        row.actor_type = "invalid"
        return row

    monkeypatch.setattr(players, "append_business_log", invalid_audit_row)
    with Session(test_engine) as session:
        with pytest.raises(AuditLogWriteError):
            players.create_player(
                session,
                PlayerCreate(player_code="rollback-audit", nickname="Rollback"),
                AuditContext(actor_type="system"),
            )
        assert session.scalar(select(Player).where(Player.player_code == "rollback-audit")) is None
        assert session.scalar(select(AuditLog).where(AuditLog.action == "player.create")) is None


def test_sensitive_values_are_filtered_from_audit_logs(client, test_engine):
    response = client.post(
        "/api/v1/admin-users",
        json={
            "username": "audit-created-admin",
            "email": "audit-admin@example.com",
            "password": "NeverStoreThisPassword123!",
        },
    )
    assert response.status_code == 201
    with Session(test_engine) as session:
        log = session.scalar(
            select(AuditLog).where(
                AuditLog.action == "admin.create",
                AuditLog.resource_id == UUID(response.json()["id"]),
            )
        )
    assert log.new_values == {
        "username": "audit-created-admin",
        "email": "audit-admin@example.com",
    }
    assert "password" not in str(log.new_values).lower()
    assert "NeverStoreThisPassword123!" not in str(log.new_values)


def test_login_and_authorization_failures_are_recorded_independently(
    unauthenticated_client, test_admin, test_engine
):
    denied = unauthenticated_client.post(
        "/api/v1/auth/login", json={"username": "missing", "password": "WrongPassword123!"}
    )
    assert denied.status_code == 401
    roleless = create_admin_with_roles(test_engine, "audit-roleless", set())
    headers = {"Authorization": f"Bearer {create_access_token(roleless.id)}"}
    forbidden = unauthenticated_client.get("/api/v1/players", headers=headers)
    assert forbidden.status_code == 403
    with Session(test_engine) as session:
        events = list(
            session.scalars(
                select(AuditLog).where(
                    AuditLog.resource_type == "security",
                    AuditLog.status == "failure",
                )
            )
        )
    assert {event.action for event in events} >= {"auth.login", "auth.authorization_failure"}
    assert all(
        event.error_message in {"invalid_credentials", "permission_denied"} for event in events
    )


def test_audit_log_query_authorization_and_filters(
    client, unauthenticated_client, test_admin, test_engine
):
    assert unauthenticated_client.get("/api/v1/audit-logs").status_code == 401
    roleless = create_admin_with_roles(test_engine, "audit-viewer", {"Viewer"})
    with token_client(roleless) as viewer_client:
        assert viewer_client.get("/api/v1/audit-logs").status_code == 403
    assert client.get("/api/v1/audit-logs").status_code == 200
    query = client.get(
        "/api/v1/audit-logs", params={"actor_id": str(test_admin.id), "page_size": 1}
    )
    assert query.status_code == 200
    body = query.json()
    assert body["page_size"] == 1
    assert all(item["actor_id"] == str(test_admin.id) for item in body["items"])
    created = client.post(
        "/api/v1/players", json={"player_code": "query-audit-player", "nickname": "Query"}
    ).json()
    filters = {
        "actor_id": str(test_admin.id),
        "action": "player.create",
        "resource_type": "player",
        "resource_id": created["id"],
        "status": "success",
    }
    filtered = client.get("/api/v1/audit-logs", params=filters)
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    log_id = filtered.json()["items"][0]["id"]
    assert client.get(f"/api/v1/audit-logs/{log_id}").status_code == 200
    invalid_range = client.get(
        "/api/v1/audit-logs",
        params={"created_after": "2026-12-12T00:00:00Z", "created_before": "2026-12-11T00:00:00Z"},
    )
    assert invalid_range.status_code == 400


def test_audit_log_read_permission_is_required(client, test_engine):
    from fastapi.testclient import TestClient

    from app.main import app

    roleless = create_admin_with_roles(test_engine, "no-audit-reader", set())
    with TestClient(
        app, headers={"Authorization": f"Bearer {create_access_token(roleless.id)}"}
    ) as denied:
        assert denied.get("/api/v1/audit-logs").status_code == 403


def test_permission_seed_includes_audit_log_read(test_engine):
    from app.services.rbac import seed_rbac

    with Session(test_engine) as session:
        seed_rbac(session)
        session.commit()
        permission = session.scalar(select(Permission).where(Permission.code == "audit_log:read"))
        super_admin = session.scalar(select(Role).where(Role.name == "Super Admin"))
        assert permission is not None
        assert permission in super_admin.permissions


def test_log_query_date_and_status_filters(client):
    # This request itself produces a security event only when denied; use a broad valid interval.
    response = client.get(
        "/api/v1/audit-logs",
        params={
            "status": "success",
            "created_after": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "created_before": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        },
    )
    assert response.status_code == 200
    assert all(item["status"] == "success" for item in response.json()["items"])


def test_audit_log_has_read_only_http_surface(client, unauthenticated_client):
    schema = unauthenticated_client.get("/openapi.json").json()
    assert set(schema["paths"]["/api/v1/audit-logs"].keys()) == {"get"}
    assert set(schema["paths"]["/api/v1/audit-logs/{log_id}"].keys()) == {"get"}
