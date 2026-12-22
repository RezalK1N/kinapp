"""Coffre d'un appareil : ce qu'il faut pour relire Lise sans retaper le mot de passe.

Le mot de passe ENSAM ouvre tout le compte de l'école (mail compris). Il n'est donc gardé
que si le PG le demande, et chiffré avec DEUX morceaux de clé : le SECRET_KEY du serveur,
et une clé tirée au hasard qui n'existe que dans un cookie HttpOnly de l'appareil. La base
Kinapp et le `.env` ne suffisent pas à le relire, une sauvegarde volée non plus.
Il est déchiffré en mémoire le temps d'une lecture demandée par cet appareil.

Conséquence voulue : on le tape une fois par appareil, et Kinapp ne peut pas lire Lise en
tâche de fond (pas de notification « nouvelle note »).

Même coffre pour les cookies de session Lise et la dernière copie des notes et absences.
"""
import base64
import hashlib
import json
import secrets
from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.utils import timezone

from .models import LiseDevice

COOKIE = "kinapp_lise"
MAX_DEVICES = 5


def _fernet(key: str) -> Fernet:
    raw = hashlib.sha256(f"kinapp-lise:{settings.SECRET_KEY}:{key}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(raw))


class Vault:
    def __init__(self, row: LiseDevice, key: str, data: dict):
        self.row, self.key, self.data = row, key, data

    def save(self) -> bool:
        """False si l'appareil a été oublié entre-temps : on ne recrée rien."""
        blob = _fernet(self.key).encrypt(json.dumps(self.data).encode()).decode()
        return bool(LiseDevice.objects.filter(pk=self.row.pk).update(blob=blob))

    def set_cookie(self, response):
        response.set_cookie(
            COOKIE, f"{self.row.selector}.{self.key}", path="/api/",
            max_age=max(0, int((self.row.expires - timezone.now()).total_seconds())),
            httponly=True, secure=settings.SESSION_COOKIE_SECURE, samesite="Strict")


def create(user, username: str, password: str, cookies: dict, remember: bool) -> Vault:
    conf = settings.LISE_PORTAL
    now = timezone.now()
    LiseDevice.objects.filter(expires__lte=now).delete()
    old = LiseDevice.objects.filter(user=user).order_by("-created").values_list("pk", flat=True)
    LiseDevice.objects.filter(pk__in=list(old[MAX_DEVICES - 1:])).delete()
    life = timedelta(days=conf["REMEMBER_DAYS"]) if remember else timedelta(hours=conf["SESSION_HOURS"])
    row = LiseDevice.objects.create(user=user, selector=secrets.token_urlsafe(16), expires=now + life)
    vault = Vault(row, secrets.token_urlsafe(32), {
        "username": username, "password": password if remember else "", "remember": remember,
        "cookies": cookies, "pages": {}})
    vault.save()
    return vault


def load(request) -> Vault | None:
    """Coffre de cet appareil, seulement s'il est au PG connecté."""
    selector, _, key = request.COOKIES.get(COOKIE, "").partition(".")
    if not selector or not key:
        return None
    row = LiseDevice.objects.filter(selector=selector, user_id=request.user.pk).first()
    if row is None:
        return None
    if row.expires <= timezone.now():
        row.delete()
        return None
    try:
        return Vault(row, key, json.loads(_fernet(key).decrypt(row.blob.encode())))
    except (InvalidToken, ValueError):
        return None


def clear_cookie(response):
    response.delete_cookie(COOKIE, path="/api/", samesite="Strict")
