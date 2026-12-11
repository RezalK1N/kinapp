from rest_framework.permissions import SAFE_METHODS, BasePermission

from accounts import roles as R


class PublisherOrReadOnly(BasePermission):
    """Tout le monde lit ; comm, ZiKfet, ZiO et admins publient des événements ; on ne modifie que ses propres
    publications, sauf les admins qui modifient tout."""

    message = "Seuls la comm, la ZiKfet, le ZiO, les Zidents (pour leur boquette) et les admins peuvent publier."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return can_post_any_event(request.user)

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return R.is_admin(request.user) or obj.author_id == request.user.id


def can_post_any_event(user) -> bool:
    """Publier un événement pour tout le monde (PUBLISHER_ROLES) ou pour au moins une
    audience (un Zt pour sa boquette)."""
    from .audiences import allowed_audiences

    return R.can_publish(user) or bool(allowed_audiences(user))


def can_post_any_info(user) -> bool:
    """Publier une info pour tout le monde (rôles KINAPP_INFO_PUBLISHER_ROLES) ou pour au
    moins une audience (prom's, boquette : voir content.audiences)."""
    from .audiences import allowed_audiences

    return R.can_post_info(user) or bool(allowed_audiences(user))


class InfoPublisherOrReadOnly(PublisherOrReadOnly):
    """Pareil pour les informations : rôles KINAPP_INFO_PUBLISHER_ROLES (pour tout le monde)
    ou droit de publier pour une audience."""

    message = "Ton rôle ne permet pas de publier d'information."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return can_post_any_info(request.user)
