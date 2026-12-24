"""Droits de publication : qui peut proposer, publier ou valider, et où.

Les rôles de publication (`PublishRole`) se règlent dans la page Administration de Kinapp
(`content/manage.py`), comme les rôles d'un serveur Discord ; /admin reste en secours.
Chaque rôle a des membres (groupes LDAP, prom's, identifiants niki, rôles Kinapp, tous les
Zidents, tous les PG), des permissions (`PERMS`) et des droits (`RoleRight`) sur des canaux :

- « Tout le monde » (`ALL`) : une publication sans canal, vue par tous ;
- « Toutes les prom's », « Son association » (là où le PG est Zident), « Ses
  associations » (là où il est membre du groupe LDAP), ou un canal précis.

Niveaux : aucun < proposer < publier < valider. « Proposer » = la publication attend
qu'un PG avec « valider » sur ces canaux l'accepte (Com int pour les prom's) ; « valider »
permet aussi de modifier ou retirer les publications des autres sur ces canaux.
Un PG cumule ses rôles (droit le plus fort). Dans un rôle, un droit sur un canal précis
remplace les droits généraux pour ce canal (on peut donc retirer un canal à un rôle).

Un droit vaut pour les infos (« news ») et l'agenda (« event »), sauf si le rôle les sépare
(`RoleRight.event_level`). S'ajoutent les membres autorisés par un Zident (`ChannelGrant`).
Un PG suspendu (`Suspension`) n'a plus aucun droit. Les admins Kinapp ont toutes les permissions.

Les groupes LDAP sont lus en direct (`audiences.ldap_groups`, cache 5 min) : un PG ajouté
à Com_int dans niki a ses droits sans se reconnecter.
"""
import threading

from django.core.signals import request_started

from .models import Level, RoleRight

ALL = "all"  # clé du canal « Tout le monde » (publication sans canal)
EVERYONE_KEY = "tous"  # même chose, côté API (case « Tout le monde » cochée)
LEVEL_NAMES = {Level.PROPOSE: "propose", Level.PUBLISH: "publish", Level.REVIEW: "review"}

NEWS, EVENT = "news", "event"
KINDS = (NEWS, EVENT)
# Permissions d'un rôle, en plus des canaux : clé de l'API -> champ de PublishRole.
PERMS = {
    "pin": "can_pin",
    "suspend": "can_suspend",
    "channels": "can_manage_channels",
    "log": "can_view_log",
    "roles": "can_manage_roles",
    "votes": "can_manage_votes",
}

_local = threading.local()


def _reset(**kwargs):
    _local.cache = {}


request_started.connect(_reset, dispatch_uid="kinapp-rights-reset")


def kind_of(obj) -> str:
    return EVENT if obj._meta.model_name == "event" else NEWS


def trusted_proms(user) -> set:
    """Prom's d'un PG pour lui donner un rôle : fiche Kfet, sinon niki, sinon l'arbre de fam's.
    Pas la prom's saisie dans le Profil : il suffirait de la changer pour prendre le rôle."""
    from accounts.directory import proms_numbers

    profile = getattr(user, "profile", None)
    found = {str(n) for n in proms_numbers(profile.default_proms if profile else "")}
    if not found:
        from fams.models import FamsMember

        rows = FamsMember.objects.filter(username__iexact=user.get_username(), added_by="")
        found = {str(p) for p in rows.values_list("proms", flat=True)}
    return found


def is_live_admin(user, groups=None) -> bool:
    """Admin Kinapp, vérifié en direct dans le LDAP quand il répond : le rôle du profil n'est
    relu qu'à la connexion, trop vieux pour laisser quelqu'un gérer les droits de tous."""
    from django.conf import settings

    from accounts import roles as R

    from . import audiences as A

    if user.is_superuser:
        return True
    if not R.is_admin(user):
        return False
    groups = A.ldap_groups() if groups is None else groups
    if not settings.LDAP["URI"] or not groups:
        return True
    mapping = {k.strip().lower(): {r.strip() for r in v.split("|")} for k, v in settings.LDAP["GROUP_ROLE_MAP"].items()}
    giving = {R.ADMIN} | {r for r, implied in R.IMPLIED_ROLES.items() if R.ADMIN in implied}
    return any(mapping.get(g, set()) & giving for g in A.user_groups(user, groups))


class Rights:
    """Droits d'un PG, calculés une fois (`rights_for` les garde le temps d'une requête).

    `levels` : {« news » ou « event »: {ALL ou pk du canal: niveau}} ; `sources` : d'où vient
    chaque niveau (nom du rôle) ; `why` : pourquoi le PG a chaque rôle. Les canaux inactifs ne donnent aucun droit
    (une publication déjà dessus peut le garder, voir le sérialiseur)."""

    def __init__(self, user, roles=None, audiences=None, groups=None):
        from accounts import roles as R

        from . import audiences as A
        from .models import Audience, ChannelGrant, PublishRole, Suspension

        self.user = user
        self.levels: dict = {k: {} for k in KINDS}
        self.sources: dict = {k: {} for k in KINDS}
        self.roles: list = []
        self.why: dict = {}
        self.perms: set = set()
        self.audiences = {}
        self.suspension = None
        self.admin = False
        self.groups, self.zident_of, self.member_of = set(), set(), set()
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
        self.admin = is_live_admin(user, groups)
        self._trusted = None
        self.zident_of = {a.pk for a in audiences if login in a.publisher_user_set()}
        self.member_of = {a.pk for a in audiences if A.is_member(user, a, self.groups, self.proms)}
        for role in roles:
            why = self._membership(role, login)
            if not why:
                continue
            self.roles.append(role)
            self.why[role.pk] = why
            self.perms |= {p for p, field in PERMS.items() if getattr(role, field)}
            for kind in KINDS:
                for key, level in self._role_levels(role, audiences, kind).items():
                    self._raise(kind, key, level, role.name)
        for g in ChannelGrant.objects.filter(username=login, audience_id__in=self.member_of).select_related("audience"):
            if g.audience.active:
                for kind in KINDS:
                    self._raise(kind, g.audience_id, g.level, f"autorisation de {g.added_by or 'son Zident'}")
        if self.admin:
            self.perms |= set(PERMS)
        self.suspension = Suspension.objects.active().filter(user=user).select_related("by__profile").first()
        if self.suspension:
            self.levels = {k: {} for k in KINDS}
            self.perms = set()
            self.admin = False

    def _raise(self, kind, key, level, source):
        if level > self.levels[kind].get(key, Level.NONE):
            self.levels[kind][key] = level
            self.sources[kind][key] = source

    def _membership(self, role, login) -> str:
        """Pourquoi le PG a ce rôle (« groupe Com_int »), ou vide s'il ne l'a pas."""
        if role.locked:
            return "admin Kinapp" if self.admin else ""
        hit = sorted(g for g in role.ldap_groups.replace("\n", ",").split(",") if g.strip().lower() in self.groups)
        if hit:
            return f"groupe {hit[0].strip()}"
        if role.zidents and self.zident_of:
            labels = sorted(self.audiences[pk].label for pk in self.zident_of)
            return f"Zident de {', '.join(labels)}"
        if role.proms_set():
            if self._trusted is None:
                self._trusted = trusted_proms(self.user)
            if role.proms_set() & self._trusted:
                return f"prom's {sorted(role.proms_set() & self._trusted)[0]}"
        if role.kinapp_role_set() & self.kinapp_roles:
            return f"rôle Kinapp {sorted(role.kinapp_role_set() & self.kinapp_roles)[0]}"
        if login in role.user_set():
            by = (role.added_by or {}).get(login)
            return f"ajouté à la main par {by}" if by else "ajouté à la main"
        return "tous les PG" if role.everyone else ""

    def _role_levels(self, role, audiences, kind) -> dict:
        general: dict = {}
        precise: dict = {}

        def up(d, key, level):
            d[key] = max(d.get(key, Level.NONE), level)

        T = RoleRight.Target
        for r in role.rights.all():
            if r.target == T.ALL:
                up(general, ALL, r.level_for(kind))
            elif r.target == T.AUDIENCE:
                if r.audience_id:
                    up(precise, r.audience_id, r.level_for(kind))
            else:
                for a in audiences:
                    if not a.active:
                        continue
                    if (
                        (r.target == T.PROMS and a.kind == a.Kind.PROMS)
                        or (r.target == T.ZIDENT and a.pk in self.zident_of)
                        or (r.target == T.MEMBER and a.kind == a.Kind.GROUP and a.pk in self.member_of)
                    ):
                        up(general, a.pk, r.level_for(kind))
        general.update({k: v for k, v in precise.items() if k in self.audiences and self.audiences[k].active})
        return general

    # --- Lecture -----------------------------------------------------------------

    @property
    def can_pin(self) -> bool:
        return "pin" in self.perms

    def level(self, key, kind=NEWS) -> int:
        """Niveau sur un canal (pk ou objet Audience) ou sur ALL, pour les infos ou l'agenda."""
        if hasattr(key, "pk"):
            key = key.pk
        return self.levels[kind].get(key, Level.NONE)

    def everyone_level(self, kind=NEWS) -> int:
        return self.level(ALL, kind)

    def channels(self, minimum=Level.PROPOSE, kind=NEWS):
        """Canaux actifs où le PG a au moins ce droit, dans l'ordre d'affichage."""
        out = [a for pk, a in self.audiences.items() if a.active and self.level(pk, kind) >= minimum]
        return sorted(out, key=lambda a: (a.order, a.label))

    def _max(self, kind=None) -> int:
        return max((v for k in KINDS if kind in (None, k) for v in self.levels[k].values()), default=Level.NONE)

    def can_post(self, kind=None) -> bool:
        """Publie ou propose quelque chose (onglet Publication) ; `kind` vide = info ou événement."""
        return self._max(kind) >= Level.PROPOSE

    def can_review(self, kind=None) -> bool:
        return self._max(kind) >= Level.REVIEW

    def manages(self, audience) -> bool:
        """Choisit qui publie pour cette association : ses Zidents, ou qui gère les canaux."""
        if self.suspension:
            return False
        return audience.kind == audience.Kind.GROUP and ("channels" in self.perms or audience.pk in self.zident_of)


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
    rights, kind = rights_for(author), kind_of(obj)
    return [k for k in keys if rights.level(k, kind) < Level.PUBLISH]


def short_name(user) -> str:
    """Bucque, sinon nom de famille (sinon prénom, sinon login) : « qui propose »."""
    if user is None:
        return ""
    profile = getattr(user, "profile", None)
    bucque = profile.effective_bucque if profile else ""
    last = profile.effective_last_name if profile else user.last_name
    return (bucque or last or user.first_name or user.get_username()).strip()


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
    rights, kind = rights_for(user), kind_of(obj)
    return all(rights.level(k, kind) >= Level.REVIEW for k in keys)


def can_moderate(user, obj) -> bool:
    """Modifier ou retirer la publication d'un autre : droit « valider » sur un de ses canaux
    (Com int sur « Tout le monde » retire les infos pour tous)."""
    if not user or not user.is_authenticated:
        return False
    rights, kind = rights_for(user), kind_of(obj)
    return any(rights.level(k, kind) >= Level.REVIEW for k in _channel_keys(obj))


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
        if keys and all(r.level(k, kind_of(obj)) >= Level.REVIEW for k in keys):
            out.append(u)
    return out


def _targets(rights, kind):
    everyone = rights.everyone_level(kind)
    return (
        LEVEL_NAMES[min(everyone, Level.PUBLISH)] if everyone else None,
        [{"key": a.key, "label": a.label, "kind": a.kind, "mode": LEVEL_NAMES[min(rights.level(a, kind), Level.PUBLISH)]}
         for a in rights.channels(kind=kind)],
    )


def my_rights(user) -> dict:
    """Pour /api/me : canaux de « Publier pour », rôles, associations et droits du PG."""
    from .models import Audience

    rights = rights_for(user)
    news_mode, news_channels = _targets(rights, NEWS)
    event_mode, event_channels = _targets(rights, EVENT)
    assoc = []
    for a in sorted(rights.audiences.values(), key=lambda a: (a.order, a.label)):
        if a.kind != Audience.Kind.GROUP:
            continue
        zident, member = a.pk in rights.zident_of, a.pk in rights.member_of
        if not (zident or member):
            continue
        level = max(rights.level(a, k) for k in KINDS)
        assoc.append({
            "key": a.key, "label": a.label,
            "role": "Zident" if zident else "Membre",
            "level": LEVEL_NAMES.get(level) if level else None,
        })
    s = rights.suspension
    return {
        "everyone_mode": news_mode,
        "channels": news_channels,
        "event_everyone_mode": event_mode,
        "event_channels": event_channels,
        "roles": [r.name for r in rights.roles],
        "role_sources": [{"name": r.name, "why": rights.why[r.pk]} for r in rights.roles],
        "associations": assoc,
        "rights": right_rows(rights),
        "perms": sorted(rights.perms),
        "manages": [{"key": a["key"], "label": a["label"]} for a in assoc
                    if a["role"] == "Zident" and not s],
        "suspension": {"until": s.until, "reason": s.reason} if s else None,
        # Groupes LDAP sans canal (Com_int, zt_cercle, team_rezal…), noms tels que lus.
        "groups": sorted(rights.groups - {a.value.strip().lower() for a in rights.audiences.values()}),
    }


def right_rows(rights) -> list:
    """Où le PG publie : niveau pour les infos et pour l'agenda, et le rôle qui le donne."""
    rows = []
    channels = sorted((a for a in rights.audiences.values() if a.active), key=lambda a: (a.order, a.label))
    for key, api_key, label in [(ALL, EVERYONE_KEY, "Tout le monde")] + [(a.pk, a.key, a.label) for a in channels]:
        news, event = rights.level(key, NEWS), rights.level(key, EVENT)
        if not (news or event):
            continue
        rows.append({
            "key": api_key, "label": label,
            "level": LEVEL_NAMES.get(news), "event_level": LEVEL_NAMES.get(event),
            "by": rights.sources[NEWS if news >= event else EVENT].get(key, ""),
        })
    return rows
