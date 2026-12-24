from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts import roles as R

from . import db, stats
from .linking import Matcher, kfet_id_for, refresh_profile
from .models import KfetLink


def _unavailable(msg="La Kfet est injoignable pour l'instant."):
    return Response({"detail": msg}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def kfet_view(methods=("GET",)):
    """PG connecté, erreurs de la BDD Kfet transformées en 503. Rien n'est jamais
    écrit dans GestionKIN : les seules écritures sont les liens, dans Kinapp."""

    def deco(fn):
        @api_view(list(methods))
        def wrapper(request, *args, **kwargs):
            if not db.enabled():
                return _unavailable("L'onglet Kfet n'est pas encore branché.")
            try:
                return fn(request, *args, **kwargs)
            except db.KfetUnavailable:
                return _unavailable()

        wrapper.__name__ = fn.__name__
        return wrapper

    return deco


def can_validate(user) -> bool:
    """Qui valide les demandes de lien : admins et ZiKfet."""
    return R.has_any_role(user, {R.ADMIN, R.ZIKFET})


def _fiche(kid):
    f = Matcher().by_id.get(kid)
    if not f:
        return None
    return {"id": f["id"], "bucque": f["bucque"], "fams": f["fams"], "proms": f["proms"],
            "name": f"{f['prenom'] or ''} {f['nom'] or ''}".strip()}


def _not_linked(user):
    link = KfetLink.objects.filter(user=user, status=KfetLink.PENDING).first()
    return {
        "linked": False,
        "pending": _fiche(link.kfet_user_id) if link else None,
        "can_validate": can_validate(user),
    }


@kfet_view()
def me(request):
    """Ma fiche, mon solde et mes stats. `?light=1` (accueil) : sans les stats, donc sans
    relire un an de consos à chaque ouverture de l'appli."""
    kid = kfet_id_for(request.user)
    rows = db.fetch("SELECT id, bucque, fams, proms, credit FROM users WHERE id = %s", [kid]) if kid else []
    if not rows:
        return Response(_not_linked(request.user))
    refresh_profile(request.user)
    u = rows[0]
    return Response({
        "linked": True,
        "can_validate": can_validate(request.user),
        "bucque": u["bucque"] or "", "fams": str(u["fams"] or ""), "proms": str(u["proms"] or ""),
        "balance": stats.money(u["credit"]),
        "id": kid,
        "can_see_others": _can_see_others(request.user),
        "stats": None if request.query_params.get("light") == "1" else stats.personal(kid),
    })


@kfet_view()
def my_history(request):
    kid = kfet_id_for(request.user)
    if not kid:
        return Response(_not_linked(request.user))
    before = request.query_params.get("before")
    before = int(before) if before and before.isdigit() else None
    return Response(stats.history(kid, before))


def _can_see_others(user) -> bool:
    roles = set(settings.KFET["OTHERS_PAGE_ROLES"])
    return not roles or R.has_any_role(user, roles)


def _pg_or_404(pg_id):
    rows = db.fetch("SELECT id, bucque, fams, proms, nom, prenom, credit FROM users WHERE id = %s AND deleted = 0", [pg_id])
    return rows[0] if rows else None


@kfet_view()
def pg_page(request, pg_id):
    """Page de consos d'un autre PG (depuis la recherche)."""
    if not _can_see_others(request.user):
        return Response({"detail": "Tu ne peux pas voir les consos des autres PGs."}, status=403)
    u = _pg_or_404(pg_id)
    if not u:
        return Response({"detail": "PG introuvable."}, status=404)
    return Response({
        "id": u["id"], "bucque": u["bucque"] or "", "fams": str(u["fams"] or ""), "proms": str(u["proms"] or ""),
        "name": f"{u['prenom'] or ''} {u['nom'] or ''}".strip(),
        "balance": stats.money(u["credit"]) if settings.KFET["SEARCH_SHOW_BALANCE"] else None,
        "is_me": u["id"] == kfet_id_for(request.user),
        "stats": stats.personal(u["id"]),
    })


@kfet_view()
def pg_history(request, pg_id):
    if not _can_see_others(request.user):
        return Response({"detail": "Tu ne peux pas voir les consos des autres PGs."}, status=403)
    if not _pg_or_404(pg_id):
        return Response({"detail": "PG introuvable."}, status=404)
    before = request.query_params.get("before")
    return Response(stats.history(pg_id, int(before) if before and before.isdigit() else None))


@kfet_view()
def general_stats(request):
    return Response(stats.general())


@kfet_view()
def search(request):
    q = (request.query_params.get("q") or "").strip()
    if len(q) < 2:
        return Response([])
    clauses, params = [], []
    for v in db.as_stored(q):
        like = f"%{v}%"
        clauses.append("bucque LIKE %s OR nom LIKE %s OR prenom LIKE %s")
        params += [like, like, like]
    clauses.append("fams = %s OR proms = %s")
    params += [q, q]
    rows = db.fetch(
        "SELECT id, bucque, fams, proms, nom, prenom, credit FROM users WHERE deleted = 0 AND"
        f" ({' OR '.join(clauses)}) ORDER BY bucque LIMIT 46",
        params,
    )
    show = settings.KFET["SEARCH_SHOW_BALANCE"]
    return Response([
        {"id": r["id"], "bucque": r["bucque"] or "", "fams": str(r["fams"] or ""), "proms": str(r["proms"] or ""),
         "name": f"{r['prenom'] or ''} {r['nom'] or ''}".strip(),
         "balance": stats.money(r["credit"]) if show else None}
        for r in rows
    ])


@kfet_view(methods=("POST",))
def claim(request):
    """« C'est moi » : le PG choisit sa fiche Kfet ; un admin ou un ZiKfet valide."""
    if kfet_id_for(request.user):
        return Response({"detail": "Ton compte est déjà relié à une fiche Kfet."}, status=400)
    try:
        kid = int(request.data.get("kfet_user_id"))
    except (TypeError, ValueError):
        return Response({"detail": "Fiche Kfet invalide."}, status=400)
    if not _fiche(kid):
        return Response({"detail": "Fiche Kfet introuvable."}, status=400)
    KfetLink.objects.update_or_create(
        user=request.user,
        defaults={"kfet_user_id": kid, "method": KfetLink.CLAIM, "status": KfetLink.PENDING, "validated_by": None},
    )
    return Response(_not_linked(request.user))


@kfet_view()
def claims(request):
    if not can_validate(request.user):
        return Response({"detail": "Réservé aux admins et aux ZiKfet."}, status=403)
    out = []
    for link in KfetLink.objects.filter(status=KfetLink.PENDING).select_related("user__profile"):
        u = link.user
        out.append({
            "id": link.id,
            "account": {"username": u.username, "name": f"{u.first_name} {u.last_name}".strip(), "display": R.display_name(u)},
            "fiche": _fiche(link.kfet_user_id),
            # Une fiche peut avoir plusieurs comptes niki (vu en vrai) : on le signale au valideur.
            "already_linked_to": list(KfetLink.objects.filter(kfet_user_id=link.kfet_user_id, status=KfetLink.LINKED)
                                      .values_list("user__username", flat=True)),
            "asked_at": link.checked_at.isoformat(),
        })
    return Response(out)


@kfet_view(methods=("POST",))
def decide(request, link_id, decision):
    if not can_validate(request.user):
        return Response({"detail": "Réservé aux admins et aux ZiKfet."}, status=403)
    link = KfetLink.objects.filter(id=link_id, status=KfetLink.PENDING).first()
    if not link:
        return Response({"detail": "Demande introuvable ou déjà traitée."}, status=404)
    if link.user_id == request.user.id and decision == "approve":
        return Response({"detail": "Tu ne peux pas valider ta propre demande."}, status=403)
    if decision not in ("approve", "reject"):
        return Response({"detail": "Décision inconnue."}, status=400)
    if decision == "approve":
        link.status, link.validated_by = KfetLink.LINKED, request.user
        link.save()
        refresh_profile(link.user)
    else:
        link.delete()
    return Response({"ok": True})
