"""Règles des sondages : qui en crée, pour qui, qui valide, qui répond, ce qu'on en lit.

Créer : Com int, les Zidents et les admins (choix de Rézal). Pour toute la rez, des prom's ou des
boquettes, y compris une boquette dont on n'est pas. Les droits de publication des infos
(`content.rights`) disent si le sondage part tout de suite ou attend une validation :
- un Zident publie pour sa boquette, propose ailleurs (validé par Com int, ou par un Zident de la
  boquette visée) ;
- un admin et Com int publient partout.
Notification : jamais sans l'accord de Com int, même pour un admin ou un Zident dans sa boquette.
« Com int » = un rôle de la page Administration qui valide pour « Tout le monde », hors rôle
automatique des admins. Un sondage peut donc être en ligne pendant que sa notification attend.
"""
import hashlib
import hmac
import secrets
from datetime import date, datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts import roles as R
from content import audiences as A
from content.models import Audience, Level, RoleRight, Status
from content.rights import ALL, NEWS, rights_for

from .models import Question, Response, Survey

MAX_QUESTIONS = 46
MAX_OPTIONS = 46
MAX_TEXT = 2000
MAX_DAYS = 366
DAYS = ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")
MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc.")


class Refused(Exception):
    """Action impossible ; le message est montré au PG."""


def login_of(user) -> str:
    return user.get_username().lower()


# --- Droits --------------------------------------------------------------------------


def is_com_int(rights) -> bool:
    if rights.suspension:
        return False
    return any(r.target == RoleRight.Target.ALL and r.level_for(NEWS) >= Level.REVIEW
               for role in rights.roles if not role.locked for r in role.rights.all())


def can_create(rights) -> bool:
    if rights.suspension or rights.user is None:
        return False
    return bool(rights.admin or rights.zident_of or is_com_int(rights) or R.COMM in R.user_roles(rights.user))


def level(rights, key) -> int:
    """Niveau sur un canal (pk, ou ALL) : celui des infos, relevé pour qui crée des sondages."""
    if rights.suspension:
        return Level.NONE
    base = rights.level(key, NEWS)
    if is_com_int(rights):
        return Level.REVIEW
    if rights.admin:
        return max(base, Level.PUBLISH)
    return max(base, Level.PROPOSE) if can_create(rights) else base


def targets(survey) -> list:
    return [ALL] if survey.everyone else [a.pk for a in survey.audiences.all()]


def waiting_for(survey) -> list:
    """Canaux sur lesquels l'auteur ne publie pas seul."""
    if survey.author is None:
        return targets(survey)
    rights = rights_for(survey.author)
    return [k for k in targets(survey) if level(rights, k) < Level.PUBLISH]


def to_decide(rights, survey) -> set:
    """Ce que ce PG peut accepter ou refuser : « publication », « notification », ou rien."""
    if rights.user is None or rights.suspension or survey.author_id == rights.user.pk:
        return set()
    if survey.status == Status.REFUSED or survey.is_closed:
        return set()
    out = set()
    if survey.status == Status.PENDING:
        keys = waiting_for(survey) or targets(survey)
        if keys and all(level(rights, k) >= Level.REVIEW for k in keys):
            out.add("publication")
    if survey.notify == Survey.Notify.ASKED and is_com_int(rights):
        out.add("notification")
    return out


def is_target(user, survey, mine=None) -> bool:
    """Ce PG fait partie de ceux à qui s'adresse le sondage. `mine` : pk de ses canaux."""
    if survey.everyone:
        return True
    mine = {a.pk for a in A.audiences_of(user)} if mine is None else mine
    return any(a.pk in mine for a in survey.audiences.all())


def is_manager(user, survey) -> bool:
    """« Admin du sondage » : son auteur et ceux qu'il désigne. Eux seuls voient les résultats."""
    return survey.author_id == user.pk or any(a.username == login_of(user) for a in survey.admins.all())


def can_remove(rights, survey) -> bool:
    if rights.user is None:
        return False
    return survey.author_id == rights.user.pk or any(level(rights, k) >= Level.REVIEW for k in targets(survey))


# --- Lecture d'un formulaire -------------------------------------------------------------


def _line(value, limit, missing) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        raise Refused(missing)
    if len(text) > limit:
        raise Refused(f"{limit} caractères au plus : « {text[:46]}… ».")
    return text


def read_title(value) -> str:
    return _line(value, 177, "Donne un titre au sondage.")


def read_closing(value) -> datetime:
    from django.utils.dateparse import parse_datetime

    try:
        when = parse_datetime(str(value or ""))
    except ValueError:
        when = None
    if when is None:
        raise Refused("Choisis la date et l'heure de clôture.")
    if timezone.is_naive(when):
        when = timezone.make_aware(when)
    if when <= timezone.now():
        raise Refused("La clôture doit être dans le futur.")
    if when > timezone.now() + timedelta(days=MAX_DAYS):
        raise Refused("La clôture doit être d'ici un an.")
    return when


def read_targets(rights, keys, current=()) -> tuple[bool, list]:
    """(toute la rez ?, canaux). `current` : canaux déjà visés, qui peuvent rester."""
    from content.rights import EVERYONE_KEY

    if not isinstance(keys, list) or not keys:
        raise Refused("Choisis à qui s'adresse le sondage.")
    keys = {str(k) for k in keys}
    if EVERYONE_KEY in keys:
        if len(keys) > 1:
            raise Refused("Toute la rez ou des canaux précis, pas les deux.")
        return True, []
    found = list(Audience.objects.filter(key__in=keys))
    if len(found) != len(keys) or any(not a.active and a.pk not in current for a in found):
        raise Refused("Une des prom's ou boquettes choisies n'existe plus.")
    if len({a.kind for a in found}) > 1:
        raise Refused("Des prom's ou des boquettes, pas les deux : fais deux sondages.")
    return False, found


def _clock(value) -> str:
    if not value:
        return ""
    try:
        return datetime.strptime(str(value), "%H:%M").strftime("%H:%M")
    except ValueError:
        raise Refused("Heure attendue au format 18:30.")


def _date(value) -> date:
    try:
        return datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except ValueError:
        raise Refused("Une date manque ou est illisible.")


def day_label(day: date, start="", end="") -> str:
    text = f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]}"
    if start:
        text += f" {start}" + (f" à {end}" if end else "")
    return text


def read_questions(value) -> list[Question]:
    if not isinstance(value, list) or not value:
        raise Refused("Ajoute au moins une question.")
    if len(value) > MAX_QUESTIONS:
        raise Refused(f"{MAX_QUESTIONS} questions au plus.")
    out = []
    for i, q in enumerate(value):
        if not isinstance(q, dict) or q.get("kind") not in Question.Kind.values:
            raise Refused("Question illisible.")
        kind = q["kind"]
        title = _line(q.get("title"), 277, f"La question {i + 1} n'a pas de texte.")
        raw = q.get("options") or []
        if not isinstance(raw, list) or len(raw) > MAX_OPTIONS or any(not isinstance(o, dict) for o in raw):
            raise Refused(f"{MAX_OPTIONS} choix au plus par question.")
        options = []
        if kind in (Question.Kind.SINGLE, Question.Kind.MULTIPLE):
            options = [{"label": _line(o.get("label"), 177, f"Un choix de « {title} » est vide.")} for o in raw]
            if len(options) < 2:
                raise Refused(f"Il faut au moins deux choix pour « {title} ».")
        elif kind == Question.Kind.DATE:
            for o in raw:
                day, start, end = _date(o.get("date")), _clock(o.get("start")), _clock(o.get("end"))
                if end and not start:
                    raise Refused("Un créneau avec une fin a besoin d'une heure de début.")
                options.append({"date": day.isoformat(), "start": start, "end": end, "label": day_label(day, start, end)})
            options.sort(key=lambda o: (o["date"], o["start"], o["end"]))
        if len({o["label"].casefold() for o in options}) < len(options):
            raise Refused(f"Deux choix identiques dans « {title} ».")
        out.append(Question(kind=kind, title=title, required=bool(q.get("required")), order=i,
                            options=[{"id": n + 1, **o} for n, o in enumerate(options)]))
    return out


def read_answers(questions, value) -> dict:
    """{id de la question: réponse}. Selon la question : un id de choix, une liste d'ids (vide pour
    des créneaux = aucun ne convient), un texte, une note, ou une date (AAAA-MM-JJ[THH:MM])."""
    if not isinstance(value, dict):
        raise Refused("Réponse illisible.")
    K, out = Question.Kind, {}
    for q in questions:
        given = value.get(str(q.pk))
        ids = {o["id"] for o in q.options}
        slots = q.kind == K.DATE and q.options
        answer = None
        if given is None or given == "":
            pass
        elif q.kind == K.MULTIPLE or slots:
            if not isinstance(given, list) or any(isinstance(x, bool) or not isinstance(x, int) or x not in ids for x in given):
                raise Refused("Un des choix n'existe pas : recharge la page.")
            answer = sorted(set(given)) if given or slots else None
        elif q.kind == K.SINGLE:
            if isinstance(given, bool) or not isinstance(given, int) or given not in ids:
                raise Refused("Un des choix n'existe pas : recharge la page.")
            answer = given
        elif q.kind == K.RATING:
            if isinstance(given, bool) or not isinstance(given, int) or not 1 <= given <= 5:
                raise Refused("Une note va de 1 à 5.")
            answer = given
        elif q.kind == K.DATE:
            day, _, clock = str(given).partition("T")
            answer = _date(day).isoformat() + (f"T{_clock(clock)}" if clock else "")
        else:
            answer = str(given).strip()
            if len(answer) > MAX_TEXT:
                raise Refused(f"{MAX_TEXT} caractères au plus par réponse.")
            answer = answer or None
        if answer is None:
            if q.required:
                raise Refused(f"Il manque ta réponse à « {q.title} ».")
        else:
            out[str(q.pk)] = answer
    return out


# --- Réponses ------------------------------------------------------------------------------


def key_for(survey, login: str) -> str:
    """Ce qui retrouve la réponse d'un PG : son identifiant, ou une empreinte si c'est anonyme."""
    if not survey.anonymous:
        return login
    return hmac.new(settings.SECRET_KEY.encode(), f"sondage:{survey.secret}:{login}".encode(), hashlib.sha256).hexdigest()


def lock(pk) -> Survey:
    """À appeler dans une transaction : réponses, modification et clôture passent une par une."""
    return Survey.objects.select_for_update().get(pk=pk)


def my_response(user, survey):
    if survey.sealed:
        return None
    return survey.responses.filter(who=key_for(survey, login_of(user))).first()


@transaction.atomic
def answer(user, survey, value) -> Response:
    survey = lock(survey.pk)
    if survey.status != Status.PUBLISHED:
        raise Refused("Ce sondage n'est pas en ligne.")
    if survey.is_closed:
        raise Refused("Ce sondage est terminé.")
    if not is_target(user, survey):
        raise Refused("Ce sondage ne s'adresse pas à toi.")
    answers = read_answers(survey.questions.all(), value)
    if not answers:
        raise Refused("Réponds à au moins une question.")
    return Response.objects.update_or_create(
        survey=survey, who=key_for(survey, login_of(user)),
        defaults={"answers": answers, "at": None if survey.anonymous else timezone.now()},
    )[0]


def settle():
    """Sondages anonymes terminés : l'empreinte de chaque réponse est remplacée par du hasard, et le
    secret effacé. Plus rien, même la base et le .env réunis, ne relie une réponse à un PG."""
    due = Survey.objects.filter(anonymous=True, sealed=False, status=Status.PUBLISHED, closes_at__lte=timezone.now())
    for pk in list(due.values_list("pk", flat=True)):
        with transaction.atomic():
            survey = lock(pk)
            if survey.sealed or not survey.is_closed:
                continue
            for r in survey.responses.all():
                r.who = secrets.token_hex(32)
                r.save(update_fields=["who"])
            survey.sealed, survey.secret = True, ""
            survey.save(update_fields=["sealed", "secret"])


def purge() -> int:
    """Efface un sondage et ses réponses KINAPP_SURVEY_DAYS jours après sa clôture."""
    settle()
    limit = timezone.now() - timedelta(days=settings.KINAPP_SURVEY_DAYS)
    old = Survey.objects.filter(closes_at__lt=limit)
    n = old.count()
    old.delete()
    return n


def forget(user):
    """Profil supprimé : ses réponses partent aussi, sauf celles déjà détachées de leur auteur."""
    from .models import SurveyAdmin

    login = login_of(user)
    Response.objects.filter(survey__anonymous=False, who=login).delete()
    for s in Survey.objects.filter(anonymous=True, sealed=False):
        s.responses.filter(who=key_for(s, login)).delete()
    SurveyAdmin.objects.filter(username=login).delete()


# --- Résultats -----------------------------------------------------------------------------


def date_label(value: str) -> str:
    day, _, clock = value.partition("T")
    return day_label(date.fromisoformat(day), clock)


def as_text(q, answer) -> str:
    """Une réponse en clair, pour l'export."""
    if answer is None:
        return ""
    labels = {o["id"]: o["label"] for o in q.options}
    if q.kind == Question.Kind.SINGLE:
        return labels.get(answer, "?")
    if isinstance(answer, list):
        return ", ".join(labels.get(x, "?") for x in answer) or "Aucun créneau"
    if q.kind == Question.Kind.DATE:
        day, _, clock = answer.partition("T")
        return f"{date.fromisoformat(day):%d/%m/%Y}" + (f" {clock}" if clock else "")
    return str(answer)


def results(survey, name_of) -> list[dict]:
    """Par question : nombre de réponses, et par choix (créneau, note, date) combien et qui.
    `name_of(who)` donne le nom d'un PG ; jamais appelé pour un sondage anonyme."""
    responses = list(survey.responses.all())
    who = {} if survey.anonymous else {r.pk: name_of(r.who) for r in responses}
    out = []
    for q in survey.questions.all():
        given = [(r, r.answers[str(q.pk)]) for r in responses if str(q.pk) in r.answers]

        def bar(label, rows):
            return {"label": label, "count": len(rows), "who": sorted((who[r.pk] for r in rows if r.pk in who), key=str.casefold)}

        row = {"id": q.pk, "kind": q.kind, "title": q.title, "answered": len(given), "bars": [], "texts": [], "mean": None}
        if q.kind == Question.Kind.TEXT:
            row["texts"] = [{"text": a, "who": who.get(r.pk, "")} for r, a in given]
        elif q.kind == Question.Kind.RATING:
            row["bars"] = [bar(str(n), [r for r, a in given if a == n]) for n in range(5, 0, -1)]
            row["mean"] = round(sum(a for _, a in given) / len(given), 2) if given else None
        elif q.options:
            chosen = [(r, a if isinstance(a, list) else [a]) for r, a in given]
            row["bars"] = [bar(o["label"], [r for r, a in chosen if o["id"] in a]) for o in q.options]
            if none := [r for r, a in chosen if not a]:
                row["bars"].append(bar("Aucun créneau", none))
        else:
            row["bars"] = [bar(date_label(d), [r for r, a in given if a == d]) for d in sorted({a for _, a in given})]
        out.append(row)
    return out
