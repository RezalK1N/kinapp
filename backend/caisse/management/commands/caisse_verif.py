from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db.models import Sum

from caisse.models import Account, Ticket


def problems() -> list[str]:
    """Écarts entre les soldes et le journal (lecture seule)."""
    out = []
    sums = dict(Ticket.objects.order_by().values_list("account").annotate(s=Sum("amount")))
    for a in Account.objects.all():
        total = Decimal(str(sums.get(a.pk) or 0)).quantize(Decimal("0.01"))
        if total != a.balance:
            out.append(f"Compte n° {a.pk} : solde {a.balance}, journal {total}")
    for t in Ticket.objects.filter(kind=Ticket.Kind.SALE).annotate(s=Sum("lines__total")):
        if -(Decimal(str(t.s or 0)).quantize(Decimal("0.01"))) != t.amount:
            out.append(f"Ticket n° {t.seq} : montant {t.amount}, lignes {t.s}")
    return out


class Command(BaseCommand):
    help = "Vérifie que chaque solde du nouveau site Kfet est la somme de ses opérations (lecture seule)."

    def handle(self, *args, **opts):
        found = problems()
        for p in found:
            self.stdout.write(p)
        self.stdout.write(f"{len(found)} écart(s) sur {Account.objects.count()} comptes.")
        if found:
            raise SystemExit(1)
