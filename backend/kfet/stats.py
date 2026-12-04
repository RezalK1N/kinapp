"""Calculs Kfet.

Conventions de GestionKIN : dans `consos`, montant > 0 = conso (débit), montant < 0 =
rechargement (ex. produit HelloAsso). Dans `consos_lydia`, tous les montants sont
négatifs (rechargements). Côté appli, on affiche du point de vue du PG : une conso en
négatif, un rechargement en positif. Quelques lignes sont datées dans le futur
(2033…) : on ne garde que date <= maintenant.
 Les stats générales ne sont jamais calculées à chaque requête :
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
    now = int(time.time())
    since = now - days * 86400
    rows = db.fetch(
        "SELECT produits_id, montant, quantite, date FROM consos"
        " WHERE date >= %s AND date <= %s AND montant > 0 AND produits_id IS NOT NULL",
        [since, now],
    )
    per_day = defaultdict(Decimal)
    per_product = Counter()
    per_product_amount = defaultdict(Decimal)
    per_hour = Counter()
    total = Decimal(0)
    for r in rows:
        amount = Decimal(str(r["montant"] or 0))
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
    now = int(time.time())
    since = now - 365 * 86400
    rows = db.fetch(
        "SELECT produits_id, montant, quantite, date FROM consos"
        " WHERE users_id = %s AND date >= %s AND date <= %s AND montant > 0",
        [kfet_id, since, now],
    )
    per_month = defaultdict(Decimal)
    per_product = Counter()
    per_product_amount = defaultdict(Decimal)
    total = Decimal(0)
    for r in rows:
        if not r["produits_id"]:
            continue
        amount = Decimal(str(r["montant"] or 0))
        total += amount
        per_month[_local_day(r["date"])[:7]] += amount
        per_product[r["produits_id"]] += int(r["quantite"] or 1)
        per_product_amount[r["produits_id"]] += amount
    products = _products(per_product)
    per_entity, per_category = defaultdict(Decimal), defaultdict(Decimal)
    for pid, amount in per_product_amount.items():
        p = products.get(pid) or {}
        per_entity[p.get("entity") or "?"] += amount
        per_category[p.get("categorie") or "?"] += amount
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
        # Pour les camemberts : où on consomme, quoi, quelles catégories (en euros, sur 12 mois).
        "pie_entities": _pie(per_entity),
        "pie_products": _pie({(products.get(pid) or {}).get("name") or f"#{pid}": v
                              for pid, v in per_product_amount.items()}),
        "pie_categories": _pie(per_category),
    }


def _pie(amounts: dict, top: int = 6) -> list[dict]:
    """Parts triées ; au-delà de `top`, le reste est regroupé dans « Autres »."""
    items = sorted(amounts.items(), key=lambda kv: -kv[1])
    head, tail = items[:top], items[top:]
    out = [{"label": k, "amount": money(v)} for k, v in head]
    if tail:
        out.append({"label": "Autres", "amount": money(sum(v for _, v in tail))})
    return out


def _names(ids) -> dict:
    ids = sorted({i for i in ids if i})
    if not ids:
        return {}
    marks = ", ".join(["%s"] * len(ids))
    rows = db.fetch(f"SELECT id, bucque, nom, prenom FROM users WHERE id IN ({marks})", ids)
    return {r["id"]: (r["bucque"] or f"{r['prenom'] or ''} {r['nom'] or ''}".strip()) for r in rows}


def history(kfet_id: int, before: int | None, limit: int = 46) -> list[dict]:
    """Ce que le PG a payé (users_id, sur l'index) et ses rechargements Lydia, du plus
    récent au plus ancien. Si le consommateur n'est pas le payeur (biffute, tournée),
    on indique pour qui. Montants du point de vue du PG : conso < 0, recharge > 0."""
    now = int(time.time())
    before = min(before or now + 1, now + 1)
    consos = db.fetch(
        "SELECT id, consomateur_id, produits_id, montant, quantite, date FROM consos"
        " WHERE users_id = %s AND date < %s ORDER BY date DESC LIMIT %s",
        [kfet_id, before, limit],
    )
    lydia = db.fetch(
        "SELECT id, montant, date FROM consos_lydia WHERE users_id = %s AND date < %s ORDER BY date DESC LIMIT %s",
        [kfet_id, before, limit],
    )
    products = _products(r["produits_id"] for r in consos)
    others = _names(r["consomateur_id"] for r in consos if r["consomateur_id"] and r["consomateur_id"] != kfet_id)
    items = []
    for r in consos:
        montant = Decimal(str(r["montant"] or 0))
        product = products.get(r["produits_id"]) or {}
        if montant < 0:
            kind, label = "recharge", product.get("name") or "Rechargement"
        else:
            kind, label = ("conso", product.get("name") or f"#{r['produits_id']}") if r["produits_id"] else ("operation", "Opération")
        other = r["consomateur_id"] if r["consomateur_id"] and r["consomateur_id"] != kfet_id else None
        items.append({
            "kind": kind, "id": f"c{r['id']}", "date": int(r["date"]), "label": label,
            "entity": product.get("entity") or "", "quantity": int(r["quantite"] or 1),
            "amount": money(-montant), "for": others.get(other, "un autre PG") if other else "",
        })
    items += [
        {"kind": "recharge", "id": f"l{r['id']}", "date": int(r["date"]), "label": "Rechargement Lydia",
         "entity": "", "quantity": 1, "amount": money(-Decimal(str(r["montant"] or 0))), "for": ""}
        for r in lydia
    ]
    items.sort(key=lambda i: -i["date"])
    return items[:limit]
