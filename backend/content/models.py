from django.conf import settings
from django.db import models


class News(models.Model):
    title = models.CharField("titre", max_length=177)
    body = models.TextField("texte", blank=True)
    image = models.ImageField(upload_to="news/%Y/%m/", blank=True)
    pinned = models.BooleanField("épinglée", default=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="news")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-pinned", "-created_at"]
        verbose_name = "actu"
        verbose_name_plural = "actus"

    def __str__(self):
        return self.title


class Event(models.Model):
    """Un créneau de l'agenda. Assez général pour accueillir plusieurs sources :
    les événements publiés dans Kinapp (`kinapp`) et, plus tard, le planning de
    l'école importé par une synchro (`ecole`), repérés par `external_id`."""

    class Source(models.TextChoices):
        KINAPP = "kinapp", "Kinapp"
        ECOLE = "ecole", "École"

    source = models.CharField(max_length=23, choices=Source.choices, default=Source.KINAPP)
    external_id = models.CharField("identifiant côté source", max_length=177, blank=True)
    title = models.CharField("titre", max_length=177)
    description = models.TextField(blank=True)
    location = models.CharField("lieu", max_length=177, blank=True)
    start = models.DateTimeField("début")
    end = models.DateTimeField("fin", null=True, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="events")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["start"]
        verbose_name = "événement"
        indexes = [models.Index(fields=["start"]), models.Index(fields=["end"])]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "external_id"], condition=~models.Q(external_id=""), name="event_unique_external_id"
            )
        ]

    @property
    def editable_in_kinapp(self):
        """Les événements importés d'une autre source sont réécrits par la synchro."""
        return self.source == self.Source.KINAPP

    def __str__(self):
        return self.title
