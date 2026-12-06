# Onglet Photos (NAS Synology)

Kinapp affiche aux PG connectés les albums photo rangés dans des dossiers d'un NAS
Synology (dossiers d'équipe Synology Drive). Le téléphone ne parle qu'à Kinapp ; seul le
serveur Kinapp lit le NAS, par le réseau interne, avec un compte en **lecture seule**.
Kinapp ne crée, ne déplace et n'efface rien sur le NAS.

## Fonctionnement

- API utilisée : **File Station** (documentée par Synology, « File Station API Guide ») :
  `SYNO.API.Auth` (session), `SYNO.FileStation.List`, `SYNO.FileStation.Download`.
  Synology Photos n'est pas nécessaire.
- `manage.py photos_index` (chaque heure dans le service `jobs`, ou dans la minute après le
  bouton **« Actualiser maintenant »** de l'admin *Albums*, qui dépose le fichier
  `.actualiser` dans le cache ; la dernière passe est datée par `.derniere-passe`) :
  1. chaque sous-dossier des racines `NAS_PHOTOS_ROOTS` devient un **album caché** ;
  2. pour les albums **publiés** seulement : liste des photos (sous-dossiers compris,
     `jpg`, `jpeg`, `png` par défaut ; `#recycle`, `@eaDir` et les noms en `.`/`@` ignorés) ;
  3. chaque nouvelle photo est téléchargée une fois et réduite en deux WebP (400 px pour la
     grille, 1600 px pour la vue en grand), **sans EXIF** (ni GPS, ni appareil). L'original
     n'est jamais gardé. Au plus `PHOTOS_MAX_PER_RUN` (1500) photos par passe.
- API (connexion + règles d'usage acceptées) : `GET /api/photos/albums`,
  `GET /api/photos/albums/<id>?offset=` (pages de 60), `GET /api/photos/<id>/thumb|large`,
  `GET /api/photos/<id>/original` (relayé du NAS), `POST /api/photos/<id>/retrait`.
- Limites par PG et par jour, contre l'aspiration avec un compte volé :
  `PHOTOS_THUMBS_PER_DAY` (8000), `PHOTOS_LARGE_PER_DAY` (1500), `PHOTOS_ORIGINALS_PER_DAY`
  (50). Au-delà : 429 jusqu'au lendemain et une ligne dans l'admin *Alertes de limite*. Les
  admins n'ont pas de limite. Compteurs dans le cache partagé (table `kinapp_cache`, créée par
  `createcachetable` dans le service migrate), donc valables pour tous les processus.
- En prod, Django contrôle la session puis répond `X-Accel-Redirect` : Caddy envoie le
  fichier du cache (`frontend/Caddyfile`). Le cache n'est jamais servi sans ce contrôle.
- Retrait : « Demander le retrait » masque la photo tout de suite. Admin Django →
  *Demandes de retrait* : « Confirmer » (reste masquée) ou « Refuser » (remise). Le
  fichier reste sur le NAS : l'effacer là-bas est une action à part, du bureau.

## Mise en place

1. **Compte NAS** (DSM → Panneau de configuration → Utilisateur et groupe → Créer) :
   groupe `users` seulement ; dossier photos en **Lecture seule**, tous les autres en
   **Pas d'accès** ; application **File Station** seulement ; pas de double
   authentification imposée ; l'utilisateur ne peut pas changer son mot de passe.
2. **Disque du cache** (conseillé) : 2e disque de la VM, monté par exemple sur
   `/srv/kinapp-photos`, propriétaire uid 4677 (l'utilisateur de l'image) :
   ```
   sudo mkfs.ext4 -L kinapp-photos /dev/sdX
   sudo mkdir -p /srv/kinapp-photos
   echo 'LABEL=kinapp-photos /srv/kinapp-photos ext4 defaults,noatime,nofail 0 2' | sudo tee -a /etc/fstab
   sudo mount /srv/kinapp-photos && sudo chown 4677:4677 /srv/kinapp-photos
   ```
   puis `PHOTOS_CACHE_HOST=/srv/kinapp-photos` dans le `.env`. Sans lui : volume Docker
   `photos`. Ce cache se refait depuis le NAS : inutile de le sauvegarder.
3. **`.env`** : `NAS_PHOTOS_URL` (ex. `https://192.0.2.62:5001`), `NAS_PHOTOS_USER`,
   `NAS_PHOTOS_PASSWORD`, `NAS_PHOTOS_ROOTS` (ex. `/drive photss/Prom'ss,/drive photss/Drive 225`).
   Certificat autosigné : `NAS_PHOTOS_FINGERPRINT` = empreinte SHA-256, lue depuis la VM :
   ```
   openssl s_client -connect <IP du NAS>:5001 </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256
   ```
4. Test de connexion, sans rien écrire : `docker compose run --rm jobs python manage.py photos_index --list`
   (ou `docker compose exec api python manage.py photos_index --list`).
5. Première passe (albums cachés créés) : `… photos_index`. Publier les albums dans
   l'admin (case « publié », titre, date), puis lancer la première passe de miniatures la
   nuit : `… photos_index --limit 0` (≈ 1 à 2 h pour 20 000 photos).

## Dimensionnement

Par photo : ~30 Ko (400 px) + ~250 Ko (1600 px). 20 000 photos ≈ 6 Go. Traitement
≈ 0,15 s par photo et par cœur (décodage JPEG réduit), mémoire ~100 Mo.

Les admins niki ont `is_staff` sans permissions : pour publier les albums, il faut un
superutilisateur ou leur donner les permissions de l'app `photos` dans l'admin.
