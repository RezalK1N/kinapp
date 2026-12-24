"""Tags des infos et des événements : de quoi ça parle, pour filtrer.

Un tag est un sujet libre (« Soirée », « Sport »…, gérés dans la page Administration par qui gère
les canaux) ou une association. Celui d'une association a pour clé `asso-<clé du canal>` et n'est
enregistré qu'à sa première utilisation. Un tag ne change ni qui voit la publication, ni qui peut
la publier : c'est le rôle de « Publier pour ».

- `GET /api/tags` : les tags proposés ;
- `POST /api/administration/tags`, `PATCH|DELETE …/<clé>` : les sujets libres."""
from django.shortcuts import get_object_or_404
from django.utils.text import slugify
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import log
from .bools import channel_color
from .models import Audience, Tag

MAX_PER_POST = 5
PREFIX = "asso-"
COLOR = "#8fa9c7"  # sujets libres ; une association garde la couleur de ses bool'ss


def as_json(tag) -> dict:
    a = tag.audience if tag.audience_id else None
    return {"key": tag.key, "label": tag.name, "color": channel_color(a) if a else COLOR}


def _association(a) -> dict:
    return {"key": PREFIX + a.key, "label": a.label, "color": channel_color(a)}


def resolve(keys) -> list:
    """Tags correspondant aux clés, ceux d'association créés au besoin. ValidationError sinon."""
    keys = list(dict.fromkeys(k.strip() for k in keys if k and k.strip()))
    if len(keys) > MAX_PER_POST:
        raise ValidationError({"tags": f"{MAX_PER_POST} tags au plus."})
    found = {t.key: t for t in Tag.objects.filter(key__in=keys)}
    for key in keys:
        if key in found:
            continue
        a = Audience.objects.filter(key=key.removeprefix(PREFIX), kind=Audience.Kind.GROUP).first()
        if a is None or not key.startswith(PREFIX):
            raise ValidationError({"tags": f"Tag inconnu : {key[:46]}."})
        found[key] = for_association(a)
    return [found[k] for k in keys]


def for_association(a) -> Tag:
    return Tag.objects.get_or_create(audience=a, defaults={"key": PREFIX + a.key, "label": a.label[:46], "order": 1000})[0]


@api_view(["GET"])
def available(request):
    groups = Audience.objects.filter(kind=Audience.Kind.GROUP, active=True)
    return Response({
        "topics": [as_json(t) for t in Tag.objects.filter(audience=None)],
        "associations": sorted((_association(a) for a in groups), key=lambda t: slugify(t["label"])),
    })


def _label(request) -> str:
    label = " ".join(str(request.data.get("label", "")).split())
    if not label or len(label) > 46 or not label.isprintable():
        raise ValidationError({"detail": "Donne un nom au tag (46 caractères au plus)."})
    return label


@api_view(["POST"])
def create(request):
    from .manage import _need

    _need(request, "channels")
    label = _label(request)
    key = slugify(label)[:46]
    if not key or key.startswith(PREFIX):
        raise ValidationError({"detail": "Choisis un autre nom."})
    if Tag.objects.filter(key=key).exists():
        raise ValidationError({"detail": "Ce tag existe déjà."})
    last = Tag.objects.filter(audience=None).order_by("-order").values_list("order", flat=True).first() or 0
    tag = Tag.objects.create(key=key, label=label, order=min(last + 1, 999))
    log.add(request.user, f"a créé le tag « {label} »")
    return Response(as_json(tag), status=201)


@api_view(["PATCH", "DELETE"])
def detail(request, key):
    from .manage import _need

    _need(request, "channels")
    tag = get_object_or_404(Tag, key=key, audience=None)
    if request.method == "DELETE":
        log.add(request.user, f"a supprimé le tag « {tag.label} »")
        tag.delete()
        return Response(status=204)
    label = _label(request)
    if label != tag.label:
        log.add(request.user, f"a renommé le tag « {tag.label} » en « {label} »")
        tag.label = label
        tag.save(update_fields=["label"])
    return Response(as_json(tag))
