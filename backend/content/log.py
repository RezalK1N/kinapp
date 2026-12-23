"""Journal de l'administration (`ActionLog`) : qui a changé quoi, et quand."""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import ActionLog, Audience


def add(actor, text: str):
    from accounts.roles import display_name

    ActionLog.objects.create(actor=actor, actor_name=display_name(actor)[:177], text=text)


def describe(obj) -> str:
    """« l'info « Titre » (Prom's 225) ». Le titre d'une publication réservée à des associations
    n'est pas écrit : les admins lisent le journal, pas les infos du Cercle."""
    word = "l'événement" if obj._meta.model_name == "event" else "l'info"
    audiences = list(obj.audiences.all())
    where = ", ".join(a.label for a in audiences) or "tout le monde"
    if any(a.kind == Audience.Kind.GROUP for a in audiences):
        return f"{word} de {author(obj)} pour {where}"
    return f"{word} « {obj.title} » de {author(obj)} pour {where}"


def author(obj) -> str:
    from accounts.roles import display_name

    return display_name(obj.author) if obj.author else "quelqu'un"


def purge() -> int:
    limit = timezone.now() - timedelta(days=settings.KINAPP_LOG_DAYS)
    return ActionLog.objects.filter(at__lt=limit).delete()[0]
