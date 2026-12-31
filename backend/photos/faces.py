"""« Mes photos » (reconnaissance des visages, docs/mes-photos.md) : qui y a droit, et les photos
de référence que chacun donne. La recherche elle-même n'est pas dans Kinapp (essai : `visages/`).

- Administration → « Reconnaissance faciale », réservé aux admins (vérifiés en direct dans le
  LDAP). Personne n'est autorisé par défaut, admins compris : il faut être dans la liste.
  Toute la fonction passe par `allowed(user)`.
- Photos → « Mes photos » : le PG autorisé donne son accord et 2 à 4 photos de lui. Un admin,
  jamais lui-même, vérifie que c'est bien lui ; ensuite plus personne ne voit ces photos.
- Tout retirer, perdre l'accès ou supprimer son profil efface les fichiers tout de suite.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as BadImage
from django.db import transaction
from django.db.models import Max
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from . import selfies
from .models import FaceAccess, FaceSelfie

MIN_PHOTOS, MAX_PHOTOS = 2, 4
KEEP_DAYS = 90  # sans nouvelle photo, tout est effacé (tant que la fonction est à l'essai)
CONSENT_VERSION = "2026-12-essai"  # à changer avec le texte d'accord de PhotosMe.tsx


def allowed(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and FaceAccess.objects.filter(user=user).exists())


def _need_admin(request):
    from content.rights import rights_for

    if not rights_for(request.user).admin:
        raise PermissionDenied("Réservé aux admins.")


def _json(access, viewer) -> dict:
    from accounts.roles import display_name

    u, p = access.user, getattr(access.user, "profile", None)
    name, full = display_name(u), f"{u.first_name} {u.last_name}".strip()
    bits = [full if full != name else "", f"{p.effective_fams} {p.effective_proms}".strip() if p else ""]
    return {"username": u.username, "name": name, "sub": " · ".join(b for b in bits if b),
            "by": access.added_by, "at": access.added_at, "status": access.status,
            "photos": [f"/api/administration/reconnaissance/{u.username}/{x.pk}" for x in access.selfies.all()]
            if _can_review(access, viewer) else [], "own": u.pk == viewer.pk}


def _can_review(access, viewer) -> bool:
    """À valider, assez de photos, et pas les siennes."""
    return (access.status == FaceAccess.PENDING and access.user_id != viewer.pk
            and len(access.selfies.all()) >= MIN_PHOTOS)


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
    rows = FaceAccess.objects.select_related("user__profile").prefetch_related("selfies")
    return Response([_json(a, request.user) for a in rows])


@api_view(["DELETE"])
def access_detail(request, username):
    from accounts.roles import display_name
    from content import log

    _need_admin(request)
    access = get_object_or_404(FaceAccess.objects.select_related("user"), user__username__iexact=username)
    access.delete()
    log.add(request.user, f"a retiré à {display_name(access.user)} l'accès à la reconnaissance faciale")
    return Response(status=204)


def _to_review(request, username) -> FaceAccess:
    _need_admin(request)
    access = get_object_or_404(FaceAccess.objects.select_related("user"), user__username__iexact=username)
    if not _can_review(access, request.user):
        raise Http404
    return access


def _image(selfie):
    data = selfies.read(selfie)
    if data is None:
        raise Http404
    return HttpResponse(data, content_type="image/webp",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@api_view(["GET"])
def review_image(request, username, pk):
    return _image(get_object_or_404(_to_review(request, username).selfies, pk=pk))


@api_view(["POST"])
@transaction.atomic
def review(request, username):
    """{"decision": "accept"|"refuse"} : c'est bien ce PG sur les photos ? Refusé = photos effacées."""
    from accounts.roles import display_name
    from content import log

    access = _to_review(request, username)
    decision = request.data.get("decision")
    if decision not in ("accept", "refuse"):
        raise ValidationError({"detail": "Accepter ou refuser ?"})
    ok = decision == "accept"
    access.status = FaceAccess.ACCEPTED if ok else FaceAccess.REFUSED
    access.reviewed_by = display_name(request.user)[:177]
    access.save()
    if not ok:
        access.selfies.all().delete()
    log.add(request.user, f"a {'validé' if ok else 'refusé'} les photos de référence de {display_name(access.user)}")
    return Response(status=204)


# --- Côté PG -------------------------------------------------------------------------


def _mine(request) -> FaceAccess:
    from .views import _forbidden

    access = FaceAccess.objects.filter(user=request.user).first()
    if access is None or _forbidden(request):
        raise PermissionDenied("Cet onglet est réservé aux PG choisis pour l'essai.")
    return access


def _mine_json(access) -> dict:
    return {"status": access.status, "min": MIN_PHOTOS, "max": MAX_PHOTOS, "keep_days": KEEP_DAYS,
            "photos": [{"id": x.pk, "url": f"/api/photos/moi/{x.pk}"} for x in access.selfies.all()]}


def withdraw(access):
    """Retire l'accord : photos et état effacés. Le droit d'accès donné par l'admin reste."""
    access.selfies.all().delete()
    access.status = access.consent_version = access.reviewed_by = ""
    access.consent_at = None
    access.save()


@api_view(["GET", "POST", "DELETE"])
def mine(request):
    """GET : où j'en suis. POST (multipart) images + consent=true : ajouter. DELETE : tout retirer."""
    from content import images

    access = _mine(request)
    if request.method == "DELETE":
        withdraw(access)
    elif request.method == "POST":
        if str(request.data.get("consent", "")).lower() != "true":
            raise ValidationError({"detail": "Il faut ton accord pour utiliser ces photos."})
        files = request.FILES.getlist("images")
        if not files:
            raise ValidationError({"detail": "Choisis au moins une photo."})
        if access.selfies.count() + len(files) > MAX_PHOTOS:
            raise ValidationError({"detail": f"{MAX_PHOTOS} photos au plus."})
        try:
            for f in files:
                images.check_size(f)
            data = [images.compress(f)[0] for f in files]
        except BadImage as e:
            raise ValidationError({"detail": e.messages[0]})
        with transaction.atomic():
            access = FaceAccess.objects.select_for_update().get(pk=access.pk)
            if access.selfies.count() + len(data) > MAX_PHOTOS:
                raise ValidationError({"detail": f"{MAX_PHOTOS} photos au plus."})
            for d in data:
                FaceSelfie.objects.create(access=access, file=selfies.write(d))
            # Une photo de plus = à revérifier : sinon on pourrait glisser le visage d'un autre.
            access.status, access.reviewed_by = FaceAccess.PENDING, ""
            access.consent_at, access.consent_version = timezone.now(), CONSENT_VERSION
            access.save()
    return Response(_mine_json(access))


@api_view(["GET", "DELETE"])
def mine_photo(request, pk):
    access = _mine(request)
    selfie = get_object_or_404(access.selfies, pk=pk)
    if request.method == "GET":
        return _image(selfie)
    selfie.delete()
    if not access.selfies.exists():
        withdraw(access)
    return Response(_mine_json(access))


def purge() -> int:
    limit = timezone.now() - timedelta(days=KEEP_DAYS)
    old = list(FaceAccess.objects.annotate(last=Max("selfies__created_at")).filter(last__lt=limit))
    for access in old:
        withdraw(access)
    return len(old)
