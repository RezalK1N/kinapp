from django.db.models.signals import pre_delete
from django.dispatch import receiver

from .models import DriveSession


@receiver(pre_delete, sender=DriveSession)
def close_nas_session(sender, instance, **kwargs):
    """Déconnexion du Drive, expiration ou profil supprimé : on ferme aussi la session NAS."""
    from . import nas, secret

    sid = secret.decrypt(instance.sid_encrypted)
    if not sid or not nas.configured():
        return
    client = nas.Nas(sid)
    try:
        client.logout()
    except Exception:
        pass
    finally:
        client.close()
