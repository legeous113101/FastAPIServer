import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.audit import AuditContext
from app.database import SessionLocal
from app.exceptions import ConflictError, NotFoundError
from app.models import AdminUser
from app.security import hash_password
from app.services.audit_logs import append_business_log
from app.services.rbac import bootstrap_super_admin, seed_rbac


def _prompt_password() -> str:
    password = getpass("Password (minimum 12 characters): ")
    confirmation = getpass("Confirm password: ")
    if password != confirmation:
        raise ValueError("Passwords do not match.")
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must be between 12 and 128 characters.")
    return password


def create_admin() -> None:
    username = input("Username: ").strip()
    email = str(TypeAdapter(EmailStr).validate_python(input("Email: ").strip()))
    password = _prompt_password()
    if not username or len(username) > 100:
        raise ValueError("Username must contain 1 to 100 characters.")
    with SessionLocal.begin() as db:
        if db.scalar(select(AdminUser).where(AdminUser.username == username)):
            raise ValueError("Username already exists.")
        if db.scalar(select(AdminUser).where(AdminUser.email == email)):
            raise ValueError("Email already exists.")
        admin = AdminUser(username=username, email=email, hashed_password=hash_password(password))
        db.add(admin)
        db.flush()
        append_business_log(
            db,
            context=AuditContext(actor_type="system"),
            action="admin.create",
            resource_type="admin_user",
            resource_id=admin.id,
            old_values=None,
            new_values={"username": username, "email": email},
        )
    print(f"Admin user '{username}' created.")


def set_admin_password(username: str) -> None:
    password = _prompt_password()
    with SessionLocal.begin() as db:
        admin = db.scalar(select(AdminUser).where(AdminUser.username == username))
        if admin is None:
            raise ValueError(f"Admin user '{username}' does not exist.")
        admin.hashed_password = hash_password(password)
        append_business_log(
            db,
            context=AuditContext(actor_type="system"),
            action="admin.password.reset",
            resource_type="admin_user",
            resource_id=admin.id,
            old_values={"credential_changed": False},
            new_values={"credential_changed": True},
        )
    print(f"Password updated for admin user '{username}'.")


def seed_rbac_data() -> None:
    with SessionLocal.begin() as db:
        seed_rbac(db)
    print("RBAC permissions and default roles are ready.")


def bootstrap_super_admin_user(username: str) -> None:
    with SessionLocal.begin() as db:
        bootstrap_super_admin(db, username)
    print(f"'{username}' is the bootstrapped Super Admin.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage game platform admin credentials.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-admin", help="Create the first or a subsequent admin user")
    set_password = commands.add_parser(
        "set-admin-password", help="Set or reset an existing admin user's password"
    )
    set_password.add_argument("username")
    commands.add_parser(
        "seed-rbac", help="Create or safely refresh RBAC permissions and default roles"
    )
    bootstrap = commands.add_parser(
        "bootstrap-super-admin", help="Grant the initial Super Admin role to one existing admin"
    )
    bootstrap.add_argument("username")
    args = parser.parse_args()
    try:
        if args.command == "create-admin":
            create_admin()
        elif args.command == "set-admin-password":
            set_admin_password(args.username)
        elif args.command == "seed-rbac":
            seed_rbac_data()
        else:
            bootstrap_super_admin_user(args.username)
    except ValueError as exc:
        parser.error(str(exc))
    except (ConflictError, NotFoundError) as exc:
        parser.error(getattr(exc, "detail", None) or getattr(exc, "resource", str(exc)))


if __name__ == "__main__":
    main()
