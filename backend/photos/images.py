"""Miniatures : deux tailles WebP par photo, sans aucune métadonnée (EXIF, GPS…)."""
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 120_000_000  # au-delà : refus (fichier piégé ou panorama géant)
SIZES = ("thumb", "large")
DATE_TAGS = (0x9003, 0x9004, 0x0132)  # DateTimeOriginal, DateTimeDigitized, DateTime


def cache_dir() -> Path:
    return Path(settings.PHOTOS["CACHE_DIR"])


def rel_path(photo_id: int, size: str) -> str:
    """Chemin dans le cache, relatif : « 12/12345-thumb.webp » (1000 photos par dossier)."""
    return f"{photo_id // 1000}/{photo_id}-{size}.webp"


def file_path(photo_id: int, size: str) -> Path:
    return cache_dir() / rel_path(photo_id, size)


def taken_at(img) -> datetime | None:
    try:
        exif = img.getexif()
        values = [exif.get(t) for t in DATE_TAGS[:2]]
        values += [exif.get_ifd(0x8769).get(t) for t in DATE_TAGS[:2]]
        values.append(exif.get(DATE_TAGS[2]))
        for v in values:
            if isinstance(v, str) and len(v) >= 19:
                d = datetime.strptime(v[:19], "%Y:%m:%d %H:%M:%S")
                return timezone.make_aware(d)
    except Exception:
        pass
    return None


def make(photo_id: int, source: Path) -> dict:
    """Fabrique les deux tailles depuis l'original `source`. Renvoie largeur, hauteur
    (de la grande taille) et date de prise de vue."""
    c = settings.PHOTOS
    with Image.open(source) as img:
        when = taken_at(img)
        # JPEG : décodage directement à taille réduite (bien plus rapide et léger).
        img.draft("RGB", (c["LARGE_PX"], c["LARGE_PX"]))
        img = ImageOps.exif_transpose(img)  # appliquer la rotation avant d'oublier l'EXIF
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        out = {}
        for size, px in (("large", c["LARGE_PX"]), ("thumb", c["THUMB_PX"])):
            im = img.copy()
            im.thumbnail((px, px), Image.LANCZOS)
            dest = file_path(photo_id, size)
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".tmp")
            # Sans exif= ni icc : aucune métadonnée n'est recopiée.
            im.save(tmp, "WEBP", quality=c["QUALITY"], method=4)
            tmp.replace(dest)
            if size == "large":
                out = {"width": im.width, "height": im.height}
    out["taken_at"] = when
    return out


def remove(photo_id: int):
    for size in SIZES:
        file_path(photo_id, size).unlink(missing_ok=True)
