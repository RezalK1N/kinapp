from django.conf import settings
from django.db import models


class LiseDevice(models.Model):
    """Accès d'un appareil aux notes et absences d'un PG. `blob` est illisible sans la clé
    gardée par l'appareil (voir `coffre.py`) : rien à montrer dans l'admin."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lise_devices")
    selector = models.CharField(max_length=32, unique=True)
    blob = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField(db_index=True)

    class Meta:
        verbose_name = "appareil relié à Lise"
        verbose_name_plural = "appareils reliés à Lise"

    def __str__(self):
        return f"Appareil n° {self.pk}"
