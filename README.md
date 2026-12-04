# Kinapp

L'appli de la rez : un portail PWA pour les PGs. On se connecte une fois avec son
**compte niki** (le compte wifi), on voit les **actus**, l'**agenda** et les **liens vers
tous les services**, filtrés selon ses droits LDAP. La comm et les admins publient.

La Kfet intégrée (solde, stats, rechargement) viendra après la V1, sa place est déjà
réservée en grisé dans l'appli.

## Ce qu'il y a dedans

| Dossier | Quoi |
| --- | --- |
| `backend/` | API Django 5.2 (LTS) + Django REST Framework. Admin Django sur `/admin/`. |
| `backend/accounts/` | Connexion : fournisseurs d'identité `mock` (dev) et `niki` (prod), rôles LDAP, annuaire. |
| `backend/content/` | Actus et événements de l'agenda. |
| `backend/kfet/` | Onglet Kfet en lecture seule sur la BDD GestionKIN (voir `docs/kfet.md`). |
| `backend/portal/` | Tuiles de la page Services (éditables dans `/admin`). |
| `frontend/` | PWA React 19 + Vite + TypeScript. Interface en français. |
| `docker-compose.yml` | Prod sur une VM Proxmox : Postgres + API (gunicorn) + Caddy (front + reverse proxy). |
| `docs/` | Branchement de niki et du LDAP. |

## Lancer en dev (sans Docker)

Pas besoin de niki ni du LDAP : en dev, l'appli utilise des comptes fictifs
(`pg`, `comm`, `admin`, `zikfet`, mot de passe `kinapp`).

```bash
# API (http://127.0.0.1:7746)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py demo_content   # quelques actus et événements d'exemple
python manage.py runserver 7746

# Front (http://localhost:4677), dans un autre terminal
cd frontend
npm install
npm run dev
```

Tests : `cd backend && python manage.py test` et `cd frontend && npm run build`.

## Déployer sur la VM

```bash
cp .env.example .env    # remplir : secret Django, mot de passe Postgres, niki, LDAP
docker compose up -d --build
docker compose exec api python manage.py createsuperuser   # compte de secours pour /admin
```

- Derrière le reverse proxy existant de la baie : laisser `SITE_ADDRESS=:80` et faire
  pointer le proxy sur le port `HTTP_PORT` de la VM.
- Sans reverse proxy : mettre `SITE_ADDRESS=kinapp.rezal.fr`, Caddy obtient le
  certificat HTTPS tout seul (ports 80 et 443 ouverts).
- Sauvegardes : les volumes Docker `pgdata` (BDD) et `media` (images des actus).

## Qui voit quoi

| | Résident | Comm | Admin | ZiKfet / ZiO |
| --- | --- | --- | --- | --- |
| Actus, agenda, profil | voit | voit | voit | voit |
| Annuaire (bucque, fam's, prom's, chambre, tél.) | voit | voit | voit | voit |
| Publier / modifier actus et événements | – | ses publications | tout | – |
| Liens Kfet, Machines, Plex, Drive, Wifi | voit | voit | voit | voit |
| Lien son.kin | – | – | voit | voit |
| `/admin` Django | – | – | oui | – |

Les rôles viennent du LDAP à chaque connexion (`LDAP_GROUP_ROLE_MAP`), rien ne se
règle à la main dans Kinapp. Les tuiles de services et leurs rôles requis se règlent
dans `/admin` > Services.

## Brancher les vrais comptes

Voir [docs/identite.md](docs/identite.md) : lecture de la BDD niki (lecture seule) pour
le mot de passe et la fiche PG, LDAP pour les rôles.

## Reste à faire

- Brancher niki et le LDAP sur le réseau de la rez (adresses, schéma, groupes).
- URLs de Plex, Synology Drive, niki et son.kin (dans `/admin` > Services).
- Statut des machines à laver sur l'accueil si machines.rezal.fr a une API.
- La DA de l'appli (couleurs, typo, logo) : tout est dans `frontend/src/styles.css`.
- Kfet : débucquage dans l'appli (plus tard, réservé à un groupe LDAP).
