from django.core.cache import cache
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import push
from .models import PushSubscription

MAX_DEVICES = 10  # au-delà, les plus anciens abonnements du PG sont oubliés


@api_view(["GET"])
def config(request):
    """Clé publique VAPID (le navigateur en a besoin pour s'abonner) et état du service."""
    return Response({
        "enabled": push.enabled(),
        "public_key": push.conf()["VAPID_PUBLIC_KEY"] if push.enabled() else "",
        "devices": PushSubscription.objects.filter(user=request.user).count(),
    })


@api_view(["POST"])
def subscribe(request):
    """Enregistre (ou rafraîchit) l'abonnement de cet appareil pour le PG connecté.
    Corps : l'objet PushSubscription du navigateur, {endpoint, keys: {p256dh, auth}}."""
    if not push.enabled():
        return Response({"detail": "Notifications pas encore branchées."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    endpoint = str(request.data.get("endpoint") or "")
    keys = request.data.get("keys") or {}
    p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
    if len(endpoint) > 1000 or not push.allowed_endpoint(endpoint):
        return Response({"endpoint": "Service de notification non reconnu."}, status=status.HTTP_400_BAD_REQUEST)
    if not (0 < len(p256dh) <= 200 and 0 < len(auth) <= 100):
        return Response({"keys": "Clés manquantes."}, status=status.HTTP_400_BAD_REQUEST)
    # Un appareil passé d'un compte à l'autre : l'abonnement suit le compte connecté.
    sub, created = PushSubscription.objects.update_or_create(
        endpoint=endpoint, defaults={"user": request.user, "p256dh": p256dh, "auth": auth}
    )
    old = PushSubscription.objects.filter(user=request.user).order_by("-last_seen_at").values_list("pk", flat=True)[MAX_DEVICES:]
    PushSubscription.objects.filter(pk__in=list(old)).delete()
    return Response({"ok": True}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


@api_view(["POST"])
def unsubscribe(request):
    """Oublie l'abonnement de cet appareil ({endpoint}), ou tous ceux du PG ({all: true})."""
    qs = PushSubscription.objects.filter(user=request.user)
    if request.data.get("all") is not True:
        qs = qs.filter(endpoint=str(request.data.get("endpoint") or ""))
    deleted, _ = qs.delete()
    return Response({"ok": True, "deleted": deleted})


@api_view(["POST"])
def test(request):
    """Envoie une notification d'essai aux appareils du PG connecté (une par minute)."""
    if not push.enabled():
        return Response({"detail": "Notifications pas encore branchées."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    if not cache.add(f"push-test:{request.user.pk}", 1, 60):
        return Response({"detail": "Un essai par minute."}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    subs = PushSubscription.objects.filter(user=request.user)
    counts = push.send(subs, {
        "title": "Kinapp", "body": "Les notifications marchent sur cet appareil.", "url": "/profil",
        "tag": "test", "important": False,
    })
    return Response(counts)
