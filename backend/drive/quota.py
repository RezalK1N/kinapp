"""Limites par PG et par jour (cache partagé), contre l'aspiration avec un compte volé.
Les admins n'en ont pas."""
import logging

from django.conf import settings
from django.core.cache import caches
from django.utils import timezone

log = logging.getLogger("kinapp.drive")
LIMITS = {"download": "DOWNLOADS_PER_DAY", "upload": "UPLOADS_PER_DAY", "thumb": "THUMBS_PER_DAY"}


def take(user, kind: str) -> bool:
    if user.is_staff:
        return True
    limit = settings.DRIVE[LIMITS[kind]]
    key = f"drive:{kind}:{user.pk}:{timezone.localdate().isoformat()}"
    cache = caches["shared"]
    n = cache.get(key, 0)
    if n >= limit:
        if n == limit:
            log.warning("limite Drive atteinte : compte %s, %s (%s)", user.pk, kind, limit)
            cache.set(key, n + 1, 2 * 86400)
        return False
    cache.set(key, n + 1, 2 * 86400)
    return True
