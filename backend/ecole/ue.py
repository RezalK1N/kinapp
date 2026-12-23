"""Rattachement des notes et des absences de Lise aux UE (`models.Subject`).

- Note : le code de Lise contient celui de l'UE, après le semestre (`FITE_S7_MDSA_DS1` ->
  « MDSA », forme vue dans better-lise).
- Absence : Lise ne donne aucun code, seulement le nom du cours (« UEI Réaliser-Système » =
  RESA) et une « matière » qui n'est que le bloc (« UE Ingénierie »). On cherche le code, le nom
  ou les mots-clés de l'UE dedans. Le même nom sert en 1A et en 2A (RESI, RESA) : l'année du PG
  vient des codes de son emploi du temps, sinon de son identifiant Lise ; S7 ou S8, de la date.
  Deux UE possibles = aucune : mieux vaut « total inconnu » qu'un faux pourcentage.

Calculé à chaque affichage : une UE corrigée dans /admin s'applique tout de suite.
"""
import re
from collections import Counter
from datetime import date

from django.conf import settings

from . import lise
from .lise import _norm
from .models import Subject

SEMESTER = re.compile(r"\b(S\d{1,2}|GI[EM]\d)\b", re.IGNORECASE)


def note_ue(code: str) -> str:
    m = re.search(r"(?:^|_)S\d{1,2}_([A-Z0-9]+)", code.upper())
    return m[1] if m else ""


def with_notes(page: dict, lise_id: str = "") -> dict:
    names = {s.code.upper(): s.name for s in Subject.objects.exclude(code="")}
    items = []
    for n in page["items"]:
        ue = note_ue(n["code"])
        items.append({**n, "ue": ue, "ue_name": names.get(ue, "")})
    return {**page, "items": items}


def _has(words: str, text: str) -> bool:
    return bool(words) and re.search(rf"\b{re.escape(words)}\b", text) is not None


def _other_semester(semester: str, text: str) -> bool:
    """Le cours nomme un autre semestre de la même famille (GIM1 / GIM2, S7 / S8)."""
    semester = _norm(semester)
    family = semester[:1]
    seen = [m.lower() for m in SEMESTER.findall(text) if m[:1].lower() == family]
    return bool(SEMESTER.fullmatch(semester) and seen and semester not in seen)


def _school_year(day: date) -> int:
    return day.year if day.month >= 8 else day.year - 1


def _year_of(semester: str) -> int | None:
    """Année d'études : GIE2, S7, S8 -> 2."""
    m = re.fullmatch(r"(s|gi[em])(\d{1,2})", _norm(semester))
    return None if not m else (int(m[2]) - 3) // 2 if m[1] == "s" else int(m[2])


def entry_year(lise_id: str) -> int | None:
    """Année scolaire où le PG était (ou aurait été) en 1A. L'emploi du temps d'abord : un admis
    en 2A ou un redoublant n'a pas l'année de son identifiant."""
    seen = Counter()
    for e in lise.get_events(lise_id)["events"] if lise.valid_id(lise_id) else []:
        if year := _year_of(e.get("semester", "")):
            seen[_school_year(date.fromisoformat(e["start"][:10])) - year + 1] += 1
    if seen:
        return seen.most_common(1)[0][0]
    return int(lise_id[:4]) if lise.valid_id(lise_id) else None


def _fits(s: Subject, day: date | None, entry: int | None) -> bool:
    """L'UE est bien de l'année d'études du PG ce jour-là, et du bon semestre (S7 : août à janvier)."""
    year = _year_of(s.semester)
    if day is None or year is None:
        return True
    if entry is not None and year != _school_year(day) - entry + 1:
        return False
    m = re.fullmatch(r"s(\d{1,2})", _norm(s.semester))
    return not m or (int(m[1]) % 2 == 1) == (day.month >= 8 or day.month == 1)


def match(absence: dict, subjects: list[Subject], entry: int | None = None) -> Subject | None:
    text = _norm(f"{absence['course']} {absence['subject']}")
    day = date.fromisoformat(absence["date"]) if absence.get("date") else None
    # Un semestre écrit dans le cours l'emporte sur la date.
    subjects = [s for s in subjects if not _other_semester(s.semester, text)
                and (_has(_norm(s.semester), text) or _fits(s, day, entry))]
    levels = (
        lambda s: _has(_norm(s.code), text),
        lambda s: _norm(s.name) == _norm(absence["subject"]),
        lambda s: _has(_norm(s.name), text)
        or (bool(s.keyword_list) and all(_norm(k) in text for k in s.keyword_list)),
    )
    for level in levels:  # du plus sûr au moins sûr
        found = [s for s in subjects if level(s)]
        if not found:
            continue
        # Même matière sur plusieurs semestres : celui que Lise écrit dans le cours.
        same = [s for s in found if s.semester and _has(_norm(s.semester), text)]
        found = same or found
        return found[0] if len(found) == 1 else None
    return None


def with_absences(page: dict, lise_id: str = "") -> dict:
    """Ajoute `ue` à chaque absence et `ues` : heures par UE, part du total, heures restantes."""
    subjects = list(Subject.objects.all())
    percent = settings.LISE_PORTAL["ABSENCE_LIMIT_PERCENT"]
    entry = entry_year(lise_id) if page["items"] else None
    groups, items = {}, []
    for a in page["items"]:
        s = match(a, subjects, entry)
        if s:
            key, code, name, semester, total = f"ue-{s.pk}", s.code, s.name, s.semester, round(s.hours * 60)
        else:
            code, name = "", a["course"] or a["subject"] or "Sans matière"
            m = SEMESTER.search(_norm(a["course"]))
            semester, total = m[1].upper() if m else "", None
            key = f"{_norm(name)}|{semester}"
        g = groups.setdefault(key, {"key": key, "code": code, "name": name, "semester": semester, "total": total,
                                    "minutes": 0, "minutes_unexcused": 0, "certain": True})
        g["minutes"] += a["minutes"]
        if not a["excused"]:
            g["minutes_unexcused"] += a["minutes"]
        if not a["minutes"]:
            g["certain"] = False  # durée illisible : le compte est trop bas
        items.append({**a, "ue": key, "ue_code": code})
    whole = page["complete"] and not page["skipped"]
    for g in groups.values():
        certain = g.pop("certain") and whole
        g["percent"] = round(100 * g["minutes_unexcused"] / g["total"], 1) if g["total"] else None
        # Minutes encore possibles avant la limite (négatif = dépassée) ; None si on n'est pas sûr.
        g["left"] = g["total"] * percent // 100 - g["minutes_unexcused"] if g["total"] and certain else None
    return {**page, "items": items, "ues": list(groups.values()), "limit_percent": percent}


DECORATE = {"notes": with_notes, "absences": with_absences}
