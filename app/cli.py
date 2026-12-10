import argparse
from getpass import getpass

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from app.database import SessionLocal
from app.models import AdminUser
from app.security import hash_password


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
        db.add(AdminUser(username=username, email=email, hashed_password=hash_password(password)))
    print(f"Admin user '{username}' created.")


def set_admin_password(username: str) -> None:
    password = _prompt_password()
    with SessionLocal.begin() as db:
        admin = db.scalar(select(AdminUser).where(AdminUser.username == username))
        if admin is None:
            raise ValueError(f"Admin user '{username}' does not exist.")
        admin.hashed_password = hash_password(password)
    print(f"Password updated for admin user '{username}'.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage game platform admin credentials.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("create-admin", help="Create the first or a subsequent admin user")
    set_password = commands.add_parser(
        "set-admin-password", help="Set or reset an existing admin user's password"
    )
    set_password.add_argument("username")
    args = parser.parse_args()
    try:
        if args.command == "create-admin":
            create_admin()
        else:
            set_admin_password(args.username)
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
