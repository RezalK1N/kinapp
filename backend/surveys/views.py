"""API des sondages. Les droits et les règles sont dans `surveys/rules.py`."""
from functools import wraps

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from django.utils.text import slugify
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from accounts.roles import display_name
from content import audiences as A
from content import log
from content.models import Audience, Level, Status
from content.rights import ALL, EVERYONE_KEY, rights_for

from . import notify, rules
from .models import Question, Survey, SurveyAdmin

Notify = Survey.Notify


def survey_view(*methods):
    """Vue où une règle refusée devient une erreur 400 lisible (et annule la transaction)."""

    def wrap(fn):
        @wraps(fn)
        def inner(request, *args, **kwargs):
            try:
                with transaction.atomic():
                    return fn(request, *args, **kwargs)
            except rules.Refused as e:
                raise ValidationError({"detail": str(e)})

        return api_view(list(methods))(inner)

    return wrap


def _all():
    return (Survey.objects.select_related("author__profile").prefetch_related("audiences", "admins", "questions")
            .annotate(n=Count("responses", distinct=True)))


def _names() -> dict:
    """{identifiant: {name, sub…}} de l'annuaire, relu au plus une fois par minute."""
    from content.manage import _people

    people = cache.get("surveys:people")
    if people is None:
        people = _people()
        cache.set("surveys:people", people, 60)
    return people


def _get(request, pk) -> Survey:
    """Le sondage, s'il s'adresse à ce PG, s'il en est admin ou s'il peut le valider."""
    s = _all().filter(pk=pk).first()
    user = request.user
    if s is None or not (
        rules.is_manager(user, s) or (s.status == Status.PUBLISHED and rules.is_target(user, s))
        or rules.to_decide(rights_for(user), s)
    ):
        raise NotFound("Sondage introuvable, ou il ne s'adresse pas à toi.")
    return s


def _need_manager(request, pk) -> Survey:
    s = _get(request, pk)
    if not rules.is_manager(request.user, s):
        raise PermissionDenied("Seuls les admins de ce sondage voient les résultats.")
    return s


# --- Lecture -------------------------------------------------------------------------


def _card(s, user, rights, mine, answered) -> dict:
    manager = rules.is_manager(user, s)
    state = "closed" if s.status == Status.PUBLISHED and s.is_closed else s.status
    return {
        "id": s.pk, "title": s.title, "state": state, "closes_at": s.closes_at, "anonymous": s.anonymous,
        "author": display_name(s.author), "everyone": s.everyone,
        "audiences": [{"key": a.key, "label": a.label, "kind": a.kind} for a in s.audiences.all()],
        "questions_count": len(s.questions.all()), "answered": answered,
        "can_answer": state == Status.PUBLISHED and rules.is_target(user, s, mine),
        "is_manager": manager, "is_author": s.author_id == user.pk,
        "can_remove": rules.can_remove(rights, s), "to_decide": sorted(rules.to_decide(rights, s)),
        # Réservé aux admins du sondage : combien de réponses, où en est la notification.
        "responses": s.n if manager else None,
        "notify": s.notify if manager else None, "notified": bool(s.notified_at) if manager else None,
        "review_note": s.review_note if manager else "",
    }


def _mine(user) -> set:
    return {a.pk for a in A.audiences_of(user)}


def _detail(request, s) -> dict:
    user = request.user
    response = rules.my_response(user, s)
    people = _names() if s.admins.all() else {}
    admins = [{"username": a.username, "name": people.get(a.username, {}).get("name", a.username)} for a in s.admins.all()]
    return {
        **_card(s, user, rights_for(user), _mine(user), response is not None),
        "description": s.description, "admins": admins,
        "questions": [{"id": q.pk, "kind": q.kind, "title": q.title, "required": q.required, "options": q.options}
                      for q in s.questions.all()],
        "answers": response.answers if response else {},
    }


@survey_view("GET", "POST")
def surveys(request):
    """GET : ceux à remplir, les miens et ceux que je peux valider. POST : en créer un."""
    user, rights = request.user, rights_for(request.user)
    if request.method == "POST":
        if not rules.can_create(rights):
            raise PermissionDenied("Les sondages sont créés par Com int, les Zidents et les admins.")
        s = Survey(author=user)
        _save(request, s, new=True)
        return Response(_detail(request, _all().get(pk=s.pk)), status=201)
    rules.settle()
    mine, now, login = _mine(user), timezone.now(), rules.login_of(user)
    visible = Q(author=user) | Q(admins__username=login) | (
        Q(status=Status.PUBLISHED, closes_at__gt=now) & (Q(everyone=True) | Q(audiences__in=mine)))
    waiting = Q(status=Status.PENDING) | Q(notify=Notify.ASKED, status=Status.PUBLISHED)
    ids = set(Survey.objects.filter(visible).values_list("pk", flat=True))
    maybe = set(Survey.objects.filter(waiting, closes_at__gt=now).values_list("pk", flat=True))
    rows = []
    for s in _all().filter(pk__in=ids | maybe):
        if s.pk in ids or rules.to_decide(rights, s):
            rows.append(s)
    keys = {s.pk: rules.key_for(s, login) for s in rows if not s.sealed}
    done = set(rules.Response.objects.filter(survey__in=keys, who__in=set(keys.values())).values_list("survey_id", "who"))
    return Response({
        "can_create": rules.can_create(rights),
        "surveys": [_card(s, user, rights, mine, (s.pk, keys.get(s.pk)) in done) for s in rows],
    })


@api_view(["GET"])
def choices(request):
    """Pour le formulaire : à qui je peux m'adresser, et si ça part tout de suite."""
    rights = rights_for(request.user)
    if not rules.can_create(rights):
        raise PermissionDenied("Les sondages sont créés par Com int, les Zidents et les admins.")

    def mode(key):
        return "publish" if rules.level(rights, key) >= Level.PUBLISH else "propose"

    return Response({
        "everyone": mode(ALL),
        "channels": [{"key": a.key, "label": a.label, "kind": a.kind, "mode": mode(a.pk), "mine": a.pk in rights.zident_of}
                     for a in Audience.objects.filter(active=True)],
        "com_int": rules.is_com_int(rights),
    })


@api_view(["GET"])
def people(request):
    """PG à désigner comme admin du sondage."""
    from content.manage import find_people

    if not rules.can_create(rights_for(request.user)):
        raise PermissionDenied("Réservé à ceux qui créent des sondages.")
    return Response(find_people(request.query_params.get("q", "")))


# --- Écriture --------------------------------------------------------------------------


LOCKED = {"questions", "anonymous", "audiences"}


def _save(request, s, new=False):
    """Applique ce qui est envoyé (tout, pour un nouveau sondage) et décide de l'état."""
    data, rights = request.data, rights_for(request.user)
    if not isinstance(data, dict):
        raise rules.Refused("Sondage illisible.")
    if not new:
        if s.status == Status.PUBLISHED and s.is_closed:
            raise rules.Refused("Ce sondage est terminé.")
        if LOCKED & data.keys() and s.responses.exists():
            raise rules.Refused("Des PG ont déjà répondu : les questions, l'anonymat et les destinataires ne changent plus.")
    before = set() if new else set(rules.targets(s))
    if new or "title" in data:
        s.title = rules.read_title(data.get("title"))
    if new or "description" in data:
        s.description = str(data.get("description") or "").strip()
        if len(s.description) > 4000:
            raise rules.Refused("Présentation : 4000 caractères au plus.")
    if new or "closes_at" in data:
        s.closes_at = rules.read_closing(data.get("closes_at"))
    elif s.is_closed:
        raise rules.Refused("La date de clôture est passée : choisis-en une autre.")
    if new or "anonymous" in data:
        s.anonymous = bool(data.get("anonymous"))
    questions = rules.read_questions(data.get("questions")) if new or "questions" in data else None
    channels = None
    if new or "audiences" in data:
        s.everyone, channels = rules.read_targets(rights, data.get("audiences"), before)
    now = before if channels is None else {ALL} if s.everyone else {a.pk for a in channels}

    # En ligne tout de suite, ou à valider. Déjà en ligne : seuls les canaux ajoutés comptent.
    was = None if new else s.status
    checked = now - before if was == Status.PUBLISHED else now
    needs = any(rules.level(rights, k) < Level.PUBLISH for k in checked)
    s.status = Status.PENDING if needs else Status.PUBLISHED
    if s.status == Status.PENDING or was == Status.REFUSED:
        s.reviewed_by, s.reviewed_at, s.review_note = None, None, ""

    was_notify = s.notify
    if not s.notified_at:
        wanted = bool(data["notify"]) if "notify" in data else s.notify in (Notify.ASKED, Notify.ACCEPTED)
        if not wanted:
            s.notify = Notify.NO if "notify" in data or s.notify != Notify.REFUSED else Notify.REFUSED
        else:  # modifié après l'accord de Com int et avant l'envoi : l'accord est à redemander
            s.notify = Notify.ACCEPTED if rules.is_com_int(rights) else Notify.ASKED
    s.save()
    if channels is not None:
        s.audiences.set(channels)
    if questions is not None:
        s.questions.all().delete()
        for q in questions:
            q.survey = s
        Question.objects.bulk_create(questions)
    if new or "admins" in data:
        _set_admins(request, s, data.get("admins") or [])
    if (s.status == Status.PENDING and was != Status.PENDING) or (s.notify == Notify.ASKED and was_notify != Notify.ASKED):
        notify.schedule_review(s)
    notify.schedule(s)


def _set_admins(request, s, value):
    from content.manage import _logins

    known = set(s.admins.values_list("username", flat=True))
    logins = [x for x in _logins(value, _names(), known) if x != rules.login_of(request.user)]
    s.admins.all().delete()
    SurveyAdmin.objects.bulk_create([SurveyAdmin(survey=s, username=x) for x in logins])


def _describe(s) -> str:
    """Pour le journal. Sans titre si c'est pour des boquettes : les admins le lisent (voir content.log)."""
    channels = list(s.audiences.all())
    where = "toute la rez" if s.everyone else ", ".join(a.label for a in channels)
    title = "" if any(a.kind == Audience.Kind.GROUP for a in channels) else f" « {s.title} »"
    who = display_name(s.author) or "quelqu'un"
    return f"le sondage{title} de {who} pour {where}"


@survey_view("GET", "PATCH", "DELETE")
def survey(request, pk):
    rules.settle()
    s = _get(request, pk)
    rights = rights_for(request.user)
    if request.method == "GET":
        return Response(_detail(request, s))
    if request.method == "DELETE":
        if not rules.can_remove(rights, s):
            raise PermissionDenied("Seul l'auteur, ou un valideur, retire un sondage.")
        if s.author_id != request.user.pk:
            log.add(request.user, f"a retiré {_describe(s)}")
        s.delete()
        return Response(status=204)
    if s.author_id != request.user.pk:
        raise PermissionDenied("Seul l'auteur modifie son sondage.")
    if not rules.can_create(rights):
        raise PermissionDenied("Tu ne peux plus créer ni modifier de sondage.")
    _save(request, rules.lock(pk))
    return Response(_detail(request, _all().get(pk=pk)))


@survey_view("PUT")
def respond(request, pk):
    """{answers: {id de la question: réponse}}. Remplace ma réponse précédente."""
    s = _get(request, pk)
    rules.answer(request.user, s, request.data.get("answers"))
    return Response(_detail(request, _all().get(pk=pk)))


@survey_view("POST")
def close(request, pk):
    s = _need_manager(request, pk)
    s = rules.lock(s.pk)
    if s.status != Status.PUBLISHED or s.is_closed:
        raise rules.Refused("Ce sondage n'est pas en cours.")
    s.closes_at = timezone.now()
    s.save(update_fields=["closes_at", "updated_at"])
    rules.settle()
    return Response(_detail(request, _all().get(pk=pk)))


@survey_view("POST")
def review(request, pk):
    """{decision, note}. « accept » : tout ce que je peux accepter ; « silent » : en ligne, sans
    notification ; « refuse » : le sondage s'il attend, sinon seulement sa notification."""
    _get(request, pk)
    s = rules.lock(pk)
    what, decision = rules.to_decide(rights_for(request.user), s), request.data.get("decision")
    if not what:
        raise rules.Refused("Rien à valider : déjà fait, ou le sondage est terminé.")
    if decision not in ("accept", "silent", "refuse"):
        raise rules.Refused("Accepter ou refuser ?")
    note = str(request.data.get("note") or "").strip()[:377]
    if decision == "refuse":
        if "publication" in what:
            s.status, text = Status.REFUSED, "Ton sondage a été refusé"
        else:
            s.notify, text = Notify.REFUSED, "Il reste en ligne, sans notification : Com int a refusé l'envoi"
        verb, title = "a refusé" if s.status == Status.REFUSED else "a refusé la notification pour", "❌"
        text += f" : {note}" if note else "."
    else:
        note, verb, title = "", "a accepté", "✅"
        text = "Ton sondage est en ligne." if "publication" in what else "Com int a accepté la notification."
        if "publication" in what:
            s.status = Status.PUBLISHED
        if "notification" in what:
            s.notify = Notify.ACCEPTED if decision == "accept" else Notify.REFUSED
            verb = "a accepté, avec notification," if decision == "accept" else "a accepté, sans notification,"
    s.reviewed_by, s.reviewed_at, s.review_note = request.user, timezone.now(), note
    s.save()
    log.add(request.user, f"{verb} {_describe(s)}" + (f" (motif : {note})" if note else ""))
    notify.schedule(s)
    notify.schedule_decision(s, title, text)
    return Response(status=204)


# --- Résultats ---------------------------------------------------------------------------


@survey_view("GET")
def results(request, pk):
    rules.settle()
    s = _need_manager(request, pk)
    people = {} if s.anonymous else _names()

    def name_of(who):
        return people.get(who, {}).get("name", who)

    return Response({
        "responses": s.n, "questions": rules.results(s, name_of),
        "who": [] if s.anonymous else sorted(({"username": r.who, "name": name_of(r.who), "sub": people.get(r.who, {}).get("sub", "")}
                                              for r in s.responses.all()), key=lambda p: p["name"].casefold()),
    })


@survey_view("GET")
def export(request, pk):
    """Une ligne par réponse, une colonne par question. Sans nom ni date si le sondage est anonyme."""
    from caisse.exports import _cell, csv_response

    rules.settle()
    s = _need_manager(request, pk)
    questions = list(s.questions.all())
    header = [_cell(q.title) for q in questions]
    rows = [[rules.as_text(q, r.answers.get(str(q.pk))) for q in questions] for r in s.responses.all()]
    if not s.anonymous:
        people = _names()
        header = ["PG", "Nom, fam's, prom's", "Identifiant", "Répondu le"] + header
        who = [[people.get(r.who, {}).get("name", r.who), people.get(r.who, {}).get("sub", ""), r.who, r.at] for r in s.responses.all()]
        rows = sorted((w + row for w, row in zip(who, rows)), key=lambda r: r[0].casefold())
    return csv_response(slugify(s.title)[:60] or "sondage", header, rows)
