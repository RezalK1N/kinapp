"""Premiers tags : quelques sujets, et le tag de leur association sur les publications déjà
faites pour une boquette."""
from django.db import migrations

TOPICS = [
    ("soiree", "Soirée"), ("repas", "Repas"), ("sport", "Sport"), ("trads", "Trad's"), ("cours", "Cours"),
    ("vie-de-la-rez", "Vie de la rez"), ("annonces", "Petites annonces"), ("objets-trouves", "Objets trouvés"),
]


def fill(apps, schema_editor):
    Tag = apps.get_model("content", "Tag")
    for i, (key, label) in enumerate(TOPICS):
        Tag.objects.get_or_create(key=key, defaults={"label": label, "order": i + 1})
    for model in ("News", "Event"):
        for obj in apps.get_model("content", model).objects.filter(audiences__kind="group").distinct():
            for a in obj.audiences.filter(kind="group"):
                tag, _ = Tag.objects.get_or_create(
                    audience=a, defaults={"key": f"asso-{a.key}", "label": a.label[:46], "order": 1000}
                )
                obj.tags.add(tag)


class Migration(migrations.Migration):
    dependencies = [("content", "0014_tags_pdf_pages_boquettes")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
