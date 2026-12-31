"""Sondages (à la place des Google Forms). Rien à voir avec les votes d'élection (`votes/`).

Règles dans `surveys/rules.py`, API dans `surveys/views.py`.

Anonymat : une seule réponse par PG, modifiable jusqu'à la clôture, demande de retrouver SA réponse.
Pour un sondage anonyme, `Response.who` n'est donc pas l'identifiant mais une empreinte (HMAC) que
seul le serveur sait refaire, remplacée par du hasard à la clôture (`rules.settle`). Ni date ni
numéro d'ordre dans ces réponses-là : ne pas en ajouter.
"""
import secrets
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from content.models import Audience, ReviewFields


def new_secret() -> str:
    return secrets.token_hex(32)


class Survey(ReviewFields):
    """`status` (repris des infos) : publié, en attente de validation ou refusé, selon les droits de
    l'auteur sur les canaux visés. `notify` est à part : la notification attend toujours Com int."""

    class Notify(models.TextChoices):
        NO = "no", "pas de notification"
        ASKED = "asked", "demandée à Com int"
        ACCEPTED = "accepted", "acceptée"
        REFUSED = "refused", "refusée"

    title = models.CharField("titre", max_length=177)
    description = models.TextField("présentation", max_length=4000, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="surveys")
    # Toute la rez, ou les membres d'au moins un des canaux. Jamais déduit d'une liste vide : un
    # canal supprimé ne doit pas ouvrir le sondage à tout le monde.
    everyone = models.BooleanField("pour toute la rez", default=False)
    audiences = models.ManyToManyField(Audience, blank=True, related_name="surveys", verbose_name="pour")
    anonymous = models.BooleanField("anonyme", default=False)
    closes_at = models.DateTimeField("clôture")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    notify = models.CharField("notification", max_length=8, choices=Notify.choices, default=Notify.NO)
    notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    secret = models.CharField(max_length=64, default=new_secret, editable=False)
    sealed = models.BooleanField("réponses détachées de leur auteur", default=False, editable=False)

    only_author = False  # comme une info pour notifs.push.recipients

    class Meta:
        ordering = ["closes_at", "id"]
        verbose_name = "sondage"

    @property
    def is_closed(self) -> bool:
        return self.closes_at <= timezone.now()

    def __str__(self):
        return self.title


class SurveyAdmin(models.Model):
    """Un PG désigné par l'auteur : il voit les résultats, les exporte et peut clore."""

    survey = models.ForeignKey(Survey, on_delete=models.CASCADE, related_name="admins")
    username = models.CharField(max_length=150)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["survey", "username"], name="surveys_admin_unique")]


class Question(models.Model):
    class Kind(models.TextChoices):
        SINGLE = "single", "choix unique"
        MULTIPLE = "multiple", "choix multiples"
        TEXT = "text", "texte libre"
        RATING = "rating", "note de 1 à 5"
        DATE = "date", "date ou créneau"

    survey = models.ForeignKey(Survey, on_delete=models.CASCADE, related_name="questions")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    title = models.CharField("question", max_length=277)
    required = models.BooleanField("obligatoire", default=False)
    order = models.PositiveSmallIntegerField(default=0)
    # Choix : [{id, label}]. Date : créneaux proposés [{id, label, date, start, end}], ou vide si
    # chacun donne sa propre date.
    options = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["order", "id"]


class Response(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    survey = models.ForeignKey(Survey, on_delete=models.CASCADE, related_name="responses")
    # Identifiant niki, ou empreinte si le sondage est anonyme.
    who = models.CharField(max_length=150)
    answers = models.JSONField(default=dict)  # {id de la question: réponse}, voir rules.read_answers
    at = models.DateTimeField(null=True, blank=True)  # toujours vide si le sondage est anonyme

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["survey", "who"], name="surveys_une_reponse_par_pg")]
