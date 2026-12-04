"""Calculs Kfet. Les stats générales ne sont jamais calculées à chaque requête :
elles sont stockées dans StatsSnapshot et recalculées au plus une fois par
KFET_STATS_TTL (ou par la commande `manage.py kfet_stats`, à mettre en cron)."""
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import db
from .models import StatsSnapshot

GENERAL_KEY = "general"


def money(v) -> str:
    return f"{Decimal(str(v or 0)).quantize(Decimal('0.01'))}"


def _local_day(ts: int) -> str:
    return timezone.localtime(datetime.fromtimestamp(int(ts), tz=timezone.get_current_timezone())).date().isoformat()


def _products(ids) -> dict:
    ids = sorted({i for i in ids if i})
    if not ids:
        return {}
    marks = ", ".join(["%s"] * len(ids))
    rows = db.fetch(
        f"SELECT p.id, p.name, c.name AS categorie, e.name AS entity FROM produits p"
        f" LEFT JOIN categories c ON c.id = p.categorie_id LEFT JOIN entities e ON e.id = c.entity_id"
        f" WHERE p.id IN ({marks})",
        ids,
    )
    return {r["id"]: r for r in rows}


def compute_general() -> dict:
    days = settings.KFET["STATS_DAYS"]
    since = int(time.time()) - days * 86400
    rows = db.fetch(
        "SELECT produits_id, montant, quantite, date FROM consos WHERE date >= %s AND produits_id IS NOT NULL", [since]
    )
    per_day = defaultdict(Decimal)
    per_product = Counter()
    per_product_amount = defaultdict(Decimal)
    per_hour = Counter()
    total = Decimal(0)
    for r in rows:
        amount = abs(Decimal(str(r["montant"] or 0)))
        total += amount
        per_day[_local_day(r["date"])] += amount
        per_product[r["produits_id"]] += int(r["quantite"] or 1)
        per_product_amount[r["produits_id"]] += amount
        per_hour[timezone.localtime(datetime.fromtimestamp(int(r["date"]), tz=timezone.get_current_timezone())).hour] += 1
    products = _products(per_product)
    per_entity = defaultdict(Decimal)
    for pid, amount in per_product_amount.items():
        per_entity[(products.get(pid) or {}).get("entity") or "?"] += amount
    today = timezone.localdate()
    return {
        "days": days,
        "total": money(total),
        "count": len(rows),
        "per_day": [{"day": (today - timedelta(days=i)).isoformat(),
                     "amount": money(per_day.get((today - timedelta(days=i)).isoformat(), 0))}
                    for i in range(days - 1, -1, -1)],
        "top_products": [
            {"name": (products.get(pid) or {}).get("name") or f"#{pid}",
             "entity": (products.get(pid) or {}).get("entity") or "", "quantity": q}
            for pid, q in per_product.most_common(10)
        ],
        "per_entity": [{"entity": k, "amount": money(v)} for k, v in sorted(per_entity.items(), key=lambda kv: -kv[1])],
        "per_hour": [{"hour": h, "count": per_hour.get(h, 0)} for h in range(24)],
    }


def general(force=False) -> dict:
    snap = StatsSnapshot.objects.filter(key=GENERAL_KEY).first()
    fresh = snap and (timezone.now() - snap.computed_at).total_seconds() < settings.KFET["STATS_TTL"]
    if fresh and not force:
        return dict(snap.data, computed_at=snap.computed_at.isoformat())
    with transaction.atomic():
        # Un seul worker recalcule ; les autres servent l'ancienne version en attendant.
        locked = StatsSnapshot.objects.select_for_update(skip_locked=True).filter(key=GENERAL_KEY).first()
        if snap and locked is None and not force:
            return dict(snap.data, computed_at=snap.computed_at.isoformat())
        data = compute_general()
        now = timezone.now()
        StatsSnapshot.objects.update_or_create(key=GENERAL_KEY, defaults={"data": data, "computed_at": now})
    return dict(data, computed_at=now.isoformat())


def personal(kfet_id: int) -> dict:
    """Stats d'un PG : sur l'index (users_id, date), donc rapide même sur 1,8M lignes."""
    since = int(time.time()) - 365 * 86400
    rows = db.fetch(
        "SELECT produits_id, montant, quantite, date FROM consos WHERE users_id = %s AND date >= %s", [kfet_id, since]
    )
    per_month = defaultdict(Decimal)
    per_product = Counter()
    total = Decimal(0)
    for r in rows:
        if not r["produits_id"]:
            continue
        amount = abs(Decimal(str(r["montant"] or 0)))
        total += amount
        per_month[_local_day(r["date"])[:7]] += amount
        per_product[r["produits_id"]] += int(r["quantite"] or 1)
    products = _products(per_product)
    today = timezone.localdate()
    months = []
    y, m = today.year, today.month
    for _ in range(12):
        key = f"{y:04d}-{m:02d}"
        months.append({"month": key, "amount": money(per_month.get(key, 0))})
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return {
        "total_year": money(total),
        "count_year": sum(per_product.values()),
        "per_month": months[::-1],
        "top_products": [{"name": (products.get(pid) or {}).get("name") or f"#{pid}", "quantity": q}
                         for pid, q in per_product.most_common(5)],
    }


def history(kfet_id: int, before: int | None, limit: int = 46) -> list[dict]:
    """Consos (débits) et rechargements Lydia, du plus récent au plus ancien."""
    before = before or 2**31
    consos = db.fetch(
        "SELECT id, produits_id, montant, quantite, date FROM consos WHERE users_id = %s AND date < %s"
        " ORDER BY date DESC LIMIT %s",
        [kfet_id, before, limit],
    )
    lydia = db.fetch(
        "SELECT id, montant, date FROM consos_lydia WHERE users_id = %s AND date < %s ORDER BY date DESC LIMIT %s",
        [kfet_id, before, limit],
    )
    products = _products(r["produits_id"] for r in consos)
    items = [
        {
            "kind": "conso" if r["produits_id"] else "operation",
            "id": f"c{r['id']}",
            "date": int(r["date"]),
            "label": (products.get(r["produits_id"]) or {}).get("name") or ("Opération" if not r["produits_id"] else f"#{r['produits_id']}"),
            "entity": (products.get(r["produits_id"]) or {}).get("entity") or "",
            "quantity": int(r["quantite"] or 1),
            "amount": money(r["montant"]),
        }
        for r in consos
    ] + [
        {"kind": "lydia", "id": f"l{r['id']}", "date": int(r["date"]), "label": "Rechargement Lydia",
         "entity": "", "quantity": 1, "amount": money(r["montant"])}
        for r in lydia
    ]
    items.sort(key=lambda i: -i["date"])
    return items[:limit]
