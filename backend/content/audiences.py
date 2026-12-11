"""Audiences des informations : qui en fait partie, qui peut y publier.

Appartenance :
- prom's : la prom's affichée du PG (`Profile.effective_proms`, saisie > Kfet > niki),
  lue comme dans l'annuaire (« Bo225 », « 225/226 » = les deux) ;
- groupe LDAP : membre du groupe dans le LDAP (groupes des clubs créés via niki).

Les groupes sont lus en direct dans le LDAP (une recherche pour tous les groupes,
cache GROUPS_TTL), pas au moment de la connexion : un PG ajouté à une boquette ou à
Com_int dans niki la voit sans se reconnecter. LDAP injoignable : dernière copie connue
(gardée STALE_TTL), sinon aucun groupe (les infos de boquette restent alors cachées,
celles de prom's marchent toujours).
"""
import logging

from django.core.cache import cache

log = logging.getLogger(__name__)

GROUPS_TTL = 300
STALE_TTL = 3 * 86400
_KEY = "kinapp:ldap-groups"


def _username_of(dn: str) -> str:
    """cn=identifiant,ou=users,... -> identifiant (en minuscules)."""
    first = dn.split(",", 1)[0].strip()
    name, _, value = first.partition("=")
    return value.strip().lower() if name.strip().lower() in ("cn", "uid") else ""


def _read_ldap_groups() -> dict[str, set[str]]:
    from django.conf import settings
    from ldap3 import SUBTREE

    from accounts.providers.ldap import LdapDirectory

    conf = settings.LDAP
    if not conf["URI"]:
        return {}
    directory = LdapDirectory(conf)
    with directory._connect() as conn:
        conn.search(
            conf["GROUP_BASE"] or conf["USER_BASE"], "(objectClass=groupOfNames)", SUBTREE,
            attributes=["cn", "member"], paged_size=500,
        )
        base = (conf["USER_BASE"] or "").replace(" ", "").lower()
        out = {}
        for e in conn.entries:
            if "cn" not in e:
                continue
            # Hors de la base des utilisateurs (cn=admin, membre par défaut de niki) : ignoré.
            members = [str(m) for m in (e.member.values if "member" in e else [])
                       if not base or str(m).replace(" ", "").lower().endswith(base)]
            out[str(e.cn.value).lower()] = {u for u in (_username_of(m) for m in members) if u}
    return out


def ldap_groups() -> dict[str, set[str]]:
    """{nom du groupe en minuscules: {identifiants en minuscules}}."""
    fresh = cache.get(_KEY)
    if fresh is not None:
        return fresh
    try:
        groups = _read_ldap_groups()
    except Exception as exc:  # réseau, LDAP arrêté…
        log.warning("groupes LDAP illisibles (%s) : dernière copie utilisée", type(exc).__name__)
        groups = cache.get(_KEY + ":stale") or {}
        cache.set(_KEY, groups, 60)  # pas de nouvel essai pendant 1 min
        return groups
    cache.set(_KEY, groups, GROUPS_TTL)
    cache.set(_KEY + ":stale", groups, STALE_TTL)
    return groups


def user_groups(user, groups=None) -> set[str]:
    if not user or not user.is_authenticated:
        return set()
    name = user.get_username().lower()
    groups = ldap_groups() if groups is None else groups
    return {g for g, members in groups.items() if name in members}


def user_proms(user) -> set[str]:
    from accounts.directory import proms_numbers

    profile = getattr(user, "profile", None)
    return {str(n) for n in proms_numbers(profile.effective_proms if profile else "")}


def is_member(user, audience, groups=None, proms=None) -> bool:
    if audience.kind == audience.Kind.PROMS:
        return audience.value.strip() in (user_proms(user) if proms is None else proms)
    return audience.value.strip().lower() in (user_groups(user) if groups is None else groups)


def audiences_of(user):
    """Audiences (actives ou non) dont le PG fait partie."""
    from .models import Audience

    if not user or not user.is_authenticated:
        return []
    mine, proms = user_groups(user), user_proms(user)
    return [a for a in Audience.objects.all() if is_member(user, a, mine, proms)]


def _can_publish_closed(user, audience, mine) -> bool:
    """Droit propre à l'audience : login Zt, groupe publieur, ou membre si coché."""
    if user.get_username().lower() in audience.publisher_user_set():
        return True
    if audience.publisher_group_set() & mine:
        return True
    return (
        audience.members_can_publish
        and audience.kind == audience.Kind.GROUP
        and audience.value.strip().lower() in mine
    )


def _is_publisher(user, mine, active=None) -> bool:
    """Publie déjà quelque chose : rôle « tout le monde » (infos ou événements) ou une
    audience non ouverte (boquette, Cercle, ou une prom's par son groupe)."""
    from accounts import roles as R

    from .models import Audience

    if R.can_post_info(user) or R.can_publish(user):
        return True
    active = Audience.objects.filter(active=True) if active is None else active
    return any(_can_publish_closed(user, a, mine) for a in active)


def can_publish_to(user, audience, groups=None) -> bool:
    """Droit propre à l'audience ; une audience ouverte (prom's) accepte en plus tout publieur."""
    if not user or not user.is_authenticated:
        return False
    mine = user_groups(user) if groups is None else groups
    if _can_publish_closed(user, audience, mine):
        return True
    return audience.open_to_publishers and _is_publisher(user, mine)


def allowed_audiences(user):
    """Audiences proposées à ce PG dans « Publier pour »."""
    from .models import Audience

    if not user or not user.is_authenticated:
        return []
    mine = user_groups(user)
    active = list(Audience.objects.filter(active=True))
    publisher = _is_publisher(user, mine, active)
    return [a for a in active if _can_publish_closed(user, a, mine) or (publisher and a.open_to_publishers)]


def visible_q(user):
    """Filtre des infos / événements que ce PG voit : ceux pour tout le monde, les siens,
    et ceux d'une audience dont il fait partie."""
    from django.db.models import Q

    visible = Q(audiences__isnull=True, only_author=False)
    if user and user.is_authenticated:
        visible |= Q(author_id=user.pk)
        mine = [a.pk for a in audiences_of(user)]
        if mine:
            visible |= Q(audiences__in=mine)
    return visible


def filter_recipients(users, audiences):
    """Garde les PG d'au moins une des audiences (liste vide = tout le monde)."""
    audiences = list(audiences)
    if not audiences:
        return list(users)
    groups = ldap_groups() if any(a.kind == a.Kind.GROUP for a in audiences) else {}
    return [u for u in users if any(is_member(u, a, user_groups(u, groups), user_proms(u)) for a in audiences)]
