"""EDT de l'école : flux iCal public de Lise (portail scolaire de l'ENSAM).

Trouvé dans le code de better-lise (appli open source de gadz, MIT) : Lise publie
l'emploi du temps de chaque élève en iCal, sans connexion, à
`https://lise.ensam.eu/ical_apprenant/<identifiant Lise>` (identifiant au format
`2024-1234`). Kinapp n'a donc besoin d'AUCUN mot de passe Lise.

LECTURE SEULE : un simple GET sur ce flux, jamais rien d'autre, et seulement pour
l'identifiant que le PG connecté a saisi dans son profil.

Règles :
- L'identifiant Lise n'apparaît jamais dans les journaux : on écrit une empreinte
  HMAC (clé = SECRET_KEY), pas un hash simple qu'on retrouverait en essayant les
  10^8 identifiants possibles. Les erreurs de `requests` contiennent l'URL, donc
  l'identifiant : on n'en journalise que le type.
- Rien en base : les cours sont gardés en cache mémoire. Frais pendant `TTL`
  (1 h), puis gardés `STALE_TTL` (7 j) comme copie de secours si Lise ne répond
  plus. Après un échec, Lise n'est pas relue avant `RETRY` (10 min).
- Lise injoignable, réponse ≠ 200, ou contenu qui n'est pas de l'iCal : on renvoie
  la copie de secours (`stale = true`) ou `available = false`, jamais une erreur.

Dépendance à surveiller : l'URL du flux et la forme de la description (lignes
« - TYPE_ACTIVITE : », « - MODULES : », « - GROUPES : », « - INTERVENANTS : »,
« - DESCRIPTION : », vues dans un vrai flux le 2026-12-06). Si elles changent, on
garde au pire le titre brut.
"""
import hashlib
import hmac
import logging
import re
import threading
import unicodedata
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

log = logging.getLogger(__name__)

PARIS = ZoneInfo("Europe/Paris")
LISE_ID_RE = re.compile(r"\d{4}-\d{4}")
MAX_BYTES = 4_000_000

TYPE_LABELS = {
    "CM": "CM",
    "ED_TD": "ED",  # à l'ENSAM on dit ED (enseignement dirigé)
    "TD": "ED",
    "TPS": "TP",
    "TP": "TP",
    "TRAVAIL_AUTONOME": "Travail autonome",
    "PROJET": "Projet",
    "EXAMEN": "Merdoy'ss",  # vocabulaire de la rez pour un contrôle
    "TEST": "Merdoy'ss",
    "TEST_OH": "Merdoy'ss",
    "MANIF": "Événement",
    "INDISP": "Indisponible",  # vacances, fermetures
}

# Famille de cours, pour la couleur dans l'agenda (CM jaune orangé, ED violet…).
TYPE_CLASSES = {
    "CM": "cm", "ED_TD": "ed", "TD": "ed", "TPS": "tp", "TP": "tp",
    "EXAMEN": "exam", "TEST": "exam", "TEST_OH": "exam",
}

# Matières mal nommées dans Lise : texte cherché dans le nom du module (sans accents ni
# casse, tirets = espaces) -> nom affiché. Demandé par Rézal ; compléter au besoin.
MODULE_TITLES = {
    "organiser excellence operationnelle": "GIPA",
}

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def valid_id(value: str) -> bool:
    return bool(LISE_ID_RE.fullmatch(value or ""))


def fingerprint(lise_id: str) -> str:
    """Empreinte non réversible de l'identifiant, pour les clés de cache et les journaux."""
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, f"lise:{lise_id}".encode(), hashlib.sha256).hexdigest()[:16]


# --- Lecture de l'iCal --------------------------------------------------------------

def _unfold(text: str) -> list[str]:
    """Lignes logiques : une ligne qui commence par une espace continue la précédente."""
    return re.sub(r"\r?\n[ \t]", "", text).splitlines()


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], value)


def _when(value: str, params: dict) -> datetime:
    value = value.strip()
    if re.fullmatch(r"\d{8}", value):  # journée entière
        return datetime.strptime(value, "%Y%m%d").replace(tzinfo=PARIS)
    m = re.fullmatch(r"(\d{8}T\d{4})(\d{2})?(Z?)", value)
    if not m:
        raise ValueError("date iCal illisible")
    naive = datetime.strptime(m[1] + (m[2] or "00"), "%Y%m%dT%H%M%S")
    if m[3] and not settings.LISE["Z_IS_LOCAL"]:
        return naive.replace(tzinfo=dt_timezone.utc)
    tzid = (params.get("TZID") or "").strip('"')
    try:
        tz = ZoneInfo(tzid) if tzid else PARIS
    except (ZoneInfoNotFoundError, ValueError):
        tz = PARIS  # TZID Windows (« Romance Standard Time ») ou inconnu : l'école est à Paris
    return naive.replace(tzinfo=tz)


def _field(description: str, name: str) -> str:
    # [ \t]* et pas \s* : un champ vide (« - MODULES : ») ne doit pas avaler la ligne suivante.
    m = re.search(rf"^[ \t]*-?[ \t]*{name}[ \t]*:[ \t]*(.*?)[ \t]*$", description, re.MULTILINE | re.IGNORECASE)
    return m[1].strip() if m else ""


def _paragraphs(value: str) -> str:
    """Texte libre de Lise : ses retours à la ligne arrivent en suites d'espaces."""
    lines = re.split(r"\s*\n\s*| {3,}|\t+", value.strip())
    text = "\n".join(" ".join(line.split()) for line in lines if line.strip())
    half = text.split(" - ")  # Lise répète parfois le texte : « X - X »
    if len(half) == 2 and half[0] == half[1]:
        text = half[0]
    return text


def _norm(value: str) -> str:
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def rename_module(title: str) -> str:
    key = _norm(title)
    for match, new in MODULE_TITLES.items():
        if _norm(match) in key:
            return new
    return title


def _is_code(summary: str) -> bool:
    """Titre Lise fait de codes (« FITE_S7_GICA_AI_2627 (ED_TD) … ») : rien à montrer."""
    return not summary.strip() or bool(re.search(r"[A-Z0-9]+_[A-Z0-9_]*\d{4}", summary))


def _clean(value: str) -> str:
    return " ".join(value.replace("_", " ").split())


def _sentence(value: str) -> str:
    """« MECANIQUE DES FLUIDES » -> « Mecanique des fluides » (codes Lise tout en capitales)."""
    # Seulement un vrai mot en capitales : « UEL LV2 » ou « 7GIE2-APE » sont des sigles, on les garde.
    return value[:1] + value[1:].lower() if value.isupper() and re.search(r"[A-Z]{5,}", value) else value


def _semester(summary: str) -> str:
    """« FITE_S7_RESA_AI_2627 (TPS) … » -> « S7 »."""
    m = re.search(r"_(S\d{1,2})_", summary)
    return m[1] if m else ""


def _event(props: dict) -> dict | None:
    if "DTSTART" not in props:
        return None
    if props.get("STATUS", ("",))[0].strip().upper() == "CANCELLED":
        return None
    start = _when(*props["DTSTART"])
    end = _when(*props["DTEND"]) if "DTEND" in props else None
    if end and end < start:
        end = None
    raw_summary = _unescape(props.get("SUMMARY", ("",))[0])
    summary = "" if _is_code(raw_summary) else _clean(raw_summary)
    raw = _unescape(props.get("DESCRIPTION", ("",))[0])
    module = _sentence(_clean(_field(raw, "MODULES")))
    details = _paragraphs(_field(raw, "DESCRIPTION"))
    kind_code = _field(raw, "TYPE_ACTIVITE").upper()
    if not kind_code:  # sinon on tente le début du titre (« CM Mécanique »)
        m = re.match(r"(CM|ED|TD|TPS?|EXAMEN)\b", summary.upper())
        kind_code = {"ED": "ED_TD"}.get(m[1], m[1]) if m else ""
    kind = TYPE_LABELS.get(kind_code, _clean(kind_code).capitalize())
    group = _clean(_field(raw, "GROUPES"))
    teacher = _clean(_field(raw, "INTERVENANTS"))
    # Sans module (vacances, amphi d'info…), le texte libre sert de titre.
    title = module or summary or _sentence(details.split("\n")[0][:77]) or kind or "Cours"
    if not module and not summary and details and _sentence(details.split("\n")[0][:77]) == title:
        details = "\n".join(details.split("\n")[1:])
    if module or kind or group or teacher or details:
        parts = [kind, f"Groupe {group}" if group else "", teacher]
        if module and summary and summary.lower() != module.lower():
            parts.insert(0, summary)
        meta = " · ".join(p for p in parts if p)
        description = "\n".join(p for p in [details, meta] if p)[:1000]
    else:
        description = " ".join(raw.split())[:460]
    kind_class = TYPE_CLASSES.get(kind_code, "autre")
    # Tout cours qui parle de « test » est un contrôle : en rouge dans l'agenda (Rézal).
    if re.search(r"\btests?\b", " ".join([module, summary, details, raw_summary]), re.IGNORECASE):
        kind_class = "exam"
    uid = _unescape(props.get("UID", ("",))[0]).strip()
    ident = hashlib.sha256(f"{uid}|{start.isoformat()}|{summary}".encode()).hexdigest()[:16]
    return {
        "id": f"lise-{ident}",
        "source": "ecole",
        "title": rename_module(title),
        "description": description,
        "location": _clean(_unescape(props.get("LOCATION", ("",))[0])),
        "start": start.isoformat(),
        "end": end.isoformat() if end else None,
        "details": details,  # texte libre de Lise (« Droit et SST »), aussi en tête de description
        "semester": _semester(raw_summary) if module else "",
        "kind": kind,
        "kind_class": kind_class,
        "author": None,
        "can_edit": False,
    }


def parse(text: str) -> list[dict]:
    """Cours du flux, triés. Lève ValueError si ce n'est pas un calendrier iCal."""
    if "BEGIN:VCALENDAR" not in text[:2000].upper():
        raise ValueError("pas un calendrier iCal")
    events, current = [], None
    for line in _unfold(text):
        upper = line.strip().upper()
        if upper == "BEGIN:VEVENT":
            current = {}
        elif upper == "END:VEVENT":
            if current is not None:
                try:
                    ev = _event(current)
                except ValueError:
                    ev = None  # un cours illisible ne casse pas tout l'EDT
                if ev:
                    events.append(ev)
            current = None
        elif current is not None:
            head, sep, value = line.partition(":")
            if not sep:
                continue
            name, *params = head.split(";")
            current[name.strip().upper()] = (
                value,
                {k.strip().upper(): v for k, _, v in (p.partition("=") for p in params)},
            )
    events.sort(key=lambda e: e["start"])
    return events


# --- Récupération avec cache -------------------------------------------------------

def _fetch(lise_id: str) -> list[dict]:
    conf = settings.LISE
    r = requests.get(
        conf["ICAL_URL"].format(id=lise_id),
        timeout=conf["TIMEOUT"],
        allow_redirects=False,
        headers={"User-Agent": "Kinapp (lecture seule)", "Accept": "text/calendar"},
    )
    if r.status_code != 200:
        raise ValueError(f"HTTP {r.status_code}")
    if len(r.content) > MAX_BYTES:
        raise ValueError("réponse trop lourde")
    charset = r.encoding if "charset" in r.headers.get("Content-Type", "").lower() else "utf-8"
    events = parse(r.content.decode(charset or "utf-8", errors="replace"))
    # On ne garde qu'une fenêtre autour d'aujourd'hui, pour borner la mémoire.
    now = timezone.now()
    lo, hi = now - timedelta(days=conf["PAST_DAYS"]), now + timedelta(days=conf["FUTURE_DAYS"])
    return [e for e in events if overlaps(e, lo, hi)]


def overlaps(ev: dict, lo: datetime, hi: datetime) -> bool:
    """Le cours chevauche [lo, hi[ (comparaison en instants : UTC ou heure de Paris)."""
    start = datetime.fromisoformat(ev["start"])
    end = datetime.fromisoformat(ev["end"]) if ev["end"] else start
    return start < hi and end >= lo


def _lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _result(entry: dict | None, stale: bool, reason: str | None = None) -> dict:
    if entry is None:
        return {"available": False, "reason": reason, "stale": False, "updated_at": None, "events": []}
    return {
        "available": True,
        "reason": reason if stale else None,
        "stale": stale,
        "updated_at": entry["fetched_at"],
        "events": entry["events"],
    }


FORCE_MIN = 60  # secondes : « Actualiser » ne relit pas Lise plus d'une fois par minute et par PG


def get_events(lise_id: str, force: bool = False) -> dict:
    """Cours de l'identifiant Lise : `available`, `reason`, `stale`, `updated_at`, `events`.

    `force` (bouton « Actualiser ») saute le cache frais et le délai après un échec, mais pas
    plus d'une lecture par minute."""
    conf = settings.LISE
    if not conf["ICAL_URL"]:
        return _result(None, False, "not_configured")
    fp = fingerprint(lise_id)
    key, fail_key = f"lise:{fp}", f"lise:fail:{fp}"

    def fresh(entry):
        ttl = FORCE_MIN if force else conf["TTL"]
        return entry and timezone.now() - datetime.fromisoformat(entry["fetched_at"]) < timedelta(seconds=ttl)

    entry = cache.get(key)
    if fresh(entry):
        return _result(entry, False)
    if cache.get(fail_key) and not force:
        return _result(entry, True, "unreachable")
    # Un seul appel à Lise à la fois par identifiant.
    with _lock(key):
        entry = cache.get(key)
        if fresh(entry):
            return _result(entry, False)
        try:
            events = _fetch(lise_id)
        except (requests.RequestException, ValueError, UnicodeError, LookupError) as e:
            # Le message des erreurs de requests contient l'URL, donc l'identifiant.
            plain = type(e) is ValueError
            detail = str(e) if plain else type(e).__name__
            log.warning("EDT Lise illisible (empreinte %s) : %s", fp, detail)
            cache.set(fail_key, 1, conf["RETRY"])
            return _result(entry, True, "unreachable")
        entry = {"fetched_at": timezone.now().isoformat(), "events": events}
        cache.set(key, entry, conf["STALE_TTL"])
        cache.delete(fail_key)
        return _result(entry, False)


def forget(lise_id: str) -> None:
    """Efface du cache l'EDT d'un identifiant (changé ou profil supprimé)."""
    if lise_id:
        fp = fingerprint(lise_id)
        cache.delete_many([f"lise:{fp}", f"lise:fail:{fp}"])
