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


# --- Moyennes : contenu de l'Excel des coefficients, et codes Lise reliés par vote ---------


class CourseUnit(models.Model):
    """UE de l'Excel des coefficients. Import : `coefs_import`."""

    sheet = models.CharField("filière", max_length=30, help_text="Nom de l'onglet de l'Excel : GIE, GIM.")
    code = models.CharField("code", max_length=20)
    name = models.CharField("nom", max_length=150)
    group = models.CharField("bloc", max_length=30, blank=True, help_text="UEF, UEI, LV…")
    coef = models.FloatField("coefficient dans le bloc")
    order = models.PositiveSmallIntegerField("ordre", default=0)

    class Meta:
        verbose_name = "UE et coefficients"
        verbose_name_plural = "moyennes : UE et coefficients"
        ordering = ["sheet", "order"]
        constraints = [models.UniqueConstraint(fields=["sheet", "code"], name="coef_ue_unique")]

    def __str__(self):
        return f"{self.sheet} · {self.code}"


class Evaluation(models.Model):
    unit = models.ForeignKey(CourseUnit, on_delete=models.CASCADE, related_name="evaluations", verbose_name="UE")
    name = models.CharField("nom", max_length=200)
    coef = models.FloatField("coefficient dans l'UE", help_text="0,3 = 30 % de l'UE.")
    order = models.PositiveSmallIntegerField("ordre", default=0)

    class Meta:
        verbose_name = "évaluation"
        ordering = ["unit__sheet", "unit__order", "order"]
        constraints = [models.UniqueConstraint(fields=["unit", "name"], name="coef_evaluation_unique")]

    def __str__(self):
        return f"{self.unit} · {self.name}"


class EvaluationVote(models.Model):
    """Choix d'un PG pour un code Lise. Effacé dès que le code est relié (`EvaluationLink`)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    sheet = models.CharField(max_length=30)
    note_code = models.CharField(max_length=150)
    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, null=True, related_name="+")  # vide = pas dans l'Excel

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "sheet", "note_code"], name="vote_unique")]
        indexes = [models.Index(fields=["sheet", "note_code"])]


class EvaluationLink(models.Model):
    """Code Lise relié à une évaluation, pour tout le monde. Le supprimer rouvre le vote."""

    sheet = models.CharField("filière", max_length=30)
    note_code = models.CharField("code Lise", max_length=150)
    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, null=True, blank=True, related_name="+",
                                   verbose_name="évaluation", help_text="Vide = pas dans l'Excel, ne compte pas.")
    score = models.CharField("vote", max_length=20, blank=True, editable=False)
    created = models.DateTimeField("relié le", auto_now_add=True)

    class Meta:
        verbose_name = "code Lise relié"
        verbose_name_plural = "moyennes : codes Lise reliés"
        ordering = ["sheet", "note_code"]
        constraints = [models.UniqueConstraint(fields=["sheet", "note_code"], name="link_unique")]

    def __str__(self):
        return f"{self.note_code} ({self.sheet})"
