from urllib.parse import urlsplit

from django.conf import settings
from django.db import models


class PushSubscription(models.Model):
    """Un appareil (navigateur ou appli installée) abonné aux notifications d'un PG.

    `endpoint` est l'adresse que le navigateur a reçue de son service push (Google,
    Apple, Mozilla, Microsoft) ; `p256dh` et `auth` chiffrent le contenu de bout en bout :
    le service push transporte la notification sans pouvoir la lire. Supprimé quand le PG
    se désabonne, quand le service répond que l'abonnement n'existe plus, ou avec le profil.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField("vu pour la dernière fois", auto_now=True)

    class Meta:
        verbose_name = "abonnement aux notifications"
        verbose_name_plural = "abonnements aux notifications"

    @property
    def service(self) -> str:
        return urlsplit(self.endpoint).hostname or ""

    def as_webpush(self) -> dict:
        return {"endpoint": self.endpoint, "keys": {"p256dh": self.p256dh, "auth": self.auth}}

    def __str__(self):
        return f"{self.user} · {self.service}"
