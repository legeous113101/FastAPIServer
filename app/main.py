import logging

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.routers import admin_users, auth, permissions, players, roles
from app.routes import router
from app.schemas import ErrorResponse

logger = logging.getLogger(__name__)


app = FastAPI(title="Game Management API", version="0.1.0")
app.include_router(router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(admin_users.router, prefix="/api/v1")
app.include_router(players.router, prefix="/api/v1")
app.include_router(roles.router, prefix="/api/v1")
app.include_router(permissions.router, prefix="/api/v1")


@app.exception_handler(NotFoundError)
def not_found_handler(_, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": f"{exc.resource} not found."})


@app.exception_handler(ConflictError)
def conflict_handler(_, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": exc.detail})


@app.exception_handler(BadRequestError)
def bad_request_handler(_, exc: BadRequestError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": exc.detail})


@app.exception_handler(ForbiddenError)
def forbidden_handler(_, exc: ForbiddenError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": exc.detail})


@app.exception_handler(SQLAlchemyError)
def database_error_handler(_, exc: SQLAlchemyError) -> JSONResponse:
    logger.error(
        "Database operation failed",
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get("/health", tags=["health"], responses={500: {"model": ErrorResponse}})
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
