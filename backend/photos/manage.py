"""Gestion de l'onglet Photos depuis Kinapp, pour les phot'ss (groupe LDAP phot_ss) et
les admins : dossiers, publication des albums, prom's qui voient chaque album,
couverture, photos masquées, demandes de retrait, actualisation.

Rien n'est jamais écrit sur le NAS : les albums restent les dossiers du NAS, les
dossiers Kinapp ne font que les ranger. Ajouter des photos = les déposer dans le
dossier du NAS (Synology Drive), comme avant.
"""
import datetime
import logging

from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.views import proms_choices

from . import access, index, nas
from .models import Album, Folder, Photo, RemovalRequest
from .views import _forbidden, _img, _photo

log = logging.getLogger("kinapp.photos")


def _guard(request):
    if r := _forbidden(request):
        return r
    if not access.can_manage(request.user):
        return Response({"detail": "Réservé aux phot'ss et aux admins."}, status=403)
    return None


def _folder_json(f: Folder) -> dict:
    return {"id": f.pk, "title": f.title, "parent": f.parent_id, "order": f.order}


def _album_json(a: Album) -> dict:
    cover = a.cover if a.cover_id and a.cover.shown else None
    return {"id": a.pk, "title": a.title, "path": a.path, "date": a.date.isoformat() if a.date else None,
            "visible": a.visible, "folder": a.folder_id, "proms": sorted(a.proms_set(), reverse=True),
            "count": a.photo_count, "total": getattr(a, "n_total", None), "hidden": getattr(a, "n_hidden", 0),
            "missing": a.missing, "error": a.last_error,
            "cover": _img(cover, "thumb") if cover else None, "cover_id": a.cover_id}


def _albums():
    return (Album.objects.select_related("cover")
            .annotate(n_total=Count("photos", filter=Q(photos__missing=False)),
                      n_hidden=Count("photos", filter=Q(photos__hidden=True, photos__missing=False))))


def _overview():
    last = index.last_run()
    used = {p for a in Album.objects.exclude(proms="") for p in a.proms_set()}
    return {
        "folders": [_folder_json(f) for f in Folder.objects.all()],
        "albums": [_album_json(a) for a in _albums()],
        "removals": RemovalRequest.objects.filter(status=RemovalRequest.PENDING).count(),
        "last_run": last.isoformat() if last else None,
        "refresh_requested": index.refresh_requested(),
        "nas": nas.configured(),
        "proms_choices": sorted(set(proms_choices()[:6]) | used, reverse=True),
    }


@api_view(["GET"])
def overview(request):
    if r := _guard(request):
        return r
    return Response(_overview())


def _parent(value, folder: Folder | None = None):
    """Dossier parent demandé ; refuse un dossier dans lui-même ou dans un de ses enfants."""
    if value in (None, "", 0):
        return None
    parent = get_object_or_404(Folder, pk=int(value))
    if folder is not None and folder.pk in {f.pk for f in parent.ancestors()}:
        raise ValueError("Un dossier ne peut pas être rangé dans lui-même.")
    return parent


@api_view(["POST"])
def folder_create(request):
    if r := _guard(request):
        return r
    title = str(request.data.get("title", "")).strip()[:200]
    if not title:
        return Response({"detail": "Donne un titre au dossier."}, status=400)
    try:
        parent = _parent(request.data.get("parent"))
    except ValueError as e:
        return Response({"detail": str(e)}, status=400)
    f = Folder.objects.create(title=title, parent=parent)
    log.info("photos : dossier %s créé par %s", f.pk, request.user.pk)
    return Response(_folder_json(f), status=201)


@api_view(["PATCH", "DELETE"])
def folder_detail(request, pk):
    if r := _guard(request):
        return r
    f = get_object_or_404(Folder, pk=pk)
    if request.method == "DELETE":
        # Ses albums et sous-dossiers remontent d'un cran : rien n'est perdu.
        with transaction.atomic():
            Album.objects.filter(folder=f).update(folder=f.parent)
            Folder.objects.filter(parent=f).update(parent=f.parent)
            f.delete()
        log.info("photos : dossier %s supprimé par %s", pk, request.user.pk)
        return Response(status=204)
    d = request.data
    if "title" in d:
        title = str(d["title"]).strip()[:200]
        if not title:
            return Response({"detail": "Le titre ne peut pas être vide."}, status=400)
        f.title = title
    if "parent" in d:
        try:
            f.parent = _parent(d["parent"], f)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
    if "order" in d:
        try:
            f.order = int(d["order"])
        except (TypeError, ValueError):
            return Response({"detail": "Ordre invalide."}, status=400)
    f.save()
    return Response(_folder_json(f))


@api_view(["GET", "PATCH"])
def album_detail(request, pk):
    if r := _guard(request):
        return r
    a = get_object_or_404(Album, pk=pk)
    if request.method == "GET":
        try:
            offset = max(0, int(request.GET.get("offset", 0)))
        except ValueError:
            offset = 0
        size = 120
        qs = a.photos.filter(ready=True, missing=False)
        total = qs.count()
        pending = set(RemovalRequest.objects.filter(photo__album=a, status=RemovalRequest.PENDING)
                      .values_list("photo_id", flat=True))
        photos = [{**_photo(p), "hidden": p.hidden, "removal": p.pk in pending} for p in qs[offset:offset + size]]
        waiting = a.photos.filter(ready=False, missing=False, failed=False).count()
        return Response({"album": _album_json(_albums().get(pk=a.pk)), "total": total, "photos": photos,
                         "next": offset + size if offset + size < total else None, "waiting": waiting})
    d = request.data
    fields = []
    if "title" in d:
        title = str(d["title"]).strip()[:200]
        if not title:
            return Response({"detail": "Le titre ne peut pas être vide."}, status=400)
        a.title = title
        fields.append("title")
    if "date" in d:
        try:
            a.date = datetime.date.fromisoformat(d["date"]) if d["date"] else None
        except (TypeError, ValueError):
            return Response({"detail": "Date invalide."}, status=400)
        fields.append("date")
    if "folder" in d:
        a.folder = get_object_or_404(Folder, pk=int(d["folder"])) if d["folder"] else None
        fields.append("folder")
    if "proms" in d:
        try:
            a.proms = access.clean_proms(d["proms"])
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        fields.append("proms")
    if "cover" in d:
        a.cover = get_object_or_404(Photo, pk=int(d["cover"]), album=a, ready=True) if d["cover"] else None
        fields.append("cover")
    publish = False
    if "visible" in d:
        visible = bool(d["visible"])
        publish = visible and not a.visible
        a.visible = visible
        fields.append("visible")
    if fields:
        a.save(update_fields=fields)
        log.info("photos : album %s modifié (%s) par %s", a.pk, ",".join(fields), request.user.pk)
    if publish and nas.configured():
        index.request_refresh()  # miniatures dans la minute, sans attendre l'heure
    return Response(_album_json(_albums().get(pk=a.pk)))


def _resolve(qs, status, user):
    qs.update(status=status, handled_at=timezone.now(), handled_by=user)


@api_view(["PATCH"])
def photo_detail(request, pk):
    """Masquer ou remettre une photo. Remettre une photo dont le retrait était demandé
    vaut refus de la demande."""
    if r := _guard(request):
        return r
    p = get_object_or_404(Photo, pk=pk)
    if "hidden" not in request.data:
        return Response({"detail": "Rien à changer."}, status=400)
    hidden = bool(request.data["hidden"])
    with transaction.atomic():
        Photo.objects.filter(pk=p.pk).update(hidden=hidden)
        pending = RemovalRequest.objects.filter(photo=p, status=RemovalRequest.PENDING)
        if not hidden:
            _resolve(pending, RemovalRequest.REFUSED, request.user)
        if hidden and p.album.cover_id == p.pk:
            Album.objects.filter(pk=p.album_id).update(cover=None)
    index.refresh_counts()
    log.info("photos : photo %s %s par %s", p.pk, "masquée" if hidden else "remise", request.user.pk)
    return Response({"id": p.pk, "hidden": hidden})


@api_view(["GET"])
def removals(request):
    """Demandes de retrait : à traiter, puis les 30 dernières traitées. Le nom de qui a
    demandé n'est pas montré ici (seulement dans /admin)."""
    if r := _guard(request):
        return r

    def row(rr):
        return {"id": rr.pk, "photo": rr.photo_id, "thumb": _img(rr.photo, "thumb") if rr.photo.ready else None,
                "album": rr.photo.album.title, "album_id": rr.photo.album_id, "reason": rr.reason,
                "status": rr.status, "created_at": rr.created_at.isoformat(),
                "handled_at": rr.handled_at.isoformat() if rr.handled_at else None}

    base = RemovalRequest.objects.select_related("photo__album")
    return Response({
        "pending": [row(x) for x in base.filter(status=RemovalRequest.PENDING)],
        "done": [row(x) for x in base.exclude(status=RemovalRequest.PENDING).order_by("-handled_at")[:30]],
    })


@api_view(["POST"])
def removal_decide(request, pk):
    if r := _guard(request):
        return r
    rr = get_object_or_404(RemovalRequest, pk=pk)
    action = request.data.get("action")
    if action not in ("accept", "refuse"):
        return Response({"detail": "Action inconnue."}, status=400)
    with transaction.atomic():
        Photo.objects.filter(pk=rr.photo_id).update(hidden=action == "accept")
        status = RemovalRequest.ACCEPTED if action == "accept" else RemovalRequest.REFUSED
        # Toutes les demandes en cours sur cette photo sont tranchées ensemble.
        _resolve(RemovalRequest.objects.filter(Q(pk=rr.pk) | Q(photo_id=rr.photo_id, status=RemovalRequest.PENDING)),
                 status, request.user)
    index.refresh_counts()
    log.info("photos : retrait %s %s par %s", rr.pk, action, request.user.pk)
    return Response({"ok": True})


@api_view(["POST"])
def refresh(request):
    if r := _guard(request):
        return r
    if not nas.configured():
        return Response({"detail": "Le NAS n'est pas branché."}, status=400)
    index.request_refresh()
    return Response({"ok": True})
