"""Moyennes par UE : notes de Lise + coefficients de l'Excel (`coefs_import`).

L'Excel nomme les évaluations à sa façon et ne connaît pas les codes de Lise. Les PG font le
lien : chacun choisit, pour ses notes, la ligne de l'Excel. Au bout de `LISE_PORTAL["VOTES"]`
votes sur un code, le choix le plus voté vaut pour tous (`EvaluationLink`) et on ne demande plus.
En cas d'égalité en tête, le vote suivant départage. En attendant, chacun voit sa moyenne avec
son propre choix (`provisional`).

Calculé à chaque affichage sur la copie chiffrée du PG : aucune note ni moyenne en base.
"""
import re
from collections import Counter, defaultdict

from django.conf import settings
from django.db import transaction

from .models import CourseUnit, Evaluation, EvaluationLink, EvaluationVote


def note_key(note: dict) -> str:
    return (note["code"] or note["title"]).strip().upper()[:150]


def _tokens(note: dict) -> set[str]:
    return set(re.split(r"[^A-Z0-9]+", note_key(note)))


def sheet_exists(sheet: str) -> bool:
    return CourseUnit.objects.filter(sheet=sheet).exists()


def cast(user, sheet: str, code: str, evaluation: Evaluation | None):
    """Enregistre (ou change) le vote, et relie le code si le compte y est."""
    with transaction.atomic():
        # Un vote à la fois par filière : deux « cinquièmes » simultanés se verraient mal.
        list(CourseUnit.objects.select_for_update().filter(sheet=sheet).order_by("pk").values_list("pk"))
        if EvaluationLink.objects.filter(sheet=sheet, note_code=code).exists():
            return
        EvaluationVote.objects.update_or_create(user=user, sheet=sheet, note_code=code,
                                                defaults={"evaluation": evaluation})
        votes = EvaluationVote.objects.filter(sheet=sheet, note_code=code)
        ranking = Counter(votes.values_list("evaluation", flat=True)).most_common()
        total, best = sum(n for _, n in ranking), ranking[0][1]
        if total < settings.LISE_PORTAL["VOTES"] or (len(ranking) > 1 and ranking[1][1] == best):
            return
        EvaluationLink.objects.create(sheet=sheet, note_code=code, evaluation_id=ranking[0][0],
                                      score=f"{best} sur {total}")
        votes.delete()  # qui a voté quoi ne sert plus


def _guess_sheet(notes: list[dict], units: dict[str, list[CourseUnit]]) -> str:
    """Filière du semestre : celle dont les codes d'UE (hors codes communs) reviennent le plus."""
    seen = Counter(u.code for us in units.values() for u in us)
    count = Counter()
    for sheet, us in units.items():
        own = {u.code for u in us if seen[u.code] == 1}
        count[sheet] = sum(bool(_tokens(n) & own) for n in notes)
    ranking = count.most_common(2)
    if not ranking or not ranking[0][1] or (len(ranking) > 1 and ranking[1][1] == ranking[0][1]):
        return ""
    return ranking[0][0]


def _mean(pairs) -> float | None:
    """Moyenne pondérée de [(valeur, coefficient)], sur ce qui a une valeur."""
    pairs = [(v, c) for v, c in pairs if v is not None]
    total = sum(c for _, c in pairs)
    return round(sum(v * c for v, c in pairs) / total, 2) if total else None


def _semester(name, notes, sheet, units, links, votes, counts) -> dict:
    out_notes, values, unsure = [], defaultdict(list), set()
    for n in notes:
        key = note_key(n)
        where = (sheet, key)
        settled = where in links
        voted = settled or where in votes
        evaluation = links.get(where) if settled else votes.get(where)
        out_notes.append({
            "key": key, "title": n["title"], "date": n["date"], "note": n["note"],
            "evaluation": evaluation, "voted": voted, "settled": settled, "votes": counts.get(where, 0),
            "ue": next((u.code for u in units if u.code in _tokens(n)), ""),
        })
        if evaluation and n["value"] is not None:
            values[evaluation].append(n["value"])
            if not settled:
                unsure.add(evaluation)
    ues, groups = [], {}
    for u in units:
        evals = []
        for e in u.evaluations.all():
            got = values.get(e.pk)  # plusieurs notes sur la même ligne (TP…) : leur moyenne
            evals.append({"id": e.pk, "name": e.name, "coef": e.coef, "provisional": e.pk in unsure,
                          "value": round(sum(got) / len(got), 2) if got else None})
        ue = {"code": u.code, "name": u.name, "group": u.group, "coef": u.coef, "evaluations": evals,
              "average": _mean((e["value"], e["coef"]) for e in evals),
              "provisional": any(e["provisional"] for e in evals),
              # Part de l'UE déjà notée. Des lignes au choix (deux modules sur trois en REPA) dépassent 1 en tout.
              "covered": min(100, round(100 * sum(e["coef"] for e in evals if e["value"] is not None)))}
        ues.append(ue)
        groups.setdefault(u.group or u.code, []).append(ue)
    return {"semester": name, "sheet": sheet, "notes": out_notes, "ues": ues,
            "groups": [{"name": g, "average": _mean((u["average"], u["coef"]) for u in us)}
                       for g, us in groups.items() if len(us) > 1]}


def compute(user, items: list[dict], chosen: dict[str, str]) -> dict:
    units = defaultdict(list)
    for u in CourseUnit.objects.prefetch_related("evaluations"):
        units[u.sheet].append(u)
    keys = {note_key(n) for n in items}
    links = {(s, c): e for s, c, e in
             EvaluationLink.objects.filter(note_code__in=keys).values_list("sheet", "note_code", "evaluation")}
    votes, counts = {}, Counter()
    for s, c, e, who in EvaluationVote.objects.filter(note_code__in=keys).values_list(
            "sheet", "note_code", "evaluation", "user"):
        counts[s, c] += 1  # le nombre seulement : voir les choix des autres fausserait le vote
        if who == user.pk:
            votes[s, c] = e
    semesters = defaultdict(list)
    for n in items:
        if note_key(n):
            semesters[n["semester"]].append(n)
    out = []
    for name in sorted(semesters, key=lambda s: int(s[1:] or 0), reverse=True):
        notes = semesters[name]
        sheet = chosen.get(name or "autre", "")
        if sheet not in units:
            sheet = _guess_sheet(notes, units)
        out.append(_semester(name, notes, sheet, units[sheet] if sheet else [], links, votes, counts))
    return {"sheets": [s for s in units if units[s]], "votes_needed": settings.LISE_PORTAL["VOTES"], "semesters": out}
