import uuid

from django.conf import settings
from django.db import models


class RechargeRequest(models.Model):
    """Une demande de rechargement Kfet lancée depuis Kinapp.

    Kinapp ne fait que demander à la VM HelloAsso un lien de paiement et le suivre :
    le paiement se fait chez HelloAsso, et c'est la VM (son webhook) qui crédite la
    Kfet, comme pour hello.rezal.fr. Rien ici n'est jamais écrit dans GestionKIN.
    """

    CREATED, REDIRECTED, FAILED, CREDITED = "created", "redirected", "failed", "credited"
    STATUSES = [(CREATED, "créée"), (REDIRECTED, "envoyé vers HelloAsso"), (FAILED, "échec"),
                (CREDITED, "crédit vu dans la Kfet")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="recharges", verbose_name="payeur (compte Kinapp)",
                             help_text="Vide si le PG a supprimé son profil Kinapp : la trace du paiement reste.")
    kfet_user_id = models.PositiveIntegerField("fiche Kfet créditée")
    kfet_label = models.CharField("PG crédité", max_length=200, blank=True)
    amount_cents = models.PositiveIntegerField("montant (centimes)")
    status = models.CharField("état", max_length=12, choices=STATUSES, default=CREATED)
    checkout_intent_id = models.CharField("checkout HelloAsso", max_length=40, blank=True)
    order_ref = models.PositiveIntegerField("ligne consos_lydia", null=True, blank=True,
                                            help_text="Ligne « en attente » créée par la VM, envoyée à HelloAsso.")
    payer_prefilled = models.BooleanField("payeur prérempli", null=True)
    kfet_conso_id = models.PositiveIntegerField("ligne Kfet du crédit", null=True, blank=True,
                                                help_text="consos.id du crédit vu dans la Kfet.")
    error = models.CharField("erreur", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    credited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "rechargement"
        verbose_name_plural = "rechargements"

    def __str__(self):
        return f"{self.amount_cents / 100:.2f} € -> {self.kfet_label or self.kfet_user_id}"
