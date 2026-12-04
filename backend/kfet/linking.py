"""Trouver la fiche Kfet d'un PG connecté. Stratégies configurables (KFET_MATCH)."""
import logging

from django.conf import settings

from . import db
from .models import KfetLink

log = logging.getLogger(__name__)


def _unique(rows):
    return rows[0]["id"] if len(rows) == 1 else None


def _by_email(user, profile):
    if not user.email:
        return None
    return _unique(db.fetch("SELECT id FROM users WHERE deleted = 0 AND LOWER(email) = LOWER(%s)", [user.email]))


def _by_name(user, profile):
    proms = profile.effective_proms if profile else ""
    if not (user.first_name and user.last_name and proms):
        return None
    return _unique(db.fetch(
        "SELECT id FROM users WHERE deleted = 0 AND LOWER(nom) = LOWER(%s) AND LOWER(prenom) = LOWER(%s) AND proms = %s",
        [user.last_name.strip(), user.first_name.strip(), proms],
    ))


STRATEGIES = {KfetLink.EMAIL: _by_email, KfetLink.NAME: _by_name}


def kfet_id_for(user) -> int | None:
    """id GestionKIN du PG, ou None. Un lien manuel prime ; sinon on cherche et on retient."""
    link = KfetLink.objects.filter(user=user).first()
    if link and (link.kfet_user_id or link.method == KfetLink.MANUAL):
        return link.kfet_user_id
    profile = getattr(user, "profile", None)
    for name in settings.KFET["MATCH"]:
        strategy = STRATEGIES.get(name.strip())
        found = strategy(user, profile) if strategy else None
        if found:
            KfetLink.objects.update_or_create(user=user, defaults={"kfet_user_id": found, "method": name.strip()})
            return found
    return None
