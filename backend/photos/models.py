"""Albums et photos lus sur le NAS (dossiers Synology Drive), et demandes de retrait.

Le NAS reste la seule source : ces tables ne sont qu'un index (chemin, taille, date) et
l'état propre à Kinapp (album publié ou non, photo masquée). Rien n'est jamais écrit sur
le NAS.
"""
from django.conf import settings
from django.db import models


class Folder(models.Model):
    """Dossier de l'onglet Photos, créé dans Kinapp par les phot'ss pour ranger les albums
    (« Soirées 2026 », « Manips »…). Rien n'est créé sur le NAS. Peut contenir des
    sous-dossiers. Un PG ne voit un dossier que s'il contient un album qu'il peut voir."""

    title = models.CharField("titre", max_length=200)
    parent = models.ForeignKey("self", verbose_name="dans le dossier", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="children")
    order = models.IntegerField("ordre", default=0, help_text="Plus petit = plus haut ; à égalité, par titre.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "title"]
        verbose_name = "dossier"

    def __str__(self):
        return self.title

    def ancestors(self) -> list["Folder"]:
        """Du dossier racine jusqu'à celui-ci (inclus)."""
        out, seen, f = [], set(), self
        while f is not None and f.pk not in seen:
            seen.add(f.pk)
            out.append(f)
            f = f.parent
        return out[::-1]


class Album(models.Model):
    """Un dossier du NAS. Créé caché par l'indexation : un phot'ss ou un admin le publie."""

    path = models.CharField("dossier sur le NAS", max_length=1000, unique=True)
    title = models.CharField("titre", max_length=200)
    date = models.DateField("date", null=True, blank=True, help_text="Sert au tri (plus récent en haut).")
    visible = models.BooleanField("publié", default=False,
                                  help_text="Visible par les PG connectés. Rien n'est montré tant que ce n'est pas coché.")
    folder = models.ForeignKey(Folder, verbose_name="dossier", null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="albums")
    proms = models.CharField(
        "visible par les prom's", max_length=200, blank=True,
        help_text="Numéros séparés par des virgules (224,225). Vide = tous les PG connectés, "
        "y compris les prom's à venir.")
    face_search = models.BooleanField(
        "recherche des visages", default=False,
        help_text="Les PG inscrits à « Mes photos » y sont cherchés. À cocher dans Administration → Reconnaissance "
        "faciale, seulement si les personnes visibles sont d'accord.")
    cover = models.ForeignKey("Photo", verbose_name="couverture", null=True, blank=True,
                              on_delete=models.SET_NULL, related_name="+")
    photo_count = models.PositiveIntegerField("photos prêtes", default=0, editable=False)
    missing = models.BooleanField("absent du NAS", default=False, editable=False,
                                  help_text="Le dossier n'a pas été retrouvé à la dernière indexation.")
    indexed_at = models.DateTimeField("dernière indexation", null=True, blank=True, editable=False)
    last_error = models.CharField("dernière erreur", max_length=300, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "title"]

    def __str__(self):
        return self.title

    def proms_set(self) -> set[str]:
        return {p.strip() for p in self.proms.split(",") if p.strip()}


class Photo(models.Model):
    album = models.ForeignKey(Album, on_delete=models.CASCADE, related_name="photos")
    path = models.CharField("fichier sur le NAS", max_length=1000, unique=True)
    name = models.CharField("nom", max_length=255)
    size = models.BigIntegerField("taille (octets)", default=0)
    mtime = models.BigIntegerField("modifié (horodatage NAS)", default=0)
    taken_at = models.DateTimeField("prise le", null=True, blank=True)
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    # ready = miniatures faites ; missing = fichier disparu du NAS ; failed = illisible.
    ready = models.BooleanField(default=False)
    missing = models.BooleanField(default=False)
    failed = models.BooleanField(default=False)
    hidden = models.BooleanField("masquée", default=False,
                                 help_text="Masquée dans Kinapp (le fichier reste sur le NAS).")
    # « Mes photos » : dernière lecture, et nombre de visages (0 = ne sera plus relue). Aucune empreinte.
    faces_at = models.DateTimeField(null=True, blank=True, editable=False)
    face_count = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["taken_at", "name"]
        indexes = [models.Index(fields=["album", "ready", "hidden", "missing"])]

    def __str__(self):
        return self.name

    @property
    def shown(self) -> bool:
        return self.ready and not self.hidden and not self.missing


class RemovalRequest(models.Model):
    """« Demander le retrait » : la photo est masquée tout de suite ; un admin confirme
    (elle reste masquée) ou refuse (elle réapparaît)."""

    PENDING, ACCEPTED, REFUSED = "pending", "accepted", "refused"
    STATUSES = [(PENDING, "à traiter"), (ACCEPTED, "retirée"), (REFUSED, "refusée (photo remise)")]

    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name="removal_requests")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             verbose_name="demandé par")
    reason = models.CharField("motif", max_length=500, blank=True)
    status = models.CharField("état", max_length=10, choices=STATUSES, default=PENDING)
    created_at = models.DateTimeField("demandé le", auto_now_add=True)
    handled_at = models.DateTimeField("traité le", null=True, blank=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   verbose_name="traité par", related_name="+")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "demande de retrait"
        verbose_name_plural = "demandes de retrait"

    def __str__(self):
        return f"Retrait de {self.photo}"


class QuotaAlert(models.Model):
    """Un PG a dépassé une limite du jour (compte volé qui aspire les photos ?)."""

    KINDS = [("thumb", "miniatures"), ("large", "photos en grand"), ("original", "originaux")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, verbose_name="compte")
    day = models.DateField("jour")
    kind = models.CharField("limite", max_length=10, choices=KINDS)
    created_at = models.DateTimeField("bloqué à", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("user", "day", "kind")]
        verbose_name = "alerte de limite"
        verbose_name_plural = "alertes de limite"

    def __str__(self):
        return f"{self.user} : {self.get_kind_display()} ({self.day})"


class FaceAccess(models.Model):
    """PG autorisé par un admin à utiliser la reconnaissance des visages (« Mes photos »,
    docs/mes-photos.md). Autorisé ne veut pas dire inscrit : l'accord et les photos viennent
    du PG lui-même (`status` vide tant qu'il n'a rien donné). L'empreinte du visage est dans un fichier
    chiffré (`face_file`, photos/selfies.py), hors de la base et des sauvegardes. Effacé avec le profil."""

    PENDING, ACCEPTED, REFUSED = "pending", "accepted", "refused"
    STATUSES = [("", "pas inscrit"), (PENDING, "à valider"), (ACCEPTED, "validé"), (REFUSED, "refusé")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="face_access")
    added_by = models.CharField("ajouté par", max_length=177, blank=True)
    added_at = models.DateTimeField("ajouté le", auto_now_add=True)
    status = models.CharField("inscription", max_length=10, choices=STATUSES, blank=True, default="")
    consent_at = models.DateTimeField("accord donné le", null=True, blank=True)
    consent_version = models.CharField("version du texte accepté", max_length=20, blank=True)
    reviewed_by = models.CharField("validé ou refusé par", max_length=177, blank=True)
    face_file = models.CharField(max_length=40, blank=True, default="", editable=False)
    # Empreinte prête : seules les photos lues après cette date ont été comparées à ce PG.
    ready_at = models.DateTimeField(null=True, blank=True, editable=False)
    notified_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-added_at"]
        verbose_name = "accès à la reconnaissance des visages"
        verbose_name_plural = "accès à la reconnaissance des visages"

    def __str__(self):
        return str(self.user)


class FaceSelfie(models.Model):
    """Photo de référence donnée par un PG. Le fichier est chiffré, dans le cache des photos
    (`photos/selfies.py`), hors de la base et des sauvegardes ; effacé avec cette ligne."""

    access = models.ForeignKey(FaceAccess, on_delete=models.CASCADE, related_name="selfies")
    file = models.CharField(max_length=40, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]


class FaceMatch(models.Model):
    """Photo où un PG inscrit a sans doute été reconnu. Affichée seulement si `score` atteint le seuil et si le PG
    a le droit de voir la photo (vérifié à chaque affichage). Table exclue de `backup.sh`."""

    access = models.ForeignKey(FaceAccess, on_delete=models.CASCADE, related_name="matches")
    photo = models.ForeignKey(Photo, on_delete=models.CASCADE, related_name="face_matches")
    score = models.FloatField()
    final = models.BooleanField(default=False)  # deuxième lecture faite
    rejected = models.BooleanField(default=False)  # « Ce n'est pas moi »
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]
        unique_together = [("access", "photo")]
