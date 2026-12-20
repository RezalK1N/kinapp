"""Jeton NAS du PG : rangé chiffré dans DriveSession, oublié à l'expiration."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from . import secret
from .models import DriveSession


def get_sid(user) -> str | None:
    s = DriveSession.objects.filter(user=user).first()
    if not s:
        return None
    sid = secret.decrypt(s.sid_encrypted)
    if not sid or s.expires <= timezone.now():
        s.delete()  # le signal ferme la session NAS
        return None
    return sid


def store(user, account: str, sid: str) -> DriveSession:
    DriveSession.objects.filter(user=user).delete()
    return DriveSession.objects.create(
        user=user, account=account, sid_encrypted=secret.encrypt(sid),
        expires=timezone.now() + timedelta(hours=settings.DRIVE["SESSION_HOURS"]))


def drop(user):
    DriveSession.objects.filter(user=user).delete()


def touch(user):
    DriveSession.objects.filter(user=user).update(last_used=timezone.now())
