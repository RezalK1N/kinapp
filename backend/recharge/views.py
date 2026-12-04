"""Onglet « Recharger » : recharge Kfet par HelloAsso, lancée depuis Kinapp.

Kinapp ne touche ni carte bancaire, ni secret HelloAsso, ni la Kfet en écriture, ni niki.
Il demande à la VM HelloAsso (appel signé, `client.py`) un lien de paiement prérempli
avec les infos du PG connecté, y envoie le PG, puis regarde dans la Kfet (lecture seule)
quand le crédit arrive. Le crédit lui-même est fait par la VM, comme pour hello.rezal.fr.
"""
import logging
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from kfet import db, stats
from kfet.linking import Matcher, kfet_id_for, norm_phone

from . import client
from .models import RechargeRequest

log = logging.getLogger(__name__)


def conf():
    return settings.HELLOASSO_RECHARGE


def parse_amount(raw) -> int | None:
    """« 20 », « 12,5 », « 12.50 » -> centimes ; None si invalide ou plus de 2 décimales."""
    try:
        d = Decimal(str(raw).strip().replace(",", ".").replace("€", "").strip())
        if not d.is_finite() or abs(d) > 10**6 or d != d.quantize(Decimal("0.01")):
            return None
    except (InvalidOperation, ValueError):
        return None
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def fiche_label(f) -> str:
    parts = [f.get("bucque") or "", "-".join(p for p in [str(f.get("fams") or ""), str(f.get("proms") or "")] if p)]
    return " ".join(p for p in parts if p).strip() or f"fiche {f['id']}"


def _fiche(kid):
    rows = db.fetch("SELECT id, bucque, fams, proms, nom, prenom, credit, blairal FROM users WHERE id = %s AND deleted = 0",
                    [kid])
    return rows[0] if rows else None


def _public(f):
    return {"id": f["id"], "bucque": f["bucque"] or "", "fams": str(f["fams"] or ""), "proms": str(f["proms"] or ""),
            "name": f"{f['prenom'] or ''} {f['nom'] or ''}".strip()}


def _base_url(request) -> str:
    return (conf()["PUBLIC_URL"] or request.build_absolute_uri("/")).rstrip("/")


def _payer(user) -> dict:
    """Ce que HelloAsso recevra pour préremplir sa page (rien d'autre)."""
    p = {"firstName": (user.first_name or "").strip(), "lastName": (user.last_name or "").strip(),
         "email": (user.email or "").strip()}
    return {k: v[:255] for k, v in p.items() if v}


def _serialize(r: RechargeRequest) -> dict:
    return {"id": str(r.id), "status": r.status, "amount": f"{r.amount_cents / 100:.2f}", "label": r.kfet_label,
            "kfet_user_id": r.kfet_user_id, "created_at": r.created_at.isoformat(),
            "credited_at": r.credited_at.isoformat() if r.credited_at else None}


@api_view(["GET", "POST"])
def recharge(request):
    c = conf()
    if request.method == "GET":
        me = None
        if db.enabled():
            try:
                kid = kfet_id_for(request.user)
                f = _fiche(kid) if kid else None
                me = _public(f) | {"balance": stats.money(f["credit"])} if f else None
            except db.KfetUnavailable:
                pass
        return Response({
            "enabled": client.enabled() and db.enabled(),
            "min": f"{c['MIN_CENTS'] / 100:.2f}", "max": f"{c['MAX_CENTS'] / 100:.2f}",
            "presets": c["PRESETS"],
            "fallback_url": c["FALLBACK_URL"],
            "me": me,
            "payer": _payer(request.user),
            "recent": [_serialize(r) for r in RechargeRequest.objects.filter(user=request.user)[:5]],
        })

    if not (client.enabled() and db.enabled()):
        return Response({"detail": "La recharge depuis Kinapp n'est pas encore branchée."}, status=503)

    since = timezone.now() - timedelta(minutes=10)
    if RechargeRequest.objects.filter(user=request.user, created_at__gte=since).count() >= c["MAX_PER_10_MIN"]:
        return Response({"detail": "Trop de demandes d'un coup : réessaie dans quelques minutes."}, status=429)

    cents = parse_amount(request.data.get("amount"))
    if cents is None:
        return Response({"detail": "Montant invalide."}, status=400)
    if not c["MIN_CENTS"] <= cents <= c["MAX_CENTS"]:
        return Response({"detail": f"Le montant doit être entre {c['MIN_CENTS'] / 100:.0f} € et {c['MAX_CENTS'] / 100:.0f} €."},
                        status=400)
    try:
        kid = int(request.data.get("kfet_user_id"))
    except (TypeError, ValueError):
        return Response({"detail": "Compte Kfet invalide."}, status=400)

    try:
        f = _fiche(kid)
        if not f:
            return Response({"detail": "Fiche Kfet introuvable."}, status=400)
        # La VM retrouve le PG par son téléphone (comme hello.rezal.fr) : on refuse un numéro
        # absent ou partagé par plusieurs fiches, pour ne jamais créditer le mauvais PG.
        tel = norm_phone(f["blairal"])
        if not tel or len(Matcher().by_phone.get(tel, [])) != 1:
            return Response({"detail": "Ce compte Kfet n'a pas de numéro de téléphone unique : la recharge en ligne "
                                       "ne peut pas le retrouver à coup sûr. Passe voir un ZiKfet."}, status=400)
    except db.KfetUnavailable:
        return Response({"detail": "La Kfet est injoignable pour l'instant."}, status=503)

    r = RechargeRequest.objects.create(user=request.user, kfet_user_id=kid, kfet_label=fiche_label(f)[:200],
                                       amount_cents=cents)
    base = _base_url(request)
    payload = {
        "request_id": str(r.id), "kfet_user_id": kid, "tel": str(f["blairal"] or "").strip(), "tel_normalized": tel,
        "amount_cents": cents, "label": r.kfet_label, "payer": _payer(request.user),
        "return_url": f"{base}/recharger/retour/{r.id}",
        "back_url": f"{base}/recharger/annule/{r.id}",
        "error_url": f"{base}/recharger/erreur/{r.id}",
    }
    try:
        data = client.create_checkout(payload)
    except client.RechargeServiceError as e:
        log.warning("recharge %s : %s", r.id, e)
        r.status, r.error = RechargeRequest.FAILED, str(e)[:300]
        r.save(update_fields=["status", "error"])
        return Response({"detail": "Le service de paiement ne répond pas. Réessaie plus tard ou passe par le site "
                                   "habituel.", "fallback_url": c["FALLBACK_URL"]}, status=502)
    r.status = RechargeRequest.REDIRECTED
    r.checkout_intent_id = str(data.get("checkout_intent_id") or "")[:40]
    r.payer_prefilled = data.get("payer_prefilled")
    r.save(update_fields=["status", "checkout_intent_id", "payer_prefilled"])
    return Response({"id": str(r.id), "redirect_url": data["redirect_url"]}, status=status.HTTP_201_CREATED)


def _find_credit(r: RechargeRequest):
    """La ligne de crédit HelloAsso correspondante dans la Kfet (lecture seule), ou None.
    Même PG, produit HelloAsso, même montant, après la demande ; une ligne déjà
    attribuée à une autre demande n'est pas reprise."""
    ids = [int(i) for i in conf()["KFET_PRODUCT_IDS"] if str(i).strip().isdigit()]
    if not ids:
        return None
    marks = ",".join(["%s"] * len(ids))
    rows = db.fetch(
        f"SELECT id, date FROM consos WHERE users_id = %s AND produits_id IN ({marks}) AND date >= %s"
        " AND montant BETWEEN %s AND %s ORDER BY date LIMIT 10",
        [r.kfet_user_id, *ids, int(r.created_at.timestamp()) - 120,
         -r.amount_cents / 100 - 0.004, -r.amount_cents / 100 + 0.004],
    )
    taken = set(RechargeRequest.objects.exclude(pk=r.pk).exclude(kfet_conso_id=None)
                .filter(kfet_user_id=r.kfet_user_id).values_list("kfet_conso_id", flat=True))
    return next((row for row in rows if row["id"] not in taken), None)


@api_view(["GET"])
def recharge_status(request, rid):
    r = RechargeRequest.objects.filter(pk=rid, user=request.user).first()
    if not r:
        return Response({"detail": "Demande introuvable."}, status=404)
    out = _serialize(r)
    if not db.enabled():
        return Response(out)
    try:
        if r.status == RechargeRequest.REDIRECTED:
            row = _find_credit(r)
            if row:
                r.status, r.kfet_conso_id = RechargeRequest.CREDITED, row["id"]
                r.credited_at = timezone.now()
                r.save(update_fields=["status", "kfet_conso_id", "credited_at"])
                out = _serialize(r)
        f = _fiche(r.kfet_user_id)
        mine = r.kfet_user_id == kfet_id_for(request.user)
        out["balance"] = stats.money(f["credit"]) if f and (mine or settings.KFET["SEARCH_SHOW_BALANCE"]) else None
    except db.KfetUnavailable:
        pass
    return Response(out)
