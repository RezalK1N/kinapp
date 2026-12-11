"""Plusieurs photos par info (NewsImage). L'image unique d'une info existante devient sa
première photo, recompressée au passage (WebP sans métadonnées) ; si la recompression
échoue, le fichier d'origine est gardé tel quel pour ne rien perdre."""
import django.db.models.deletion
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import migrations, models


def move_images(apps, schema_editor):
    from content import images

    News = apps.get_model("content", "News")
    NewsImage = apps.get_model("content", "NewsImage")
    for news in News.objects.exclude(image="").exclude(image__isnull=True):
        old = news.image.name
        name, w, h = old, 0, 0
        try:
            with default_storage.open(old, "rb") as f:
                data, w, h = images.compress(f)
            name = default_storage.save(images.new_name(), ContentFile(data))
        except Exception:
            name = old
        NewsImage.objects.create(news=news, image=name, width=w, height=h, order=0)
        if name != old:
            default_storage.delete(old)


def restore_images(apps, schema_editor):
    News = apps.get_model("content", "News")
    for news in News.objects.all():
        first = news.images.order_by("order", "id").first()
        if first:
            news.image = first.image.name
            news.save(update_fields=["image"])


class Migration(migrations.Migration):

    dependencies = [
        ('content', '0008_proms_ouvertes_224'),
    ]

    operations = [
        migrations.CreateModel(
            name='NewsImage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('image', models.ImageField(upload_to='news/%Y/%m/')),
                ('width', models.PositiveIntegerField(default=0)),
                ('height', models.PositiveIntegerField(default=0)),
                ('order', models.PositiveSmallIntegerField(default=0)),
                ('news', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='images', to='content.news')),
            ],
            options={
                'verbose_name': "photo d'une information",
                'verbose_name_plural': 'photos des informations',
                'ordering': ['order', 'id'],
            },
        ),
        migrations.RunPython(move_images, restore_images),
        migrations.RemoveField(
            model_name='news',
            name='image',
        ),
    ]
