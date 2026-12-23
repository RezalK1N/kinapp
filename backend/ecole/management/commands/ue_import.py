"""Importe les UE et leur nombre d'heures depuis un Excel ou un CSV (essai à blanc par défaut).

    python manage.py ue_import heures.xlsx [--onglet NOM] [--apply]

Colonnes reconnues à leur titre : nom (« UE », « matière », « module », « nom », « intitulé »),
heures (« heures », « total », « volume », « FFP »), et si elles existent code, semestre,
mots-clés. Une UE déjà là (même nom et même semestre) est mise à jour ; rien n'est supprimé.
"""
import csv
import zipfile
from decimal import Decimal, InvalidOperation

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from content.management.commands.zt_boquettes import read_xlsx
from ecole.lise import _norm
from ecole.models import Subject

# Ordre de recherche : « code UE » doit donner le code, pas le nom.
COLUMNS = {
    "code": ("code",),
    "semester": ("semestre", "semester"),
    "keywords": ("mots cles", "mot cle", "keywords"),
    "hours": ("heures", "heure", "total", "volume", "ffp", "nb h"),
    "name": ("intitule", "nom", "matiere", "module", "ue", "name"),
}


def _columns(row: list[str]) -> dict:
    out = {}
    for field, words in COLUMNS.items():
        for word in words:
            i = next((i for i, c in enumerate(row) if i not in out.values() and f" {word} " in f" {_norm(c)} "), None)
            if i is not None:
                out[field] = i
                break
    return out


def _hours(value: str) -> Decimal | None:
    try:
        n = Decimal(value.lower().replace("h", "").replace(",", ".").strip())
        return round(n, 2) if n.is_finite() and 0 < n < 10000 else None
    except InvalidOperation:
        return None


def read_rows(rows: list[list[str]]) -> tuple[list[dict], list[str]]:
    """(UE lues, lignes ignorées). Lève ValueError sans ligne de titres reconnue."""
    for start, row in enumerate(rows):
        cols = _columns(row)
        if "name" in cols and "hours" in cols:
            break
    else:
        raise ValueError("aucune ligne de titres avec un nom d'UE et un nombre d'heures")
    found, ignored = {}, []
    for n, row in enumerate(rows[start + 1:], start + 2):
        cell = {f: (row[i].strip() if i < len(row) else "") for f, i in cols.items()}
        if not any(cell.values()):
            continue
        hours = _hours(cell["hours"])
        too_long = any(len(cell.get(f, "")) > Subject._meta.get_field(f).max_length for f in cell if f != "hours")
        key = (cell["name"], cell.get("semester", ""))
        if not cell["name"] or hours is None or too_long or key in found:
            ignored.append(f"ligne {n} : {' | '.join(row)[:100]}" + (" (en double)" if key in found else ""))
            continue
        found[key] = {**cell, "hours": hours}
    return list(found.values()), ignored


class Command(BaseCommand):
    help = "Importe les UE et leur nombre d'heures (essai à blanc sans --apply)."

    def add_arguments(self, parser):
        parser.add_argument("fichier")
        parser.add_argument("--onglet", help="onglet de l'Excel (le premier par défaut)")
        parser.add_argument("--apply", action="store_true", help="écrire dans la base Kinapp")

    def handle(self, fichier, onglet, apply, **opts):
        try:
            if fichier.lower().endswith(".csv"):
                with open(fichier, encoding="utf-8-sig", newline="") as f:
                    text = f.read()
                rows = list(csv.reader(text.splitlines(), delimiter=";" if text.count(";") > text.count(",") else ","))
            else:
                sheets = read_xlsx(fichier)
                if onglet and onglet not in sheets:
                    raise ValueError(f"onglets disponibles : {', '.join(sheets)}")
                rows = sheets[onglet or next(iter(sheets))]
            found, ignored = read_rows(rows)
        except (OSError, zipfile.BadZipFile, KeyError, ValueError) as e:
            raise CommandError(f"Lecture impossible : {e}")
        for u in found:
            self.stdout.write(f"{u.get('semester') or '-':6} {u.get('code') or '-':8} {u['hours']:>7} h  {u['name']}")
        for line in ignored:
            self.stdout.write(f"IGNORÉE {line}")
        if apply:
            with transaction.atomic():
                for u in found:
                    rest = {k: v for k, v in u.items() if k not in ("name", "semester")}
                    Subject.objects.update_or_create(name=u["name"], semester=u.get("semester", ""), defaults=rest)
        self.stdout.write(f"{len(found)} UE {'enregistrées' if apply else 'lues (essai à blanc, ajoute --apply)'}, "
                          f"{len(ignored)} ligne(s) ignorée(s).")
