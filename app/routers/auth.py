from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app.audit import make_audit_context
from app.database import DbSession
from app.dependencies import get_current_admin
from app.models import AdminUser, Permission, Role, admin_user_roles, role_permissions
from app.schemas import AccessTokenResponse, CurrentAdminResponse, LoginRequest
from app.security import DUMMY_PASSWORD_HASH, create_access_token, verify_password
from app.services.audit_logs import record_security_event

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get(
    "/me",
    response_model=CurrentAdminResponse,
    responses={401: {"description": "Missing, invalid, or expired access token."}},
    summary="Get Current Admin",
)
def get_me(db: DbSession, admin: AdminUser = Depends(get_current_admin)) -> CurrentAdminResponse:
    permission_codes = db.scalars(
        select(Permission.code)
        .distinct()
        .select_from(admin_user_roles)
        .join(Role, Role.id == admin_user_roles.c.role_id)
        .join(role_permissions, role_permissions.c.role_id == Role.id)
        .join(Permission, Permission.id == role_permissions.c.permission_id)
        .where(admin_user_roles.c.admin_user_id == admin.id)
        .order_by(Permission.code)
    ).all()
    return CurrentAdminResponse(
        id=admin.id,
        username=admin.username,
        email=admin.email,
        permission_codes=permission_codes,
    )


@router.post("/login", response_model=AccessTokenResponse)
def login(payload: LoginRequest, request: Request, db: DbSession) -> AccessTokenResponse:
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
