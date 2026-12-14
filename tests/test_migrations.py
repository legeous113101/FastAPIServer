import json
from pathlib import Path
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import DatabaseError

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
        assert {"roles", "permissions", "admin_user_roles", "role_permissions"}.issubset(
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


def test_catalog_migration_creates_and_drops_domain_tables(tmp_path):
    database_path = tmp_path / "catalog-migration.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"
    previous_url = settings.database_url
    settings.database_url = database_url
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, "20261213_06")
        command.upgrade(config, "head")

        inspector = inspect(engine)
        for table_name, unique_name, index_name in (
            (
                "item_definitions",
                "uq_item_definitions_code",
                "ix_item_definitions_is_active",
            ),
            (
                "currency_definitions",
                "uq_currency_definitions_code",
                "ix_currency_definitions_is_active",
            ),
        ):
            columns = {column["name"]: column for column in inspector.get_columns(table_name)}
            assert columns["id"]["nullable"] is False
            assert columns["code"]["nullable"] is False
            assert columns["name"]["nullable"] is False
            assert columns["description"]["nullable"] is True
            assert columns["is_active"]["nullable"] is False
            assert columns["is_active"]["default"] == "true"
            assert unique_name in {
                constraint["name"] for constraint in inspector.get_unique_constraints(table_name)
            }
            assert index_name in {index["name"] for index in inspector.get_indexes(table_name)}

        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO item_definitions "
                    "(id, code, name, is_active) VALUES "
                    "('00000000-0000-0000-0000-000000000001', 'legacy_item', 'Legacy Item', 1)"
                )
            )
        command.downgrade(config, "20261213_06")
        assert "item_definitions" not in inspect(engine).get_table_names()
        assert "currency_definitions" not in inspect(engine).get_table_names()
        assert "players" in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        command.check(config)
    finally:
        engine.dispose()
        settings.database_url = previous_url
        database_path.unlink(missing_ok=True)


def test_player_inventory_migration_backfills_item_rules_and_reverses(tmp_path):
    database_path = tmp_path / "player-inventory-migration.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"
    previous_url = settings.database_url
    settings.database_url = database_url
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    engine = create_engine(database_url)
    legacy_item_id = UUID("a784f7cf-fdf2-4923-ac4c-7dce85885d38")
    try:
        command.upgrade(config, "20261214_07")
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO item_definitions (id, code, name, is_active) "
                    "VALUES (:id, 'old_item', 'Old Item', 1)"
                ),
                {"id": str(legacy_item_id)},
            )

        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert {"player_inventory", "inventory_transactions"}.issubset(
            set(inspector.get_table_names())
        )
        item_columns = {
            column["name"]: column for column in inspector.get_columns("item_definitions")
        }
        assert item_columns["is_stackable"]["nullable"] is False
        assert item_columns["max_stack"]["nullable"] is False
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT is_stackable, max_stack FROM item_definitions WHERE id=:id"),
                {"id": str(legacy_item_id)},
            ).one() == (1, 9999)

        inventory_constraints = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("player_inventory")
        }
        assert "uq_player_inventory_player_item_stack" in inventory_constraints
        transaction_constraints = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("inventory_transactions")
        }
        assert "uq_inventory_transactions_operation_id" in transaction_constraints
        inventory_fks = inspector.get_foreign_keys("player_inventory")
        assert {fk["referred_table"] for fk in inventory_fks} == {"players", "item_definitions"}
        transaction_fks = inspector.get_foreign_keys("inventory_transactions")
        assert {fk["referred_table"] for fk in transaction_fks} == {
            "players",
            "item_definitions",
            "admin_users",
        }

        command.downgrade(config, "20261214_07")
        tables = set(inspect(engine).get_table_names())
        assert "player_inventory" not in tables
        assert "inventory_transactions" not in tables
        assert "max_stack" not in {
            column["name"] for column in inspect(engine).get_columns("item_definitions")
        }
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT code FROM item_definitions WHERE id=:id"),
                    {"id": str(legacy_item_id)},
                ).scalar_one()
                == "old_item"
            )
        command.upgrade(config, "head")
        command.check(config)
    finally:
        engine.dispose()
        settings.database_url = previous_url
        database_path.unlink(missing_ok=True)


def test_player_currency_migration_constraints_and_reversibility(tmp_path):
    database_path = tmp_path / "player-currency-migration.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"
    previous_url = settings.database_url
    settings.database_url = database_url
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, "20261215_08")
        command.upgrade(config, "head")
        inspector = inspect(engine)
        assert {"player_currencies", "currency_transactions"}.issubset(
            set(inspector.get_table_names())
        )
        balance_columns = {
            column["name"]: column for column in inspector.get_columns("player_currencies")
        }
        assert balance_columns["balance"]["type"].__class__.__name__ == "BIGINT"
        assert balance_columns["balance"]["default"].strip("'") == "0"
        assert {"uq_player_currencies_player_currency"}.issubset(
            {
                constraint["name"]
                for constraint in inspector.get_unique_constraints("player_currencies")
            }
        )
        assert "ck_player_currencies_balance_nonnegative" in {
            constraint["name"]
            for constraint in inspector.get_check_constraints("player_currencies")
        }
        transaction_uniques = {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("currency_transactions")
        }
        assert "uq_currency_transactions_operation_id" in transaction_uniques
        transaction_fks = {
            fk["referred_table"] for fk in inspector.get_foreign_keys("currency_transactions")
        }
        assert transaction_fks == {"players", "currency_definitions", "admin_users"}
        assert "ix_currency_transactions_player_created" in {
            index["name"] for index in inspector.get_indexes("currency_transactions")
        }

        command.downgrade(config, "20261215_08")
        assert "player_currencies" not in inspect(engine).get_table_names()
        assert "currency_transactions" not in inspect(engine).get_table_names()
        assert "currency_definitions" in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        command.check(config)
    finally:
        engine.dispose()
        settings.database_url = previous_url
        database_path.unlink(missing_ok=True)


def test_rbac_migration_preserves_admin_and_has_expected_constraints(tmp_path):
    database_path = tmp_path / "rbac-migration.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"
    previous_url = settings.database_url
    settings.database_url = database_url
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    engine = create_engine(database_url)
    admin_id = UUID("a65de56e-103d-4386-9237-ea12d1820bb4")
    try:
        command.upgrade(config, "20261210_03")
        with engine.begin() as connection:
            connection.execute(
                AdminUser.__table__.insert().values(
                    id=admin_id,
                    username="preserved-admin",
                    email="preserved@example.com",
                )
            )
        command.upgrade(config, "head")

        inspector = inspect(engine)
        expected_tables = {"roles", "permissions", "admin_user_roles", "role_permissions"}
        assert expected_tables.issubset(set(inspector.get_table_names()))
        assert inspector.get_unique_constraints("roles")[0]["name"] == "uq_roles_name"
        assert inspector.get_unique_constraints("permissions")[0]["name"] == "uq_permissions_code"
        assert inspector.get_pk_constraint("admin_user_roles")["constrained_columns"] == [
            "admin_user_id",
            "role_id",
        ]
        assert inspector.get_pk_constraint("role_permissions")["constrained_columns"] == [
            "role_id",
            "permission_id",
        ]
        admin_role_foreign_keys = {
            (fk["constrained_columns"][0], fk["referred_table"])
            for fk in inspector.get_foreign_keys("admin_user_roles")
        }
        assert admin_role_foreign_keys == {("admin_user_id", "admin_users"), ("role_id", "roles")}
        role_permission_foreign_keys = {
            (fk["constrained_columns"][0], fk["referred_table"])
            for fk in inspector.get_foreign_keys("role_permissions")
        }
        assert role_permission_foreign_keys == {
            ("role_id", "roles"),
            ("permission_id", "permissions"),
        }
        assert "ix_admin_user_roles_role_id" in {
            index["name"] for index in inspector.get_indexes("admin_user_roles")
        }
        assert "ix_role_permissions_permission_id" in {
            index["name"] for index in inspector.get_indexes("role_permissions")
        }
        with engine.connect() as connection:
            assert (
                connection.scalar(select(AdminUser.username).where(AdminUser.id == admin_id))
                == "preserved-admin"
            )

        command.downgrade(config, "20261210_03")
        assert not expected_tables.intersection(set(inspect(engine).get_table_names()))
        with engine.connect() as connection:
            assert (
                connection.scalar(select(AdminUser.username).where(AdminUser.id == admin_id))
                == "preserved-admin"
            )
    finally:
        engine.dispose()
        settings.database_url = previous_url
        database_path.unlink(missing_ok=True)


def test_audit_log_migration_is_json_indexed_append_only_and_reversible(tmp_path):
    database_path = tmp_path / "audit-log-migration.sqlite"
    database_url = f"sqlite:///{database_path.as_posix()}"
    previous_url = settings.database_url
    settings.database_url = database_url
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    engine = create_engine(database_url)
    try:
        command.upgrade(config, "20261213_05")
        preserved_player_id = UUID("00000000-0000-0000-0000-000000000021")
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO players (id, player_code, nickname, level, status, registered_at) "
                    "VALUES (:id, 'legacy-banned', 'Legacy', 1, 'banned', '2026-01-01T00:00:00+00:00')"
                ),
                {"id": str(preserved_player_id)},
            )
        command.upgrade(config, "head")
        inspector = inspect(engine)
        columns = {column["name"]: column for column in inspector.get_columns("audit_logs")}
        assert columns["old_values"]["type"].__class__.__name__ in {"JSON", "JSONB"}
        assert columns["new_values"]["type"].__class__.__name__ in {"JSON", "JSONB"}
        assert columns["actor_id"]["nullable"] is True
        assert columns["created_at"]["nullable"] is False
        assert inspect(engine).get_foreign_keys("audit_logs") == []
        player_columns = {column["name"]: column for column in inspector.get_columns("players")}
        assert player_columns["banned_at"]["nullable"] is True
        assert player_columns["ban_reason"]["nullable"] is True
        assert player_columns["banned_by"]["nullable"] is True
        banned_by_fk = next(
            fk
            for fk in inspector.get_foreign_keys("players")
            if fk["constrained_columns"] == ["banned_by"]
        )
        assert banned_by_fk["referred_table"] == "admin_users"
        assert banned_by_fk["options"]["ondelete"] == "SET NULL"
        assert {
            "ix_players_banned_by",
            "ix_players_created_at",
            "ix_players_updated_at",
            "ix_players_registered_at",
            "ix_players_status_registered_at",
        }.issubset({index["name"] for index in inspector.get_indexes("players")})
        with engine.connect() as connection:
            legacy = connection.execute(
                text("SELECT status, banned_at, ban_reason, banned_by FROM players WHERE id=:id"),
                {"id": str(preserved_player_id)},
            ).one()
        assert legacy == ("banned", None, None, None)
        assert {
            "ix_audit_logs_created_at",
            "ix_audit_logs_actor_created_at",
            "ix_audit_logs_action_created_at",
            "ix_audit_logs_resource_created_at",
            "ix_audit_logs_status_created_at",
            "ix_audit_logs_request_id",
        }.issubset({index["name"] for index in inspector.get_indexes("audit_logs")})

        from app.models import AuditLog

        with engine.begin() as connection:
            connection.execute(
                AuditLog.__table__.insert().values(
                    id=UUID("00000000-0000-0000-0000-000000000001"),
                    actor_type="system",
                    action="seed.test",
                    resource_type="security",
                    old_values={"event": "ok"},
                    new_values={"value": 1},
                    status="success",
                    request_id=UUID("00000000-0000-0000-0000-000000000002"),
                )
            )
        with engine.connect() as connection:
            row = connection.execute(text("SELECT old_values, new_values FROM audit_logs")).one()
            assert json.loads(row.old_values) == {"event": "ok"}
            assert json.loads(row.new_values) == {"value": 1}
            try:
                connection.execute(text("UPDATE audit_logs SET action='changed'"))
            except DatabaseError as exc:
                assert "append-only" in str(exc)
            else:
                raise AssertionError("Audit log rows must reject updates.")
            try:
                connection.execute(text("DELETE FROM audit_logs"))
            except DatabaseError as exc:
                assert "append-only" in str(exc)
            else:
                raise AssertionError("Audit log rows must reject deletes.")

        command.downgrade(config, "20261213_05")
        assert "audit_logs" in inspect(engine).get_table_names()
        assert "players" in inspect(engine).get_table_names()
        assert "banned_at" not in {
            column["name"] for column in inspect(engine).get_columns("players")
        }
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT player_code FROM players WHERE id=:id"),
                    {"id": str(preserved_player_id)},
                ).scalar_one()
                == "legacy-banned"
            )
        command.upgrade(config, "head")
        command.downgrade(config, "20261213_04")
        assert "audit_logs" not in inspect(engine).get_table_names()
        command.upgrade(config, "head")
        command.check(config)
    finally:
        engine.dispose()
        settings.database_url = previous_url
        database_path.unlink(missing_ok=True)
