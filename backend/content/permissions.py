from rest_framework.permissions import SAFE_METHODS, BasePermission

from accounts import roles as R


class PublisherOrReadOnly(BasePermission):
    """Tout le monde lit ; comm + admins publient ; on ne modifie que ses propres
    publications, sauf les admins qui modifient tout."""

    message = "Seuls la comm et les admins peuvent publier."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return R.can_publish(request.user)

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        return R.is_admin(request.user) or obj.author_id == request.user.id
