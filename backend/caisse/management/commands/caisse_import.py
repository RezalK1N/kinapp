from django.core.management.base import BaseCommand, CommandError

from caisse import importer
from caisse.ledger import Refused, actor


class Command(BaseCommand):
    help = "Copie l'ancienne Kfet dans le nouveau site (essai à blanc par défaut ; GestionKIN n'est que lu)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Fait vraiment la copie.")
        parser.add_argument("--reset", action="store_true", help="Efface d'abord toutes les opérations (mode test seulement).")

    def handle(self, *args, **opts):
        try:
            if not opts["apply"]:
                data = importer.read()
                self.stdout.write("Essai à blanc : " + ", ".join(f"{k} {len(v)}" for k, v in data.items()))
                self.stdout.write("Relance avec --apply pour copier.")
                return
            counts = importer.run(actor(None), reset=opts["reset"])
        except Refused as e:
            raise CommandError(str(e)) from None
        self.stdout.write(", ".join(f"{k} {v}" for k, v in counts.items()))
