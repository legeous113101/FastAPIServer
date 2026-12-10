from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import update

from app.models import AdminUser

PASSWORD = "TestPassword123!"


def test_create_admin_user(client):
    response = client.post(
        "/api/v1/admin-users",
        json={"username": "ops", "email": "ops@example.com", "password": PASSWORD},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "ops"
    assert body["email"] == "ops@example.com"
    assert body["id"]
    assert body["created_at"]
    assert body["updated_at"]
    assert "hashed_password" not in body


def test_list_and_get_admin_user(client):
    created = client.post(
        "/api/v1/admin-users",
        json={"username": "ops", "email": "ops@example.com", "password": PASSWORD},
    ).json()
    listed = client.get("/api/v1/admin-users?page=1&page_size=10")
    assert listed.status_code == 200
    assert any(item["id"] == created["id"] for item in listed.json()["items"])
    fetched = client.get(f"/api/v1/admin-users/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "ops@example.com"


def test_get_missing_admin_user(client):
    response = client.get(f"/api/v1/admin-users/{uuid4()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Admin user not found."}


def test_update_admin_user(client):
    created = client.post(
        "/api/v1/admin-users",
        json={"username": "ops", "email": "ops@example.com", "password": PASSWORD},
    ).json()
    response = client.put(f"/api/v1/admin-users/{created['id']}", json={"username": "ops2"})
    assert response.status_code == 200
    assert response.json()["username"] == "ops2"
    assert response.json()["email"] == "ops@example.com"


def test_delete_admin_user(client):
    created = client.post(
        "/api/v1/admin-users",
        json={"username": "ops", "email": "ops@example.com", "password": PASSWORD},
    ).json()
    response = client.delete(f"/api/v1/admin-users/{created['id']}")
    assert response.status_code == 204
    assert client.get(f"/api/v1/admin-users/{created['id']}").status_code == 404


def test_duplicate_admin_username_returns_conflict(client):
    payload = {"username": "ops", "email": "ops@example.com", "password": PASSWORD}
    assert client.post("/api/v1/admin-users", json=payload).status_code == 201
    response = client.post(
        "/api/v1/admin-users",
        json={"username": "ops", "email": "other@example.com", "password": PASSWORD},
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "username already exists."}


def test_duplicate_admin_email_returns_conflict(client):
    assert (
        client.post(
            "/api/v1/admin-users",
            json={"username": "ops", "email": "ops@example.com", "password": PASSWORD},
        ).status_code
        == 201
    )
    response = client.post(
        "/api/v1/admin-users",
        json={"username": "ops2", "email": "ops@example.com", "password": PASSWORD},
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "email already exists."}


def test_empty_update_is_bad_request_and_invalid_email_is_unprocessable(client):
    created = client.post(
        "/api/v1/admin-users",
        json={"username": "ops", "email": "ops@example.com", "password": PASSWORD},
    ).json()
    assert client.put(f"/api/v1/admin-users/{created['id']}", json={}).status_code == 400
    invalid = client.post(
        "/api/v1/admin-users",
        json={"username": "ops2", "email": "not-an-email", "password": PASSWORD},
    )
    assert invalid.status_code == 422


def test_duplicate_values_on_update_return_conflict_without_changing_record(client):
    first = client.post(
        "/api/v1/admin-users",
        json={"username": "first", "email": "first@example.com", "password": PASSWORD},
    ).json()
    second = client.post(
        "/api/v1/admin-users",
        json={"username": "second", "email": "second@example.com", "password": PASSWORD},
    ).json()

    duplicate_username = client.put(
        f"/api/v1/admin-users/{second['id']}", json={"username": first["username"]}
    )
    duplicate_email = client.put(
        f"/api/v1/admin-users/{second['id']}", json={"email": first["email"]}
    )

    assert duplicate_username.status_code == 409
    assert duplicate_username.json() == {"detail": "username already exists."}
    assert duplicate_email.status_code == 409
    assert duplicate_email.json() == {"detail": "email already exists."}
    current = client.get(f"/api/v1/admin-users/{second['id']}").json()
    assert current["username"] == "second"
    assert current["email"] == "second@example.com"


def test_updated_at_changes_on_update(client, test_engine):
    created = client.post(
        "/api/v1/admin-users",
        json={"username": "ops", "email": "ops@example.com", "password": PASSWORD},
    ).json()
    old_time = datetime(2000, 1, 1, tzinfo=timezone.utc)
    with test_engine.begin() as connection:
        connection.execute(
            update(AdminUser)
            .where(AdminUser.id == UUID(created["id"]))
            .values(created_at=old_time, updated_at=old_time)
        )

    updated = client.put(f"/api/v1/admin-users/{created['id']}", json={"username": "ops-new"})
    assert updated.status_code == 200
    body = updated.json()
    created_at = datetime.fromisoformat(body["created_at"])
    updated_at = datetime.fromisoformat(body["updated_at"])
    assert created_at.year == 2000
    assert updated_at > created_at


def test_database_error_returns_sanitized_internal_error(client, test_engine):
    from app.models import AdminUser

    AdminUser.__table__.drop(test_engine)
    response = client.get("/api/v1/admin-users")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error."}
