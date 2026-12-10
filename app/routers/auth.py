from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AdminUser
from app.schemas import AccessTokenResponse, LoginRequest
from app.security import DUMMY_PASSWORD_HASH, create_access_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=AccessTokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AccessTokenResponse:
    admin = db.scalar(select(AdminUser).where(AdminUser.username == payload.username))
    candidate_hash = admin.hashed_password if admin else DUMMY_PASSWORD_HASH
    valid = verify_password(payload.password.get_secret_value(), candidate_hash)
    if admin is None or not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return AccessTokenResponse(access_token=create_access_token(admin.id))
