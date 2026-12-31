"""API de la page Administration (`/administration`), façon modération Discord.

Qui fait quoi (`content.rights`, permissions des rôles) :
- « roles » : créer, modifier, supprimer un rôle. Un non-admin ne touche qu'aux rôles dont tous
  les droits sont déjà les siens (`_check_dominates`) : personne ne donne un droit qu'il n'a pas.
- « channels » : canaux, Zidents, membres autorisés de toutes les associations ;
- « suspend » : suspendre un PG ; « log » : lire le journal ;
- un Zident, sans permission : seulement les membres autorisés de SON association.
Les admins Kinapp ont tout. Rien n'est écrit dans niki ni dans le LDAP.
"""
import logging
import re
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.text import slugify
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from . import audiences as A
from . import log
from .bools import channel_color
from .models import ActionLog, Audience, ChannelGrant, Level, PublishRole, RoleRight, Suspension
from .rights import ALL, KINDS, PERMS, forget, is_live_admin, right_rows, rights_for

logger = logging.getLogger(__name__)
T = RoleRight.Target
LEVELS = {Level.NONE: "rien", Level.PROPOSE: "proposer", Level.PUBLISH: "publier", Level.REVIEW: "valider"}
PERM_LABELS = {
    "pin": "épingler à l'accueil", "suspend": "suspendre un PG", "channels": "gérer les associations et les canaux",
    "log": "voir le journal", "roles": "gérer les rôles", "votes": "organiser les votes",
}
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_SUSPENSION_DAYS = 366
JOURNAL_PAGE = 50


def _need(request, *perms):
    rights = rights_for(request.user)
    if not rights.perms & set(perms):
        raise PermissionDenied("Ton rôle ne permet pas de faire ça.")
    return rights


# --- PG ------------------------------------------------------------------------


def _people() -> dict:
    """{login en minuscules: {username, name, sub}} : annuaire, plus les comptes Kinapp.
    Ni téléphone ni chambre."""
    from accounts import directory
    from accounts.roles import display_name

    out = {}
    try:
        for e in directory.entries():
            out[e["username"].lower()] = _person(e["username"], e["name"], e["first_name"], e["last_name"], e["fams"], e["proms"])
    except Exception as exc:  # niki injoignable : on garde les comptes Kinapp
        logger.warning("annuaire illisible (%s) : comptes Kinapp seulement", type(exc).__name__)
    for u in get_user_model().objects.filter(is_active=True).select_related("profile"):
        if u.username.lower() not in out:
            p = getattr(u, "profile", None)
            out[u.username.lower()] = _person(
                u.username, display_name(u), u.first_name, u.last_name,
                p.effective_fams if p else "", p.effective_proms if p else "",
            )
    return out


def _person(username, name, first, last, fams, proms) -> dict:
    full = f"{first} {last}".strip()
    bits = [full if full != name else "", f"{fams} {proms}".strip()]
    return {"username": username, "name": name or username, "sub": " · ".join(b for b in bits if b)}


def _who(people, login) -> dict:
    return people.get(login.lower()) or {"username": login, "name": login, "sub": ""}


def _logins(value, people, known=()) -> list[str]:
    """Logins demandés, sans doublon. Un login nouveau doit exister (annuaire, Kinapp ou LDAP)."""
    if not isinstance(value, list) or len(value) > 500:
        raise ValidationError({"detail": "Liste de PG attendue."})
    known = {k.lower() for k in known}
    in_ldap = set().union(*A.ldap_groups().values())
    out = []
    for v in value:
        login = str(v).strip().lower()
        if not login or login in out:
            continue
        if "," in login or not (login in known or login in people or login in in_ldap):
            raise ValidationError({"detail": f"PG inconnu : {login[:46]}."})
        out.append(login)
    return out


# --- Rôles -----------------------------------------------------------------------


def _split(text) -> list[str]:
    """Valeurs séparées par des virgules, dans l'ordre et avec leur casse."""
    return [x.strip() for x in (text or "").replace("\n", ",").split(",") if x.strip()]


def _counter():
    """Compte les PG d'un rôle : groupes LDAP, Zidents, et comptes Kinapp pour les prom's."""
    from .rights import trusted_proms

    groups = A.ldap_groups()
    zidents = set().union(*(a.publisher_user_set() for a in Audience.objects.all()))
    users = list(get_user_model().objects.filter(is_active=True).select_related("profile"))
    proms = {}

    def count(role):
        if role.everyone:
            return None
        logins = set(role.user_set())
        for g in role.ldap_group_set():
            logins |= groups.get(g, set())
        if role.zidents:
            logins |= zidents
        if role.locked:
            logins |= {u.username.lower() for u in users if is_live_admin(u, groups)}
        elif role.kinapp_role_set():
            from accounts import roles as R

            logins |= {u.username.lower() for u in users if R.user_roles(u) & role.kinapp_role_set()}
        if role.proms_set():
            if not proms:
                proms.update({u.username.lower(): trusted_proms(u) for u in users})
            logins |= {name for name, p in proms.items() if p & role.proms_set()}
        return len(logins)

    return count


def _role_json(role, people, count) -> dict:
    rights = [
        {"target": r.target, "audience": r.audience.key if r.audience_id else None, "level": r.level,
         "event_level": r.level_for("event")}
        for r in role.rights.all()
    ]
    return {
        "id": role.pk, "name": role.name, "color": role.color, "locked": role.locked, "active": role.active,
        "groups": _split(role.ldap_groups), "proms": _split(role.proms), "kinapp_roles": _split(role.kinapp_roles),
        "users": [{**_who(people, u), "by": (role.added_by or {}).get(u, "")} for u in sorted(role.user_set())],
        "zidents": role.zidents, "everyone": role.everyone,
        "perms": [p for p, field in PERMS.items() if getattr(role, field)],
        "rights": rights, "count": count(role),
    }


def _state(role) -> dict:
    """Le contenu d'un rôle, à plat, pour comparer avant / après."""
    return {
        "name": role.name, "active": role.active,
        "members": {f"groupe {g}" for g in _split(role.ldap_groups)} | {f"prom's {p}" for p in _split(role.proms)}
        | {f"rôle Kinapp {r}" for r in _split(role.kinapp_roles)} | {f"PG {u}" for u in role.user_set()}
        | ({"tous les Zidents"} if role.zidents else set()) | ({"tous les PG"} if role.everyone else set()),
        "perms": {p for p, field in PERMS.items() if getattr(role, field)},
        "rights": {(r.target, r.audience_id, r.audience.label if r.audience_id else r.get_target_display()):
                   (r.level_for("news"), r.level_for("event")) for r in role.rights.select_related("audience")},
    }


def _diff(before, after) -> str:
    out = []
    if before["name"] != after["name"]:
        out.append(f"renommé en « {after['name']} »")
    if before["active"] != after["active"]:
        out.append("activé" if after["active"] else "désactivé")
    out += [f"+ {m}" for m in sorted(after["members"] - before["members"])]
    out += [f"− {m}" for m in sorted(before["members"] - after["members"])]
    for key in sorted(before["rights"].keys() | after["rights"].keys(), key=str):
        old, new = before["rights"].get(key), after["rights"].get(key)
        if (old or (0, 0)) != (new or (0, 0)) or (old is None) != (new is None):
            out.append(f"{key[2]} : {_pair(old)} → {_pair(new)}")
    out += [f"+ {PERM_LABELS[p]}" for p in sorted(after["perms"] - before["perms"])]
    out += [f"− {PERM_LABELS[p]}" for p in sorted(before["perms"] - after["perms"])]
    return " ; ".join(out)


def _pair(levels) -> str:
    if levels is None:
        return "non réglé"
    news, event = (LEVELS[Level(x)] for x in levels)
    return news if news == event else f"{news} (infos), {event} (agenda)"


def _check_dominates(rights, role):
    """Un non-admin ne touche qu'à un rôle dont il a lui-même tous les droits."""
    if rights.admin:
        return
    error = PermissionDenied("Ce rôle a des droits que tu n'as pas : seul un admin peut le modifier ou les donner.")
    if {p for p, field in PERMS.items() if getattr(role, field)} - rights.perms:
        raise error
    for r in role.rights.select_related("audience"):
        for kind in KINDS:
            level = r.level_for(kind)
            if r.target == T.ALL:
                mine = rights.level(ALL, kind)
            elif r.target == T.AUDIENCE:
                mine = rights.level(r.audience_id, kind)
            else:  # droit relatif (prom's, son association…) : le même dans un de mes rôles
                mine = max((x.level_for(kind) for own in rights.roles for x in own.rights.all() if x.target == r.target),
                           default=Level.NONE)
            if level > mine:
                raise error


def _apply_role(role, data, actor, people):
    """Écrit le contenu envoyé par la page (le rôle entier) dans `role`."""
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Rôle illisible."})
    name = str(data.get("name", "")).strip()
    if not name or len(name) > 77:
        raise ValidationError({"detail": "Donne un nom au rôle (77 caractères au plus)."})
    if PublishRole.objects.filter(name__iexact=name).exclude(pk=role.pk).exists():
        raise ValidationError({"detail": "Un autre rôle porte déjà ce nom."})
    color = str(data.get("color") or role.color)
    if not COLOR.match(color):
        raise ValidationError({"detail": "Couleur illisible."})
    known_groups = A.ldap_groups()
    old_groups = role.ldap_group_set()
    groups = _strings(data, "groups")
    for g in groups:
        if "," in g or (g.lower() not in old_groups and g.lower() not in known_groups):
            raise ValidationError({"detail": f"Groupe LDAP inconnu : {g[:46]}."})
    proms = _strings(data, "proms")
    if any(not re.fullmatch(r"\d{3}", p) for p in proms):
        raise ValidationError({"detail": "Prom's attendue sur trois chiffres (226)."})
    old_kinapp = {r.lower(): r for r in _split(role.kinapp_roles)}
    kinapp = _strings(data, "kinapp_roles")
    if any(r.lower() not in old_kinapp for r in kinapp):  # anciens rôles : on peut les retirer, pas en ajouter
        raise ValidationError({"detail": "Rôle Kinapp inconnu."})
    users = _logins(data.get("users", []), people, role.user_set())
    perms = set(_strings(data, "perms"))
    if perms - PERMS.keys():
        raise ValidationError({"detail": "Permission inconnue."})
    everyone = bool(data.get("everyone"))
    if everyone and perms - {"pin"}:
        raise ValidationError({"detail": "Un rôle donné à tous les PG ne peut pas administrer."})

    role.name, role.color, role.active = name, color, bool(data.get("active", True))
    role.ldap_groups, role.proms, role.kinapp_roles = ", ".join(groups), ", ".join(proms), ", ".join(kinapp)
    if len(role.proms) > 177:
        raise ValidationError({"detail": "Trop de prom's."})
    from accounts.roles import display_name

    before = role.added_by or {}
    already = role.user_set()
    role.added_by = {u: before.get(u, "") if u in already else display_name(actor) for u in users}
    role.users = ", ".join(users)
    role.zidents, role.everyone = bool(data.get("zidents")), everyone
    for p, field in PERMS.items():
        setattr(role, field, p in perms)
    rows = _rights_rows(data.get("rights", []))
    role.save()
    role.rights.all().delete()
    RoleRight.objects.bulk_create([RoleRight(role=role, **r) for r in rows])


def _strings(data, field) -> list[str]:
    value = data.get(field, [])
    if not isinstance(value, list) or len(value) > 100:
        raise ValidationError({"detail": f"Liste attendue : {field}."})
    out = []
    for v in value:
        v = str(v).strip()
        if v and v.lower() not in [o.lower() for o in out]:
            out.append(v)
    return out


def _rights_rows(value) -> list[dict]:
    if not isinstance(value, list) or len(value) > 200:
        raise ValidationError({"detail": "Droits illisibles."})
    audiences = {a.key: a for a in Audience.objects.all()}
    rows, seen = [], set()
    for r in value:
        try:
            target = T(r["target"])
            level = Level(r["level"])
            event = Level(r.get("event_level", level))
            audience = audiences[r["audience"]] if target == T.AUDIENCE else None
        except (KeyError, TypeError, ValueError):
            raise ValidationError({"detail": "Droit illisible."})
        key = (target, audience.pk if audience else None)
        if key in seen:
            raise ValidationError({"detail": "Deux droits pour le même canal."})
        seen.add(key)
        rows.append({"target": target, "audience": audience, "level": level, "event_level": None if event == level else event})
    return rows


# --- Vues ------------------------------------------------------------------------


def _channel_json(a, people) -> dict:
    return {
        "key": a.key, "label": a.label, "kind": a.kind, "value": a.value, "active": a.active,
        "color": channel_color(a),
        "zidents": [_who(people, u) for u in sorted(a.publisher_user_set())],
        "grants": [{**_who(people, g.username), "level": g.level} for g in a.grants.all()],
    }


@api_view(["GET"])
def overview(request):
    """Tout ce dont la page a besoin, selon les permissions."""
    rights = rights_for(request.user)
    if not (rights.perms - {"pin", "votes"} or rights.can_review() or rights.zident_of):
        raise PermissionDenied("Réservé à l'administration.")
    data = {"perms": sorted(rights.perms), "admin": rights.admin, "roles": [], "channels": [], "groups": [], "proms_choices": []}
    if rights.perms & {"roles", "channels"}:
        from accounts.views import proms_choices

        people = _people()
        channels = Audience.objects.prefetch_related("grants")
        data["channels"] = [_channel_json(a, people) for a in channels]
        data["groups"] = [{"name": g, "count": len(m)} for g, m in sorted(A.ldap_groups().items())]
        data["proms_choices"] = proms_choices()[:6]
        if "roles" in rights.perms:
            count = _counter()
            roles = PublishRole.objects.prefetch_related("rights__audience")
            data["roles"] = [_role_json(r, people, count) for r in roles]
    return Response(data)


@api_view(["POST"])
@transaction.atomic
def role_create(request):
    rights = _need(request, "roles")
    people = _people()
    last = PublishRole.objects.order_by("-order").values_list("order", flat=True).first() or 0
    role = PublishRole(order=last + 1)
    _apply_role(role, request.data, request.user, people)
    _check_dominates(rights, role)
    empty = {"name": role.name, "active": role.active, "members": set(), "perms": set(), "rights": {}}
    log.add(request.user, f"a créé le rôle « {role.name} » : {_diff(empty, _state(role)) or 'vide'}")
    forget()
    return Response(_role_json(role, people, _counter()), status=201)


@api_view(["PUT", "DELETE"])
@transaction.atomic
def role_detail(request, pk):
    rights = _need(request, "roles")
    role = get_object_or_404(PublishRole.objects.select_for_update(), pk=pk)
    if role.locked:
        raise PermissionDenied("Le rôle des admins ne se modifie pas.")
    _check_dominates(rights, role)
    if request.method == "DELETE":
        log.add(request.user, f"a supprimé le rôle « {role.name} »")
        role.delete()
        forget()
        return Response(status=204)
    people = _people()
    before = _state(role)
    _apply_role(role, request.data, request.user, people)
    _check_dominates(rights, role)
    if change := _diff(before, _state(role)):
        log.add(request.user, f"a modifié le rôle « {before['name']} » : {change}")
    forget()
    return Response(_role_json(role, people, _counter()))


@api_view(["POST"])
def channel_create(request):
    _need(request, "channels")
    kind, value = request.data.get("kind"), str(request.data.get("value", "")).strip()
    label = str(request.data.get("label", "")).strip()
    if kind == Audience.Kind.PROMS:
        if not re.fullmatch(r"\d{3}", value):
            raise ValidationError({"detail": "Prom's attendue sur trois chiffres (227)."})
        label = label or f"Prom's {value}"
    elif kind == Audience.Kind.GROUP:
        if value.lower() not in A.ldap_groups():
            raise ValidationError({"detail": "Groupe LDAP inconnu. Il se crée dans niki."})
    else:
        raise ValidationError({"detail": "Prom's ou association ?"})
    if not label or len(label) > 77:
        raise ValidationError({"detail": "Donne un nom au canal (77 caractères au plus)."})
    if Audience.objects.filter(kind=kind, value__iexact=value).exists():
        raise ValidationError({"detail": "Ce canal existe déjà."})
    base = slugify(value if kind == Audience.Kind.PROMS else label)[:40] or "canal"
    key, n = base, 2
    while key in ("tous", "moi") or Audience.objects.filter(key=key).exists():
        key, n = f"{base}-{n}", n + 1
    last = Audience.objects.filter(kind=kind).order_by("-order").values_list("order", flat=True).first() or 0
    a = Audience.objects.create(key=key, label=label, kind=kind, value=value, order=last + 1)
    log.add(request.user, f"a créé le canal « {a.label} »")
    forget()
    return Response(_channel_json(a, _people()), status=201)


@api_view(["PATCH"])
def channel_detail(request, key):
    """Nom, proposé ou non, Zidents. La prom's ou le groupe ne change pas : les publications
    déjà faites changeraient de public."""
    _need(request, "channels")
    a = get_object_or_404(Audience, key=key)
    people = _people()
    changes = []
    if "label" in request.data:
        label = str(request.data["label"]).strip()
        if not label or len(label) > 77:
            raise ValidationError({"detail": "Donne un nom au canal (77 caractères au plus)."})
        if label != a.label:
            changes.append(f"renommé en « {label} »")
    if "active" in request.data and bool(request.data["active"]) != a.active:
        changes.append("proposé" if request.data["active"] else "plus proposé")
    if "color" in request.data:
        color = str(request.data["color"] or "").strip()
        if color and not COLOR.match(color):
            raise ValidationError({"detail": "Couleur attendue au format #ffcc33."})
        if color != a.color:
            changes.append("couleur des bool'ss changée")
            a.color = color
    if "zidents" in request.data:
        if a.kind != Audience.Kind.GROUP:
            raise ValidationError({"detail": "Une prom's n'a pas de Zident."})
        old = a.publisher_user_set()
        new = _logins(request.data["zidents"], people, old)
        changes += [f"+ Zident {_who(people, u)['name']}" for u in new if u not in old]
        changes += [f"− Zident {_who(people, u)['name']}" for u in sorted(old - set(new))]
        a.publisher_users = ", ".join(new)
    if changes:
        before = a.label
        a.label = str(request.data.get("label", a.label)).strip()
        a.active = bool(request.data.get("active", a.active))
        a.save()
        log.add(request.user, f"a modifié le canal « {before} » : {' ; '.join(changes)}")
        forget()
    return Response(_channel_json(a, people))


@api_view(["GET", "PATCH"])
def association(request, key):
    """Qui publie pour une association : ses Zidents et les membres qu'ils autorisent.
    PATCH {username, level: 0|1|2}. Les membres viennent du groupe LDAP, géré dans niki."""
    a = Audience.objects.filter(key=key, kind=Audience.Kind.GROUP).first()
    rights = rights_for(request.user)
    if a is None or not rights.manages(a):
        raise NotFound("Association introuvable, ou tu n'en es pas Zident.")
    people = _people()
    zidents = a.publisher_user_set()
    members = A.ldap_groups().get(a.value.strip().lower(), set())
    if request.method == "PATCH":
        login = str(request.data.get("username", "")).strip().lower()
        level = request.data.get("level")
        if level not in (0, 1, 2) or isinstance(level, bool):
            raise ValidationError({"detail": "Droit attendu : rien, proposer ou publier."})
        if login in zidents:
            raise ValidationError({"detail": "Un Zident publie déjà pour son association."})
        if login not in members:
            raise ValidationError({"detail": "Ce PG n'est pas dans le groupe de l'association (géré dans niki)."})
        if level:
            from accounts.roles import display_name

            ChannelGrant.objects.update_or_create(
                audience=a, username=login, defaults={"level": level, "added_by": display_name(request.user)[:177]}
            )
        else:
            ChannelGrant.objects.filter(audience=a, username=login).delete()
        log.add(request.user, f"a réglé {_who(people, login)['name']} sur « {LEVELS[Level(level)]} » pour {a.label}")
        forget()
    grants = dict(a.grants.values_list("username", "level"))
    rows = [{**_who(people, u), "zident": u in zidents, "level": grants.get(u, 0)} for u in members | zidents]
    rows.sort(key=lambda r: (not r["zident"], -r["level"], r["name"].casefold()))
    return Response({"key": a.key, "label": a.label, "group": a.value, "members": rows})


def find_people(q: str) -> list[dict]:
    """PG dont la bucque, le nom, la fam's ou l'identifiant contient tous les mots (12 au plus)."""
    from unicodedata import normalize

    def plain(s):
        return normalize("NFD", s).encode("ascii", "ignore").decode().casefold()

    words = plain(q).split()
    if not words:
        return []
    found = [p for p in _people().values() if all(w in plain(f"{p['name']} {p['sub']} {p['username']}") for w in words)]
    found.sort(key=lambda p: (not plain(p["name"]).startswith(words[0]), p["name"].casefold()))
    return found[:12]


@api_view(["GET"])
def people_search(request):
    """PG à ajouter à un rôle, à un canal, ou à regarder."""
    _need(request, "roles", "channels", "suspend", "votes")
    return Response(find_people(request.query_params.get("q", "")))


def _user(username):
    return get_user_model().objects.filter(username__iexact=username).select_related("profile").first()


@api_view(["GET"])
def person(request, username):
    """Les rôles d'un PG, d'où ils viennent, et ce qu'il peut faire."""
    from .rights import Rights

    viewer = _need(request, "roles", "channels", "suspend")
    people = _people()
    user = _user(username)
    if user is None and username.lower() not in people:
        raise NotFound("PG introuvable.")
    data = {**_who(people, username), "has_account": user is not None, "admin": False, "roles": [], "rights": [],
            "perms": [], "suspension": None, "can_suspend": False}
    if user is None:
        return Response(data)
    r = Rights(user)
    admin = is_live_admin(user)
    s = r.suspension
    data.update(
        admin=admin,
        roles=[{"id": x.pk, "name": x.name, "color": x.color, "why": r.why[x.pk]} for x in r.roles],
        rights=right_rows(r),
        perms=sorted(r.perms),
        suspension={"until": s.until, "reason": s.reason, "by": log_name(s.by)} if s else None,
        can_suspend="suspend" in viewer.perms and not admin and user.pk != request.user.pk,
    )
    return Response(data)


def log_name(user) -> str:
    from accounts.roles import display_name

    return display_name(user)


@api_view(["POST", "DELETE"])
@transaction.atomic
def suspension(request, username):
    """POST {until: AAAA-MM-JJ (inclus), reason} suspend ; DELETE lève la suspension."""
    from notifs import push

    _need(request, "suspend")
    user = _user(username)
    if user is None:
        raise NotFound("Ce PG ne s'est jamais connecté à Kinapp.")
    if user.pk == request.user.pk:
        raise ValidationError({"detail": "Tu ne peux pas te suspendre toi-même."})
    active = Suspension.objects.active().filter(user=user)
    if request.method == "DELETE":
        if active.update(lifted_at=timezone.now()):
            log.add(request.user, f"a levé la suspension de {log_name(user)}")
        forget()
        return Response(status=204)
    if is_live_admin(user):
        raise ValidationError({"detail": "Un admin ne se suspend pas : retire-le d'abord du groupe LDAP."})
    try:
        day = parse_date(str(request.data.get("until", "")))
    except ValueError:
        day = None
    today = timezone.localdate()
    if day is None or day < today or day > today + timedelta(days=MAX_SUSPENSION_DAYS):
        raise ValidationError({"detail": "Choisis une date de fin, d'ici un an."})
    reason = str(request.data.get("reason", "")).strip()
    if not reason or len(reason) > 377:
        raise ValidationError({"detail": "Donne un motif (377 caractères au plus)."})
    active.update(lifted_at=timezone.now())
    until = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min)) - timedelta(minutes=1)
    s = Suspension.objects.create(user=user, until=until, reason=reason, by=request.user)
    log.add(request.user, f"a suspendu {log_name(user)} jusqu'au {day:%d/%m/%Y} (motif : {reason})")
    push.schedule_suspension(s)
    forget()
    return Response(status=201)


@api_view(["GET"])
def journal(request):
    """Journal, du plus récent au plus ancien ; `?before=<id>` pour la suite."""
    _need(request, "log")
    qs = ActionLog.objects.order_by("-id")
    before = request.query_params.get("before", "")
    if before.isdigit():
        qs = qs.filter(pk__lt=int(before))
    rows = list(qs[: JOURNAL_PAGE + 1])
    page = rows[:JOURNAL_PAGE]
    return Response({
        "items": [{"id": x.pk, "at": x.at, "who": x.actor_name, "text": x.text} for x in page],
        "next": page[-1].pk if len(rows) > JOURNAL_PAGE else None,
    })
