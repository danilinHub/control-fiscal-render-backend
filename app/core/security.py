from __future__ import annotations

import hashlib
import hmac
import os
from base64 import b64decode, b64encode


PBKDF2_ALGORITHM = "sha256"
PBKDF2_ITERATIONS = 180_000
DEFAULT_ROLE_CODE = "ANALISTA"

ROLE_ALIASES = {
    "ADMIN": "ADMIN",
    "ADMINISTRADOR": "ADMIN",
    "COORDINADOR": "COORDINADOR",
    "LIDER": "COORDINADOR",
    "ANALISTA": "ANALISTA",
    "USUARIO": "ANALISTA",
    "OPERATIVO": "ANALISTA",
    "CONSULTA": "CONSULTA",
    "LECTURA": "CONSULTA",
}

ROLE_DEFINITIONS = {
    "ADMIN": {
        "label": "Administrador",
        "permissions": {
            "dashboard.view",
            "alerts.view",
            "alerts.email.manage",
            "notifications.view",
            "processes.view",
            "processes.create",
            "processes.edit",
            "processes.status.manage",
            "processes.observations.manage",
            "processes.stages.manage",
            "processes.transitions.manage",
            "processes.delete",
            "processes.restore",
            "processes.reports.export",
            "users.view",
            "users.manage",
            "users.unlock",
            "entities.view",
            "entities.manage",
            "entities.merge",
            "audit.view",
            "backups.view",
            "backups.manage",
            "backups.restore",
            "imports.manage",
            "trash.view",
            "trash.restore",
            "profile.view",
        },
    },
    "COORDINADOR": {
        "label": "Coordinador",
        "permissions": {
            "dashboard.view",
            "alerts.view",
            "alerts.email.manage",
            "notifications.view",
            "processes.view",
            "processes.create",
            "processes.edit",
            "processes.status.manage",
            "processes.observations.manage",
            "processes.stages.manage",
            "processes.transitions.manage",
            "processes.reports.export",
            "entities.view",
            "entities.manage",
            "entities.merge",
            "imports.manage",
            "profile.view",
        },
    },
    "ANALISTA": {
        "label": "Analista",
        "permissions": {
            "dashboard.view",
            "alerts.view",
            "notifications.view",
            "processes.view",
            "processes.create",
            "processes.edit",
            "processes.status.manage",
            "processes.observations.manage",
            "processes.stages.manage",
            "processes.transitions.manage",
            "processes.reports.export",
            "profile.view",
        },
    },
    "CONSULTA": {
        "label": "Consulta",
        "permissions": {
            "dashboard.view",
            "alerts.view",
            "notifications.view",
            "processes.view",
            "processes.reports.export",
            "profile.view",
        },
    },
}

ALL_PERMISSIONS = frozenset(
    permission
    for definition in ROLE_DEFINITIONS.values()
    for permission in definition["permissions"]
)


def hash_password(password: str) -> str:
    normalized = (password or "").strip()
    if len(normalized) < 8:
        raise ValueError("La contraseña debe tener al menos 8 caracteres.")

    salt = os.urandom(16)
    derived = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        normalized.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return (
        f"pbkdf2_{PBKDF2_ALGORITHM}"
        f"${PBKDF2_ITERATIONS}"
        f"${b64encode(salt).decode('ascii')}"
        f"${b64encode(derived).decode('ascii')}"
    )


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False

    try:
        scheme, iterations, salt_b64, digest_b64 = password_hash.split("$", 3)
    except ValueError:
        return False

    if scheme != f"pbkdf2_{PBKDF2_ALGORITHM}":
        return False

    try:
        derived = hashlib.pbkdf2_hmac(
            PBKDF2_ALGORITHM,
            (password or "").encode("utf-8"),
            b64decode(salt_b64),
            int(iterations),
        )
    except (TypeError, ValueError):
        return False

    return hmac.compare_digest(b64encode(derived).decode("ascii"), digest_b64)


def normalize_role(role: str | None) -> str:
    if not role:
        return DEFAULT_ROLE_CODE

    cleaned_role = role.strip().upper()
    if cleaned_role in ROLE_ALIASES:
        return ROLE_ALIASES[cleaned_role]

    for alias, canonical in ROLE_ALIASES.items():
        if alias in cleaned_role:
            return canonical
    return DEFAULT_ROLE_CODE


def is_admin_role(role: str | None) -> bool:
    return normalize_role(role) == "ADMIN"


def role_permissions(role: str | None) -> frozenset[str]:
    normalized_role = normalize_role(role)
    permissions = ROLE_DEFINITIONS.get(normalized_role, ROLE_DEFINITIONS[DEFAULT_ROLE_CODE])["permissions"]
    return frozenset(permissions)


def has_permission(role: str | None, permission: str) -> bool:
    return permission in role_permissions(role)


def has_any_permission(role: str | None, *permissions: str) -> bool:
    if not permissions:
        return False
    current_permissions = role_permissions(role)
    return any(permission in current_permissions for permission in permissions)


def available_roles() -> list[tuple[str, str]]:
    return [(role_code, str(definition["label"])) for role_code, definition in ROLE_DEFINITIONS.items()]


def role_label(role: str | None) -> str:
    normalized_role = normalize_role(role)
    return str(ROLE_DEFINITIONS.get(normalized_role, ROLE_DEFINITIONS[DEFAULT_ROLE_CODE])["label"])
