from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import make_audit_context
from app.database import get_db
from app.models import AdminUser
from app.schemas import AccessTokenResponse, LoginRequest
from app.security import DUMMY_PASSWORD_HASH, create_access_token, verify_password
from app.services.audit_logs import record_security_event

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=AccessTokenResponse)
def login(
    payload: LoginRequest, request: Request, db: Session = Depends(get_db)
) -> AccessTokenResponse:
    request.state.audit_bind = db.get_bind()
    request.state.audit_context = make_audit_context(request, actor_type="admin")
    admin = db.scalar(select(AdminUser).where(AdminUser.username == payload.username))
    candidate_hash = admin.hashed_password if admin else DUMMY_PASSWORD_HASH
    valid = verify_password(payload.password.get_secret_value(), candidate_hash)
    if admin is None or not valid:
        request.state.audit_action = "auth.login"
        request.state.audit_reason = "invalid_credentials"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    context = make_audit_context(request, admin)
    request.state.audit_context = context
    record_security_event(
        db.get_bind(),
        context=context,
        action="auth.login",
        reason="login_succeeded",
        status="success",
    )
    return AccessTokenResponse(access_token=create_access_token(admin.id))
