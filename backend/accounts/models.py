from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver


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
    niki_phone = models.CharField("téléphone niki", max_length=30, blank=True,
                                  help_text="Sert seulement à retrouver la fiche Kfet.")
    # Réglages propres à Kinapp, saisis par le PG lui-même (jamais écrits dans niki).
    hide_phone = models.BooleanField("masquer mon numéro", default=False)
    # Nom affiché dans l'annuaire et sur ses publications. Jamais utilisé pour reconnaître le PG
    # (fiche Kfet, arbre de fam's, paiement) : là, c'est toujours le nom de niki.
    custom_first_name = models.CharField("prénom saisi", max_length=46, blank=True)
    custom_last_name = models.CharField("nom saisi", max_length=46, blank=True)
    custom_bucque = models.CharField("bucque saisie", max_length=46, blank=True,
                                     help_text="Prime sur la bucque de niki (souvent vide).")
    kgibs = models.CharField("kgib's", max_length=20, blank=True,
                             help_text="Chambre saisie par le PG ; prime sur celle de niki (pas à jour).")
    # Recopiés de la fiche Kfet (GestionKIN), plus fiables que niki.
    kfet_bucque = models.CharField("bucque Kfet", max_length=100, blank=True)
    kfet_fams = models.CharField("fam's Kfet", max_length=20, blank=True)
    kfet_proms = models.CharField("prom's Kfet", max_length=20, blank=True)
    custom_fams = models.CharField("fam's saisie", max_length=20, blank=True)
    custom_proms = models.CharField("prom's saisie", max_length=3, blank=True)
    # Identifiant Lise (école), saisi par le PG pour voir ses cours dans l'agenda. Jamais
    # de mot de passe : le flux iCal de Lise n'en demande pas. Visible par lui seul.
    lise_id = models.CharField("identifiant Lise", max_length=9, blank=True)
    # Notifications des informations : toutes, seulement les épinglées, aucune.
    NOTIF_ALL, NOTIF_PINNED, NOTIF_NONE = "all", "pinned", "none"
    NOTIF_CHOICES = [(NOTIF_ALL, "toutes"), (NOTIF_PINNED, "seulement les épinglées"), (NOTIF_NONE, "aucune")]
    notif_level = models.CharField("notifications", max_length=6, choices=NOTIF_CHOICES, default=NOTIF_ALL)
    # Prévenir quand le solde Kfet passe sous KFET_LOW_BALANCE (jamais si notif_level = aucune).
    notif_balance = models.BooleanField("notifier le solde Kfet bas", default=True)
    # Photo de profil choisie par le PG (carrée, recompressée, sans métadonnée), facultative.
    avatar = models.ImageField("photo de profil", upload_to="avatars/", blank=True)
    # Règles d'usage acceptées (version et date), mémorisé dans Kinapp seulement.
    terms_version = models.CharField("règles d'usage acceptées (version)", max_length=20, blank=True)
    terms_accepted_at = models.DateTimeField("règles d'usage acceptées le", null=True, blank=True)

    @property
    def effective_first_name(self) -> str:
        return self.custom_first_name or self.user.first_name

    @property
    def effective_last_name(self) -> str:
        return self.custom_last_name or self.user.last_name

    # Priorité : saisie du PG > fiche Kfet > niki.
    @property
    def effective_bucque(self) -> str:
        return self.custom_bucque or self.kfet_bucque or self.bucque

    @property
    def effective_fams(self) -> str:
        return self.custom_fams or self.kfet_fams or self.fams

    @property
    def effective_proms(self) -> str:
        return self.custom_proms or self.kfet_proms or self.proms

    @property
    def default_bucque(self) -> str:
        return self.kfet_bucque or self.bucque

    @property
    def default_fams(self) -> str:
        return self.kfet_fams or self.fams

    @property
    def default_proms(self) -> str:
        return self.kfet_proms or self.proms
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "profil"

    def __str__(self):
        return self.bucque or self.user.get_username()


@receiver(post_delete, sender=Profile)
def _delete_avatar_file(sender, instance, **kwargs):
    """Profil supprimé (par le PG ou par la purge) : sa photo part du disque."""
    if instance.avatar:
        instance.avatar.delete(save=False)
