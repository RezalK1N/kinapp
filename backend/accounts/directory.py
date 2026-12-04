"""Annuaire des PGs : bucque, fam's, prom's, nom, chambre, blairal.

La liste vient de niki (fiche appuser_utilisateur), en lecture seule, et reste en
cache quelques minutes : ~300 lignes, le front filtre tout seul, donc la recherche est
instantanée. En mode mock, on renvoie des PGs fictifs.
"""
from django.conf import settings
from django.core.cache import cache
from django.db import connections

CACHE_KEY = "kinapp:annuaire"

FIELDS = ["username", "bucque", "fams", "proms", "first_name", "last_name", "chambre", "phone"]


def _with_name(e: dict) -> dict:
    """Nom affiché : bucque (saisie dans Kinapp ou niki), sinon prénom nom."""
    e["name"] = e["bucque"] or f"{e['first_name']} {e['last_name']}".strip() or e["username"]
    return e


def _mock_entries():
    from .providers.mock import MOCK_USERS

    rows = [
        dict(username=u.username, bucque=u.bucque, fams=u.fams, proms=u.proms, first_name=u.first_name,
             last_name=u.last_name, chambre=f"{i + 1}{i:02d}", phone=f"06 00 00 00 {i:02d}")
        for i, u in enumerate(MOCK_USERS.values())
    ]
    rows += [
        dict(username="lmoreau", bucque="Pich'", fams="146", proms="225", first_name="Léa", last_name="Moreau",
             chambre="246", phone="06 00 00 00 46"),
        dict(username="tgarcia", bucque="Tchoin", fams="7", proms="224", first_name="Tom", last_name="Garcia",
             chambre="177", phone=""),
        dict(username="nbucque", bucque="", fams="", proms="226", first_name="Nina", last_name="Roux",
             chambre="077", phone="06 00 00 00 77"),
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
        col("p", c["DB_COL_CHAMBRE"]), col("p", c["DB_COL_PHONE"]),
    ]
    where = f" WHERE u.{q(c['DB_COL_ACTIVE'])} = %s" if c["DB_COL_ACTIVE"] else ""
    sql = (
        f"SELECT {', '.join(cols)} FROM {q(c['DB_TABLE'])} u"
        f" JOIN {q(c['DB_PROFILE_TABLE'])} p ON p.{q(c['DB_PROFILE_FK'])} = u.{q(c['DB_COL_ID'])}{where}"
    )
    with conn.cursor() as cur:
        cur.execute(sql, [True] if where else [])
        rows = cur.fetchall()
    return [{k: str(v or "").strip() for k, v in zip(FIELDS, row)} for row in rows]


def entries():
    data = cache.get(CACHE_KEY)
    if data is None:
        data = _mock_entries() if settings.KINAPP_AUTH_MODE == "mock" else _niki_entries()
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
        ).values("user__username", "hide_phone", "custom_bucque", "kgibs", "custom_fams", "custom_proms")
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
            _with_name(e)
        out.append(e)
    if any(o["custom_bucque"] for o in overrides.values()):
        out.sort(key=lambda e: e["name"].casefold())
    return out
