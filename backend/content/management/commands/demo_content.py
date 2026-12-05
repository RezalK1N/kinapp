"""Remplit la base avec quelques infos et événements d'exemple (dev uniquement)."""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.backends import sync_user
from accounts.providers.mock import MOCK_USERS
from content.models import Event, News


class Command(BaseCommand):
    help = "Crée des infos et des événements d'exemple."

    def handle(self, *args, **opts):
        comm = sync_user(MOCK_USERS["comm"])
        rezal = sync_user(MOCK_USERS["admin"])
        News.objects.get_or_create(
            title="Fin'ss du BDE samedi", defaults=dict(
                body="Rendez-vous à la Biffute à midi.", pinned_until=timezone.now() + timedelta(days=3), author=comm
            )
        )
        News.objects.get_or_create(
            title="Coupure wifi mardi 9h-10h", defaults=dict(body="Maintenance de la baie, désolé !", author=rezal)
        )
        today = timezone.localtime().replace(minute=0, second=0, microsecond=0)
        # (jour, heure, durée en heures ou None, titre, lieu)
        for days, hour, hours, title, loc in [
            (0, 21, 4, "Soirée Kfet", "Kfet"),
            (1, 12, None, "Déj' des fam's", "Biffute"),
            (1, 13, 2, "Réunion comm", "Salle commune"),
            (2, 12, 3, "Fin'ss du BDE", "Biffute"),
            (3, 8, 2, "Footing", "Parc"),
            (5, 18, 2, "AG Rézal", "Salle commune"),
            (7, 20, 3, "Ciné Plex", "Foyer"),
        ]:
            start = (today + timedelta(days=days)).replace(hour=hour)
            end = start + timedelta(hours=hours) if hours else None
            Event.objects.get_or_create(title=title, defaults=dict(start=start, end=end, location=loc, author=comm))
        self.stdout.write(self.style.SUCCESS("Contenu d'exemple créé."))
