"""Importe le tableau « Généalogie des fam'ss (210-226) » (Google Sheet exporté en .xlsx).

    manage.py fams_import genealogie.xlsx            # essai à blanc : ce qui serait importé
    manage.py fams_import genealogie.xlsx --apply    # remplace les fiches non verrouillées

Lecture seule de niki (rapprochement des comptes), écriture dans la base Kinapp seulement.
Le fichier contient des numéros de téléphone : il ne va jamais dans le dépôt.
"""
import zipfile
from collections import Counter, defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from content.management.commands.zt_boquettes import read_xlsx
from fams.models import FamsMember
from fams.parse import fold, phone
from fams.sheet import LayoutError, read_rows


def niki_index():
    """{(nom, prénom) plié: [compte]}, {blairal: [compte]} depuis l'annuaire niki (archis compris)."""
    from accounts.directory import _entries

    by_name, by_phone = defaultdict(list), defaultdict(list)
    for e in _entries():
        by_name[(fold(e["last_name"]), fold(e["first_name"]))].append(e)
        if phone(e.get("phone", "")):
            by_phone[phone(e["phone"])].append(e)
    return by_name, by_phone


def match(row, by_name, by_phone) -> str:
    from accounts.directory import proms_numbers

    cands = by_name.get((fold(row.nom), fold(row.prenom)), [])
    if not row.prenom:  # 218, 219 : nom seul, trop risqué
        cands = []
    if len(cands) > 1:
        cands = [e for e in cands if row.proms in proms_numbers(e["proms"])]
    if not cands and row.tel:
        cands = by_phone.get(row.tel, [])
    return cands[0]["username"] if len(cands) == 1 else ""


class Command(BaseCommand):
    help = "Importe le tableau de généalogie des fam's (essai à blanc sans --apply)."

    def add_arguments(self, parser):
        parser.add_argument("xlsx")
        parser.add_argument("--apply", action="store_true", help="écrire dans la base Kinapp")
        parser.add_argument("--sans-niki", action="store_true", help="ne pas rapprocher les comptes niki")

    def handle(self, xlsx, apply, sans_niki, **opts):
        try:
            rows, notes = read_rows(read_xlsx(xlsx))
        except (OSError, zipfile.BadZipFile, KeyError, LayoutError) as exc:
            raise CommandError(f"Lecture impossible : {exc}") from exc

        by_name = by_phone = {}
        if not sans_niki:
            try:
                by_name, by_phone = niki_index()
            except Exception as exc:  # niki injoignable : import possible, rapprochement plus tard
                self.stderr.write(f"niki injoignable ({exc.__class__.__name__}) : aucun compte rapproché")
        usernames = [match(r, by_name, by_phone) if by_name else "" for r in rows]
        dup = {u for u, n in Counter(u for u in usernames if u).items() if n > 1}
        usernames = ["" if u in dup else u for u in usernames]

        per = defaultdict(lambda: [0, 0, 0])
        for r, u in zip(rows, usernames):
            per[r.proms][0] += 1
            per[r.proms][1] += bool(r.tel)
            per[r.proms][2] += bool(u)
        self.stdout.write("prom's  PG  blairal  compte niki")
        for p in sorted(per):
            n, t, u = per[p]
            self.stdout.write(f"{p:>6} {n:>4} {t:>8} {u:>12}")
        self.stdout.write(f"Total : {len(rows)} PG, {sum(1 for u in usernames if u)} rapprochés de niki"
                          f" ({len(dup)} comptes trouvés deux fois, laissés sans lien)")
        for n in notes:
            self.stdout.write(f"  ! {n}")

        if not apply:
            self.stdout.write(self.style.WARNING("Essai à blanc : rien d'écrit. Relancer avec --apply."))
            return
        locked_refs = set()
        for refs in FamsMember.objects.filter(locked=True).values_list("sheet_ref", flat=True):
            locked_refs.update(x for x in refs.split(",") if x)
        objs = [
            FamsMember(proms=r.proms, fams=r.fams[:120], main=r.parsed.main, micro=r.parsed.micro,
                       bucque=r.bucque[:100], first_name=r.prenom[:100], last_name=r.nom[:100], phone=r.tel,
                       username=u, note=r.note[:200], sheet_ref=",".join(r.refs)[:60])
            for r, u in zip(rows, usernames)
            if not locked_refs.intersection(r.refs)
        ]
        with transaction.atomic():
            deleted, _ = FamsMember.objects.filter(locked=False).delete()
            FamsMember.objects.bulk_create(objs)
        self.stdout.write(self.style.SUCCESS(
            f"Importé : {len(objs)} PG ({deleted} anciennes fiches remplacées, "
            f"{FamsMember.objects.filter(locked=True).count()} fiches corrigées à la main gardées)."))
