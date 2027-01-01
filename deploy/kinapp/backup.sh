#!/usr/bin/env bash
# Sauvegarde de Kinapp : base Postgres (pg_dump, format custom) + images des actus.
# À lancer sur la VM depuis n'importe où, ex. par cron chaque nuit :
#   15 4 * * *  /opt/kinapp/deploy/kinapp/backup.sh >> /var/log/kinapp-backup.log 2>&1
# Réglages (dans le .env ou l'environnement) : BACKUP_DIR, BACKUP_KEEP_DAYS.
# Seule la base de Kinapp est sauvegardée : niki, la Kfet et le LDAP ont leurs propres
# sauvegardes. Penser à copier BACKUP_DIR hors de la VM (sauvegarde Proxmox, NAS…).
set -euo pipefail

cd "$(dirname "$0")/../.."
env_get() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '"'; }
BACKUP_DIR="${BACKUP_DIR:-$(env_get BACKUP_DIR)}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/kinapp}"
KEEP="${BACKUP_KEEP_DAYS:-$(env_get BACKUP_KEEP_DAYS)}"
KEEP="${KEEP:-14}"

umask 077
mkdir -p "$BACKUP_DIR"
stamp="$(date +%Y-%m-%d_%H%M)"
db="$BACKUP_DIR/kinapp-db-$stamp.dump"
media="$BACKUP_DIR/kinapp-media-$stamp.tar.gz"

# « Mes photos » : qui a été reconnu sur quelle photo n'est pas copié, pour qu'un retrait d'accord efface tout.
docker compose exec -T db pg_dump -U kinapp -d kinapp --format=custom --no-owner \
    --exclude-table-data=photos_facematch > "$db.part"
mv "$db.part" "$db"
docker compose exec -T api tar czf - -C /data media > "$media.part"
mv "$media.part" "$media"

# Contrôle rapide : le dump doit être lisible par pg_restore.
docker compose exec -T db pg_restore --list < "$db" > /dev/null

find "$BACKUP_DIR" -maxdepth 1 -name 'kinapp-*' -mtime +"$KEEP" -delete
echo "$(date '+%F %T') sauvegarde OK : $(basename "$db") ($(du -h "$db" | cut -f1)), $(basename "$media")"
