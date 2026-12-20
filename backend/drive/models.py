from django.conf import settings
from django.db import models


class DriveSession(models.Model):
    """Session File Station ouverte sur le NAS au nom d'un PG. Seul le jeton (sid) est
    gardé, chiffré ; jamais le mot de passe. Une par PG, partagée par ses appareils."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="drive_session")
    account = models.CharField(max_length=150)
    sid_encrypted = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    last_used = models.DateTimeField(auto_now=True)
    expires = models.DateTimeField()

    class Meta:
        verbose_name = "connexion au Drive"
        verbose_name_plural = "connexions au Drive"

    def __str__(self):
        return f"Drive de {self.user}"


class OfficeSession(models.Model):
    """Ouverture d'un document dans l'éditeur : le jeton de l'URL donnée au serveur de
    documents pour lire le fichier et le rendre (callback). `key` = version du fichier,
    commune à ceux qui l'éditent ensemble."""

    token = models.CharField(max_length=64, unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    path = models.CharField(max_length=4096)
    key = models.CharField(max_length=64, db_index=True)
    can_edit = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField()
    saved = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "document ouvert"
        verbose_name_plural = "documents ouverts"
