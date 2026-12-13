from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models import AdminUser, Permission, Role, admin_user_roles
from app.rbac import DEFAULT_ROLE_PERMISSIONS, PERMISSIONS, is_super_admin_role
from app.schemas import RoleCreate, RoleUpdate
from app.services.common import commit_or_raise_conflict

ROLE_UNIQUE_FIELDS = {"uq_roles_name": "Role name"}


def seed_rbac(db: Session) -> None:
    permissions = {
        permission.code: permission for permission in db.scalars(select(Permission)).all()
    }
    for code, (name, description) in PERMISSIONS.items():
        if code not in permissions:
            permission = Permission(code=code, name=name, description=description)
            db.add(permission)
            permissions[code] = permission
    db.flush()

    roles = {role.name: role for role in db.scalars(select(Role)).all()}
    for name in DEFAULT_ROLE_PERMISSIONS:
        if name not in roles:
            role = Role(name=name, description=f"Built-in {name} role", is_system=True)
            db.add(role)
            roles[name] = role
        else:
            roles[name].is_system = True
    db.flush()

    for role_name, codes in DEFAULT_ROLE_PERMISSIONS.items():
        roles[role_name].permissions = [permissions[code] for code in sorted(codes)]
    db.flush()


def list_roles(db: Session) -> list[Role]:
    return list(
        db.scalars(select(Role).options(selectinload(Role.permissions)).order_by(Role.name))
    )


def get_role(db: Session, role_id: UUID) -> Role:
    role = db.scalar(select(Role).where(Role.id == role_id).options(selectinload(Role.permissions)))
    if role is None:
        raise NotFoundError("Role")
    return role


def create_role(db: Session, payload: RoleCreate) -> Role:
    role = Role(name=payload.name, description=payload.description)
    db.add(role)
    commit_or_raise_conflict(db, ROLE_UNIQUE_FIELDS)
    db.refresh(role)
    return get_role(db, role.id)


def update_role(db: Session, role_id: UUID, payload: RoleUpdate) -> Role:
    role = get_role(db, role_id)
    if role.is_system:
        raise ConflictError("System roles cannot be modified.")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequestError("At least one field must be provided.")
    for field, value in changes.items():
        setattr(role, field, value)
    commit_or_raise_conflict(db, ROLE_UNIQUE_FIELDS)
    return get_role(db, role_id)


def delete_role(db: Session, role_id: UUID) -> None:
    role = get_role(db, role_id)
    if role.is_system:
        raise ConflictError("System roles cannot be deleted.")
    if role.admin_users:
        raise ConflictError("Role is assigned to administrators and cannot be deleted.")
    db.delete(role)
    db.commit()


def list_permissions(db: Session) -> list[Permission]:
    return list(db.scalars(select(Permission).order_by(Permission.code)))


def replace_role_permissions(
    db: Session, role_id: UUID, permission_ids: list[UUID], actor: AdminUser
) -> Role:
    role = get_role(db, role_id)
    if role.is_system:
        raise ConflictError("System role permissions cannot be modified.")
    if role in actor.roles:
        raise ForbiddenError(
            "Administrators cannot change permissions of a role assigned to themselves."
        )
    if len(permission_ids) != len(set(permission_ids)):
        raise BadRequestError("permission_ids must not contain duplicates.")
    permissions = (
        list(db.scalars(select(Permission).where(Permission.id.in_(permission_ids))).all())
        if permission_ids
        else []
    )
    if len(permissions) != len(permission_ids):
        raise NotFoundError("Permission")
    role.permissions = permissions
    db.commit()
    return get_role(db, role_id)


def list_admin_roles(db: Session, admin_id: UUID) -> list[Role]:
    admin = db.get(AdminUser, admin_id)
    if admin is None:
        raise NotFoundError("Admin user")
    return list(
        db.scalars(
            select(Role)
            .join(Role.admin_users)
            .where(AdminUser.id == admin_id)
            .options(selectinload(Role.permissions))
            .order_by(Role.name)
        ).all()
    )


def assign_admin_role(db: Session, admin_id: UUID, role_id: UUID, actor: AdminUser) -> list[Role]:
    if actor.id == admin_id:
        raise ForbiddenError("Administrators cannot change their own role assignments.")
    admin = db.get(AdminUser, admin_id)
    if admin is None:
        raise NotFoundError("Admin user")
    role = get_role(db, role_id)
    if is_super_admin_role(role):
        raise ForbiddenError("Super Admin can only be granted through the CLI bootstrap command.")
    if role not in admin.roles:
        admin.roles.append(role)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ConflictError("Role assignment could not be completed.") from exc
    return list_admin_roles(db, admin_id)


def remove_admin_role(db: Session, admin_id: UUID, role_id: UUID, actor: AdminUser) -> None:
    if actor.id == admin_id:
        raise ForbiddenError("Administrators cannot change their own role assignments.")
    admin = db.get(AdminUser, admin_id)
    if admin is None:
        raise NotFoundError("Admin user")
    role = get_role(db, role_id)
    if is_super_admin_role(role):
        raise ForbiddenError("Super Admin can only be managed through the CLI.")
    if role in admin.roles:
        admin.roles.remove(role)
        db.commit()


def bootstrap_super_admin(db: Session, username: str) -> None:
    seed_rbac(db)
    admin = db.scalar(select(AdminUser).where(AdminUser.username == username))
    if admin is None:
        raise NotFoundError(f"Admin user '{username}'")
    super_admin = db.scalar(select(Role).where(Role.name == "Super Admin"))
    if super_admin is None:  # seed_rbac guarantees this; fail closed if data is inconsistent.
        raise NotFoundError("Super Admin role")
    assigned_admin_ids = set(
        db.scalars(
            select(admin_user_roles.c.admin_user_id).where(
                admin_user_roles.c.role_id == super_admin.id
            )
        ).all()
    )
    if assigned_admin_ids and admin.id not in assigned_admin_ids:
        raise ConflictError("Super Admin has already been bootstrapped for another account.")
    if admin.id not in assigned_admin_ids:
        admin.roles.append(super_admin)
    db.flush()
