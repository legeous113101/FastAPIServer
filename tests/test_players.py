from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import update

from app.models import Player


def create_player(client, **overrides):
    payload = {
        "player_code": "player-1",
        "email": "player1@example.com",
        "nickname": "Alpha",
        "level": 1,
        "status": "active",
    }
    payload.update(overrides)
    response = client.post("/api/v1/players", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_and_get_player(client):
    created = create_player(client)
    assert created["player_code"] == "player-1"
    assert created["level"] == 1
    assert created["status"] == "active"
    assert created["registered_at"]
    response = client.get(f"/api/v1/players/{created['id']}")
    assert response.status_code == 200
    assert response.json()["nickname"] == "Alpha"


def test_player_defaults_and_nullable_fields(client):
    response = client.post(
        "/api/v1/players", json={"player_code": "defaults", "nickname": "Defaults"}
    )
    assert response.status_code == 201
    body = response.json()
    assert body["email"] is None
    assert body["level"] == 1
    assert body["status"] == "active"
    assert body["last_login_at"] is None
    assert body["registered_at"]
    assert body["created_at"]
    assert body["updated_at"]


def test_get_missing_player(client):
    response = client.get(f"/api/v1/players/{uuid4()}")
    assert response.status_code == 404
    assert response.json() == {"detail": "Player not found."}


def test_list_players_and_pagination(client):
    create_player(client, player_code="p-1", nickname="One", level=1)
    create_player(client, player_code="p-2", email="p2@example.com", nickname="Two", level=2)
    first = client.get("/api/v1/players?page=1&page_size=1&sort_by=level&sort_order=asc")
    second = client.get("/api/v1/players?page=2&page_size=1&sort_by=level&sort_order=asc")
    assert first.status_code == 200
    assert first.json()["total"] == 2
    assert first.json()["pages"] == 2
    assert len(first.json()["items"]) == 1
    assert first.json()["items"][0]["level"] == 1
    assert second.json()["items"][0]["level"] == 2


def test_player_sorting_descending_by_level(client):
    create_player(client, player_code="low", nickname="Low", level=1)
    create_player(client, player_code="high", nickname="High", level=9)
    create_player(client, player_code="middle", nickname="Middle", level=5)

    response = client.get("/api/v1/players?sort_by=level&sort_order=desc")
    assert response.status_code == 200
    assert [item["level"] for item in response.json()["items"]] == [9, 5, 1]


def test_player_sorting_by_created_at(client, test_engine):
    older = create_player(client, player_code="older", nickname="Older")
    newer = create_player(client, player_code="newer", nickname="Newer")
    with test_engine.begin() as connection:
        connection.execute(
            update(Player)
            .where(Player.id == UUID(older["id"]))
            .values(created_at=datetime(2000, 1, 1, tzinfo=timezone.utc))
        )
        connection.execute(
            update(Player)
            .where(Player.id == UUID(newer["id"]))
            .values(created_at=datetime(2020, 1, 1, tzinfo=timezone.utc))
        )
    response = client.get("/api/v1/players?sort_by=created_at&sort_order=asc")
    assert response.status_code == 200
    assert [item["player_code"] for item in response.json()["items"]] == ["older", "newer"]


def test_keyword_search_matches_player_code_nickname_and_email(client):
    create_player(client, player_code="guild-42", nickname="Night Owl", email="owl@example.com")
    create_player(client, player_code="other", nickname="Other", email="other@example.com")
    for keyword in ("guild", "Night", "owl@example"):
        response = client.get("/api/v1/players", params={"keyword": keyword})
        assert response.status_code == 200
        assert response.json()["total"] == 1
        assert response.json()["items"][0]["player_code"] == "guild-42"


def test_status_filter(client):
    create_player(client, player_code="active", nickname="Active", status="active")
    create_player(client, player_code="banned", nickname="Banned", status="banned")
    response = client.get("/api/v1/players", params={"status": "banned"})
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["status"] == "banned"


def test_level_filter(client):
    create_player(client, player_code="low", nickname="Low", level=3)
    create_player(client, player_code="high", nickname="High", level=8)
    response = client.get("/api/v1/players", params={"level": 8})
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["level"] == 8


def test_keyword_status_level_and_sort_filters_combine(client):
    create_player(
        client, player_code="guild-active-low", nickname="Guild Low", level=2, status="active"
    )
    create_player(
        client, player_code="guild-active-high", nickname="Guild High", level=8, status="active"
    )
    create_player(
        client, player_code="guild-banned", nickname="Guild Banned", level=8, status="banned"
    )
    create_player(client, player_code="other-active", nickname="Other", level=8, status="active")

    response = client.get(
        "/api/v1/players",
        params={
            "keyword": "guild",
            "status": "active",
            "level": 8,
            "sort_by": "level",
            "sort_order": "desc",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert [item["player_code"] for item in body["items"]] == ["guild-active-high"]


def test_update_player(client):
    created = create_player(client)
    response = client.put(f"/api/v1/players/{created['id']}", json={"nickname": "Updated"})
    assert response.status_code == 200
    assert response.json()["nickname"] == "Updated"
    assert response.json()["player_code"] == "player-1"


def test_delete_player(client):
    created = create_player(client)
    response = client.delete(f"/api/v1/players/{created['id']}")
    assert response.status_code == 204
    assert client.get(f"/api/v1/players/{created['id']}").status_code == 404


def test_duplicate_player_code_returns_conflict(client):
    create_player(client)
    response = client.post(
        "/api/v1/players",
        json={"player_code": "player-1", "nickname": "Duplicate"},
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "player_code already exists."}


def test_duplicate_player_code_on_update_rolls_back(client):
    first = create_player(client, player_code="first", nickname="First")
    second = create_player(client, player_code="second", nickname="Second")

    response = client.put(
        f"/api/v1/players/{second['id']}", json={"player_code": first["player_code"]}
    )
    assert response.status_code == 409
    assert response.json() == {"detail": "player_code already exists."}
    assert client.get(f"/api/v1/players/{second['id']}").json()["player_code"] == "second"


def test_invalid_player_level_and_status_are_rejected(client):
    negative_level = client.post(
        "/api/v1/players", json={"player_code": "bad-level", "nickname": "Bad", "level": 0}
    )
    invalid_status = client.post(
        "/api/v1/players",
        json={"player_code": "bad-status", "nickname": "Bad", "status": "deleted"},
    )
    assert negative_level.status_code == 422
    assert invalid_status.status_code == 422


def test_player_timestamps_require_timezone_and_level_fits_database_integer(client):
    naive_timestamp = client.post(
        "/api/v1/players",
        json={
            "player_code": "naive-time",
            "nickname": "No timezone",
            "registered_at": "2026-12-09T12:00:00",
        },
    )
    too_large_level = client.post(
        "/api/v1/players",
        json={"player_code": "large-level", "nickname": "Too large", "level": 2147483648},
    )
    assert naive_timestamp.status_code == 422
    assert too_large_level.status_code == 422


def test_invalid_email_and_page_size_are_rejected(client):
    invalid_email = client.post(
        "/api/v1/players",
        json={"player_code": "bad-email", "nickname": "Bad", "email": "nope"},
    )
    too_many = client.get("/api/v1/players?page_size=101")
    assert invalid_email.status_code == 422
    assert too_many.status_code == 422


def test_empty_update_returns_bad_request(client):
    created = create_player(client)
    response = client.put(f"/api/v1/players/{created['id']}", json={})
    assert response.status_code == 400
