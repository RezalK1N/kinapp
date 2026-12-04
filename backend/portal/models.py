from django.db import models


class Service(models.Model):
    """Une tuile de la page Services. Éditable dans /admin, sans redéployer."""

    name = models.CharField("nom", max_length=60)
    subtitle = models.CharField("sous-titre", max_length=120, blank=True)
    url = models.URLField(blank=True, help_text="Vide = tuile affichée comme « bientôt ».")
    icon = models.CharField("icône", max_length=30, blank=True, help_text="Clé d'icône côté front (kfet, machines, plex…).")
    required_roles = models.CharField(
        "rôles requis",
        max_length=200,
        blank=True,
        help_text="Rôles séparés par des virgules (un seul suffit). Vide = visible par tous.",
    )
    shortcut = models.BooleanField("raccourci sur l'accueil", default=False)
    coming_soon = models.BooleanField("après la V1", default=False)
    order = models.PositiveIntegerField("ordre", default=0)
    active = models.BooleanField("actif", default=True)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "service"

    def __str__(self):
        return self.name

    @property
    def roles(self) -> set[str]:
        return {r.strip() for r in self.required_roles.split(",") if r.strip()}
