from django.db import connection
from django.http import JsonResponse


def health(request):
    """Sonde du conteneur (healthcheck) et du reverse proxy : l'appli répond et sa base
    Postgres aussi. Ne lit ni niki, ni la Kfet, ni le LDAP (une panne là-bas ne doit pas
    faire redémarrer Kinapp)."""
    try:
        connection.ensure_connection()
    except Exception:
        return JsonResponse({"ok": False, "db": False}, status=503)
    return JsonResponse({"ok": True})
