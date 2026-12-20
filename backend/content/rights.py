"""Droits de publication : qui peut proposer, publier ou valider, et où.

Les rôles de publication (`PublishRole`) se règlent dans /admin, comme les rôles d'un
serveur Discord. Chaque rôle a des membres (groupes LDAP, identifiants niki, rôles
Kinapp, tous les Zidents, tous les PG) et des droits (`RoleRight`) sur des canaux :

- « Tout le monde » (`ALL`) : une publication sans canal, vue par tous ;
- « Toutes les prom's », « Son association » (là où le PG est Zident), « Ses
  associations » (là où il est membre du groupe LDAP), ou un canal précis.

Niveaux : aucun < proposer < publier < valider. « Proposer » = la publication attend
qu'un PG avec « valider » sur ces canaux l'accepte (Com int pour les prom's) ; « valider »
permet aussi de modifier ou retirer les publications des autres sur ces canaux.
Un PG cumule ses rôles (droit le plus fort). Dans un rôle, un droit sur un canal précis
remplace les droits généraux pour ce canal (on peut donc retirer un canal à un rôle).

Les groupes LDAP sont lus en direct (`audiences.ldap_groups`, cache 5 min) : un PG ajouté
à Com_int dans niki a ses droits sans se reconnecter.
"""
import threading

from django.core.signals import request_started

from .models import Level, RoleRight

ALL = "all"  # clé du canal « Tout le monde » (publication sans canal)
EVERYONE_KEY = "tous"  # même chose, côté API (case « Tout le monde » cochée)
LEVEL_NAMES = {Level.PROPOSE: "propose", Level.PUBLISH: "publish", Level.REVIEW: "review"}

_local = threading.local()


def _reset(**kwargs):
    _local.cache = {}


request_started.connect(_reset, dispatch_uid="kinapp-rights-reset")


class Rights:
    """Droits d'un PG, calculés une fois (`rights_for` les garde le temps d'une requête).

    `levels` : {ALL ou pk du canal: niveau}. Les canaux inactifs ne donnent aucun droit
    (une publication déjà dessus peut le garder, voir le sérialiseur)."""

    def __init__(self, user, roles=None, audiences=None, groups=None):
        from accounts import roles as R

        from . import audiences as A
        from .models import Audience, PublishRole

        self.user = user
        self.levels: dict = {}
        self.roles: list = []
        self.can_pin = False
        self.audiences = {}
        if not user or not user.is_authenticated:
            return
        if audiences is None:
            audiences = list(Audience.objects.all())
        self.audiences = {a.pk: a for a in audiences}
        if roles is None:
            roles = list(PublishRole.objects.filter(active=True).prefetch_related("rights"))
        login = user.get_username().lower()
        self.groups = A.user_groups(user, groups)
        self.proms = A.user_proms(user)
        self.kinapp_roles = R.user_roles(user)
        self.zident_of = {a.pk for a in audiences if login in a.publisher_user_set()}
        self.member_of = {a.pk for a in audiences if A.is_member(user, a, self.groups, self.proms)}
        for role in roles:
            if not self._is_member(role, login):
                continue
            self.roles.append(role)
            self.can_pin = self.can_pin or role.can_pin
            for key, level in self._role_levels(role, audiences).items():
                if level > self.levels.get(key, Level.NONE):
                    self.levels[key] = level

    def _is_member(self, role, login) -> bool:
        return bool(
            role.everyone
            or (role.zidents and self.zident_of)
            or login in role.user_set()
            or role.ldap_group_set() & self.groups
            or role.kinapp_role_set() & self.kinapp_roles
        )

    def _role_levels(self, role, audiences) -> dict:
        general: dict = {}
        precise: dict = {}

        def up(d, key, level):
            d[key] = max(d.get(key, Level.NONE), level)

        T = RoleRight.Target
        for r in role.rights.all():
            if r.target == T.ALL:
                up(general, ALL, r.level)
            elif r.target == T.AUDIENCE:
                if r.audience_id:
                    up(precise, r.audience_id, r.level)
            else:
                for a in audiences:
                    if not a.active:
                        continue
                    if (
                        (r.target == T.PROMS and a.kind == a.Kind.PROMS)
                        or (r.target == T.ZIDENT and a.pk in self.zident_of)
                        or (r.target == T.MEMBER and a.kind == a.Kind.GROUP and a.pk in self.member_of)
                    ):
                        up(general, a.pk, r.level)
        general.update({k: v for k, v in precise.items() if k in self.audiences and self.audiences[k].active})
        return general

    # --- Lecture -----------------------------------------------------------------

    def level(self, key) -> int:
        """Niveau sur un canal (pk ou objet Audience) ou sur ALL."""
        if hasattr(key, "pk"):
            key = key.pk
        return self.levels.get(key, Level.NONE)

    def everyone_level(self) -> int:
        return self.level(ALL)

    def channels(self, minimum=Level.PROPOSE):
        """Canaux actifs où le PG a au moins ce droit, dans l'ordre de /admin."""
        out = [a for pk, a in self.audiences.items() if a.active and self.level(pk) >= minimum]
        return sorted(out, key=lambda a: (a.order, a.label))

    def can_post(self) -> bool:
        """Publie ou propose quelque chose (onglet Publication)."""
        return any(v >= Level.PROPOSE for v in self.levels.values())

    def can_review(self) -> bool:
        return any(v >= Level.REVIEW for v in self.levels.values())

    def review_keys(self) -> set:
        return {k for k, v in self.levels.items() if v >= Level.REVIEW}


def rights_for(user) -> Rights:
    """Droits du PG, gardés le temps de la requête (remis à zéro à chaque requête)."""
    if not user or not user.is_authenticated:
        return Rights(None)
    cache = getattr(_local, "cache", None)
    if cache is None:
        cache = _local.cache = {}
    if user.pk not in cache:
        cache[user.pk] = Rights(user)
    return cache[user.pk]


def forget():
    """Après un changement de rôle (tests, /admin) dans la même requête."""
    _reset()


# --- Publications --------------------------------------------------------------


def _channel_keys(obj) -> list:
    """Canaux d'une publication : ses audiences, ou ALL si elle est pour tout le monde."""
    auds = [a.pk for a in obj.audiences.all()]
    if auds:
        return auds
    return [] if obj.only_author else [ALL]


def needs_review_for(author, obj) -> list:
    """Canaux de la publication sur lesquels l'auteur n'a pas le droit de publier seul."""
    keys = _channel_keys(obj)
    if author is None:
        return keys
    rights = rights_for(author)
    return [k for k in keys if rights.level(k) < Level.PUBLISH]


def short_name(user) -> str:
    """Bucque, sinon nom de famille (sinon prénom, sinon login) : « qui propose »."""
    if user is None:
        return ""
    profile = getattr(user, "profile", None)
    bucque = profile.effective_bucque if profile else ""
    return (bucque or user.last_name or user.first_name or user.get_username()).strip()


def on_behalf_of(author, obj) -> list:
    """Associations au nom desquelles l'auteur propose : celles où il est Zident (Kifekoi).
    S'il l'est de plusieurs, on garde celles cochées dans la publication quand il y en a."""
    if author is None:
        return []
    rights = rights_for(author)
    mine = [a for pk, a in rights.audiences.items() if pk in rights.zident_of and a.active]
    if len(mine) > 1:
        checked = {a.pk for a in obj.audiences.all()}
        mine = [a for a in mine if a.pk in checked] or mine
    return [a.label for a in sorted(mine, key=lambda a: (a.order, a.label))]


def requested_by(author, obj) -> str:
    """« Hibou, au nom de l'Elec » ou « Hibou » : en tête d'une proposition à valider."""
    who = short_name(author)
    assoc = on_behalf_of(author, obj)
    return f"{who}, au nom de {' / '.join(assoc)}" if assoc and who else who


def can_review(user, obj) -> bool:
    """Valider une proposition : droit « valider » sur chacun des canaux qui la demandent."""
    if not user or not user.is_authenticated or obj.author_id == user.pk:
        return False
    keys = needs_review_for(obj.author, obj) or _channel_keys(obj)
    if not keys:
        return False
    rights = rights_for(user)
    return all(rights.level(k) >= Level.REVIEW for k in keys)


def can_moderate(user, obj) -> bool:
    """Modifier ou retirer la publication d'un autre : droit « valider » sur un de ses canaux
    (Com int sur « Tout le monde » retire les infos pour tous)."""
    if not user or not user.is_authenticated:
        return False
    rights = rights_for(user)
    return any(rights.level(k) >= Level.REVIEW for k in _channel_keys(obj))


def reviewers(obj, users):
    """Parmi `users`, ceux qui peuvent valider cette proposition (notification)."""
    from . import audiences as A
    from .models import Audience, PublishRole

    roles = list(PublishRole.objects.filter(active=True).prefetch_related("rights"))
    auds = list(Audience.objects.all())
    groups = A.ldap_groups()
    keys = needs_review_for(obj.author, obj) or _channel_keys(obj)
    out = []
    for u in users:
        if u.pk == obj.author_id:
            continue
        r = Rights(u, roles, auds, groups)
        if keys and all(r.level(k) >= Level.REVIEW for k in keys):
            out.append(u)
    return out


def my_rights(user) -> dict:
    """Pour /api/me : canaux de « Publier pour », rôles, associations et droits du PG."""
    from .models import Audience

    rights = rights_for(user)
    if not user or not user.is_authenticated:
        return {"everyone_mode": None, "channels": [], "roles": [], "associations": [], "rights": [], "groups": []}
    everyone = rights.everyone_level()
    channels = [
        {"key": a.key, "label": a.label, "mode": LEVEL_NAMES[min(rights.level(a), Level.PUBLISH)]}
        for a in rights.channels()
    ]
    assoc = []
    for a in sorted(rights.audiences.values(), key=lambda a: (a.order, a.label)):
        if a.kind != Audience.Kind.GROUP:
            continue
        zident, member = a.pk in rights.zident_of, a.pk in rights.member_of
        if not (zident or member):
            continue
        level = rights.level(a)
        assoc.append({
            "key": a.key, "label": a.label,
            "role": "Zident" if zident else "Membre",
            "level": LEVEL_NAMES.get(level) if level else None,
        })
    rows = [{"key": EVERYONE_KEY, "label": "Tout le monde", "level": LEVEL_NAMES[everyone]}] if everyone else []
    rows += [{"key": a.key, "label": a.label, "level": LEVEL_NAMES[rights.level(a)]} for a in rights.channels()]
    return {
        "everyone_mode": LEVEL_NAMES[min(everyone, Level.PUBLISH)] if everyone else None,
        "channels": channels,
        "roles": [r.name for r in rights.roles],
        "associations": assoc,
        "rights": rows,
        # Groupes LDAP sans canal (Com_int, zt_cercle, team_rezal…), noms tels que lus.
        "groups": sorted(rights.groups - {a.value.strip().lower() for a in rights.audiences.values()}),
    }
