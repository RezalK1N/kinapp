"""Bool'ss : demande par le PG (page Compte), validation par les admins ou le Zident.

- `GET/POST /api/boolss`, `DELETE /api/boolss/<id>` : les miens ;
- `GET /api/boolss/boquettes` : noms connus, pour les suggestions pendant la saisie ;
- `GET /api/administration/boolss`, `POST …/<id> {decision, note, color}` : validation.

Un bool'ss ne donne aucun droit : c'est une étiquette, d'où la validation par quelqu'un qui
connaît la boquette (permission « gérer les associations », ou Zident de celle-ci)."""
import zlib

from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.text import slugify
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from . import log
from .models import Audience, Bool
from .rights import rights_for

MAX_PER_PG = 10
# Institutions sans canal de publication, proposées quand même.
INSTITUTIONS = ["Com Int"]
# Couleurs de la charte ; les autres boquettes en reçoivent une, toujours la même.
COLORS = {"com-int": "#ffcc33", "oenols": "#a982ff", "dko": "#081426"}
PALETTE = ["#6cc4ff", "#4be39a", "#ff9d7a", "#c3a6ff", "#ffb3d1", "#d7e86b", "#ffcc33", "#8fc8f0", "#ff6b6b"]


def slug(text: str) -> str:
    """Pour comparer deux noms de boquette : sans accents, casse, espaces ni apostrophes."""
    return slugify(text.replace("'", "").replace("’", ""))


def default_color(boquette: str) -> str:
    key = slug(boquette)
    return COLORS.get(key) or PALETTE[zlib.crc32(key.encode()) % len(PALETTE)]


def channel_color(audience) -> str:
    return audience.color or default_color(audience.label)


def color_of(b) -> str:
    return channel_color(b.audience) if b.audience_id else b.color or default_color(b.boquette)


def as_json(b) -> dict:
    return {"id": b.pk, "name": b.name, "boquette": b.boquette, "color": color_of(b)}


def of(user) -> list:
    return [
        {**as_json(b), "state": b.state, "review_note": b.review_note}
        for b in Bool.objects.filter(user=user).select_related("audience")
    ]


def _reviewable(user):
    """Les bool'ss que ce PG peut valider."""
    rights = rights_for(user)
    qs = Bool.objects.select_related("audience", "user__profile")
    if "channels" in rights.perms:
        return qs
    if rights.suspension or not rights.zident_of:
        return qs.none()
    # Un Zident ne valide pas le sien : c'est le rôle d'un admin.
    return qs.filter(audience__in=rights.zident_of).exclude(user=user)


def waiting_for(user) -> int:
    return _reviewable(user).filter(state=Bool.State.PENDING).count()


def _known() -> dict:
    """{nom normalisé: (libellé, canal ou None)} : associations des canaux, institutions, puis
    boquettes déjà validées sur un bool'ss."""
    out = {slug(a.label): (a.label, a) for a in Audience.objects.filter(kind=Audience.Kind.GROUP)}
    for label in INSTITUTIONS:
        out.setdefault(slug(label), (label, None))
    for label in Bool.objects.filter(state=Bool.State.ACCEPTED, audience=None).values_list("boquette", flat=True):
        out.setdefault(slug(label), (label, None))
    return out


@api_view(["GET"])
def boquettes(request):
    return Response(sorted((label for label, _ in _known().values()), key=slug))


@api_view(["GET", "POST"])
def mine(request):
    if request.method == "POST":
        name = " ".join(str(request.data.get("name", "")).split())
        boquette = " ".join(str(request.data.get("boquette", "")).split())
        if not name or not boquette:
            raise ValidationError({"detail": "Donne le nom du bool'ss et sa boquette."})
        if len(name) > 46 or len(boquette) > 77:
            raise ValidationError({"detail": "Trop long : 46 caractères pour le bool'ss, 77 pour la boquette."})
        if not (name.isprintable() and boquette.isprintable()):
            raise ValidationError({"detail": "Caractères non acceptés."})
        # Un refus ne compte pas, et peut être redemandé (l'ancienne demande est remplacée).
        current = Bool.objects.filter(user=request.user)
        boquette, audience = _known().get(slug(boquette), (boquette, None))
        same = [b for b in current if slug(b.name) == slug(name) and slug(b.boquette) == slug(boquette)]
        if any(b.state != Bool.State.REFUSED for b in same):
            raise ValidationError({"detail": "Tu as déjà ce bool'ss, ou il attend une validation."})
        if current.exclude(state=Bool.State.REFUSED).count() >= MAX_PER_PG:
            raise ValidationError({"detail": f"{MAX_PER_PG} bool'ss au plus."})
        for b in same:
            b.delete()
        Bool.objects.create(user=request.user, name=name, boquette=boquette, audience=audience)
    return Response(of(request.user), status=201 if request.method == "POST" else 200)


@api_view(["DELETE"])
def remove(request, pk):
    get_object_or_404(Bool, pk=pk, user=request.user).delete()
    return Response(of(request.user))


def _row(b) -> dict:
    from accounts.roles import display_name

    profile = getattr(b.user, "profile", None)
    bits = [f"{b.user.first_name} {b.user.last_name}".strip(),
            f"{profile.effective_fams} {profile.effective_proms}".strip() if profile else ""]
    return {**as_json(b), "state": b.state, "at": b.created_at, "username": b.user.get_username(),
            "who": display_name(b.user), "sub": " · ".join(x for x in bits if x)}


@api_view(["GET"])
def overview(request):
    """Demandes en attente, puis bool'ss acceptés, que ce PG peut gérer."""
    rights = rights_for(request.user)
    if "channels" not in rights.perms and not (rights.zident_of and not rights.suspension):
        raise PermissionDenied("Réservé aux admins et aux Zidents.")
    qs = _reviewable(request.user)
    return Response({
        "pending": [_row(b) for b in qs.filter(state=Bool.State.PENDING)],
        "accepted": [_row(b) for b in qs.filter(state=Bool.State.ACCEPTED).order_by("boquette", "name")],
        "can_color": "channels" in rights.perms,
    })


def _set_color(b, color):
    """La couleur vaut pour toute la boquette : sur son canal, sinon sur tous ses bool'ss."""
    if b.audience_id:
        b.audience.color = color
        b.audience.save(update_fields=["color"])
        return
    key = slug(b.boquette)
    ids = [x.pk for x in Bool.objects.filter(audience=None) if slug(x.boquette) == key]
    Bool.objects.filter(pk__in=ids).update(color=color)
    b.color = color


@api_view(["POST"])
def decide(request, pk):
    """« accept », « refuse » (aussi pour retirer un bool'ss accepté), ou seulement `color`."""
    from accounts.roles import display_name

    from .manage import COLOR

    b = _reviewable(request.user).filter(pk=pk).first()
    if b is None:
        raise NotFound("Bool'ss introuvable.")
    decision, color = request.data.get("decision"), request.data.get("color")
    if decision not in (None, "accept", "refuse"):
        raise ValidationError({"detail": "Accepter ou refuser ?"})
    if color is not None:
        if "channels" not in rights_for(request.user).perms:
            raise PermissionDenied("Seul un admin choisit la couleur d'une boquette.")
        if not COLOR.match(str(color)):
            raise ValidationError({"detail": "Couleur attendue au format #ffcc33."})
        _set_color(b, str(color))
    if decision:
        from notifs import push

        b.state = Bool.State.ACCEPTED if decision == "accept" else Bool.State.REFUSED
        b.review_note = "" if decision == "accept" else str(request.data.get("note", "")).strip()[:177]
        b.reviewed_by, b.reviewed_at = request.user, timezone.now()
        b.save(update_fields=["state", "review_note", "reviewed_by", "reviewed_at"])
        verb = "accepté" if decision == "accept" else "refusé"
        log.add(request.user, f"a {verb} le bool'ss « {b} » de {display_name(b.user)}")
        push.schedule_boolss(b)
    return Response(_row(b))
