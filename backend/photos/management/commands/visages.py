"""Cherche en continu les PG inscrits à « Mes photos » (service compose `visages-recherche`).

    manage.py visages            en boucle
    manage.py visages --une-fois jusqu'à ce qu'il n'y ait plus rien à faire, puis s'arrête
"""
import logging
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from photos import engine, nas, search

log = logging.getLogger("kinapp.visages")
PAUSE = 30


class Command(BaseCommand):
    help = "Recherche des visages de « Mes photos » (docs/mes-photos.md)."

    def add_arguments(self, parser):
        parser.add_argument("--une-fois", action="store_true", dest="once")

    def handle(self, *args, once=False, **opts):
        if not (engine.configured() and nas.configured()):
            raise CommandError("VISAGES_URL ou NAS_PHOTOS_* manquant.")
        worker, done, told = search.Worker(), 0, 0.0
        while True:
            close_old_connections()
            busy = False
            try:
                busy = worker.step()
                done += busy
                if not busy or time.monotonic() - told > 300:
                    search.announce()
                    told = time.monotonic()
                if done and (not busy or done % 500 == 0):
                    log.info("%s lectures faites, %s photos en attente", done, search.to_read().count())
            except (engine.EngineDown, nas.NasError) as e:
                log.warning("recherche en pause : %s", e)
                if once:
                    raise CommandError(str(e))
            except Exception:
                log.exception("recherche des visages")
                if once:
                    raise
            if busy:
                continue
            worker.client.logout()  # pas de session NAS ouverte pour rien
            if once:
                return
            done = 0
            time.sleep(PAUSE)
