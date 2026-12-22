"""API du nouveau site Kfet (`/api/caisse/…`). Chaque vue passe par `caisse_view`, qui
refuse quiconque n'est pas autorisé à entrer (team Rézal pendant les tests)."""
import csv
import ipaddress
import re
from datetime import datetime, time, timedelta
from decimal import Decimal
from functools import wraps

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, F, Max, Q, Sum
from django.db.models.functions import ExtractHour, TruncDate, TruncMonth
from django.http import StreamingHttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts.roles import display_name

from . import access as A
from . import importer, ledger, market
from .ledger import Refused
from .models import (Account, AuditLog, Category, Delivery, Entity, ImportState, Line, Market, MarketItem, Product, Right,
                     Story, Supply, Ticket)

PAGE = 40
FORBIDDEN = {"forbidden"}


def client_ip(request) -> str | None:
    """IP du poste, pour la trace. Chaque proxy de confiance ajoute une adresse à droite."""
    chain = [x.strip() for x in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if x.strip()]
    n = settings.CAISSE["PROXIES"]
    value = chain[-min(n, len(chain))] if chain and n else request.META.get("REMOTE_ADDR", "")
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def caisse_view(*methods):
    def deco(fn):
        @api_view(list(methods))
        @wraps(fn)
        def wrapper(request, *args, **kwargs):
            from accounts.models import Profile
            from accounts.views import terms_accepted

            if not A.can_enter(request.user):
                return Response({"detail": "Le nouveau site Kfet est réservé à la team Rézal pendant les tests."}, status=403)
            if not terms_accepted(Profile.objects.filter(user=request.user).first()):
                return Response({"detail": "Accepte d'abord les règles d'usage."}, status=403)
            ip = client_ip(request)
            request.rights = A.Rights(request.user, ip)
            request.who = ledger.actor(request.user, ip)
            try:
                return fn(request, *args, **kwargs)
            except Refused as e:
                return Response({"detail": str(e), "code": e.code}, status=403 if e.code in FORBIDDEN else 400)

        return wrapper

    return deco


def need(ok, message="Tu n'as pas ce droit."):
    if not ok:
        raise Refused(message, "forbidden")


def audit(request, action, detail=""):
    AuditLog.objects.create(user=request.user, user_name=request.who["name"], ip=request.who["ip"], action=action,
                            detail=detail[:300])


def get_entity(request, value) -> Entity:
    e = Entity.objects.filter(pk=value, active=True).first() if str(value or "").isdigit() else None
    if not e or not request.rights.sees(e.pk):
        raise Refused("Point de vente introuvable.")
    return e


def num(value, default=None):
    return int(value) if value and str(value).isascii() and str(value).isdigit() and len(str(value)) < 16 else default


# --- Mise en forme -------------------------------------------------------------------


def account_row(a) -> dict:
    return {"id": a.pk, "name": a.name, "bucque": a.bucque, "full_name": a.full_name, "fams": a.fams, "proms": a.proms,
            "balance": str(a.balance), "debitable": a.debitable, "archived": a.archived,
            "negative_since": a.negative_since.isoformat() if a.negative_since else None,
            "chrono": str(a.chrono) if a.chrono is not None else None}


def product_row(p) -> dict:
    return {"id": p.pk, "name": p.name, "code": p.code, "category": p.category_id, "category_name": p.category.name,
            "entity": p.category.entity_id, "price": str(p.price) if p.price is not None else None,
            "cost": str(p.cost.quantize(ledger.CENT)) if p.cost is not None else None,
            "stock": p.stock, "low_stock": p.low_stock, "restricted": p.restricted, "active": p.active}


def ticket_label(t) -> str:
    if t.kind == Ticket.Kind.SALE:
        what = ", ".join(f"{x.label} ×{x.quantity}" if x.quantity > 1 else x.label for x in t.lines.all())
        return f"{what} (pour {t.consumer.name})" if t.consumer else what
    if t.kind == Ticket.Kind.MEAL:
        return f"Repas : {t.reason}"
    if t.kind == Ticket.Kind.TOPUP:
        return f"Rechargement ({t.get_method_display()})"
    if t.kind == Ticket.Kind.TRANSFER:
        return f"Don à {t.peer.name}" if t.amount < 0 else f"Don de {t.peer.name}"
    if t.kind == Ticket.Kind.CANCEL:
        return f"Annulation : {ticket_label(t.cancels)}"
    return {"opening": "Solde repris", "adjust": "Correction"}[t.kind]


def ticket_row(t, request) -> dict:
    return {
        "id": str(t.pk), "seq": t.seq, "kind": t.kind, "date": t.created_at.isoformat(), "label": ticket_label(t),
        "reason": "" if t.kind == Ticket.Kind.MEAL else t.reason, "batch": str(t.batch) if t.batch else None,
        "amount": str(t.amount), "balance_after": str(t.balance_after),
        "color": next((x.product.category.color for x in t.lines.all()), ""),
        "account": {"id": t.account_id, "name": t.account.name}, "entity": t.entity.name if t.entity else "",
        "operator": t.operator_name, "cancelled": hasattr(t, "cancelled_by"),
        "can_cancel": not ledger.cancel_refusal(t, request.rights, request.user),
    }


def tickets_qs():
    return (Ticket.objects.select_related("account", "entity", "peer", "consumer", "cancelled_by", "cancels__peer",
                                          "cancels__consumer")
            .prefetch_related("lines__product__category", "cancels__lines"))


def visible_tickets(request):
    """Opérations des points de vente où la personne a un droit."""
    qs = tickets_qs()
    if request.rights.team or request.rights.by_entity.get(None):
        return qs
    return qs.filter(entity__in=[e for e, p in request.rights.by_entity.items() if e and p])


# --- Session -------------------------------------------------------------------------


@caisse_view("GET")
def session(request):
    ip = request.who["ip"]
    entities = [{"id": e.pk, "name": e.name, "perms": sorted(request.rights.on(e.pk)), "register_ips": e.register_ips,
                 # Ce poste est une caisse de ce lieu : on l'ouvre d'office.
                 "here": A.ip_matches(ip, e.register_ips), "can_write": request.rights.at_register(e)}
                for e in Entity.objects.filter(active=True) if request.rights.sees(e.pk)]
    state = ImportState.objects.filter(pk=1).first()
    return Response({
        "entities": entities, "perms": sorted(p for p in A.PERMS if request.rights.anywhere(p)),
        "is_admin": request.rights.everywhere(A.ADMIN), "perm_labels": A.PERMS, "operator": request.who["name"], "ip": ip,
        "test_mode": settings.CAISSE["TEST_MODE"],
        # Interface graphique de la base (/admin), pour qui y a accès.
        "database_url": "/admin/caisse/" if request.user.is_staff and request.user.has_perm("caisse.view_ticket") else None,
        "max_amount": settings.CAISSE["MAX_AMOUNT"],
        "imported_at": state.imported_at.isoformat() if state else None, "import_counts": state.counts if state else None,
        "methods": [{"key": k, "label": v} for k, v in Ticket.Method.choices],
    })


@caisse_view("POST")
def copy_old(request):
    """Copie de l'ancienne Kfet. `confirm: true` obligatoire si des opérations seront effacées."""
    need(request.rights.everywhere(A.ADMIN))
    counts = importer.run(request.who, reset=request.data.get("confirm") is True)
    audit(request, "copie de l'ancienne Kfet", f"{counts['accounts']} PG, {counts['products']} produits")
    return Response(counts)


# --- Comptes PG ----------------------------------------------------------------------

ACCOUNT_TEXT = ("bucque", "fams", "proms", "first_name", "last_name", "email", "phone", "note")


def _fill_account(account, data) -> list[str]:
    changed = []
    for f in ACCOUNT_TEXT:
        if f in data:
            value = str(data[f] or "").strip()
            size = Account._meta.get_field(f).max_length
            if len(value) > size:
                raise Refused(f"{Account._meta.get_field(f).verbose_name} : {size} caractères au plus.")
            if any(not c.isprintable() and not (f == "note" and c in "\r\n") for c in value):
                raise Refused("Caractères interdits.")
            if value != getattr(account, f):
                setattr(account, f, value)
                changed.append(f)
    for f in ("debitable", "archived"):
        if f in data:
            if not isinstance(data[f], bool):
                raise Refused("Valeur invalide.")
            if data[f] != getattr(account, f):
                setattr(account, f, data[f])
                changed.append(f)
    if not (account.bucque or account.full_name):
        raise Refused("Donne au moins une bucque ou un nom.")
    return changed


@caisse_view("GET", "POST")
def accounts(request):
    if request.method == "POST":
        need(request.rights.anywhere(A.ACCOUNTS))
        a = Account()
        _fill_account(a, {k: v for k, v in request.data.items() if k != "archived"})
        a.save()
        audit(request, "PG ajouté", f"{a.name} (n° {a.pk})")
        return Response(account_row(a), status=201)
    qs = Account.objects.all()
    if request.query_params.get("archived") != "1":
        qs = qs.filter(archived=False)
    return Response([account_row(a) for a in qs])


@caisse_view("GET", "PATCH")
def account(request, pk):
    a = Account.objects.filter(pk=pk).first()
    if not a:
        return Response({"detail": "PG introuvable."}, status=404)
    if request.method == "PATCH":
        need(request.rights.anywhere(A.ACCOUNTS))
        with transaction.atomic():
            ledger._lock()  # le solde ne bouge pas pendant qu'on archive
            a = Account.objects.get(pk=pk)
            changed = _fill_account(a, request.data)
            if "archived" in changed and a.archived and a.balance != 0:
                raise Refused("Le solde doit être à 0 € avant d'archiver ce PG.")
            if changed:
                a.save(update_fields=changed)
                audit(request, "PG modifié", f"{a.name} (n° {a.pk}) : {', '.join(changed)}")
    out = account_row(a) | {"note": a.note, "legacy_id": a.legacy_id, "first_name": a.first_name, "last_name": a.last_name}
    if request.rights.anywhere(A.ACCOUNTS):
        out |= {"email": a.email, "phone": a.phone}
    return Response(out)


@caisse_view("POST")
def chrono(request, pk):
    """ChronoPlax : on ne garde que le meilleur temps de chaque PG."""
    need(request.rights.anywhere(A.DEBIT))
    seconds = ledger.money(request.data.get("seconds"))
    if seconds == 0:
        raise Refused("Donne un temps en secondes.")
    with transaction.atomic():
        a = Account.objects.select_for_update().filter(pk=pk, archived=False).first()
        if not a:
            raise Refused("PG introuvable ou archivé.")
        if a.chrono is not None and a.chrono <= seconds:
            raise Refused(f"{a.name} a déjà un meilleur temps ({a.chrono} s).")
        a.chrono = seconds
        a.save(update_fields=["chrono"])
    audit(request, "ChronoPlax", f"{a.name} : {seconds} s")
    return Response(account_row(a))


@caisse_view("GET")
def account_stats(request, pk):
    since = timezone.now() - timedelta(days=365)
    lines = sold_lines(request).filter(ticket__account=pk, ticket__created_at__gte=since)
    months = lines.annotate(m=TruncMonth("ticket__created_at")).order_by("m").values("m").annotate(s=Sum("total"))
    topups = (visible_tickets(request).filter(account=pk, kind=Ticket.Kind.TOPUP, cancelled_by__isnull=True)
              .order_by("method").values("method").annotate(s=Sum("amount")))
    return Response({
        "months": [{"month": m["m"].strftime("%Y-%m"), "amount": str(m["s"])} for m in months],
        "top": top_products(lines, 5),
        "topups": [{"label": Ticket.Method(t["method"]).label, "amount": str(t["s"])} for t in topups],
    })


# --- Opérations ----------------------------------------------------------------------


@caisse_view("GET")
def tickets(request):
    q = request.query_params
    qs = visible_tickets(request)
    if q.get("entity"):
        qs = qs.filter(entity=get_entity(request, q["entity"]))
    if q.get("account"):
        qs = qs.filter(account=num(q["account"], 0))
    if num(q.get("hours")):
        qs = qs.filter(created_at__gte=timezone.now() - timedelta(hours=min(num(q["hours"]), 24 * 366)))
    if q.get("kind") in Ticket.Kind.values:
        qs = qs.filter(kind=q["kind"])
    if q.get("mine") == "1":
        qs = qs.filter(operator=request.user)
    if num(q.get("before")):
        qs = qs.filter(seq__lt=num(q["before"]))
    rows = list(qs[:PAGE + 1])
    return Response({"items": [ticket_row(t, request) for t in rows[:PAGE]],
                     "next": rows[PAGE - 1].seq if len(rows) > PAGE else None})


def _done(request, ticket):
    t = tickets_qs().get(pk=ticket.pk)
    return Response({"ticket": ticket_row(t, request), "account": account_row(t.account)}, status=201)


def _common(request) -> dict:
    d = request.data
    return {"key": ledger.parse_key(d.get("key")), "account_id": num(d.get("account"), 0),
            "entity": get_entity(request, d.get("entity")), "rights": request.rights, "who": request.who}


@caisse_view("POST")
def sale(request):
    d = request.data
    return _done(request, ledger.sale(items=d.get("items"), consumer_id=num(d.get("consumer")),
                                      deliver=d.get("deliver") is True, **_common(request)))


@caisse_view("POST")
def topup(request):
    d = request.data
    return _done(request, ledger.topup(amount=d.get("amount"), method=d.get("method"), reason=str(d.get("reason") or ""),
                                       **_common(request)))


@caisse_view("POST")
def adjust(request):
    d = request.data
    return _done(request, ledger.adjust(amount=d.get("amount"), reason=str(d.get("reason") or ""), **_common(request)))


@caisse_view("POST")
def transfer(request):
    d = request.data
    return _done(request, ledger.transfer(amount=d.get("amount"), to_id=num(d.get("to"), 0),
                                          reason=str(d.get("reason") or ""), **_common(request)))


@caisse_view("POST")
def cancel(request, pk):
    return _done(request, ledger.cancel(ticket_id=pk, rights=request.rights, who=request.who))


def _group_common(request) -> dict:
    d = request.data
    return {"key": ledger.parse_key(d.get("key")), "account_ids": d.get("accounts"),
            "entity": get_entity(request, d.get("entity")), "rights": request.rights, "who": request.who}


def _group_done(done):
    return Response({"batch": str(done[0].batch), "count": len(done), "total": str(sum(t.amount for t in done))}, status=201)


@caisse_view("POST")
def group(request):
    d = request.data
    return _group_done(ledger.group(amount=d.get("amount"), reason=str(d.get("reason") or ""), **_group_common(request)))


@caisse_view("POST")
def meal(request):
    d = request.data
    return _group_done(ledger.meal(total=d.get("total"), title=str(d.get("title") or ""), **_group_common(request)))


@caisse_view("POST")
def group_sale(request):
    d = request.data
    return _group_done(ledger.group_sale(product_id=num(d.get("product"), 0), price=d.get("price"), **_group_common(request)))


@caisse_view("GET")
def batches(request):
    """Derniers repas et opérations groupées."""
    qs = Ticket.objects.filter(batch__isnull=False)
    if request.query_params.get("entity"):
        qs = qs.filter(entity=get_entity(request, request.query_params["entity"]))
    else:
        qs = qs.filter(pk__in=visible_tickets(request).values("pk"))
    rows = (qs.order_by().values("batch", "kind", "reason", "operator_name")
            .annotate(n=Count("id"), s=Sum("amount"), last=Max("seq"), at=Max("created_at"),
                      left=Count("id", filter=Q(cancelled_by__isnull=True))).order_by("-last")[:20])
    return Response([{"batch": str(r["batch"]), "kind": r["kind"], "reason": r["reason"], "operator": r["operator_name"],
                      "count": r["n"], "total": str(r["s"]), "date": r["at"].isoformat(), "cancelled": r["left"] == 0}
                     for r in rows])


@caisse_view("POST")
def cancel_batch(request, batch):
    return Response({"count": ledger.cancel_batch(batch=batch, rights=request.rights, who=request.who)})


@caisse_view("GET")
def deliveries(request):
    """File de la biffute : ce qui est payé et pas encore servi."""
    entity = get_entity(request, request.query_params.get("entity"))
    qs = (Delivery.objects.filter(remaining__gt=0, line__ticket__entity=entity, line__ticket__cancelled_by__isnull=True)
          .select_related("line__ticket__account", "line__ticket__consumer", "line__ticket__entity").order_by("id"))[:200]
    return Response([{
        "id": x.pk, "ticket": str(x.line.ticket_id), "date": x.line.ticket.created_at.isoformat(), "product": x.line.label,
        "remaining": x.remaining, "for": (x.line.ticket.consumer or x.line.ticket.account).name,
        "can_cancel": not ledger.cancel_refusal(x.line.ticket, request.rights, request.user)} for x in qs])


@caisse_view("POST")
def deliver(request, pk):
    """Un de servi (ou tout, avec `all`)."""
    with transaction.atomic():
        x = Delivery.objects.select_for_update().filter(pk=pk).first()
        need(x and request.rights.has(A.DEBIT, x.line.ticket.entity_id), "Commande introuvable.")
        if x.remaining:
            x.remaining = 0 if request.data.get("all") is True else x.remaining - 1
            x.served_at, x.served_by = timezone.now(), request.who["name"]
            x.save()
    return Response({"remaining": x.remaining})


# --- Bourse de Wall Street -----------------------------------------------------------

# champ : (défaut, mini, maxi, entier ?, message)
MARKET_FIELDS = {
    "sensitivity": (5, 1, 10, True, "Sensibilité entre 1 et 10."),
    "max_step": ("0.40", "0.01", 50, False, "Hausse max par achat entre 0,01 et 50 €."),
    "down_ratio": ("0.70", 0, 1, False, "Part redistribuée entre 0 et 1."),
    "splash": (5, 1, 20, True, "Entre 1 et 20 produits qui baissent."),
    "interval": (180, 30, 3600, True, "Cycle entre 30 s et 1 h."),
    "krach_chance": (2, 0, 100, True, "Chance de krach entre 0 et 100 %."),
    "krach_pot": (15, 0, 1000, False, "Cagnotte min pour un krach entre 0 et 1000 €."),
}


def market_data(m) -> dict | None:
    if not m:
        return None
    now = timezone.now()
    ends = m.cycle_start + timedelta(seconds=m.interval)
    return {
        "id": m.pk, "started_at": m.started_at.isoformat(), "running": m.ended_at is None, "pot": str(market.pot(m)),
        "interval": m.interval, "left": max(0, int((ends - now).total_seconds())),
        "krach_ago": int((now - m.krach_at).total_seconds()) if m.krach_at else None,
        "items": [{"product": i.product_id, "name": i.product.name, "base": str(i.base), "price": str(i.price),
                   "low": str(i.low), "high": str(i.high), "history": i.history}
                  for i in m.items.select_related("product")],
    }


@caisse_view("GET", "POST", "DELETE")
def bourse(request):
    entity = get_entity(request, request.data.get("entity") if request.method == "POST" else request.query_params.get("entity"))
    if request.method == "GET":
        m = market.advance(entity)
        last = None if m else Market.objects.filter(entity=entity).first()
        return Response({"market": market_data(m), "last": market_data(last)})
    need(request.rights.has(A.MARKET, entity.pk))
    if request.method == "DELETE":
        if Market.objects.filter(entity=entity, ended_at__isnull=True).update(ended_at=timezone.now()):
            audit(request, "Bourse arrêtée", entity.name)
        return Response({"ok": True})
    d = request.data
    conf = {}
    for f, (default, low, high, whole, message) in MARKET_FIELDS.items():
        value = d.get(f, default)
        conf[f] = ledger._whole(value, low, high, message) if whole else ledger.money(value)
        if not Decimal(low) <= conf[f] <= Decimal(high):
            raise Refused(message)
    rows = d.get("items")
    if not isinstance(rows, list) or not 2 <= len(rows) <= 40 or not all(isinstance(r, dict) for r in rows):
        raise Refused("Choisis entre 2 et 40 produits.")
    wanted = {ledger._whole(r.get("product"), 1, 2**62, "Produit invalide."): r for r in rows}
    found = Product.objects.filter(pk__in=wanted, category__entity=entity, active=True, price__gt=0).order_by("name")
    if len(found) != len(rows):
        raise Refused("Un produit choisi n'a pas de prix fixe, n'est plus à la carte ou est en double.")
    items = []
    for p in found:
        # Comme l'ancien site : de la moitié au double du prix normal, sauf réglage à la main.
        r = wanted[p.pk]
        low = ledger.money(r["low"]) if r.get("low") not in (None, "") else max(ledger.CENT, (p.price / 2).quantize(ledger.CENT))
        high = ledger.money(r["high"]) if r.get("high") not in (None, "") else p.price * 2
        if not 0 < low <= p.price <= high:
            raise Refused(f"{p.name} : il faut prix min ≤ {p.price} € ≤ prix max.")
        items.append(MarketItem(product=p, base=p.price, price=p.price, low=low, high=high, history=[str(p.price)]))
    now = timezone.now()
    try:
        with transaction.atomic():
            m = Market.objects.create(entity=entity, started_at=now, cycle_start=now, operator_name=request.who["name"], **conf)
            for i in items:
                i.market = m
            MarketItem.objects.bulk_create(items)
    except IntegrityError:
        raise Refused("Une Bourse est déjà ouverte ici.") from None
    audit(request, "Bourse ouverte", f"{entity.name}, {len(items)} produits")
    return Response({"market": market_data(m), "last": None}, status=201)


@caisse_view("POST")
def krach(request):
    entity = get_entity(request, request.data.get("entity"))
    need(request.rights.has(A.MARKET, entity.pk))
    with transaction.atomic():
        m = market._locked(entity)
        if not m:
            raise Refused("Aucune Bourse ouverte.")
        market.krach(m)
    audit(request, "krach boursier", entity.name)
    return Response({"market": market_data(m), "last": None})


# --- Histoire ------------------------------------------------------------------------


def story_row(s) -> dict:
    return {"id": s.pk, "title": s.title, "period": s.period, "body": s.body, "order": s.order,
            "author": s.author_name, "updated_at": s.updated_at.isoformat()}


@caisse_view("GET", "POST")
def stories(request):
    if request.method == "POST":
        need(request.rights.everywhere(A.ADMIN))
        return _save_story(request, Story(), 201)
    return Response([story_row(s) for s in Story.objects.all()])


@caisse_view("PATCH", "DELETE")
def story(request, pk):
    need(request.rights.everywhere(A.ADMIN))
    s = Story.objects.filter(pk=pk).first()
    if not s:
        return Response({"detail": "Texte introuvable."}, status=404)
    if request.method == "DELETE":
        audit(request, "texte d'histoire supprimé", s.title)
        s.delete()
        return Response(status=204)
    return _save_story(request, s, 200)


def _save_story(request, s, status):
    d = request.data
    for f, size in (("title", 120), ("period", 40), ("body", 20000)):
        if f in d:
            value = str(d[f] or "").strip()
            if len(value) > size:
                raise Refused(f"{size} caractères au plus.")
            setattr(s, f, value)
    if not s.title or not s.body:
        raise Refused("Donne un titre et un texte.")
    if "order" in d:
        s.order = ledger._whole(d["order"], -9999, 9999, "Ordre invalide.")
    s.author_name = request.who["name"]
    s.save()
    return Response(story_row(s), status=status)


# --- Produits ------------------------------------------------------------------------


def category_row(c, count) -> dict:
    return {"id": c.pk, "name": c.name, "color": c.color, "kitchen": c.kitchen, "count": count}


@caisse_view("GET", "POST")
def products(request):
    if request.method == "POST":
        p = Product()
        _save_product(request, p)
        return Response(product_row(p), status=201)
    entity = get_entity(request, request.query_params.get("entity"))
    qs = Product.objects.select_related("category").filter(category__entity=entity)
    if request.query_params.get("all") != "1":
        qs = qs.filter(active=True)
    quotes = market.current_prices(entity)
    rows = [product_row(p) for p in qs]
    for r in rows:
        r["quote"] = str(quotes[r["id"]]) if r["id"] in quotes else None  # cours de la Bourse
    return Response({
        "products": rows,
        "categories": [category_row(c, c.n) for c in entity.categories.annotate(
            n=Count("products", filter=Q(products__active=True)))],
    })


@caisse_view("PATCH")
def product(request, pk):
    with transaction.atomic():
        ledger._lock()  # pas de vente au milieu d'une correction de stock
        p = Product.objects.select_related("category").filter(pk=pk).first()
        if not p or not request.rights.sees(p.category.entity_id):
            return Response({"detail": "Produit introuvable."}, status=404)
        _save_product(request, p)
    return Response(product_row(p))


def _save_product(request, p):
    d = request.data
    if p.pk:
        need(request.rights.has(A.PRODUCTS, p.category.entity_id))
    if "category" in d or not p.pk:
        c = Category.objects.filter(pk=num(d.get("category"), 0)).first()
        need(c and request.rights.has(A.PRODUCTS, c.entity_id), "Choisis une catégorie.")
        if p.pk and c.entity_id != p.category.entity_id:
            raise Refused("Un produit ne change pas de point de vente.")
        p.category = c
    if "name" in d or not p.pk:
        p.name = str(d.get("name") or "").strip()
        if not p.name or len(p.name) > 120:
            raise Refused("Donne un nom (120 caractères au plus).")
    if "code" in d:
        p.code = str(d["code"] or "").strip().upper()
        if p.code and not re.fullmatch(r"[A-Z][A-Z0-9]{0,11}", p.code):
            raise Refused("Code : une lettre puis des lettres ou chiffres (B16), sinon il se confond avec un montant.")
        if p.code and Product.objects.filter(category__entity=p.category.entity_id, code=p.code, active=True).exclude(pk=p.pk).exists():
            raise Refused(f"Le code {p.code} est déjà pris.")
    for f in ("price", "cost"):
        if f in d:
            setattr(p, f, None if d[f] in (None, "") else ledger.money(d[f]))
    if "stock" in d:
        p.stock = None if d["stock"] in (None, "") else ledger._whole(d["stock"], 0, 100000, "Stock invalide.")
    if "low_stock" in d:
        p.low_stock = ledger._whole(d["low_stock"], 0, 100000, "Stock critique invalide.")
    for f in ("restricted", "active"):
        if f in d:
            if not isinstance(d[f], bool):
                raise Refused("Valeur invalide.")
            setattr(p, f, d[f])
    created = not p.pk
    p.save()
    audit(request, "produit ajouté" if created else "produit modifié",
          f"{p.name} (n° {p.pk}) : " + ", ".join(f"{k}={d[k]}" for k in d if k in
                                               ("name", "code", "price", "cost", "stock", "restricted", "active")))


@caisse_view("POST")
def categories(request):
    entity = get_entity(request, request.data.get("entity"))
    need(request.rights.has(A.PRODUCTS, entity.pk))
    return _save_category(request, Category(entity=entity), 201)


@caisse_view("PATCH", "DELETE")
def category(request, pk):
    c = Category.objects.filter(pk=pk).first()
    if not c or not request.rights.sees(c.entity_id):
        return Response({"detail": "Catégorie introuvable."}, status=404)
    need(request.rights.has(A.PRODUCTS, c.entity_id))
    if request.method == "DELETE":
        if c.products.exists():
            raise Refused("Cette catégorie contient encore des produits (même retirés de la carte).")
        audit(request, "catégorie supprimée", c.name)
        c.delete()
        return Response(status=204)
    return _save_category(request, c, 200)


def _save_category(request, c, status):
    d = request.data
    if "name" in d or not c.pk:
        c.name = " ".join(str(d.get("name") or "").split())
    if "color" in d:
        c.color = str(d["color"] or "").strip()
        if c.color and not re.fullmatch(r"#[0-9a-fA-F]{6}", c.color):
            raise Refused("Couleur invalide.")
    if "kitchen" in d:
        c.kitchen = d["kitchen"] is True
    if not c.name or len(c.name) > 80:
        raise Refused("Donne un nom (80 caractères au plus).")
    try:
        with transaction.atomic():
            c.save()
    except IntegrityError:
        raise Refused("Cette catégorie existe déjà.") from None
    audit(request, "catégorie enregistrée", c.name)
    return Response(category_row(c, c.products.filter(active=True).count()), status=status)


@caisse_view("GET", "POST")
def supplies(request):
    if request.method == "POST":
        entity = get_entity(request, request.data.get("entity"))
        d = request.data
        s = ledger.supply(entity=entity, supplier=d.get("supplier"), lines=d.get("lines"), vat=d.get("vat") or 0,
                          margin=d.get("margin"), expense=d.get("expense"), rights=request.rights, who=request.who)
        return Response({"id": s.pk, "total": str(s.total)}, status=201)
    entity = get_entity(request, request.query_params.get("entity"))
    need(request.rights.has(A.PRODUCTS, entity.pk))
    return Response([
        {"id": s.pk, "date": s.created_at.isoformat(), "supplier": s.supplier, "total": str(s.total),
         "operator": s.operator_name,
         "lines": [{"label": x.label, "quantity": x.quantity, "total": str(x.total)} for x in s.lines.all()]}
        for s in Supply.objects.filter(entity=entity).prefetch_related("lines")[:30]
    ])


# --- Administration ------------------------------------------------------------------


def right_row(r) -> dict:
    return {"id": r.pk, "username": r.user.get_username(), "name": display_name(r.user),
            "full_name": f"{r.user.first_name} {r.user.last_name}".strip(), "entity": r.entity_id,
            "entity_name": r.entity.name if r.entity else "Partout", "perms": [p for p in A.PERMS if p in r.perms],
            "active": r.active, "remote": r.remote}


@caisse_view("PATCH")
def entity_settings(request, pk):
    """Adresses des PC de caisse d'un point de vente."""
    need(request.rights.everywhere(A.ADMIN))
    e = get_entity(request, pk)
    text = str(request.data.get("register_ips") or "").strip()
    try:
        networks = A.parse_networks(text)
    except ValueError:
        raise Refused("Adresse illisible. Exemple : 192.0.2.10, 192.0.2.16/28.") from None
    if any(n.prefixlen == 0 for n in networks):
        raise Refused("Une caisse ne peut pas être « tout Internet ».")
    if len(text) > 300:
        raise Refused("300 caractères au plus.")
    e.register_ips = text
    e.save(update_fields=["register_ips"])
    audit(request, "caisses déclarées", f"{e.name} : {text or 'aucune'}")
    return Response({"id": e.pk, "register_ips": e.register_ips})


@caisse_view("GET", "POST")
def rights(request):
    need(request.rights.everywhere(A.ADMIN))
    if request.method == "POST":
        user = get_user_model().objects.filter(username=str(request.data.get("username") or "")).first()
        if not user:
            raise Refused("Cette personne ne s'est jamais connectée à Kinapp.")
        entity = get_entity(request, request.data["entity"]) if request.data.get("entity") else None
        if Right.objects.filter(user=user, entity=entity).exists():
            raise Refused("Cette personne a déjà des droits ici : modifie-les.")
        return _save_right(request, Right(user=user, entity=entity), 201)
    return Response([right_row(r) for r in Right.objects.select_related("user__profile", "entity").order_by("user__username", "entity")])


@caisse_view("PATCH", "DELETE")
def right(request, pk):
    need(request.rights.everywhere(A.ADMIN))
    r = Right.objects.select_related("user__profile", "entity").filter(pk=pk).first()
    if not r:
        return Response({"detail": "Droit introuvable."}, status=404)
    if request.method == "DELETE":
        audit(request, "droits retirés", f"{r.user.get_username()}, {r.entity or 'partout'}")
        r.delete()
        return Response(status=204)
    return _save_right(request, r, 200)


def _save_right(request, r, status):
    d = request.data
    if "perms" in d or not r.pk:
        perms = d.get("perms")
        if not isinstance(perms, list) or not perms or not all(isinstance(p, str) and p in A.PERMS for p in perms):
            raise Refused("Coche au moins un droit.")
        if A.ADMIN in perms and r.entity_id:
            raise Refused("L'administration se donne pour tous les points de vente.")
        r.perms = sorted(set(perms))
    for f in ("active", "remote"):
        if f in d:
            setattr(r, f, d[f] is True)
    r.save()
    audit(request, "droits enregistrés", f"{r.user.get_username()}, {r.entity or 'partout'} : {', '.join(r.perms)}"
          + (" (hors des caisses)" if r.remote else "") + ("" if r.active else " (désactivés)"))
    return Response(right_row(r), status=status)


@caisse_view("GET")
def users(request):
    """Comptes Kinapp, pour donner des droits."""
    need(request.rights.everywhere(A.ADMIN))
    q = (request.query_params.get("q") or "").strip()
    if len(q) < 2:
        return Response([])
    found = get_user_model().objects.filter(is_active=True).filter(
        Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
        | Q(profile__custom_bucque__icontains=q) | Q(profile__kfet_bucque__icontains=q) | Q(profile__bucque__icontains=q)
    ).select_related("profile").distinct()[:10]
    return Response([{"username": u.get_username(), "name": display_name(u),
                      "full_name": f"{u.first_name} {u.last_name}".strip()} for u in found])


@caisse_view("GET")
def journal(request):
    need(request.rights.everywhere(A.ADMIN))
    return Response([{"id": x.pk, "date": x.created_at.isoformat(), "user": x.user_name, "action": x.action,
                      "detail": x.detail} for x in AuditLog.objects.all()[:60]])


# --- Stats et exports ----------------------------------------------------------------


def sold_lines(request):
    """Lignes vendues et non annulées, dans les points de vente visibles."""
    qs = Line.objects.filter(ticket__kind=Ticket.Kind.SALE, ticket__cancelled_by__isnull=True)
    if request.rights.team or request.rights.by_entity.get(None):
        return qs
    return qs.filter(ticket__entity__in=[e for e, p in request.rights.by_entity.items() if e and p])


def top_products(lines, n, order="-q") -> list[dict]:
    return [{"label": r["product__name"], "quantity": r["q"], "amount": str(r["s"])} for r in
            lines.order_by().values("product", "product__name").annotate(q=Sum("quantity"), s=Sum("total")).order_by(order, "product")[:n]]


def _period(request, default_days=30):
    """Période demandée : `days` jours jusqu'à aujourd'hui, ou `from` / `to` (inclus)."""
    q = request.query_params
    today = timezone.localdate()
    last = _day(q.get("to"), today)
    first = _day(q.get("from"), last - timedelta(days=min(max(num(q.get("days"), default_days), 1), 366) - 1))
    if not 0 <= (last - first).days <= 366:
        raise Refused("Choisis une période d'un an au plus.")
    return first, last


def _between(qs, field, first, last):
    start = timezone.make_aware(datetime.combine(first, time.min))
    end = timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min))
    return qs.filter(**{f"{field}__gte": start, f"{field}__lt": end})


def _stats_entity(request):
    """Point de vente demandé (vide = tous), avec le droit « stats »."""
    if request.query_params.get("entity"):
        entity = get_entity(request, request.query_params["entity"])
        need(request.rights.has(A.STATS, entity.pk))
        return entity
    need(request.rights.everywhere(A.STATS))
    return None


@caisse_view("GET")
def stats(request):
    entity = _stats_entity(request)
    first, last = _period(request)
    lines = _between(sold_lines(request), "ticket__created_at", first, last)
    if entity:
        lines = lines.filter(ticket__entity=entity)
    per_day = {r["d"]: r["s"] for r in lines.annotate(d=TruncDate("ticket__created_at")).order_by().values("d").annotate(s=Sum("total"))}
    per_hour = {r["h"]: r["s"] for r in lines.annotate(h=ExtractHour("ticket__created_at")).order_by().values("h").annotate(s=Sum("total"))}
    totals = lines.aggregate(s=Sum("total"), n=Count("ticket", distinct=True), q=Sum("quantity"))
    # Marge : seulement sur les lignes dont on connaît le prix de revient.
    known = lines.filter(unit_cost__isnull=False).aggregate(s=Sum("total"), c=Sum(F("unit_cost") * F("quantity")))
    open_accounts = Account.objects.filter(archived=False)
    who = ("ticket__account", "ticket__account__bucque", "ticket__account__first_name", "ticket__account__last_name",
           "ticket__account__proms")
    buyers = [{"id": r[who[0]], "name": r[who[1]] or f"{r[who[2]]} {r[who[3]]}".strip(), "proms": r[who[4]],
               "amount": str(r["s"]), "quantity": r["q"]}
              for r in lines.order_by().values(*who).annotate(s=Sum("total"), q=Sum("quantity")).order_by("-s")]
    by_proms: dict = {}
    for b in buyers:
        group = by_proms.setdefault(b["proms"] or "?", [])
        if len(group) < 10:
            group.append(b)
    return Response({
        "from": first.isoformat(), "to": last.isoformat(), "total": str(totals["s"] or 0), "sales": totals["n"],
        "quantity": totals["q"] or 0,
        "margin": str((known["s"] - known["c"]).quantize(ledger.CENT)) if known["s"] is not None else None,
        "margin_share": round(float(known["s"] / totals["s"]) * 100) if known["s"] and totals["s"] else 0,
        "new_accounts": _between(open_accounts.filter(legacy_id__isnull=True), "created_at", first, last).count(),
        "average_balance": str((open_accounts.aggregate(a=Avg("balance"))["a"] or Decimal(0)).quantize(ledger.CENT)),
        "per_day": [{"day": d.isoformat(), "amount": str(per_day.get(d, 0))}
                    for d in (first + timedelta(days=i) for i in range((last - first).days + 1))],
        "per_hour": [{"hour": h, "amount": str(per_hour.get(h, 0))} for h in range(24)],
        "per_category": [{"label": r["category"], "amount": str(r["s"])} for r in
                         lines.order_by().values("category").annotate(s=Sum("total")).order_by("-s")[:12]],
        "top_products": top_products(lines, 10), "top_revenue": top_products(lines, 10, "-s"),
        "top_accounts": buyers[:20],
        "by_proms": [{"proms": k, "accounts": by_proms[k]} for k in sorted(by_proms, reverse=True)[:8]],
        "chronos": [{"id": a.pk, "name": a.name, "seconds": str(a.chrono)}
                    for a in open_accounts.filter(chrono__isnull=False).order_by("chrono")[:10]],
    })


@caisse_view("GET")
def accounting(request):
    """Recettes et dépenses, lieu par lieu : ce qui est entré, ce qui a été vendu, ce qui a été acheté."""
    entity = _stats_entity(request)
    first, last = _period(request, 7)
    live = _between(Ticket.objects.filter(cancelled_by__isnull=True), "created_at", first, last)
    zero, rows = Decimal("0.00"), []
    for e in [entity] if entity else Entity.objects.filter(active=True):
        kinds = dict(live.filter(entity=e).order_by().values_list("kind").annotate(s=Sum("amount")))
        methods = live.filter(entity=e, kind=Ticket.Kind.TOPUP).order_by().values("method").annotate(s=Sum("amount"))
        sales = -(kinds.get(Ticket.Kind.SALE) or zero) - (kinds.get(Ticket.Kind.MEAL) or zero)
        topups, fixes = kinds.get(Ticket.Kind.TOPUP) or zero, kinds.get(Ticket.Kind.ADJUST) or zero
        bought = _between(Supply.objects.filter(entity=e), "created_at", first, last).aggregate(s=Sum("total"))["s"] or zero
        rows.append({
            "id": e.pk, "name": e.name, "sales": str(sales), "topups": str(topups), "adjustments": str(fixes),
            "methods": [{"label": Ticket.Method(m["method"]).label, "amount": str(m["s"])} for m in methods],
            "supplies": str(bought), "profit": str(sales - bought),
            # Vendu mais payé avec des soldes rechargés ailleurs : ce que le Cercle doit à ce lieu.
            "owed": str(sales - topups - fixes),
        })
    return Response({"from": first.isoformat(), "to": last.isoformat(), "entities": rows})


class _Echo:
    def write(self, value):
        return value


def _cell(v):
    """Un texte qui commence par = + - @ serait lu comme une formule par Excel."""
    if v is None:
        return ""
    if isinstance(v, str) and v[:1] in "=+-@\t\r" and v:
        return "'" + v
    return str(v)


def _fr(v):
    """Montant avec une virgule, comme Excel en français l'attend (jamais une formule)."""
    return _Num(str(v).replace(".", ",")) if v is not None else ""


class _Num(str):
    pass


def csv_response(name, header, rows):
    writer = csv.writer(_Echo(), delimiter=";")

    def stream():
        yield "\ufeff" + writer.writerow(header)
        for r in rows:
            yield writer.writerow([str(c) if isinstance(c, _Num) else _cell(c) for c in r])

    res = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
    res["Content-Disposition"] = f'attachment; filename="{name}-{timezone.localdate().isoformat()}.csv"'
    res["Cache-Control"] = "no-store"
    return res


def _day(value, default):
    try:
        return datetime.strptime(value or "", "%Y-%m-%d").date()
    except ValueError:
        return default


@caisse_view("GET")
def export(request, what):
    entity = get_entity(request, request.query_params["entity"]) if request.query_params.get("entity") else None
    need(request.rights.has(A.STATS, entity.pk) if entity else request.rights.everywhere(A.STATS))
    if what == "historique":
        today = timezone.localdate()
        start = _day(request.query_params.get("from"), today - timedelta(days=30))
        end = _day(request.query_params.get("to"), today)
        qs = visible_tickets(request).filter(
            created_at__gte=timezone.make_aware(datetime.combine(start, time.min)),
            created_at__lt=timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min)))
        if entity:
            qs = qs.filter(entity=entity)
        audit(request, "export historique", f"{start} au {end}, {entity or 'partout'}")
        return csv_response("historique", ["N°", "Date", "Point de vente", "PG", "Opération", "Détail", "Motif", "Montant",
                                           "Solde après", "Par", "Annulée"], (
            [t.seq, timezone.localtime(t.created_at).strftime("%d/%m/%Y %H:%M:%S"), t.entity.name if t.entity else "",
             t.account.name, t.get_kind_display(), ticket_label(t), t.reason, _fr(t.amount), _fr(t.balance_after),
             t.operator_name, "oui" if hasattr(t, "cancelled_by") else ""]
            for t in qs.iterator(chunk_size=500)))
    if what == "pg":
        need(request.rights.everywhere(A.STATS))
        audit(request, "export PG")
        return csv_response("pg", ["Bucque", "Fam's", "Prom's", "Prénom", "Nom", "Solde", "En négat's depuis", "Débucquable"], (
            [a.bucque, a.fams, a.proms, a.first_name, a.last_name, _fr(a.balance),
             timezone.localtime(a.negative_since).strftime("%d/%m/%Y") if a.negative_since else "",
             "oui" if a.debitable else "non"]
            for a in Account.objects.filter(archived=False).iterator()))
    if what == "produits":
        audit(request, "export produits", str(entity or "partout"))
        qs = Product.objects.select_related("category__entity").filter(active=True)
        if entity:
            qs = qs.filter(category__entity=entity)
        return csv_response("produits", ["Point de vente", "Catégorie", "Code", "Produit", "Prix", "Prix de revient", "Stock",
                                         "Stock critique"], (
            [p.category.entity.name, p.category.name, p.code, p.name, _fr(p.price), _fr(p.cost), p.stock, p.low_stock]
            for p in qs.order_by("category__entity", "category__name", "name").iterator()))
    return Response({"detail": "Export inconnu."}, status=404)
