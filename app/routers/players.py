from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.audit import AuditContext
from app.database import DbSession
from app.dependencies import get_audit_context, require_permission
from app.schemas import (
    AwareDatetime,
    ErrorResponse,
    PageResponse,
    PlayerBanRequest,
    PlayerCreate,
    PlayerResponse,
    PlayerStatus,
    PlayerUnbanRequest,
)
from app.services import players

router = APIRouter(prefix="/players", tags=["players"])


@router.post(
    "",
    response_model=PlayerResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player:create"))],
)
def create_player(
    payload: PlayerCreate,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return players.create_player(db, payload, audit)


@router.get(
    "",
    response_model=PageResponse[PlayerResponse],
    dependencies=[Depends(require_permission("player:read"))],
)
def list_players(
    db: DbSession,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, min_length=1, max_length=100),
    status_filter: PlayerStatus | None = Query(default=None, alias="status"),
    level: int | None = Query(default=None, ge=1, le=2_147_483_647),
    player_id: UUID | None = None,
    registered_after: AwareDatetime | None = None,
    registered_before: AwareDatetime | None = None,
    sort_by: Literal["created_at", "updated_at", "level"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
):
    if registered_after and registered_before and registered_after > registered_before:
        from app.exceptions import BadRequestError

        raise BadRequestError("registered_after must not be later than registered_before.")
    result, total = players.list_players(
        db,
        page,
        page_size,
        keyword,
        player_id,
        status_filter,
        level,
        registered_after,
        registered_before,
        sort_by,
        sort_order,
    )
    return PageResponse[PlayerResponse](
        items=result,
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get(
    "/{player_id}",
    response_model=PlayerResponse,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player:read"))],
)
def get_player(player_id: UUID, db: DbSession):
    return players.get_player(db, player_id)


# Player profile updates are intentionally disabled until the editable fields are
# agreed upon. Game-owned fields such as nickname and level must not be changed here.
# Keep the service/schema available for future discussion, but do not register a PUT route.
# @router.put(
#     "/{player_id}",
#     response_model=PlayerResponse,
#     responses={
#         400: {"model": ErrorResponse},
#         404: {"model": ErrorResponse},
#         409: {"model": ErrorResponse},
#     },
#     dependencies=[Depends(require_permission("player:update"))],
# )
# def update_player(
#     player_id: UUID,
#     payload: PlayerUpdate,
#     db: DbSession,
#     audit: AuditContext = Depends(get_audit_context),
# ):
#     return players.update_player(db, player_id, payload, audit)


@router.delete(
    "/{player_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player:delete"))],
)
def delete_player(
    player_id: UUID, db: DbSession, audit: AuditContext = Depends(get_audit_context)
) -> Response:
    players.delete_player(db, player_id, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{player_id}/ban",
    response_model=PlayerResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player:ban"))],
)
def ban_player(
    player_id: UUID,
    payload: PlayerBanRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return players.ban_player(db, player_id, payload.reason, audit)


@router.post(
    "/{player_id}/unban",
    response_model=PlayerResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player:unban"))],
)
def unban_player(
    player_id: UUID,
    payload: PlayerUnbanRequest,
    db: DbSession,
    audit: AuditContext = Depends(get_audit_context),
):
    return players.unban_player(db, player_id, payload.reason, audit)
