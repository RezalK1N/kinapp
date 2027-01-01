# Déployer Kinapp sur une VM

Kinapp tourne en conteneurs Docker sur une VM du réseau local de la rez. Un reverse
proxy (celui de la rez, ou Caddy inclus) le publie en HTTPS sous un nom du type
`kinapp.example.org`, pour qu'il soit joignable hors VPN par les téléphones et
installable comme appli (PWA : il faut du HTTPS).

Toutes les valeurs de ce guide sont des exemples (`192.0.2.x`, `example.org`) : les
vraies adresses et les secrets ne vont que dans le `.env` de la VM.

## Ce qui tourne

| Service | Image | Rôle |
| --- | --- | --- |
| `db` | `postgres:17-alpine` | Base propre à Kinapp (profils, actus, agenda, rechargements). Volume `pgdata`. Pas exposée hors des conteneurs. |
| `migrate` | image API | Applique les migrations puis s'arrête. L'API n'attend que lui. |
| `api` | `kinapp-api` | Django + gunicorn (port interne 7746). Lit niki, la Kfet, le LDAP, la page machines et la VM HelloAsso sur le réseau local. |
| `visages`, `visages-recherche` | `visages/`, image API | Facultatif (profil `visages`) : « Mes photos », voir `docs/mes-photos.md`. |
| `jobs` | image API | Tâches périodiques : stats Kfet (chaque heure), purge des profils inactifs (chaque jour). |
| `web` | `kinapp-web` | Caddy : sert le front (PWA) et relaie `/api`, `/admin`, `/static` vers l'API, `/media` depuis le volume. Seul service exposé (ports 80/443 de la VM). |

```
téléphone ──https──▶ reverse proxy de la rez ──http──▶ VM Kinapp :80 (web/Caddy) ──▶ api ──▶ db
                     (certificat Let's Encrypt)                                      └──▶ niki, LDAP, Kfet, machines, HelloAsso (LAN)
```

Kinapp **n'écrit jamais** dans niki, la Kfet ou le LDAP : comptes en lecture seule.

## 1. Créer la VM (Proxmox)

1. Debian 13 (ou 12) en VM, 2 vCPU, 2 Go de RAM, 20 Go de disque suffisent pour ~300 PG.
2. Pont réseau sur le LAN de la rez (même réseau que niki, LDAP, Kfet, machines,
   VM HelloAsso), IP fixe (réservation DHCP ou statique). Notée `192.0.2.50` ici.
3. Vérifier depuis la VM que les services sont joignables :
   ```bash
   nc -zv 192.0.2.12 5432   # Postgres de niki
   nc -zv 192.0.2.13 389    # LDAP
   nc -zv 192.0.2.14 3306   # MySQL de la Kfet
   curl -sI http://192.0.2.20/          # page machines
   ```
4. Côté bases, le compte `kinapp_ro` doit être autorisé **depuis l'IP de la VM** :
   `pg_hba.conf` de niki, et pour la Kfet un `GRANT` par hôte (`'kinapp_ro'@'192.0.2.50'`,
   voir `docs/kfet.md`, mêmes colonnes que pour le PC de dev). Côté VM HelloAsso, autoriser
   l'IP de la VM si le service de recharge filtre par IP.
5. Activer la sauvegarde Proxmox de la VM (en plus de `backup.sh`, plus bas).

## 2. Installer Docker

Docker Engine + le plugin compose depuis le dépôt officiel Docker
(<https://docs.docker.com/engine/install/debian/>) :

```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
  https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"   # puis se reconnecter
docker compose version
```

Sur Ubuntu : mêmes commandes avec `linux/ubuntu` à la place de `linux/debian`.

**Plages d'adresses** : Docker crée ses réseaux dans `172.17.0.0/16` et suivantes. Si le
LAN ou le VPN de la rez utilise déjà ces plages, la VM ne joindrait plus ces machines.
Dans ce cas, choisir des plages libres dans `/etc/docker/daemon.json`, de préférence avant
d'installer Docker (sinon `sudo systemctl restart docker` après coup). `bip` déplace aussi
le pont `docker0` :

```json
{ "bip": "10.198.0.1/24",
  "default-address-pools": [{ "base": "10.199.0.0/16", "size": 24 }] }
```

**Pare-feu** : les ports publiés par Docker contournent `ufw`. Pour limiter SSH et le web au
réseau local (`192.0.2.0/24` ici, interface `ens18`) :

```bash
sudo ufw default deny incoming
for p in 22 80 443; do sudo ufw allow from 192.0.2.0/24 to any port $p proto tcp; done
# Même règle pour les conteneurs : à ajouter à la fin de /etc/ufw/after.rules
#   *filter
#   :DOCKER-USER - [0:0]
#   -F DOCKER-USER
#   -A DOCKER-USER -i ens18 ! -s 192.0.2.0/24 -p tcp -m conntrack --ctstate NEW --ctorigdstport 80 -j DROP
#   -A DOCKER-USER -i ens18 ! -s 192.0.2.0/24 -p tcp -m conntrack --ctstate NEW --ctorigdstport 443 -j DROP
#   COMMIT
sudo ufw enable && sudo ufw reload
```

## 3. Récupérer Kinapp et le configurer

```bash
sudo mkdir -p /opt/kinapp && sudo chown "$USER" /opt/kinapp
git clone https://github.com/<compte>/kinapp.git /opt/kinapp
cd /opt/kinapp
cp .env.production.example .env && chmod 600 .env
nano .env
```

À remplir au minimum : `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `DJANGO_ALLOWED_HOSTS`,
`KINAPP_PUBLIC_URL`, `NIKI_DATABASE_URL`, `LDAP_*`, `KFET_DATABASE_URL`, `MACHINES_URL`,
`HELLOASSO_RECHARGE_*`, `KINAPP_LEGAL_*`. Les commandes pour générer les secrets sont
dans le fichier. Éviter le caractère `$` dans les valeurs.

Deux façons de publier Kinapp, à choisir dans le `.env` :

- **Derrière le reverse proxy de la rez (cas prévu)** : `SITE_ADDRESS=:80`, `HTTP_PORT=80`
  (le port de la VM que vise le proxy), `TRUSTED_PROXIES=<IP du reverse proxy>/32`.
- **Sans reverse proxy** : `SITE_ADDRESS=kinapp.example.org`, `HTTP_PORT=80`,
  `HTTPS_PORT=443`, et les ports 80/443 de la box redirigés vers la VM. Caddy obtient et
  renouvelle le certificat tout seul.

`TRUSTED_PROXIES` compte : Caddy ne croit l'en-tête `X-Forwarded-Proto: https` que s'il
vient de là. Sans ça, Django croit la requête en http et refuse la connexion (erreur CSRF).

## 4. Premier lancement

```bash
cd /opt/kinapp
docker compose build                 # ou « docker compose pull », voir « Images de la CI »
docker compose up -d
docker compose ps                    # db, api, web « healthy » ; migrate « exited (0) »
docker compose logs -f api           # Ctrl+C pour quitter
docker compose exec api python manage.py createsuperuser   # compte de secours pour /admin
```

Test local depuis la VM : `curl -s -H 'Host: kinapp.example.org' http://localhost/api/health`
doit répondre `{"ok": true}`.

Notifications push (une seule fois) : `docker compose exec api python manage.py vapid_keys`,
copier les trois lignes `VAPID_*` dans le `.env` (mettre l'adresse du bureau dans
`VAPID_SUBJECT`), puis `docker compose up -d api`. Ne jamais regénérer les clés ensuite :
tous les appareils seraient désabonnés. Il faut le site en https et une sortie https de la
VM vers les services push (Google, Apple, Mozilla, Microsoft). Vérifier : Profil →
Notifications → « Activer sur cet appareil » puis « Essayer ».

## 5. DNS et reverse proxy

1. DNS : un enregistrement `kinapp.example.org` (A vers l'IP publique de la box, ou
   CNAME vers le nom du reverse proxy, comme pour les autres services de la rez).
2. Reverse proxy : relayer vers `http://192.0.2.50:80` en transmettant `Host`,
   `X-Forwarded-For` et `X-Forwarded-Proto`.

### Exemple nginx (reverse proxy existant)

```nginx
server {
    listen 80;
    server_name kinapp.example.org;
    location /.well-known/acme-challenge/ { root /var/www/letsencrypt; }
    location / { return 301 https://$host$request_uri; }
}

server {
    listen 443 ssl http2;
    server_name kinapp.example.org;

    ssl_certificate     /etc/letsencrypt/live/kinapp.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/kinapp.example.org/privkey.pem;

    client_max_body_size 100m;    # photos des infos : 10 × 8 Mo par envoi

    location / {
        proxy_pass http://192.0.2.50:80;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 60s;
    }
}
```

Certificat Let's Encrypt avec certbot (webroot, le bloc port 80 ci-dessus sert le défi) :

```bash
sudo certbot certonly --webroot -w /var/www/letsencrypt -d kinapp.example.org
sudo nginx -t && sudo systemctl reload nginx
```

(Avec un nginx ancien, `listen 443 ssl http2;` reste la bonne syntaxe ; sur nginx ≥ 1.25,
préférer `listen 443 ssl;` + `http2 on;`.)

### Exemple Caddy (reverse proxy existant)

```caddyfile
kinapp.example.org {
    reverse_proxy 192.0.2.50:80
}
```

Caddy obtient le certificat tout seul et envoie déjà `X-Forwarded-For` /
`X-Forwarded-Proto`.

### Après le HTTPS

Quand tout marche en HTTPS, activer HSTS : `DJANGO_HSTS_SECONDS=31536000` dans le `.env`
puis `docker compose up -d`.

## 6. Vérifications après déploiement

- [ ] `docker compose ps` : `db`, `api`, `web` en `healthy`, `jobs` en `running`,
      `migrate` en `exited (0)`.
- [ ] `curl -s https://kinapp.example.org/api/health` → `{"ok": true}`.
- [ ] Le cadenas du navigateur est vert, `http://` redirige vers `https://`.
- [ ] Connexion avec un vrai compte niki, puis l'écran des règles d'usage.
- [ ] Annuaire, onglet Kfet (solde), C'vis, Machines, Recharger : chaque onglet s'affiche
      (un « indisponible » veut dire que la VM ne joint pas la source : voir l'étape 1).
- [ ] Sur téléphone (4G, hors VPN) : le site s'ouvre et « Ajouter à l'écran d'accueil »
      installe l'appli.
- [ ] `/admin/` s'ouvre avec le superutilisateur.
- [ ] `docker compose exec api python manage.py check --deploy` : seulement les
      avertissements HSTS / SSL_REDIRECT tant qu'ils ne sont pas activés (la redirection
      https est faite par le reverse proxy).
- [ ] Une première sauvegarde passe (`deploy/kinapp/backup.sh`).

## 7. Sauvegardes et restauration

`deploy/kinapp/backup.sh` sauvegarde la base Kinapp (`pg_dump`, format custom) et les
images des actus dans `BACKUP_DIR` (défaut `/var/backups/kinapp`), vérifie que le dump
se relit, et supprime ce qui a plus de `BACKUP_KEEP_DAYS` jours (14).

```bash
sudo mkdir -p /var/backups/kinapp && sudo chown "$USER" /var/backups/kinapp
/opt/kinapp/deploy/kinapp/backup.sh
crontab -e
# 15 4 * * *  /opt/kinapp/deploy/kinapp/backup.sh >> /var/backups/kinapp/backup.log 2>&1
```

Copier ce dossier hors de la VM (sauvegarde Proxmox, NAS) : une sauvegarde sur le même
disque ne protège pas d'une panne de disque.

Restauration (remplace toute la base Kinapp ; fait d'abord une sauvegarde de l'état
actuel, et demande de taper « restaurer ») :

```bash
cd /opt/kinapp
deploy/kinapp/restore.sh /var/backups/kinapp/kinapp-db-AAAA-MM-JJ_HHMM.dump \
                         /var/backups/kinapp/kinapp-media-AAAA-MM-JJ_HHMM.tar.gz
```

À tester une fois à blanc (sur une VM de test) pour savoir que ça marche le jour où il
le faut.

## 8. Mettre à jour

```bash
cd /opt/kinapp
deploy/kinapp/backup.sh                       # toujours avant une mise à jour
git fetch && git log --oneline HEAD..origin/main   # ce qui va arriver
git pull
# Version notée pour un retour arrière : KINAPP_TAG dans le .env (ex. la date ou le commit)
sed -i "s/^KINAPP_TAG=.*/KINAPP_TAG=$(git rev-parse --short HEAD)/" .env
docker compose build
docker compose up -d                          # migrate tourne d'abord, puis api, jobs, web
docker compose ps && curl -s -H 'Host: kinapp.example.org' http://localhost/api/health
docker image prune -f                         # garde les images taguées (retour arrière)
```

Si les migrations échouent, `migrate` sort en erreur et la nouvelle API ne démarre pas :
lire `docker compose logs migrate`, puis revenir en arrière (étape suivante).

## 9. Revenir en arrière

Chaque build est tagué par `KINAPP_TAG` : l'ancienne image reste sur la VM.

```bash
cd /opt/kinapp
git checkout <ancien commit>                  # pour que le code et le compose suivent
sed -i "s/^KINAPP_TAG=.*/KINAPP_TAG=<ancien tag>/" .env
docker compose up -d                          # sans --build : reprend l'ancienne image
```

Si la version annulée avait ajouté des migrations, la base garde le nouveau schéma. Le
plus sûr est alors de restaurer la sauvegarde faite juste avant la mise à jour
(`restore.sh`), puis de relancer l'ancienne version.

## Images de la CI (option)

Le workflow `.github/workflows/images.yml` construit les deux images à chaque PR, et les
publie sur GitHub Container Registry pour `main` et les tags `v*`
(`ghcr.io/<compte>/kinapp-api` et `kinapp-web`, tags `sha-<commit>`, `main`, version).
Pour s'en servir au lieu de construire sur la VM :

```bash
# Paquets privés : se connecter une fois avec un jeton GitHub « read:packages »
echo "<jeton>" | docker login ghcr.io -u <compte> --password-stdin
# Dans le .env :
#   KINAPP_IMAGE_API=ghcr.io/<compte>/kinapp-api
#   KINAPP_IMAGE_WEB=ghcr.io/<compte>/kinapp-web
#   KINAPP_TAG=sha-1a2b3c4
docker compose pull && docker compose up -d
```

Le retour arrière devient : remettre l'ancien `KINAPP_TAG`, `docker compose pull`,
`docker compose up -d`.

## Commandes utiles

```bash
docker compose logs -f --tail 100 api web     # journaux (rotation : 5 × 10 Mo par service)
docker compose exec api python manage.py shell
docker compose exec api python manage.py purge_profils --dry-run
docker compose exec db psql -U kinapp kinapp
docker compose restart api
docker compose down                           # arrête tout (les volumes restent)
```

**Ne jamais** lancer `docker compose down -v` : `-v` supprime les volumes, donc la base.
