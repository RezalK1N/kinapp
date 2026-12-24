"""PDF joints aux infos : contrôle à l'envoi et lecture réservée à qui voit l'info.

Seulement des PDF, reconnus à leur contenu et pas à leur nom, toujours renvoyés en
`application/pdf` + `nosniff` : le navigateur ne peut pas les prendre pour une page web."""
import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError

DEFAULTS = {"DOCS_MAX": 5, "DOC_MAX_MB": 10}


def conf(key):
    return settings.KINAPP_INFOS.get(key, DEFAULTS[key])


def clean_name(name: str) -> str:
    """Nom montré aux PG : sans chemin ni caractère de contrôle, toujours en .pdf."""
    name = re.split(r"[\\/]", name or "")[-1]
    name = "".join(c for c in name if c.isprintable() and c not in '"<>').strip()
    stem = re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE).strip(" .") or "document"
    return f"{stem[:110]}.pdf"


def check(f) -> str:
    """Vérifie un fichier envoyé et renvoie le nom à afficher. Lève ValidationError."""
    name = clean_name(getattr(f, "name", ""))
    limit = conf("DOC_MAX_MB")
    if f.size > limit * 1024 * 1024:
        raise ValidationError(f"« {name} » est trop lourd ({limit} Mo max par PDF).")
    f.seek(0)
    head = f.read(1024)
    f.seek(0)
    if b"%PDF-" not in head:  # la norme tolère quelques octets avant l'en-tête
        raise ValidationError(f"« {getattr(f, 'name', 'fichier')} » n'est pas un PDF.")
    return name


def new_basename() -> str:
    return f"{uuid.uuid4().hex}.pdf"


def response(doc, download: bool):
    from django.http import FileResponse

    resp = FileResponse(doc.file.open("rb"), as_attachment=download, filename=doc.name, content_type="application/pdf")
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, max-age=3600"
    return resp
