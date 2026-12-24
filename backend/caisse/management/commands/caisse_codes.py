from django.core.management.base import BaseCommand, CommandError

from caisse.importer import refresh_products
from caisse.ledger import Refused

NAMES = {"codes": "codes courts (produits.ref)", "levels": "degrés (produits.admin_level)",
         "free": "prix libres (produits.prix_fixe)", "kitchen": "catégories biffute (categories.infos)", "hidden": "recharges retirées de la carte (categories.infos)"}


class Command(BaseCommand):
    help = "Reprend de l'ancienne Kfet les codes et degrés des produits, sans rien effacer. Essai à blanc par défaut."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="enregistrer")

    def handle(self, *args, **o):
        try:
            out = refresh_products(apply=o["apply"])
        except Refused as e:
            raise CommandError(str(e)) from None
        for k, label in NAMES.items():
            self.stdout.write(f"{label} : {out[k] if out['readable'].get(k, out['readable']['kitchen']) else 'lecture refusée, GRANT à faire (docs/caisse.md)'}")
        for r in out["refused"]:
            self.stdout.write(f"  code pas repris : {r['code']} ({r['product']}), {r['why']}")
        self.stdout.write("Enregistré." if o["apply"] else "Essai à blanc : relance avec --apply pour enregistrer.")
