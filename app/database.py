import logging
from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)

UNIQUE_CONSTRAINT_MESSAGES = {
    "uq_admin_users_username": "username already exists.",
    "uq_admin_users_email": "email already exists.",
    "uq_players_player_code": "player_code already exists.",
    "uq_roles_name": "name already exists.",
    "uq_permissions_code": "code already exists.",
    "uq_item_definitions_code": "item code already exists.",
    "uq_currency_definitions_code": "currency code already exists.",
    "uq_inventory_transactions_operation_id": "operation_id has already been used.",
    "uq_currency_transactions_operation_id": "operation_id has already been used.",
}
UNIQUE_COLUMN_MESSAGES = {
    "admin_users.username": "username already exists.",
    "admin_users.email": "email already exists.",
    "players.player_code": "player_code already exists.",
    "roles.name": "name already exists.",
    "permissions.code": "code already exists.",
    "item_definitions.code": "item code already exists.",
    "currency_definitions.code": "currency code already exists.",
    "inventory_transactions.operation_id": "operation_id has already been used.",
    "currency_transactions.operation_id": "operation_id has already been used.",
}


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@contextmanager
def transaction_scope(session: Session):
    """Commit once on success and roll back any failed request transaction."""
    from app.exceptions import ConflictError, TransactionCommitError

    session.begin()
    try:
        yield session
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        message = str(exc.orig)
        detail = UNIQUE_CONSTRAINT_MESSAGES.get(constraint or "")
        if detail is None:
            detail = next(
                (value for column, value in UNIQUE_COLUMN_MESSAGES.items() if column in message),
                None,
            )
        if detail is None and "FOREIGN KEY constraint failed" in message:
            detail = "The record is referenced by dependent data and cannot be deleted."
        if detail is None:
            detail = {
                "fk_player_inventory_player": "Player has inventory data and cannot be deleted.",
                "fk_player_inventory_item": "Item has inventory data and cannot be deleted.",
                "fk_inventory_transactions_player": "Player has inventory history and cannot be deleted.",
                "fk_inventory_transactions_item": "Item has inventory history and cannot be deleted.",
                "fk_player_currencies_player": "Player has currency balances and cannot be deleted.",
                "fk_player_currencies_currency": "Currency has player balances and cannot be deleted.",
                "fk_currency_transactions_player": "Player has currency history and cannot be deleted.",
                "fk_currency_transactions_currency": "Currency has currency history and cannot be deleted.",
            }.get(constraint or "")
        if detail is not None:
            raise ConflictError(detail) from exc
        logger.error(
            "database_integrity_error constraint=%s error_type=%s",
            constraint or "unknown",
            type(exc).__name__,
        )
        raise TransactionCommitError(
            "The transaction could not be committed due to a database constraint."
        ) from exc
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error("database_transaction_failed error_type=%s", type(exc).__name__)
        raise TransactionCommitError("The transaction could not be committed.") from exc
    except BaseException:
        session.rollback()
        raise


def get_db() -> Generator[Session, None, None]:
    """One request-scoped transaction shared by authentication and business services."""
    with SessionLocal() as session, transaction_scope(session):
        yield session


DbSession = Annotated[Session, Depends(get_db, scope="function")]
