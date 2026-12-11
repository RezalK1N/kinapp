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
    """Prénom Nom "Bucque Fams", comme sur WhatsApp."""
    if user is None:
        return ""
    profile = getattr(user, "profile", None)
    name = f"{user.first_name} {user.last_name}".strip() or user.get_username()
    tag = " ".join(x for x in ((profile.effective_bucque, profile.effective_fams) if profile else ()) if x)
    return f'{name} "{tag}"' if tag else name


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
