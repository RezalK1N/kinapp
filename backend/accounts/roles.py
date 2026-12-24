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
# connexion : (rôle, nom du groupe, permissions). Une permission = « appli » (toutes celles
# de l'appli) ou « appli.modèle » (toutes celles du modèle).
ADMIN_GROUPS = [
    (REZAL, "Gestion des photos", ["photos"]),
    # Rôles de publication, leurs droits et les canaux (Zidents compris).
    (REZAL, "Droits de publication", ["content.publishrole", "content.roleright", "content.audience"]),
    # Base du nouveau site Kfet (caisse/admin.py : le journal d'argent y est en lecture seule).
    (REZAL, "Base du site Kfet", ["caisse"]),
    (REZAL, "UE et heures", ["ecole.subject"]),
    (REZAL, "Moyennes", ["ecole.courseunit", "ecole.evaluation", "ecole.evaluationlink"]),
]

# Rôles qui en donnent d'autres : le ZiO (zt_cercle) a aussi les droits admin.
IMPLIED_ROLES = {ZIO: {ADMIN}}

# Qui publie quoi et où (infos, événements) : rôles de publication réglés dans /admin
# (content.PublishRole, voir content/rights.py). Les anciens réglages
# KINAPP_INFO_PUBLISHER_ROLES / KINAPP_INFO_PINNER_ROLES et la liste des rôles qui
# publiaient des événements n'ont servi qu'à créer le rôle « Bureau » (migration content 0010).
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
    """Publier un événement pour tout le monde (droit « publier » sur « Tout le monde »)."""
    from content.models import Level
    from content.rights import rights_for

    return rights_for(user).everyone_level("event") >= Level.PUBLISH


def can_post_info(user) -> bool:
    """Publier une information pour tout le monde."""
    from content.models import Level
    from content.rights import rights_for

    return rights_for(user).everyone_level("news") >= Level.PUBLISH


def can_pin_info(user) -> bool:
    """Épingler une information à l'accueil (rôle de publication coché « épingle »)."""
    from content.rights import rights_for

    return rights_for(user).can_pin


def is_admin(user) -> bool:
    return ADMIN in user_roles(user)


def display_name(user) -> str:
    """Bucque si on l'a (seuls ~280 PGs l'ont dans niki), sinon prénom nom, sinon identifiant."""
    if user is None:
        return ""
    profile = getattr(user, "profile", None)
    if profile and profile.effective_bucque:
        return profile.effective_bucque
    first, last = (profile.effective_first_name, profile.effective_last_name) if profile else (user.first_name, user.last_name)
    return f"{first} {last}".strip() or user.get_username()
