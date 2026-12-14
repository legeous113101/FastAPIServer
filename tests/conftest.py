import os
import secrets

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(48))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import model_registry  # noqa: F401 — ensure all models are registered
from app.database import Base, get_db, transaction_scope
from app.main import app
from app.models import AdminUser, Role
from app.security import create_access_token, hash_password
from app.services.rbac import seed_rbac

TEST_PASSWORD_HASH = hash_password("TestOnlyPassword123!")


@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db_override(test_engine):
    def override_get_db():
        with Session(test_engine) as session, transaction_scope(session):
            yield session

    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def test_admin(test_engine):
    from uuid import uuid4

    with Session(test_engine) as session:
        admin = AdminUser(
            id=uuid4(),
            username="test-actor",
            email="test-actor@example.com",
            hashed_password=TEST_PASSWORD_HASH,
        )
        session.add(admin)
        seed_rbac(session)
        super_admin_role = session.scalar(select(Role).where(Role.name == "Super Admin"))
        admin.roles.append(super_admin_role)
        session.commit()
        session.refresh(admin)
        return admin


@pytest.fixture
def client(db_override, test_admin):
    with TestClient(
        app, headers={"Authorization": f"Bearer {create_access_token(test_admin.id)}"}
    ) as test_client:
        yield test_client


@pytest.fixture
def unauthenticated_client(db_override):
    with TestClient(app) as test_client:
        yield test_client
