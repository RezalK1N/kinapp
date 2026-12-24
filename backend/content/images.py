"""Photos des informations : validation et compression côté serveur.

Le publieur envoie ses photos (8 Mo max chacune, 10 max par info, voir KINAPP_INFOS).
Le serveur vérifie que c'est bien une image (Pillow, pas l'extension ni le type annoncé),
redresse selon l'orientation EXIF, réduit le côté le plus long à IMAGE_PX, réencode en
WebP sans aucune métadonnée (EXIF, GPS, profil) et n'enregistre que cette version.
L'original n'est jamais écrit dans les media : Django le garde en mémoire ou dans un
fichier temporaire supprimé à la fin de la requête. Même principe que les miniatures
de l'onglet Photos (`photos/images.py`)."""
import io
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError

# MPO = JPEG multi-vues de certains téléphones. HEIC : iOS le convertit en JPEG à l'envoi.
ACCEPTED = {"JPEG", "MPO", "PNG", "WEBP", "GIF"}
MAX_PIXELS = 60_000_000  # au-delà : refus (fichier piégé « bombe de décompression »)


DEFAULTS = {"IMAGES_MAX": 10, "IMAGE_MAX_MB": 8, "IMAGE_PX": 2048, "IMAGE_QUALITY": 80}


def conf(key):
    return settings.KINAPP_INFOS.get(key, DEFAULTS[key])


def check_size(f):
    limit = conf("IMAGE_MAX_MB")
    if f.size > limit * 1024 * 1024:
        raise ValidationError(f"« {getattr(f, 'name', 'photo')} » est trop lourde ({limit} Mo max par photo).")


def compress(f, square: int | None = None) -> tuple[bytes, int, int]:
    """Renvoie (WebP, largeur, hauteur) depuis un fichier ouvert. Lève ValidationError
    si ce n'est pas une image acceptée. `square` : recadrée au centre en carré de ce côté."""
    px = conf("IMAGE_PX")
    name = getattr(f, "name", "photo")
    try:
        f.seek(0)
        with Image.open(f) as img:
            if img.format not in ACCEPTED:
                raise ValidationError(f"« {name} » : format non accepté (JPEG, PNG, WebP ou GIF).")
            if img.width * img.height > MAX_PIXELS:
                raise ValidationError(f"« {name} » : image trop grande.")
            img.draft("RGB", (px, px))  # JPEG : décodage directement à taille réduite
            img = ImageOps.exif_transpose(img)  # appliquer la rotation avant d'oublier l'EXIF
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA" if "transparency" in img.info or img.mode in ("LA", "PA") else "RGB")
            if square:
                side = min(square, *img.size)
                img = ImageOps.fit(img, (side, side), Image.LANCZOS)
            else:
                img.thumbnail((px, px), Image.LANCZOS)
            out = io.BytesIO()
            # Sans exif= ni icc_profile= : aucune métadonnée n'est recopiée.
            img.save(out, "WEBP", quality=conf("IMAGE_QUALITY"), method=4)
            return out.getvalue(), img.width, img.height
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError(f"« {name} » n'est pas une image lisible.")


def new_basename() -> str:
    """Nom aléatoire : les media sont servis sans contrôle, l'adresse ne doit pas se deviner.
    Le dossier news/AAAA/MM/ est ajouté par le champ (upload_to)."""
    return f"{uuid.uuid4().hex}.webp"


def new_name() -> str:
    """Chemin complet dans les media (pour un enregistrement direct, sans le champ)."""
    return timezone.now().strftime("news/%Y/%m/") + new_basename()
