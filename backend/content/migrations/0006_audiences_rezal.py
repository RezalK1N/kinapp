"""Rézal (team_rezal) publie aussi pour les prom's 225 et 226 (demande du 2026-12-11)."""
from django.db import migrations


def add(apps, schema_editor):
    Audience = apps.get_model("content", "Audience")
    for a in Audience.objects.filter(key__in=["225", "226"]):
        groups = [g.strip() for g in a.publisher_groups.split(",") if g.strip()]
        if "team_rezal" not in {g.lower() for g in groups}:
            a.publisher_groups = ", ".join(groups + ["team_rezal"])
            a.save(update_fields=["publisher_groups"])


class Migration(migrations.Migration):
    dependencies = [("content", "0005_audiences_225_226_cercle")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
