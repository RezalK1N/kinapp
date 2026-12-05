"""Onglet C'vis : la carte des produits du C'vis, lue dans GestionKIN (lecture seule).

Produits = `produits` dont la catégorie appartient à l'entité C'vis. Le compte
`kinapp_ro` ne lit que certaines colonnes : prix, statut supprimé et stock (`dispos`) sont
optionnels. On teste au démarrage (puis toutes les 10 min) quelles colonnes sont
lisibles, et l'API dit au front ce qui manque, sans jamais contourner un droit.
"""
import time
from datetime import datetime, timezone

from django.conf import settings
from django.core.cache import cache
from rest_framework.response import Response

from . import db, stats
from .views import kfet_view

# Colonnes optionnelles de `produits` : clé API -> colonne GestionKIN.
# `dispos` = stock disponible, -1 = stock non suivi (décrémenté à chaque conso par le site).
OPTIONAL = {"price": "prix", "deleted": "deleted", "stock": "dispos"}

CACHE_KEY = "cvis:products"
CACHE_TTL = 300
COLS_TTL = 600


def readable_columns() -> set[str]:
    """Clés de OPTIONAL dont la colonne est lisible avec le compte actuel."""
    cols = cache.get("cvis:columns")
    if cols is None:
        cols = set()
        for key, col in OPTIONAL.items():
            try:
                db.fetch(f"SELECT {col} FROM produits LIMIT 0")
            except db.KfetUnavailable:
                raise
            except Exception:  # droit refusé (1143) ou colonne absente : on s'en passe
                continue
            cols.add(key)
        cache.set("cvis:columns", cols, COLS_TTL)
    return cols


def load_products() -> dict:
    cols = readable_columns()
    extra = "".join(f", p.{OPTIONAL[k]} AS {k}" for k in sorted(cols))
    rows = db.fetch(
        "SELECT p.id, p.name, c.id AS cat_id, c.name AS category" + extra +
        " FROM produits p JOIN categories c ON c.id = p.categorie_id"
        " WHERE c.entity_id = %s ORDER BY c.name, p.name",
        [settings.KFET["CVIS_ENTITY_ID"]],
    )
    now = int(time.time())
    sales = {
        r["produits_id"]: r for r in db.fetch(
            "SELECT x.produits_id, MAX(x.date) AS last_sale,"
            " SUM(CASE WHEN x.date >= %s THEN x.quantite ELSE 0 END) AS sold_30d"
            " FROM consos x JOIN produits p ON p.id = x.produits_id JOIN categories c ON c.id = p.categorie_id"
            " WHERE c.entity_id = %s AND x.date <= %s GROUP BY x.produits_id",
            [now - 30 * 86400, settings.KFET["CVIS_ENTITY_ID"], now],
        )
    }
    active_since = now - settings.KFET["CVIS_ACTIVE_DAYS"] * 86400
    products = []
    for r in rows:
        s = sales.get(r["id"], {})
        last = int(s["last_sale"]) if s.get("last_sale") else None
        if "deleted" in cols:
            active = not r["deleted"]
        else:
            active = last is not None and last >= active_since
        products.append({
            "id": r["id"],
            "name": (r["name"] or "").strip(),
            "category": (r["category"] or "").strip(),
            "price": stats.money(r["price"]) if "price" in cols and r["price"] is not None else None,
            "stock": int(r["stock"]) if "stock" in cols and r["stock"] is not None and r["stock"] >= 0 else None,
            "active": active,
            "sold_30d": int(s.get("sold_30d") or 0),
            "last_sale": datetime.fromtimestamp(last, tz=timezone.utc).isoformat() if last else None,
        })
    return {
        "products": products,
        "has_price": "price" in cols,
        "has_stock": "stock" in cols,
        "active_rule": "deleted" if "deleted" in cols else "sales",
        "active_days": settings.KFET["CVIS_ACTIVE_DAYS"],
    }


@kfet_view()
def products(request):
    data = cache.get(CACHE_KEY)
    if data is None:
        data = load_products()
        cache.set(CACHE_KEY, data, CACHE_TTL)
    # ~1200 produits historiques : on ne les envoie que sur demande (?all=1).
    if request.query_params.get("all") != "1":
        data = {**data, "products": [p for p in data["products"] if p["active"]]}
    return Response(data)
