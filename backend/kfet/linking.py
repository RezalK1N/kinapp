"""Lien compte Kinapp (niki) -> fiche Kfet (GestionKIN users.id).

Pas d'identifiant commun. Ordre (KFET_MATCH) mesuré sur les vraies données :
1. "phone" : téléphone niki = users.blairal, normalisés -> ~589 PGs, 0 désaccord avec
   le nom ; seulement si le numéro est unique côté Kfet. Le blairal n'est jamais affiché.
2. "name"  : prénom + nom normalisés (sans accents, minuscules) -> ~549 PGs ;
3. "email" : même email -> ~106 PGs.
Une correspondance ambiguë (homonymes, numéro en double) n'est jamais retenue.
Une fiche Kfet peut être reliée à plusieurs comptes niki (cas réels). Sinon, le PG choisit sa
fiche dans l'appli et un admin ou un ZiKfet valide (status "pending").
"""
import logging
import unicodedata

from django.conf import settings
from django.core.cache import cache

from . import db
from .models import KfetLink

log = logging.getLogger(__name__)

USERS_CACHE_KEY = "kinapp:kfet:users"


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.lower().replace("-", " ").replace("'", " ").split())


def norm_phone(s: str) -> str:
    """Chiffres seulement ; 0033… / 33… (11 chiffres) -> 0… ; 9 chiffres en 6/7 -> 0….
    Valide = 10 chiffres commençant par 0, sinon ""."""
    d = "".join(c for c in str(s or "") if c.isdigit())
    if d.startswith("0033"):
        d = "0" + d[4:]
    elif d.startswith("33") and len(d) == 11:
        d = "0" + d[2:]
    elif len(d) == 9 and d[0] in "67":
        d = "0" + d
    return d if len(d) == 10 and d.startswith("0") else ""


def name_key(first: str, last: str) -> str:
    f, l = norm(first), norm(last)
    return f"{f}|{l}" if f and l else ""


def kfet_users() -> list[dict]:
    """Fiches Kfet non supprimées (quelques milliers), en cache quelques minutes."""
    rows = cache.get(USERS_CACHE_KEY)
    if rows is None:
        rows = db.fetch("SELECT id, bucque, fams, proms, nom, prenom, email, blairal FROM users WHERE deleted = 0")
        for r in rows:
            for k in ("bucque", "fams", "proms"):
                r[k] = str(r[k] or "").strip()
        cache.set(USERS_CACHE_KEY, rows, settings.KINAPP_DIRECTORY_TTL)
    return rows


class Matcher:
    """Index nom/email des fiches Kfet, pour rapprocher un ou mille comptes niki."""

    def __init__(self, rows=None):
        self.by_id = {}
        self.by_name, self.by_email, self.by_phone = {}, {}, {}
        for r in rows if rows is not None else kfet_users():
            self.by_id[r["id"]] = r
            phone = norm_phone(r.get("blairal"))
            if phone:
                self.by_phone.setdefault(phone, []).append(r["id"])
            key = name_key(r["prenom"], r["nom"])
            if key:
                self.by_name.setdefault(key, []).append(r["id"])
            if r["email"]:
                self.by_email.setdefault(r["email"].strip().lower(), []).append(r["id"])

    def match(self, first, last, email, phone="") -> tuple[int | None, str]:
        for method in settings.KFET["MATCH"]:
            method = method.strip()
            if method == KfetLink.PHONE:
                p = norm_phone(phone)
                ids = self.by_phone.get(p, []) if p else []
            elif method == KfetLink.NAME:
                ids = self.by_name.get(name_key(first, last), [])
            elif method == KfetLink.EMAIL:
                ids = self.by_email.get((email or "").strip().lower(), []) if email else []
            else:
                continue
            if len(ids) == 1:
                return ids[0], method
        return None, ""


def kfet_id_for(user) -> int | None:
    """id GestionKIN du PG, ou None. Un lien validé prime ; une demande en attente ne
    compte pas ; sinon on cherche et on retient le résultat."""
    link = KfetLink.objects.filter(user=user).first()
    if link and link.status == KfetLink.LINKED and link.kfet_user_id:
        return link.kfet_user_id
    if link and link.status == KfetLink.PENDING:
        return None
    from accounts.models import Profile

    profile = Profile.objects.filter(user=user).first()
    found, method = Matcher().match(user.first_name, user.last_name, user.email, profile.niki_phone if profile else "")
    if found:
        KfetLink.objects.update_or_create(
            user=user, defaults={"kfet_user_id": found, "method": method, "status": KfetLink.LINKED}
        )
        return found
    return None


def refresh_profile(user) -> None:
    """Recopie bucque / fam's / prom's de la fiche Kfet dans le profil Kinapp."""
    from accounts.models import Profile

    kid = kfet_id_for(user)
    fiche = Matcher().by_id.get(kid) if kid else None
    if not fiche:
        return
    Profile.objects.filter(user=user).update(
        kfet_bucque=fiche["bucque"][:100], kfet_fams=fiche["fams"][:20], kfet_proms=fiche["proms"][:20]
    )
