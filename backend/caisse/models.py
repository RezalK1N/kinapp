"""Nouveau site Kfet : base à part, dans Kinapp (choix de Rézal, 2026-12-22).

Rien n'est écrit dans GestionKIN : les fiches, soldes et produits en sont copiés une fois
(`caisse/importer.py`), puis tout se passe ici. Règles d'argent (docs/caisse.md) :
- montants en Decimal, jamais en float ;
- un `Ticket` n'est jamais modifié ni supprimé : on l'annule par un ticket inverse ;
- `Account.balance` = somme des `Ticket.amount` du PG (vérifié par `manage.py caisse_verif`).
"""
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, RegexValidator
from django.db import models
from django.db.models import Q

MONEY = {"max_digits": 10, "decimal_places": 2}
MAX_LEVEL = 5  # degrés de 0 à 5, comme l'ancien site


def level_field(label, default=0, **kw):
    return models.PositiveSmallIntegerField(label, default=default, validators=[MaxValueValidator(MAX_LEVEL)], **kw)


class Entity(models.Model):
    """Point de vente : Kfet, C'vis, BB…"""

    name = models.CharField("nom", max_length=60)
    legacy_id = models.PositiveIntegerField("id GestionKIN", null=True, blank=True, unique=True)
    active = models.BooleanField("active", default=True)
    register_ips = models.CharField("adresses des caisses", max_length=300, blank=True,
                                    help_text="Adresses IP ou réseaux des PC de caisse, séparés par des virgules.")

    class Meta:
        ordering = ["id"]
        verbose_name = "point de vente"
        verbose_name_plural = "points de vente"

    def __str__(self):
        return self.name


class Category(models.Model):
    entity = models.ForeignKey(Entity, verbose_name="point de vente", on_delete=models.PROTECT, related_name="categories")
    name = models.CharField("nom", max_length=80)
    color = models.CharField("couleur", max_length=7, blank=True, help_text="Couleur dans l'historique, ex. #1565d8.",
                             validators=[RegexValidator(r"^#[0-9a-fA-F]{6}$", "Écris la couleur comme #1565d8.")])
    kitchen = models.BooleanField("se prépare en biffute", default=False,
                                  help_text="Chaque vente part dans la file des commandes à servir.")
    legacy_id = models.PositiveIntegerField("id GestionKIN", null=True, blank=True, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "catégorie"
        constraints = [models.UniqueConstraint(fields=["entity", "name"], name="caisse_categorie_unique")]

    def __str__(self):
        return self.name


class Product(models.Model):
    category = models.ForeignKey(Category, verbose_name="catégorie", on_delete=models.PROTECT, related_name="products")
    name = models.CharField("nom", max_length=120)
    code = models.CharField("code raccourci", max_length=12, blank=True)
    price = models.DecimalField("prix de vente", null=True, blank=True, help_text="Vide = prix libre.", **MONEY)
    cost = models.DecimalField("prix de revient", max_digits=10, decimal_places=4, null=True, blank=True)
    stock = models.IntegerField("stock", null=True, blank=True, help_text="Vide = stock non suivi.")
    low_stock = models.PositiveIntegerField("stock critique", default=5)
    level = level_field("degré pour vendre", help_text="Degré minimum du débucqueur, de 0 (tout le monde) à 5.")
    active = models.BooleanField("à la carte", default=True)
    legacy_id = models.PositiveIntegerField("id GestionKIN", null=True, blank=True, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "produit"

    def __str__(self):
        return self.name


class Account(models.Model):
    """Compte d'un PG. Peut exister sans compte Kinapp (fiche de l'ancienne Kfet)."""

    bucque = models.CharField(max_length=100, blank=True)
    fams = models.CharField("fam's", max_length=20, blank=True)
    proms = models.CharField("prom's", max_length=20, blank=True)
    first_name = models.CharField("prénom", max_length=100, blank=True)
    last_name = models.CharField("nom", max_length=100, blank=True)
    email = models.CharField(max_length=150, blank=True)
    phone = models.CharField("blairal", max_length=30, blank=True)
    chrono = models.DecimalField("ChronoPlax (s)", max_digits=7, decimal_places=2, null=True, blank=True)
    balance = models.DecimalField("solde", default=0, editable=False, **MONEY)
    negative_since = models.DateTimeField("en négat's depuis", null=True, blank=True, editable=False)
    debitable = models.BooleanField("débucquable", default=True)
    archived = models.BooleanField("archivé", default=False)
    note = models.TextField("note interne", blank=True, max_length=1000)
    legacy_id = models.PositiveIntegerField("id GestionKIN", null=True, blank=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["bucque", "last_name"]
        verbose_name = "compte PG"
        verbose_name_plural = "comptes PG"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """Le solde ne s'écrit que si on le demande (ledger._write) : enregistrer une fiche lue
        avant une vente ne remet pas l'ancien solde."""
        if not self._state.adding and kwargs.get("update_fields") is None:
            kwargs["update_fields"] = [f.name for f in self._meta.concrete_fields
                                       if not f.primary_key and f.name not in ("balance", "negative_since")]
        super().save(*args, **kwargs)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def name(self) -> str:
        return self.bucque or self.full_name or f"PG n° {self.pk}"


class LedgerError(Exception):
    pass


class LedgerQuerySet(models.QuerySet):
    """Garde-fou du journal : pas de modification ni de suppression en masse par erreur.
    La remise à zéro des tests passe par `wipe()`, appelée seulement par l'import."""

    def update(self, **kwargs):
        # Seul le lien vers un compte Kinapp supprimé peut être retiré (SET_NULL).
        if set(kwargs) - {"operator"}:
            raise LedgerError("Le journal de la caisse ne se modifie pas.")
        return super().update(**kwargs)

    def delete(self):
        raise LedgerError("Le journal de la caisse ne se supprime pas.")

    def wipe(self):
        return self._raw_delete(self.db)


class Ticket(models.Model):
    """Une opération sur le compte d'un PG. `amount` vu du PG : négatif = débit."""

    class Kind(models.TextChoices):
        OPENING = "opening", "solde repris"
        SALE = "sale", "débucquage"
        TOPUP = "topup", "rechargement"
        ADJUST = "adjust", "correction"
        TRANSFER = "transfer", "don"
        MEAL = "meal", "repas"
        CANCEL = "cancel", "annulation"

    class Method(models.TextChoices):
        CASH = "cash", "liquide"
        CARD = "card", "carte"
        TRANSFER = "transfer", "virement"
        CHECK = "check", "chèque"
        OTHER = "other", "autre"

    # Clé tirée par le navigateur : renvoyer la même demande ne débite pas deux fois.
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    seq = models.PositiveBigIntegerField("n°", unique=True, editable=False)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    account = models.ForeignKey(Account, verbose_name="compte PG", on_delete=models.PROTECT, related_name="tickets")
    entity = models.ForeignKey(Entity, verbose_name="point de vente", on_delete=models.PROTECT, null=True, related_name="+")
    amount = models.DecimalField(**MONEY)
    balance_after = models.DecimalField(**MONEY)
    method = models.CharField(max_length=10, choices=Method.choices, blank=True)
    reason = models.CharField("motif", max_length=200, blank=True)
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="fait par", on_delete=models.SET_NULL, null=True, related_name="+")
    operator_name = models.CharField(max_length=150, blank=True)  # gardé si le compte Kinapp disparaît
    ip = models.GenericIPAddressField(null=True)
    cancels = models.OneToOneField("self", on_delete=models.PROTECT, null=True, related_name="cancelled_by")
    peer = models.ForeignKey(Account, verbose_name="autre PG", on_delete=models.PROTECT, null=True, related_name="+")  # don : l'autre PG
    # Débucquage payé par `account` pour quelqu'un d'autre.
    consumer = models.ForeignKey(Account, verbose_name="consommé par", on_delete=models.PROTECT, null=True, related_name="+")
    # Opérations faites ensemble (groupe, repas) : même numéro de lot, annulables d'un coup.
    batch = models.UUIDField(null=True, db_index=True)
    created_at = models.DateTimeField(db_index=True)

    objects = LedgerQuerySet.as_manager()

    class Meta:
        ordering = ["-seq"]
        verbose_name = "opération"
        indexes = [
            models.Index(fields=["account", "-seq"], name="caisse_ticket_compte"),
            models.Index(fields=["entity", "-seq"], name="caisse_ticket_lieu"),
        ]
        constraints = [
            models.CheckConstraint(condition=~Q(kind="sale") | Q(amount__lte=0), name="caisse_vente_negative"),
            models.CheckConstraint(condition=~Q(kind="topup") | Q(amount__gt=0), name="caisse_recharge_positive"),
        ]

    def __str__(self):
        return f"n° {self.seq}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise LedgerError("Un ticket ne se modifie pas : annule-le.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise LedgerError("Un ticket ne se supprime pas : annule-le.")


class Line(models.Model):
    """Détail d'un débucquage, figé (libellé, prix et prix de revient du moment)."""

    ticket = models.ForeignKey(Ticket, verbose_name="opération", on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, verbose_name="produit", on_delete=models.PROTECT, related_name="+")
    label = models.CharField(max_length=120)
    category = models.CharField(max_length=80)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(**MONEY)
    unit_cost = models.DecimalField(max_digits=10, decimal_places=4, null=True)
    total = models.DecimalField(**MONEY)
    # Stock réellement retiré (il s'arrête à 0) : c'est ce qu'une annulation remet.
    stock_taken = models.PositiveIntegerField(default=0)

    objects = LedgerQuerySet.as_manager()

    class Meta:
        verbose_name = "ligne de débucquage"
        verbose_name_plural = "lignes de débucquage"

    def __str__(self):
        return f"{self.label} ×{self.quantity}"


class Delivery(models.Model):
    """Produit payé mais pas encore servi : file de la biffute. Servi un par un."""

    line = models.OneToOneField(Line, on_delete=models.CASCADE, related_name="delivery")
    remaining = models.PositiveIntegerField("reste à servir")
    served_at = models.DateTimeField(null=True)
    served_by = models.CharField(max_length=150, blank=True)


class Counter(models.Model):
    """Numéro du dernier ticket. Verrouillé pendant une opération : elles passent une par une."""

    last = models.PositiveBigIntegerField(default=0)


class Supply(models.Model):
    """Appro : entrée de stock avec son coût."""

    entity = models.ForeignKey(Entity, verbose_name="point de vente", on_delete=models.PROTECT, related_name="supplies")
    supplier = models.CharField("fournisseur ou motif", max_length=80, blank=True)
    total = models.DecimalField("coût total", **MONEY)
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="fait par", on_delete=models.SET_NULL, null=True, related_name="+")
    operator_name = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "appro"

    def __str__(self):
        return f"{self.supplier or 'Appro'} n° {self.pk}"


class SupplyLine(models.Model):
    supply = models.ForeignKey(Supply, verbose_name="appro", on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey(Product, verbose_name="produit", on_delete=models.PROTECT, related_name="+")
    label = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    total = models.DecimalField(**MONEY)


class Right(models.Model):
    """Droits d'une personne sur un point de vente (vide = tous)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="PG", on_delete=models.CASCADE, related_name="caisse_rights")
    entity = models.ForeignKey(Entity, verbose_name="point de vente", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    perms = models.JSONField(default=list)
    level = level_field("degré", help_text="De 0 à 5 : articles spéciaux, recharges, dons de solde, corrections.")
    remote = models.BooleanField("hors des caisses", default=False,
                                 help_text="Peut débucquer et recharger depuis n'importe où, pas seulement un PC de caisse.")
    active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "droit de caisse"
        verbose_name_plural = "droits de caisse"
        constraints = [
            models.UniqueConstraint(fields=["user", "entity"], name="caisse_droit_unique"),
            models.UniqueConstraint(fields=["user"], condition=Q(entity__isnull=True), name="caisse_droit_global_unique"),
        ]


class Config(models.Model):
    """Degré minimum pour toucher aux soldes, réglé dans l'onglet Administration (une seule ligne)."""

    topup_level = level_field("recharger", 2)
    gift_level = level_field("donner du solde", 3)
    adjust_level = level_field("corriger, créditer en groupe, tout annuler", 3)

    class Meta:
        verbose_name = "réglage des degrés"
        verbose_name_plural = "réglage des degrés"

    def __str__(self):
        return "Degrés"


class Meal(models.Model):
    """Repas partagé. Le trésorier fixe le total et le solde minimum, la liste se remplit pendant
    le repas, et rien n'est débité avant la clôture. `id` sert aussi de n° de lot des tickets."""

    class Status(models.TextChoices):
        OPEN = "open", "ouvert"
        CLOSED = "closed", "clôturé"
        DROPPED = "dropped", "abandonné"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entity = models.ForeignKey(Entity, verbose_name="point de vente", on_delete=models.PROTECT, related_name="meals")
    title = models.CharField("nom", max_length=120)
    total = models.DecimalField("montant à répartir", **MONEY)
    min_balance = models.DecimalField("solde minimum pour participer", default=0, **MONEY)
    status = models.CharField("état", max_length=8, choices=Status.choices, default=Status.OPEN)
    created_by = models.CharField("ouvert par", max_length=150, blank=True)
    created_at = models.DateTimeField("ouvert le", auto_now_add=True)
    closed_by = models.CharField("clôturé par", max_length=150, blank=True)
    closed_at = models.DateTimeField("clôturé le", null=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "repas"
        verbose_name_plural = "repas"

    def __str__(self):
        return self.title


class MealGuest(models.Model):
    """Participant d'un repas."""

    meal = models.ForeignKey(Meal, verbose_name="repas", on_delete=models.CASCADE, related_name="guests")
    account = models.ForeignKey(Account, verbose_name="compte PG", on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="ajouté par", on_delete=models.SET_NULL, null=True, related_name="+")
    added_by_name = models.CharField("ajouté par", max_length=150, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "participant"
        constraints = [models.UniqueConstraint(fields=["meal", "account"], name="caisse_repas_pg_unique")]

    def __str__(self):
        return self.account.name


class ApiKey(models.Model):
    """Clé d'un trésorier pour lire les exports depuis Excel ou un script. Seule l'empreinte est
    gardée. La clé n'a que les droits d'export du moment de son propriétaire."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="PG", on_delete=models.CASCADE, related_name="caisse_keys")
    name = models.CharField("nom", max_length=60)
    digest = models.CharField(max_length=64, unique=True, editable=False)
    created_at = models.DateTimeField("créée le", auto_now_add=True)
    used_at = models.DateTimeField("dernier usage", null=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "clé d'export"
        verbose_name_plural = "clés d'export"

    def __str__(self):
        return self.name


class Market(models.Model):
    """Bourse de Wall Street, mêmes règles que l'ancien site (« vases communicants ») : un achat
    fait monter le produit et baisser quelques autres. Une seule en cours par point de vente.
    Calcul des cours : `caisse/market.py`."""

    entity = models.ForeignKey(Entity, verbose_name="point de vente", on_delete=models.CASCADE, related_name="markets")
    sensitivity = models.PositiveIntegerField("sensibilité (1 à 10)", default=5)
    max_step = models.DecimalField("hausse max par achat (€)", default=Decimal("0.40"), **MONEY)
    down_ratio = models.DecimalField("part redistribuée en baisse", default=Decimal("0.70"), max_digits=3, decimal_places=2)
    splash = models.PositiveIntegerField("produits qui baissent à chaque achat", default=5)
    interval = models.PositiveIntegerField("durée d'un cycle (s)", default=180)
    krach_chance = models.PositiveIntegerField("chance de krach par cycle (%)", default=2)
    krach_pot = models.DecimalField("cagnotte min pour un krach (€)", default=Decimal("15.00"), **MONEY)
    started_at = models.DateTimeField()
    cycle_start = models.DateTimeField()
    krach_at = models.DateTimeField(null=True)
    ended_at = models.DateTimeField(null=True)
    operator_name = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "bourse"
        constraints = [models.UniqueConstraint(fields=["entity"], condition=Q(ended_at__isnull=True),
                                               name="caisse_une_bourse_a_la_fois")]


class MarketItem(models.Model):
    market = models.ForeignKey(Market, verbose_name="bourse", on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, verbose_name="produit", on_delete=models.CASCADE, related_name="+")
    base = models.DecimalField("prix normal", **MONEY)
    low = models.DecimalField("prix min", **MONEY)
    high = models.DecimalField("prix max", **MONEY)
    price = models.DecimalField("cours", **MONEY)
    history = models.JSONField(default=list)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["market", "product"], name="caisse_bourse_produit_unique")]


class Story(models.Model):
    """Onglet Histoire : textes sur la Kfet et la rez."""

    title = models.CharField("titre", max_length=120)
    period = models.CharField("époque", max_length=40, blank=True)
    body = models.TextField("texte", max_length=20000)
    order = models.IntegerField("ordre", default=0)
    author_name = models.CharField(max_length=150, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "texte d'histoire"
        verbose_name_plural = "textes d'histoire"

    def __str__(self):
        return self.title


class AuditLog(models.Model):
    """Ce qui n'est pas une opération d'argent : droits, fiches PG, produits, remise à zéro."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, verbose_name="PG", on_delete=models.SET_NULL, null=True, related_name="+")
    user_name = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=60)
    detail = models.CharField(max_length=300, blank=True)
    ip = models.GenericIPAddressField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "ligne du journal"
        verbose_name_plural = "journal d'administration"

    def __str__(self):
        return self.action


class ImportState(models.Model):
    """Dernière copie de l'ancienne Kfet (une seule ligne)."""

    imported_at = models.DateTimeField()
    by_name = models.CharField(max_length=150, blank=True)
    counts = models.JSONField(default=dict)
