"""Appel signé vers le service de rechargement de la VM HelloAsso.

Contrat (version 1), décrit aussi dans `docs/recharge.md` :

    POST HELLOASSO_RECHARGE_URL
    X-Kinapp-Timestamp: <secondes Unix>
    X-Kinapp-Signature: sha256=<hex HMAC-SHA256(secret, "<timestamp>.<corps brut>")>
    Content-Type: application/json

    {"v": 1, "request_id": "<uuid>", "kfet_user_id": 123, "amount_cents": 2000, "label": "Bucque 46-224",
     "payer": {"firstName": "…", "lastName": "…", "email": "…"},
     "return_url": "https://…", "back_url": "https://…", "error_url": "https://…"}

    -> 200 {"ok": true, "redirect_url": "https://www.helloasso.com/…", "checkout_intent_id": 456,
            "order_ref": 789, "payer_prefilled": true}

La VM fait comme qrcode_verif.php : ligne « en attente » dans consos_lydia (order_ref),
checkout HelloAsso avec metadata.order_ref ; le webhook existant crédite ensuite.
    -> 4xx/5xx {"ok": false, "error": "…"}

Le secret partagé n'est que dans le `.env` de Kinapp et dans la config de la VM.
"""
import hashlib
import hmac
import json
import time
from urllib.parse import urlparse

import requests
from django.conf import settings


class RechargeServiceError(Exception):
    pass


def sign(secret: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def enabled() -> bool:
    c = settings.HELLOASSO_RECHARGE
    return bool(c["URL"] and c["SECRET"])


def _redirect_ok(url: str) -> bool:
    """On ne renvoie le PG que vers HelloAsso, même si la VM répondait n'importe quoi."""
    u = urlparse(url or "")
    host = (u.hostname or "").lower()
    allowed = settings.HELLOASSO_RECHARGE["REDIRECT_HOSTS"]
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in allowed)


def post(payload: dict) -> tuple[int, dict]:
    """Envoie la demande signée ; renvoie (code HTTP, réponse JSON ou {})."""
    c = settings.HELLOASSO_RECHARGE
    body = json.dumps({"v": 1, **payload}, ensure_ascii=False, separators=(",", ":")).encode()
    ts = int(time.time())
    try:
        r = requests.post(
            c["URL"], data=body, timeout=c["TIMEOUT"], allow_redirects=False,
            headers={"Content-Type": "application/json", "X-Kinapp-Timestamp": str(ts),
                     "X-Kinapp-Signature": sign(c["SECRET"], ts, body)},
        )
    except requests.RequestException as e:
        raise RechargeServiceError(f"service injoignable ({e.__class__.__name__})") from e
    try:
        data = r.json()
    except ValueError:
        data = {}
    return r.status_code, data if isinstance(data, dict) else {}


def create_checkout(payload: dict) -> dict:
    code, data = post(payload)
    if code != 200 or not data.get("ok"):
        raise RechargeServiceError(f"HTTP {code} : {str(data.get('error') or 'réponse invalide')[:200]}")
    if not _redirect_ok(data.get("redirect_url")):
        raise RechargeServiceError("lien de paiement refusé (pas un lien HelloAsso)")
    return data
