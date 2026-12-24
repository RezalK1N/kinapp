"""Exports du nouveau site Kfet : fichier pour Excel, ou JSON pour un script.

`GET /api/caisse/export/<nom>?entity=&from=AAAA-MM-JJ&to=AAAA-MM-JJ&sortie=json`, avec la session
du site ou une clé d'export (`Authorization: Bearer …`, voir docs/caisse.md). Une clé ne fait que
lire ces exports, avec les droits que son propriétaire a au moment de la lecture.
"""
import csv
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db.models import F, Q, Sum
from django.http import StreamingHttpResponse
from django.utils import timezone
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response

from . import access as A
from .ledger import CENT, Refused
from .models import Account, ApiKey, Meal, Product, Supply, Ticket
from .views import (KeyAuthentication, _between, _day, audit, caisse_view, get_entity, key_digest, monthly_rows, need, sold_lines,
                    ticket_label, visible_tickets)

MAX_KEYS = 10


class _Echo:
    def write(self, value):
        return value


def _cell(v) -> str:
    """Valeur pour Excel en français. Un texte qui commence par = + - @ serait lu comme une formule."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "oui" if v else "non"
    if isinstance(v, Decimal):
        return str(v).replace(".", ",")
    if isinstance(v, datetime):
        return timezone.localtime(v).strftime("%d/%m/%Y %H:%M:%S")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    text = str(v)
    return "'" + text if not isinstance(v, int) and text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def csv_response(name, header, rows):
    writer = csv.writer(_Echo(), delimiter=";")

    def stream():
        yield "\ufeff" + writer.writerow(header)
        for r in rows:
            yield writer.writerow([_cell(c) for c in r])

    res = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
    res["Content-Disposition"] = f'attachment; filename="{name}-{timezone.localdate().isoformat()}.csv"'
    res["Cache-Control"] = "no-store"
    return res


def _json(v):
    if isinstance(v, Decimal):
        return float(v)  # un nombre, pour qu'Excel et les scripts puissent l'additionner
    return timezone.localtime(v).isoformat() if isinstance(v, datetime) else v


# --- Contenu de chaque export : (en-têtes, lignes) -----------------------------------


class Ask:
    """Ce qui est demandé : lieu (vide = tous), période, et si la personne voit les coûts."""

    def __init__(self, request):
        q, today = request.query_params, timezone.localdate()
        self.request = request
        self.entity = get_entity(request, q["entity"]) if q.get("entity") else None
        self.last = _day(q.get("to"), today)
        self.first = _day(q.get("from"), self.last - timedelta(days=30))
        self.costs = self.has(A.TREASURY)

    def has(self, perm) -> bool:
        rights = self.request.rights
        return rights.has(perm, self.entity.pk) if self.entity else rights.everywhere(perm)

    def scope(self, qs, field="entity"):
        return qs.filter(**{field: self.entity}) if self.entity else qs

    def period(self, qs, field="created_at"):
        return _between(qs, field, self.first, self.last)

    def tickets(self, *kinds):
        qs = self.period(self.scope(visible_tickets(self.request)))
        return qs.filter(kind__in=kinds) if kinds else qs


def history(ask):
    return ["N°", "Date", "Point de vente", "PG", "Opération", "Détail", "Motif", "Montant", "Solde après", "Par", "Annulée"], (
        [t.seq, t.created_at, t.entity.name if t.entity else "", t.account.name, t.get_kind_display(), ticket_label(t), t.reason,
         t.amount, t.balance_after, t.operator_name, hasattr(t, "cancelled_by")]
        for t in ask.tickets().iterator(chunk_size=500))


def accounts(ask, only_negative=False):
    need(ask.request.rights.everywhere(A.STATS))
    qs = Account.objects.filter(archived=False)
    if only_negative:
        qs = qs.filter(balance__lt=0).order_by("balance")
    return ["Bucque", "Fam's", "Prom's", "Prénom", "Nom", "Solde", "En négat's depuis", "Débucquable"], (
        [a.bucque, a.fams, a.proms, a.first_name, a.last_name, a.balance,
         timezone.localtime(a.negative_since).date() if a.negative_since else None, a.debitable] for a in qs.iterator())


def products(ask):
    qs = ask.scope(Product.objects.select_related("category__entity").filter(active=True), "category__entity")
    cost = ["Prix de revient"] if ask.costs else []
    return ["Point de vente", "Catégorie", "Code", "Produit", "Prix", *cost, "Stock", "Stock critique", "Degré"], (
        [p.category.entity.name, p.category.name, p.code, p.name, p.price, *([p.cost] if ask.costs else []), p.stock, p.low_stock,
         p.level] for p in qs.order_by("category__entity", "category__name", "name").iterator())


def sales(ask):
    """Ventes par produit. Marge vide si le prix de revient d'une partie des ventes est inconnu."""
    rows = (ask.period(ask.scope(sold_lines(ask.request), "ticket__entity"), "ticket__created_at").order_by()
            .values("ticket__entity__name", "category", "product__code", "product__name")
            .annotate(q=Sum("quantity"), s=Sum("total"), c=Sum(F("unit_cost") * F("quantity")),
                      known=Sum("total", filter=Q(unit_cost__isnull=False))).order_by("ticket__entity__name", "-s"))
    cost = ["Coût", "Marge"] if ask.costs else []

    def line(r):
        out = [r["ticket__entity__name"], r["category"], r["product__code"], r["product__name"], r["q"], r["s"].quantize(CENT)]
        if ask.costs:
            whole = r["c"] is not None and r["known"] == r["s"]
            out += [r["c"].quantize(CENT), (r["s"] - r["c"]).quantize(CENT)] if whole else [None, None]
        return out

    return ["Point de vente", "Catégorie", "Code", "Produit", "Quantité", "Montant", *cost], map(line, rows)


def topups(ask):
    return ["Date", "Point de vente", "PG", "Montant", "Moyen", "Par", "Annulée"], (
        [t.created_at, t.entity.name if t.entity else "", t.account.name, t.amount, t.get_method_display(), t.operator_name,
         hasattr(t, "cancelled_by")] for t in ask.tickets(Ticket.Kind.TOPUP).iterator(chunk_size=500))


def meals(ask):
    names = dict(Meal.objects.values_list("id", "total"))
    return ["Date", "Point de vente", "Repas", "Montant du repas", "PG", "Part", "Par", "Annulé"], (
        [t.created_at, t.entity.name if t.entity else "", t.reason, names.get(t.batch), t.account.name, -t.amount, t.operator_name,
         hasattr(t, "cancelled_by")] for t in ask.tickets(Ticket.Kind.MEAL).iterator(chunk_size=500))


def supplies(ask):
    need(ask.costs, "Réservé aux trésoriers.")

    def lines():
        for s in ask.period(ask.scope(Supply.objects.select_related("entity"))).prefetch_related("lines"):
            other = s.total - sum((x.total for x in s.lines.all()), Decimal("0.00"))
            for x in s.lines.all():
                yield [s.created_at, s.entity.name, s.supplier, x.label, x.quantity, x.total, s.operator_name]
            if other or not s.lines.all():
                yield [s.created_at, s.entity.name, s.supplier, "Dépense sans produit", None, other, s.operator_name]

    return ["Date", "Point de vente", "Fournisseur ou motif", "Produit", "Quantité", "Coût", "Par"], lines()


def month_sheet(ask):
    keys = ("sales", "meals", "topups", "adjustments", "supplies", "profit", "owed")
    return ["Mois", "Point de vente", "Ventes et repas", "dont repas", "Recharges encaissées", "Corrections", "Dépenses", "Résultat",
            "À envoyer du compte O"], ([r["month"], r["name"], *(Decimal(r[k]) for k in keys)] for r in monthly_rows(ask.request))


EXPORTS = {
    "historique": ("Toutes les opérations", history),
    "ventes": ("Ventes par produit", sales),
    "recharges": ("Recharges", topups),
    "repas": ("Repas, PG par PG", meals),
    "pg": ("PG et soldes", accounts),
    "negats": ("PG en négat's", lambda ask: accounts(ask, only_negative=True)),
    "produits": ("Carte et stocks", products),
    "appros": ("Dépenses et appros", supplies),
    "fiche-mensuelle": ("Fiche du mois", month_sheet),
}
TREASURY_ONLY = {"appros", "fiche-mensuelle"}
EVERYWHERE_ONLY = {"pg", "negats"}


@caisse_view("GET")
def exports(request):
    """Exports ouverts à cette personne, pour le lieu demandé."""
    ask = Ask(request)
    return Response([{"key": k, "label": label} for k, (label, _) in EXPORTS.items()
                     if ask.has(A.TREASURY if k in TREASURY_ONLY else A.STATS)
                     and (k not in EVERYWHERE_ONLY or request.rights.everywhere(A.STATS))])


@caisse_view("GET", auth=(KeyAuthentication, SessionAuthentication))
def export(request, what):
    if what not in EXPORTS:
        return Response({"detail": "Export inconnu. Possibles : " + ", ".join(EXPORTS)}, status=404)
    ask = Ask(request)
    need(ask.has(A.TREASURY if what in TREASURY_ONLY else A.STATS))
    header, rows = EXPORTS[what][1](ask)
    by_key = f", clé « {request.auth.name} »" if isinstance(request.auth, ApiKey) else ""
    audit(request, f"export {what}", f"{ask.first} au {ask.last}, {ask.entity or 'partout'}{by_key}")
    if request.query_params.get("sortie") == "json":
        res = Response([dict(zip(header, map(_json, r))) for r in rows])
        res["Cache-Control"] = "no-store"
        return res
    return csv_response(what, header, rows)


# --- Clés d'export -------------------------------------------------------------------


@caisse_view("GET", "POST")
def keys(request):
    """Mes clés. La clé n'est montrée qu'à sa création."""
    need(request.rights.anywhere(A.TREASURY), "Les clés d'export sont réservées aux trésoriers.")
    mine = ApiKey.objects.filter(user=request.user)
    if request.method == "POST":
        name = " ".join(str(request.data.get("name") or "").split())[:60]
        if not name:
            raise Refused("Donne un nom à la clé, par exemple « Excel de la compta ».")
        if mine.count() >= MAX_KEYS:
            raise Refused(f"{MAX_KEYS} clés au plus : supprimes-en une.")
        value = "kfet_" + secrets.token_urlsafe(32)
        key = ApiKey.objects.create(user=request.user, name=name, digest=key_digest(value))
        audit(request, "clé d'export créée", name)
        return Response(key_row(key) | {"value": value}, status=201)
    return Response([key_row(k) for k in mine])


@caisse_view("DELETE")
def key(request, pk):
    k = ApiKey.objects.filter(pk=pk, user=request.user).first()
    if not k:
        return Response({"detail": "Clé introuvable."}, status=404)
    audit(request, "clé d'export supprimée", k.name)
    k.delete()
    return Response(status=204)


def key_row(k) -> dict:
    return {"id": k.pk, "name": k.name, "created_at": k.created_at.isoformat(),
            "used_at": k.used_at.isoformat() if k.used_at else None}
