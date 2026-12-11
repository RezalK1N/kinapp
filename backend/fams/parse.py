"""Lecture des fam's écrites à la main dans le tableau « Généalogie des fam'ss ».

Une fam's se lit comme une liste de numéros (« jetons ») :
- « 46-77 », « 71*83 », « 30-97-179 » : fam's composée, tous les numéros sont la fam's du PG ;
- « 127µ20 » : 127 « microte » la 20 (aucun conscrit n'a eu la 20 cette année-là) ;
  127 est sa fam's (``main``), 20 une fam's qu'il porte en plus (``micro``).
Écritures vues dans le tableau et ramenées à ces deux formes :
µ, μ, u, ù, mic, micro, « m84 », _ (bloc 221-224), exposants et indices (« 31³³ », « 184₁₄₁ »),
espaces entre deux groupes (« 36-180 120-183 ») = micro ; - * x / = composée ;
« 68+1 » = 69 et « 7+62+53 (122) » = 122 (jeux de mots) ; « 16+ » = jeton à part « 16p » ;
suffixes ajoutés au fil des années ignorés : « 86cl* », « 164tt », « 131ch » = 86, 164, 131
(Rézal, 2026-12-11) ; mais « 16+ » est une autre fam's que la 16 (jeton « 16p ») ;
chiffres romains (« XLVI » = 46) ; flèches, « π », point final ignorés ; « 2/13/2012 » = « 2-13 »
(le tableur l'avait pris pour une date) ; « 1.0 » = « 1 ».
Entre accolades ou parenthèses, la description détaillée prime : « 139{139µ6} », « 36 (36-180µ23) ».
"""
import re
import unicodedata
from dataclasses import dataclass, field

SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
SUFFIXES = ("tt", "cl", "ch", "li", "me", "bo")
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
ROMAN_TYPOS = {"XVLI": "XLVI"}
TOKEN = re.compile(r"^\d+p?$")


@dataclass
class Fams:
    main: list[str] = field(default_factory=list)
    micro: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.main) and not self.unknown

    @property
    def tokens(self) -> set[str]:
        return set(self.main) | set(self.micro)


def clean_cell(raw: str) -> str:
    """Valeur du tableur telle qu'à l'écran : « 1.0 » -> « 1 », « 2/13/2012 » -> « 2-13 »."""
    s = (raw or "").strip()
    if re.fullmatch(r"\d+\.0", s):
        return s[:-2]
    m = re.fullmatch(r"(\d{1,3})/(\d{1,3})/\d{4}", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return s


def _roman(word: str) -> str:
    word = ROMAN_TYPOS.get(word, word)
    total, prev = 0, 0
    for ch in reversed(word):
        v = ROMAN[ch]
        total += -v if v < prev else v
        prev = max(prev, v)
    return str(total)


def _normalize(s: str) -> str:
    s = s.replace("μ", "µ").replace("ù", "µ")
    s = re.sub(r"µ\s*²", "µ", s)  # « µ²40 » : micro de micro, même chose ici
    # Exposants / indices collés à un numéro : « 31³³ », « 184₁₄₁ » = micro.
    s = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+", lambda m: "µ" + m.group().translate(SUP), s)
    s = re.sub(r"[₀₁₂₃₄₅₆₇₈₉]+", lambda m: "µ" + m.group().translate(SUB), s)
    s = re.sub(r"(?i)fl[eè]che", "", s)
    s = re.sub(r"->|→|➡️|➡|>|π|️", "", s)
    s = re.sub(r"(?i)(\d)\s*(" + "|".join(SUFFIXES) + r")\*?(?![a-z])", r"\1", s)
    # Après les suffixes : « 81 CL* » ne doit pas devenir 81-150.
    s = re.sub(r"(?<![a-z])[IVXLC]{2,}\b", lambda m: _roman(m.group()), s)
    s = re.sub(r"(?i)(\d)\s*(?:micro|mic|m|u)\s*(?=\d)", r"\1µ", s)
    s = s.replace("_", "µ")
    s = re.sub(r"(\d)\s*\+(?=\s*(?:-|$))", r"\1p", s)  # « 16+ » : fam's à part
    s = re.sub(r"(\d)\s*[*x/]\s*(?=\d)", r"\1-", s)
    s = re.sub(r"\s*([-µ+])\s*", r"\1", s.strip().rstrip("."))
    s = re.sub(r"(?<=[0-9a-z])\s+(?=\d)", "µ", s)  # « 36-180 120-183 » : groupes = micro
    return s


def _group_tokens(group: str, out: list[str], unknown: list[str]):
    pun = re.fullmatch(r"\d+(?:\+\d+)+", group)
    if pun:  # « 68+1 » = 69 : jeu de mots sur le numéro
        out.append(str(sum(int(x) for x in group.split("+"))))
        return
    for part in re.split(r"[-+]", group):
        if not part:
            continue
        part = part.lower()
        if TOKEN.match(part):
            tok = part.lstrip("0") or "0"
            if tok not in out:
                out.append(tok)
        else:
            unknown.append(part)


def _parse_flat(s: str) -> Fams:
    f = Fams()
    s = _normalize(s)
    if not s:
        return f
    groups = s.split("µ")
    _group_tokens(groups[0], f.main, f.unknown)
    for g in groups[1:]:
        _group_tokens(g, f.micro, f.unknown)
    f.micro = [t for t in f.micro if t not in f.main]
    return f


def display_fams(raw: str) -> str:
    """Fam's telle qu'affichée : le texte du tableau, sauf une addition suivie du numéro
    (« 7+62+53 (122) ») qui s'affiche « 122 ». « 68+1 » reste « 68+1 » (Rézal)."""
    s = clean_cell(raw)
    m = re.fullmatch(r"\d+(?:\s*\+\s*\d+)+\s*[({]\s*(\d+)\s*[)}]", s)
    return m.group(1) if m else s


def parse_fams(raw: str) -> Fams:
    s = clean_cell(raw)
    inner = re.findall(r"[{(]([^{}()]*)[})]", s)
    if inner:
        detailed = _parse_flat(" ".join(inner) if len(inner) > 1 else inner[0])
        if detailed.ok:
            return detailed
        s = re.sub(r"[{(][^{}()]*[})]", " ", s)
    return _parse_flat(s)


def fold(text: str) -> str:
    """Sans accents, casse ni ponctuation : sert à rapprocher les noms."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def phone(raw: str) -> str:
    """« 6.12345678E8 », « 612345678 », « +33612345678 », « 06 12 34 56 78 » -> « 06 12 34 56 78 ».
    Illisible = chaîne vide."""
    s = (raw or "").strip()
    if re.fullmatch(r"\d(\.\d+)?[eE]\d+", s):
        s = str(int(float(s)))
    digits = re.sub(r"\D", "", s)
    if digits.startswith("33") and len(digits) == 11:
        digits = "0" + digits[2:]
    if len(digits) == 9 and digits[0] in "67":
        digits = "0" + digits
    if len(digits) != 10 or not digits.startswith("0"):
        return ""
    return " ".join(digits[i:i + 2] for i in range(0, 10, 2))
