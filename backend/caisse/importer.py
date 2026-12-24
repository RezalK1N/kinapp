"""Copie de l'ancienne Kfet (GestionKIN) dans la base du nouveau site. Lecture seule là-bas.

Copie : points de vente, catégories, produits à la carte (prix, stock), fiches PG non
supprimées avec leur solde, repris par un ticket « solde repris ». L'historique n'est pas
copié : il reste consultable dans l'onglet Kfet. Refaire la copie efface toutes les
opérations du nouveau site : possible seulement en mode test.
"""
import re
from datetime import UTC, datetime
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from kfet import cvis, db

from .ledger import CENT, Refused, _lock
from .models import (MAX_LEVEL, Account, Category, Delivery, Entity, ImportState, Line, Market, Meal, Product, Supply,
                     SupplyLine, Ticket)

# Au moins une lettre : un code « 16 » se confondrait avec un montant à recharger.
CODE = re.compile(r"(?=.*[^\W\d_])[^\s;]{1,12}")

NOT_PRODUCTS = ("remise_argent", "ChronoPlax")  # catégories de recharges et de chronos


def _txt(value, size) -> str:
    return " ".join(str(value if value is not None else "").split())[:size]


def _color(value) -> str:
    value = str(value or "").strip()
    return value if re.fullmatch(r"#[0-9a-fA-F]{6}", value) else ""


def _level(row) -> int:
    return min(max(int(row.get("admin_level") or 0), 0), MAX_LEVEL)


def _dec(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT)


def _readable(table, wanted) -> list[str]:
    """Colonnes en plus que `kinapp_ro` a le droit de lire ; les autres sont laissées de côté."""
    out = []
    for col in wanted:
        try:
            db.fetch(f"SELECT {col} FROM {table} LIMIT 0")
            out.append(col)
        except db.KfetUnavailable:
            raise
        except Exception:  # droit refusé ou colonne absente
            continue
    return out


def _select(table, cols, wanted, tail) -> list[dict]:
    return db.fetch(f"SELECT {', '.join([*cols, *_readable(table, wanted)])} FROM {table} {tail} ORDER BY id")


def read() -> dict:
    """Tout ce qu'on lit dans GestionKIN, avant de toucher à quoi que ce soit ici."""
    if not db.enabled():
        raise Refused("L'ancienne Kfet n'est pas branchée (KFET_DATABASE_URL).")
    try:
        missing = {"price", "deleted", "stock"} - cvis.readable_columns()
        if missing:
            raise Refused("Droits de lecture manquants sur les produits de l'ancienne Kfet (prix, deleted, dispos).")
        return {
            "entities": db.fetch("SELECT id, name FROM entities ORDER BY id"),
            "categories": _select("categories", ["id", "name", "entity_id"], ["color", "infos"], ""),
            "products": _select("produits", ["id", "name", "categorie_id", "prix", "dispos"],
                                ["ref", "prix_fixe", "admin_level"], "WHERE deleted = 0"),
            "users": _select("users", ["id", "bucque", "fams", "proms", "nom", "prenom", "email", "credit"],
                             ["debucquable", "description", "blairal", "chrono", "date_negats"], "WHERE deleted = 0"),
        }
    except db.KfetUnavailable:
        raise Refused("L'ancienne Kfet est injoignable pour l'instant.") from None


def refresh_products(apply=False) -> dict:
    """Reprend de l'ancien site ce qui manque aux produits d'ici : codes, degrés, prix libres,
    catégories qui se préparent en biffute, et retire les fausses entrées de recharge. Ne touche ni aux soldes, ni aux opérations, ni à ce
    qui a déjà été réglé ici. `readable` dit ce que `kinapp_ro` a le droit de lire."""
    data = read()
    seen = set(data["products"][0]) if data["products"] else set()
    out = {"readable": {"codes": "ref" in seen, "levels": "admin_level" in seen, "free": "prix_fixe" in seen,
                        "kitchen": bool(data["categories"]) and "infos" in data["categories"][0]},
           "codes": 0, "levels": 0, "free": 0, "kitchen": 0, "hidden": 0, "refused": []}
    topups = {r["id"] for r in data["categories"] if r.get("infos") in NOT_PRODUCTS}
    with transaction.atomic():
        _lock()
        ours = {p.legacy_id: p for p in Product.objects.select_related("category").filter(legacy_id__isnull=False)}
        taken = {(e, c) for e, c in Product.objects.filter(active=True).exclude(code="").values_list("category__entity", "code")}
        for r in data["products"]:
            p, code, changed = ours.get(r["id"]), _txt(r.get("ref"), 60).upper(), []
            if not p:
                continue
            if r["categorie_id"] in topups:  # « Liquide », « Chèque »… copiés avant de savoir que c'étaient des recharges
                out["hidden"] += p.active
                if p.active and apply:
                    p.active = False
                    p.save(update_fields=["active"])
                continue
            slot = (p.category.entity_id, code)
            if code and not p.code:
                if CODE.fullmatch(code) and slot not in taken:
                    p.code = code
                    taken.add(slot)
                    changed.append("code")
                    out["codes"] += 1
                elif p.active:
                    why = "déjà pris" if CODE.fullmatch(code) else "que des chiffres, ou trop long"
                    out["refused"].append({"product": p.name, "code": code, "why": why})
            if _level(r) and not p.level:
                p.level = _level(r)
                changed.append("level")
                out["levels"] += 1
            if p.price is not None and not r.get("prix_fixe", 1) and p.price == _dec(r["prix"]):
                p.price = None
                changed.append("price")
                out["free"] += 1
            if changed and apply:
                p.save(update_fields=changed)
        wanted = [r["id"] for r in data["categories"] if r.get("infos") == "se_prepare_en_biffute"]
        kitchen = Category.objects.filter(legacy_id__in=wanted, kitchen=False)
        out["kitchen"] = kitchen.count()
        if apply:
            kitchen.update(kitchen=True)
    return out


def run(who, reset=False) -> dict:
    data = read()
    with transaction.atomic():
        counter = _lock()
        if Account.objects.exists() or Product.objects.exists() or Ticket.objects.exists():
            if not settings.CAISSE["TEST_MODE"]:
                raise Refused("Le site n'est plus en test : la copie effacerait de vraies opérations.")
            if not reset:
                raise Refused("Il y a déjà des données : une nouvelle copie efface toutes les opérations.")
            _wipe()
        counts = _load(data, counter, who)
        ImportState.objects.update_or_create(
            pk=1, defaults={"imported_at": timezone.now(), "by_name": who["name"], "counts": counts})
    return counts


def _wipe():
    Market.objects.all().delete()
    Meal.objects.all().delete()
    Delivery.objects.all().delete()
    SupplyLine.objects.all().delete()
    Supply.objects.all().delete()
    Line.objects.all().wipe()
    Ticket.objects.all().wipe()
    Product.objects.all().delete()
    Category.objects.all().delete()
    Account.objects.all().delete()
    # Les points de vente restent : les droits y sont accrochés.


def _load(data, counter, who) -> dict:
    entities = {}
    for r in data["entities"]:
        entities[r["id"]], _ = Entity.objects.update_or_create(
            legacy_id=r["id"], defaults={"name": _txt(r["name"], 60) or f"Lieu {r['id']}"})
    categories = {}
    for r in data["categories"]:
        entity, infos = entities.get(r["entity_id"]), r.get("infos") or ""
        if infos in NOT_PRODUCTS:
            continue  # rechargements et chronos : ce ne sont pas des produits ici
        if entity:
            # Deux catégories du même nom au même endroit n'en font plus qu'une.
            categories[r["id"]], _ = Category.objects.get_or_create(
                entity=entity, name=_txt(r["name"], 80) or "Sans nom", defaults={
                    "legacy_id": r["id"], "kitchen": infos == "se_prepare_en_biffute", "color": _color(r.get("color"))})
    skip = {int(i) for i in settings.CAISSE["SKIP_PRODUCT_IDS"] if str(i).strip().isdigit()}
    products, skipped, codes = [], 0, set()
    for r in data["products"]:
        category, price = categories.get(r["categorie_id"]), _dec(r["prix"])
        if r["id"] in skip or not category or price < 0:
            skipped += 1
            continue
        stock = r["dispos"]
        code = _txt(r.get("ref"), 60).upper()
        if not CODE.fullmatch(code) or (category.entity_id, code) in codes:
            code = ""  # vide, en double, ou un nombre qui se confondrait avec un montant
        codes.add((category.entity_id, code))
        products.append(Product(
            category=category, name=_txt(r["name"], 120) or f"Produit {r['id']}", legacy_id=r["id"],
            # Prix libre dans l'ancien site : le prix se tape à la vente.
            price=price if price and r.get("prix_fixe", 1) else None, code=code,
            level=_level(r),
            stock=int(stock) if stock is not None and stock >= 0 else None,
        ))
    Product.objects.bulk_create(products)
    now = timezone.now()
    accounts = []
    for r in data["users"]:
        credit, since = _dec(r["credit"]), int(r.get("date_negats") or 0)
        chrono = _dec(r["chrono"]) if r.get("chrono") is not None and 0 < r["chrono"] < 99999 else None
        accounts.append(Account(
            legacy_id=r["id"], bucque=_txt(r["bucque"], 100), fams=_txt(r["fams"], 20), proms=_txt(r["proms"], 20),
            first_name=_txt(r["prenom"], 100), last_name=_txt(r["nom"], 100), email=_txt(r["email"], 150),
            phone=_txt(r.get("blairal"), 30), note=str(r.get("description") or "").strip()[:1000], chrono=chrono,
            debitable=r.get("debucquable") is None or bool(int(r["debucquable"])), balance=credit,
            negative_since=(datetime.fromtimestamp(since, tz=UTC) if since > 0 else now) if credit < 0 else None,
        ))
    Account.objects.bulk_create(accounts)
    tickets = []
    for a in Account.objects.exclude(balance=0).order_by("id"):
        counter.last += 1
        tickets.append(Ticket(seq=counter.last, kind=Ticket.Kind.OPENING, account=a, amount=a.balance,
                              balance_after=a.balance, reason="Solde repris de l'ancienne Kfet", created_at=now,
                              operator=who["user"], operator_name=who["name"], ip=who["ip"]))
    Ticket.objects.bulk_create(tickets)
    counter.save(update_fields=["last"])
    # Un lieu sans produit (« Wallstreet » : la Bourse est maintenant dans chaque lieu) reste caché.
    for e in entities.values():
        if not e.categories.exists():
            Entity.objects.filter(pk=e.pk).update(active=False)
    return {"entities": Entity.objects.filter(active=True).count(), "categories": Category.objects.count(), "products": len(products),
            "products_skipped": skipped, "accounts": len(accounts),
            "balance": str(sum((a.balance for a in accounts), Decimal("0.00")))}
