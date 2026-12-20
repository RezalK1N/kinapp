"""Onglet Drive : les dossiers d'équipe du NAS, vus avec le compte du PG.

Connexion : le PG redonne son mot de passe, vérifié contre niki AVANT d'aller au NAS (un
mot de passe faux ne doit jamais atteindre le NAS : il bloque l'adresse de Kinapp après
quelques échecs, et Photos tomberait avec). Kinapp ne garde que le jeton de session NAS.
"""
import functools
import hashlib
import logging
from urllib.parse import quote

from django.conf import settings
from django.core.cache import caches
from django.http import StreamingHttpResponse
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from accounts.models import Profile
from accounts.providers import get_provider
from accounts.views import LoginThrottle, terms_accepted

from . import nas, office, paths, quota, session
from .models import DriveSession

log = logging.getLogger("kinapp.drive")
THUMB_SIZES = {"small", "medium", "large"}
NAS_FAIL_MAX = 2  # refus du NAS alors que niki dit oui : on arrête vite d'essayer


def _need_login():
    return Response({"detail": "Reconnecte ton Drive.", "code": "drive_login"}, status=401)


def _nas_error(e: nas.NasError):
    if isinstance(e, nas.SessionExpired):
        return _need_login()
    if isinstance(e, nas.Unreachable):
        return Response({"detail": "Le NAS ne répond pas. Réessaie dans un moment."}, status=503)
    if e.code in nas.NOT_PERMITTED:
        return Response({"detail": "Le NAS ne te donne pas ce droit sur ce dossier."}, status=403)
    if e.code in nas.NOT_FOUND:
        return Response({"detail": "Fichier ou dossier introuvable."}, status=404)
    if e.code in nas.EXISTS:
        return Response({"detail": "Un élément porte déjà ce nom."}, status=409)
    if e.code == 416 or e.code == 415:
        return Response({"detail": "Plus de place sur le NAS pour ce dossier."}, status=507)
    log.warning("Drive : erreur NAS %s", e.code)
    return Response({"detail": f"Le NAS a refusé l'opération (code {e.code})."}, status=502)


def _gate(request):
    if not nas.configured():
        return Response({"detail": "Le Drive n'est pas encore branché.", "code": "not_configured"}, status=404)
    if not terms_accepted(Profile.objects.filter(user=request.user).first()):
        return Response({"detail": "Accepte d'abord les règles d'usage."}, status=403)
    return None


def _session_alive(client) -> bool:
    """Le jeton est-il encore bon ? (lecture légère ; NAS injoignable = on ne conclut rien)"""
    try:
        client.call("SYNO.FileStation.List", 2, "list_share", offset=0, limit=1)
    except nas.SessionExpired:
        return False
    except nas.NasError:
        return True
    return True


def with_nas(view):
    """Vue qui parle au NAS avec le jeton du PG ; 401 « drive_login » s'il n'en a pas."""

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if r := _gate(request):
            return r
        sid = session.get_sid(request.user)
        if not sid:
            return _need_login()
        client = nas.Nas(sid)
        keep_open = False
        try:
            resp = view(request, client, *args, **kwargs)
            keep_open = isinstance(resp, StreamingHttpResponse)
            return resp
        except paths.BadPath as e:
            return Response({"detail": str(e).capitalize() + "."}, status=400)
        except nas.NasError as e:
            if isinstance(e, nas.SessionExpired):
                if _session_alive(client):
                    # Le jeton marche encore : c'est l'opération que le NAS refuse, pas la
                    # session. On ne déconnecte pas le PG pour autant.
                    log.warning("drive : le NAS refuse %s avec le code %s alors que la session est valide",
                                view.__name__, e.code)
                    return Response({"detail": f"Le NAS a refusé l'opération (code {e.code})."}, status=502)
                session.drop(request.user)
            return _nas_error(e)
        finally:
            if not keep_open:
                client.close()

    return wrapper


@api_view(["GET"])
def status_view(request):
    if not nas.configured():
        return Response({"available": False})
    s = DriveSession.objects.filter(user=request.user).first() if session.get_sid(request.user) else None
    return Response({"available": True, "connected": bool(s), "account": s.account if s else None,
                     "expires": s.expires.isoformat() if s else None, "office": office.enabled(),
                     "upload_max_mb": settings.DRIVE["UPLOAD_MAX_MB"], "blocked": nas.nas_blocked()})


@api_view(["POST"])
@throttle_classes([LoginThrottle])
def connect(request):
    if r := _gate(request):
        return r
    if nas.nas_blocked():
        return Response({"detail": "Le NAS refuse les connexions de Kinapp pour l'instant. Réessaie dans 30 minutes."},
                        status=503)
    password = request.data.get("password") or ""
    otp = str(request.data.get("otp") or "").strip()[:10]
    if not password:
        return Response({"detail": "Mot de passe manquant."}, status=400)
    username = request.user.username
    shared = caches["shared"]
    fails_key = "login-fail:" + hashlib.sha256(username.lower().encode()).hexdigest()[:32]
    nas_key = f"drive:nas-fail:{request.user.pk}"
    lock_minutes = settings.KINAPP_LOGIN_LOCK_MINUTES
    if shared.get(fails_key, 0) >= settings.KINAPP_LOGIN_MAX_FAILURES:
        return Response({"detail": f"Trop d'essais ratés. Réessaie dans {lock_minutes} minutes."}, status=429)
    if shared.get(nas_key, 0) >= NAS_FAIL_MAX:
        return Response({"detail": "Le NAS a refusé ton mot de passe deux fois. Réessaie dans une heure, "
                                   "ou vérifie ton compte avec le Rézal."}, status=429)
    # 1. niki d'abord : un mot de passe faux ne part pas au NAS.
    try:
        identity = get_provider().authenticate(username, password)
    except Exception:
        return Response({"detail": "Impossible de joindre niki pour l'instant."}, status=503)
    if identity is None or identity.username.lower() != username.lower():
        shared.set(fails_key, shared.get(fails_key, 0) + 1, lock_minutes * 60)
        return Response({"detail": "Mot de passe incorrect."}, status=400)
    shared.delete(fails_key)
    # 2. Session NAS au nom du PG.
    account = nas.account_for(username)
    try:
        sid = nas.login(account, password, otp)
    except nas.Unreachable:
        return Response({"detail": "Le NAS ne répond pas. Réessaie dans un moment."}, status=503)
    except nas.AuthRefused as e:
        if e.code in (nas.AUTH_OTP_REQUIRED, nas.AUTH_OTP_FAILED):
            msg = "Code de double authentification incorrect." if otp else "Le NAS demande ton code de double authentification."
            return Response({"detail": msg, "code": "otp_required"}, status=401)
        if e.code == nas.AUTH_IP_BLOCKED:
            return Response({"detail": "Le NAS refuse les connexions de Kinapp pour l'instant. Réessaie dans 30 minutes."},
                            status=503)
        if e.code in (nas.AUTH_NO_PERMISSION, nas.AUTH_DISABLED):
            return Response({"detail": "Ton compte n'a pas accès au Drive sur le NAS. Vois avec le Rézal."}, status=403)
        if e.code == nas.AUTH_OTP_ENFORCED:
            return Response({"detail": "Le NAS impose la double authentification : active-la sur drive.rezal.fr d'abord."},
                            status=403)
        shared.set(nas_key, shared.get(nas_key, 0) + 1, 3600)
        log.warning("Drive : le NAS refuse le compte %s (code %s) alors que niki l'accepte", request.user.pk, e.code)
        return Response({"detail": "Le NAS refuse ce mot de passe (il n'est peut-être pas à jour sur le Drive). "
                                   "Vois avec le Rézal."}, status=403)
    shared.delete(nas_key)
    s = session.store(request.user, account, sid)
    return Response({"connected": True, "account": account, "expires": s.expires.isoformat()})


@api_view(["POST"])
def disconnect(request):
    session.drop(request.user)
    return Response({"connected": False})


@api_view(["GET"])
@with_nas
def spaces(request, client):
    items = [i for i in client.shares() if not paths.hidden(i.name)]
    session.touch(request.user)
    return Response({"spaces": [i.json() for i in items]})


@api_view(["GET"])
@with_nas
def listing(request, client):
    path = paths.clean_path(request.GET.get("path"))
    try:
        offset = max(0, int(request.GET.get("offset", 0)))
    except ValueError:
        offset = 0
    items, total = client.list(path, offset=offset, limit=500)
    here = client.info(path)
    shown = [i for i in items if not paths.hidden(i.name)]
    shown.sort(key=lambda i: (not i.is_dir, i.name.lower()))
    nxt = offset + 500 if offset + 500 < total else None
    return Response({"path": path, "name": here.name, "writable": bool(here.writable),
                     "items": [i.json() for i in shown], "next": nxt})


@api_view(["GET"])
@with_nas
def search(request, client):
    path = paths.clean_path(request.GET.get("path"))
    q = str(request.GET.get("q") or "").strip()[:80]
    if len(q) < 2:
        return Response({"items": []})
    pattern = "".join(c for c in q if c not in "*?[]")
    items = [i for i in client.search(path, f"*{pattern}*") if not any(paths.hidden(p) for p in i.path.split("/"))]
    return Response({"items": [i.json() for i in items]})


def _stream_response(upstream, content_type: str, headers: dict):
    def body():
        try:
            yield from upstream.iter_content(256 * 1024)
        finally:
            upstream.close()

    resp = StreamingHttpResponse(body(), content_type=content_type)
    length = upstream.headers.get("Content-Length")
    if length and length.isdigit():
        resp["Content-Length"] = length
    for k, v in headers.items():
        resp[k] = v
    # Rien de ce qui vient du NAS ne s'exécute sur le domaine de Kinapp.
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return resp


@api_view(["GET"])
@with_nas
def thumb(request, client):
    path = paths.clean_path(request.GET.get("path"))
    size = request.GET.get("size", "small")
    if size not in THUMB_SIZES:
        size = "small"
    if not quota.take(request.user, "thumb"):
        return Response({"detail": "Limite d'aperçus du jour atteinte."}, status=429)
    up = client.thumb(path, size)
    ctype = up.headers.get("Content-Type", "").split(";")[0].strip().lower()
    if ctype not in ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp"):
        up.close()
        return Response(status=404)
    return _stream_response(up, ctype, {"Cache-Control": "private, max-age=3600"})


@api_view(["GET"])
@with_nas
def download(request, client):
    path = paths.clean_path(request.GET.get("path"))
    if not quota.take(request.user, "download"):
        return Response({"detail": "Limite de téléchargements du jour atteinte. Réessaie demain."}, status=429)
    up = client.download(path)
    name = path.rsplit("/", 1)[-1]
    if up.headers.get("Content-Type", "").startswith("application/zip") and "." not in name[-6:]:
        name += ".zip"  # un dossier arrive zippé
    return _stream_response(up, "application/octet-stream", {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "private, no-store"})


@api_view(["POST"])
@with_nas
def upload(request, client):
    folder = paths.clean_path(request.data.get("path"))
    f = request.FILES.get("file")
    if not f:
        return Response({"detail": "Aucun fichier reçu."}, status=400)
    max_mb = settings.DRIVE["UPLOAD_MAX_MB"]
    if f.size > max_mb * 1024 * 1024:
        return Response({"detail": f"Fichier trop lourd ({max_mb} Mo au plus)."}, status=413)
    if not quota.take(request.user, "upload"):
        return Response({"detail": "Limite d'envois du jour atteinte."}, status=429)
    name = paths.clean_name(request.data.get("name") or f.name)
    stem, ext = nas.split_name(name)
    # Jamais d'écrasement : « rapport (2).pdf » si « rapport.pdf » existe déjà.
    for n in range(1, 30):
        candidate = name if n == 1 else f"{stem} ({n}){ext}"
        f.seek(0)
        try:
            client.upload(folder, candidate, f, f.size, overwrite=False)
        except nas.NasError as e:
            if e.code in nas.EXISTS:
                continue
            raise
        return Response({"item": {"name": candidate, "path": f"{folder}/{candidate}", "dir": False, "size": f.size}},
                        status=201)
    return Response({"detail": "Trop de fichiers portent déjà ce nom."}, status=409)


@api_view(["POST"])
@with_nas
def mkdir(request, client):
    folder = paths.clean_path(request.data.get("path"))
    name = paths.clean_name(request.data.get("name"))
    item = client.mkdir(folder, name)
    return Response({"item": item.json()}, status=201)


@api_view(["POST"])
@with_nas
def office_open(request, client):
    if not office.enabled():
        return Response({"detail": "L'éditeur de documents n'est pas branché."}, status=404)
    path = paths.clean_path(request.data.get("path"))
    return Response(office.build_config(request, client, path, bool(request.data.get("mobile"))))
