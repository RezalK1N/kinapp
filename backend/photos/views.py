"""Onglet Photos : albums publiés et photos, pour les PG connectés qui ont accepté les
règles d'usage. Les images viennent du cache de Kinapp ; seul l'original est relayé
depuis le NAS, à la demande et avec une limite par jour."""
from urllib.parse import quote

from django.conf import settings
from django.core.cache import cache
from django.http import FileResponse, HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.models import Profile
from accounts.views import terms_accepted

from . import images, nas
from .models import Album, Photo, RemovalRequest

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


@api_view(["GET"])
def albums(request):
    if r := _forbidden(request):
        return r
    data = []
    for a in Album.objects.filter(visible=True, missing=False, photo_count__gt=0).select_related("cover"):
        cover = a.cover if a.cover and a.cover.shown else _shown().filter(album=a).first()
        data.append({"id": a.pk, "title": a.title, "date": a.date.isoformat() if a.date else None,
                     "count": a.photo_count, "cover": _img(cover, "thumb") if cover else None})
    return Response({"available": nas.configured() or bool(data), "albums": data,
                     "originals": settings.PHOTOS["ORIGINALS_PER_DAY"] > 0})


@api_view(["GET"])
def album(request, pk):
    if r := _forbidden(request):
        return r
    a = get_object_or_404(Album, pk=pk, visible=True)
    try:
        offset = max(0, int(request.GET.get("offset", 0)))
    except ValueError:
        offset = 0
    size = settings.PHOTOS["PAGE_SIZE"]
    qs = _shown().filter(album=a)
    total = qs.count()
    page = [_photo(p) for p in qs[offset:offset + size]]
    nxt = offset + size if offset + size < total else None
    return Response({"album": {"id": a.pk, "title": a.title, "date": a.date.isoformat() if a.date else None},
                     "total": total, "photos": page, "next": nxt})


def _visible_photo(pk, request=None) -> Photo:
    if request is not None and request.user.is_staff:
        # Les admins voient aussi les photos masquées (demandes de retrait, albums non publiés).
        return get_object_or_404(Photo, pk=pk, ready=True)
    return get_object_or_404(_shown(), pk=pk, album__visible=True)


@api_view(["GET"])
def image(request, pk, size):
    if size not in SIZES:
        return Response(status=404)
    if r := _forbidden(request):
        return r
    p = _visible_photo(pk, request)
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
    p = _visible_photo(pk)
    key = f"photos:orig:{request.user.pk}:{timezone.localdate().isoformat()}"
    n = cache.get(key, 0)
    if n >= limit:
        return Response({"detail": f"Limite de {limit} originaux par jour atteinte."}, status=429)
    cache.set(key, n + 1, 86400)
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
        cache.set(key, n, 86400)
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
    p = _visible_photo(pk)
    reason = str(request.data.get("reason", ""))[:500].strip()
    RemovalRequest.objects.create(photo=p, user=request.user, reason=reason)
    Photo.objects.filter(pk=p.pk).update(hidden=True)
    from .index import refresh_counts

    refresh_counts()
    return Response({"ok": True}, status=201)
