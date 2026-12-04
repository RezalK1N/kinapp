from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from django.conf import settings

from . import db, stats
from .linking import kfet_id_for


def _unavailable(msg="La Kfet est injoignable pour l'instant."):
    return Response({"detail": msg}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def kfet_view(fn):
    """Lecture seule, PG connecté, erreurs de la BDD Kfet transformées en 503."""

    @api_view(["GET"])
    def wrapper(request, *args, **kwargs):
        if not db.enabled():
            return _unavailable("L'onglet Kfet n'est pas encore branché.")
        try:
            return fn(request, *args, **kwargs)
        except db.KfetUnavailable:
            return _unavailable()

    wrapper.__name__ = fn.__name__
    return wrapper


def _me_or_none(request):
    return kfet_id_for(request.user)


NOT_LINKED = {"linked": False, "detail": "On n'a pas trouvé ta fiche Kfet. Demande au Rézal de la relier à ton compte."}


@kfet_view
def me(request):
    kid = _me_or_none(request)
    if not kid:
        return Response(NOT_LINKED)
    rows = db.fetch("SELECT id, bucque, fams, proms, credit, nom, prenom FROM users WHERE id = %s", [kid])
    if not rows:
        return Response(NOT_LINKED)
    u = rows[0]
    return Response({
        "linked": True,
        "bucque": u["bucque"] or "", "fams": str(u["fams"] or ""), "proms": str(u["proms"] or ""),
        "balance": stats.money(u["credit"]),
        "stats": stats.personal(kid),
    })


@kfet_view
def my_history(request):
    kid = _me_or_none(request)
    if not kid:
        return Response(NOT_LINKED)
    before = request.query_params.get("before")
    before = int(before) if before and before.isdigit() else None
    return Response(stats.history(kid, before))


@kfet_view
def general_stats(request):
    return Response(stats.general())


@kfet_view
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
