from pathlib import Path
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text

from app.config import settings
from app.models import AdminUser, Document


def test_migrations_upgrade_downgrade_preserve_legacy_documents(tmp_path):
    database_path = tmp_path / "migration-test.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"
    previous_url = settings.database_url
    settings.database_url = database_url
    alembic_ini = Path(__file__).parents[1] / "alembic.ini"
    config = Config(str(alembic_ini))
    engine = create_engine(database_url)

    try:
        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert {"documents", "admin_users", "players", "alembic_version"}.issubset(
            set(inspector.get_table_names())
        )

        admin_columns = {column["name"]: column for column in inspector.get_columns("admin_users")}
        assert admin_columns["id"]["nullable"] is False
        assert admin_columns["username"]["nullable"] is False
        assert admin_columns["email"]["nullable"] is False
        assert admin_columns["created_at"]["nullable"] is False
        assert admin_columns["updated_at"]["nullable"] is False
        admin_unique = {
            constraint["name"] for constraint in inspector.get_unique_constraints("admin_users")
        }
        assert {"uq_admin_users_username", "uq_admin_users_email"}.issubset(admin_unique)
        admin_pk = inspector.get_pk_constraint("admin_users")["constrained_columns"]
        assert admin_pk == ["id"]

        player_columns = {column["name"]: column for column in inspector.get_columns("players")}
        assert player_columns["id"]["nullable"] is False
        assert player_columns["player_code"]["nullable"] is False
        assert player_columns["email"]["nullable"] is True
        assert player_columns["level"]["default"] == "1"
        assert player_columns["status"]["default"] == "'active'"
        assert player_columns["registered_at"]["nullable"] is False
        assert player_columns["last_login_at"]["nullable"] is True
        assert player_columns["created_at"]["nullable"] is False
        assert player_columns["updated_at"]["nullable"] is False
        assert inspect(engine).get_pk_constraint("players")["constrained_columns"] == ["id"]
        player_unique = {
            constraint["name"] for constraint in inspector.get_unique_constraints("players")
        }
        assert "uq_players_player_code" in player_unique
        player_checks = {
            constraint["name"] for constraint in inspector.get_check_constraints("players")
        }
        assert {"ck_players_level_min_1", "ck_players_status_allowed"}.issubset(player_checks)

        with engine.begin() as connection:
            connection.execute(
                Document.__table__.insert().values(
                    id=UUID("84e59f31-eeb9-4521-8d1b-58ba5e6f372d"),
                    title="legacy",
                    content="keep me through downgrade",
                )
            )

        command.downgrade(config, "20261209_01")
        downgraded_tables = set(inspect(engine).get_table_names())
        assert "documents" in downgraded_tables
        assert "players" not in downgraded_tables
        assert "admin_users" not in downgraded_tables
        with engine.connect() as connection:
            legacy = connection.execute(select(Document.__table__.c.content)).scalar_one()
        assert legacy == "keep me through downgrade"

        command.upgrade(config, "head")
        command.check(config)
        assert {"admin_users", "players"}.issubset(set(inspect(engine).get_table_names()))
    finally:
        engine.dispose()
        settings.database_url = previous_url
        database_path.unlink(missing_ok=True)


def test_admin_password_migration_preserves_existing_users_and_downgrades(tmp_path):
    database_path = tmp_path / "admin-auth-migration.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"
    previous_url = settings.database_url
    settings.database_url = database_url
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, "20261209_02")
        with engine.begin() as connection:
            connection.execute(
                AdminUser.__table__.insert().values(
                    id=UUID("48171c12-a0d8-4d0e-b1df-abff1d86061d"),
                    username="legacy-admin",
                    email="legacy@example.com",
                )
            )
        command.upgrade(config, "head")
        columns = {column["name"]: column for column in inspect(engine).get_columns("admin_users")}
        assert columns["hashed_password"]["nullable"] is True
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT username, hashed_password FROM admin_users WHERE username='legacy-admin'"
                )
            ).one()
        assert row == ("legacy-admin", None)

        command.downgrade(config, "20261209_02")
        assert "hashed_password" not in {
            column["name"] for column in inspect(engine).get_columns("admin_users")
        }
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT username FROM admin_users WHERE username='legacy-admin'")
                ).scalar_one()
                == "legacy-admin"
            )
    finally:
        engine.dispose()
        settings.database_url = previous_url
        database_path.unlink(missing_ok=True)
