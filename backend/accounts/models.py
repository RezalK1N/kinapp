from django.conf import settings
from django.db import models


class Profile(models.Model):
    """Copie légère des infos du PG, rafraîchie à chaque connexion.

    La source de vérité reste niki (identité) et le LDAP (droits) : rien ici n'est
    édité à la main, on écrase à chaque login.
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    bucque = models.CharField(max_length=100, blank=True)
    fams = models.CharField("fam's", max_length=20, blank=True)
    proms = models.CharField("prom's", max_length=20, blank=True)
    roles = models.JSONField(default=list, blank=True)
    # Seul réglage propre à Kinapp : le PG peut masquer son numéro dans l'annuaire.
    hide_phone = models.BooleanField("masquer mon numéro", default=False)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "profil"

    def __str__(self):
        return self.bucque or self.user.get_username()
