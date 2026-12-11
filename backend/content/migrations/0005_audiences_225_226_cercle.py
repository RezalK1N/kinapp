"""Audiences de départ (Rézal, 2026-12-11) : prom's 225, prom's 226 et le Cercle.
Y publient : ZiO (zt_cercle), ViziO, MT et Com_int. Créées seulement si absentes."""
from django.db import migrations

PUBLISHERS = "zt_cercle, ViziO, MT, Com_int"
START = [
    ("225", "Prom's 225", "proms", "225", 10),
    ("226", "Prom's 226", "proms", "226", 20),
    ("cercle", "Cercle", "group", "team_cercle", 30),
]


def create(apps, schema_editor):
    Audience = apps.get_model("content", "Audience")
    for key, label, kind, value, order in START:
        Audience.objects.get_or_create(
            key=key,
            defaults={"label": label, "kind": kind, "value": value, "order": order, "publisher_groups": PUBLISHERS},
        )


class Migration(migrations.Migration):
    dependencies = [("content", "0004_info_audiences")]
    operations = [migrations.RunPython(create, migrations.RunPython.noop)]
