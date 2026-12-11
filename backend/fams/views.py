from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response


@api_view(["GET"])
def arbre(request):
    """Arbre de la fam's du PG connecté (et d'elle seule : aucun paramètre)."""
    from accounts.models import Profile
    from accounts.views import terms_accepted

    from .service import tree_for

    if not terms_accepted(Profile.objects.filter(user=request.user).first()):
        return Response({"detail": "Accepte d'abord les règles d'usage."}, status=status.HTTP_403_FORBIDDEN)
    return Response(tree_for(request.user))
