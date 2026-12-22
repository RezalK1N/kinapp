from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

from .models import LiseDevice


@receiver(user_logged_out)
def forget_device(sender, request, user, **kwargs):
    """Déconnexion de Kinapp : l'accès à Lise de cet appareil part avec."""
    from .coffre import COOKIE

    selector = request.COOKIES.get(COOKIE, "").partition(".")[0] if request else ""
    if selector and user:
        LiseDevice.objects.filter(selector=selector, user=user).delete()
