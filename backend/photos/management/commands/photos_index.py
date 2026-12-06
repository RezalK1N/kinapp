from django.core.management.base import BaseCommand

from photos import index, nas


class Command(BaseCommand):
    help = ("Lit les dossiers photos du NAS (lecture seule) : nouveaux albums (cachés), "
            "nouvelles photos et miniatures des albums publiés.")

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=None, help="Nombre max de photos traitées.")
        parser.add_argument("--all", action="store_true", help="Traiter aussi les albums non publiés.")
        parser.add_argument("--list", action="store_true",
                            help="Seulement tester la connexion et lister les racines (rien d'écrit).")

    def handle(self, *args, **o):
        if not nas.configured():
            self.stdout.write("NAS non configuré (NAS_PHOTOS_URL / _USER / _PASSWORD) : rien à faire.")
            return
        if o["list"]:
            from django.conf import settings

            with nas.Client() as c:
                self.stdout.write("Connexion au NAS : OK")
                for root in settings.PHOTOS["ROOTS"]:
                    self.stdout.write(f"\n{root}")
                    for e in c.list(root):
                        self.stdout.write(f"  {'[dossier] ' if e.is_dir else ''}{e.name}")
            return
        stats = index.run(only_visible=not o["all"], limit=o["limit"], log_fn=self.stdout.write)
        self.stdout.write(f"Nouveaux albums : {stats['albums_new']} ; photos traitées : {stats['done']} ; "
                          f"illisibles : {stats['failed']}")
