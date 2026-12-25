"""Tâches périodiques de Kinapp, lancées par le service « jobs » du compose.

- toutes les heures : stats générales de la Kfet (kfet_stats) ;
- toutes les 2 minutes : notification des soldes Kfet passés sous 1 € (kfet_solde) ;
- toutes les heures : dossiers photos du NAS (photos_index) si le NAS est branché, ou dans la
  minute après le bouton « Actualiser maintenant » de l'admin ;
- une fois par jour : purge des profils Kinapp sans connexion (purge_profils).
Une tâche qui échoue est journalisée et retentée au tour suivant, sans arrêter la boucle.
"""
import logging
import os
import sys
import time
from pathlib import Path

import django

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # le projet Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kinapp.settings")
django.setup()

from django.core.management import call_command  # noqa: E402
from django.db import close_old_connections  # noqa: E402

log = logging.getLogger("kinapp.jobs")
HOUR = 3600
JOBS = [("kfet_solde", 120), ("kfet_stats", HOUR), ("photos_index", HOUR), ("purge_profils", 24 * HOUR)]
last: dict[str, float] = {}


def run(name):
    if name == "kfet_stats":
        from kfet import db

        if not db.enabled():
            return  # Kfet non branchée (KFET_DATABASE_URL vide)
    if name == "kfet_solde":
        from kfet import db
        from notifs import push

        if not (db.enabled() and push.enabled()):
            return
    if name == "photos_index":
        from photos import nas

        if not nas.configured():
            return  # NAS non branché (NAS_PHOTOS_* vides)
    close_old_connections()  # pas de requête HTTP ici pour écarter une connexion morte
    try:
        if name == "kfet_solde":  # trop fréquent pour une ligne de log à chaque passage
            with open(os.devnull, "w") as quiet:
                call_command(name, stdout=quiet)
            return
        call_command(name)
        log.info("%s terminé", name)
    except Exception:
        log.exception("%s a échoué", name)


def _photos_refresh_requested() -> bool:
    try:
        from photos import index

        return index.refresh_requested(clear=True)
    except Exception:
        return False


if __name__ == "__main__":
    log.info("tâches périodiques : %s", ", ".join(n for n, _ in JOBS))
    while True:
        now = time.monotonic()
        for name, every in JOBS:
            if name == "photos_index" and _photos_refresh_requested():
                last[name] = -every  # bouton « Actualiser maintenant » de l'admin
            if now - last.get(name, -every) >= every:
                last[name] = now
                run(name)
        time.sleep(60)
