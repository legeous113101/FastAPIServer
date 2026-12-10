from datetime import timedelta
from uuid import uuid4

import jwt
from sqlalchemy import select

from app.models import AdminUser
from app.security import create_access_token, decode_access_token, verify_password
from tests.conftest import TEST_PASSWORD_HASH


def test_password_hashing_and_storage(client, test_admin, test_engine):
    assert TEST_PASSWORD_HASH != "TestOnlyPassword123!"
    assert verify_password("TestOnlyPassword123!", test_admin.hashed_password)
    assert not verify_password("incorrect-password", test_admin.hashed_password)

    created = client.post(
        "/api/v1/admin-users",
        json={
            "username": "hashed-admin",
            "email": "hashed@example.com",
            "password": "AdminPassword123!",
        },
    )
    assert created.status_code == 201
    assert "hashed_password" not in created.json()
    with test_engine.connect() as connection:
        stored = connection.execute(
            select(AdminUser.__table__.c.hashed_password).where(
                AdminUser.__table__.c.username == "hashed-admin"
            )
        ).scalar_one()
    assert stored != "AdminPassword123!"
    assert verify_password("AdminPassword123!", stored)


def test_login_succeeds_and_failure_message_is_generic(unauthenticated_client, test_admin):
    response = unauthenticated_client.post(
        "/api/v1/auth/login",
        json={"username": "test-actor", "password": "TestOnlyPassword123!"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert decode_access_token(body["access_token"]) == test_admin.id

    wrong = unauthenticated_client.post(
        "/api/v1/auth/login", json={"username": "test-actor", "password": "WrongPassword123!"}
    )
    missing = unauthenticated_client.post(
        "/api/v1/auth/login", json={"username": "unknown", "password": "WrongPassword123!"}
    )
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json() == {"detail": "Invalid username or password"}


def test_jwt_rejects_expired_bad_signature_and_malformed_tokens():
    expired = create_access_token(uuid4(), timedelta(seconds=-1))
    assert decode_access_token(expired) is None

    bad_signature = jwt.encode(
        {"sub": str(uuid4()), "exp": 4_102_444_800},
        "wrong-signing-key-that-is-at-least-32-bytes-long",
        algorithm="HS256",
    )
    assert decode_access_token(bad_signature) is None
    assert decode_access_token("not.a.jwt") is None


def test_protected_apis_reject_missing_and_invalid_tokens(unauthenticated_client):
    for path in ("/api/v1/admin-users", "/api/v1/players", "/api/v1/documents"):
        missing = unauthenticated_client.get(path)
        invalid = unauthenticated_client.get(path, headers={"Authorization": "Bearer bad.token"})
        assert missing.status_code == invalid.status_code == 401

    removed_admin_token = create_access_token(uuid4())
    missing_admin = unauthenticated_client.get(
        "/api/v1/players", headers={"Authorization": f"Bearer {removed_admin_token}"}
    )
    assert missing_admin.status_code == 401


def test_authenticated_admin_and_player_apis(client):
    player = client.post(
        "/api/v1/players",
        json={"player_code": "auth-player", "nickname": "Test Player"},
    )
    assert player.status_code == 201
    assert client.get(f"/api/v1/players/{player.json()['id']}").status_code == 200
    assert client.get("/api/v1/admin-users").status_code == 200


def test_openapi_defines_bearer_auth(unauthenticated_client):
    schema = unauthenticated_client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["BearerAuth"]["scheme"] == "bearer"
    assert {"BearerAuth": []} in schema["paths"]["/api/v1/players"]["get"]["security"]


def test_health_is_public(unauthenticated_client):
    response = unauthenticated_client.get("/health")
    assert response.status_code == 200
