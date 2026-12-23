"""Notes et absences lues dans Lise avec le compte du PG.

Contrairement à l'emploi du temps (flux iCal public, voir `lise.py`), Lise ne montre les
notes et les absences qu'une fois connecté. Il n'y a pas d'API : on ouvre une session
comme un navigateur, puis on lit les deux pages. Marche à suivre reprise de better-lise
(MIT, github.com/LouisChabanon/better-lise) ; Lise est un Aurion (JSF + PrimeFaces).

1. `POST /login` (identifiant et mot de passe ENSAM) : 302 et cookie JSESSIONID.
2. `GET /` : page d'accueil, avec le formulaire JSF (`form`, `javax.faces.ViewState`).
3. Ouvrir un sous-menu de la barre latérale (Ajax), qui révèle ses entrées.
4. Envoyer le formulaire avec l'entrée voulue : Lise répond par la page et son tableau.

LECTURE SEULE : on ne fait qu'ouvrir des pages du menu.

Les numéros des menus changent quand l'école touche à la barre latérale. On cherche donc
l'entrée par son nom (« notes », « absences ») et les numéros connus (`PAGES`) ne servent
que d'indice et de repli.

Jamais dans les journaux : identifiant, mot de passe, cookies, notes, contenu des pages.
"""
import re
import time
import unicodedata
from datetime import datetime
from urllib.parse import urljoin, urlsplit

import requests
from django.conf import settings

from . import dom

MAX_BYTES = 6_000_000
MAX_SUBMENUS = 8  # sous-menus ouverts au plus pour trouver une page


class LiseError(Exception):
    """Erreur de lecture ; le message ne contient aucune donnée personnelle."""


class BadCredentials(LiseError):
    pass


class SessionExpired(LiseError):
    pass


class Unreachable(LiseError):
    pass


class PageChanged(LiseError):
    """Lise a répondu, mais pas avec la page attendue : le code est à adapter."""


# `label` : noms d'entrée de menu acceptés, du plus au moins sûr. `submenu` / `button` :
# numéros vus dans better-lise (décembre 2026). `table` : id du tableau dans la page.
PAGES = {
    "notes": {
        "label": [r"^(mes |les )?notes$", r"\bmes notes\b", r"\bnotes\b(?! d[e'])", r"\bresultats?\b"],
        "submenu_label": r"note|resultat|scolarite",
        "submenu": "submenu_47356", "button": "5_0", "table": "form:dataTableFavori",
    },
    "absences": {
        "label": [r"^(mes |les )?absences$", r"\bmes absences\b", r"\babsences?\b"],
        "submenu_label": r"absence|assiduite|scolarite",
        "submenu": "submenu_47054", "button": "1_0", "table": "form:table",
    },
}


def _norm(value: str) -> str:
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return " ".join(plain.split())


# --- Lecture des tableaux -----------------------------------------------------------

def _date(value: str) -> str | None:
    """« 12/11/2026 » (notes) ou « 12/11/26 » (absences) -> « 2026-11-12 »."""
    m = re.match(r"(\d{1,2})/(\d{1,2})/(20\d\d|\d\d)\b", value)
    if not m:
        return None
    try:
        return datetime(int(m[3]) % 100 + 2000, int(m[2]), int(m[1])).date().isoformat()
    except ValueError:
        return None


def number(value: str) -> float | None:
    m = re.match(r"\d+(?:[.,]\d+)?", value)
    return float(m[0].replace(",", ".")) if m else None


def minutes(value: str) -> int:
    """« 2:00 », « 02h30 », « 2 h » -> minutes (0 si illisible)."""
    m = re.match(r"(\d+)\s*(?:[h:]\s*(\d{1,2})?)?", value.strip().lower())
    return int(m[1]) * 60 + int(m[2] or 0) if m else 0


def _cells(rows: list[dom.Node], count: int) -> tuple[list[list[str]], int]:
    """Cellules des lignes utiles, et nombre de lignes qu'on n'a pas su lire."""
    out, skipped = [], 0
    for tr in rows:
        if "ui-datatable-empty-message" in tr.classes:
            continue
        # En mobile, PrimeFaces répète le titre de la colonne dans chaque cellule.
        cells = [td.text(skip_class="ui-column-title") for td in tr.children
                 if isinstance(td, dom.Node) and td.tag == "td"]
        if len(cells) == 1:
            continue  # « Aucune absence. »
        if len(cells) < count or not _date(cells[0]):
            if "aucun" not in _norm(" ".join(cells)):
                skipped += 1
            continue
        out.append(cells)
    return out, skipped


def read_notes(rows: list[dom.Node]) -> dict:
    cells, skipped = _cells(rows, 4)
    items = []
    for c in cells:
        c += [""] * (7 - len(c))
        semester = re.search(r"_S(\d{1,2})(?=_|$)", c[1])
        items.append({"date": _date(c[0]), "code": c[1], "title": c[2] or c[1], "note": c[3],
                      "value": number(c[3]), "absence": c[4], "comment": c[5], "teachers": c[6],
                      "semester": f"S{int(semester[1])}" if semester else ""})
    items.sort(key=lambda n: n["date"], reverse=True)
    return {"items": items, "skipped": skipped}


def read_absences(rows: list[dom.Node]) -> dict:
    cells, skipped = _cells(rows, 5)
    items = []
    for c in cells:
        c += [""] * (7 - len(c))
        reason = _norm(c[1])
        items.append({"date": _date(c[0]), "reason": c[1], "duration": c[2], "minutes": minutes(c[2]),
                      "time": c[3], "course": c[4], "teachers": c[5], "subject": c[6],
                      # « Non excusé », « Non justifiée », ou pas de motif du tout.
                      "excused": bool(reason) and not re.match(r"non[ -]|injustifi", reason)})
    items.sort(key=lambda a: (a["date"], a["time"]), reverse=True)
    return {"items": items, "skipped": skipped,
            "minutes": sum(a["minutes"] for a in items),
            "minutes_unexcused": sum(a["minutes"] for a in items if not a["excused"])}


READERS = {"notes": read_notes, "absences": read_absences}


# --- Navigation ---------------------------------------------------------------------

def _is_login(page: dom.Node) -> bool:
    return any(n.get("type").lower() == "password" for n in page.find_all("input"))


def _fields(page: dom.Node) -> dict:
    """Champs du formulaire principal, comme un navigateur les enverrait."""
    form = page.by_id("form")
    if form is None:
        raise PageChanged("formulaire principal absent")
    out = {}
    for n in form.find_all("input", "select", "textarea"):
        name, kind = n.get("name"), n.get("type").lower()
        if not name or "disabled" in n.attrs or kind in ("submit", "button", "image", "file", "reset"):
            continue
        if kind in ("checkbox", "radio") and "checked" not in n.attrs:
            continue
        if n.tag == "select":
            options = n.find_all("option")
            chosen = next((o for o in options if "selected" in o.attrs), options[0] if options else None)
            if chosen is not None:
                out[name] = chosen.attrs.get("value", chosen.text()) or ""
        elif n.tag == "textarea":
            out[name] = n.text()
        else:
            out[name] = n.get("value")
    out.setdefault("form", "form")
    if not out.get("javax.faces.ViewState"):
        raise PageChanged("ViewState absent")
    return out


def _updates(xml: str) -> dict[str, str]:
    """Morceaux de page d'une réponse Ajax PrimeFaces, par identifiant."""
    return dict(re.findall(r'<update id="([^"]+)">\s*<!\[CDATA\[(.*?)\]\]>\s*</update>', xml, re.DOTALL))


def _menu_entries(page: dom.Node) -> list[tuple[str, str]]:
    """Entrées cliquables de la barre latérale : (nom, numéro)."""
    out = []
    for a in page.find_all("a"):
        m = re.search(r"""form:sidebar_menuid['"]?\s*[:,]\s*['"]([\w-]+)['"]""", a.get("onclick"))
        if m:
            out.append((a.text(), m[1]))
    return out


def _submenus(page: dom.Node) -> list[tuple[str, str]]:
    """Sous-menus de la barre latérale : (nom, identifiant « submenu_123 »)."""
    out = []
    for li in page.find_all("li"):
        ident = next((c for c in li.classes if re.fullmatch(r"submenu_\d+", c)), None)
        if ident:
            link = next(iter(li.find_all("a")), li)
            out.append((link.text(), ident))
    return out


def _best(entries: list[tuple[str, str]], patterns: list[str]) -> str | None:
    for pattern in patterns:
        for label, ident in entries:
            if re.search(pattern, _norm(label)):
                return ident
    return None


class Client:
    """Une session Lise. `cookies` : celle d'une lecture précédente, si elle vit encore."""

    def __init__(self, cookies: dict | None = None):
        conf = settings.LISE_PORTAL
        self.base = conf["URL"] + "/"
        self.timeout = conf["TIMEOUT"]
        self.deadline = time.monotonic() + conf["DEADLINE"]
        self.http = requests.Session()
        self.http.headers.update({"User-Agent": "Mozilla/5.0 (compatible; Kinapp)", "Accept-Language": "fr-FR,fr;q=0.9"})
        for name, value in (cookies or {}).items():
            self.http.cookies.set(name, value, domain=urlsplit(self.base).hostname, path="/")

    def close(self):
        self.http.close()

    def cookies(self) -> dict:
        return {c.name: c.value for c in self.http.cookies}

    def _send(self, method: str, url: str, **kwargs) -> requests.Response:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise Unreachable("trop lent")
        try:
            r = self.http.request(method, url, timeout=min(self.timeout, left), allow_redirects=False,
                                  stream=True, **kwargs)
            body, size = [], 0
            for chunk in r.iter_content(65536):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise PageChanged("réponse trop lourde")
                if time.monotonic() > self.deadline:
                    raise Unreachable("trop lent")
                body.append(chunk)
            r._content = b"".join(body)
        except requests.RequestException as e:
            raise Unreachable(type(e).__name__) from None
        if r.status_code >= 500 or r.status_code == 429:
            raise Unreachable(f"HTTP {r.status_code}")
        return r

    def _inside(self, url: str) -> bool:
        """On ne parle qu'à Lise : jamais de cookie ni de formulaire vers un autre site."""
        a, b = urlsplit(url), urlsplit(self.base)
        return (a.scheme, a.netloc) == (b.scheme, b.netloc)

    def _open(self, method: str, url: str, **kwargs) -> tuple[dom.Node, str, str]:
        """Page ouverte, redirections suivies à la main : (arbre, texte, adresse)."""
        r = self._send(method, url, **kwargs)
        for _ in range(5):
            if r.status_code not in (301, 302, 303, 307, 308):
                break
            url = urljoin(url, r.headers.get("Location", ""))
            # Session finie : Lise renvoie vers le serveur de connexion de l'école.
            if not self._inside(url) or "/Login" in url:
                raise SessionExpired("redirigé vers la connexion")
            r = self._send("GET", url)
        if r.status_code in (401, 403):
            raise SessionExpired(f"HTTP {r.status_code}")
        if r.status_code != 200:
            raise PageChanged(f"HTTP {r.status_code}")
        text = r.content.decode("utf-8", errors="replace")
        page = dom.parse(text)
        if _is_login(page):
            raise SessionExpired("page de connexion")
        return page, text, url

    def login(self, username: str, password: str):
        self.http.cookies.clear()
        r = self._send("POST", self.base + "login",
                       data={"username": username, "password": password, "j_idt28": ""})
        if r.status_code in (401, 403):
            raise BadCredentials("refusé")
        if r.status_code == 200:
            if _is_login(dom.parse(r.content.decode("utf-8", errors="replace"))):
                raise BadCredentials("refusé")
            raise PageChanged("connexion : réponse inattendue")
        if r.status_code not in (302, 303):
            raise PageChanged(f"connexion : HTTP {r.status_code}")
        try:
            self._open("GET", self.base)  # la redirection seule ne prouve rien
        except SessionExpired:
            raise BadCredentials("refusé") from None

    def _action(self, page: dom.Node, url: str) -> str:
        form = page.by_id("form")
        target = urljoin(url, form.get("action") if form else "")
        if not self._inside(target):
            raise PageChanged("formulaire vers un autre site")
        return target

    def _ajax(self, url: str, data: dict, referer: str) -> str:
        r = self._send("POST", url, data={**data, "javax.faces.partial.ajax": "true"},
                       headers={"Faces-Request": "partial/ajax", "X-Requested-With": "XMLHttpRequest",
                                "Accept": "application/xml, text/xml, */*; q=0.01", "Referer": referer})
        text = r.content.decode("utf-8", errors="replace")
        if r.status_code != 200 or "<partial-response" not in text:
            raise PageChanged("réponse Ajax inattendue")
        if "<redirect" in text:  # ViewState ou session expirés
            raise SessionExpired("Ajax redirigé")
        return text

    def _find_entry(self, page, text, url, fields, conf) -> tuple[str, bool]:
        """Numéro de l'entrée de menu ; True si trouvée par son nom."""
        entry = _best(_menu_entries(page), conf["label"])
        if entry:
            return entry, True
        m = re.search(r"""chargerSousMenu\s*=\s*function\s*\(\)\s*\{\s*PrimeFaces\.ab\(\{\s*s:\s*['"]([^'"]+)""", text)
        source = m[1] if m else "form:j_idt52"
        menus = _submenus(page)
        # Le sous-menu connu d'abord, puis ceux dont le nom colle, puis les autres.
        menus.sort(key=lambda x: (x[1] != conf["submenu"], not re.search(conf["submenu_label"], _norm(x[0]))))
        if not any(ident == conf["submenu"] for _, ident in menus):
            menus.append(("", conf["submenu"]))
        for _, ident in menus[:MAX_SUBMENUS]:
            xml = self._ajax(self._action(page, url), {
                **fields, "javax.faces.source": source, "javax.faces.partial.execute": source,
                "javax.faces.partial.render": "form:sidebar", source: source,
                "webscolaapp.Sidebar.ID_SUBMENU": ident}, url)
            for update_id, html in _updates(xml).items():
                if "ViewState" in update_id:
                    fields["javax.faces.ViewState"] = html.strip()
                    continue
                entry = _best(_menu_entries(dom.parse(html)), conf["label"])
                if entry:
                    return entry, True
        return conf["button"], False

    def _all_rows(self, page, text, url, table: str) -> tuple[list[dom.Node], bool]:
        """Lignes du tableau, pages suivantes comprises ; False s'il en manque."""
        body = page.by_id(f"{table}_data")
        if body is None:
            raise PageChanged(f"tableau {table} absent")
        rows = [n for n in body.children if isinstance(n, dom.Node) and n.tag == "tr"]
        config = re.search(rf"""id:\s*['"]{re.escape(table)}['"].*?</script>""", text, re.DOTALL)
        total = re.search(r"rowCount:\s*(\d+)", config[0]) if config else None
        total = int(total[1]) if total else len(rows)
        if total <= len(rows):
            return rows, True
        try:
            xml = self._ajax(self._action(page, url), {
                **_fields(page), "javax.faces.source": table, "javax.faces.partial.execute": table,
                "javax.faces.partial.render": table, table: table, f"{table}_pagination": "true",
                f"{table}_first": "0", f"{table}_rows": str(min(total, 1000)),
                f"{table}_skipChildren": "true", f"{table}_encodeFeature": "true"}, url)
        except LiseError:
            return rows, False  # mieux vaut la première page que rien, l'écran le dit
        more = dom.parse(f"<table>{_updates(xml).get(table, '')}</table>").find_all("tr")
        if len(more) > len(rows):
            rows = more
        return rows, len(rows) >= total

    def read(self, kind: str) -> dict:
        """Contenu de la page « notes » ou « absences »."""
        conf = PAGES[kind]
        page, text, url = self._open("GET", self.base)
        fields = _fields(page)
        entry, by_name = self._find_entry(page, text, url, fields, conf)
        page, text, url = self._open("POST", self._action(page, url), headers={"Referer": url}, data={
            **fields, "form:sidebar": "form:sidebar", "form:sidebar_menuid": entry})
        try:
            rows, complete = self._all_rows(page, text, url, conf["table"])
        except PageChanged as e:
            raise PageChanged(f"{kind} : {e} (entrée {'trouvée' if by_name else 'devinée'})") from None
        return {**READERS[kind](rows), "complete": complete}
