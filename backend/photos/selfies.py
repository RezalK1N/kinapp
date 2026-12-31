"""Fichiers des photos de référence de « Mes photos » : WebP sans métadonnées, chiffrés
(Fernet, clé tirée de SECRET_KEY), dans `<cache des photos>/visages/`. Ce dossier n'est pas
dans `deploy/kinapp/backup.sh` : une photo retirée ne survit pas dans une sauvegarde."""
import base64
import hashlib
import uuid

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .images import cache_dir
from .models import FaceSelfie


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"kinapp-visages:" + settings.SECRET_KEY.encode()).digest()))


def _path(name):
    return cache_dir() / "visages" / name


def write(data: bytes) -> str:
    name = uuid.uuid4().hex
    path = _path(name)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_bytes(_fernet().encrypt(data))
    path.chmod(0o600)
    return name


def read(selfie) -> bytes | None:
    try:
        return _fernet().decrypt(_path(selfie.file).read_bytes())
    except (OSError, InvalidToken):
        return None


@receiver(post_delete, sender=FaceSelfie)
def _erase(sender, instance, **kwargs):
    _path(instance.file).unlink(missing_ok=True)
