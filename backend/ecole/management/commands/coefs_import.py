"""Importe l'Excel des coefficients (« Calcul des notes 2A »), essai à blanc par défaut.

    python manage.py coefs_import calcul-des-notes.xlsx [--apply]

Un onglet = une filière (GIE, GIM). Forme lue, dans chaque onglet :
- le premier tableau donne les UE : une ligne « Coefficient », au-dessus le nom de l'UE, au-dessus
  son code (« MDSA »), au-dessus son bloc (« UEF ») ;
- puis un tableau par UE : le code en titre, le nom des évaluations, une ligne « Coefficient ».
  Plusieurs colonnes TOTAL = sous-parties, dont le poids est écrit sous leur TOTAL.
Une UE sans tableau (projet, langues) reçoit une seule évaluation, « Note ».

Une UE ou une évaluation déjà là est mise à jour, ses votes sont gardés ; une ligne disparue de
l'Excel est retirée avec ses votes. Les autres onglets déjà importés ne bougent pas.
Les notes écrites dans le fichier ne sont pas lues. Le fichier ne va jamais dans le dépôt : il
nomme des enseignants.
"""
import re
import zipfile

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from content.management.commands.zt_boquettes import _col_index, read_cells
from ecole.lise import _norm
from ecole.models import CourseUnit, Evaluation


def _number(text: str) -> float | None:
    try:
        n = float(text.replace(",", "."))
        return n if 0 < n < 1000 else None
    except ValueError:
        return None


class Grid:
    def __init__(self, rows: dict, merged: list[str]):
        self.rows, self.origin = rows, {}
        for ref in merged:
            (c1, r1), (c2, r2) = [(_col_index(p), int(re.sub(r"\D", "", p))) for p in ref.split(":")]
            for r in range(r1, r2 + 1):
                for c in range(c1, c2 + 1):
                    self.origin[r, c] = (r1, c1)

    def raw(self, r: int, c: int) -> str:
        return " ".join(self.rows.get(r, {}).get(c, "").split())

    def text(self, r: int, c: int) -> str:
        """Texte affiché : une cellule fusionnée vaut celle d'en haut à gauche."""
        return self.raw(*self.origin.get((r, c), (r, c)))


def _tables(grid: Grid) -> list[tuple[int, int, int]]:
    """(ligne, première colonne, colonne de fin exclue) de chaque ligne « Coefficient »."""
    out = []
    for r in sorted(grid.rows):
        labels = [c for c in sorted(grid.rows[r]) if _norm(grid.raw(r, c)).startswith("coefficient")]
        ends = labels[1:] + [max(grid.rows[r], default=0) + 1]
        out += [(r, c + 1, end) for c, end in zip(labels, ends)]
    return out


def _evaluations(grid: Grid, table: tuple[int, int, int], codes: set[str]) -> dict[str, list[dict]]:
    """{code d'UE: évaluations} d'un tableau ; le titre est la ligne au-dessus qui porte un code."""
    r, start, end = table
    top = next((t for t in range(r - 1, max(0, r - 7), -1)
                if any(grid.raw(t, c) in codes for c in range(start, end))), None)
    if top is None:
        return {}
    code = next(grid.raw(top, c) for c in range(start, end) if grid.raw(top, c) in codes)
    parts, current = [], []  # [(évaluations, poids de la partie)]
    for c in range(start, end):
        words = list(dict.fromkeys(filter(None, (grid.text(h, c) for h in range(top + 1, r)))))
        coef = _number(grid.raw(r, c))
        if any(_norm(w).startswith("total") for w in words):
            if current:
                parts.append((current, coef))
                current = []
        elif coef and words:
            current.append({"name": " · ".join(words), "coef": coef})
    if current:
        parts.append((current, None))
    out = []
    for evals, weight in parts:
        for e in evals:
            share = e["coef"] * (weight or 1) if len(parts) > 1 else e["coef"]
            out.append({"name": e["name"], "coef": round(share, 4)})
    for i, e in enumerate(out):  # deux colonnes de même nom
        same = sum(o["name"] == e["name"] for o in out[:i])
        if same:
            e["name"] += f" ({same + 1})"
    return {code: out}


def read_sheet(rows: dict, merged: list[str]) -> list[dict]:
    """UE d'un onglet, avec leurs évaluations. Lève ValueError si la forme n'est pas reconnue."""
    grid = Grid(rows, merged)
    tables = _tables(grid)
    if not tables:
        raise ValueError("aucune ligne « Coefficient »")
    r, start, end = tables[0]
    units = []
    for c in range(start, end):
        code, coef = grid.raw(r - 2, c), _number(grid.raw(r, c))
        if code and coef:
            units.append({"code": code.upper(), "name": grid.text(r - 1, c).rstrip(" .") or code, "group": grid.text(r - 3, c),
                          "coef": coef, "evaluations": []})
    if not units:
        raise ValueError("aucun code d'UE au-dessus de la première ligne « Coefficient »")
    found = {}
    for table in tables[1:]:
        for code, evals in _evaluations(grid, table, {u["code"] for u in units}).items():
            if code in found:
                raise ValueError(f"deux tableaux pour l'UE {code}")
            found[code] = evals
    for u in units:
        u["evaluations"] = found.get(u["code"]) or [{"name": "Note", "coef": 1}]
    return units


def save(sheet: str, units: list[dict]):
    for i, u in enumerate(units):
        unit, _ = CourseUnit.objects.update_or_create(sheet=sheet, code=u["code"], defaults={
            "name": u["name"], "group": u["group"], "coef": u["coef"], "order": i})
        for j, e in enumerate(u["evaluations"]):
            Evaluation.objects.update_or_create(unit=unit, name=e["name"], defaults={"coef": e["coef"], "order": j})
        unit.evaluations.exclude(name__in=[e["name"] for e in u["evaluations"]]).delete()
    CourseUnit.objects.filter(sheet=sheet).exclude(code__in=[u["code"] for u in units]).delete()


class Command(BaseCommand):
    help = "Importe les coefficients des évaluations (essai à blanc sans --apply)."

    def add_arguments(self, parser):
        parser.add_argument("fichier")
        parser.add_argument("--apply", action="store_true", help="écrire dans la base Kinapp")

    def handle(self, fichier, apply, **opts):
        try:
            sheets = {}
            for name, (rows, merged) in read_cells(fichier).items():
                try:
                    sheets[name.strip()] = read_sheet(rows, merged)
                except ValueError as e:
                    self.stdout.write(f"ONGLET IGNORÉ {name} : {e}")
        except (OSError, zipfile.BadZipFile, KeyError) as e:
            raise CommandError(f"Lecture impossible : {e}")
        for name, units in sheets.items():
            self.stdout.write(f"== {name}")
            for u in units:
                total = sum(e["coef"] for e in u["evaluations"])
                odd = "" if abs(total - 1) < 0.01 else f"  <- total {total:.4g} au lieu de 1"
                self.stdout.write(f"{u['group'] or '-':5} {u['code']:7} coef {u['coef']:g}  {u['name']}{odd}")
                for e in u["evaluations"]:
                    self.stdout.write(f"        {e['coef']:<7g} {e['name']}")
            old = Evaluation.objects.filter(unit__sheet=name).select_related("unit")
            new = {(u["code"], e["name"]) for u in units for e in u["evaluations"]}
            for e in old:
                if (e.unit.code, e.name) not in new:
                    self.stdout.write(f"RETIRÉE avec ses votes : {e}")
        if apply:
            with transaction.atomic():
                for name, units in sheets.items():
                    save(name, units)
        self.stdout.write(f"{len(sheets)} filière(s) {'enregistrée(s)' if apply else 'lue(s) (essai à blanc, ajoute --apply)'}.")
