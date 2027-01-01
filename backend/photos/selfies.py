"""Fichiers de « Mes photos », chiffrés (Fernet, clé tirée de SECRET_KEY) dans `<cache des photos>/visages/` :
photos de référence (WebP sans métadonnées), puis l'empreinte qui les remplace. Ce dossier n'est pas
dans `deploy/kinapp/backup.sh` : ce qui est retiré ne survit pas dans une sauvegarde."""
import base64
import hashlib
import json
import uuid

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .images import cache_dir
from .models import FaceAccess, FaceSelfie


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"kinapp-visages:" + settings.SECRET_KEY.encode()).digest()))


def _path(name):
    return cache_dir() / "visages" / name


def write(data: bytes, name: str = "") -> str:
    name = name or uuid.uuid4().hex
    path = _path(name)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(_fernet().encrypt(data))
    tmp.chmod(0o600)
    tmp.replace(path)
    return name


def load(name: str) -> bytes | None:
    try:
        return _fernet().decrypt(_path(name).read_bytes())
    except (OSError, InvalidToken):
        return None


def read(selfie) -> bytes | None:
    return load(selfie.file)


def erase(name: str):
    if name:
        _path(name).unlink(missing_ok=True)


def load_face(access) -> dict | None:
    """{"refs": [empreintes], "seeds": [[ressemblance, id de photo, empreinte]]}"""
    data = load(access.face_file) if access.face_file else None
    return json.loads(data) if data else None


def write_face(access, face: dict):
    access.face_file = write(json.dumps(face).encode(), access.face_file)


@receiver(post_delete, sender=FaceSelfie)
def _erase(sender, instance, **kwargs):
    erase(instance.file)


@receiver(post_delete, sender=FaceAccess)
def _erase_face(sender, instance, **kwargs):
    erase(instance.face_file)
