"""Chemins et noms venant du navigateur : contrôlés avant d'être passés au NAS (le NAS
applique de toute façon les droits du PG)."""
import unicodedata

HIDDEN = {"#recycle", "@eadir", "#snapshot", "@tmp", "@sharebin", ".ds_store", "thumbs.db"}
MAX_NAME = 200


class BadPath(ValueError):
    pass


def clean_path(value) -> str:
    if not isinstance(value, str) or not value.startswith("/") or len(value) > 4000:
        raise BadPath("chemin invalide")
    parts = [p for p in value.split("/") if p != ""]
    if not parts:
        raise BadPath("chemin invalide")
    for p in parts:
        if p in (".", "..") or any(unicodedata.category(c)[0] == "C" for c in p) or "\\" in p:
            raise BadPath("chemin invalide")
    return "/" + "/".join(parts)


def clean_name(value) -> str:
    if not isinstance(value, str):
        raise BadPath("nom invalide")
    name = unicodedata.normalize("NFC", value).strip()
    # Certains navigateurs envoient un chemin complet (C:\\…\\photo.jpg).
    name = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if (not name or name in (".", "..") or len(name) > MAX_NAME
            or any(unicodedata.category(c)[0] == "C" for c in name) or any(c in name for c in '<>:"|?*')):
        raise BadPath("nom invalide")
    return name


def hidden(name: str) -> bool:
    return name.lower() in HIDDEN or name.startswith("@")


def parent(path: str) -> str:
    return path.rsplit("/", 1)[0] or "/"
