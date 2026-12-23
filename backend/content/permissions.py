from rest_framework.permissions import SAFE_METHODS, BasePermission

from accounts import roles as R


class PublisherOrReadOnly(BasePermission):
    """Tout le monde lit ; publient (ou proposent) ceux qu'un rôle de publication autorise sur
    au moins un canal (content.rights). On modifie ses propres publications ; les admins et les
    valideurs d'un canal (Com int) modifient ou retirent aussi celles des autres sur ce canal."""

    message = "Ton rôle ne permet pas de publier."
    kind = "event"

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        if getattr(view, "action", None) == "review":
            return request.user.is_authenticated
        return can_post(request.user, self.kind)

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        if getattr(view, "action", None) == "review":
            from .rights import can_review

            return can_review(request.user, obj)
        return can_edit(request.user, obj)


class EventPermission(PublisherOrReadOnly):
    """Les événements : tout PG connecté peut en créer pour lui seul (agenda perso). Le
    sérialiseur refuse les autres canaux à qui n'en a pas le droit (`only_author`)."""

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS or getattr(view, "action", None) != "review":
            return request.user.is_authenticated
        return super().has_permission(request, view)

    def has_object_permission(self, request, view, obj):
        if request.method not in SAFE_METHODS and getattr(view, "action", None) != "review":
            # Sans droit de publier, on ne touche qu'à ses propres événements perso.
            if not (can_post(request.user, self.kind) or (obj.only_author and obj.author_id == request.user.id)):
                return False
        return super().has_object_permission(request, view, obj)


def can_edit(user, obj) -> bool:
    from .rights import can_moderate

    return R.is_admin(user) or obj.author_id == user.id or can_moderate(user, obj)


def can_post(user, kind=None) -> bool:
    """Publier ou proposer une info (« news ») ou un événement (« event ») sur au moins un canal."""
    from .rights import rights_for

    return rights_for(user).can_post(kind)


class InfoPublisherOrReadOnly(PublisherOrReadOnly):
    message = "Ton rôle ne permet pas de publier d'information."
    kind = "news"
