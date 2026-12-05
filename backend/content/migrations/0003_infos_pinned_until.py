"""Actus -> informations : `pinned` (booléen) devient `pinned_until` (épinglée à
l'accueil jusqu'à une date, 7 jours au plus). Les actus déjà épinglées le restent 7 jours."""
from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone


def pinned_to_until(apps, schema_editor):
    News = apps.get_model("content", "News")
    News.objects.filter(pinned=True).update(pinned_until=timezone.now() + timedelta(days=7))
    # Les anciennes actus ne déclenchent aucune notification.
    News.objects.update(notified_at=timezone.now())


def until_to_pinned(apps, schema_editor):
    News = apps.get_model("content", "News")
    News.objects.filter(pinned_until__gt=timezone.now()).update(pinned=True)


class Migration(migrations.Migration):
    dependencies = [("content", "0002_event_source")]

    operations = [
        migrations.AddField(
            model_name="news",
            name="pinned_until",
            field=models.DateTimeField(blank=True, null=True, verbose_name="épinglée à l'accueil jusqu'au"),
        ),
        migrations.AddField(
            model_name="news", name="notified_at", field=models.DateTimeField(blank=True, editable=False, null=True)
        ),
        migrations.AddField(
            model_name="news", name="pin_notified_at", field=models.DateTimeField(blank=True, editable=False, null=True)
        ),
        migrations.RunPython(pinned_to_until, until_to_pinned),
        migrations.RemoveField(model_name="news", name="pinned"),
        migrations.AlterField(model_name="news", name="title", field=models.CharField(max_length=177, verbose_name="objet")),
        migrations.AlterField(model_name="news", name="body", field=models.TextField(blank=True, verbose_name="message")),
        migrations.AlterModelOptions(
            name="news",
            options={"ordering": ["-created_at"], "verbose_name": "information", "verbose_name_plural": "informations"},
        ),
        migrations.AddIndex(model_name="news", index=models.Index(fields=["pinned_until"], name="content_new_pinned__c33d14_idx")),
    ]
