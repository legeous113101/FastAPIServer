from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.audit import AuditContext
from app.database import get_db
from app.dependencies import get_audit_context, require_permission
from app.schemas import (
    ErrorResponse,
    PageResponse,
    PlayerCreate,
    PlayerResponse,
    PlayerStatus,
    PlayerUpdate,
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
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
):
    return players.create_player(db, payload, audit)


@router.get(
    "",
    response_model=PageResponse[PlayerResponse],
    dependencies=[Depends(require_permission("player:read"))],
)
def list_players(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, min_length=1, max_length=100),
    status_filter: PlayerStatus | None = Query(default=None, alias="status"),
    level: int | None = Query(default=None, ge=1, le=2_147_483_647),
    sort_by: Literal["created_at", "level"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc",
    db: Session = Depends(get_db),
):
    result, total = players.list_players(
        db, page, page_size, keyword, status_filter, level, sort_by, sort_order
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
def get_player(player_id: UUID, db: Session = Depends(get_db)):
    return players.get_player(db, player_id)


@router.put(
    "/{player_id}",
    response_model=PlayerResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
    dependencies=[Depends(require_permission("player:update"))],
)
def update_player(
    player_id: UUID,
    payload: PlayerUpdate,
    db: Session = Depends(get_db),
    audit: AuditContext = Depends(get_audit_context),
):
    return players.update_player(db, player_id, payload, audit)


@router.delete(
    "/{player_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={404: {"model": ErrorResponse}},
    dependencies=[Depends(require_permission("player:delete"))],
)
def delete_player(
    player_id: UUID, db: Session = Depends(get_db), audit: AuditContext = Depends(get_audit_context)
) -> Response:
    players.delete_player(db, player_id, audit)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
