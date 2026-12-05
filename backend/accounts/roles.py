"""Rôles Kinapp.

Les rôles ne sont jamais édités dans Kinapp : ils viennent du LDAP à chaque connexion
(voir settings.LDAP["GROUP_ROLE_MAP"]). Tout PG connecté est au minimum "resident".
"""
RESIDENT = "resident"
COMM = "comm"
ADMIN = "admin"
ZIKFET = "zikfet"
ZIO = "zio"

ROLE_LABELS = {
    RESIDENT: "résident",
    COMM: "comm",
    ADMIN: "admin",
    ZIKFET: "ZiKfet",
    ZIO: "ZiO",
}

# Rôles qui en donnent d'autres : le ZiO (zt_cercle) a aussi les droits admin.
IMPLIED_ROLES = {ZIO: {ADMIN}}

# Qui peut publier des actus et des événements.
PUBLISHER_ROLES = {COMM, ADMIN}


def user_roles(user) -> set[str]:
    if not user or not user.is_authenticated:
        return set()
    profile = getattr(user, "profile", None)
    roles = set(profile.roles if profile else [])
    roles.add(RESIDENT)
    if user.is_superuser:
        roles.add(ADMIN)
    for role in list(roles):
        roles |= IMPLIED_ROLES.get(role, set())
    return roles


def has_any_role(user, roles) -> bool:
    return bool(user_roles(user) & set(roles))


def can_publish(user) -> bool:
    return has_any_role(user, PUBLISHER_ROLES)


def is_admin(user) -> bool:
    return ADMIN in user_roles(user)


def display_name(user) -> str:
    """Bucque si on l'a (seuls ~280 PGs l'ont dans niki), sinon prénom nom, sinon identifiant."""
    if user is None:
        return ""
    profile = getattr(user, "profile", None)
    if profile and profile.effective_bucque:
        return profile.effective_bucque
    return f"{user.first_name} {user.last_name}".strip() or user.get_username()
