from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import DbSession
from app.domains.currency_catalog import router as currency_catalog_router
from app.domains.item_catalog import router as item_catalog_router
from app.domains.player_currency import router as player_currency_router
from app.domains.player_inventory import router as player_inventory_router
from app.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    TransactionCommitError,
)
from app.routers import admin_users, audit_logs, auth, permissions, players, roles
from app.routes import router
from app.schemas import ErrorResponse
from app.services.audit_logs import AuditLogWriteError, log_security_failure_safely

app = FastAPI(title="Game Management API", version="0.1.0")
app.include_router(router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(admin_users.router, prefix="/api/v1")
app.include_router(players.router, prefix="/api/v1")
app.include_router(roles.router, prefix="/api/v1")
app.include_router(permissions.router, prefix="/api/v1")
app.include_router(audit_logs.router, prefix="/api/v1")
app.include_router(item_catalog_router.router, prefix="/api/v1")
app.include_router(currency_catalog_router.router, prefix="/api/v1")
app.include_router(player_inventory_router.router, prefix="/api/v1")
app.include_router(player_currency_router.router, prefix="/api/v1")


@app.middleware("http")
async def request_tracking(request: Request, call_next):
    request.state.request_id = uuid4()
    response = await call_next(request)
    response.headers["X-Request-ID"] = str(request.state.request_id)
    return response


def _record_security_failure(request: Request, action: str, reason: str) -> None:
    bind = getattr(request.state, "audit_bind", None)
    context = getattr(request.state, "audit_context", None)
    if bind is None or context is None:
        return
    log_security_failure_safely(bind, context=context, action=action, reason=reason)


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
def forbidden_handler(request: Request, exc: ForbiddenError) -> JSONResponse:
    _record_security_failure(
        request,
        getattr(request.state, "audit_action", "auth.authorization_failure"),
        getattr(request.state, "audit_reason", "permission_denied"),
    )
    return JSONResponse(status_code=403, content={"detail": exc.detail})


@app.exception_handler(StarletteHTTPException)
def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    if exc.status_code == 401:
        _record_security_failure(
            request,
            getattr(request.state, "audit_action", "auth.authentication_failure"),
            getattr(request.state, "audit_reason", "missing_or_invalid_bearer_token"),
        )
    elif exc.status_code == 403:
        _record_security_failure(
            request,
            getattr(request.state, "audit_action", "auth.authorization_failure"),
            getattr(request.state, "audit_reason", "permission_denied"),
        )
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers,
    )


@app.exception_handler(AuditLogWriteError)
def audit_log_write_error_handler(_, __: AuditLogWriteError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.exception_handler(TransactionCommitError)
def transaction_commit_error_handler(_, __: TransactionCommitError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get("/health", tags=["health"], responses={500: {"model": ErrorResponse}})
def health(db: DbSession) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
