from django.db import migrations

# L'accueil propose « Recharger » (page de Kinapp, ajoutée par le front) à la place des
# raccourcis vers les anciens sites. Les deux tuiles restent dans la page Services.
NAMES = ["Kfet", "Machines"]


def set_shortcut(value):
    def run(apps, schema_editor):
        apps.get_model("portal", "Service").objects.filter(name__in=NAMES).update(shortcut=value)

    return run


class Migration(migrations.Migration):
    dependencies = [("portal", "0003_hide_ma_kfet")]
    operations = [migrations.RunPython(set_shortcut(False), set_shortcut(True))]
