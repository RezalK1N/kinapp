"""Limites par PG et par jour sur les photos, comptées dans le cache partagé (base de
données) pour valoir sur tous les processus. Les admins n'en ont pas."""
import logging

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone

log = logging.getLogger("kinapp.photos")
LIMITS = {"thumb": "THUMBS_PER_DAY", "large": "LARGE_PER_DAY", "original": "ORIGINALS_PER_DAY"}


def _key(user, kind, day):
    return f"photos:{kind}:{user.pk}:{day.isoformat()}"


def take(user, kind: str) -> bool:
    """Compte une image ; False si la limite du jour est atteinte (et alerte une fois)."""
    if user.is_staff:
        return True
    limit = settings.PHOTOS[LIMITS[kind]]
    day = timezone.localdate()
    cache, key = caches["shared"], _key(user, kind, day)
    n = cache.get(key, 0)
    if n >= limit:
        from .models import QuotaAlert

        _, new = QuotaAlert.objects.get_or_create(user=user, day=day, kind=kind)
        if new:
            log.warning("limite photos atteinte : compte %s, %s (%s)", user.pk, kind, limit)
        return False
    cache.set(key, n + 1, 2 * 86400)
    return True


def give_back(user, kind: str):
    """Annule un comptage (téléchargement d'original qui a échoué)."""
    if user.is_staff:
        return
    cache, key = caches["shared"], _key(user, kind, timezone.localdate())
    n = cache.get(key, 0)
    if n > 0:
        cache.set(key, n - 1, 2 * 86400)
