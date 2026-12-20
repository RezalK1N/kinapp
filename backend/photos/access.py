"""Qui voit quoi dans l'onglet Photos, et qui le gère.

- Gérer (page Photos → Gérer) : membres d'un groupe LDAP de PHOTOS["MANAGER_GROUPS"]
  (phot_ss par défaut), lus en direct comme les audiences des infos, plus les admins
  Kinapp et le rôle rezal. Les gestionnaires voient tous les albums, publiés ou non.
- Voir un album : publié, présent sur le NAS, et soit ouvert à tous (aucune prom's
  cochée), soit cochée pour la prom's du PG (`Profile.effective_proms`, lue comme
  l'annuaire : « Bo225 » et « 225/226 » comptent). Prom's vide ou illisible = seulement
  les albums ouverts à tous.
"""
import re

from django.conf import settings

PROMS_RE = re.compile(r"^\d{3}$")


def can_manage(user) -> bool:
    if not user or not user.is_authenticated:
        return False
    from accounts import roles as R
    from content.audiences import user_groups

    if user.is_superuser or R.has_any_role(user, {R.ADMIN, R.REZAL}):
        return True
    wanted = set(settings.PHOTOS["MANAGER_GROUPS"])
    return bool(wanted and user_groups(user) & wanted)


def viewer(user) -> dict:
    """Ce qu'il faut savoir du PG pour filtrer (calculé une fois par requête)."""
    from content.audiences import user_proms

    manager = can_manage(user)
    return {"manager": manager, "proms": set() if manager else user_proms(user)}


def album_visible(album, who: dict) -> bool:
    if who["manager"]:
        return True
    if not album.visible or album.missing:
        return False
    allowed = album.proms_set()
    return not allowed or bool(allowed & who["proms"])


def clean_proms(value) -> str:
    """Liste de prom's (liste ou texte « 224, 225 ») -> « 225,224 ». ValueError si illisible."""
    if isinstance(value, str):
        value = re.split(r"[,\s;/]+", value)
    out = set()
    for v in value or []:
        v = str(v).strip()
        if not v:
            continue
        if not PROMS_RE.match(v):
            raise ValueError(f"Prom's illisible : {v[:20]}")
        out.add(v)
    return ",".join(sorted(out, reverse=True))
