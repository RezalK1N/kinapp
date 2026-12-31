"""Qui a accès à la reconnaissance des visages (« Mes photos », docs/mes-photos.md).

Onglet « Reconnaissance faciale » de la page Administration, réservé aux admins (vérifiés en
direct dans le LDAP). Personne n'est autorisé par défaut, admins compris : il faut être dans la
liste. Toute la fonction devra passer par `allowed(user)`.
"""
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import FaceAccess


def allowed(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and FaceAccess.objects.filter(user=user).exists())


def _need_admin(request):
    from content.rights import rights_for

    if not rights_for(request.user).admin:
        raise PermissionDenied("Réservé aux admins.")


def _json(access) -> dict:
    from accounts.roles import display_name

    u, p = access.user, getattr(access.user, "profile", None)
    name, full = display_name(u), f"{u.first_name} {u.last_name}".strip()
    bits = [full if full != name else "", f"{p.effective_fams} {p.effective_proms}".strip() if p else ""]
    return {"username": u.username, "name": name, "sub": " · ".join(b for b in bits if b),
            "by": access.added_by, "at": access.added_at}


@api_view(["GET", "POST"])
def access_list(request):
    """GET : les PG autorisés. POST {username} : en autoriser un."""
    from accounts.roles import display_name
    from content import log

    _need_admin(request)
    if request.method == "POST":
        user = get_user_model().objects.filter(
            username__iexact=str(request.data.get("username", "")).strip(), is_active=True).first()
        if user is None:
            raise ValidationError({"detail": "Ce PG ne s'est jamais connecté à Kinapp : il doit le faire d'abord."})
        _, new = FaceAccess.objects.get_or_create(user=user, defaults={"added_by": display_name(request.user)[:177]})
        if new:
            log.add(request.user, f"a donné à {display_name(user)} l'accès à la reconnaissance faciale")
    return Response([_json(a) for a in FaceAccess.objects.select_related("user__profile")])


@api_view(["DELETE"])
def access_detail(request, username):
    from accounts.roles import display_name
    from content import log

    _need_admin(request)
    access = get_object_or_404(FaceAccess.objects.select_related("user"), user__username__iexact=username)
    access.delete()
    log.add(request.user, f"a retiré à {display_name(access.user)} l'accès à la reconnaissance faciale")
    return Response(status=204)
