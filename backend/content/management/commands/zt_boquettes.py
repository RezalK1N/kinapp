"""Zidents de boquette depuis le Kifekoi : qui peut publier pour quelle boquette.

    manage.py zt_boquettes kifekoi.xlsx           # essai à blanc : ce qui serait fait
    manage.py zt_boquettes kifekoi.xlsx --apply   # enregistre
    manage.py zt_boquettes kifekoi.xlsx --corrections zt-corrections.txt --apply

Lit les onglets INSTITUTIONS, BOQUETTES et PASSASS (un club toutes les 4 colonnes :
rôle, nom, kgib's, tél ; nom du club en 1re ligne). Un Zident = une ligne dont le rôle
commence par Zt, Zte ou Vzt. Chaque nom est rapproché d'un compte niki (prénom + nom,
accents et casse ignorés ; sinon le numéro de téléphone, s'il n'est qu'à une personne
dans le Kifekoi et que le prénom ou le nom niki ressemble à celui du Kifekoi). Pour chaque club qui a au moins
un Zident reconnu, l'audience du groupe LDAP `team_<club>` est créée si besoin et ses
`publisher_users` remplacés par les logins trouvés. Rien n'est écrit dans niki ni dans le
LDAP. Les noms non reconnus sont listés : à corriger dans un fichier de corrections
(une ligne « Nom du Kifekoi = login niki[, autre login] », « # » = commentaire), hors du
dépôt comme le Kifekoi, pour que les corrections survivent à une nouvelle passe.

Le Kifekoi contient des données personnelles : il ne va jamais dans le dépôt.
"""
import re
import unicodedata
from difflib import SequenceMatcher
import zipfile
from collections import defaultdict
from xml.etree import ElementTree as ET

from django.core.management.base import BaseCommand, CommandError

SHEETS = ["INSTITUTIONS", "BOQUETTES", "PASSASS"]
ZT_ROLE = re.compile(r"^\s*v?zt", re.IGNORECASE)
# Groupes LDAP qui ne suivent pas team_<club> (créés avant les autres).
GROUP_ALIASES = {"guinche": "guinche", "photss": "phot_ss"}
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def read_cells(path) -> dict[str, tuple[dict[int, dict[int, str]], list[str]]]:
    """{onglet: ({ligne: {colonne (0 = A): texte}}, plages fusionnées « B2:C3 »)}, sans
    dépendance (le format xlsx est du XML zippé). Formule = dernier résultat enregistré."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        rels = {
            r.get("Id"): r.get("Target")
            for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        }
        out = {}
        for sheet in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", NS):
            target = rels[sheet.get(REL)].lstrip("/")
            target = target if target.startswith("xl/") else f"xl/{target}"
            root = ET.fromstring(z.read(target))
            rows = {}
            for row in root.iter(f"{{{NS['m']}}}row"):
                cells = {}
                for c in row.findall("m:c", NS):
                    col = _col_index(c.get("r"))
                    v = c.find("m:v", NS)
                    if c.get("t") == "s" and v is not None:
                        cells[col] = shared[int(v.text)].strip()
                    elif c.get("t") == "inlineStr":
                        cells[col] = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t")).strip()
                    elif v is not None:
                        cells[col] = (v.text or "").strip()
                rows[int(row.get("r") or len(rows) + 1)] = cells
            out[sheet.get("name")] = rows, [m.get("ref") for m in root.iter(f"{{{NS['m']}}}mergeCell")]
        return out


def read_xlsx(path) -> dict[str, list[list[str]]]:
    """{onglet: lignes de textes}."""
    return {
        name: [[cells.get(i, "") for i in range(max(cells, default=-1) + 1)] for cells in rows.values()]
        for name, (rows, _merged) in read_cells(path).items()
    }


def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def fold(text: str) -> str:
    """Sans accents ni casse ; ² devient 2."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def club_slug(name: str) -> str:
    """« Moüsse Trad'ss » -> mousse_tradss, « &K'r » -> ekr, « Gorgu & Archimède » -> gorgu_archimede."""
    s = re.sub(r"&(?=\w)", "e", fold(name))
    s = re.sub(r"['’]", "", s)
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def name_key(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", fold(name)).split())


def phone_key(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("33"):
        digits = "0" + digits[2:]
    return digits if len(digits) == 10 else ""


def looks_alike(a: str, b: str) -> bool:
    """Un mot du prénom/nom en commun, à une faute de frappe près (Lepingle/Lepeingle)."""
    return any(SequenceMatcher(None, x, y).ratio() >= 0.8 for x in a.split() for y in b.split() if len(x) > 2)


def zidents(book) -> dict[str, list[tuple[str, str, str]]]:
    """{club: [(rôle, nom, tél)]} pour les onglets des clubs."""
    out = defaultdict(list)
    for sheet in SHEETS:
        rows = book.get(sheet) or []
        if not rows:
            continue
        header = rows[0]
        for col in range(0, len(header), 4):
            club = header[col] if col < len(header) else ""
            if not club:
                continue
            for r in rows[1:]:
                role, name, _kgibs, phone = (r + [""] * 4)[col:col + 4] if col < len(r) else ("",) * 4
                if name and ZT_ROLE.match(role):
                    out[club].append((role, name, phone))
    return out


class Command(BaseCommand):
    help = "Remplit les Zidents (publieurs) des audiences de boquette depuis le Kifekoi (xlsx)."

    def add_arguments(self, parser):
        parser.add_argument("xlsx")
        parser.add_argument("--apply", action="store_true", help="Enregistrer (sinon essai à blanc).")
        parser.add_argument("--corrections", help="Fichier « Nom du Kifekoi = login » pour les noms non reconnus.")

    def handle(self, xlsx, apply, corrections=None, **opts):
        from accounts.directory import _entries
        from content.audiences import _read_ldap_groups
        from content.models import Audience

        try:
            book = read_xlsx(xlsx)
        except (OSError, zipfile.BadZipFile, KeyError) as exc:
            raise CommandError(f"Kifekoi illisible : {exc}") from exc
        clubs = zidents(book)
        if not clubs:
            raise CommandError(f"Aucun Zident trouvé (onglets attendus : {', '.join(SHEETS)}).")

        by_name, by_phone = defaultdict(set), defaultdict(list)
        for e in _entries():
            key = name_key(f"{e['first_name']} {e['last_name']}")
            by_name[key].add(e["username"])
            if phone_key(e.get("phone")):
                by_phone[phone_key(e["phone"])].append((e["username"], key))
        # Numéros recopiés pour plusieurs personnes dans le Kifekoi : inutilisables.
        names_of_phone = defaultdict(set)
        for people in clubs.values():
            for _role, name, phone in people:
                if phone_key(phone):
                    names_of_phone[phone_key(phone)].add(name_key(name))

        def by_tel(name, phone):
            tel = phone_key(phone)
            if not tel or len(names_of_phone[tel]) > 1:
                return set()
            return {u for u, niki_name in by_phone.get(tel, []) if looks_alike(name_key(name), niki_name)}

        fixes = {}
        if corrections:
            try:
                with open(corrections, encoding="utf-8") as f:
                    for line in f:
                        line = line.split("#", 1)[0].strip()
                        if "=" in line:
                            name, _, logins_txt = line.partition("=")
                            fixes[name_key(name)] = {u.strip() for u in logins_txt.split(",") if u.strip()}
            except OSError as exc:
                raise CommandError(f"Corrections illisibles : {exc}") from exc

        if not by_name:
            raise CommandError("Annuaire niki vide : impossible de rapprocher les noms.")
        groups = set(_read_ldap_groups())

        missing, changes = [], 0
        order = (Audience.objects.order_by("-order").values_list("order", flat=True).first() or 0) + 1
        for club, people in clubs.items():
            slug = club_slug(club)
            group = GROUP_ALIASES.get(slug) or f"team_{slug}"
            logins, lines = set(), []
            for role, name, phone in people:
                fixed = fixes.get(name_key(name))
                found = fixed or by_name.get(name_key(name)) or by_tel(name, phone)
                how = "correction" if fixed else "nom" if by_name.get(name_key(name)) else "tél" if found else ""
                if found:
                    logins |= found
                    lines.append(f"    {role} : {name} -> {', '.join(sorted(found))} ({how})")
                else:
                    missing.append(f"{club} : {role} {name}")
                    lines.append(f"    {role} : {name} -> ?")
            if group not in groups:
                self.stdout.write(self.style.WARNING(f"{club} : groupe LDAP {group} introuvable, ignoré."))
                continue
            if not logins:
                self.stdout.write(f"{club} ({group}) : aucun Zident reconnu.")
                self.stdout.write("\n".join(lines))
                continue
            audience = Audience.objects.filter(kind=Audience.Kind.GROUP, value__iexact=group).first()
            new = ", ".join(sorted(logins))
            if audience is None:
                action = "créée"
                audience = Audience(key=slug.replace("_", "-")[:46], label=club, kind=Audience.Kind.GROUP,
                                    value=group, order=order)
                order += 1
            elif audience.publisher_user_set() == logins:
                action = "inchangée"
            else:
                action = "mise à jour"
            self.stdout.write(f"{club} ({group}, audience {audience.key}) {action} : {new}")
            self.stdout.write("\n".join(lines))
            if action != "inchangée":
                changes += 1
                if apply:
                    audience.publisher_users = new
                    audience.save()

        if missing:
            self.stdout.write(self.style.WARNING(
                f"\n{len(missing)} Zident(s) sans compte niki reconnu (à ajouter dans /admin, Audiences) :"))
            self.stdout.write("\n".join(f"  {m}" for m in missing))
        verb = "enregistrées" if apply else "à enregistrer (relancer avec --apply)"
        self.stdout.write(self.style.SUCCESS(f"\n{changes} audience(s) {verb}."))
