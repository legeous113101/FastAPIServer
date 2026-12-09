from uuid import uuid4


def test_create_admin_user(client):
    response = client.post(
        "/api/v1/admin-users", json={"username": "ops", "email": "ops@example.com"}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "ops"
    assert body["email"] == "ops@example.com"
    assert body["id"]
    assert body["created_at"]
    assert body["updated_at"]


def test_list_and_get_admin_user(client):
    created = client.post(
        "/api/v1/admin-users", json={"username": "ops", "email": "ops@example.com"}
    ).json()
    listed = client.get("/api/v1/admin-users?page=1&page_size=10")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == created["id"]
    fetched = client.get(f"/api/v1/admin-users/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "ops@example.com"


def test_get_missing_admin_user(client):
    response = client.get(f"/api/v1/admin-users/{uuid4()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Admin user not found."}


def test_update_admin_user(client):
    created = client.post(
        "/api/v1/admin-users", json={"username": "ops", "email": "ops@example.com"}
    ).json()
    response = client.put(f"/api/v1/admin-users/{created['id']}", json={"username": "ops2"})
    assert response.status_code == 200
    assert response.json()["username"] == "ops2"
    assert response.json()["email"] == "ops@example.com"


def test_delete_admin_user(client):
    created = client.post(
        "/api/v1/admin-users", json={"username": "ops", "email": "ops@example.com"}
    ).json()
    response = client.delete(f"/api/v1/admin-users/{created['id']}")
    assert response.status_code == 204
    assert client.get(f"/api/v1/admin-users/{created['id']}").status_code == 404


def test_duplicate_admin_username_returns_conflict(client):
    payload = {"username": "ops", "email": "ops@example.com"}
    assert client.post("/api/v1/admin-users", json=payload).status_code == 201
    response = client.post(
        "/api/v1/admin-users", json={"username": "ops", "email": "other@example.com"}
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "username already exists."}


def test_duplicate_admin_email_returns_conflict(client):
    assert (
        client.post(
            "/api/v1/admin-users", json={"username": "ops", "email": "ops@example.com"}
        ).status_code
        == 201
    )
    response = client.post(
        "/api/v1/admin-users", json={"username": "ops2", "email": "ops@example.com"}
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "email already exists."}


def test_empty_update_is_bad_request_and_invalid_email_is_unprocessable(client):
    created = client.post(
        "/api/v1/admin-users", json={"username": "ops", "email": "ops@example.com"}
    ).json()
    assert client.put(f"/api/v1/admin-users/{created['id']}", json={}).status_code == 400
    invalid = client.post("/api/v1/admin-users", json={"username": "ops2", "email": "not-an-email"})
    assert invalid.status_code == 422


def test_database_error_returns_sanitized_internal_error(client, test_engine):
    from app.models import AdminUser

    AdminUser.__table__.drop(test_engine)
    response = client.get("/api/v1/admin-users")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error."}
