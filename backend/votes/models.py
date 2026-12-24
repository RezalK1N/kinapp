"""Votes et élections de la rez (logique dans `votes/ballot.py`, API dans `votes/views.py`).

Une séance (« Élections du 12 janvier ») regroupe plusieurs scrutins (un par association) : on
est marqué présent une seule fois à l'entrée.

Secret du vote : une double enveloppe, comme pour un vote par correspondance.
- `Participation` dit qui a voté (montré aux organisateurs), `Ballot` ce qu'il y a dans l'urne.
- Jusqu'au dépouillement, `Participation.envelope` relie les deux, chiffré : c'est ce qui permet de
  retirer le vote d'un absent sans le lire. Aucune page ne montre le contenu d'un bulletin.
- Au dépouillement, les voix sont comptées, puis bulletins et enveloppes sont détruits : plus rien
  ne dit qui a voté quoi.
Ni date ni numéro d'ordre dans ces deux tables : ne pas en ajouter.
"""
import secrets
import uuid

from django.conf import settings
from django.db import models


def new_secret() -> str:
    return secrets.token_hex(32)


class Meeting(models.Model):
    class State(models.TextChoices):
        DRAFT = "draft", "en préparation"
        LIVE = "live", "en cours"
        ENDED = "ended", "terminée"

    title = models.CharField("titre", max_length=177)
    # Sécurisée : seuls les PG marqués présents votent. Sinon tout PG concerné vote d'où il veut.
    secured = models.BooleanField("réservée aux présents", default=True)
    # Avec le code de l'entrée, un organisateur doit encore confirmer chaque arrivée.
    door_check = models.BooleanField("arrivées validées par un organisateur", default=False)
    doors_open = models.BooleanField("entrées ouvertes", default=False)
    secret = models.CharField(max_length=64, default=new_secret, editable=False)
    state = models.CharField("état", max_length=5, choices=State.choices, default=State.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "séance de vote"
        verbose_name_plural = "séances de vote"

    def __str__(self):
        return self.title


class Attendance(models.Model):
    """Un PG à l'entrée d'une séance : il attend la validation, ou il est présent.
    Par identifiant niki : on peut ajouter à la main quelqu'un qui n'a jamais ouvert Kinapp."""

    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="attendances")
    username = models.CharField(max_length=150)
    present = models.BooleanField(default=False)
    by_hand = models.BooleanField("ajouté à la main", default=False)
    added_by = models.CharField("validé ou ajouté par", max_length=177, blank=True)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["at", "id"]
        constraints = [models.UniqueConstraint(fields=["meeting", "username"], name="votes_une_presence_par_pg")]


class Poll(models.Model):
    """Un scrutin : une question (« Bureau de l'Elec »), des choix, un temps pour voter."""

    class State(models.TextChoices):
        DRAFT = "draft", "en préparation"
        OPEN = "open", "ouvert"
        REVIEW = "review", "fini, à dépouiller"
        CLOSED = "closed", "dépouillé"
        CANCELLED = "cancelled", "annulé"

    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="polls")
    title = models.CharField("titre", max_length=177)
    association = models.CharField("association", max_length=77, blank=True)
    # Vide = tous les PG présents. Sinon les membres d'au moins un de ces canaux.
    electorate = models.ManyToManyField("content.Audience", blank=True, related_name="+", verbose_name="qui vote")
    max_choices = models.PositiveSmallIntegerField("choix au plus", default=1)
    minutes = models.PositiveSmallIntegerField("durée (minutes)", default=5)
    state = models.CharField("état", max_length=9, choices=State.choices, default=State.DRAFT)
    closes_at = models.DateTimeField(null=True, blank=True)
    # Deuxième code, affiché dans la salle pendant le vote (séance réservée aux présents).
    secret = models.CharField(max_length=64, default=new_secret, editable=False)
    removed = models.PositiveIntegerField("votes retirés (absents)", default=0)
    published = models.BooleanField("résultat publié", default=False)
    # Remplis au dépouillement.
    electors = models.PositiveIntegerField("inscrits", null=True, blank=True)
    voters = models.PositiveIntegerField("votants", null=True, blank=True)
    ballots_count = models.PositiveIntegerField("bulletins", null=True, blank=True)
    blank = models.PositiveIntegerField("votes blancs", null=True, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "scrutin"

    def __str__(self):
        return self.title


class Option(models.Model):
    """Un choix : une personne, une team (ses membres dans `details`), ou « Contre »."""

    class Kind(models.TextChoices):
        PERSON = "person", "personne"
        TEAM = "team", "team"
        AGAINST = "against", "contre"

    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options")
    kind = models.CharField(max_length=7, choices=Kind.choices, default=Kind.PERSON)
    label = models.CharField("nom", max_length=177)
    details = models.CharField("membres ou précision", max_length=777, blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    votes = models.PositiveIntegerField("voix", null=True, blank=True)

    class Meta:
        ordering = ["order", "id"]


class Unlock(models.Model):
    """Ce PG a tapé le code affiché dans la salle pour ce scrutin : il peut remplir son bulletin."""

    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="unlocks")
    username = models.CharField(max_length=150)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["poll", "username"], name="votes_un_code_par_pg")]


class Participation(models.Model):
    """Ce PG a voté à ce scrutin. Sans date : l'ordre des votes ne doit pas se retrouver."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="participations")
    username = models.CharField(max_length=150)
    envelope = models.TextField(blank=True, editable=False)  # identifiant chiffré du bulletin, vidé au dépouillement

    class Meta:
        constraints = [models.UniqueConstraint(fields=["poll", "username"], name="votes_un_vote_par_pg")]


class Ballot(models.Model):
    """Un bulletin dans l'urne, sans le nom de son auteur. Détruit au dépouillement."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="ballots")
    choices = models.JSONField(default=list)  # identifiants d'Option ; vide = vote blanc
