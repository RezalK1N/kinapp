"""Notifications push (Web Push + VAPID) des informations.

Qui reçoit quoi :
- une info publiée part chez les PG dont le réglage est « toutes » ;
- une info épinglée (à la publication, ou épinglée plus tard) part aussi chez ceux
  réglés sur « seulement les épinglées », avec une notification marquée importante ;
- jamais chez l'auteur, jamais chez ceux réglés sur « aucune » ;
- une info pour des audiences (prom's, boquette) ne part que chez leurs membres.
- une info d'un Zt pour lui seul (`only_author`) ne part chez personne.

L'envoi part après l'enregistrement (on_commit), dans un fil à part pour ne pas faire
attendre l'auteur. Un abonnement que le service push déclare mort (404/410) est supprimé.
Sécurité : le serveur POSTe vers l'adresse fournie par le navigateur, donc seuls les
services push connus sont acceptés (PUSH_ALLOWED_HOSTS), en https, sans redirection.
"""
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

log = logging.getLogger(__name__)

NEW = "new"  # publication
PIN = "pin"  # info existante épinglée
PIN_RENOTIFY = timedelta(hours=24)  # au plus une notif d'épinglage par info et par 24 h


def conf() -> dict:
    return settings.PUSH


def enabled() -> bool:
    c = conf()
    return bool(c["VAPID_PUBLIC_KEY"] and c["VAPID_PRIVATE_KEY"] and c["VAPID_SUBJECT"])


def allowed_endpoint(endpoint: str) -> bool:
    """https vers un service push connu (suffixe de nom d'hôte), rien d'autre."""
    try:
        parts = urlsplit(endpoint)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    return any(host == h or host.endswith("." + h) for h in conf()["ALLOWED_HOSTS"])


# --- Contenu ---------------------------------------------------------------

def author_line(user) -> str:
    """« Bucque Nom fam's » (sans le prénom, demandé par Rézal) ; sans bucque : « Prénom Nom fam's »."""
    if user is None:
        return ""
    profile = getattr(user, "profile", None)
    if profile is None:
        return f"{user.first_name} {user.last_name}".strip() or user.get_username()
    first = profile.effective_bucque or profile.effective_first_name
    name = " ".join(x for x in (first, profile.effective_last_name) if x) or user.get_username()
    return f"{name} {profile.effective_fams}".strip()


def payload(info, pinned: bool) -> dict:
    text = " ".join((info.body or "").split())
    if len(text) > 177:
        text = text[:176].rstrip() + "…"
    who = author_line(info.author)
    return {
        "title": f"📌 [{info.title}]" if pinned else f"[{info.title}]",
        "body": f"{who}\n{text}".strip() if who else text,
        "url": f"/infos?i={info.pk}",
        "tag": f"info-{info.pk}",
        "important": pinned,
    }


# --- Destinataires ----------------------------------------------------------

def recipients(info, pinned: bool):
    from accounts.models import Profile

    from .models import PushSubscription

    if info.only_author:  # info d'un Zt pour lui seul : pas de notification
        return []
    if getattr(info, "status", "published") != "published":  # proposition pas encore validée
        return []
    levels = [Profile.NOTIF_ALL, Profile.NOTIF_PINNED] if pinned else [Profile.NOTIF_ALL]
    qs = PushSubscription.objects.filter(Q(user__profile__notif_level__in=levels) | Q(user__profile__isnull=True))
    if info.author_id:
        qs = qs.exclude(user_id=info.author_id)
    subs = list(qs.select_related("user__profile"))
    audiences = list(info.audiences.all())
    if not audiences:
        return subs
    from content.audiences import filter_recipients

    keep = {u.pk for u in filter_recipients({s.user for s in subs}, audiences)}
    return [s for s in subs if s.user_id in keep]


# --- Envoi ------------------------------------------------------------------

class _NoRedirect(requests.Session):
    max_redirects = 0


def send(subscriptions, data: dict) -> dict:
    """Envoie à chaque abonnement ; renvoie le décompte {sent, gone, failed}."""
    from pywebpush import WebPushException, webpush

    from .models import PushSubscription

    c = conf()
    body = json.dumps(data, ensure_ascii=False)
    gone, counts = [], {"sent": 0, "gone": 0, "failed": 0}
    lock = threading.Lock()

    def one(sub):
        if not allowed_endpoint(sub.endpoint):
            with lock:
                gone.append(sub.pk)
            return
        try:
            with _NoRedirect() as session:
                webpush(
                    sub.as_webpush(), body,
                    vapid_private_key=c["VAPID_PRIVATE_KEY"],
                    vapid_claims={"sub": c["VAPID_SUBJECT"]},  # dict neuf : webpush le modifie
                    ttl=c["TTL"], timeout=c["TIMEOUT"], requests_session=session,
                    headers={"Urgency": "high" if data.get("important") else "normal"},
                )
            with lock:
                counts["sent"] += 1
        except WebPushException as exc:
            status = getattr(exc.response, "status_code", None)
            with lock:
                if status in (404, 410):
                    gone.append(sub.pk)
                else:
                    counts["failed"] += 1
            if status not in (404, 410):
                log.warning("notification refusée par %s (HTTP %s)", sub.service, status)
        except Exception as exc:  # réseau, clé mal formée…
            with lock:
                counts["failed"] += 1
            log.warning("notification non envoyée à %s : %s", sub.service, type(exc).__name__)

    subs = list(subscriptions)
    if len(subs) <= 1 or not c["ASYNC"]:
        for s in subs:
            one(s)
    else:
        with ThreadPoolExecutor(max_workers=c["WORKERS"]) as pool:
            list(pool.map(one, subs))
    if gone:
        PushSubscription.objects.filter(pk__in=gone).delete()
        counts["gone"] = len(gone)
    return counts


def _claim(info_id: int, kind: str):
    """Marque l'envoi comme fait, une seule fois : renvoie (info, épinglée) ou None."""
    from content.models import News

    now = timezone.now()
    qs = News.objects.filter(pk=info_id)
    if kind == NEW:
        if not qs.filter(notified_at__isnull=True).update(notified_at=now):
            return None
    else:
        fresh = Q(pin_notified_at__isnull=True) | Q(pin_notified_at__lt=now - PIN_RENOTIFY)
        if not qs.filter(fresh, pinned_until__gt=now).update(pin_notified_at=now):
            return None
    info = News.objects.select_related("author__profile").filter(pk=info_id).first()
    if info is None:
        return None
    pinned = info.is_pinned
    if kind == NEW and pinned:
        News.objects.filter(pk=info_id).update(pin_notified_at=now)
    return info, pinned


def deliver(info_id: int, kind: str) -> dict | None:
    claimed = _claim(info_id, kind)
    if claimed is None:
        return None
    info, pinned = claimed
    counts = send(recipients(info, pinned), payload(info, pinned))
    log.info("info %s (%s) : %s", info_id, kind, counts)
    return counts


def _deliver_safely(info_id, kind):
    try:
        deliver(info_id, kind)
    except Exception:
        log.exception("envoi des notifications de l'info %s impossible", info_id)
    finally:
        if conf()["ASYNC"]:
            from django.db import connection

            connection.close()  # le fil a ouvert sa propre connexion


def schedule(info, kind: str):
    """À appeler dans la requête : l'envoi part une fois la transaction validée."""
    if not enabled():
        return

    def start():
        if conf()["ASYNC"]:
            threading.Thread(target=_deliver_safely, args=(info.pk, kind), daemon=True).start()
        else:
            _deliver_safely(info.pk, kind)

    transaction.on_commit(start)


# --- Propositions (droit « proposer », voir content.rights) ------------------------

def _kind_word(obj) -> str:
    return "Événement" if obj._meta.model_name == "event" else "Info"


def _subs_of(users):
    from .models import PushSubscription

    return list(PushSubscription.objects.filter(user__in=list(users)))


def _deliver_review(model, pk):
    from django.apps import apps

    from content.rights import reviewers

    obj = apps.get_model("content", model).objects.select_related("author__profile").filter(pk=pk).first()
    if obj is None or obj.status != "pending":
        return
    from django.contrib.auth import get_user_model

    from .models import PushSubscription

    users = get_user_model().objects.filter(
        pk__in=PushSubscription.objects.values("user_id")
    ).select_related("profile")
    from content.rights import requested_by

    who = requested_by(obj.author, obj)
    data = {
        "title": f"📝 {_kind_word(obj)} à valider : [{obj.title}]",
        "body": f"Proposée par {who}" if who else "Nouvelle proposition",
        "url": "/infos?publier=info#a-valider",
        "tag": f"review-{model}-{pk}",
        "important": False,
    }
    counts = send(_subs_of(reviewers(obj, users)), data)
    log.info("proposition %s %s : %s", model, pk, counts)


def _deliver_decision(model, pk, accepted):
    from django.apps import apps

    from accounts.models import Profile

    obj = apps.get_model("content", model).objects.filter(pk=pk).first()
    if obj is None or obj.author_id is None:
        return
    profile = Profile.objects.filter(user_id=obj.author_id).first()
    if profile and profile.notif_level == Profile.NOTIF_NONE:
        return
    note = f" : {obj.review_note}" if obj.review_note else ""
    data = {
        "title": f"{'✅' if accepted else '❌'} [{obj.title}]",
        "body": "Ta proposition a été acceptée et publiée." if accepted else f"Ta proposition a été refusée{note}.",
        "url": "/infos?mes=1",
        "tag": f"decision-{model}-{pk}",
        "important": False,
    }
    send(_subs_of([obj.author_id]), data)


def _run_safely(fn, *args):
    try:
        fn(*args)
    except Exception:
        log.exception("notification de proposition impossible (%s)", args)
    finally:
        if conf()["ASYNC"]:
            from django.db import connection

            connection.close()


def _later(fn, *args):
    if not enabled():
        return

    def start():
        if conf()["ASYNC"]:
            threading.Thread(target=_run_safely, args=(fn, *args), daemon=True).start()
        else:
            _run_safely(fn, *args)

    transaction.on_commit(start)


def schedule_review(obj):
    """Prévient les valideurs qu'une proposition les attend."""
    _later(_deliver_review, obj._meta.model_name, obj.pk)


def _deliver_suspension(pk):
    from content.models import Suspension

    s = Suspension.objects.filter(pk=pk).first()
    if s is None:
        return
    until = timezone.localtime(s.until).strftime("%d/%m à %H:%M")
    send(_subs_of([s.user_id]), {
        "title": "Tes publications sont suspendues",
        "body": f"Jusqu'au {until}. Motif : {s.reason}",
        "url": "/profil",
        "tag": f"suspension-{pk}",
        "important": False,
    })


def schedule_suspension(suspension):
    """Prévient un PG que ses publications sont suspendues."""
    _later(_deliver_suspension, suspension.pk)


def schedule_decision(obj, accepted: bool):
    """Prévient l'auteur que sa proposition est acceptée ou refusée."""
    _later(_deliver_decision, obj._meta.model_name, obj.pk, accepted)


def _deliver_boolss(pk):
    from accounts.models import Profile
    from content.models import Bool

    b = Bool.objects.filter(pk=pk).first()
    if b is None or b.state == Bool.State.PENDING:
        return
    if Profile.objects.filter(user_id=b.user_id, notif_level=Profile.NOTIF_NONE).exists():
        return
    ok = b.state == Bool.State.ACCEPTED
    note = f" : {b.review_note}" if b.review_note else ""
    send(_subs_of([b.user_id]), {
        "title": f"{'✅' if ok else '❌'} {b.name} ({b.boquette})",
        "body": "Ton bool'ss est validé." if ok else f"Ton bool'ss a été refusé{note}.",
        "url": "/profil",
        "tag": f"boolss-{pk}",
        "important": False,
    })


def schedule_boolss(boolss):
    """Prévient un PG que son bool'ss est accepté ou refusé."""
    _later(_deliver_boolss, boolss.pk)


# --- « Mes photos » (reconnaissance des visages) --------------------------------------

def _deliver_my_photos(user_id, total, fresh):
    from accounts.models import Profile

    if Profile.objects.filter(user_id=user_id, notif_level=Profile.NOTIF_NONE).exists():
        return
    n = total if fresh is None else fresh
    found = f"{n} {'nouvelle ' if fresh and n == 1 else 'nouvelles ' if fresh else ''}photo{'s' if n > 1 else ''}"
    send(_subs_of([user_id]), {
        "title": "Mes photos",
        "body": f"{found} de toi dans les albums." if n else "Recherche finie : aucune photo de toi pour l'instant.",
        "url": "/photos/moi",
        "tag": "mes-photos",
        "important": False,
    })


def schedule_my_photos(user, total: int, fresh: int | None):
    """Recherche finie (`fresh` None), ou nouvelles photos trouvées depuis la dernière notification."""
    _later(_deliver_my_photos, user.pk, total, fresh)


def _deliver_faces_to_review(user_id):
    from django.contrib.auth import get_user_model

    from content.audiences import ldap_groups
    from content.rights import is_live_admin

    from .models import PushSubscription

    users = get_user_model().objects.filter(pk__in=PushSubscription.objects.values("user_id")).exclude(pk=user_id)
    groups = ldap_groups()
    who = author_line(get_user_model().objects.select_related("profile").filter(pk=user_id).first())
    send(_subs_of(u for u in users.select_related("profile") if is_live_admin(u, groups)), {
        "title": "Photos à vérifier",
        "body": f"{who} s'inscrit à « Mes photos ». C'est bien cette personne ?",
        "url": "/gestion?onglet=visages",
        "tag": f"visages-{user_id}",
        "important": False,
    })


def schedule_faces_to_review(user):
    """Prévient les admins (sauf l'intéressé) qu'une inscription à « Mes photos » les attend."""
    _later(_deliver_faces_to_review, user.pk)
