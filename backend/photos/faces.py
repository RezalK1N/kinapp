"""« Mes photos » (reconnaissance des visages, docs/mes-photos.md) : qui y a droit, les photos de
référence que chacun donne, et les photos où il est retrouvé. La recherche est dans `search.py`.

- Administration → « Reconnaissance faciale », réservé aux admins (vérifiés en direct dans le
  LDAP). Personne n'est autorisé par défaut, admins compris : il faut être dans la liste.
  Toute la fonction passe par `allowed(user)`. Les albums où l'on cherche sont cochés au même endroit.
- Photos → « Mes photos » : le PG autorisé donne son accord et 2 à 4 photos de lui. Un admin,
  jamais lui-même, vérifie que c'est bien lui ; puis l'empreinte est calculée et les photos effacées.
- Tout retirer, perdre l'accès ou supprimer son profil efface photos, empreinte et résultats tout de suite.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as BadImage
from django.db import transaction
from django.db.models import F, Max, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from . import engine, search, selfies
from .models import FaceAccess, FaceSelfie

MIN_PHOTOS, MAX_PHOTOS = 2, 4
KEEP_DAYS = 90  # photos de référence jamais validées : effacées
CONSENT_DAYS = 365  # ensuite l'accord est à redonner, tout est effacé
CONSENT_VERSION = "2027-01"  # à changer avec le texte d'accord de PhotosMe.tsx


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


@api_view(["GET", "POST"])
def albums(request):
    """GET : où en est la recherche, et dans quels albums. POST {"albums": [ids], "on": bool} : en cocher ou décocher."""
    from content import log

    _need_admin(request)
    if request.method == "POST":
        ids, on = request.data.get("albums"), request.data.get("on")
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) or not isinstance(on, bool):
            raise ValidationError({"detail": "Quels albums ?"})
        done = search.set_albums(ids, on)
        if done:
            names = ", ".join(a.title for a in done[:5]) + (f" et {len(done) - 5} autres" if len(done) > 5 else "")
            log.add(request.user, f"a {'ajouté à' if on else 'retiré de'} la recherche des visages : {names}"[:500])
    left = search.to_read().count()
    return Response({"configured": engine.configured(), "alive": search.alive(), "left": left,
                     "eta": search.eta() if left else None, "people": search.active().count(),
                     "albums": search.albums_state()})


# --- Côté PG -------------------------------------------------------------------------


def _mine(request) -> FaceAccess:
    from .views import _forbidden

    access = FaceAccess.objects.select_related("user__profile").filter(user=request.user).first()
    if access is None or _forbidden(request):
        raise PermissionDenied("Cet onglet est réservé aux PG choisis par un admin.")
    return access


def _outdated(access) -> bool:
    """Validé, mais sur un ancien texte d'accord : rien ne démarre sans le nouveau."""
    return access.status == FaceAccess.ACCEPTED and access.consent_version != CONSENT_VERSION


def _mine_json(access) -> dict:
    d = {"status": access.status, "min": MIN_PHOTOS, "max": MAX_PHOTOS, "keep_days": CONSENT_DAYS,
         "outdated": _outdated(access), "search": None,
         "photos": [{"id": x.pk, "url": f"/api/photos/moi/{x.pk}"} for x in access.selfies.all()]}
    if access.status == FaceAccess.ACCEPTED and not d["outdated"]:
        total = search.photos().count()
        left = search.remaining(access) if access.ready_at else total
        d["search"] = {"total": total, "left": left, "alive": search.alive(), "eta": search.eta(left) if left else None}
    return d


def withdraw(access):
    """Retire l'accord : photos, empreinte, résultats et état effacés. Le droit donné par l'admin reste."""
    with transaction.atomic():
        now = FaceAccess.objects.select_for_update().filter(pk=access.pk).first()
        if now is None:
            return
        now.selfies.all().delete()
        now.matches.all().delete()
        selfies.erase(now.face_file)
        now.status = now.consent_version = now.reviewed_by = now.face_file = ""
        now.consent_at = now.ready_at = now.notified_at = None
        now.save()
    access.refresh_from_db()


def _check_faces(photos):
    """Un visage et un seul sur chaque photo. Service arrêté : on ne bloque pas, l'admin regardera."""
    if not engine.configured():
        return
    for n, data in enumerate(photos, 1):
        try:
            faces = engine.reference(data, timeout=20)["faces"]
        except engine.EngineDown:
            return
        except engine.BadPhoto:
            faces = 0
        if faces != 1:
            what = "plusieurs visages" if faces else "aucun visage trouvé"
            raise ValidationError({"detail": f"Photo {n} : {what}. Choisis-en une où tu es seul, de face et bien éclairé."})


@api_view(["GET", "POST", "DELETE"])
def mine(request):
    """GET : où j'en suis. POST (multipart) images + consent=true : ajouter (sans images : redonner son accord
    au nouveau texte). DELETE : tout retirer."""
    from content import images
    from notifs import push

    access = _mine(request)
    if request.method == "DELETE":
        withdraw(access)
    elif request.method == "POST":
        if str(request.data.get("consent", "")).lower() != "true":
            raise ValidationError({"detail": "Il faut ton accord pour utiliser ces photos."})
        files = request.FILES.getlist("images")
        if access.face_file:
            raise ValidationError({"detail": "Pour changer de photos, efface d'abord tout, puis recommence."})
        if not files and not _outdated(access):
            raise ValidationError({"detail": "Choisis au moins une photo."})
        if access.selfies.count() + len(files) > MAX_PHOTOS:
            raise ValidationError({"detail": f"{MAX_PHOTOS} photos au plus."})
        try:
            for f in files:
                images.check_size(f)
            data = [images.compress(f)[0] for f in files]
        except BadImage as e:
            raise ValidationError({"detail": e.messages[0]})
        _check_faces(data)
        with transaction.atomic():
            access = FaceAccess.objects.select_for_update().get(pk=access.pk)
            if access.face_file or access.selfies.count() + len(data) > MAX_PHOTOS:
                raise ValidationError({"detail": f"{MAX_PHOTOS} photos au plus."})
            for d in data:
                FaceSelfie.objects.create(access=access, file=selfies.write(d))
            if data:  # une photo de plus = à revérifier : sinon on pourrait glisser le visage d'un autre
                access.status, access.reviewed_by = FaceAccess.PENDING, ""
            access.consent_at, access.consent_version = timezone.now(), CONSENT_VERSION
            access.save()
            if data and access.selfies.count() >= MIN_PHOTOS:
                push.schedule_faces_to_review(request.user)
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


@api_view(["GET"])
def found(request):
    """Les photos où je suis, parmi celles que j'ai le droit de voir, les plus récentes d'abord."""
    from .views import _photo

    rows = search.results(_mine(request)).select_related("photo__album").order_by(
        F("photo__album__date").desc(nulls_last=True), "-photo__album_id", "photo__taken_at", "photo__name")
    try:
        offset = max(0, int(request.GET.get("offset", 0)))
    except ValueError:
        offset = 0
    size, total = settings.PHOTOS["PAGE_SIZE"], rows.count()
    return Response({"total": total, "next": offset + size if offset + size < total else None,
                     "photos": [{**_photo(m.photo), "album": {"id": m.photo.album_id, "title": m.photo.album.title}}
                                for m in rows[offset:offset + size]]})


@api_view(["POST", "DELETE"])
def not_me(request, pk):
    """POST : ce n'est pas moi, ne plus la proposer. DELETE : annuler."""
    access = _mine(request)
    with transaction.atomic():
        access = FaceAccess.objects.select_for_update().get(pk=access.pk)
        match = get_object_or_404(access.matches, photo_id=pk, score__gte=search.SHOWN)
        match.rejected = request.method == "POST"
        match.save(update_fields=["rejected"])
        if match.rejected:
            search.drop_seed(access, pk)
    return Response(status=204)


def purge() -> int:
    now = timezone.now()
    old = FaceAccess.objects.annotate(last=Max("selfies__created_at")).filter(
        Q(last__lt=now - timedelta(days=KEEP_DAYS)) | Q(consent_at__lt=now - timedelta(days=CONSENT_DAYS)))
    old = list(old)
    for access in old:
        withdraw(access)
    return len(old)
