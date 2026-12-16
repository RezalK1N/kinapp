from django.db import models


class FamsMember(models.Model):
    """Un PG du tableau « Généalogie des fam'ss » (prom's 210 à 226), importé par
    ``manage.py fams_import``. Données personnelles (nom, blairal) : seuls les PG de la
    même fam's les voient, dans l'arbre de leur fam's."""

    proms = models.PositiveSmallIntegerField("prom's", db_index=True)
    fams = models.CharField("fam's (texte du tableau)", max_length=120, blank=True)
    main = models.JSONField("fam's (numéros)", default=list, blank=True,
                            help_text="Ex. [\"46\", \"77\"] pour XLVI-77. Corrigeable à la main.")
    micro = models.JSONField("fam's microtées", default=list, blank=True,
                             help_text="Ex. [\"20\"] pour 127µ20.")
    bucque = models.CharField(max_length=100, blank=True)
    first_name = models.CharField("prénom", max_length=100, blank=True)
    last_name = models.CharField("nom", max_length=100, blank=True)
    phone = models.CharField("blairal (tableau)", max_length=20, blank=True)
    username = models.CharField("compte niki", max_length=150, blank=True, db_index=True,
                                help_text="Rapproché à l'import (nom, sinon blairal). Sert au « masquer "
                                          "mon numéro » et à retrouver le PG connecté.")
    note = models.CharField(max_length=200, blank=True)
    sheet_ref = models.CharField("cellule du tableau", max_length=60, blank=True)
    locked = models.BooleanField("corrigé à la main", default=False,
                                 help_text="Gardé tel quel par les imports suivants.")
    added_by = models.CharField("ajouté dans Kinapp par", max_length=150, blank=True,
                                help_text="Login niki du PG qui a ajouté cette fiche (archi) depuis l'arbre. "
                                          "Vide = venu du tableau.")

    class Meta:
        verbose_name = "PG de l'arbre des fam's"
        verbose_name_plural = "PG de l'arbre des fam's"
        ordering = ["-proms", "bucque"]

    def __str__(self):
        return f"{self.bucque or self.last_name} {self.fams} {self.proms}"
