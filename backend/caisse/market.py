"""Bourse de Wall Street, mêmes règles que l'ancien site (« vases communicants ») :

- un achat au cours affiché fait ensuite monter le produit de `sensitivity` centimes par
  unité, `max_step` au plus ;
- `down_ratio` de cette hausse est retiré, à parts égales, à `splash` autres produits tirés
  au hasard (1 centime au moins chacun) ;
- un cours reste entre le prix min et le prix max du produit ;
- à chaque cycle, si la cagnotte dépasse `krach_pot`, il y a `krach_chance` % de chances de
  krach : tous les cours tombent à leur minimum. Un krach se déclenche aussi à la main ;
- la cagnotte = ce que la Bourse a rapporté par rapport aux prix normaux, débucquages annulés
  exclus. Annuler ne touche pas aux cours.

Pas de tâche de fond : le cycle avance quand quelqu'un lit les cours ou débucque.
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from .models import Line, Market, MarketItem

CENT = Decimal("0.01")
KEEP = 60  # points gardés pour les courbes


def running(entity) -> Market | None:
    return Market.objects.filter(entity=entity, ended_at__isnull=True).first()


def _locked(entity) -> Market | None:
    return Market.objects.select_for_update().filter(entity=entity, ended_at__isnull=True).first()


def _save(items):
    for i in items:
        i.price = max(i.low, min(i.high, i.price)).quantize(CENT)
        i.history = (i.history + [str(i.price)])[-KEEP:]
    MarketItem.objects.bulk_update(items, ["price", "history"])


@transaction.atomic
def advance(entity) -> Market | None:
    """Fait passer le cycle s'il est fini (avec son éventuel krach), puis rend la Bourse en cours."""
    m = running(entity)
    if not m or timezone.now() < m.cycle_start + timedelta(seconds=m.interval):
        return m
    m = _locked(entity)
    now = timezone.now()
    if not m or now < m.cycle_start + timedelta(seconds=m.interval):
        return m  # un autre poste vient de le faire
    m.cycle_start = now
    m.save(update_fields=["cycle_start"])
    if m.krach_chance and pot(m) > m.krach_pot and random.randint(1, 100) <= m.krach_chance:
        krach(m)
    return m


def krach(m):
    items = list(m.items.all())
    for i in items:
        i.price = i.low
    _save(items)
    m.krach_at = timezone.now()
    m.save(update_fields=["krach_at"])


def current_prices(entity) -> dict:
    m = advance(entity)
    return dict(m.items.values_list("product_id", "price")) if m else {}


def bought(entity, quantities: dict):
    """Après un débucquage : {produit: quantité}. À appeler dans la même transaction."""
    m = _locked(entity)
    if not m:
        return
    items = list(m.items.all())
    for item in items:
        qty = quantities.get(item.product_id)
        if not qty:
            continue
        rise = min(CENT * m.sensitivity * qty, m.max_step)
        item.price = min(item.price + rise, item.high)
        others = [i for i in items if i is not item]
        losers = random.sample(others, min(m.splash, len(others)))
        for i in losers:
            i.price = max(i.price - max(rise * m.down_ratio / len(losers), CENT), i.low)
    _save(items)


def pot(m) -> Decimal:
    lines = Line.objects.filter(ticket__entity=m.entity_id, ticket__cancelled_by__isnull=True,
                                ticket__created_at__gte=m.started_at)
    if m.ended_at:
        lines = lines.filter(ticket__created_at__lt=m.ended_at)
    base = dict(m.items.values_list("product_id", "base"))
    rows = (lines.filter(product__in=base).order_by().values("product")
            .annotate(s=Sum(F("unit_price") * F("quantity")), q=Sum("quantity")))
    return sum((r["s"] - base[r["product"]] * r["q"] for r in rows), Decimal("0.00")).quantize(CENT)
