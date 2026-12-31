"""Onglet Photos : albums publiés et photos, pour les PG connectés qui ont accepté les
règles d'usage. Les images viennent du cache de Kinapp ; seul l'original est relayé
depuis le NAS, à la demande et avec une limite par jour."""
from urllib.parse import quote

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import Profile
from accounts.views import terms_accepted

from . import access, faces, images, nas, quota
from .models import Album, Folder, Photo, RemovalRequest

SIZES = {"thumb", "large"}


def _forbidden(request):
    if not terms_accepted(Profile.objects.filter(user=request.user).first()):
        return Response({"detail": "Accepte d'abord les règles d'usage."}, status=status.HTTP_403_FORBIDDEN)
    return None


def _img(p: Photo, size: str) -> str:
    return f"/api/photos/{p.pk}/{size}"


def _photo(p: Photo) -> dict:
    return {"id": p.pk, "w": p.width, "h": p.height, "name": p.name,
            "taken_at": p.taken_at.isoformat() if p.taken_at else None,
            "thumb": _img(p, "thumb"), "large": _img(p, "large")}


def _shown():
    return Photo.objects.filter(ready=True, hidden=False, missing=False)


def _album_json(a: Album, manager: bool) -> dict:
    cover = a.cover if a.cover and a.cover.shown else _shown().filter(album=a).first()
    d = {"id": a.pk, "title": a.title, "date": a.date.isoformat() if a.date else None,
         "count": a.photo_count, "cover": _img(cover, "thumb") if cover else None, "folder": a.folder_id}
    if manager:
        d["proms"] = sorted(a.proms_set(), reverse=True)
    return d


@api_view(["GET"])
def albums(request):
    """Albums publiés que ce PG peut voir, et les dossiers qui en contiennent (avec leurs
    parents, pour naviguer). Les gestionnaires voient tous les albums publiés."""
    if r := _forbidden(request):
        return r
    who = access.viewer(request.user)
    shown = [a for a in Album.objects.filter(visible=True, missing=False, photo_count__gt=0)
             .select_related("cover") if access.album_visible(a, who)]
    folders = {f.pk: f for f in Folder.objects.all()}
    counts: dict[int, int] = {}
    for a in shown:
        seen, fid = set(), a.folder_id
        while fid in folders and fid not in seen:  # compte l'album dans chaque dossier parent
            seen.add(fid)
            counts[fid] = counts.get(fid, 0) + 1
            fid = folders[fid].parent_id
    data = [_album_json(a, who["manager"]) for a in shown]
    fdata = [{"id": f.pk, "title": f.title, "parent": f.parent_id if f.parent_id in counts else None,
              "albums": counts[f.pk]} for f in folders.values() if f.pk in counts]
    return Response({"available": nas.configured() or bool(data), "albums": data, "folders": fdata,
                     "originals": settings.PHOTOS["ORIGINALS_PER_DAY"] > 0, "can_manage": who["manager"],
                     "faces": faces.allowed(request.user)})


@api_view(["GET"])
def album(request, pk):
    if r := _forbidden(request):
        return r
    a = get_object_or_404(Album, pk=pk, visible=True)
    if not access.album_visible(a, access.viewer(request.user)):
        return Response(status=404)
    try:
        offset = max(0, int(request.GET.get("offset", 0)))
    except ValueError:
        offset = 0
    size = settings.PHOTOS["PAGE_SIZE"]
    qs = _shown().filter(album=a)
    total = qs.count()
    page = [_photo(p) for p in qs[offset:offset + size]]
    nxt = offset + size if offset + size < total else None
    return Response({"album": {"id": a.pk, "title": a.title, "date": a.date.isoformat() if a.date else None,
                               "folder": a.folder_id},
                     "total": total, "photos": page, "next": nxt})


def _visible_photo(pk, request, *, manager_sees_hidden=False) -> Photo:
    """Photo que ce PG a le droit de voir (404 sinon : on ne dit pas qu'elle existe)."""
    if manager_sees_hidden and (request.user.is_staff or access.can_manage(request.user)):
        # Admins et phot'ss voient aussi les photos masquées (demandes de retrait, albums non publiés).
        return get_object_or_404(Photo, pk=pk, ready=True)
    p = get_object_or_404(_shown().select_related("album"), pk=pk, album__visible=True)
    if not access.album_visible(p.album, access.viewer(request.user)):
        raise Http404
    return p


@api_view(["GET"])
def image(request, pk, size):
    if size not in SIZES:
        return Response(status=404)
    if r := _forbidden(request):
        return r
    p = _visible_photo(pk, request, manager_sees_hidden=True)
    if not quota.take(request.user, size):
        return Response({"detail": "Limite de photos du jour atteinte. Réessaie demain."}, status=429)
    path = images.file_path(p.pk, size)
    headers = {"Cache-Control": "private, max-age=604800"}
    if settings.PHOTOS["ACCEL"]:
        # Caddy envoie le fichier lui-même (voir frontend/Caddyfile), après ce contrôle.
        return HttpResponse(headers={**headers, "X-Accel-Redirect": "/" + images.rel_path(p.pk, size)})
    if not path.exists():
        return Response(status=404)
    resp = FileResponse(open(path, "rb"), content_type="image/webp")
    for k, v in headers.items():
        resp[k] = v
    return resp


@api_view(["GET"])
def original(request, pk):
    if r := _forbidden(request):
        return r
    limit = settings.PHOTOS["ORIGINALS_PER_DAY"]
    if limit <= 0 or not nas.configured():
        return Response({"detail": "Téléchargement des originaux désactivé."}, status=404)
    p = _visible_photo(pk, request)
    if not quota.take(request.user, "original"):
        return Response({"detail": f"Limite de {limit} originaux par jour atteinte."}, status=429)
    client = nas.Client()

    def stream():
        try:
            yield from client.download(p.path)
        finally:
            client.logout()
            client.http.close()

    try:
        gen = stream()
        first = next(gen)  # échoue ici (et proprement) si le NAS ne répond pas
    except (nas.NasError, StopIteration):
        quota.give_back(request.user, "original")
        return Response({"detail": "Original indisponible (NAS injoignable)."}, status=503)

    def chain():
        yield first
        yield from gen

    resp = StreamingHttpResponse(chain(), content_type="application/octet-stream")
    resp["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(p.name)}"
    if p.size:
        resp["Content-Length"] = str(p.size)
    resp["Cache-Control"] = "private, no-store"
    return resp


@api_view(["POST"])
def removal(request, pk):
    """Demande de retrait : la photo disparaît tout de suite de Kinapp."""
    if r := _forbidden(request):
        return r
    p = _visible_photo(pk, request)
    reason = str(request.data.get("reason", ""))[:500].strip()
    RemovalRequest.objects.create(photo=p, user=request.user, reason=reason)
    Photo.objects.filter(pk=p.pk).update(hidden=True)
    from .index import refresh_counts

    refresh_counts()
    return Response({"ok": True}, status=201)
