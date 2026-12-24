"""Règles des votes : codes, droit de vote, urne, retraits, dépouillement. Seul endroit qui écrit
`Unlock`, `Participation` et `Ballot`.

Deux codes à 6 chiffres (Rézal, 2026-12-24), affichés dans la salle :
1. celui de l'entrée, tapé une fois en arrivant ; il ne marche plus quand l'amphi démarre
   (`doors_open`, coupé aussi au lancement d'un vote) ;
2. celui du vote, un par scrutin, à taper pour ouvrir son bulletin.
Chacun change toutes les STEP secondes (le précédent reste accepté, le temps de le taper) : envoyé
à quelqu'un resté chez lui, il ne sert vite plus à rien. Contre un envoi immédiat, il y a la
liste des votants, relue par les organisateurs avant le dépouillement, et la validation à la
porte (`door_check`, facultative).

Déroulé d'un scrutin : OPEN (on vote) -> REVIEW (temps écoulé ou arrêté : les organisateurs
regardent qui a voté et retirent les absents, `remove_vote`) -> CLOSED (`tally`). Aucun résultat,
même partiel, n'existe avant le dépouillement, et aucun retrait n'est possible après : on ne
peut donc pas retirer un vote en sachant ce qu'il change.
"""
import base64
import hashlib
import hmac
import time
import uuid
from collections import Counter
from datetime import timedelta

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache, caches
from django.db import transaction
from django.utils import timezone

from .models import Attendance, Ballot, Meeting, Option, Participation, Poll, Unlock

STEP = 30
GRACE = timedelta(seconds=3)  # bulletin envoyé à la dernière seconde
MAX_TRIES, TRIES_WINDOW = 10, 300


class Refused(Exception):
    """Refus montré tel quel au PG."""


def login_of(user) -> str:
    return user.get_username().lower()


# --- Codes -----------------------------------------------------------------------


def _code(secret: str, step: int) -> str:
    digest = hmac.new(secret.encode(), str(step).encode(), hashlib.sha256).digest()
    return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"


def current_code(holder) -> str:
    """Code du moment d'une séance (entrée) ou d'un scrutin (vote)."""
    return _code(holder.secret, int(time.time() // STEP))


def next_in() -> float:
    return STEP - time.time() % STEP


def _check(holder, user, code):
    shared, key = caches["shared"], f"vote-code:{holder._meta.model_name}:{holder.pk}:{user.pk}"
    tries = shared.get(key, 0)
    if tries >= MAX_TRIES:
        raise Refused("Trop de codes faux. Attends 5 minutes ou vois avec un organisateur.")
    step = int(time.time() // STEP)
    given = "".join(c for c in str(code) if c.isascii() and c.isdigit())
    if not any(hmac.compare_digest(given, _code(holder.secret, s)) for s in (step, step - 1)):
        shared.set(key, tries + 1, TRIES_WINDOW)
        raise Refused("Ce code n'est pas le bon, ou il vient de changer. Regarde l'écran.")


def enter(meeting, user, code: str) -> Attendance:
    """Premier code : le PG est présent, ou en attente de validation à la porte."""
    if meeting.state != Meeting.State.LIVE or not meeting.secured:
        raise Refused("Il n'y a pas d'entrée à passer pour cette séance.")
    login = login_of(user)
    known = meeting.attendances.filter(username=login).first()
    if known:
        return known
    if not meeting.doors_open:
        raise Refused("L'amphi a démarré, les entrées sont fermées. Vois avec un organisateur dans la salle.")
    _check(meeting, user, code)
    return Attendance.objects.get_or_create(
        meeting=meeting, username=login, defaults={"present": not meeting.door_check}
    )[0]


def unlock(poll, user, code: str):
    """Deuxième code : ouvre le bulletin d'un PG présent."""
    if poll.state != Poll.State.OPEN or timezone.now() > poll.closes_at:
        raise Refused("Le vote est terminé.")
    if reason := why_not(poll, user, is_present(poll.meeting, user)):
        raise Refused(reason)
    if poll.meeting.secured:
        _check(poll, user, code)
    Unlock.objects.get_or_create(poll=poll, username=login_of(user))


# --- Droit de vote -----------------------------------------------------------------


def _in_electorate(user, audiences) -> bool:
    """Membre d'un des canaux. La prom's est celle de la Kfet, de niki ou de l'arbre, jamais
    celle saisie dans le Profil : il suffirait de la changer pour voter."""
    from content import audiences as A
    from content.rights import trusted_proms

    if not audiences:
        return True
    proms = trusted_proms(user) if any(a.kind == a.Kind.PROMS for a in audiences) else set()
    groups = A.user_groups(user) if any(a.kind == a.Kind.GROUP for a in audiences) else set()
    return any(A.is_member(user, a, groups, proms) for a in audiences)


def why_not(poll, user, present: bool) -> str:
    """Pourquoi ce PG ne peut pas voter à ce scrutin, ou vide s'il peut."""
    if poll.meeting.secured and not present:
        return "Réservé aux PG présents dans la salle."
    audiences = list(poll.electorate.all())
    if not _in_electorate(user, audiences):
        return f"Réservé à : {', '.join(a.label for a in audiences)}."
    return ""


def is_present(meeting, user) -> bool:
    return meeting.attendances.filter(username=login_of(user), present=True).exists()


def count_electors(poll) -> int | None:
    """Combien de PG peuvent voter. None : vote à distance ouvert à tous (nombre inconnu)."""
    audiences = list(poll.electorate.all())
    if not poll.meeting.secured and not audiences:
        return None
    if not audiences:
        return poll.meeting.attendances.filter(present=True).count()
    users = get_user_model().objects.filter(is_active=True).select_related("profile")
    if poll.meeting.secured:
        logins = set(poll.meeting.attendances.filter(present=True).values_list("username", flat=True))
        users = [u for u in users if login_of(u) in logins]
    return sum(_in_electorate(u, audiences) for u in users)


def electors(poll) -> int | None:
    """Le même, gardé 15 s : la page des organisateurs le redemande toutes les 4 s."""
    if not poll.electorate.all():
        return count_electors(poll)
    key = f"vote-electors:{poll.pk}"
    n = cache.get(key)
    if n is None:
        n = count_electors(poll)
        cache.set(key, n, 15)
    return n


# --- Urne ------------------------------------------------------------------------------


def _fernet() -> Fernet:
    """La base seule (une sauvegarde) ne suffit pas à relier un PG à son bulletin."""
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"kinapp-vote:" + settings.SECRET_KEY.encode()).digest()))


def _lock(poll) -> Poll:
    return Poll.objects.select_for_update(of=("self",)).select_related("meeting").get(pk=poll.pk)


@transaction.atomic
def cast(poll, user, choices):
    """Met un bulletin dans l'urne. Le scrutin est verrouillé : deux envois simultanés du même PG
    passent l'un après l'autre, le second est refusé."""
    poll = _lock(poll)
    if poll.state != Poll.State.OPEN or timezone.now() > poll.closes_at + GRACE:
        raise Refused("Le vote est terminé.")
    if reason := why_not(poll, user, is_present(poll.meeting, user)):
        raise Refused(reason)
    if not isinstance(choices, list) or any(isinstance(c, bool) or not isinstance(c, int) for c in choices):
        raise Refused("Bulletin illisible.")
    options = {o.pk: o for o in poll.options.all()}
    if len(set(choices)) != len(choices) or not set(choices) <= options.keys():
        raise Refused("Bulletin illisible.")
    if len(choices) > poll.max_choices:
        raise Refused(f"{poll.max_choices} choix au plus.")
    login = login_of(user)
    if poll.meeting.secured and not poll.unlocks.filter(username=login).exists():
        raise Refused("Tape d'abord le code affiché dans la salle.")
    if poll.participations.filter(username=login).exists():
        raise Refused("Tu as déjà voté.")
    b = Ballot.objects.create(poll=poll, choices=sorted(choices))
    Participation.objects.create(poll=poll, username=login, envelope=_fernet().encrypt(b.pk.bytes).decode())


@transaction.atomic
def remove_vote(poll, username: str) -> Poll:
    """Retire le vote de quelqu'un qui n'est pas dans la salle, sans lire son bulletin, et le
    retire des présents. Impossible une fois le vote dépouillé."""
    poll = _lock(poll)
    if poll.state not in (Poll.State.OPEN, Poll.State.REVIEW) or not poll.meeting.secured:
        raise Refused("On ne peut plus retirer de vote.")
    p = poll.participations.filter(username=username).first()
    if p is None:
        raise Refused("Ce PG n'a pas voté.")
    poll.ballots.filter(pk=uuid.UUID(bytes=_fernet().decrypt(p.envelope.encode()))).delete()
    p.delete()
    poll.unlocks.filter(username=username).delete()
    poll.meeting.attendances.filter(username=username).delete()
    poll.removed += 1
    poll.save(update_fields=["removed"])
    return poll


@transaction.atomic
def open_poll(poll) -> Poll:
    poll = _lock(poll)
    if poll.state != Poll.State.DRAFT:
        raise Refused("Ce vote a déjà été lancé.")
    if poll.meeting.state != Meeting.State.LIVE:
        raise Refused("Ouvre d'abord la séance.")
    options = list(poll.options.all())
    if not options:
        raise Refused("Ajoute au moins un choix.")
    if len(options) == 1:  # seul en lice : il faut pouvoir voter contre
        Option.objects.create(poll=poll, kind=Option.Kind.AGAINST, label="Contre", order=options[0].order + 1)
        poll.max_choices = 1
    poll.state = Poll.State.OPEN
    poll.closes_at = timezone.now() + timedelta(minutes=poll.minutes)
    poll.save()
    # Un vote commence : l'amphi a démarré, le code de l'entrée ne marche plus.
    Meeting.objects.filter(pk=poll.meeting_id).update(doors_open=False)
    return poll


@transaction.atomic
def extend(poll, minutes: int) -> Poll:
    poll = _lock(poll)
    if poll.state != Poll.State.OPEN or timezone.now() > poll.closes_at:
        raise Refused("Le vote est terminé.")
    poll.closes_at += timedelta(minutes=minutes)
    poll.save(update_fields=["closes_at"])
    return poll


@transaction.atomic
def finish(poll, force=False) -> Poll:
    """Fin du vote : plus de bulletin accepté, place au contrôle des votants.
    `force` : un organisateur arrête le vote avant la fin du temps."""
    poll = _lock(poll)
    if poll.state == Poll.State.OPEN and (force or timezone.now() > poll.closes_at + GRACE):
        poll.state = Poll.State.REVIEW
        poll.closes_at = min(poll.closes_at, timezone.now())
        poll.save(update_fields=["state", "closes_at"])
    return poll


@transaction.atomic
def tally(poll) -> Poll:
    """Dépouille : compte les voix, note les totaux, détruit bulletins et enveloppes."""
    poll = _lock(poll)
    if poll.state != Poll.State.REVIEW:
        raise Refused("Ce vote n'est pas à dépouiller.")
    votes, ballots, blank = Counter(), 0, 0
    for choices in poll.ballots.values_list("choices", flat=True):
        ballots += 1
        blank += not choices
        votes.update(choices)
    for o in poll.options.all():
        o.votes = votes[o.pk]
        o.save(update_fields=["votes"])
    poll.electors = count_electors(poll)
    poll.voters = poll.participations.count()
    poll.ballots_count, poll.blank = ballots, blank
    poll.state = Poll.State.CLOSED
    poll.save()
    poll.participations.update(envelope="")
    poll.unlocks.all().delete()
    if poll.voters == ballots:  # sinon anomalie : on garde l'urne pour comprendre
        poll.ballots.all().delete()
    return poll


@transaction.atomic
def cancel(poll) -> Poll:
    """Annule un vote pas encore dépouillé : les bulletins sont détruits sans être lus."""
    poll = _lock(poll)
    if poll.state not in (Poll.State.OPEN, Poll.State.REVIEW):
        raise Refused("Seul un vote pas encore dépouillé s'annule.")
    poll.ballots.all().delete()
    poll.participations.all().delete()
    poll.unlocks.all().delete()
    poll.state = Poll.State.CANCELLED
    poll.save(update_fields=["state"])
    return poll


def settle(polls) -> bool:
    """Termine les votes dont le temps est écoulé. Vrai si quelque chose a changé."""
    late = [p for p in polls if p.state == Poll.State.OPEN and timezone.now() > p.closes_at + GRACE]
    for p in late:
        finish(p)
    return bool(late)


def purge() -> int:
    """Efface qui était présent et qui a voté, KINAPP_VOTE_DAYS jours après la fin de la séance
    (ou sa création si personne ne l'a terminée). Les résultats restent."""
    from django.db.models import Q

    settle(Poll.objects.filter(state=Poll.State.OPEN))
    limit = timezone.now() - timedelta(days=settings.KINAPP_VOTE_DAYS)
    for p in Poll.objects.filter(state=Poll.State.REVIEW, closes_at__lt=limit):
        tally(p)  # oublié par les organisateurs : l'urne ne reste pas pleine
    old = Meeting.objects.filter(Q(ended_at__lt=limit) | Q(ended_at__isnull=True, created_at__lt=limit)).exclude(
        polls__state=Poll.State.OPEN)
    old = list(old.values_list("pk", flat=True))
    n = Attendance.objects.filter(meeting__in=old).delete()[0]
    return n + Participation.objects.filter(poll__meeting__in=old).delete()[0]
