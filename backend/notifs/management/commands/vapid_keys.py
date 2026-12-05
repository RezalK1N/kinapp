"""Génère une paire de clés VAPID pour les notifications push, à copier dans le .env.

À faire une seule fois : changer de clés désabonne tous les appareils (les PG doivent
réactiver les notifications). La clé privée ne va que dans le .env, jamais dans le repo.
"""
import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.core.management.base import BaseCommand


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Command(BaseCommand):
    help = "Affiche une nouvelle paire de clés VAPID (VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY)."

    def handle(self, *args, **opts):
        key = ec.generate_private_key(ec.SECP256R1())
        private = key.private_numbers().private_value.to_bytes(32, "big")
        public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.stdout.write("# À copier dans le .env (jamais dans le repo) :")
        self.stdout.write(f"VAPID_PUBLIC_KEY={b64url(public)}")
        self.stdout.write(f"VAPID_PRIVATE_KEY={b64url(private)}")
        self.stdout.write("VAPID_SUBJECT=mailto:<adresse de contact du bureau>")
