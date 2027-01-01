"""Indexation : découvre les albums, recense les photos et fabrique les miniatures.

Lancé par `manage.py photos_index` (toutes les heures dans le service jobs). Lecture seule
sur le NAS : List pour les dossiers, Download pour lire chaque nouvelle photo une fois.
"""
import fcntl
import logging
import tempfile
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

from . import images
from .models import Album, Photo
from .nas import Client, NasError

log = logging.getLogger("kinapp.photos")


REFRESH_FLAG = ".actualiser"
LAST_RUN = ".derniere-passe"


def request_refresh():
    """Demande une passe tout de suite (bouton de l'admin). Le service jobs regarde ce
    fichier chaque minute : la passe ne tourne pas dans la requête web."""
    d = images.cache_dir()
    d.mkdir(parents=True, exist_ok=True)
    (d / REFRESH_FLAG).touch()


def refresh_requested(clear: bool = False) -> bool:
    f = images.cache_dir() / REFRESH_FLAG
    if not f.exists():
        return False
    if clear:
        f.unlink(missing_ok=True)
    return True


def last_run():
    """Date de fin de la dernière passe (ou None)."""
    import datetime

    f = images.cache_dir() / LAST_RUN
    try:
        return datetime.datetime.fromtimestamp(f.stat().st_mtime, tz=datetime.timezone.utc)
    except OSError:
        return None


def _excluded(name: str) -> bool:
    return name.startswith("@") or name.startswith(".") or name in settings.PHOTOS["EXCLUDE"]


def _is_photo(name: str) -> bool:
    return PurePosixPath(name).suffix.lower().lstrip(".") in {e.lower() for e in settings.PHOTOS["EXTENSIONS"]}


def discover(nas: Client) -> int:
    """Chaque sous-dossier d'une racine devient un album caché (s'il n'existe pas déjà)."""
    created = 0
    for root in settings.PHOTOS["ROOTS"]:
        for e in nas.list(root):
            if e.is_dir and not _excluded(e.name):
                _, new = Album.objects.get_or_create(path=e.path, defaults={"title": e.name})
                created += new
    return created


def walk(nas: Client, folder: str):
    """Photos d'un dossier et de ses sous-dossiers."""
    for e in nas.list(folder):
        if _excluded(e.name):
            continue
        if e.is_dir:
            yield from walk(nas, e.path)
        elif _is_photo(e.name):
            yield e


def scan(nas: Client, album: Album) -> list[int]:
    """Met l'index de l'album à jour ; renvoie les photos à (re)traiter."""
    seen, todo = set(), []
    known = {p.path: p for p in album.photos.all()}
    for e in walk(nas, album.path):
        seen.add(e.path)
        p = known.get(e.path)
        new = False
        if p is None:
            # Déplacée depuis un autre album, ou nouvelle.
            p, new = Photo.objects.get_or_create(path=e.path, defaults={"album": album, "name": e.name})
        changed = new or p.size != e.size or p.mtime != e.mtime
        p.album, p.name, p.size, p.mtime, p.missing = album, e.name, e.size, e.mtime, False
        if changed:
            p.ready = p.failed = False
            if p.faces_at:  # le fichier a changé : à relire pour « Mes photos »
                p.faces_at = None
                p.face_matches.all().delete()
        p.save()
        if not p.ready and not p.failed:
            todo.append(p.pk)
    album.photos.exclude(path__in=seen).update(missing=True)
    return todo


def process(nas: Client, photo: Photo, tmpdir: Path) -> bool:
    src = tmpdir / f"src-{photo.pk}"
    try:
        with open(src, "wb") as f:
            for chunk in nas.download(photo.path):
                f.write(chunk)
        info = images.make(photo.pk, src)
    except NasError:
        raise  # NAS indisponible : on arrête la passe, on réessaiera
    except Exception as e:  # fichier abîmé, format inattendu…
        log.warning("photo %s illisible : %s", photo.pk, type(e).__name__)
        photo.failed = True
        photo.save(update_fields=["failed"])
        return False
    finally:
        src.unlink(missing_ok=True)
    photo.width, photo.height = info["width"], info["height"]
    photo.taken_at = info["taken_at"] or photo.taken_at
    photo.ready = True
    photo.save(update_fields=["width", "height", "taken_at", "ready"])
    return True


def refresh_counts():
    for a in Album.objects.annotate(n=Count("photos", filter=Q(photos__ready=True, photos__hidden=False,
                                                                photos__missing=False))):
        if a.photo_count != a.n:
            Album.objects.filter(pk=a.pk).update(photo_count=a.n)


def run(only_visible: bool = True, limit: int | None = None, log_fn=log.info) -> dict:
    """Une passe complète. Les albums cachés sont recensés mais pas traités (pas de
    miniatures tant qu'ils ne sont pas publiés), sauf only_visible=False."""
    limit = settings.PHOTOS["MAX_PER_RUN"] if limit is None else limit
    stats = {"albums_new": 0, "done": 0, "failed": 0, "skipped": False}
    cache = images.cache_dir()
    cache.mkdir(parents=True, exist_ok=True)
    # Une seule passe à la fois (service jobs, commande lancée à la main…) : deux passes en
    # parallèle créaient la même photo deux fois (IntegrityError sur path).
    lock = open(cache / ".index.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        log_fn("Une autre passe est en cours : rien à faire.")
        stats["skipped"] = True
        return stats
    try:
        return _run(only_visible, limit, stats, cache, log_fn)
    finally:
        lock.close()


def _run(only_visible, limit, stats, cache, log_fn):
    with Client() as nas, tempfile.TemporaryDirectory(dir=cache) as tmp:
        stats["albums_new"] = discover(nas)
        albums = Album.objects.all()
        if only_visible:
            albums = albums.filter(visible=True)
        for album in albums:
            try:
                todo = scan(nas, album)
                album.missing, album.last_error = False, ""
            except NasError as e:
                album.last_error = str(e)[:300]
                if "408" in str(e):  # dossier introuvable
                    album.missing = True
                album.indexed_at = timezone.now()
                album.save(update_fields=["missing", "last_error", "indexed_at"])
                continue
            for pk in todo:
                if limit and stats["done"] + stats["failed"] >= limit:
                    break
                ok = process(nas, Photo.objects.get(pk=pk), Path(tmp))
                stats["done" if ok else "failed"] += 1
            if album.cover_id is None:
                album.cover = album.photos.filter(ready=True, hidden=False, missing=False).first()
            album.indexed_at = timezone.now()
            album.save(update_fields=["missing", "last_error", "indexed_at", "cover"])
            log_fn(f"{album.title} : {len(todo)} à traiter")
            refresh_counts()  # l'album apparaît dès qu'il est prêt, sans attendre la fin de la passe
    # Fichiers disparus du NAS : on garde la ligne (et son éventuel masquage), pas les images.
    for pk in Photo.objects.filter(missing=True, ready=True).values_list("pk", flat=True):
        images.remove(pk)
    Photo.objects.filter(missing=True, ready=True).update(ready=False)
    refresh_counts()
    (cache / LAST_RUN).touch()
    return stats
