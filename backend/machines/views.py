from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import status


@api_view(["GET"])
def machines(request):
    """État des machines à laver. Toujours 200 : en cas de panne, `available = false`."""
    return Response(status.get_status())
