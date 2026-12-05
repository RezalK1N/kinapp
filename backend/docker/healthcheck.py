"""HEALTHCHECK de l'image : GET /api/health en local, avec un Host autorisé."""
import os
import sys
import urllib.request

hosts = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost").split(",") if h.strip()]
host = next((h.lstrip(".") for h in hosts if h != "*"), "localhost")
req = urllib.request.Request("http://127.0.0.1:7746/api/health", headers={"Host": host, "X-Forwarded-Proto": "https"})
try:
    with urllib.request.urlopen(req, timeout=4) as r:
        sys.exit(0 if r.status == 200 else 1)
except Exception as e:
    print(e)
    sys.exit(1)
