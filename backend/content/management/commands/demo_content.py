"""Remplit la base avec quelques actus et événements d'exemple (dev uniquement)."""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.backends import sync_user
from accounts.providers.mock import MOCK_USERS
from content.models import Event, News


class Command(BaseCommand):
    help = "Crée des actus et des événements d'exemple."

    def handle(self, *args, **opts):
        comm = sync_user(MOCK_USERS["comm"])
        rezal = sync_user(MOCK_USERS["admin"])
        News.objects.get_or_create(
            title="Fin'ss du BDE samedi", defaults=dict(body="Rendez-vous à la Biffute à midi.", pinned=True, author=comm)
        )
        News.objects.get_or_create(
            title="Coupure wifi mardi 9h-10h", defaults=dict(body="Maintenance de la baie, désolé !", author=rezal)
        )
        today = timezone.localtime().replace(minute=0, second=0, microsecond=0)
        for days, hour, title, loc in [
            (0, 21, "Soirée Kfet", "Kfet"),
            (2, 12, "Fin'ss du BDE", "Biffute"),
            (5, 18, "AG Rézal", "Salle commune"),
            (7, 20, "Ciné Plex", "Foyer"),
        ]:
            Event.objects.get_or_create(
                title=title, defaults=dict(start=(today + timedelta(days=days)).replace(hour=hour), location=loc, author=comm)
            )
        self.stdout.write(self.style.SUCCESS("Contenu d'exemple créé."))
