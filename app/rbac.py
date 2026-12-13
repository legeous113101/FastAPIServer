from app.models import Role

PERMISSIONS: dict[str, tuple[str, str]] = {
    "admin:read": ("Read administrators", "View administrators and their role assignments."),
    "admin:create": ("Create administrators", "Create administrator accounts."),
    "admin:update": ("Update administrators", "Update administrator account details."),
    "admin:delete": ("Delete administrators", "Delete administrator accounts."),
    "admin:roles:assign": (
        "Assign administrator roles",
        "Assign or remove non-system roles for other administrators.",
    ),
    "role:read": ("Read roles", "View roles and their permission assignments."),
    "role:create": ("Create roles", "Create custom roles."),
    "role:update": ("Update roles", "Update custom roles and their permissions."),
    "role:delete": ("Delete roles", "Delete custom roles that are not assigned."),
    "permission:read": ("Read permissions", "View the permission catalog."),
    "audit_log:read": ("Read audit logs", "View operational and security audit history."),
    "player:read": ("Read players", "View and search players."),
    "player:create": ("Create players", "Create players."),
    "player:update": ("Update players", "Update players."),
    "player:ban": ("Ban players", "Ban player accounts and record the reason."),
    "player:unban": ("Unban players", "Restore banned player accounts and record the reason."),
    "player:delete": ("Delete players", "Delete players."),
    "document:read": ("Read documents", "View documents."),
    "document:create": ("Create documents", "Create documents."),
    "document:update": ("Update documents", "Update documents."),
    "document:delete": ("Delete documents", "Delete documents."),
}

DEFAULT_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "Super Admin": set(PERMISSIONS),
    "Operator": {"player:read", "player:update"},
    "Viewer": {"player:read"},
}

SYSTEM_ROLE_NAMES = frozenset(DEFAULT_ROLE_PERMISSIONS)


def is_super_admin_role(role: Role) -> bool:
    return role.is_system and role.name == "Super Admin"
