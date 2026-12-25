"""Prévenir un PG quand son solde Kfet passe sous le seuil (KFET_LOW_BALANCE, 1 €).

GestionKIN ne prévient de rien : on relit les soldes toutes les deux minutes (`jobs`), en une
seule requête sur la clé primaire, et on compare avec l'état retenu au passage précédent
(`KfetLink.balance_low`). Le solde lui-même n'est jamais enregistré.

- La notification part au franchissement seulement : tant que le solde reste sous le seuil, plus
  rien ; elle est réarmée quand il remonte au seuil ou au-dessus.
- Premier passage pour un PG (`balance_low` vide) : on retient l'état sans prévenir.
- L'état est suivi même chez ceux qui ont coupé cette notification, pour ne pas leur envoyer un
  vieux franchissement le jour où ils la réactivent.
- L'état est retenu avant l'envoi : au pire une notification perdue, jamais deux.
"""
import logging
from decimal import Decimal

from django.conf import settings
from django.db.models import Q

from accounts.models import Profile
from notifs import push
from notifs.models import PushSubscription

from . import db, stats
from .models import KfetLink

log = logging.getLogger(__name__)


def _balances(ids) -> dict[int, Decimal]:
    """Soldes des fiches Kfet non supprimées, arrondis au centime."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    marks = ", ".join(["%s"] * len(ids))
    rows = db.fetch(f"SELECT id, credit FROM users WHERE deleted = 0 AND id IN ({marks})", ids)
    return {r["id"]: Decimal(stats.money(r["credit"])) for r in rows if r["credit"] is not None}


def euros(amount: Decimal) -> str:
    return f"{amount:.2f}".replace(".", ",") + " €"


def payload(balance: Decimal) -> dict:
    return {
        "title": f"Solde K'fet : {euros(balance)}",
        "body": f"Ton compte est passé sous {euros(settings.KFET['LOW_BALANCE'])}. Pense à le recharger.",
        "url": "/kfet",
        "tag": "kfet-solde",
        "important": False,
    }


def _wants(user_id: int) -> bool:
    return not Profile.objects.filter(user_id=user_id).filter(
        Q(notif_balance=False) | Q(notif_level=Profile.NOTIF_NONE)
    ).exists()


def check() -> int:
    """Compare les soldes à l'état retenu ; renvoie le nombre de PG prévenus."""
    links = list(KfetLink.objects.filter(status=KfetLink.LINKED, kfet_user_id__isnull=False, user__is_active=True))
    balances = _balances(link.kfet_user_id for link in links)
    notified = 0
    for link in links:
        balance = balances.get(link.kfet_user_id)
        if balance is None:
            continue
        low = balance < settings.KFET["LOW_BALANCE"]
        if low == link.balance_low:
            continue
        # Mise à jour conditionnelle : deux passages simultanés ne préviennent pas deux fois.
        changed = KfetLink.objects.filter(pk=link.pk, balance_low=link.balance_low).update(balance_low=low)
        if not (changed and low and link.balance_low is False and _wants(link.user_id)):
            continue
        subs = list(PushSubscription.objects.filter(user_id=link.user_id))
        if subs and push.send(subs, payload(balance))["sent"]:
            notified += 1
    if notified:
        log.info("solde Kfet bas : %s PG prévenus", notified)
    return notified
