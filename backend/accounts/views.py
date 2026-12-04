from django.contrib.auth import authenticate, login, logout
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.authentication import SessionAuthentication
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from . import roles as R


def proms_choices() -> list[str]:
    """Prom's possibles, de la plus récente à la plus ancienne : l'année 2026 donne 226."""
    from django.utils import timezone

    newest = timezone.localdate().year - 1800
    return [str(p) for p in range(newest, newest - 15, -1)]


def validate_field(field, value):
    """Renvoie un message d'erreur, ou None si la valeur (déjà nettoyée) est acceptable."""
    if not value:
        return None  # vide = on reprend la valeur de niki
    if field == "custom_proms" and value not in proms_choices():
        return "Prom's à choisir dans la liste."
    if field == "custom_fams" and not (value.isdigit() and 1 <= int(value) <= 999):
        return "Fam's : un nombre entre 1 et 999."
    return None


def enforce_csrf(request):
    """DRF ne vérifie le CSRF que pour les utilisateurs déjà connectés : on le force
    sur login/logout pour qu'un site tiers ne puisse pas connecter un PG à un autre compte."""
    SessionAuthentication().enforce_csrf(request)


def serialize_me(user):
    from .models import Profile

    profile = Profile.objects.filter(user=user).first()  # toujours frais (saisies, fiche Kfet)
    roles = R.user_roles(user)
    return {
        "username": user.get_username(),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "bucque": profile.effective_bucque if profile else "",
        "niki_bucque": profile.default_bucque if profile else "",
        "kgibs": profile.kgibs if profile else "",
        "display_name": R.display_name(user),
        "fams": profile.effective_fams if profile else "",
        "proms": profile.effective_proms if profile else "",
        "niki_fams": profile.default_fams if profile else "",
        "niki_proms": profile.default_proms if profile else "",
        "proms_choices": proms_choices(),
        "roles": sorted(roles),
        "role_labels": [R.ROLE_LABELS.get(r, r) for r in sorted(roles)],
        "can_publish": R.can_publish(user),
        "is_admin": R.is_admin(user),
        "can_access_admin": user.is_staff,
        "hide_phone": profile.hide_phone if profile else False,
    }


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf(request):
    """Pose le cookie CSRF ; le front l'appelle au démarrage."""
    return Response({"ok": True})


class LoginThrottle(AnonRateThrottle):
    """Limite les tentatives de connexion par IP (KINAPP_LOGIN_RATE)."""

    scope = "login"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login_view(request):
    enforce_csrf(request)
    username = (request.data.get("username") or "").strip()
    password = request.data.get("password") or ""
    try:
        user = authenticate(request, username=username, password=password)
    except Exception:
        return Response(
            {"detail": "Impossible de joindre niki pour l'instant. Réessaie dans un moment."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if user is None:
        return Response({"detail": "Identifiant ou mot de passe incorrect."}, status=status.HTTP_400_BAD_REQUEST)
    login(request, user)
    _refresh_from_kfet(user)
    return Response(serialize_me(user))


def _refresh_from_kfet(user):
    """Au login, recopie bucque / fam's / prom's de la fiche Kfet (sans bloquer si la
    Kfet est injoignable)."""
    from kfet import db as kfet_db
    from kfet.linking import refresh_profile

    if not kfet_db.enabled():
        return
    try:
        refresh_profile(user)
        user.refresh_from_db()
    except Exception:
        import logging

        logging.getLogger(__name__).warning("fiche Kfet non relue pour %s", user, exc_info=True)


@api_view(["POST"])
@permission_classes([AllowAny])
def logout_view(request):
    enforce_csrf(request)
    logout(request)
    return Response({"ok": True})


@api_view(["GET", "PATCH"])
def me(request):
    """GET : le PG connecté. PATCH : ses propres infos (hide_phone, custom_bucque, kgibs,
    custom_fams, custom_proms), stockées dans Kinapp uniquement : rien n'est écrit dans niki."""
    if request.method == "PATCH":
        from .models import Profile

        profile, _ = Profile.objects.get_or_create(user=request.user)
        changed = []
        if "hide_phone" in request.data:
            profile.hide_phone = bool(request.data["hide_phone"])
            changed.append("hide_phone")
        for field in ("custom_bucque", "kgibs", "custom_fams", "custom_proms"):
            if field in request.data:
                value = str(request.data[field] or "").strip()
                max_len = Profile._meta.get_field(field).max_length
                if len(value) > max_len:
                    return Response({field: f"{max_len} caractères maximum."}, status=status.HTTP_400_BAD_REQUEST)
                error = validate_field(field, value)
                if error:
                    return Response({field: error}, status=status.HTTP_400_BAD_REQUEST)
                setattr(profile, field, value)
                changed.append(field)
        if changed:
            profile.save(update_fields=changed)
        request.user.refresh_from_db()
    return Response(serialize_me(request.user))


@api_view(["GET"])
def annuaire(request):
    """Annuaire complet des PGs (le front filtre). Réservé aux PGs connectés."""
    from .directory import entries

    try:
        return Response(entries())
    except Exception:
        return Response(
            {"detail": "Annuaire indisponible pour l'instant (niki injoignable)."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
