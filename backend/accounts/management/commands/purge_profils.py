"""Supprime les profils Kinapp sans connexion depuis KINAPP_RETENTION_DAYS jours.

À lancer par cron (une fois par jour suffit). Ne touche qu'à la base Kinapp : niki et
la Kfet ne sont jamais modifiés. Les superutilisateurs ne sont pas concernés.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from accounts.views import delete_kinapp_user
from ecole.models import LiseDevice


class Command(BaseCommand):
    help = "Supprime les profils Kinapp inactifs (durée : KINAPP_RETENTION_DAYS)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None, help="Remplace KINAPP_RETENTION_DAYS.")
        parser.add_argument("--dry-run", action="store_true", help="Affiche sans supprimer.")

    def handle(self, *args, days=None, dry_run=False, **opts):
        days = days or settings.KINAPP_LEGAL["RETENTION_DAYS"]
        limit = timezone.now() - timedelta(days=days)
        old = get_user_model().objects.filter(is_superuser=False).filter(
            Q(last_login__lt=limit) | Q(last_login__isnull=True, date_joined__lt=limit))
        n = old.count()
        if not dry_run:
            for user in old:
                delete_kinapp_user(user)
            from content import log

            log.purge()  # journal de l'administration (KINAPP_LOG_DAYS)
            from votes import ballot

            ballot.purge()  # présents et votants des vieilles séances (KINAPP_VOTE_DAYS)
            from surveys import rules

            rules.purge()  # sondages anonymes terminés à détacher, vieux sondages (KINAPP_SURVEY_DAYS)
            from photos import faces

            faces.purge()  # photos de référence de « Mes photos » trop vieilles (faces.KEEP_DAYS)
            # Accès à Lise expirés (mot de passe chiffré, copie des notes) : effacés aussi.
            LiseDevice.objects.filter(expires__lte=timezone.now()).delete()
        verb = "à supprimer" if dry_run else "supprimés"
        self.stdout.write(f"{n} profil(s) Kinapp sans connexion depuis {days} jours {verb}.")
