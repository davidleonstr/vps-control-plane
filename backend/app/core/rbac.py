"""Role to permission mapping. Every non public route declares one permission."""

SUPER_ADMIN = "SuperAdmin"
DEVOPS = "DevOps"
DEVELOPER = "Developer"
AUDITOR = "Auditor"
ROLES = (SUPER_ADMIN, DEVOPS, DEVELOPER, AUDITOR)

_EVERYONE = frozenset(ROLES)

PERMISSIONS: dict[str, frozenset[str]] = {
    "account:self": _EVERYONE,
    "metrics:read": _EVERYONE,
    "processes:read": _EVERYONE,
    "processes:signal": frozenset({SUPER_ADMIN, DEVOPS}),
    "audit:read": frozenset({SUPER_ADMIN, AUDITOR}),
    "users:read": frozenset({SUPER_ADMIN, AUDITOR}),
    "users:write": frozenset({SUPER_ADMIN}),
    "terminal:use": frozenset({SUPER_ADMIN}),
    "logs:read": frozenset({SUPER_ADMIN, DEVOPS, DEVELOPER}),
    "logs:read_sensitive": frozenset({SUPER_ADMIN, DEVOPS}),
    "logs:manage": frozenset({SUPER_ADMIN}),
    "files:read": frozenset({SUPER_ADMIN, DEVOPS, DEVELOPER}),
    "files:write": frozenset({SUPER_ADMIN, DEVOPS, DEVELOPER}),
    "files:chown": frozenset({SUPER_ADMIN}),
    "host:read": frozenset({SUPER_ADMIN, DEVOPS, AUDITOR}),
    "firewall:manage": frozenset({SUPER_ADMIN}),
    "services:manage": frozenset({SUPER_ADMIN, DEVOPS}),
    "cron:manage": frozenset({SUPER_ADMIN, DEVOPS}),
    "database:manage": frozenset({SUPER_ADMIN, DEVOPS}),
    "database:destroy": frozenset({SUPER_ADMIN}),
    "ssh:read": frozenset({SUPER_ADMIN, AUDITOR}),
    "ssh:manage": frozenset({SUPER_ADMIN}),
    "secrets:read": frozenset({SUPER_ADMIN, DEVOPS, AUDITOR}),
    "secrets:manage": frozenset({SUPER_ADMIN, DEVOPS}),
    "alerts:read": frozenset({SUPER_ADMIN, DEVOPS, AUDITOR}),
    "alerts:manage": frozenset({SUPER_ADMIN}),
    "web:read": frozenset({SUPER_ADMIN, DEVOPS, AUDITOR}),
    "web:manage": frozenset({SUPER_ADMIN, DEVOPS}),
    "apps:read": _EVERYONE,
    "apps:operate": frozenset({SUPER_ADMIN, DEVOPS, DEVELOPER}),  # restart, reload, pull, logs
    "apps:manage": frozenset({SUPER_ADMIN, DEVOPS}),
}

def allowed(role: str, permission: str) -> bool:
    return role in PERMISSIONS[permission]

def permissions_for(role: str) -> list[str]:
    return sorted(name for name, roles in PERMISSIONS.items() if role in roles)
