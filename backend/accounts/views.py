import hashlib

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import caches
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
    if field == "lise_id":
        from ecole.lise import valid_id

        return None if valid_id(value) else "Identifiant Lise au format 2024-1234."
    if field in ("custom_fams", "kgibs", "custom_bucque", "custom_first_name", "custom_last_name") and any(not c.isprintable() for c in value):
        return "Caractères de contrôle interdits."
    return None


def enforce_csrf(request):
    """DRF ne vérifie le CSRF que pour les utilisateurs déjà connectés : on le force
    sur login/logout pour qu'un site tiers ne puisse pas connecter un PG à un autre compte."""
    SessionAuthentication().enforce_csrf(request)


AVATAR_PX = 256  # photo de profil : affichée au plus en 54 px (écrans très denses compris)


def serialize_me(user):
    from .models import Profile

    profile = Profile.objects.filter(user=user).first()  # toujours frais (saisies, fiche Kfet)
    roles = R.user_roles(user)
    from content import bools
    from content.rights import my_rights, rights_for

    rights = rights_for(user)
    mine = my_rights(user)
    from caisse.access import can_enter

    return {
        "username": user.get_username(),
        "first_name": profile.effective_first_name if profile else user.first_name,
        "last_name": profile.effective_last_name if profile else user.last_name,
        "niki_first_name": user.first_name,
        "niki_last_name": user.last_name,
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
        # Droits de publication (page Administration, content.rights).
        # can_publish / can_post_info : publier ou proposer quelque chose ; *_everyone : publier
        # pour tout le monde sans validation ; everyone_mode : « publish », « propose » ou null.
        "can_publish": rights.can_post("event"),
        "can_publish_everyone": R.can_publish(user),
        "can_post_info": rights.can_post("news"),
        "can_post_info_everyone": R.can_post_info(user),
        "everyone_mode": mine["everyone_mode"],
        # Canaux de « Publier pour » ; mode « propose » = soumis à validation.
        "info_audiences": mine["channels"],
        # Même chose pour l'agenda (un rôle peut séparer infos et événements).
        "event_everyone_mode": mine["event_everyone_mode"],
        "event_audiences": mine["event_channels"],
        "can_pin_info": R.can_pin_info(user),
        "can_review": rights.can_review(),
        # Profil, « Mes droits » : rôles de publication, associations (rôle dans chacune), droits.
        "publish_roles": mine["roles"],
        "role_sources": mine["role_sources"],
        "associations": mine["associations"],
        "channel_rights": mine["rights"],
        "other_groups": mine["groups"],
        # Page Administration : permissions de ses rôles, associations où il est Zident.
        "admin_perms": mine["perms"],
        "managed_associations": mine["manages"],
        "suspension": mine["suspension"],
        # Page Compte : photo de profil, mes bool'ss ; bool'ss que ce PG doit valider.
        "avatar": profile.avatar.url if profile and profile.avatar else None,
        "boolss": bools.of(user),
        "boolss_to_review": bools.waiting_for(user),
        "notif_level": profile.notif_level if profile else Profile.NOTIF_ALL,
        "notif_balance": profile.notif_balance if profile else True,
        "low_balance": str(settings.KFET["LOW_BALANCE"]),
        "is_admin": R.is_admin(user),
        "can_access_admin": user.is_staff,
        # Nouveau site Kfet : réservé à la team Rézal pendant les tests.
        "can_caisse": can_enter(user),
        "hide_phone": profile.hide_phone if profile else False,
        "lise_id": profile.lise_id if profile else "",
        "terms_accepted": terms_accepted(profile),
    }


def terms_accepted(profile) -> bool:
    from django.conf import settings

    return bool(profile and profile.terms_version == settings.KINAPP_LEGAL["TERMS_VERSION"])


@api_view(["GET"])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf(request):
    """Pose le cookie CSRF ; le front l'appelle au démarrage."""
    return Response({"ok": True})


class LoginThrottle(AnonRateThrottle):
    """Limite les tentatives de connexion par IP (KINAPP_LOGIN_RATE), compteur partagé
    entre les processus."""

    scope = "login"
    cache = caches["shared"]

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login_view(request):
    enforce_csrf(request)
    username = (request.data.get("username") or "").strip()
    password = request.data.get("password") or ""
    fails_key = "login-fail:" + hashlib.sha256(username.lower().encode()).hexdigest()[:32]
    shared = caches["shared"]
    if shared.get(fails_key, 0) >= settings.KINAPP_LOGIN_MAX_FAILURES:
        return Response(
            {"detail": f"Trop d'essais ratés pour ce compte. Réessaie dans {settings.KINAPP_LOGIN_LOCK_MINUTES} minutes."},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    from .gadz import NOT_REGISTERED, NotRegistered

    try:
        user = authenticate(request, username=username, password=password)
    except NotRegistered:
        shared.delete(fails_key)  # le mot de passe était bon
        return Response({"detail": NOT_REGISTERED, "code": "not_registered"}, status=status.HTTP_403_FORBIDDEN)
    except Exception:
        return Response(
            {"detail": "Impossible de joindre niki pour l'instant. Réessaie dans un moment."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    if user is None:
        if username:
            # Chaque échec relance les 15 minutes : le verrou dure tant que les essais continuent.
            shared.set(fails_key, shared.get(fails_key, 0) + 1, settings.KINAPP_LOGIN_LOCK_MINUTES * 60)
        return Response({"detail": "Identifiant ou mot de passe incorrect."}, status=status.HTTP_400_BAD_REQUEST)
    shared.delete(fails_key)
    login(request, user)
    if request.data.get("poste") is True:  # poste partagé (caisse légère) : pas 46 jours
        request.session.set_expiry(settings.KINAPP_SHARED_SESSION_HOURS * 3600)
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
    """GET : le PG connecté. PATCH : ses propres infos (hide_phone, notif_level, notif_balance, custom_bucque,
    custom_first_name, custom_last_name, kgibs, custom_fams, custom_proms, lise_id), stockées dans Kinapp uniquement : rien n'est écrit dans niki."""
    if request.method == "PATCH":
        from .models import Profile

        profile, _ = Profile.objects.get_or_create(user=request.user)
        changed = []
        if "hide_phone" in request.data:
            profile.hide_phone = bool(request.data["hide_phone"])
            changed.append("hide_phone")
        if "notif_balance" in request.data:
            if not isinstance(request.data["notif_balance"], bool):
                return Response({"notif_balance": "Choix inconnu."}, status=status.HTTP_400_BAD_REQUEST)
            profile.notif_balance = request.data["notif_balance"]
            changed.append("notif_balance")
        if "notif_level" in request.data:
            level = request.data["notif_level"]
            if level not in dict(Profile.NOTIF_CHOICES):
                return Response({"notif_level": "Choix inconnu."}, status=status.HTTP_400_BAD_REQUEST)
            profile.notif_level = level
            changed.append("notif_level")
        old_lise_id = profile.lise_id
        for field in ("custom_bucque", "custom_first_name", "custom_last_name", "kgibs", "custom_fams",
                      "custom_proms", "lise_id"):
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
        if profile.lise_id != old_lise_id:
            from ecole.lise import forget

            forget(old_lise_id)  # l'EDT de l'ancien identifiant ne reste pas en cache
        request.user.refresh_from_db()
    return Response(serialize_me(request.user))


@api_view(["POST", "DELETE"])
def avatar(request):
    """Photo de profil : POST (fichier `photo`) la remplace, DELETE l'enlève. Recadrée en carré
    et recompressée comme les photos des infos ; l'original n'est jamais gardé."""
    from django.core.exceptions import ValidationError
    from django.core.files.base import ContentFile

    from content import images

    from .models import Profile

    profile, _ = Profile.objects.get_or_create(user=request.user)
    data = None
    if request.method == "POST":
        photo = request.FILES.get("photo")
        if photo is None:
            return Response({"detail": "Choisis une photo."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            images.check_size(photo)
            data, _, _ = images.compress(photo, square=AVATAR_PX)
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        finally:
            photo.close()
    old = profile.avatar.name
    if data:
        profile.avatar.save(images.new_basename(), ContentFile(data), save=False)
    else:
        profile.avatar = ""
    profile.save(update_fields=["avatar"])
    if old:
        profile._meta.get_field("avatar").storage.delete(old)
    return Response(serialize_me(request.user))


@api_view(["POST"])
def accept_terms(request):
    """Le PG accepte les règles d'usage (version courante). Stocké dans Kinapp seulement."""
    from django.conf import settings
    from django.utils import timezone

    from .models import Profile

    profile, _ = Profile.objects.get_or_create(user=request.user)
    profile.terms_version = settings.KINAPP_LEGAL["TERMS_VERSION"]
    profile.terms_accepted_at = timezone.now()
    profile.save(update_fields=["terms_version", "terms_accepted_at"])
    return Response(serialize_me(request.user))


@api_view(["POST"])
def delete_me(request):
    """Supprime le profil Kinapp du PG connecté, puis le déconnecte.

    Efface ce que Kinapp garde sur lui : compte local, profil (saisies, « masquer mon
    numéro », règles acceptées, réglage des notifications), lien vers la fiche Kfet, abonnements
    aux notifications push de ses appareils, sessions. Ses publications
    restent sans auteur, ses rechargements restent sans payeur (trace du paiement).
    Rien n'est jamais écrit dans niki ni dans la Kfet : l'annuaire, lu dans niki, le
    montre toujours ; pour ça il faut écrire au bureau.
    """
    if request.data.get("confirm") is not True:
        return Response({"detail": "Confirmation manquante."}, status=status.HTTP_400_BAD_REQUEST)
    user = request.user
    if user.is_superuser:
        return Response({"detail": "Un superutilisateur se supprime depuis l'administration."},
                        status=status.HTTP_400_BAD_REQUEST)
    logout(request)
    delete_kinapp_user(user)
    return Response({"ok": True})


def delete_kinapp_user(user):
    """Efface un compte Kinapp et ses sessions (profil, lien Kfet et abonnements push
    partent en cascade)."""
    import logging

    from django.contrib.sessions.models import Session

    from ecole.lise import forget

    profile = getattr(user, "profile", None)
    if profile:
        forget(profile.lise_id)
    # Pages des boquettes : ce qu'un Zident a écrit sur lui part ; « masqué » reste masqué.
    from content.models import AssociationMember

    on_pages = AssociationMember.objects.filter(username__iexact=user.get_username())
    on_pages.filter(hidden=False).delete()
    on_pages.update(title="")
    from surveys import rules

    rules.forget(user)
    uid = str(user.pk)
    for s in Session.objects.all().iterator():
        if s.get_decoded().get("_auth_user_id") == uid:
            s.delete()
    logging.getLogger(__name__).info("profil Kinapp supprimé (compte n° %s)", uid)
    user.delete()


@api_view(["GET"])
@permission_classes([AllowAny])
def legal(request):
    """Coordonnées pour les pages Confidentialité et Mentions légales (lisibles sans
    connexion). Les vraies valeurs viennent du .env."""
    from django.conf import settings

    data = {k.lower(): v for k, v in settings.KINAPP_LEGAL.items()}
    kfet = getattr(settings, "KFET", {})
    # Ce que les autres PG voient de ta Kfet dépend des réglages : la page le dit tel quel.
    data["kfet_balance_public"] = bool(kfet.get("SEARCH_SHOW_BALANCE"))
    data["kfet_history_public"] = not kfet.get("OTHERS_PAGE_ROLES")
    return Response(data)


@api_view(["GET"])
def annuaire(request):
    """Annuaire complet des PGs (le front filtre). Réservé aux PGs connectés qui ont
    accepté les règles d'usage."""
    from .directory import entries
    from .models import Profile

    if not terms_accepted(Profile.objects.filter(user=request.user).first()):
        return Response({"detail": "Accepte d'abord les règles d'usage."}, status=status.HTTP_403_FORBIDDEN)

    try:
        return Response(entries())
    except Exception:
        return Response(
            {"detail": "Annuaire indisponible pour l'instant (niki injoignable)."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
