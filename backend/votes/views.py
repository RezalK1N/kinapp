"""API des votes. Côté PG : la séance en cours, l'entrée, le bulletin, les résultats publiés.
Côté organisateurs (permission « votes » d'un rôle, page Administration) : tout le reste.
Chaque action d'un organisateur est écrite dans le journal de l'administration."""
from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from content import log
from content.manage import _logins, _people, _who
from content.models import Audience
from content.rights import rights_for

from . import ballot as B
from .models import Attendance, Meeting, Option, Poll

MAX_MINUTES = 7 * 24 * 60
MAX_OPTIONS = 46


def can_manage(user) -> bool:
    return "votes" in rights_for(user).perms


def _need(request):
    if not can_manage(request.user):
        raise PermissionDenied("Réservé aux organisateurs de votes.")


def _refuse(e):
    raise ValidationError({"detail": str(e)})


def _polls(meeting) -> list:
    """Scrutins de la séance, terminés si leur temps est écoulé."""
    qs = meeting.polls.prefetch_related("options", "electorate").select_related("meeting")
    polls = list(qs)
    return list(qs.all()) if B.settle(polls) else polls


def _names() -> dict:
    """Noms des PG (annuaire et comptes Kinapp), relus au plus une fois par minute."""
    people = cache.get("votes:people")
    if people is None:
        people = _people()
        cache.set("votes:people", people, 60)
    return people


# --- Lecture -------------------------------------------------------------------------


def _meeting_json(m) -> dict:
    return {"id": m.pk, "title": m.title, "state": m.state, "secured": m.secured, "door_check": m.door_check,
            "doors_open": m.doors_open, "at": m.ended_at or m.created_at}


def _poll_json(p, results: bool) -> dict:
    data = {
        "id": p.pk, "title": p.title, "association": p.association, "state": p.state, "max_choices": p.max_choices,
        "minutes": p.minutes, "closes_at": p.closes_at, "published": p.published,
        "electorate": [{"key": a.key, "label": a.label} for a in p.electorate.all()],
        "options": [{"id": o.pk, "kind": o.kind, "label": o.label, "details": o.details,
                     **({"votes": o.votes} if results else {})} for o in p.options.all()],
        "result": None,
    }
    if results:
        data["result"] = {"electors": p.electors, "voters": p.voters, "ballots": p.ballots_count, "blank": p.blank,
                          "removed": p.removed}
    return data


@api_view(["GET", "POST"])
def meetings(request):
    if request.method == "POST":
        _need(request)
        m = Meeting(created_by=request.user)
        _fill_meeting(m, request.data)
        m.save()
        log.add(request.user, f"a créé la séance de vote « {m.title} »")
        return Response(_meeting_json(m), status=201)
    manager = can_manage(request.user)
    qs = Meeting.objects.annotate(n=Count("polls", filter=~Q(polls__state=Poll.State.DRAFT)))
    if not manager:
        qs = qs.exclude(state=Meeting.State.DRAFT)
    return Response({"can_manage": manager, "meetings": [{**_meeting_json(m), "polls": m.n} for m in qs[:46]]})


@api_view(["GET", "PATCH", "DELETE"])
def meeting(request, pk):
    """GET : ce que voit un électeur. PATCH / DELETE : organisateurs."""
    m = get_object_or_404(Meeting, pk=pk)
    if request.method != "GET":
        _need(request)
        if request.method == "DELETE":
            if m.polls.exclude(state=Poll.State.DRAFT).exists():
                raise ValidationError({"detail": "Un vote a déjà été lancé : la séance se termine, elle ne s'efface pas."})
            log.add(request.user, f"a supprimé la séance de vote « {m.title} »")
            m.delete()
            return Response(status=204)
        if m.state == Meeting.State.ENDED:
            raise ValidationError({"detail": "Cette séance est terminée."})
        before = (m.secured, m.door_check)
        _fill_meeting(m, request.data)
        if m.secured != before[0] and m.polls.exclude(state=Poll.State.DRAFT).exists():
            raise ValidationError({"detail": "Un vote a déjà été lancé : qui peut voter ne change plus."})
        m.save()
        if (m.secured, m.door_check) != before:
            if not m.door_check:  # ceux qui attendaient avaient déjà tapé le bon code
                m.attendances.filter(present=False).update(present=True)
            log.add(request.user, f"a réglé la séance « {m.title} » : {_security(m)}")
        return Response(_meeting_json(m))
    if m.state == Meeting.State.DRAFT:
        raise NotFound("Séance introuvable.")
    login = B.login_of(request.user)
    mine = m.attendances.filter(username=login).first()
    polls = []
    for p in _polls(m):
        if p.state in (Poll.State.DRAFT, Poll.State.CANCELLED):
            continue
        row = _poll_json(p, results=p.published)
        row["voted"] = p.participations.filter(username=login).exists()
        row["unlocked"] = not m.secured or p.unlocks.filter(username=login).exists()
        row["why_not"] = "" if row["voted"] or p.state != Poll.State.OPEN else B.why_not(p, request.user, bool(mine and mine.present))
        polls.append(row)
    present = m.attendances.filter(present=True)
    return Response({
        **_meeting_json(m), "now": timezone.now(), "polls": polls[::-1],
        "entry": None if not m.secured else "in" if mine and mine.present else "waiting" if mine else "none",
        # Contrôle par la salle : tout le monde peut comparer avec le nombre de gens présents.
        "present": present.count(), "by_hand": present.filter(by_hand=True).count(),
    })


@api_view(["GET"])
def manage(request, pk):
    """La séance vue par un organisateur : brouillons, présents, nombre de votants, résultats."""
    _need(request)
    m = get_object_or_404(Meeting, pk=pk)
    people = _names()
    here = set(m.attendances.filter(present=True).values_list("username", flat=True))
    polls = []
    for p in _polls(m):
        row = _poll_json(p, results=p.state == Poll.State.CLOSED)
        if p.state in (Poll.State.OPEN, Poll.State.REVIEW):
            row["electors"] = B.electors(p)
        # Qui a voté, par ordre alphabétique (jamais dans l'ordre des votes), et s'il est présent.
        row["voters"] = sorted(
            ({**_who(people, u), "present": not m.secured or u in here}
             for u in p.participations.values_list("username", flat=True)),
            key=lambda v: (v["present"], v["name"].casefold()))
        row["removed"] = p.removed
        polls.append(row)
    return Response({
        **_meeting_json(m), "now": timezone.now(), "polls": polls,
        "attendances": [
            {**_who(people, a.username), "present": a.present, "by_hand": a.by_hand, "added_by": a.added_by, "at": a.at}
            for a in m.attendances.all()
        ],
        "channels": [{"key": a.key, "label": a.label, "kind": a.kind} for a in Audience.objects.filter(active=True)],
    })


# --- Séance ------------------------------------------------------------------------------


def _security(m) -> str:
    if not m.secured:
        return "vote à distance"
    return "réservée aux présents, " + ("validés à la porte" if m.door_check else "code seul")


def _text(data, field, limit, required=True) -> str:
    value = " ".join(str(data.get(field) or "").split())
    if required and not value:
        raise ValidationError({"detail": "Il manque un titre ou un nom."})
    if len(value) > limit:
        raise ValidationError({"detail": f"{limit} caractères au plus."})
    return value


def _fill_meeting(m, data):
    if "title" in data or not m.pk:
        m.title = _text(data, "title", 177)
    for field in ("secured", "door_check"):
        if field in data:
            setattr(m, field, bool(data[field]))


@api_view(["POST"])
def meeting_action(request, pk):
    """{action: start | open_doors | close_doors | end}"""
    _need(request)
    S = Meeting.State
    with transaction.atomic():
        m = get_object_or_404(Meeting.objects.select_for_update(), pk=pk)
        action = request.data.get("action")
        if action == "start" and m.state == S.DRAFT:
            m.state, m.doors_open = S.LIVE, m.secured
            text = f"a ouvert la séance de vote « {m.title} » ({_security(m)})"
        elif action in ("open_doors", "close_doors") and m.state == S.LIVE and m.secured:
            m.doors_open = action == "open_doors"
            n = m.attendances.filter(present=True).count()
            text = f"a {'ouvert' if m.doors_open else 'fermé'} les entrées de « {m.title} » ({n} présents)"
        elif action == "end" and m.state == S.LIVE:
            B.settle(m.polls.all())
            if m.polls.filter(state__in=(Poll.State.OPEN, Poll.State.REVIEW)).exists():
                raise ValidationError({"detail": "Un vote est encore en cours ou à dépouiller."})
            m.state, m.doors_open, m.ended_at = S.ENDED, False, timezone.now()
            m.attendances.filter(present=False).delete()
            text = f"a terminé la séance de vote « {m.title} »"
        else:
            raise ValidationError({"detail": "Action impossible dans l'état actuel de la séance."})
        m.save()
        log.add(request.user, text)
    return Response(_meeting_json(m))


# --- Entrée --------------------------------------------------------------------------------


@api_view(["GET"])
def code(request, pk):
    """Pour l'écran de la salle : code de l'entrée tant qu'elle est ouverte, code de chaque vote en
    cours, nombre de présents."""
    _need(request)
    m = get_object_or_404(Meeting, pk=pk)
    codes = []
    if m.state == Meeting.State.LIVE and m.secured:
        if m.doors_open:
            codes.append({"kind": "entry", "title": "", "code": B.current_code(m), "voters": None})
        codes += [{"kind": "vote", "title": p.title, "code": B.current_code(p), "voters": p.participations.count()}
                  for p in _polls(m) if p.state == Poll.State.OPEN]
    data = {"title": m.title, "codes": codes, "next_in": B.next_in(),
            "present": m.attendances.filter(present=True).count(),
            "waiting": m.attendances.filter(present=False).count()}
    return Response(data)


@api_view(["POST"])
def enter(request, pk):
    m = get_object_or_404(Meeting.objects.exclude(state=Meeting.State.DRAFT), pk=pk)
    try:
        a = B.enter(m, request.user, request.data.get("code", ""))
    except B.Refused as e:
        _refuse(e)
    return Response({"entry": "in" if a.present else "waiting"})


@api_view(["POST"])
def unlock(request, pk):
    """{code} : le code affiché dans la salle pour ce vote."""
    p = get_object_or_404(Poll.objects.select_related("meeting").exclude(state=Poll.State.DRAFT), pk=pk)
    try:
        B.unlock(p, request.user, request.data.get("code", ""))
    except B.Refused as e:
        _refuse(e)
    return Response({"unlocked": True})


@api_view(["DELETE"])
def vote_remove(request, pk, username):
    """Retire le vote d'un absent, avant le dépouillement."""
    _need(request)
    p = get_object_or_404(Poll.objects.select_related("meeting"), pk=pk)
    with transaction.atomic():
        try:
            B.remove_vote(p, username.lower())
        except B.Refused as e:
            _refuse(e)
        log.add(request.user, f"a retiré le vote de {_who(_names(), username)['name']} (absent) du vote « {p.title} »")
    return Response(status=204)


@api_view(["POST"])
def attendance_add(request, pk):
    """{username, by_hand} : valide une arrivée en attente, ou ajoute un PG à la main."""
    _need(request)
    m = get_object_or_404(Meeting, pk=pk)
    if m.state != Meeting.State.LIVE or not m.secured:
        raise ValidationError({"detail": "La séance n'est pas ouverte."})
    from accounts.roles import display_name

    people = _names()
    waiting = m.attendances.values_list("username", flat=True)
    login = (_logins([request.data.get("username", "")], people, waiting) or [None])[0]
    if login is None:
        raise ValidationError({"detail": "Choisis un PG."})
    with transaction.atomic():
        a = Attendance.objects.select_for_update().filter(meeting=m, username=login).first()
        if a is None:
            a = Attendance(meeting=m, username=login, by_hand=True)
            log.add(request.user, f"a ajouté {_who(people, login)['name']} à la main aux présents de « {m.title} »")
        if not a.present:
            a.present, a.added_by = True, display_name(request.user)[:177]
            a.save()
    return Response(status=201)


@api_view(["DELETE"])
def attendance_remove(request, pk, username):
    _need(request)
    m = get_object_or_404(Meeting, pk=pk, state=Meeting.State.LIVE)
    a = get_object_or_404(Attendance, meeting=m, username=username.lower())
    if a.present:
        log.add(request.user, f"a retiré {_who(_names(), a.username)['name']} des présents de « {m.title} »")
    a.delete()
    return Response(status=204)


# --- Scrutins -------------------------------------------------------------------------------


def _int(data, field, low, high, default):
    value = data.get(field, default)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValidationError({"detail": f"Nombre attendu entre {low} et {high}."})
    return value


def _fill_poll(p, data):
    p.title = _text(data, "title", 177)
    p.association = _text(data, "association", 77, required=False)
    p.minutes = _int(data, "minutes", 1, MAX_MINUTES, p.minutes)
    rows = data.get("options", [])
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_OPTIONS or any(not isinstance(r, dict) for r in rows):
        raise ValidationError({"detail": f"Entre 1 et {MAX_OPTIONS} choix."})
    kinds = {Option.Kind.PERSON.value, Option.Kind.TEAM.value}
    options = [Option(kind=r.get("kind") if r.get("kind") in kinds else Option.Kind.PERSON, order=i,
                      label=_text(r, "label", 177), details=_text(r, "details", 777, required=False))
               for i, r in enumerate(rows)]
    if len({o.label.casefold() for o in options}) != len(options):
        raise ValidationError({"detail": "Deux choix portent le même nom."})
    p.max_choices = _int(data, "max_choices", 1, len(options), 1)
    keys = data.get("electorate", [])
    audiences = list(Audience.objects.filter(key__in=keys)) if isinstance(keys, list) else []
    if not isinstance(keys, list) or len(audiences) != len(set(keys)):
        raise ValidationError({"detail": "Canal inconnu."})
    p.save()
    p.electorate.set(audiences)
    p.options.all().delete()
    for o in options:
        o.poll = p
    Option.objects.bulk_create(options)


@api_view(["POST"])
@transaction.atomic
def poll_create(request, pk):
    _need(request)
    m = get_object_or_404(Meeting, pk=pk)
    if m.state == Meeting.State.ENDED:
        raise ValidationError({"detail": "Cette séance est terminée."})
    p = Poll(meeting=m)
    _fill_poll(p, request.data)
    return Response(_poll_json(p, results=False), status=201)


@api_view(["PUT", "DELETE"])
@transaction.atomic
def poll_detail(request, pk):
    _need(request)
    p = get_object_or_404(Poll.objects.select_for_update(), pk=pk)
    if p.state != Poll.State.DRAFT:
        raise ValidationError({"detail": "Un vote lancé ne se modifie plus."})
    if request.method == "DELETE":
        p.delete()
        return Response(status=204)
    _fill_poll(p, request.data)
    return Response(_poll_json(p, results=False))


@api_view(["POST"])
def poll_action(request, pk):
    """{action: open | extend | close | count | cancel | publish | again, minutes?, options?}"""
    _need(request)
    p = get_object_or_404(Poll.objects.select_related("meeting"), pk=pk)
    action = request.data.get("action")
    name = f"« {p.title} »"
    try:
        with transaction.atomic():
            if action == "open":
                p = B.open_poll(p)
                text = f"a lancé le vote {name} pour {p.minutes} min"
            elif action == "extend":
                minutes = _int(request.data, "minutes", 1, 60, 1)
                p = B.extend(p, minutes)
                text = f"a prolongé le vote {name} de {minutes} min"
            elif action == "close":
                if p.state != Poll.State.OPEN:
                    raise B.Refused("Ce vote n'est pas en cours.")
                p = B.finish(p, force=True)
                text = f"a arrêté le vote {name}"
            elif action == "count":
                p = B.tally(p)
                text = (f"a dépouillé le vote {name} : {p.voters} votants, {p.ballots_count} bulletins, "
                        f"{p.removed} retirés")
            elif action == "cancel":
                p = B.cancel(p)
                text = f"a annulé le vote {name}, bulletins détruits sans être lus"
            elif action == "publish":
                if p.state != Poll.State.CLOSED or p.published:
                    raise B.Refused("Il n'y a pas de résultat à publier.")
                p.published = True
                p.save(update_fields=["published"])
                text = f"a publié le résultat du vote {name}"
            elif action == "again":
                return Response(_poll_json(_again(p, request.data), results=False), status=201)
            else:
                raise B.Refused("Action inconnue.")
            log.add(request.user, text)
    except B.Refused as e:
        _refuse(e)
    return Response(_poll_json(p, results=p.state == Poll.State.CLOSED))


def _again(p, data) -> Poll:
    """Second tour, ou vote à refaire : un brouillon avec les mêmes réglages et les choix gardés."""
    if p.state not in (Poll.State.CLOSED, Poll.State.CANCELLED) or p.meeting.state == Meeting.State.ENDED:
        raise B.Refused("Impossible de refaire ce vote maintenant.")
    keep = data.get("options")
    old = [o for o in p.options.exclude(kind=Option.Kind.AGAINST) if not isinstance(keep, list) or o.pk in keep]
    if not old:
        raise B.Refused("Garde au moins un choix.")
    base = p.title.removesuffix(" (nouveau tour)")
    new = Poll.objects.create(meeting=p.meeting, title=f"{base[:160]} (nouveau tour)", association=p.association,
                              max_choices=min(p.max_choices, len(old)), minutes=p.minutes)
    new.electorate.set(p.electorate.all())
    Option.objects.bulk_create([Option(poll=new, kind=o.kind, label=o.label, details=o.details, order=i)
                                for i, o in enumerate(old)])
    return new


@api_view(["POST"])
def vote(request, pk):
    """{choices: [ids]} ; liste vide = vote blanc. Définitif."""
    p = get_object_or_404(Poll.objects.select_related("meeting").exclude(state=Poll.State.DRAFT), pk=pk)
    try:
        B.cast(p, request.user, request.data.get("choices"))
    except B.Refused as e:
        _refuse(e)
    return Response({"voted": True}, status=201)
