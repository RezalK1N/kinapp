"""Lecture du Google Sheet « Généalogie des fam'ss (210-226) » exporté en .xlsx.

Une fiche par PG : prom's, fam's (texte d'origine + jetons), bucque, nom, prénom, blairal.
Le tableau n'a pas la même forme d'une prom's à l'autre : chaque prom's a ses colonnes,
repérées par le texte de leur en-tête dans l'ordre de la feuille (``LAYOUT``). Si une
colonne attendue manque, la lecture s'arrête avec un message clair (rien n'est importé).

Bloc 221-224 : une ligne = une fam's (colonne « Fam'ss » commune), puis bucque et nom de
chaque prom's. Quand la fam's n'avait pas de conscrit, la case contient la personne qui la
microtait et la colonne de notes qui suit la prom's dit « Microté par la X » ; dans la ligne
de X, la case dit « Microte la … » (pas une personne). « Fusion avec la X » = même personne
listée dans deux lignes : elle porte les deux fam's.
"""
import re
from dataclasses import dataclass, field

from .parse import Fams, clean_cell, display_fams, fold, parse_fams, phone

SHEET = "Feuille 1"

# (prom's, {champ: en-tête}) ; « pek » = « Nom Prénom » dans une seule case ;
# un en-tête répété (217) est pris dans l'ordre. Bloc 221-224 à part (BLOCK).
LAYOUT = [
    (210, [("fams", "Fam'ss 210"), ("bucque", "Bucque 210"), ("nom", "Nom 210"), ("prenom", "Prénom 210"),
           ("tel", "Blaireau 210")]),
    (211, [("fams", "Fam'ss 211"), ("bucque", "Bucque 211"), ("nom", "nom 211"), ("prenom", "prénom 211"),
           ("tel", "blaireau 211")]),
    (212, [("pek", "Bucque de pek's 212"), ("tel", "Blairal 212"), ("bucque", "Bucque 212"), ("fams", "Fam's 212")]),
    (213, [("fams", "Fam'ss 213"), ("bucque", "Bucque 213"), ("nom", "Nom 213"), ("prenom", "Prénom 213"),
           ("tel", "Num'ss de blairal 213")]),
    (215, [("nom", "Nom 215"), ("prenom", "Prenom 215"), ("fams", "Fam'ss 215"), ("bucque", "Bucque 215")]),
    (216, [("nom", "Nom 216"), ("prenom", "Prenom 216"), ("fams", "Fam'ss 216"), ("bucque", "Bucque 216"),
           ("tel", "Num'ss de blairal 216")]),
    (217, [("prenom", "Bucque de pek'ss 217"), ("nom", "Bucque de pek'ss 217"), ("bucque", "Bucque 217"),
           ("fams", "Fam'ss 217")]),
    (218, [("nom", "Bucque de pek'ss 218"), ("bucque", "Buque 218"), ("fams", "Fam's 218")]),
    (219, [("nom", "Bucque de pek'ss 219"), ("bucque", "Buque 219"), ("fams", "Fam's 219")]),
    (220, [("nom", "Bucque de pecks"), ("prenom", "Prénom"), ("bucque", "Bucque"), ("fams", "Fam's"),
           ("tel", "Téléphone")]),
    (225, [("nom", "Buque de pec'ss 225"), ("prenom", "Prénom"), ("fams", "Fam's 225"), ("bucque", "Bucque 225"),
           ("tel", "Tel")]),
    (226, [("nom", "Nom 226"), ("prenom", "Prénom 226"), ("bucque", "Bucque 226"), ("fams", "Fam's 226"),
           ("tel", "Num's 226")]),
]
# Bloc commun 221-224 (entre 220 et 225) : (prom's, en-tête bucque, en-tête nom).
BLOCK_FAMS = "Fam'ss"
BLOCK = [(221, "Bucque 221", "Bucque de pek'∫∫∫∫ 221"), (222, "Bucque 222", "Bucque de pek'∫∫∫ 222"),
         (223, "Bucque 223", "Bucque de pek'∫∫ 223"), (224, "Bucque 224", "Bucque de pek'∫ 224")]

MICRO_BY = re.compile(r"(?i)microt[ée]+\s+par\s+(?:la\s+)?(.+)")
MICRO_OF = re.compile(r"(?i)^microte\s+la\b")
FUSION = re.compile(r"(?i)fusion\s+avec\s+(?:la\s+)?(.+)")


class LayoutError(Exception):
    pass


@dataclass
class Row:
    proms: int
    fams: str
    parsed: Fams
    bucque: str = ""
    nom: str = ""
    prenom: str = ""
    tel: str = ""
    note: str = ""
    refs: list[str] = field(default_factory=list)  # « D12 » : cellule de la fam's, pour corriger


def _col_name(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _norm_header(h: str) -> str:
    return " ".join(h.replace("’", "'").split()).casefold()


class _Cursor:
    def __init__(self, header):
        self.header = [_norm_header(h) for h in header]
        self.pos = 0

    def find(self, text: str) -> int:
        want = _norm_header(text)
        for i in range(self.pos, len(self.header)):
            if self.header[i] == want:
                self.pos = i + 1
                return i
        raise LayoutError(f"colonne « {text} » introuvable après la colonne {_col_name(self.pos)}")


def _blank(cell: str) -> str:
    """« / », « - », « ? » = case laissée vide exprès."""
    cell = cell.strip()
    return "" if cell in {"/", "-", "?", "x", "X"} else cell


def _split_pek(text: str) -> tuple[str, str]:
    """« Alamercery Etienne » -> (nom, prénom) : le dernier mot est le prénom."""
    words = text.split()
    if len(words) < 2:
        return text, ""
    return " ".join(words[:-1]), words[-1]


def read_rows(book: dict[str, list[list[str]]]) -> tuple[list[Row], list[str]]:
    """Fiches lues + remarques (fam's illisibles, notes non comprises)."""
    if SHEET not in book:
        raise LayoutError(f"onglet « {SHEET} » introuvable (onglets : {', '.join(book)})")
    rows = book[SHEET]
    if not rows:
        raise LayoutError("onglet vide")
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    cur = _Cursor(rows[0])
    cols = {}
    for proms, fields in LAYOUT:
        if proms == 225:  # le bloc 221-224 est entre 220 et 225
            fams_col = cur.find(BLOCK_FAMS)
            block = []
            for p, hb, hn in BLOCK:
                b, n = cur.find(hb), cur.find(hn)
                block.append((p, b, n, n + 1 if n + 1 < width and not rows[0][n + 1].strip() else None))
        cols[proms] = {f: cur.find(h) for f, h in fields}

    out, notes = [], []

    def add(proms, fams_raw, ref, **kw):
        parsed = parse_fams(fams_raw)
        fams_raw = display_fams(fams_raw)
        if not parsed.ok:
            notes.append(f"{proms} {ref} : fam's « {fams_raw} » illisible ({', '.join(parsed.unknown) or 'vide'})")
        out.append(Row(proms=proms, fams=fams_raw, parsed=parsed, refs=[ref], **kw))

    for i, r in enumerate(rows[1:], start=2):
        for proms, c in cols.items():
            bucque = _blank(r[c["bucque"]])
            nom = r[c["nom"]].strip() if "nom" in c else ""
            prenom = r[c["prenom"]].strip() if "prenom" in c else ""
            if "pek" in c:
                nom, prenom = _split_pek(r[c["pek"]].strip())
            fams_raw = r[c["fams"]]
            if not (fams_raw.strip() or bucque or nom):
                continue
            add(proms, fams_raw, f"{_col_name(c['fams'])}{i}", bucque=bucque, nom=nom, prenom=prenom,
                tel=phone(r[c["tel"]]) if "tel" in c else "")
        row_fams = clean_cell(r[fams_col])
        for proms, cb, cn, cnote in block:
            bucque, pek = _blank(r[cb]), _blank(r[cn])
            note = r[cnote].strip() if cnote is not None else ""
            if not (bucque or pek) or MICRO_OF.match(bucque) or MICRO_BY.match(bucque):
                continue  # « Microte la 20 » : la personne est listée dans la ligne de la 20
            fams_raw = row_fams
            m = MICRO_BY.match(note)
            f = FUSION.match(note)
            if m:  # la personne est de la fam's X et microte celle de la ligne
                x = re.split(r"\s+et\s+(?:la\s+)?", m.group(1).strip())
                fams_raw = f"{'-'.join(x)}µ{row_fams}"
            elif f:
                fams_raw = f"{row_fams}-{f.group(1).strip()}"
            elif note:
                notes.append(f"{proms} {_col_name(cnote)}{i} : note « {note} » non comprise, ignorée")
            nom, prenom = _split_pek(pek)
            add(proms, fams_raw, f"{_col_name(fams_col)}{i}", bucque=bucque, nom=nom, prenom=prenom, note=note)
    return _merge_duplicates(out), notes


def _merge_duplicates(rows: list[Row]) -> list[Row]:
    """Même prom's et même bucque (et même nom s'il est écrit) = une seule personne : on
    réunit ses fam's (« Fusion avec la 30-97 », micro listé dans deux lignes)."""
    seen: dict[tuple, Row] = {}
    out = []
    for r in rows:
        key = (r.proms, fold(r.bucque), fold(r.nom)) if r.bucque else None
        prev = seen.get(key) if key else None
        if prev is None:
            if key:
                seen[key] = r
            out.append(r)
            continue
        for t in r.parsed.main:
            if t not in prev.parsed.main:
                prev.parsed.main.append(t)
        prev.parsed.micro = [t for t in dict.fromkeys(prev.parsed.micro + r.parsed.micro) if t not in prev.parsed.main]
        if r.fams not in prev.fams:
            prev.fams = f"{prev.fams} / {r.fams}"
        prev.tel = prev.tel or r.tel
        prev.note = "; ".join(x for x in (prev.note, r.note) if x)
        prev.refs += r.refs
    return out
