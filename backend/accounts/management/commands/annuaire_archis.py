"""Compte les PG retirés de l'annuaire (archis) et les prom's illisibles. Lecture seule."""
from collections import Counter

from django.core.management.base import BaseCommand

from accounts import directory


class Command(BaseCommand):
    help = "Combien de PG l'annuaire masque comme archis (prom's <= KINAPP_DIRECTORY_ARCHI_MAX_PROMS)."

    def handle(self, *args, **opts):
        data = directory._entries()
        archis = [e for e in data if directory.is_archi(e["proms"])]
        unknown = [e for e in data if not directory.proms_numbers(e["proms"])]
        self.stdout.write(f"Total : {len(data)} ; archis masqués : {len(archis)} ; restent : {len(data) - len(archis)}")
        self.stdout.write(f"Prom's masquées : {dict(sorted(Counter(e['proms'] for e in archis).items()))}")
        self.stdout.write(f"Prom's vides ou illisibles (gardées) : {len(unknown)} "
                          f"{dict(Counter(e['proms'] for e in unknown).most_common(15))}")
