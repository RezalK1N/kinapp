from rest_framework.decorators import api_view
from rest_framework.response import Response

from accounts import roles as R

from .models import Service


@api_view(["GET"])
def services(request):
    """Services visibles par l'utilisateur, selon ses rôles LDAP."""
    user_roles = R.user_roles(request.user)
    data = []
    for s in Service.objects.filter(active=True):
        restricted = bool(s.roles)
        if restricted and not (s.roles & user_roles):
            continue
        data.append(
            {
                "id": s.id,
                "name": s.name,
                "subtitle": s.subtitle,
                "url": s.url,
                "icon": s.icon,
                "restricted": restricted,
                "shortcut": s.shortcut,
                "coming_soon": s.coming_soon or not s.url,
            }
        )
    return Response(data)
