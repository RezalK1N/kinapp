from django.conf import settings
from django.db import models


class LiseDevice(models.Model):
    """Accès d'un appareil aux notes et absences d'un PG. `blob` est illisible sans la clé
    gardée par l'appareil (voir `coffre.py`) : rien à montrer dans l'admin."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lise_devices")
    selector = models.CharField(max_length=32, unique=True)
    blob = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    expires = models.DateTimeField(db_index=True)

    class Meta:
        verbose_name = "appareil relié à Lise"
        verbose_name_plural = "appareils reliés à Lise"

    def __str__(self):
        return f"Appareil n° {self.pk}"


class Subject(models.Model):
    """UE de l'école et son nombre d'heures (Lise ne le donne pas). Import : `ue_import`."""

    code = models.CharField("code", max_length=20, blank=True, help_text="Celui des codes de notes Lise : MDSA dans FITE_S7_MDSA_DS1.")
    name = models.CharField("nom", max_length=150)
    semester = models.CharField("semestre", max_length=10, blank=True, help_text="S7, GIM2… Utile si la matière revient plusieurs semestres.")
    hours = models.DecimalField("heures au total", max_digits=6, decimal_places=2)
    keywords = models.CharField("mots-clés", max_length=200, blank=True,
                                help_text="Séparés par des virgules. Tous présents dans le cours = cette UE, si le nom ne suffit pas.")

    class Meta:
        verbose_name = "UE"
        verbose_name_plural = "UE et heures"
        ordering = ["semester", "name"]
        constraints = [models.UniqueConstraint(fields=["name", "semester"], name="ue_unique")]

    def __str__(self):
        return f"{self.name} ({self.semester})" if self.semester else self.name

    @property
    def keyword_list(self) -> list[str]:
        return [k.strip() for k in self.keywords.split(",") if k.strip()]
