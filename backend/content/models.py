from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone


class NewsQuerySet(models.QuerySet):
    def pinned(self):
        return self.filter(pinned_until__gt=timezone.now())


class Audience(models.Model):
    """À qui s'adresse une information (case « Publier pour » de la page Publication).

    Deux sortes : une prom's (« 225 » : les PG dont la prom's lue contient 225) ou un
    groupe LDAP (« team_cercle » : les membres de la boquette, groupes créés via niki).
    Qui peut y publier : les membres d'un des groupes LDAP de `publisher_groups`, les
    identifiants de `publisher_users` (Zidents de la boquette, remplis depuis le Kifekoi par
    `manage.py zt_boquettes`), plus les membres du groupe lui-même si `members_can_publish`.
    Sert aux informations comme aux événements de l'agenda.
    Sans audience : tout le monde (droits KINAPP_INFO_PUBLISHER_ROLES / PUBLISHER_ROLES),
    ou l'auteur seul (`only_author`) pour qui n'a pas le droit « tout le monde »."""

    class Kind(models.TextChoices):
        PROMS = "proms", "prom's"
        GROUP = "group", "groupe LDAP (boquette)"

    key = models.SlugField("clé", max_length=46, unique=True)
    label = models.CharField("libellé", max_length=77)
    kind = models.CharField("sorte", max_length=5, choices=Kind.choices)
    value = models.CharField(
        "valeur", max_length=77, help_text="Numéro de prom's (225) ou nom du groupe LDAP (team_cercle)."
    )
    publisher_groups = models.CharField(
        "groupes LDAP qui y publient", max_length=377, blank=True,
        help_text="Séparés par des virgules, sans tenir compte de la casse (zt_cercle, ViziO, MT, Com_int).",
    )
    publisher_users = models.TextField(
        "identifiants qui y publient", blank=True,
        help_text="Logins niki séparés par des virgules (Zt, Zte, Vzt de la boquette). "
        "Rempli par « manage.py zt_boquettes » depuis le Kifekoi, corrigeable ici.",
    )
    open_to_publishers = models.BooleanField(
        "ouverte à tous les publieurs", default=False,
        help_text="Tout PG qui publie déjà quelque chose (comm, ZiKfet, ZiO, MT, Rézal, un Zt…) "
        "peut publier pour elle. Cochée pour les prom's.",
    )
    members_can_publish = models.BooleanField(
        "les membres du groupe y publient", default=False,
        help_text="Groupe LDAP seulement : chaque membre de la boquette peut publier pour elle.",
    )
    active = models.BooleanField("proposée", default=True, help_text="Décochée : plus proposée à la publication.")
    order = models.PositiveSmallIntegerField("ordre", default=0)

    class Meta:
        ordering = ["order", "label"]
        verbose_name = "audience des informations"
        verbose_name_plural = "audiences des informations"

    def publisher_group_set(self) -> set[str]:
        return {g.strip().lower() for g in self.publisher_groups.split(",") if g.strip()}

    def publisher_user_set(self) -> set[str]:
        return {u.strip().lower() for u in self.publisher_users.replace("\n", ",").split(",") if u.strip()}

    def __str__(self):
        return self.label


class News(models.Model):
    """Une information (page Infos, anciennement « actus »).

    Épinglée = affichée sur l'accueil, jusqu'à `pinned_until` (7 jours au plus, voir
    KINAPP_INFOS) ; on peut la renouveler. Chaque publication envoie une notification
    push, différente pour une info épinglée (`notifs/push.py`)."""

    title = models.CharField("objet", max_length=177)
    body = models.TextField("message", blank=True)
    pinned_until = models.DateTimeField("épinglée à l'accueil jusqu'au", null=True, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="news")
    # Vide = tout le monde. Sinon seuls les PG d'au moins une audience la voient et en
    # reçoivent la notification (plus l'auteur). Plusieurs prom's cochées = bi-prom's.
    audiences = models.ManyToManyField(Audience, blank=True, related_name="news", verbose_name="publiée pour")
    # Sans audience et sans droit « tout le monde » (un Zt qui ne coche rien) : l'auteur seul.
    only_author = models.BooleanField("visible par l'auteur seul", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Dernières notifications envoyées : à la publication (une seule fois), puis à
    # l'épinglage d'une info qui ne l'était pas (au plus une par 24 h, voir notifs.push).
    notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    pin_notified_at = models.DateTimeField(null=True, blank=True, editable=False)

    objects = NewsQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "information"
        verbose_name_plural = "informations"
        indexes = [models.Index(fields=["pinned_until"])]

    @property
    def is_pinned(self) -> bool:
        return bool(self.pinned_until and self.pinned_until > timezone.now())

    def __str__(self):
        return self.title


class NewsImage(models.Model):
    """Une photo d'une info (10 au plus), déjà compressée en WebP par `content/images.py` :
    l'original envoyé par le publieur n'est jamais gardé. Fichier supprimé avec la ligne."""

    news = models.ForeignKey(News, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="news/%Y/%m/")
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "photo d'une information"
        verbose_name_plural = "photos des informations"

    def __str__(self):
        return self.image.name


@receiver(post_delete, sender=NewsImage)
def _delete_news_image_file(sender, instance, **kwargs):
    if instance.image:
        instance.image.delete(save=False)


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
    # Comme pour les infos : vide = tout le monde, sinon membres des audiences + auteur.
    audiences = models.ManyToManyField(Audience, blank=True, related_name="events", verbose_name="publié pour")
    only_author = models.BooleanField("visible par l'auteur seul", default=False)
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
