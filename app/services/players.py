from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.exceptions import BadRequestError, NotFoundError
from app.models import Player
from app.schemas import PlayerCreate, PlayerUpdate
from app.services.common import commit_or_raise_conflict

UNIQUE_FIELDS = {"uq_players_player_code": "player_code"}


def create_player(db: Session, payload: PlayerCreate) -> Player:
    values = payload.model_dump()
    if values["registered_at"] is None:
        values.pop("registered_at")
    player = Player(**values)
    db.add(player)
    commit_or_raise_conflict(db, UNIQUE_FIELDS)
    db.refresh(player)
    return player


def list_players(
    db: Session,
    page: int,
    page_size: int,
    keyword: str | None,
    status: str | None,
    level: int | None,
    sort_by: str,
    sort_order: str,
) -> tuple[list[Player], int]:
    query = select(Player)
    filters = []
    if keyword:
        pattern = f"%{keyword.strip()}%"
        filters.append(
            or_(
                Player.player_code.ilike(pattern),
                Player.nickname.ilike(pattern),
                Player.email.ilike(pattern),
            )
        )
    if status:
        filters.append(Player.status == status)
    if level is not None:
        filters.append(Player.level == level)
    if filters:
        query = query.where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    sort_column = getattr(Player, sort_by)
    ordering = sort_column.asc() if sort_order == "asc" else sort_column.desc()
    players = db.scalars(
        query.order_by(ordering, Player.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(players), total


def get_player(db: Session, player_id: UUID) -> Player:
    player = db.get(Player, player_id)
    if player is None:
        raise NotFoundError("Player")
    return player


def update_player(db: Session, player_id: UUID, payload: PlayerUpdate) -> Player:
    player = get_player(db, player_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("At least one field must be provided.")
    for field, value in changes.items():
        setattr(player, field, value)
    commit_or_raise_conflict(db, UNIQUE_FIELDS)
    db.refresh(player)
    return player


def delete_player(db: Session, player_id: UUID) -> None:
    player = get_player(db, player_id)
    db.delete(player)
    db.commit()
