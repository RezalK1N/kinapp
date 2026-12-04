from django.db import migrations

# URLs à compléter dans /admin quand on les a (Plex, Drive, niki, son.kin).
SERVICES = [
    dict(name="Kfet", subtitle="kfet.rezal.fr", url="https://kfet.rezal.fr", icon="kfet", shortcut=True, order=10),
    dict(name="Machines", subtitle="machines à laver", url="https://machines.rezal.fr", icon="machines", shortcut=True, order=20),
    dict(name="Plex", subtitle="films, séries", url="", icon="plex", order=30),
    dict(name="Drive", subtitle="Synology", url="", icon="drive", order=40),
    dict(name="Wifi", subtitle="compte niki", url="", icon="wifi", order=50),
    dict(name="son.kin", subtitle="ZiKfet, ZiO", url="", icon="son", required_roles="zikfet,zio,admin", order=60),
    dict(name="Ma Kfet", subtitle="solde, stats, recharge", url="", icon="kfet", coming_soon=True, order=100),
]


def seed(apps, schema_editor):
    Service = apps.get_model("portal", "Service")
    for s in SERVICES:
        Service.objects.get_or_create(name=s["name"], defaults=s)


def unseed(apps, schema_editor):
    apps.get_model("portal", "Service").objects.filter(name__in=[s["name"] for s in SERVICES]).delete()


class Migration(migrations.Migration):
    dependencies = [("portal", "0001_initial")]
    operations = [migrations.RunPython(seed, unseed)]
