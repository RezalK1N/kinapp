"""Appels au service de calcul des visages (`visages/serveur.py`), sur le réseau interne de Docker.
Il ne garde rien. Les empreintes sont pour Kinapp des textes opaques : aucun calcul n'est fait ici."""
import base64

import requests
from django.conf import settings


class EngineDown(Exception):
    """Service absent ou en panne : à réessayer plus tard."""


class BadPhoto(Exception):
    """Cette photo-là ne peut pas être lue."""


def configured() -> bool:
    return bool(settings.PHOTOS["FACES_URL"])


def _post(path, data: bytes, timeout, **q) -> dict:
    with requests.Session() as http:
        http.trust_env = False  # réseau interne : jamais par un proxy
        try:
            r = http.post(settings.PHOTOS["FACES_URL"] + path, timeout=timeout,
                          json={"image": base64.b64encode(data).decode(), **q})
            if r.status_code in (413, 422):
                raise BadPhoto
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            raise EngineDown(type(e).__name__) from None


def healthy() -> bool:
    try:
        with requests.Session() as http:
            http.trust_env = False
            return http.get(settings.PHOTOS["FACES_URL"] + "/sante", timeout=5).ok
    except requests.RequestException:
        return False


def reference(data: bytes, timeout=60) -> dict:
    """{"faces": nombre de visages, "ref": empreinte, ou null s'il n'y a pas exactement un visage}"""
    return _post("/reference", data, timeout)


def search(data: bytes, people: dict) -> dict:
    """{"faces": n, "scores": {id: {"score", "face"}}}, voir visages/serveur.py."""
    return _post("/recherche", data, 300, people=people)
