"""Onglet Machines : état des machines à laver, lu sur la page du site machines.

LECTURE SEULE : un simple GET sur la page publique, jamais rien d'autre. Il n'y a pas
d'API connue : on lit le HTML (index.php, rendu côté serveur, Semantic UI) de façon
tolérante. Si la page change de forme ou ne répond pas, on renvoie un état
« indisponible » propre, jamais une erreur.

La page n'est lue qu'une fois par `MACHINES["TTL"]` secondes (par processus), quelle
que soit l'affluence : le résultat, bon ou en échec, est mis en cache.

Dépendance à surveiller : ce module dépend du texte de la page (« Machine à laver A »,
« disponible », « en cours », « se terminera vers : 8h53 »). La vraie source de
données (capteur, BDD…) reste à trouver.
"""
import logging
import re
import threading
import unicodedata
from datetime import datetime, timedelta
from html.parser import HTMLParser

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

log = logging.getLogger(__name__)

CACHE_KEY = "machines:status"
_lock = threading.Lock()

# La page donne l'heure de fin en « HhMM » sur 12 h, sans date ni AM/PM : « 8h59 » vu à
# 20h40 veut dire 20h59 (constaté par Rézal le 2026-12-04). On prend donc la prochaine
# occurrence de cette heure (h ou h + 12, aujourd'hui, la veille ou le lendemain) dans la
# fenêtre [maintenant - GRACE, maintenant + 12 h - GRACE[ : un cycle se termine dans les
# 12 h, et une fin passée depuis moins de GRACE reste affichée comme dépassée.
GRACE = timedelta(hours=1)
WINDOW = timedelta(hours=12)
END_RE = re.compile(r"(\d{1,2})\s*[h:]\s*(\d{2})")


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).lower().split())


class _Columns(HTMLParser):
    """Découpe la page en colonnes Semantic UI (`<div class="ui column">`) et
    garde le texte de chacune, morceau par morceau. Les commentaires sont ignorés."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.columns: list[list[str]] = []
        self._depth = 0  # profondeur des <div> dans la colonne en cours (0 = hors colonne)

    def handle_starttag(self, tag, attrs):
        if tag != "div":
            return
        if self._depth:
            self._depth += 1
            return
        classes = (dict(attrs).get("class") or "").split()
        # « column » seul : la grille parente a aussi « three column grid ».
        if "column" in classes and "grid" not in classes:
            self.columns.append([])
            self._depth = 1

    def handle_endtag(self, tag):
        if tag == "div" and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        text = " ".join(data.split())
        if self._depth and text:
            self.columns[-1].append(text)


def end_time(h: int, minute: int, now: datetime) -> datetime:
    """Date de fin réelle pour l'heure « h h minute » lue sur la page (format 12 h)."""
    hours = {h % 12, h % 12 + 12} if h <= 12 else {h}  # 13h–23h : déjà sur 24 h
    today = now.replace(minute=minute, second=0, microsecond=0)
    candidates = sorted(
        today.replace(hour=hh) + timedelta(days=d) for hh in hours for d in (-1, 0, 1)
    )
    for at in candidates:
        if now - GRACE <= at < now - GRACE + WINDOW:
            return at
    # Heure sur 24 h hors fenêtre (ex. 15h lu à 2h) : la plus proche de maintenant.
    return min(candidates, key=lambda at: abs(at - now))


def parse(html: str, now: datetime | None = None) -> list[dict]:
    """Machines trouvées dans la page. Lève ValueError si la page n'a pas la forme attendue."""
    now = timezone.localtime(now or timezone.now())
    parser = _Columns()
    parser.feed(html)
    parser.close()

    machines = []
    for chunks in parser.columns:
        if not chunks:
            continue
        name = chunks[0]
        n = _norm(name)
        if "seche" in n:
            kind = "dryer"
        elif "machine" in n or "lav" in n:
            kind = "washer"
        else:
            continue
        text = _norm(" ".join(chunks[1:]))
        end = end_passed = None
        if "ne peut" in text or "inconnu" in text or "indetermin" in text:
            state = "unknown"
        elif "en cours" in text or "terminera" in text:
            state = "running"
            m = END_RE.search(text)
            if m and int(m[1]) < 24 and int(m[2]) < 60:
                at = end_time(int(m[1]), int(m[2]), now)
                end = at.strftime("%H:%M")
                end_passed = at < now
        elif "disponible" in text or "libre" in text:
            state = "available"
        else:
            state = "unknown"
        letter = re.search(r"\b([a-z])$", n)
        machines.append({
            "id": letter[1] if kind == "washer" and letter else ("dryer" if kind == "dryer" else str(len(machines))),
            "name": name,
            "kind": kind,
            "state": state,
            "end": end,  # « HH:MM », heure de Paris, approximative
            "end_passed": end_passed,  # l'heure de fin annoncée est dépassée
        })
    if not machines:
        raise ValueError("aucune machine trouvée dans la page")
    return machines


def fetch() -> dict:
    url = settings.MACHINES["URL"]
    checked_at = timezone.now().isoformat()
    if not url:
        return {"available": False, "reason": "not_configured", "machines": [], "checked_at": checked_at}
    try:
        r = requests.get(url, timeout=settings.MACHINES["TIMEOUT"], allow_redirects=False,
                         headers={"User-Agent": "Kinapp (lecture seule)"})
        r.raise_for_status()
        r.encoding = r.encoding if "charset" in r.headers.get("Content-Type", "") else "utf-8"
        machines = parse(r.text)
    except (requests.RequestException, ValueError) as e:
        log.warning("Page machines illisible : %s", e)
        return {"available": False, "reason": "unreachable", "machines": [], "checked_at": checked_at}
    return {"available": True, "reason": None, "machines": machines, "checked_at": checked_at}


def get_status() -> dict:
    data = cache.get(CACHE_KEY)
    if data is not None:
        return data
    # Un seul appel à la fois : les requêtes qui arrivent pendant la lecture attendent
    # le résultat au lieu de relancer la page.
    with _lock:
        data = cache.get(CACHE_KEY)
        if data is None:
            data = fetch()
            cache.set(CACHE_KEY, data, settings.MACHINES["TTL"])
    return data
