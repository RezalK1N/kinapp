from django.db import migrations

# Heures par UE du cursus : table publiée par better-lise (`ue_data.json`, © 2025 Louis Chabanon,
# licence MIT), relue le 2026-12-23. Codes = ceux de Lise quand on les connaît (GIPA et pas OREXA).
# Corrigeable dans /admin ou par `ue_import`.
# code, nom, semestre, heures, mots-clés (tous présents dans le nom du cours)
SUBJECTS = [
    ("MDSA", "Mécanique des solides", "GIM2", 50, "mecanique,solide"),
    ("MATA", "Matériaux", "GIM2", 40, "materiau"),
    ("SGEA", "Sciences de gestion", "GIM2", 30, "gestion"),
    ("COPA", "Concevoir (produit)", "GIM2", 80, "concevoir,produit"),
    ("REPA", "Réaliser (produit)", "GIM2", 70, "realiser,produit"),
    ("ORIA", "Organiser (industrialisation)", "GIM2", 30, "organiser,industrialisation"),
    ("EEAA", "Électrotechnique (EEA)", "GIE2", 50, "eea"),
    ("ENGA", "Énergétique", "GIE2", 40, "energetique"),
    ("MINA", "Maths / Info", "GIE2", 30, "math,info"),
    ("COSA", "Concevoir (système)", "GIE2", 70, "concevoir,systeme"),
    ("RESA", "Réaliser (système)", "GIE2", 70, "realiser,systeme"),
    ("GIPA", "Organiser (excellence opérationnelle)", "GIE2", 40, "organiser,excellence"),
    ("MDSI", "Mécanique des solides", "GIM1", 80, "mecanique,solide"),
    ("MATI", "Matériaux", "GIM1", 40, "materiau"),
    ("SGEI", "Sciences de gestion", "GIM1", 60, "gestion"),
    ("COPI", "Concevoir (produit)", "GIM1", 60, "concevoir,produit"),
    ("REPI", "Réaliser (produit)", "GIM1", 50, "realiser,produit"),
    ("OREI", "Organiser (entreprise)", "GIM1", 20, "organiser,entreprise"),
    ("EEAI", "Électrotechnique (EEA)", "GIE1", 75, "eea"),
    ("ENGI", "Énergétique", "GIE1", 65, "energetique"),
    ("MINI", "Maths / Info", "GIE1", 40, "math,info"),
    ("COSI", "Concevoir (système)", "GIE1", 60, "concevoir,systeme"),
    ("RESI", "Réaliser (système)", "GIE1", 50, "realiser,systeme"),
    ("ORHI", "Organiser (homme)", "GIE1", 20, "organiser,homme"),
    *[("PJT", "Projet", s, h, "projet") for s, h in (("S5", 30), ("S6", 30), ("S7", 40), ("S8", 40))],
    *[("LV1", "Anglais", s, 20, "anglais") for s in ("S5", "S6", "S7", "S8")],
    *[("LV2", "Langue vivante 2", s, 20, "langue,vivante") for s in ("S5", "S6", "S7", "S8")],
    *[("APE", "Accompagnement", s, h, "accompagnement") for s, h in (("S5", 13), ("S6", 13), ("S7", 13), ("S8", 9))],
    *[("PEIT", "Sensibilisation EIT", s, 10, "sensibilisation,eit") for s in ("S5", "S6")],
]


def fill(apps, schema_editor):
    Subject = apps.get_model("ecole", "Subject")
    for code, name, semester, hours, keywords in SUBJECTS:
        if not Subject.objects.filter(code=code, semester=semester).exists():
            Subject.objects.get_or_create(name=name, semester=semester,
                                          defaults={"code": code, "hours": hours, "keywords": keywords})


class Migration(migrations.Migration):
    dependencies = [("ecole", "0003_moyennes")]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
