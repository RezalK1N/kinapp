#!/usr/bin/env bash
# Restauration de Kinapp à partir d'une sauvegarde de backup.sh.
#   deploy/kinapp/restore.sh /var/backups/kinapp/kinapp-db-AAAA-MM-JJ_HHMM.dump [kinapp-media-….tar.gz]
# Remplace TOUTE la base Kinapp (et les images des actus si l'archive est donnée).
# Ne touche ni à niki, ni à la Kfet, ni au LDAP.
set -euo pipefail

db="${1:?usage : restore.sh <kinapp-db-….dump> [kinapp-media-….tar.gz]}"
media="${2:-}"
db="$(realpath "$db")"
[ -n "$media" ] && media="$(realpath "$media")"
cd "$(dirname "$0")/../.."

[ -f "$db" ] || { echo "Fichier introuvable : $db" >&2; exit 1; }
echo "La base Kinapp actuelle va être remplacée par : $(basename "$db")"
[ -n "$media" ] && echo "Les images des actus vont être remplacées par : $(basename "$media")"
read -r -p "Taper « restaurer » pour continuer : " ok
[ "$ok" = "restaurer" ] || { echo "Annulé."; exit 1; }

# Filet de sécurité : sauvegarde de l'état actuel avant d'écraser.
"$(dirname "$0")/backup.sh" || echo "Attention : la sauvegarde de sécurité a échoué." >&2

docker compose stop web jobs api
docker compose --profile visages stop visages-recherche 2>/dev/null || true
docker compose up -d db
until docker compose exec -T db pg_isready -U kinapp -d kinapp > /dev/null; do sleep 1; done

docker compose exec -T db psql -U kinapp -d postgres -v ON_ERROR_STOP=1 \
    -c "DROP DATABASE IF EXISTS kinapp WITH (FORCE);" -c "CREATE DATABASE kinapp OWNER kinapp;"
docker compose exec -T db pg_restore -U kinapp -d kinapp --no-owner --exit-on-error < "$db"
# Les résultats de « Mes photos » ne sont pas sauvegardés (backup.sh) : toutes les photos sont à relire.
docker compose exec -T db psql -U kinapp -d kinapp -c "UPDATE photos_photo SET faces_at = NULL, face_count = 0;" \
    2>/dev/null || true  # sauvegarde d'avant cette fonction : colonnes absentes

if [ -n "$media" ]; then
    docker compose run --rm --no-deps -T --entrypoint sh api \
        -c 'find /data/media -mindepth 1 -delete && tar xzf - -C /data' < "$media"
fi

# Les migrations rattrapent une sauvegarde plus ancienne que le code, puis tout redémarre.
docker compose up -d
echo "Restauration terminée. Vérifier : docker compose ps, puis https://<nom>/api/health"
