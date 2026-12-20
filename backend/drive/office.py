"""Éditeur de documents (ONLYOFFICE Docs) branché sur le Drive.

1. Le PG ouvre un document : Kinapp lit ses infos sur le NAS (avec SON jeton), crée une
   OfficeSession (jeton aléatoire) et renvoie la configuration de l'éditeur, signée (JWT).
2. Le serveur de documents télécharge le fichier sur `office/file/<jeton>` (réseau Docker,
   requête signée), Kinapp le relaie depuis le NAS avec la session du PG.
3. Quand tout le monde a fermé le document, le serveur de documents appelle
   `office/callback/<jeton>` (statut 2) avec l'adresse du fichier modifié : Kinapp le récupère
   CHEZ LUI (adresse interne, jamais une adresse arbitraire) et l'enregistre sur le NAS avec la
   session d'un PG qui a le droit d'écrire. Si le fichier a changé sur le NAS entre-temps, la
   version de Kinapp est enregistrée à côté au lieu d'écraser.
"""
import hashlib
import logging
import secrets
import tempfile
from datetime import timedelta
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from . import nas, paths, secret, session
from .models import OfficeSession

log = logging.getLogger("kinapp.drive")

# extension → (type d'éditeur, modifiable). Les formats Office récents se modifient ; les
# autres s'ouvrent en lecture (les modifier les convertirait).
TYPES = {
    "docx": ("word", True), "doc": ("word", False), "odt": ("word", False), "rtf": ("word", False),
    "txt": ("word", False), "xlsx": ("cell", True), "xls": ("cell", False), "ods": ("cell", False),
    "csv": ("cell", False), "pptx": ("slide", True), "ppt": ("slide", False), "odp": ("slide", False),
    "pdf": ("pdf", False),
    # Fichiers à macros et modèles : ouverts en lecture (l'enregistrement par l'éditeur pourrait
    # perdre les macros VBA).
    "xlsm": ("cell", False), "xlsb": ("cell", False), "xltx": ("cell", False), "xltm": ("cell", False),
    "docm": ("word", False), "dotx": ("word", False), "pptm": ("slide", False), "ppsx": ("slide", False),
    "potx": ("slide", False),
}
MAX_SAVE_BYTES = 300 * 1024 * 1024


def conf():
    return settings.ONLYOFFICE


def enabled() -> bool:
    c = conf()
    return bool(c["INTERNAL_URL"] and c["JWT_SECRET"] and nas.configured())


def file_type(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _display_name(user) -> str:
    p = getattr(user, "profile", None)
    bucque = p.effective_bucque if p else ""
    full = f"{user.first_name} {user.last_name}".strip()
    return bucque or full or user.username


def doc_key(path: str, item) -> str:
    """Même fichier, même version = même clé : ceux qui l'ouvrent ensemble le modifient ensemble."""
    return hashlib.sha256(f"{path}\n{item.mtime}\n{item.size}".encode()).hexdigest()[:40]


def build_config(request, client, path: str, mobile: bool) -> dict:
    item = client.info(path)
    if item.is_dir:
        raise paths.BadPath("c'est un dossier")
    ext = file_type(item.name)
    if ext not in TYPES:
        raise paths.BadPath("ce type de fichier ne s'ouvre pas dans l'éditeur")
    doc_type, editable = TYPES[ext]
    can_edit = bool(editable and item.writable)
    c = conf()
    OfficeSession.objects.filter(expires__lt=timezone.now()).delete()
    token = secrets.token_urlsafe(32)
    key = doc_key(path, item)
    OfficeSession.objects.create(token=token, user=request.user, path=path, key=key, can_edit=can_edit,
                                 expires=timezone.now() + timedelta(hours=c["SESSION_HOURS"]))
    config = {
        "document": {
            "fileType": ext, "key": key, "title": item.name,
            "url": f"{c['CALLBACK_BASE']}/api/drive/office/file/{token}",
            "permissions": {"edit": can_edit, "comment": can_edit, "review": can_edit, "download": True,
                            "print": True, "copy": True},
        },
        "documentType": doc_type,
        # L'éditeur « mobile » d'ONLYOFFICE est en lecture seule dans l'édition gratuite
        # (vérifié avec la 10.0) : le téléphone reçoit l'interface d'ordinateur, modifiable.
        "type": "desktop",
        "editorConfig": {
            "mode": "edit" if can_edit else "view",
            "callbackUrl": f"{c['CALLBACK_BASE']}/api/drive/office/callback/{token}",
            "lang": "fr", "region": "fr-FR",
            "user": {"id": f"kinapp-{request.user.pk}", "name": _display_name(request.user)},
            "customization": {"compactHeader": True, "hideRightMenu": mobile, "feedback": False,
                              "help": False, "plugins": False},
        },
    }
    config["token"] = secret.jwt_encode(config, c["JWT_SECRET"])
    return {"config": config, "api_js": f"{c['PUBLIC_PATH']}/web-apps/apps/api/documents/api.js",
            "can_edit": can_edit, "readonly_reason": None if can_edit else (
                "Lecture seule : ce format s'ouvre sans modification." if not editable
                else "Lecture seule : le NAS ne te donne pas le droit d'écrire ici.")}


def _signed(request) -> dict | None:
    """Charge utile d'une requête du serveur de documents (jeton dans l'en-tête Authorization)."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    return secret.jwt_decode(auth[7:].strip(), conf()["JWT_SECRET"])


def _live(token: str) -> OfficeSession | None:
    return OfficeSession.objects.select_related("user").filter(token=token, expires__gt=timezone.now()).first()


@csrf_exempt
@require_GET
def file_view(request, token):
    """Le serveur de documents lit le fichier (avec la session NAS du PG qui l'a ouvert)."""
    if not enabled() or _signed(request) is None:
        return HttpResponse(status=403)
    s = _live(token)
    sid = session.get_sid(s.user) if s else None
    if not sid:
        return HttpResponse(status=410)
    client = nas.Nas(sid)
    try:
        up = client.download(s.path)
    except nas.NasError as e:
        client.close()
        log.warning("éditeur : lecture impossible sur le NAS (code %s)", e.code)
        return HttpResponse(status=502)

    def body():
        try:
            yield from up.iter_content(256 * 1024)
        finally:
            up.close()
            client.close()

    resp = StreamingHttpResponse(body(), content_type="application/octet-stream")
    if (n := up.headers.get("Content-Length", "")).isdigit():
        resp["Content-Length"] = n
    return resp


def internal_url(url: str) -> str | None:
    """Adresse du fichier modifié chez le serveur de documents, traduite vers son adresse
    interne. Toute autre adresse est refusée (pas de requête vers un hôte arbitraire)."""
    c = conf()
    try:
        u = urlsplit(url)
    except ValueError:
        return None
    if u.scheme not in ("http", "https"):
        return None
    inner = urlsplit(c["INTERNAL_URL"])
    path = u.path
    if u.hostname == inner.hostname:
        pass
    elif c["PUBLIC_PATH"] and path.startswith(c["PUBLIC_PATH"] + "/"):
        path = path[len(c["PUBLIC_PATH"]):]
    else:
        return None
    if ".." in path.split("/"):
        return None
    return c["INTERNAL_URL"] + path + (f"?{u.query}" if u.query else "")


def _fetch(url: str):
    """Fichier modifié dans un fichier temporaire (taille bornée)."""
    tmp = tempfile.TemporaryFile()
    with requests.get(url, stream=True, timeout=60, allow_redirects=False) as r:
        r.raise_for_status()
        n = 0
        for chunk in r.iter_content(256 * 1024):
            n += len(chunk)
            if n > MAX_SAVE_BYTES:
                tmp.close()
                raise ValueError("fichier trop gros")
            tmp.write(chunk)
    tmp.seek(0)
    return tmp, n


def _save(s: OfficeSession, tmp, size: int) -> bool:
    """Enregistre sur le NAS avec la session d'un PG qui peut écrire (celui du callback,
    sinon un autre qui éditait la même version)."""
    candidates = [s] + list(OfficeSession.objects.select_related("user")
                            .filter(key=s.key, can_edit=True, expires__gt=timezone.now()).exclude(pk=s.pk))
    folder, name = paths.parent(s.path), s.path.rsplit("/", 1)[-1]
    for cand in candidates:
        if not cand.can_edit:
            continue
        sid = session.get_sid(cand.user)
        if not sid:
            continue
        client = nas.Nas(sid)
        try:
            target = name
            try:
                current = client.info(s.path)
                changed = doc_key(s.path, current) != s.key
            except nas.NasError as e:
                if isinstance(e, nas.SessionExpired):
                    raise
                changed = False  # supprimé entre-temps : on le recrée
            if changed:
                stem, ext = nas.split_name(name)
                target = f"{stem} (modifié dans Kinapp {timezone.localtime():%d-%m %Hh%M}){ext}"
            tmp.seek(0)
            client.upload(folder, target, tmp, size, overwrite=not changed)
            OfficeSession.objects.filter(key=s.key).update(saved=timezone.now())
            log.info("éditeur : document enregistré sur le NAS (compte %s%s)", cand.user_id,
                     ", à côté car modifié entre-temps" if changed else "")
            return True
        except nas.SessionExpired:
            session.drop(cand.user)
        except nas.NasError as e:
            log.warning("éditeur : enregistrement refusé par le NAS (code %s)", e.code)
        finally:
            client.close()
    return False


@csrf_exempt
@require_POST
def callback_view(request, token):
    if not enabled():
        return JsonResponse({"error": 1}, status=403)
    claims = _signed(request)
    if claims is None:
        return JsonResponse({"error": 1}, status=403)
    data = claims.get("payload", claims)  # le corps signé fait foi, pas le corps brut
    s = OfficeSession.objects.select_related("user").filter(token=token).first()
    if not s or not isinstance(data, dict):
        return JsonResponse({"error": 1})
    st = data.get("status")
    if st in (2, 6):
        url = internal_url(str(data.get("url") or ""))
        if not url:
            log.warning("éditeur : adresse du fichier modifié refusée")
            return JsonResponse({"error": 1})
        try:
            tmp, size = _fetch(url)
        except (requests.RequestException, ValueError) as e:
            log.warning("éditeur : fichier modifié illisible (%s)", type(e).__name__)
            return JsonResponse({"error": 1})
        try:
            ok = _save(s, tmp, size)
        finally:
            tmp.close()
        return JsonResponse({"error": 0 if ok else 1})
    if st in (3, 7):
        log.warning("éditeur : le serveur de documents signale une erreur d'enregistrement (%s)", st)
    return JsonResponse({"error": 0})
