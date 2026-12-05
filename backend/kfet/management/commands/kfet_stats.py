from django.core.management.base import BaseCommand

from kfet.stats import general


class Command(BaseCommand):
    help = "Recalcule les stats générales de la Kfet (à lancer en cron, ex. toutes les heures)."

    def handle(self, *args, **opts):
        data = general(force=True)
        self.stdout.write(self.style.SUCCESS(f"Stats Kfet recalculées : {data['count']} consos sur {data['days']} jours."))
