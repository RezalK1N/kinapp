from django.conf import settings
from django.db import models


class KfetLink(models.Model):
    """Lien compte Kinapp (niki) -> fiche PG de GestionKIN (users.id).

    niki et la Kfet n'ont pas d'identifiant commun : le lien est trouvé
    automatiquement (email, puis nom + prénom + prom's) ou saisi dans /admin.
    """

    MANUAL, PHONE, EMAIL, NAME, CLAIM = "manual", "phone", "email", "name", "claim"
    METHODS = [(MANUAL, "à la main (admin)"), (PHONE, "téléphone"), (EMAIL, "email"), (NAME, "prénom + nom"),
               (CLAIM, "demande du PG")]
    LINKED, PENDING = "linked", "pending"
    STATUSES = [(LINKED, "relié"), (PENDING, "à valider")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="kfet_link")
    kfet_user_id = models.PositiveIntegerField("id GestionKIN", null=True, blank=True,
                                               help_text="Vide = aucune fiche Kfet trouvée.")
    method = models.CharField("trouvé par", max_length=10, choices=METHODS, default=MANUAL)
    status = models.CharField("état", max_length=10, choices=STATUSES, default=LINKED)
    validated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+", verbose_name="validé par")
    checked_at = models.DateTimeField(auto_now=True)
    # Dernier état vu par kfet.solde (jamais le montant) ; vide = pas encore regardé.
    balance_low = models.BooleanField("solde sous le seuil", null=True, editable=False)

    class Meta:
        verbose_name = "lien Kfet"
        verbose_name_plural = "liens Kfet"

    def __str__(self):
        return f"{self.user} -> {self.kfet_user_id}"


class StatsSnapshot(models.Model):
    """Stats générales précalculées (partagées entre les workers)."""

    key = models.CharField(max_length=40, unique=True)
    data = models.JSONField()
    computed_at = models.DateTimeField()
