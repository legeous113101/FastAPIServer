from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.exceptions import ConflictError
from app.main import app
from app.models import AdminUser, Permission, Role
from app.security import create_access_token
from app.services.rbac import bootstrap_super_admin, seed_rbac
from tests.conftest import TEST_PASSWORD_HASH


def create_admin_with_roles(test_engine, username: str, role_names: set[str]) -> AdminUser:
    with Session(test_engine) as session:
        seed_rbac(session)
        roles = list(session.scalars(select(Role).where(Role.name.in_(role_names))).all())
        admin = AdminUser(
            id=uuid4(),
            username=username,
            email=f"{username}@example.com",
            hashed_password=TEST_PASSWORD_HASH,
            roles=roles,
        )
        session.add(admin)
        session.commit()
        session.refresh(admin)
        return admin


def token_client(admin: AdminUser) -> TestClient:
    return TestClient(
        app,
        headers={"Authorization": f"Bearer {create_access_token(admin.id)}"},
    )


def test_seed_is_idempotent_and_creates_expected_default_roles(client, test_engine):
    with Session(test_engine) as session:
        seed_rbac(session)
        session.commit()
        permission_count = session.scalar(select(func.count()).select_from(Permission))
        role_count = session.scalar(select(func.count()).select_from(Role))
        seed_rbac(session)
        session.commit()
        assert session.scalar(select(func.count()).select_from(Permission)) == permission_count
        assert session.scalar(select(func.count()).select_from(Role)) == role_count
        super_admin = session.scalar(select(Role).where(Role.name == "Super Admin"))
        operator = session.scalar(select(Role).where(Role.name == "Operator"))
        viewer = session.scalar(select(Role).where(Role.name == "Viewer"))
        assert {permission.code for permission in super_admin.permissions} == {
            permission.code for permission in session.scalars(select(Permission)).all()
        }
        assert {permission.code for permission in operator.permissions} == {
            "player:read",
            "player:update",
        }
        assert {permission.code for permission in viewer.permissions} == {"player:read"}


def test_super_admin_bootstrap_is_idempotent_and_rejects_a_second_account(test_engine, test_admin):
    with Session(test_engine) as session:
        bootstrap_super_admin(session, "test-actor")
        session.commit()
        bootstrap_super_admin(session, "test-actor")
        session.commit()
        other_admin = AdminUser(
            username="second-super-admin",
            email="second-super-admin@example.com",
            hashed_password=TEST_PASSWORD_HASH,
        )
        session.add(other_admin)
        session.commit()
        try:
            bootstrap_super_admin(session, "second-super-admin")
        except ConflictError as exc:
            assert "already been bootstrapped" in exc.detail
        else:
            raise AssertionError("A second Super Admin must not be bootstrapped.")


def test_role_crud_and_permission_assignment(client):
    created = client.post("/api/v1/roles", json={"name": "Support", "description": "Support staff"})
    assert created.status_code == 201
    role = created.json()
    assert role["name"] == "Support"
    assert role["is_system"] is False
    assert client.get(f"/api/v1/roles/{role['id']}").status_code == 200

    duplicate = client.post("/api/v1/roles", json={"name": "Support"})
    assert duplicate.status_code == 409

    permissions = client.get("/api/v1/permissions")
    assert permissions.status_code == 200
    player_read = next(item for item in permissions.json() if item["code"] == "player:read")
    assigned = client.put(
        f"/api/v1/roles/{role['id']}/permissions",
        json={"permission_ids": [player_read["id"]]},
    )
    assert assigned.status_code == 200
    assert [item["code"] for item in assigned.json()] == ["player:read"]
    assert client.get(f"/api/v1/roles/{role['id']}/permissions").json()[0]["code"] == "player:read"
    missing_permission = client.put(
        f"/api/v1/roles/{role['id']}/permissions",
        json={"permission_ids": [str(uuid4())]},
    )
    assert missing_permission.status_code == 404

    updated = client.put(f"/api/v1/roles/{role['id']}", json={"description": "Updated"})
    assert updated.status_code == 200
    assert updated.json()["description"] == "Updated"


def test_role_delete_conflict_while_assigned_then_succeeds(client, test_engine):
    created = client.post("/api/v1/roles", json={"name": "Temporary"}).json()
    target = create_admin_with_roles(test_engine, "role-target", set())

    assigned = client.post(f"/api/v1/admin-users/{target.id}/roles/{created['id']}")
    assert assigned.status_code == 200
    assert [role["name"] for role in assigned.json()] == ["Temporary"]
    assert client.delete(f"/api/v1/roles/{created['id']}").status_code == 409
    assert client.get(f"/api/v1/admin-users/{target.id}/roles").status_code == 200

    removed = client.delete(f"/api/v1/admin-users/{target.id}/roles/{created['id']}")
    assert removed.status_code == 204
    assert client.delete(f"/api/v1/roles/{created['id']}").status_code == 204
    assert client.get(f"/api/v1/roles/{created['id']}").status_code == 404


def test_super_admin_cannot_be_assigned_or_changed_through_api(client, test_admin, test_engine):
    roles = {role["name"]: role for role in client.get("/api/v1/roles").json()}
    target = create_admin_with_roles(test_engine, "privilege-target", set())
    assert (
        client.post(
            f"/api/v1/admin-users/{target.id}/roles/{roles['Super Admin']['id']}"
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/admin-users/{test_admin.id}/roles/{roles['Viewer']['id']}"
        ).status_code
        == 403
    )
    assert client.delete(f"/api/v1/roles/{roles['Super Admin']['id']}").status_code == 409
    assert (
        client.put(
            f"/api/v1/roles/{roles['Operator']['id']}/permissions", json={"permission_ids": []}
        ).status_code
        == 409
    )

    custom = client.post("/api/v1/roles", json={"name": "Own Role"}).json()
    with Session(test_engine) as session:
        actor = session.get(AdminUser, test_admin.id)
        own_role = session.get(Role, UUID(custom["id"]))
        actor.roles.append(own_role)
        session.commit()
    assert (
        client.put(
            f"/api/v1/roles/{custom['id']}/permissions", json={"permission_ids": []}
        ).status_code
        == 403
    )


def test_multiple_roles_grant_union_and_removal_takes_effect(client, test_engine):
    reader = client.post("/api/v1/roles", json={"name": "Reader"}).json()
    updater = client.post("/api/v1/roles", json={"name": "Updater"}).json()
    permission_ids = {
        permission["code"]: permission["id"]
        for permission in client.get("/api/v1/permissions").json()
    }
    assert (
        client.put(
            f"/api/v1/roles/{reader['id']}/permissions",
            json={"permission_ids": [permission_ids["player:read"]]},
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/v1/roles/{updater['id']}/permissions",
            json={"permission_ids": [permission_ids["player:update"]]},
        ).status_code
        == 200
    )
    target = create_admin_with_roles(test_engine, "multi-role", set())
    for role in (reader, updater):
        assert client.post(f"/api/v1/admin-users/{target.id}/roles/{role['id']}").status_code == 200

    with token_client(target) as target_client:
        assert target_client.get("/api/v1/players").status_code == 200
        assert (
            target_client.put(
                f"/api/v1/players/{uuid4()}", json={"email": "no-player@example.com"}
            ).status_code
            == 405
        )
        assert (
            target_client.post(
                "/api/v1/players", json={"player_code": "not-allowed", "nickname": "No"}
            ).status_code
            == 403
        )

    removed = client.put(
        f"/api/v1/roles/{reader['id']}/permissions",
        json={"permission_ids": []},
    )
    assert removed.status_code == 200
    with token_client(target) as target_client:
        assert target_client.get("/api/v1/players").status_code == 403
        assert (
            target_client.put(
                f"/api/v1/players/{uuid4()}", json={"email": "no-player@example.com"}
            ).status_code
            == 405
        )


def test_viewer_and_roleless_admin_are_denied_as_expected(client, test_engine):
    viewer = create_admin_with_roles(test_engine, "viewer-user", {"Viewer"})
    roleless = create_admin_with_roles(test_engine, "roleless-user", set())
    with token_client(viewer) as viewer_client:
        assert viewer_client.get("/api/v1/players").status_code == 200
        assert viewer_client.get("/api/v1/admin-users").status_code == 403
        assert viewer_client.get("/api/v1/documents").status_code == 403
        assert (
            viewer_client.post(
                "/api/v1/players", json={"player_code": "viewer-no", "nickname": "No"}
            ).status_code
            == 403
        )
    with token_client(roleless) as roleless_client:
        assert roleless_client.get("/api/v1/players").status_code == 403
        assert roleless_client.get("/api/v1/items").status_code == 403
        assert roleless_client.get(f"/api/v1/players/{uuid4()}/inventory").status_code == 403
        assert roleless_client.get(f"/api/v1/players/{uuid4()}/currencies").status_code == 403
        assert (
            roleless_client.get(f"/api/v1/players/{uuid4()}/currency-transactions").status_code
            == 403
        )
        assert (
            roleless_client.post(
                "/api/v1/currencies", json={"code": "no_access", "name": "No Access"}
            ).status_code
            == 403
        )


def test_removing_role_revokes_permissions_on_the_next_request(client, test_engine):
    viewer = create_admin_with_roles(test_engine, "revoked-viewer", {"Viewer"})
    viewer_role = client.get("/api/v1/roles").json()
    viewer_role_id = next(role["id"] for role in viewer_role if role["name"] == "Viewer")

    with token_client(viewer) as viewer_client:
        assert viewer_client.get("/api/v1/players").status_code == 200
        removed = client.delete(f"/api/v1/admin-users/{viewer.id}/roles/{viewer_role_id}")
        assert removed.status_code == 204
        assert viewer_client.get("/api/v1/players").status_code == 403
