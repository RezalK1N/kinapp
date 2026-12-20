from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response


def _gate(request):
    from accounts.models import Profile
    from accounts.views import terms_accepted

    if not terms_accepted(Profile.objects.filter(user=request.user).first()):
        return Response({"detail": "Accepte d'abord les règles d'usage."}, status=status.HTTP_403_FORBIDDEN)
    return None


@api_view(["GET"])
def arbre(request):
    """Arbre de la fam's du PG connecté (et d'elle seule : aucun paramètre)."""
    from .service import tree_for

    return _gate(request) or Response(tree_for(request.user))


@api_view(["POST"])
def membres(request):
    """Ajoute un archi (ou un PG oublié) : sa fiche doit se rattacher à l'arbre du PG connecté."""
    from . import service

    if (denied := _gate(request)) is not None:
        return denied
    try:
        m = service.add_member(request.user, request.data)
    except service.EditError as e:
        return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response({"id": m.id, "tree": service.tree_for(request.user)}, status=status.HTTP_201_CREATED)


@api_view(["PATCH", "DELETE"])
def membre(request, pk: int):
    """Corrige ou retire une fiche de SON arbre seulement (404 sinon)."""
    from . import service
    from .models import FamsMember

    if (denied := _gate(request)) is not None:
        return denied
    try:
        if request.method == "DELETE":
            service.delete_member(request.user, pk)
        else:
            service.update_member(request.user, pk, request.data)
    except (PermissionError, FamsMember.DoesNotExist):
        return Response({"detail": "Introuvable."}, status=status.HTTP_404_NOT_FOUND)
    except service.EditError as e:
        return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(service.tree_for(request.user))
