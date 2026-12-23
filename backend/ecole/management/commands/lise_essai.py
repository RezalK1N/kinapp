"""Essai réel de la lecture des notes et absences, avec son propre compte Lise.

    docker compose exec api python manage.py lise_essai 2024-1234

Le mot de passe est demandé sans être affiché, et n'est gardé nulle part. La commande
n'affiche ni note ni matière : seulement ce que Kinapp a trouvé (menus, nombre de lignes).
"""
import getpass

from django.core.management.base import BaseCommand, CommandError

from ecole import scolarite


class Command(BaseCommand):
    help = "Teste la connexion à Lise et la lecture des notes et absences (rien n'est enregistré)."

    def add_arguments(self, parser):
        parser.add_argument("identifiant", help="Identifiant Lise, ex. 2024-1234")

    def handle(self, *args, identifiant, **opts):
        password = getpass.getpass("Mot de passe Lise : ")
        client = scolarite.Client()
        try:
            client.login(identifiant, password)
        except scolarite.LiseError as e:
            raise CommandError(f"Connexion : {type(e).__name__} ({e})")
        finally:
            client.close()
        self.stdout.write("Connexion : OK")
        cookies, failed = client.cookies(), False
        for kind in scolarite.PAGES:
            client = scolarite.Client(cookies)  # nouveau délai total par page
            try:
                page = client.read(kind)
                self.stdout.write(f"{kind} : {len(page['items'])} ligne(s) lue(s), {page['skipped']} illisible(s), "
                                  f"{'tableau complet' if page['complete'] else 'IL MANQUE DES LIGNES'}")
            except scolarite.LiseError as e:
                failed = True
                self.stdout.write(f"{kind} : {type(e).__name__} ({e})")
                try:
                    home = client._open("GET", client.base)[0]
                    names = [n for n, _ in scolarite._submenus(home) + scolarite._menu_entries(home)]
                    self.stdout.write("  menus vus : " + ", ".join(names))
                except scolarite.LiseError:
                    pass
            finally:
                client.close()
        if failed:
            raise CommandError("Au moins une page n'a pas été lue.")
