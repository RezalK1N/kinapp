"""Recherche des PG inscrits à « Mes photos » dans les albums choisis (docs/mes-photos.md).

Lancée en continu par `manage.py visages` (service `visages-recherche`). Le NAS n'est que lu ; chaque photo
passe en mémoire dans le service de calcul, qui ne garde rien. On enregistre seulement, par photo, l'heure de
lecture et le nombre de visages, et par PG inscrit les photos qui lui ressemblent.

- Première lecture : une photo est à lire si elle ne l'a jamais été, ou pas depuis l'inscription la plus récente.
  Tous ceux qui attendent sont cherchés d'un coup. Une photo sans visage n'est plus jamais relue.
- Deuxième lecture, une fois qu'un PG n'a plus rien en attente : ses photos hésitantes ou reconnues sont revues avec
  l'aide de ses visages les plus sûrs. Sous le seuil, la ligne est effacée.
"""
import logging
import time
from datetime import timedelta

import requests
from django.core.cache import caches
from django.db import transaction
from django.db.models import Count, F, Max, Q
from django.utils import timezone

from . import engine, nas, selfies
from .models import Album, FaceAccess, FaceMatch, Photo

log = logging.getLogger("kinapp.visages")

SHOWN = 0.36  # seuil retenu au deuxième essai : 30 photos montrées, aucune erreur
DOUBT = 0.20  # en dessous, la deuxième lecture ne changerait rien
MAX_SEEDS = 12  # visages sûrs gardés par PG (dans son fichier chiffré)
SECONDS = 2.1  # par photo, mesuré sur la VM Kinapp ; remplacé ensuite par la vraie vitesse
SECOND_LOOK = 1.5  # la deuxième lecture ajoute la moitié du temps
ALIVE, SPEED = "visages:vivant", "visages:secondes"
RENOTIFY = timedelta(hours=24)


def active():
    """Inscriptions valables : validées par un admin, avec l'accord sur le texte actuel."""
    from .faces import CONSENT_VERSION

    return FaceAccess.objects.filter(status=FaceAccess.ACCEPTED, consent_version=CONSENT_VERSION, user__is_active=True)


def photos():
    """Photos où l'on cherche : albums publiés et cochés par un admin, photos ni masquées ni disparues."""
    return Photo.objects.filter(ready=True, hidden=False, missing=False, album__visible=True, album__missing=False,
                                album__face_search=True)


def _unread(since):
    return Q(faces_at__isnull=True) | Q(faces_at__lt=since, face_count__gt=0)


def to_read(access=None):
    """Photos qui attendent leur première lecture, pour ce PG ou pour tous."""
    since = access.ready_at if access else active().aggregate(m=Max("ready_at"))["m"]
    return photos().filter(_unread(since)) if since else photos().none()


def to_confirm(access):
    return FaceMatch.objects.filter(access=access, final=False, rejected=False, photo__in=photos())


def remaining(access) -> int:
    return to_read(access).count() + to_confirm(access).count()


def alive() -> bool:
    return bool(engine.configured() and caches["shared"].get(ALIVE))


def eta(at_least=0):
    """Heure de fin estimée de toute la file (les photos attendues par un PG en font partie), ou None.
    `at_least` : photos d'un PG dont l'empreinte n'est pas encore prête, donc pas encore dans la file."""
    if not alive():
        return None
    seconds = max(at_least, to_read().count()) * (caches["shared"].get(SPEED) or SECONDS) * SECOND_LOOK
    return timezone.now() + timedelta(seconds=seconds + 60)


# --- Le travail ---------------------------------------------------------------------


def prepare(access) -> bool:
    """Calcule l'empreinte d'un PG validé, puis efface ses photos de référence."""
    refs = []
    for s in access.selfies.all():
        data = selfies.read(s)
        try:
            ref = engine.reference(data)["ref"] if data else None
        except engine.BadPhoto:
            ref = None
        if ref:
            refs.append(ref)
    with transaction.atomic():
        now = active().select_for_update(of=("self",)).filter(pk=access.pk, ready_at=None).first()
        if now is None:
            return False  # accord retiré pendant le calcul
        if refs:
            selfies.write_face(now, {"refs": refs, "seeds": []})
            now.ready_at = timezone.now()
        else:  # aucun visage net : à refaire (rare, chaque photo est vérifiée à l'envoi)
            now.status, now.reviewed_by = FaceAccess.REFUSED, ""
        now.notified_at = None
        now.save()
        now.selfies.all().delete()
    return True


def _save(access, photo, result, final):
    """Enregistre la ressemblance, sauf si le PG a retiré son accord ou recommencé entre-temps."""
    score = result["score"]
    with transaction.atomic():
        now = active().select_for_update(of=("self",)).filter(pk=access.pk, ready_at=access.ready_at).first()
        if now is None:
            return
        row = FaceMatch.objects.filter(access=now, photo=photo)
        if row.filter(rejected=True).exists():
            return
        if score < (SHOWN if final else DOUBT):
            row.delete()
            return
        FaceMatch.objects.update_or_create(access=now, photo=photo, defaults={"score": score, "final": final})
        if result.get("face"):
            face = selfies.load_face(now)
            if face:
                seeds = [s for s in face["seeds"] if s[1] != photo.pk] + [[score, photo.pk, result["face"]]]
                face["seeds"] = sorted(seeds, key=lambda s: -s[0])[:MAX_SEEDS]
                selfies.write_face(now, face)


def _face(access) -> dict | None:
    """Empreinte du PG. Fichier perdu (sauvegarde restaurée, disque changé) : il devra se réinscrire."""
    face = selfies.load_face(access)
    if face is None:
        from .faces import withdraw

        log.warning("empreinte introuvable pour l'inscription %s", access.pk)
        withdraw(access)
    return face


def drop_seed(access, photo_id):
    """« Ce n'est pas moi » : ce visage, celui d'un autre, ne doit plus servir ni être gardé."""
    face = selfies.load_face(access)
    if face and any(s[1] == photo_id for s in face["seeds"]):
        face["seeds"] = [s for s in face["seeds"] if s[1] != photo_id]
        selfies.write_face(access, face)


class Worker:
    """Une seule instance à la fois (un seul service `visages-recherche`)."""

    def __init__(self, client=None):
        self.client = client or nas.Client()
        self.failures: dict[int, int] = {}

    def _read(self, photo) -> bytes:
        try:
            return b"".join(self.client.download(photo.path))
        except nas.NasError:
            # Le NAS répond la même chose pour une session expirée et un fichier illisible : on se reconnecte.
            self.client.logout()
            self.client.login()
            return b"".join(self.client.download(photo.path))

    def _search(self, photo, people) -> dict | None:
        """Lit la photo et cherche ces PG. None = photo illisible. Panne = EngineDown ou NasError."""
        try:
            res = engine.search(self._read(photo), people)
            self.failures.clear()
            return res
        except engine.BadPhoto:
            return None
        except requests.RequestException as e:  # coupure au milieu du fichier
            error = nas.NasError(type(e).__name__)
        except (nas.NasError, engine.EngineDown) as e:
            error = e
        # Panne générale, ou photo qui bloque à elle seule ? Au troisième échec, si tout répond, on la laisse de côté.
        self.failures[photo.pk] = self.failures.get(photo.pk, 0) + 1
        if self.failures[photo.pk] >= 3 and engine.healthy() and self._nas_answers():
            log.warning("photo %s laissée de côté", photo.pk)
            self.failures.clear()
            return None
        raise error

    def _nas_answers(self) -> bool:
        try:
            self.client.login()
            return True
        except nas.NasError:
            return False

    def step(self) -> bool:
        """Une inscription préparée ou une photo lue. False = rien à faire."""
        caches["shared"].set(ALIVE, True, 600)
        new = active().filter(ready_at=None).first()
        if new:
            return prepare(new)
        people = list(active().filter(ready_at__isnull=False))
        photo = to_read().order_by(F("album__date").desc(nulls_last=True), "-album_id", "pk").first()
        if photo:
            self._first(photo, people)
            return True
        for access in people:
            match = to_confirm(access).select_related("photo").first()
            if match:
                self._second(match, access)
                return True
        return False

    def _first(self, photo, people):
        start, t = timezone.now(), time.monotonic()
        wanted = {}
        for a in people:
            if photo.faces_at is None or a.ready_at > photo.faces_at:
                face = _face(a)
                if face:
                    wanted[str(a.pk)] = (a, face)
        res = self._search(photo, {k: {"refs": face["refs"]} for k, (_, face) in wanted.items()})
        for k, (a, _) in wanted.items() if res else []:
            _save(a, photo, res["scores"][k], final=False)
        # mtime : si le fichier a changé pendant la lecture, l'indexation l'a remis à lire.
        Photo.objects.filter(pk=photo.pk, mtime=photo.mtime).update(
            faces_at=start, face_count=res["faces"] if res else 0)
        cache = caches["shared"]
        took, before = time.monotonic() - t, cache.get(SPEED)
        cache.set(SPEED, took if before is None else 0.98 * before + 0.02 * took, None)

    def _second(self, match, access):
        face = _face(access)
        if face is None:
            return
        seeds = [e for _, pk, e in face["seeds"] if pk != match.photo_id]
        res = self._search(match.photo, {str(access.pk): {"refs": face["refs"], "seeds": seeds}})
        if res:
            _save(access, match.photo, res["scores"][str(access.pk)], final=True)
        else:
            FaceMatch.objects.filter(pk=match.pk).update(final=True)


def announce():
    """Prévient les PG dont la recherche est finie : la première fois, puis s'il y a du nouveau (1 fois par jour)."""
    from notifs import push

    for access in active().filter(ready_at__isnull=False).select_related("user__profile"):
        if access.notified_at and access.notified_at > timezone.now() - RENOTIFY:
            continue
        if not photos().exists() or remaining(access):
            continue
        found = results(access)
        fresh = found.filter(created_at__gt=access.notified_at).count() if access.notified_at else None
        if fresh == 0:
            continue
        FaceAccess.objects.filter(pk=access.pk).update(notified_at=timezone.now())
        push.schedule_my_photos(access.user, found.count(), fresh)


def results(access):
    """Photos retrouvées que ce PG a le droit de voir aujourd'hui."""
    from .access import album_visible, viewer

    who = viewer(access.user)
    ok = [a.pk for a in Album.objects.filter(visible=True, face_search=True) if album_visible(a, who)]
    return access.matches.filter(rejected=False, score__gte=SHOWN, photo__in=photos().filter(album__in=ok))


def albums_state() -> list[dict]:
    since = active().aggregate(m=Max("ready_at"))["m"]
    shown = Q(photos__ready=True, photos__hidden=False, photos__missing=False)
    unread = Q(photos__faces_at__isnull=True)
    if since:
        unread |= Q(photos__faces_at__lt=since, photos__face_count__gt=0)
    rows = Album.objects.filter(visible=True, missing=False).annotate(
        n=Count("photos", filter=shown), left=Count("photos", filter=shown & unread))
    return [{"id": a.pk, "title": a.title, "date": a.date.isoformat() if a.date else None, "count": a.n,
             "on": a.face_search, "left": a.left if a.face_search else None} for a in rows]


def set_albums(ids, on: bool) -> list[Album]:
    """Coche ou décoche des albums publiés. Décocher efface ce qui y avait été trouvé."""
    with transaction.atomic():
        albums = list(Album.objects.filter(pk__in=ids, visible=True).exclude(face_search=on))
        pks = [a.pk for a in albums]
        Album.objects.filter(pk__in=pks).update(face_search=on)
        if not on:
            FaceMatch.objects.filter(photo__album__in=pks).delete()
            Photo.objects.filter(album__in=pks).update(faces_at=None, face_count=0)
    return albums
