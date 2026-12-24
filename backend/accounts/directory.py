"""Annuaire des PGs : bucque, fam's, prom's, nom, chambre, blairal.

La liste vient de niki (fiche appuser_utilisateur), en lecture seule, et reste en
cache quelques minutes : ~300 lignes, le front filtre tout seul, donc la recherche est
instantanée. En mode mock, on renvoie des PGs fictifs.
"""
import logging
import re

from django.conf import settings
from django.core.cache import cache
from django.db import connections

CACHE_KEY = "kinapp:annuaire"
log = logging.getLogger(__name__)

FIELDS = ["username", "bucque", "fams", "proms", "first_name", "last_name", "chambre", "phone", "email"]


def _with_name(e: dict) -> dict:
    """Nom affiché : bucque (saisie dans Kinapp ou niki), sinon prénom nom."""
    e["name"] = e["bucque"] or f"{e['first_name']} {e['last_name']}".strip() or e["username"]
    return e


def _mock_entries():
    from .providers.mock import MOCK_USERS

    rows = [
        dict(username=u.username, bucque=u.bucque, fams=u.fams, proms=u.proms, first_name=u.first_name,
             last_name=u.last_name, chambre=f"{i + 1}{i:02d}", phone=f"06 00 00 00 {i:02d}", email=u.email)
        for i, u in enumerate(MOCK_USERS.values()) if u.registered is not False
    ]
    rows += [
        dict(username="lmoreau", bucque="Pich'", fams="146", proms="225", first_name="Léa", last_name="Moreau",
             chambre="246", phone="06 00 00 00 46", email=""),
        dict(username="tgarcia", bucque="Tchoin", fams="7", proms="224", first_name="Tom", last_name="Garcia",
             chambre="177", phone="", email=""),
        dict(username="nbucque", bucque="", fams="", proms="226", first_name="Nina", last_name="Roux",
             chambre="077", phone="06 00 00 00 77", email=""),
    ]
    return rows


def _niki_entries():
    c = settings.NIKI
    if "niki" not in connections.databases or not c["DB_PROFILE_TABLE"]:
        return []
    conn = connections["niki"]
    q = conn.ops.quote_name

    def col(alias, name):
        return f"{alias}.{q(name)}" if name else "NULL"

    cols = [
        col("u", c["DB_COL_USERNAME"]), col("p", c["DB_COL_BUCQUE"]), col("p", c["DB_COL_FAMS"]),
        col("p", c["DB_COL_PROMS"]), col("u", c["DB_COL_FIRST_NAME"]), col("u", c["DB_COL_LAST_NAME"]),
        col("p", c["DB_COL_CHAMBRE"]), col("p", c["DB_COL_PHONE"]), col("u", c["DB_COL_EMAIL"]),
    ]
    from .gadz import registered_where

    conds, params = [], []
    if c["DB_COL_ACTIVE"]:
        conds.append(f"u.{q(c['DB_COL_ACTIVE'])} = %s")
        params.append(True)
    # Seulement les comptes cochés « is gadz » ou « is conscrit » dans niki.
    flag_sql, flag_params = registered_where("niki", "p")
    if flag_sql:
        conds.append(flag_sql)
        params += flag_params
    where = " WHERE " + " AND ".join(conds) if conds else ""
    sql = (
        f"SELECT {', '.join(cols)} FROM {q(c['DB_TABLE'])} u"
        f" JOIN {q(c['DB_PROFILE_TABLE'])} p ON p.{q(c['DB_PROFILE_FK'])} = u.{q(c['DB_COL_ID'])}{where}"
    )
    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return [{k: str(v or "").strip() for k, v in zip(FIELDS, row)} for row in rows]


def _merge_kfet(data):
    """Bucque / fam's / prom's de la fiche Kfet, plus fiables que niki (prom's vides ou
    au format « .25 » dans niki). Liens validés d'abord, sinon rapprochement par nom."""
    from kfet import db as kfet_db

    if not kfet_db.enabled():
        return
    try:
        from kfet.linking import Matcher
        from kfet.models import KfetLink

        m = Matcher()
        links = dict(KfetLink.objects.filter(status=KfetLink.LINKED).values_list("user__username", "kfet_user_id"))
        for e in data:
            kid = links.get(e["username"]) or m.match(e["first_name"], e["last_name"], e.get("email"), e.get("phone"))[0]
            fiche = m.by_id.get(kid) if kid else None
            if fiche:
                for k in ("bucque", "fams", "proms"):
                    if fiche[k]:
                        e[k] = fiche[k]
    except kfet_db.KfetUnavailable:
        log.warning("Kfet injoignable : annuaire sans les infos Kfet")


_NUM = re.compile(r"\d+")


def proms_numbers(proms: str) -> list[int]:
    """Prom's lues dans un texte libre : « 225 », « Bo225 », « 225/226 », « .24 »,
    « 2024 ». Rien de reconnu = liste vide (prom's vide ou inconnue)."""
    out = []
    for m in _NUM.finditer(proms or ""):
        n = int(m.group())
        if len(m.group()) == 2:  # « .24 » = entrée 2024 = 224
            n += 200
        elif 1900 <= n <= 2100:  # année d'entrée
            n -= 1800
        if 100 <= n <= 299:
            out.append(n)
    return out


def is_archi(proms: str) -> bool:
    """Archi = une des prom's lues est ≤ KINAPP_DIRECTORY_ARCHI_MAX_PROMS (223).
    Prom's vide ou illisible : gardé dans l'annuaire."""
    limit = settings.KINAPP_DIRECTORY_ARCHI_MAX_PROMS
    return bool(limit) and any(n <= limit for n in proms_numbers(proms))


def entries():
    return [e for e in _entries() if not is_archi(e["proms"])]


def _entries():
    data = cache.get(CACHE_KEY)
    if data is None:
        data = _mock_entries() if settings.KINAPP_AUTH_MODE == "mock" else _niki_entries()
        _merge_kfet(data)
        for e in data:
            e.pop("email", None)  # sert au rapprochement, jamais affiché
        data = [_with_name(e) for e in data]
        data.sort(key=lambda e: e["name"].casefold())
        cache.set(CACHE_KEY, data, settings.KINAPP_DIRECTORY_TTL)
    # Réglages saisis dans Kinapp, appliqués à chaque appel (pas mis en cache) pour
    # qu'un changement soit visible tout de suite. Ils priment sur niki.
    from django.db.models import Q

    from .models import Profile

    overrides = {
        p["user__username"]: p
        for p in Profile.objects.filter(
            Q(hide_phone=True) | ~Q(custom_bucque="") | ~Q(kgibs="") | ~Q(custom_fams="") | ~Q(custom_proms="")
            | ~Q(custom_first_name="") | ~Q(custom_last_name="")
        ).values("user__username", "hide_phone", "custom_bucque", "kgibs", "custom_fams", "custom_proms",
                 "custom_first_name", "custom_last_name")
    }
    if not overrides:
        return data
    out = []
    for e in data:
        o = overrides.get(e["username"])
        if o:
            e = dict(e)
            if o["hide_phone"]:
                e["phone"] = ""
            if o["custom_bucque"]:
                e["bucque"] = o["custom_bucque"]
            if o["kgibs"]:
                e["chambre"] = o["kgibs"]
            if o["custom_fams"]:
                e["fams"] = o["custom_fams"]
            if o["custom_proms"]:
                e["proms"] = o["custom_proms"]
            if o["custom_first_name"]:
                e["first_name"] = o["custom_first_name"]
            if o["custom_last_name"]:
                e["last_name"] = o["custom_last_name"]
            _with_name(e)
        out.append(e)
    if any(o["custom_bucque"] or o["custom_first_name"] or o["custom_last_name"] for o in overrides.values()):
        out.sort(key=lambda e: e["name"].casefold())
    return out
