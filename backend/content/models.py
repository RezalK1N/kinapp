from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone


class NewsQuerySet(models.QuerySet):
    def pinned(self):
        return self.filter(pinned_until__gt=timezone.now())


class Audience(models.Model):
    """Un canal de publication (case « Publier pour » de la page Publication), à la fois
    l'audience qui voit la publication et l'endroit où on a, ou pas, le droit de publier.

    Deux sortes : une prom's (« 225 » : les PG dont la prom's lue contient 225) ou un
    groupe LDAP (« team_cercle » : les membres de l'association, groupes créés via niki).
    Qui peut y publier, y proposer ou y valider : les rôles de publication (`PublishRole`,
    réglés dans /admin, voir `content/rights.py`). `publisher_users` = les Zidents de
    l'association (Zt, Zte, Vzt), remplis depuis le Kifekoi par `manage.py zt_boquettes` :
    ils servent au rôle « Zidents » (cible « son association »).
    Sert aux informations comme aux événements de l'agenda. Sans canal coché : tout le
    monde (droit sur « Tout le monde »), ou l'auteur seul (`only_author`)."""

    class Kind(models.TextChoices):
        PROMS = "proms", "prom's"
        GROUP = "group", "groupe LDAP (association)"

    key = models.SlugField("clé", max_length=46, unique=True)
    label = models.CharField("libellé", max_length=77)
    kind = models.CharField("sorte", max_length=5, choices=Kind.choices)
    value = models.CharField(
        "valeur", max_length=77, help_text="Numéro de prom's (225) ou nom du groupe LDAP (team_cercle)."
    )
    publisher_users = models.TextField(
        "Zidents (identifiants niki)", blank=True,
        help_text="Logins niki séparés par des virgules (Zt, Zte, Vzt de l'association). "
        "Rempli par « manage.py zt_boquettes » depuis le Kifekoi, corrigeable ici. "
        "Leurs droits viennent du rôle de publication « Zidents » (cible « son association »).",
    )
    active = models.BooleanField("proposé", default=True, help_text="Décoché : plus proposé à la publication.")
    order = models.PositiveSmallIntegerField("ordre", default=0)
    color = models.CharField(
        "couleur des bool'ss", max_length=7, blank=True,
        help_text="Couleur de la certification des bool'ss de cette association (#ffcc33). Vide = couleur automatique.",
    )

    class Meta:
        ordering = ["order", "label"]
        verbose_name = "canal de publication"
        verbose_name_plural = "canaux de publication"

    def publisher_user_set(self) -> set[str]:
        return {u.strip().lower() for u in self.publisher_users.replace("\n", ",").split(",") if u.strip()}

    def __str__(self):
        return self.label


class Tag(models.Model):
    """Sujet d'une info ou d'un événement (« Soirée », « Sport », « Élec »…), pour filtrer.

    Deux sortes : les sujets libres, gérés dans la page Administration, et un tag par
    association (`audience`), créé à la première utilisation (`content/tags.py`)."""

    key = models.SlugField("clé", max_length=60, unique=True)
    label = models.CharField("nom", max_length=46)
    audience = models.OneToOneField(
        Audience, on_delete=models.CASCADE, null=True, blank=True, related_name="tag", verbose_name="association"
    )
    order = models.PositiveSmallIntegerField("ordre", default=0)

    class Meta:
        ordering = ["order", "label"]
        verbose_name = "tag"
        verbose_name_plural = "tags"

    @property
    def name(self) -> str:
        return self.audience.label if self.audience_id else self.label

    def __str__(self):
        return self.name


class AssociationPage(models.Model):
    """La page d'une boquette (`/boquettes/<clé>`), écrite par ses Zidents. Tant qu'elle n'est pas
    publiée, seuls ceux qui la gèrent la voient (`content/boquettes.py`)."""

    audience = models.OneToOneField(Audience, on_delete=models.CASCADE, related_name="page", verbose_name="association")
    tagline = models.CharField("en une phrase", max_length=120, blank=True)
    about = models.TextField("présentation", max_length=4000, blank=True)
    when = models.CharField("où et quand", max_length=277, blank=True)
    join = models.CharField("nous rejoindre", max_length=277, blank=True)
    logo = models.ImageField(upload_to="boquettes/", blank=True)
    cover = models.ImageField("photo de couverture", upload_to="boquettes/", blank=True)
    published = models.BooleanField("publiée", default=False)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.CharField("modifiée par", max_length=177, blank=True)

    class Meta:
        verbose_name = "page de boquette"
        verbose_name_plural = "pages de boquette"

    def __str__(self):
        return self.audience.label


class AssociationMember(models.Model):
    """Réglage d'un membre sur la page de sa boquette, choisi par le Zident : ce qu'il y fait, ou
    masqué. Les membres eux-mêmes viennent du groupe LDAP, jamais modifié ici."""

    audience = models.ForeignKey(Audience, on_delete=models.CASCADE, related_name="member_settings", verbose_name="association")
    username = models.CharField("identifiant niki", max_length=150)
    title = models.CharField("ce qu'il fait", max_length=46, blank=True)
    hidden = models.BooleanField("masqué de la page", default=False)

    class Meta:
        verbose_name = "membre sur la page"
        verbose_name_plural = "membres sur la page"
        constraints = [models.UniqueConstraint(fields=["audience", "username"], name="associationmember_unique")]

    def __str__(self):
        return f"{self.username} · {self.audience}"


def _split(text: str) -> set[str]:
    return {x.strip().lower() for x in (text or "").replace("\n", ",").split(",") if x.strip()}


class Level(models.IntegerChoices):
    """Droit d'un rôle sur un canal, du plus faible au plus fort (chacun inclut les précédents)."""

    NONE = 0, "aucun droit"
    PROPOSE = 1, "proposer (soumis à validation)"
    PUBLISH = 2, "publier"
    REVIEW = 3, "publier, valider les propositions et modérer"


class PublishRole(models.Model):
    """Rôle de publication, façon Discord : des membres (groupes LDAP, identifiants, rôles
    Kinapp, Zidents…) et, pour chaque canal, un droit (aucun, proposer, publier, valider).
    Un PG cumule ses rôles : on garde le droit le plus fort. Dans un même rôle, un droit sur
    un canal précis remplace les droits généraux (« Toutes les prom's : publier » puis
    « 226 : aucun droit »). Rien n'est écrit dans niki ni dans le LDAP."""

    name = models.CharField("nom", max_length=77, unique=True)
    description = models.TextField("description", blank=True)
    ldap_groups = models.TextField(
        "membres : groupes LDAP", blank=True,
        help_text="Séparés par des virgules, casse ignorée (Com_int, zt_cercle, team_rezal). Groupes gérés dans niki.",
    )
    users = models.TextField(
        "membres : identifiants niki", blank=True, help_text="Logins séparés par des virgules.",
    )
    kinapp_roles = models.CharField(
        "membres : rôles Kinapp", max_length=177, blank=True,
        help_text="admin, comm, zikfet, zio, rezal (rôles tirés du LDAP à la connexion, LDAP_GROUP_ROLE_MAP).",
    )
    zidents = models.BooleanField(
        "membres : tous les Zidents", default=False,
        help_text="Tous les PG listés comme Zidents d'un canal d'association (Kifekoi).",
    )
    proms = models.CharField(
        "membres : prom's", max_length=177, blank=True,
        help_text="Numéros séparés par des virgules (225, 226). Lue dans la fiche Kfet, niki ou l'arbre "
        "de fam's, jamais dans la prom's saisie par le PG lui-même.",
    )
    everyone = models.BooleanField("membres : tous les PG connectés", default=False)
    can_pin = models.BooleanField("épingle les infos à l'accueil", default=False)
    can_suspend = models.BooleanField("suspend un PG", default=False)
    can_manage_channels = models.BooleanField("gère les associations et les canaux", default=False)
    can_view_log = models.BooleanField("voit le journal", default=False)
    can_manage_roles = models.BooleanField("gère les rôles", default=False)
    can_manage_votes = models.BooleanField("organise les votes", default=False)
    color = models.CharField("couleur", max_length=7, default="#8494a0")
    locked = models.BooleanField(
        "verrouillé", default=False, editable=False,
        help_text="Rôle des admins : a tous les droits, ne se modifie pas et ne se supprime pas.",
    )
    # {login: qui l'a ajouté} pour les PG ajoutés un par un depuis la page Administration.
    added_by = models.JSONField(default=dict, blank=True, editable=False)
    active = models.BooleanField("actif", default=True)
    order = models.PositiveSmallIntegerField("ordre", default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "rôle de publication"
        verbose_name_plural = "rôles de publication"

    def ldap_group_set(self) -> set[str]:
        return _split(self.ldap_groups)

    def user_set(self) -> set[str]:
        return _split(self.users)

    def kinapp_role_set(self) -> set[str]:
        return _split(self.kinapp_roles)

    def proms_set(self) -> set[str]:
        return _split(self.proms)

    def __str__(self):
        return self.name


class RoleRight(models.Model):
    """Un droit d'un rôle : sur quel(s) canal(aux), à quel niveau."""

    class Target(models.TextChoices):
        ALL = "all", "Tout le monde (sans canal)"
        PROMS = "proms", "Toutes les prom's"
        ZIDENT = "zident", "Son association (là où il est Zident)"
        MEMBER = "member", "Ses associations (là où il est membre)"
        AUDIENCE = "audience", "Un canal précis"

    role = models.ForeignKey(PublishRole, on_delete=models.CASCADE, related_name="rights", verbose_name="rôle")
    target = models.CharField("où", max_length=8, choices=Target.choices, default=Target.AUDIENCE)
    audience = models.ForeignKey(
        Audience, on_delete=models.CASCADE, null=True, blank=True, related_name="rights",
        verbose_name="canal", help_text="Seulement pour « Un canal précis ».",
    )
    level = models.PositiveSmallIntegerField("droit", choices=Level.choices, default=Level.PUBLISH)
    event_level = models.PositiveSmallIntegerField(
        "droit pour l'agenda", choices=Level.choices, null=True, blank=True,
        help_text="Vide = le même droit que pour les infos.",
    )

    def level_for(self, kind: str) -> int:
        """`kind` : « news » (infos) ou « event » (agenda)."""
        return self.level if kind == "news" or self.event_level is None else self.event_level

    class Meta:
        ordering = ["role", "target", "audience"]
        verbose_name = "droit"
        verbose_name_plural = "droits"
        constraints = [
            models.UniqueConstraint(fields=["role", "target", "audience"], name="roleright_unique"),
            models.UniqueConstraint(
                fields=["role", "target"], condition=models.Q(audience__isnull=True), name="roleright_unique_general"
            ),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.target == self.Target.AUDIENCE and not self.audience_id:
            raise ValidationError({"audience": "Choisis le canal."})
        if self.target != self.Target.AUDIENCE:
            self.audience = None

    def __str__(self):
        where = self.audience.label if self.audience_id else self.get_target_display()
        return f"{self.role} · {where} : {self.get_level_display()}"


class ChannelGrant(models.Model):
    """Membre d'une association autorisé à y proposer ou à y publier, choisi par un Zident
    (ou un admin). Ne compte que tant qu'il est dans le groupe LDAP de l'association."""

    audience = models.ForeignKey(Audience, on_delete=models.CASCADE, related_name="grants", verbose_name="canal")
    username = models.CharField("identifiant niki", max_length=150)
    level = models.PositiveSmallIntegerField(
        "droit", choices=[(Level.PROPOSE.value, Level.PROPOSE.label), (Level.PUBLISH.value, Level.PUBLISH.label)]
    )
    added_by = models.CharField("autorisé par", max_length=177, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["audience", "username"]
        verbose_name = "membre autorisé"
        verbose_name_plural = "membres autorisés"
        constraints = [models.UniqueConstraint(fields=["audience", "username"], name="channelgrant_unique")]

    def __str__(self):
        return f"{self.username} · {self.audience} : {self.get_level_display()}"


class SuspensionQuerySet(models.QuerySet):
    def active(self):
        return self.filter(lifted_at__isnull=True, until__gt=timezone.now())


class Suspension(models.Model):
    """PG privé de publication jusqu'à une date : ni publier, ni proposer, ni valider, ni
    administrer. Ses rôles restent, son agenda perso aussi."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="suspensions")
    until = models.DateTimeField("jusqu'au")
    reason = models.CharField("motif", max_length=377)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    lifted_at = models.DateTimeField("levée le", null=True, blank=True)

    objects = SuspensionQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]


class ActionLog(models.Model):
    """Journal de l'administration : rôles, canaux, suspensions, validations, modération.
    Jamais modifié ; effacé après KINAPP_LOG_DAYS jours (purge_profils)."""

    at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    actor_name = models.CharField(max_length=177)
    text = models.TextField()

    class Meta:
        ordering = ["-at", "-id"]


class Status(models.TextChoices):
    """Une publication proposée (droit « proposer ») attend la validation d'un PG qui a le
    droit « valider » sur ses canaux ; elle n'est visible que de son auteur et des valideurs."""

    PUBLISHED = "published", "publiée"
    PENDING = "pending", "en attente de validation"
    REFUSED = "refused", "refusée"


class ReviewFields(models.Model):
    status = models.CharField("état", max_length=9, choices=Status.choices, default=Status.PUBLISHED, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="validée ou refusée par",
    )
    reviewed_at = models.DateTimeField("validée ou refusée le", null=True, blank=True)
    review_note = models.CharField("motif du refus", max_length=377, blank=True)

    class Meta:
        abstract = True


class News(ReviewFields):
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
    tags = models.ManyToManyField(Tag, blank=True, related_name="news", verbose_name="tags")
    # Sans audience et sans droit « tout le monde » (un Zt qui ne coche rien) : l'auteur seul.
    only_author = models.BooleanField("visible par l'auteur seul", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Dernières notifications envoyées : à la publication (une seule fois), puis à
    # l'épinglage d'une info qui ne l'était pas (au plus une par 24 h, voir notifs.push).
    notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    pin_notified_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Certification affichée à côté du nom de l'auteur (un de ses bool'ss validés), facultative.
    boolss = models.ForeignKey(
        "Bool", on_delete=models.SET_NULL, null=True, blank=True, related_name="news", verbose_name="bool'ss affiché"
    )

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


class NewsDocument(models.Model):
    """Un PDF joint à une info (`content/documents.py`). Lu par `GET /api/news/<id>/documents/<id>`,
    donc seulement par qui voit l'info ; le nom du fichier sur le disque est aléatoire."""

    news = models.ForeignKey(News, on_delete=models.CASCADE, related_name="documents")
    file = models.FileField(upload_to="news/docs/%Y/%m/")
    name = models.CharField("nom affiché", max_length=120)
    size = models.PositiveIntegerField("octets", default=0)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "document d'une information"
        verbose_name_plural = "documents des informations"

    def __str__(self):
        return self.name


@receiver(post_delete, sender=NewsDocument)
def _delete_news_document_file(sender, instance, **kwargs):
    if instance.file:
        instance.file.delete(save=False)


@receiver(post_delete, sender=AssociationPage)
def _delete_page_files(sender, instance, **kwargs):
    for f in (instance.logo, instance.cover):
        if f:
            f.delete(save=False)


class Event(ReviewFields):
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
    tags = models.ManyToManyField(Tag, blank=True, related_name="events", verbose_name="tags")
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


class NewsLike(models.Model):
    """« J'aime » d'un PG sur une info. Seul le total est montré, jamais les noms."""

    news = models.ForeignKey(News, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="news_likes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["news", "user"], name="un_jaime_par_pg")]
        verbose_name = "j'aime"
        verbose_name_plural = "j'aime"


class Bool(models.Model):
    """Un bool'ss : ce qu'un PG fait dans une boquette ou une institution (« Trez » de l'Elec).

    Le PG le demande dans Compte, un admin (ou le Zident de l'association) l'accepte ou le
    refuse dans la page Administration (`content/bools.py`). Accepté, il s'affiche sur son compte
    et, s'il le choisit, à côté de son nom sur ses infos, avec une certification à la couleur de
    la boquette. Purement décoratif : un bool'ss ne donne aucun droit (voir `rights.py`)."""

    class State(models.TextChoices):
        PENDING = "pending", "en attente"
        ACCEPTED = "accepted", "accepté"
        REFUSED = "refused", "refusé"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="boolss")
    name = models.CharField("bool'ss", max_length=46)
    boquette = models.CharField("boquette ou institution", max_length=77)
    # Association reconnue dans les canaux (couleur commune, son Zident peut valider) ; vide = texte libre.
    audience = models.ForeignKey(Audience, on_delete=models.SET_NULL, null=True, blank=True, related_name="boolss")
    color = models.CharField("couleur", max_length=7, blank=True, help_text="Seulement si la boquette n'a pas de canal.")
    state = models.CharField("état", max_length=8, choices=State.choices, default=State.PENDING)
    review_note = models.CharField("motif du refus", max_length=177, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )

    class Meta:
        ordering = ["created_at"]
        verbose_name = "bool'ss"
        verbose_name_plural = "bool'ss"

    def __str__(self):
        return f"{self.name} ({self.boquette})"
