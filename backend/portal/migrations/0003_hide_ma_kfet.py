from django.db import migrations


def hide(apps, schema_editor):
    # La Kfet a maintenant son propre onglet dans l'appli.
    apps.get_model("portal", "Service").objects.filter(name="Ma Kfet").update(active=False)


def show(apps, schema_editor):
    apps.get_model("portal", "Service").objects.filter(name="Ma Kfet").update(active=True)


class Migration(migrations.Migration):
    dependencies = [("portal", "0002_seed_services")]
    operations = [migrations.RunPython(hide, show)]
