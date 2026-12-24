"""Toutes les écritures d'argent et de stock passent par ici.

Chaque opération verrouille d'abord le compteur (`Counter`), puis relit le solde : deux
débucqueurs qui valident en même temps passent l'un après l'autre, le second voit le solde
à jour. À l'échelle de la rez (quelques opérations par seconde au pire), c'est sans effet
sur la vitesse, et ça évite tout interblocage.
"""
import uuid
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.roles import display_name

from . import access as A
from . import market
from .models import Account, Counter, Delivery, Line, Meal, MealGuest, Product, Supply, SupplyLine, Ticket

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
MAX_QUANTITY = 999
BIG = 20000  # plafond d'un repas ou d'un appro (€), au-dessus de celui d'une opération de caisse
NS = uuid.UUID("77464677-4646-4677-8677-467746774677")


class Refused(Exception):
    """Opération refusée ; le message est montré au débucqueur."""

    def __init__(self, message, code="refused"):
        super().__init__(message)
        self.code = code


def money(value, allow_negative=False, limit=None) -> Decimal:
    """Montant saisi (« 5 », « 5,20 ») -> Decimal au centime, dans les limites."""
    limit = limit or settings.CAISSE["MAX_AMOUNT"]
    if isinstance(value, bool) or isinstance(value, float):
        value = str(value)
    try:
        d = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation:
        raise Refused("Montant invalide.", "amount") from None
    if not d.is_finite() or abs(d) > limit:
        raise Refused(f"Montant invalide ({limit} € au plus).", "amount")
    if d != d.quantize(CENT):
        raise Refused("Montant au centime près.", "amount")
    if not allow_negative and d < 0:
        raise Refused("Montant invalide.", "amount")
    return d.quantize(CENT)


def parse_key(value) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        raise Refused("Clé d'opération manquante.", "key") from None


def _whole(value, low, high, message) -> int:
    if isinstance(value, bool) or not str(value).strip().lstrip("-").isascii() or not str(value).strip().lstrip("-").isdigit():
        raise Refused(message)
    n = int(value)
    if not low <= n <= high:
        raise Refused(message)
    return n


def _lock() -> Counter:
    Counter.objects.get_or_create(pk=1)
    return Counter.objects.select_for_update().get(pk=1)


def _account(pk) -> Account:
    try:
        return Account.objects.select_for_update().get(pk=pk, archived=False)
    except (Account.DoesNotExist, ValueError, TypeError):
        raise Refused("PG introuvable ou archivé.", "account") from None


def _already(key, kind, account_id) -> Ticket | None:
    """Même clé déjà enregistrée = demande renvoyée : on rend le ticket, sans rien refaire."""
    t = Ticket.objects.filter(pk=key).first()
    if t and (t.kind != kind or t.account_id != account_id):
        raise Refused("Clé d'opération déjà utilisée.", "key")
    return t


def _write(counter, account, kind, amount, who, **extra) -> Ticket:
    after = account.balance + amount
    if abs(after) >= Decimal("99999999"):
        raise Refused("Montant invalide.", "amount")
    now = timezone.now()
    counter.last += 1
    counter.save(update_fields=["last"])
    ticket = Ticket.objects.create(
        seq=counter.last, kind=kind, account=account, amount=amount, balance_after=after, created_at=now,
        operator=who["user"], operator_name=who["name"], ip=who["ip"], **extra,
    )
    if after < 0 and (account.balance >= 0 or account.negative_since is None):
        account.negative_since = now
    elif after >= 0:
        account.negative_since = None
    account.balance = after
    account.save(update_fields=["balance", "negative_since"])
    return ticket


def actor(user, ip=None) -> dict:
    return {"user": user, "name": display_name(user)[:150] if user else "Kinapp", "ip": ip}


def _too_low(account, total, rights, entity) -> bool:
    """Solde insuffisant ? Avec CAISSE["ALLOW_DIP"], un compte positif peut passer une fois sous
    zéro (réglage « AutoriserPassageEnNegats » de l'ancien site)."""
    if total <= 0 or account.balance >= total or rights.has(A.NEGATIVE, entity.pk):
        return False
    return not (settings.CAISSE["ALLOW_DIP"] and account.balance > 0)


def _entity_ok(rights, perm, entity):
    if not rights.has(perm, entity.pk):
        raise Refused(f"Tu n'as pas le droit « {A.LABELS[perm]} » ici.", "forbidden")
    if not rights.at_register(entity):
        raise Refused(f"Ce poste n'est pas une caisse déclarée pour {entity.name}.", "forbidden")


def _level_ok(rights, product, entity):
    if rights.level(entity.pk) < product.level:
        raise Refused(f"{product.name} : il faut le degré {product.level} pour le vendre.", "forbidden")


@transaction.atomic
def sale(*, key, account_id, entity, items, rights, who, consumer_id=None, deliver=False) -> Ticket:
    """Débucquage. items = [{product, quantity, price}]. `price` = prix saisi (prix libre), ou
    prix vu à l'écran : s'il a changé entre-temps (Bourse, carte), on refuse sans débiter.
    `consumer_id` : `account` paie pour ce PG. `deliver` : tout est à servir plus tard (les
    catégories « se prépare en biffute » partent toujours dans la file)."""
    _entity_ok(rights, A.DEBIT, entity)
    counter = _lock()
    account = _account(account_id)
    done = _already(key, Ticket.Kind.SALE, account.pk)
    if done:
        return done
    if not isinstance(items, list) or not 1 <= len(items) <= 50 or not all(isinstance(i, dict) for i in items):
        raise Refused("Le panier est vide.", "cart")
    if not account.debitable:
        raise Refused(f"{account.name} n'est pas débucquable.", "blocked")
    ids = {_whole(i.get("product"), 1, 2**31, "Produit invalide.") for i in items}
    consumer = _account(consumer_id) if consumer_id and consumer_id != account.pk else None
    products = {p.pk: p for p in Product.objects.select_for_update().select_related("category")
                .filter(pk__in=ids, active=True, category__entity=entity)}
    quotes = market.current_prices(entity)  # cours de la Bourse, s'il y en a une
    lines, total = [], ZERO
    for i in items:
        p = products.get(int(i["product"]))
        if not p:
            raise Refused("Un produit du panier n'est plus à la carte.", "product")
        _level_ok(rights, p, entity)
        qty = _whole(i.get("quantity", 1), 1, MAX_QUANTITY, f"Quantité invalide pour {p.name}.")
        price = quotes.get(p.pk, p.price)
        if price is not None and i.get("price") not in (None, "") and money(i["price"]) != price:
            raise Refused(f"Le prix de {p.name} vient de changer ({price} €).", "price")
        if price is None:
            price = money(i.get("price"))
            if price == 0:
                raise Refused(f"Donne le prix de {p.name}.", "amount")
        taken = 0
        if p.stock is not None:
            # Comme l'ancien site : un stock à 0 ne bloque pas la vente, il est souvent faux.
            taken = min(max(p.stock, 0), qty)
            p.stock -= taken
        line_total = price * qty
        total += line_total
        lines.append(Line(product=p, label=p.name, category=p.category.name, quantity=qty, unit_price=price,
                          unit_cost=p.cost, total=line_total, stock_taken=taken))
    if total > settings.CAISSE["MAX_AMOUNT"]:
        raise Refused(f"Panier trop gros ({settings.CAISSE['MAX_AMOUNT']} € au plus).", "amount")
    if _too_low(account, total, rights, entity):
        raise Refused(f"Solde insuffisant : {account.name} passerait en négat's.", "negative")
    ticket = _write(counter, account, Ticket.Kind.SALE, -total, who, id=key, entity=entity, consumer=consumer)
    for line in lines:
        line.ticket = ticket
    Line.objects.bulk_create(lines)
    for p in products.values():
        if p.stock is not None:
            p.save(update_fields=["stock"])
    _queue(lines, {p.pk for p in products.values() if deliver or p.category.kitchen})
    if quotes:
        sold = {}
        for x in lines:
            sold[x.product_id] = sold.get(x.product_id, 0) + x.quantity
        market.bought(entity, sold)
    return ticket


def _queue(lines, products):
    Delivery.objects.bulk_create(Delivery(line=x, remaining=x.quantity) for x in lines if x.product_id in products)


@transaction.atomic
def group_sale(*, key, account_ids, entity, product_id, price, rights, who) -> list[Ticket]:
    """Le même produit débucqué à plusieurs PG, un chacun. Tous, ou aucun."""
    _entity_ok(rights, A.DEBIT, entity)
    counter = _lock()
    done = _batch_done(key, Ticket.Kind.SALE)
    if done:
        return done
    accounts = _group(account_ids)
    p = (Product.objects.select_for_update().select_related("category")
         .filter(pk=product_id, active=True, category__entity=entity).first())
    if not p:
        raise Refused("Choisis un produit.", "product")
    _level_ok(rights, p, entity)
    unit = market.current_prices(entity).get(p.pk, p.price)
    if unit is None:
        unit = money(price)
        if unit == 0:
            raise Refused(f"Donne le prix de {p.name}.", "amount")
    elif price not in (None, "") and money(price) != unit:
        raise Refused(f"Le prix de {p.name} vient de changer ({unit} €).", "price")
    _check_debits([(a, unit) for a in accounts], rights, entity)
    tickets, lines = [], []
    for a in accounts:
        t = _write(counter, a, Ticket.Kind.SALE, -unit, who, id=uuid.uuid5(NS, f"{key}:{a.pk}"), entity=entity, batch=key)
        taken = 0
        if p.stock is not None and p.stock > 0:
            taken = 1
            p.stock -= 1
        tickets.append(t)
        lines.append(Line(ticket=t, product=p, label=p.name, category=p.category.name, quantity=1, unit_price=unit,
                          unit_cost=p.cost, total=unit, stock_taken=taken))
    Line.objects.bulk_create(lines)
    p.save(update_fields=["stock"])
    if p.category.kitchen:
        _queue(lines, {p.pk})
    market.bought(entity, {p.pk: len(lines)})
    return tickets


@transaction.atomic
def topup(*, key, account_id, entity, amount, method, rights, who, reason="") -> Ticket:
    _entity_ok(rights, A.TOPUP, entity)
    counter = _lock()
    account = _account(account_id)
    done = _already(key, Ticket.Kind.TOPUP, account.pk)
    if done:
        return done
    amount = money(amount)
    if amount == 0:
        raise Refused("Donne un montant.", "amount")
    if method not in Ticket.Method.values:
        raise Refused("Choisis le moyen de paiement.")
    return _write(counter, account, Ticket.Kind.TOPUP, amount, who, id=key, entity=entity, method=method,
                  reason=reason[:200])


@transaction.atomic
def adjust(*, key, account_id, entity, amount, reason, rights, who) -> Ticket:
    """Correction de solde, dans un sens ou dans l'autre. Motif obligatoire."""
    _entity_ok(rights, A.ADJUST, entity)
    counter = _lock()
    account = _account(account_id)
    done = _already(key, Ticket.Kind.ADJUST, account.pk)
    if done:
        return done
    amount = money(amount, allow_negative=True)
    if amount == 0:
        raise Refused("Donne un montant.", "amount")
    if not reason.strip():
        raise Refused("Le motif est obligatoire.")
    return _write(counter, account, Ticket.Kind.ADJUST, amount, who, id=key, entity=entity, reason=reason.strip()[:200])


@transaction.atomic
def transfer(*, key, account_id, to_id, entity, amount, rights, who, reason="") -> Ticket:
    """Don de solde d'un PG à un autre : deux tickets, ou aucun. Jamais en négat's."""
    _entity_ok(rights, A.GIFT, entity)
    counter = _lock()
    giver = _account(account_id)
    done = _already(key, Ticket.Kind.TRANSFER, giver.pk)
    if done:
        return done
    receiver = _account(to_id)
    if giver.pk == receiver.pk:
        raise Refused("Choisis un autre PG.")
    amount = money(amount)
    if amount == 0:
        raise Refused("Donne un montant.", "amount")
    if not giver.debitable:
        raise Refused(f"{giver.name} n'est pas débucquable.", "blocked")
    if giver.balance < amount:
        raise Refused(f"{giver.name} n'a pas assez sur son compte.", "negative")
    out = _write(counter, giver, Ticket.Kind.TRANSFER, -amount, who, id=key, entity=entity, peer=receiver,
                 reason=reason[:200])
    _write(counter, receiver, Ticket.Kind.TRANSFER, amount, who, id=uuid.uuid5(NS, str(key)), entity=entity,
           peer=giver, reason=reason[:200])
    return out


def _group(accounts_ids) -> list[Account]:
    if not isinstance(accounts_ids, list) or not 1 <= len(accounts_ids) <= 500:
        raise Refused("Choisis au moins un PG.")
    ids = [_whole(i, 1, 2**62, "PG invalide.") for i in accounts_ids]
    if len(set(ids)) != len(ids):
        raise Refused("Un PG est en double dans la liste.")
    found = {a.pk: a for a in Account.objects.select_for_update().filter(pk__in=ids, archived=False)}
    if len(found) != len(ids):
        raise Refused("Un PG de la liste est introuvable ou archivé.", "account")
    return [found[i] for i in ids]


def _check_debits(shares, rights, entity):
    """Tout le groupe passe, ou personne : on nomme ceux qui bloquent."""
    blocked = [a.name for a, _ in shares if not a.debitable]
    if blocked:
        raise Refused("Pas débucquable : " + ", ".join(blocked[:10]) + ".", "blocked")
    short = [a.name for a, part in shares if _too_low(a, part, rights, entity)]
    if short:
        raise Refused("Solde insuffisant : " + ", ".join(short[:10]) + ("…" if len(short) > 10 else "") + ".", "negative")


def _batch_done(key, kind) -> list[Ticket]:
    done = list(Ticket.objects.filter(batch=key))
    if any(t.kind != kind for t in done):
        raise Refused("Clé d'opération déjà utilisée.", "key")
    return done


@transaction.atomic
def group(*, key, account_ids, entity, amount, reason, rights, who) -> list[Ticket]:
    """Même montant pour tout un groupe : positif = crédit ou remboursement, négatif = débit."""
    _entity_ok(rights, A.ADJUST, entity)
    counter = _lock()
    done = _batch_done(key, Ticket.Kind.ADJUST)
    if done:
        return done
    amount = money(amount, allow_negative=True)
    if amount == 0:
        raise Refused("Donne un montant.", "amount")
    if not reason.strip():
        raise Refused("Le motif est obligatoire.")
    accounts = _group(account_ids)
    if amount < 0:
        _check_debits([(a, -amount) for a in accounts], rights, entity)
    return [_write(counter, a, Ticket.Kind.ADJUST, amount, who, id=uuid.uuid5(NS, f"{key}:{a.pk}"), entity=entity,
                   batch=key, reason=reason.strip()[:200]) for a in accounts]


def split(total: Decimal, n: int) -> list[Decimal]:
    """Parts égales au centime : les premiers paient le centime qui reste (10 € à 3 = 3,34 + 3,33 + 3,33)."""
    cents = int(total * 100)
    base, extra = divmod(cents, n)
    return [(Decimal(base + (1 if i < extra else 0)) / 100).quantize(CENT) for i in range(n)]


def treasurer_ok(rights, entity):
    """Un repas se gère à table : ces actions ne demandent pas d'être sur un PC de caisse."""
    if not rights.has(A.TREASURY, entity.pk):
        raise Refused("Réservé aux trésoriers.", "forbidden")


def _meal(pk, rights, *, still_open=True) -> Meal:
    m = Meal.objects.select_for_update(of=("self",)).select_related("entity").filter(pk=pk).first()
    if not m or not rights.sees(m.entity_id):
        raise Refused("Repas introuvable.", "missing")
    if still_open and m.status != Meal.Status.OPEN:
        raise Refused("Ce repas est déjà terminé.", "closed")
    return m


def _meal_fields(meal, data):
    if "title" in data or meal._state.adding:
        meal.title = str(data.get("title") or "").strip()[:120]
        if not meal.title:
            raise Refused("Donne un nom au repas.")
    if "total" in data or meal._state.adding:
        meal.total = money(data.get("total"), limit=BIG)
        if meal.total == 0:
            raise Refused("Donne le montant à répartir.", "amount")
    if "min_balance" in data:
        meal.min_balance = money(data["min_balance"] or 0)


def meal_open(*, key, entity, data, rights, who) -> Meal:
    treasurer_ok(rights, entity)
    done = Meal.objects.filter(pk=key).first()
    if done:
        return done
    meal = Meal(id=key, entity=entity, created_by=who["name"])
    _meal_fields(meal, data)
    meal.save()
    return meal


@transaction.atomic
def meal_edit(*, pk, data, rights) -> Meal:
    meal = _meal(pk, rights)
    treasurer_ok(rights, meal.entity)
    _meal_fields(meal, data)
    meal.save()
    return meal


@transaction.atomic
def meal_drop(*, pk, rights, who) -> Meal:
    """Repas abandonné : personne n'est débité."""
    meal = _meal(pk, rights)
    treasurer_ok(rights, meal.entity)
    meal.status, meal.closed_by, meal.closed_at = Meal.Status.DROPPED, who["name"], timezone.now()
    meal.save()
    return meal


@transaction.atomic
def meal_add(*, pk, account_ids, rights, who) -> Meal:
    """Inscrit des PG. Il faut le solde minimum du repas, sauf si c'est un trésorier qui inscrit."""
    meal = _meal(pk, rights)
    treasurer = rights.has(A.TREASURY, meal.entity_id)
    if not treasurer and not rights.has(A.DEBIT, meal.entity_id):
        raise Refused("Tu n'as pas le droit d'inscrire des PG ici.", "forbidden")
    accounts = _group(account_ids)
    blocked = [a.name for a in accounts if not a.debitable]
    if blocked:
        raise Refused("Pas débucquable : " + ", ".join(blocked[:10]) + ".", "blocked")
    short = [a.name for a in accounts if a.balance < meal.min_balance]
    if short and not treasurer:
        raise Refused(f"Il faut au moins {meal.min_balance} € sur son compte : ".replace(".", ",") + ", ".join(short[:10])
                      + ". Seul un trésorier peut passer outre.", "negative")
    known = set(meal.guests.values_list("account_id", flat=True))
    MealGuest.objects.bulk_create(MealGuest(meal=meal, account=a, added_by=who["user"], added_by_name=who["name"])
                                  for a in accounts if a.pk not in known)
    return meal


@transaction.atomic
def meal_remove(*, pk, account_id, rights, who) -> Meal:
    """Un trésorier retire n'importe qui ; un autre, seulement quelqu'un qu'il a inscrit."""
    meal = _meal(pk, rights)
    guest = meal.guests.filter(account=account_id).first()
    if not guest:
        return meal
    mine = guest.added_by_id == who["user"].pk and rights.has(A.DEBIT, meal.entity_id)
    if not mine and not rights.has(A.TREASURY, meal.entity_id):
        raise Refused("Seul un trésorier retire quelqu'un inscrit par un autre.", "forbidden")
    guest.delete()
    return meal


@transaction.atomic
def meal_close(*, pk, guests, total, rights, who) -> Meal:
    """Clôture : le total est réparti et débité à tous les inscrits, même à ceux qui passent en
    négat's (le trésorier l'a vu avant de valider). `guests` et `total` : ce qu'il avait à l'écran."""
    counter = _lock()
    meal = _meal(pk, rights, still_open=False)
    treasurer_ok(rights, meal.entity)
    if meal.status == Meal.Status.CLOSED:
        return meal  # demande renvoyée : déjà débité
    if meal.status != Meal.Status.OPEN:
        raise Refused("Ce repas est déjà terminé.", "closed")
    ids = list(meal.guests.values_list("account_id", flat=True))
    if not ids:
        raise Refused("Personne n'est inscrit à ce repas.")
    if not isinstance(guests, list) or set(ids) != {str(g).isdigit() and int(g) for g in guests}:
        raise Refused("La liste a changé pendant que tu validais : relis-la.", "changed")
    if money(total, limit=BIG) != meal.total:
        raise Refused("Le montant a changé pendant que tu validais : relis-le.", "changed")
    if meal.total * 100 < len(ids):
        raise Refused("Montant trop petit pour ce nombre de participants.", "amount")
    accounts = _group(ids)
    blocked = [a.name for a in accounts if not a.debitable]
    if blocked:
        raise Refused("Pas débucquable, à retirer ou à débloquer : " + ", ".join(blocked[:10]) + ".", "blocked")
    for a, part in zip(accounts, split(meal.total, len(accounts))):
        _write(counter, a, Ticket.Kind.MEAL, -part, who, id=uuid.uuid5(NS, f"{meal.pk}:{a.pk}"), entity=meal.entity,
               batch=meal.pk, reason=meal.title)
    meal.status, meal.closed_by, meal.closed_at = Meal.Status.CLOSED, who["name"], timezone.now()
    meal.save()
    return meal


@transaction.atomic
def cancel_batch(*, batch, rights, who) -> int:
    """Annule ce qui ne l'est pas encore dans un lot (repas ou opération groupée)."""
    counter = _lock()
    tickets = list(Ticket.objects.select_related("entity").filter(batch=batch, cancelled_by__isnull=True))
    if not tickets:
        raise Refused("Lot introuvable ou déjà annulé.", "missing")
    if not (tickets[0].kind == Ticket.Kind.MEAL and rights.has(A.TREASURY, tickets[0].entity_id)):
        _entity_ok(rights, A.ADJUST, tickets[0].entity)
    for t in tickets:
        _reverse(counter, t, who)
    return len(tickets)


def _reverse(counter, ticket, who) -> Ticket:
    """Ticket inverse, et stock remis."""
    account = Account.objects.select_for_update().get(pk=ticket.account_id)
    out = _write(counter, account, Ticket.Kind.CANCEL, -ticket.amount, who, entity=ticket.entity, cancels=ticket)
    for line in ticket.lines.filter(stock_taken__gt=0):
        p = Product.objects.select_for_update().get(pk=line.product_id)
        if p.stock is not None:
            p.stock += line.stock_taken
            p.save(update_fields=["stock"])
    return out


def cancel_refusal(ticket, rights, user) -> str:
    """Pourquoi cette personne ne peut pas annuler ce ticket ("" = elle peut)."""
    if ticket.kind not in (Ticket.Kind.SALE, Ticket.Kind.TOPUP, Ticket.Kind.ADJUST, Ticket.Kind.MEAL):
        return "Cette opération ne s'annule pas."
    if hasattr(ticket, "cancelled_by"):
        return "Déjà annulée."
    if ticket.kind == Ticket.Kind.MEAL and rights.has(A.TREASURY, ticket.entity_id):
        return ""
    if not rights.at_register(ticket.entity):
        return "Ce poste n'est pas une caisse déclarée."
    if rights.has(A.ADJUST, ticket.entity_id):
        return ""
    minutes = settings.CAISSE["CANCEL_MINUTES"]
    recent = (timezone.now() - ticket.created_at).total_seconds() < minutes * 60
    if ticket.kind == Ticket.Kind.SALE and rights.has(A.DEBIT, ticket.entity_id) and ticket.operator_id == user.pk and recent:
        return ""
    return f"Tu ne peux annuler que tes débucquages de moins de {minutes} min."


@transaction.atomic
def cancel(*, ticket_id, rights, who) -> Ticket:
    """Ticket inverse, et stock remis. `cancels` est unique : jamais deux annulations."""
    counter = _lock()
    ticket = Ticket.objects.filter(pk=ticket_id).first()
    if not ticket or not rights.sees(ticket.entity_id):
        raise Refused("Opération introuvable.", "missing")
    why = cancel_refusal(ticket, rights, who["user"])
    if why:
        raise Refused(why, "forbidden")
    return _reverse(counter, ticket, who)


@transaction.atomic
def supply(*, entity, supplier, lines, rights, who, vat=0, margin=None, expense=None) -> Supply:
    """Appro. Coûts saisis hors taxes, `vat` en %. Augmente le stock et met à jour le prix de
    revient TTC. Avec `margin` (%), recalcule aussi le prix de vente comme l'ancien site :
    moyenne entre le stock restant à l'ancien prix et l'arrivage au nouveau.
    `expense` : dépense sans produit (« appro simple »)."""
    _entity_ok(rights, A.PRODUCTS, entity)
    _lock()
    vat = _percent(vat, "TVA")
    margin = None if margin in (None, "") else _percent(margin, "Marge")
    if margin is not None and not rights.has(A.TREASURY, entity.pk):
        raise Refused("Seul un trésorier recalcule les prix avec une marge.", "forbidden")
    ttc = 1 + vat / 100
    lines = lines or []
    extra = money(expense, limit=BIG) if expense not in (None, "") else ZERO
    if not isinstance(lines, list) or len(lines) > 200 or not all(isinstance(x, dict) for x in lines):
        raise Refused("Liste de produits invalide.")
    if not lines and not extra:
        raise Refused("Ajoute au moins un produit, ou une dépense.")
    rows, total = [], extra
    for x in lines:
        pid = _whole(x.get("product"), 1, 2**31, "Produit invalide.")
        p = Product.objects.select_for_update().filter(pk=pid, category__entity=entity).first()
        if not p:
            raise Refused("Produit introuvable.")
        qty = _whole(x.get("quantity"), 1, 100000, f"Quantité invalide pour {p.name}.")
        cost = (money(x.get("total"), limit=BIG) * ttc).quantize(CENT, ROUND_HALF_UP)
        left = max(p.stock or 0, 0)
        if cost:
            unit = cost / qty
            p.cost = unit.quantize(Decimal("0.0001"), ROUND_HALF_UP)
            if margin is not None:
                fresh = unit * (1 + margin / 100)
                old = p.price if p.price is not None else fresh
                p.price = ((left * old + qty * fresh) / (left + qty)).quantize(CENT, ROUND_HALF_UP)
        p.stock = left + qty  # un appro sur un stock non suivi commence son suivi
        p.save(update_fields=["stock", "cost", "price"])
        rows.append(SupplyLine(product=p, label=p.name, quantity=qty, total=cost))
        total += cost
    s = Supply.objects.create(entity=entity, supplier=str(supplier or "")[:80], total=total, operator=who["user"],
                              operator_name=who["name"])
    for r in rows:
        r.supply = s
    SupplyLine.objects.bulk_create(rows)
    return s


def _percent(value, name) -> Decimal:
    try:
        d = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation:
        d = Decimal(-1)
    if not d.is_finite() or not 0 <= d <= 500:
        raise Refused(f"{name} invalide.")
    return d
