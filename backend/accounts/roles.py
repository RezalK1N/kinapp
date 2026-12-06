"""Rôles Kinapp.

Les rôles ne sont jamais édités dans Kinapp : ils viennent du LDAP à chaque connexion
(voir settings.LDAP["GROUP_ROLE_MAP"]). Tout PG connecté est au minimum "resident".
"""
RESIDENT = "resident"
COMM = "comm"
ADMIN = "admin"
ZIKFET = "zikfet"
ZIO = "zio"
REZAL = "rezal"  # team_rezal : gère l'onglet Photos dans /admin

ROLE_LABELS = {
    RESIDENT: "résident",
    COMM: "comm",
    ADMIN: "admin",
    ZIKFET: "ZiKfet",
    ZIO: "ZiO",
    REZAL: "rezal",
}

# Groupes Django (permissions dans /admin) donnés selon le rôle, recalculés à chaque
# connexion : rôle -> (nom du groupe, applis dont il a toutes les permissions).
ADMIN_GROUPS = {REZAL: ("Gestion des photos", ["photos"])}

# Rôles qui en donnent d'autres : le ZiO (zt_cercle) a aussi les droits admin.
IMPLIED_ROLES = {ZIO: {ADMIN}}

# Qui peut publier des événements dans l'agenda (Rézal, 2026-12-05).
PUBLISHER_ROLES = {COMM, ADMIN, ZIKFET, ZIO}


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


def can_post_info(user) -> bool:
    """Publier une information (page Infos). Liste de rôles réglable dans le .env
    (KINAPP_INFO_PUBLISHER_ROLES) pour ajouter les futurs groupes LDAP sans toucher au code."""
    from django.conf import settings

    return has_any_role(user, settings.KINAPP_INFOS["PUBLISHER_ROLES"])


def can_pin_info(user) -> bool:
    """Épingler une information à l'accueil (KINAPP_INFO_PINNER_ROLES)."""
    from django.conf import settings

    return has_any_role(user, settings.KINAPP_INFOS["PINNER_ROLES"])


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
