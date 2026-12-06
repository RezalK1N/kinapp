#!/bin/sh
# Point d'entrée de l'image API. Commandes :
#   serve    gunicorn (par défaut). Les migrations ne se lancent PAS ici, sauf
#            KINAPP_MIGRATE_ON_START=1 (déploiement sans le service « migrate »).
#   migrate  attend Postgres, applique les migrations, puis s'arrête (service one-shot).
#   jobs     tâches périodiques (stats Kfet, purge des profils inactifs), en boucle.
#   autre    exécuté tel quel (ex. « python manage.py createsuperuser »).
set -eu

wait_db() {
    python - <<'PY'
import os, sys, time
import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kinapp.settings")
django.setup()
from django.db import connection
for i in range(60):
    try:
        connection.ensure_connection()
        sys.exit(0)
    except Exception as e:
        print(f"Postgres pas encore prêt ({e.__class__.__name__}), nouvel essai…", flush=True)
        time.sleep(2)
sys.exit("Postgres injoignable après 2 minutes.")
PY
}

case "${1:-serve}" in
    serve)
        wait_db
        if [ "${KINAPP_MIGRATE_ON_START:-0}" = "1" ]; then
            python manage.py migrate --noinput
            python manage.py createcachetable
        fi
        exec gunicorn -c docker/gunicorn.conf.py kinapp.wsgi
        ;;
    migrate)
        wait_db
        python manage.py migrate --noinput
        python manage.py createcachetable  # compteurs partagés (limites), sans effet si la table existe
        echo "Migrations à jour."
        ;;
    jobs)
        wait_db
        exec python docker/jobs.py
        ;;
    *)
        exec "$@"
        ;;
esac
