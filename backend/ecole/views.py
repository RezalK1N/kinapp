import functools
import hashlib
import logging
import threading
import time as clock
from contextlib import contextmanager
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import Profile
from accounts.views import LoginThrottle, terms_accepted

from . import coffre, lise, moyennes, scolarite, ue
from .models import Evaluation, EvaluationLink, LiseDevice

log = logging.getLogger("kinapp.lise")


def _day(value, name):
    d = parse_date(value or "")
    if d is None:
        raise ValidationError({name: "Date attendue au format AAAA-MM-JJ."})
    return timezone.make_aware(datetime.combine(d, time.min))


@api_view(["GET"])
def edt(request):
    """Cours Lise du PG connecté, qui chevauchent la période ?from=&to= (to inclus).

    Uniquement l'identifiant Lise de SON profil : l'API ne lit jamais celui d'un autre.
    Toujours 200 : `available = false` et `reason` (`no_id`, `not_configured`,
    `unreachable`) si rien n'est lisible ; `stale = true` si Lise ne répond pas et
    qu'on montre la dernière copie connue. `has_courses` dit si le flux contient au
    moins un cours (sinon l'identifiant est sans doute faux).
    """
    start = _day(request.query_params.get("from"), "from")
    end = _day(request.query_params.get("to"), "to") + timedelta(days=1)
    if end <= start or end - start > timedelta(days=62):
        raise ValidationError({"to": "Période de 62 jours maximum, après « from »."})

    profile = getattr(request.user, "profile", None)
    lise_id = profile.lise_id if profile else ""
    if not lise_id:
        return Response({"available": False, "reason": "no_id", "stale": False, "updated_at": None,
                         "has_courses": False, "events": []})

    data = lise.get_events(lise_id, force=request.query_params.get("refresh") == "1")
    events = [ev for ev in data["events"] if lise.overlaps(ev, start, end)]
    return Response({**data, "has_courses": bool(data["events"]), "events": events})


# --- Notes et absences (compte Lise du PG) --------------------------------------------

MIN_REFRESH = 60  # secondes entre deux lectures de la même page
LOCK_WAIT = 8

_slots = threading.BoundedSemaphore(settings.LISE_PORTAL["PARALLEL"])


class Busy(scolarite.LiseError):
    """Trop de lectures de Lise en même temps : l'appli réessaie toute seule."""


@contextmanager
def _slot():
    if not _slots.acquire(blocking=False):
        raise Busy("trop de lectures à la fois")
    try:
        yield
    finally:
        _slots.release()


def _portal(view):
    """Onglet branché, règles acceptées, et réponse jamais gardée par un cache."""

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if not settings.LISE_PORTAL["URL"]:
            resp = Response({"detail": "Les notes et absences ne sont pas encore branchées.",
                             "code": "not_configured"}, status=404)
        elif not terms_accepted(Profile.objects.filter(user=request.user).first()):
            resp = Response({"detail": "Accepte d'abord les règles d'usage."}, status=403)
        else:
            resp = view(request, *args, **kwargs)
        resp["Cache-Control"] = "private, no-store"
        return resp

    return wrapper


def _fail_keys(user, username: str) -> list[str]:
    """Refus comptés par PG et par compte Lise : ni deviner le mot de passe d'un autre, ni
    faire bloquer son propre compte par l'école."""
    login = hashlib.sha256(username.lower().encode()).hexdigest()[:32]
    return [f"lise-fail:u{user.pk}", f"lise-fail:{login}"]


def _count_failure(user, username: str):
    shared = caches["shared"]
    for key in _fail_keys(user, username):
        shared.set(key, shared.get(key, 0) + 1, settings.KINAPP_LOGIN_LOCK_MINUTES * 60)


def _too_many(user, username: str) -> bool:
    shared = caches["shared"]
    return any(shared.get(k, 0) >= settings.LISE_PORTAL["MAX_FAILURES"] for k in _fail_keys(user, username))


class LiseThrottle(LoginThrottle):
    """Par PG, pas par IP : toute la rez sort par la même adresse."""

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": "lise", "ident": request.user.pk}


def _lise_error(e: scolarite.LiseError):
    if isinstance(e, Busy):
        return Response({"detail": "Beaucoup de PG lisent Lise en ce moment. Réessaie dans une minute.",
                         "code": "busy"}, status=503)
    log.warning("Lise (notes, absences) : %s : %s", type(e).__name__, e)
    if isinstance(e, scolarite.Unreachable):
        return Response({"detail": "Lise ne répond pas pour l'instant. Réessaie dans un moment."}, status=503)
    return Response({"detail": "Lise a changé et Kinapp ne sait plus lire cette page. Préviens le Rézal."}, status=502)


def _need_login(detail="Reconnecte-toi à Lise pour actualiser."):
    return Response({"detail": detail, "code": "lise_login"}, status=401)


def _state(request, vault) -> dict:
    profile = getattr(request.user, "profile", None)
    if vault is None:
        return {"connected": False, "remembered": False, "lise_id": profile.lise_id if profile else ""}
    return {"connected": True, "remembered": bool(vault.data["password"]), "lise_id": vault.data["username"],
            # Session Lise finie et pas de mot de passe gardé : la copie reste lisible.
            "needs_login": not vault.data["password"] and not vault.data["cookies"]}


@api_view(["POST"])
@throttle_classes([LiseThrottle])
@_portal
def lise_connect(request):
    """Ouvre la session Lise du PG. `remember` : garder le mot de passe pour cet appareil."""
    username = str(request.data.get("lise_id") or "").strip()
    password = str(request.data.get("password") or "")
    if not lise.valid_id(username):
        return Response({"detail": "Identifiant Lise attendu au format 2024-1234."}, status=400)
    if not password or len(password) > 256:
        return Response({"detail": "Mot de passe manquant."}, status=400)
    if _too_many(request.user, username):
        return Response({"detail": f"Trop d'essais ratés. Réessaie dans {settings.KINAPP_LOGIN_LOCK_MINUTES} minutes."},
                        status=429)
    client = scolarite.Client()
    try:
        with _slot():
            client.login(username, password)
        cookies = client.cookies()
    except scolarite.BadCredentials:
        _count_failure(request.user, username)
        return Response({"detail": "Lise refuse cet identifiant ou ce mot de passe."}, status=400)
    except scolarite.LiseError as e:
        return _lise_error(e)
    finally:
        client.close()
    caches["shared"].delete_many(_fail_keys(request.user, username))
    old = coffre.load(request)
    if old:
        old.row.delete()
    vault = coffre.create(request.user, username, password, cookies, request.data.get("remember") is True)
    # Premier passage : l'identifiant sert aussi aux cours de l'Agenda.
    Profile.objects.filter(user=request.user, lise_id="").update(lise_id=username)
    resp = Response(_state(request, vault))
    vault.set_cookie(resp)
    return resp


@api_view(["POST"])
@_portal
def lise_disconnect(request):
    """« Oublier » : efface mot de passe, session et copies, sur tous les appareils du PG."""
    LiseDevice.objects.filter(user=request.user).delete()
    resp = Response({"connected": False})
    coffre.clear_cookie(resp)
    return resp


def _read(vault, kind: str) -> dict:
    """Page lue avec la session Lise encore ouverte, sinon en se reconnectant."""
    data = vault.data
    client = scolarite.Client(data["cookies"])
    try:
        try:
            if not data["cookies"]:
                raise scolarite.SessionExpired("pas de session")
            page = client.read(kind)
        except scolarite.SessionExpired:
            data["cookies"] = {}
            if not data["password"]:
                raise
            client.login(data["username"], data["password"])
            page = client.read(kind)
        data["cookies"] = client.cookies()
        return page
    finally:
        client.close()


def _refresh(request, vault, kind: str):
    """Relit Lise et range la copie ; renvoie une réponse d'erreur, ou None si c'est bon."""
    username = vault.data["username"]
    if vault.data["password"] and _too_many(request.user, username):
        return Response({"detail": f"Trop d'essais ratés. Réessaie dans {settings.KINAPP_LOGIN_LOCK_MINUTES} minutes."},
                        status=429)
    try:
        with _slot():
            page = _read(vault, kind)
    except scolarite.BadCredentials:
        # Mot de passe changé à l'école : on l'oublie, sans jamais le réessayer.
        _count_failure(request.user, username)
        vault.data["password"] = ""
        vault.save()
        return _need_login("Lise refuse ton mot de passe (tu l'as peut-être changé). Redonne-le.")
    except scolarite.SessionExpired:
        vault.save()
        return _need_login()
    except scolarite.LiseError as e:
        return _lise_error(e)
    vault.data["pages"][kind] = {**page, "updated_at": timezone.now().isoformat()}
    vault.save()
    return None


def _age(vault, kind: str) -> float:
    page = vault.data["pages"].get(kind)
    return (timezone.now() - datetime.fromisoformat(page["updated_at"])).total_seconds() if page else float("inf")


def _lise_page(request, kind: str):
    vault = coffre.load(request)
    if vault is None:
        if request.method == "POST":
            return _need_login("Connecte-toi à Lise.")
        return Response({**_state(request, None), "page": None, "stale": False})
    if request.method == "POST" and _age(vault, kind) > MIN_REFRESH:
        # Une lecture à la fois par appareil : Lise suit la page ouverte côté serveur.
        shared, lock = caches["shared"], f"lise-lock:{vault.row.pk}"
        until = clock.monotonic() + LOCK_WAIT
        while not shared.add(lock, 1, 60):
            if clock.monotonic() > until:
                return Response({"detail": "Une lecture de Lise est déjà en cours."}, status=409)
            clock.sleep(0.5)
        try:
            vault = coffre.load(request)  # l'autre lecture a pu changer le coffre
            if vault is None:
                return _need_login("Connecte-toi à Lise.")
            if _age(vault, kind) > MIN_REFRESH and (error := _refresh(request, vault, kind)):
                return error
        finally:
            shared.delete(lock)
    page = vault.data["pages"].get(kind)
    return Response({**_state(request, vault), "page": ue.DECORATE[kind](page, vault.data["username"]) if page else None,
                     "stale": _age(vault, kind) > settings.LISE_PORTAL["TTL"]})


@api_view(["GET", "POST"])
@_portal
def notes(request):
    """Mes notes. GET : dernière copie, sans toucher à Lise. POST : relit Lise."""
    return _lise_page(request, "notes")


@api_view(["GET", "POST"])
@_portal
def absences(request):
    """Mes absences, comme `notes`."""
    return _lise_page(request, "absences")


def _averages(request):
    vault = coffre.load(request)
    page = vault.data["pages"].get("notes") if vault else None
    if not page:
        return None, _need_login("Connecte-toi à Lise.")
    # Filière choisie à la main par semestre : ?S7=GIE.
    chosen = {k: v for k, v in request.query_params.items()}
    return page["items"], Response(moyennes.compute(request.user, page["items"], chosen))


@api_view(["GET"])
@_portal
def averages(request):
    """Mes moyennes par UE, calculées sur la dernière copie de mes notes (rien n'est gardé)."""
    return _averages(request)[1]


@api_view(["POST"])
@_portal
def vote(request):
    """Mon choix pour un code Lise : `{sheet, code, evaluation}` (null = pas dans l'Excel)."""
    items, resp = _averages(request)
    if items is None:
        return resp
    sheet, code = str(request.data.get("sheet") or ""), str(request.data.get("code") or "")
    # On ne vote que pour une note qu'on a : pas de vote au hasard sur les codes des autres.
    if code not in {moyennes.note_key(n) for n in items}:
        raise ValidationError({"code": "Cette note n'est pas dans tes notes Lise."})
    evaluation = None
    if (pk := request.data.get("evaluation")) is not None:
        evaluation = Evaluation.objects.filter(pk=pk, unit__sheet=sheet).first() if type(pk) is int else None
        if evaluation is None:
            raise ValidationError({"evaluation": "Évaluation inconnue."})
    elif not moyennes.sheet_exists(sheet):
        raise ValidationError({"sheet": "Filière inconnue."})
    if EvaluationLink.objects.filter(sheet=sheet, note_code=code).exists():
        return Response({"detail": "Le vote est déjà terminé pour cette note."}, status=409)
    moyennes.cast(request.user, sheet, code, evaluation)
    return _averages(request)[1]
