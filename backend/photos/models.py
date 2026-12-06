"""Albums et photos lus sur le NAS (dossiers Synology Drive), et demandes de retrait.

Le NAS reste la seule source : ces tables ne sont qu'un index (chemin, taille, date) et
l'état propre à Kinapp (album publié ou non, photo masquée). Rien n'est jamais écrit sur
le NAS.
"""
from django.conf import settings
from django.db import models


class Album(models.Model):
    """Un dossier du NAS. Créé caché par l'indexation : un admin choisit de le publier."""

    path = models.CharField("dossier sur le NAS", max_length=1000, unique=True)
    title = models.CharField("titre", max_length=200)
    date = models.DateField("date", null=True, blank=True, help_text="Sert au tri (plus récent en haut).")
    visible = models.BooleanField("publié", default=False,
                                  help_text="Visible par les PG connectés. Rien n'est montré tant que ce n'est pas coché.")
    cover = models.ForeignKey("Photo", verbose_name="couverture", null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="+")
    photo_count = models.PositiveIntegerField("photos prêtes", default=0, editable=False)
    missing = models.BooleanField("absent du NAS", default=False, editable=False,
                                  help_text="Le dossier n'a pas été retrouvé à la dernière indexation.")
    indexed_at = models.DateTimeField("dernière indexation", null=True, blank=True, editable=False)
    last_error = models.CharField("dernière erreur", max_length=300, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "title"]

    def __str__(self):
        return self.title


class Photo(models.Model):
    album = models.ForeignKey(Album, on_delete=models.CASCADE, related_name="photos")
    path = models.CharField("fichier sur le NAS", max_length=1000, unique=True)
    name = models.CharField("nom", max_length=255)
    size = models.BigIntegerField("taille (octets)", default=0)
    mtime = models.BigIntegerField("modifié (horodatage NAS)", default=0)
    taken_at = models.DateTimeField("prise le", null=True, blank=True)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    # ready = miniatures faites ; missing = fichier disparu du NAS ; failed = illisible.
    ready = models.BooleanField(default=False)
    missing = models.BooleanField(default=False)
    failed = models.BooleanField(default=False)
    hidden = models.BooleanField("masquée", default=False,
                                 help_text="Masquée dans Kinapp (le fichier reste sur le NAS).")

    class Meta:
        ordering = ["taken_at", "name"]
        indexes = [models.Index(fields=["album", "ready", "hidden", "missing"])]

    def __str__(self):
        return self.name

    @property
    def shown(self) -> bool:
        return self.ready and not self.hidden and not self.missing


class RemovalRequest(models.Model):
    """« Demander le retrait » : la photo est masquée tout de suite ; un admin confirme
    (elle reste masquée) ou refuse (elle réapparaît)."""

    PENDING, ACCEPTED, REFUSED = "pending", "accepted", "refused"
    STATUSES = [(PENDING, "à traiter"), (ACCEPTED, "retirée"), (REFUSED, "refusée (photo remise)")]

    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name="removal_requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             verbose_name="demandé par")
    reason = models.CharField("motif", max_length=500, blank=True)
    status = models.CharField("état", max_length=10, choices=STATUSES, default=PENDING)
    created_at = models.DateTimeField("demandé le", auto_now_add=True)
    handled_at = models.DateTimeField("traité le", null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "demande de retrait"
        verbose_name_plural = "demandes de retrait"

    def __str__(self):
        return f"Retrait de {self.photo}"


class QuotaAlert(models.Model):
    """Un PG a dépassé une limite du jour (compte volé qui aspire les photos ?)."""

    KINDS = [("thumb", "miniatures"), ("large", "photos en grand"), ("original", "originaux")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, verbose_name="compte")
    day = models.DateField("jour")
    kind = models.CharField("limite", max_length=10, choices=KINDS)
    created_at = models.DateTimeField("bloqué à", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("user", "day", "kind")]
        verbose_name = "alerte de limite"
        verbose_name_plural = "alertes de limite"

    def __str__(self):
        return f"{self.user} : {self.get_kind_display()} ({self.day})"
