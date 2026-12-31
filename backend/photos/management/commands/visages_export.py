"""Donne les photos de référence validées à l'outil d'essai (`visages/`, docs/mes-photos.md).

    docker compose exec -T api python manage.py visages_export | sudo tar x -C /srv/essai/selfies

Archive tar sur la sortie standard, un dossier par PG. Rien n'est écrit dans Kinapp. Les copies
sont à effacer après l'essai (`essai effacer`).
"""
import io
import re
import sys
import tarfile

from django.core.management.base import BaseCommand, CommandError

from photos import selfies
from photos.faces import MIN_PHOTOS
from photos.models import FaceAccess


class Command(BaseCommand):
    help = "Photos de référence validées, en tar sur la sortie standard."

    def handle(self, *args, **opts):
        out = getattr(sys.stdout, "buffer", None)
        if out is None or sys.stdout.isatty():
            raise CommandError("Rediriger la sortie vers `tar x -C <dossier>`.")
        rows = FaceAccess.objects.filter(status=FaceAccess.ACCEPTED, user__is_active=True).select_related("user")
        with tarfile.open(fileobj=out, mode="w|") as tar:
            for access in rows.prefetch_related("selfies"):
                files = [d for d in map(selfies.read, access.selfies.all()) if d]
                if len(files) < MIN_PHOTOS:
                    self.stderr.write(f"{access.user.username} : moins de {MIN_PHOTOS} photos, ignoré.")
                    continue
                folder = re.sub(r"[^\w@+-]", "_", access.user.username)
                for n, data in enumerate(files, 1):
                    info = tarfile.TarInfo(f"{folder}/{n}.webp")
                    info.size, info.mode = len(data), 0o600
                    tar.addfile(info, io.BytesIO(data))
                self.stderr.write(f"{access.user.username} : {len(files)} photos.")
