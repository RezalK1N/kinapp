"""Teste le branchement Kinapp -> service de la VM HelloAsso, sans paiement.

    python manage.py recharge_check            # demande « à blanc » (dry_run)
    python manage.py recharge_check --user jdupont --kfet-id 123 --amount 20

La VM vérifie la signature, l'IP, les URL de retour, puis renvoie le corps qu'elle
enverrait à HelloAsso (payer prérempli, metadata) sans contacter HelloAsso.
"""
import json
import uuid

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from recharge import client


class Command(BaseCommand):
    help = "Demande à blanc (dry_run) au service de rechargement de la VM HelloAsso."

    def add_arguments(self, parser):
        parser.add_argument("--kfet-id", type=int, default=0)
        parser.add_argument("--tel", default="0600000000")
        parser.add_argument("--amount", default="1")
        parser.add_argument("--first-name", default="Test")
        parser.add_argument("--last-name", default="Kinapp")
        parser.add_argument("--email", default="test@example.org")

    def handle(self, *args, **o):
        if not client.enabled():
            raise CommandError("HELLOASSO_RECHARGE_URL ou HELLOASSO_RECHARGE_SECRET manque dans le .env.")
        base = (settings.HELLOASSO_RECHARGE["PUBLIC_URL"] or "https://kinapp.invalid").rstrip("/")
        rid = str(uuid.uuid4())
        payload = {
            "dry_run": True, "request_id": rid, "kfet_user_id": o["kfet_id"], "tel": o["tel"],
            "tel_normalized": o["tel"], "amount_cents": round(float(o["amount"]) * 100), "label": "Test Kinapp",
            "payer": {"firstName": o["first_name"], "lastName": o["last_name"], "email": o["email"]},
            "return_url": f"{base}/recharger/retour/{rid}", "back_url": f"{base}/recharger/annule/{rid}",
            "error_url": f"{base}/recharger/erreur/{rid}",
        }
        code, data = client.post(payload)
        self.stdout.write(f"HTTP {code}")
        self.stdout.write(json.dumps(data, indent=2, ensure_ascii=False))
        if data.get("error") == "dry_run":
            self.stdout.write(self.style.SUCCESS("OK : signature, IP et URL acceptées ; rien n'a été envoyé à HelloAsso."))
        else:
            raise CommandError("Le service n'a pas répondu « dry_run » : voir l'erreur ci-dessus.")
