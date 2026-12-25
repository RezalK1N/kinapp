from django.core.management.base import BaseCommand

from kfet import db, solde
from notifs import push


class Command(BaseCommand):
    help = "Prévient les PG dont le solde Kfet vient de passer sous KFET_LOW_BALANCE (lancé par jobs)."

    def handle(self, *args, **opts):
        if not db.enabled() or not push.enabled():
            self.stdout.write("Kfet ou notifications non branchées : rien à faire.")
            return
        self.stdout.write(f"{solde.check()} PG prévenus.")
