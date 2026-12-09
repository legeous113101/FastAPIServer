from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.exceptions import ConflictError


def commit_or_raise_conflict(db: Session, fields_by_constraint: dict[str, str]) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        diagnostic = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        message = str(exc.orig)
        for constraint, field in fields_by_constraint.items():
            if constraint in (diagnostic or "") or field in message:
                raise ConflictError(f"{field} already exists.") from exc
        raise ConflictError("The record violates a database constraint.") from exc
