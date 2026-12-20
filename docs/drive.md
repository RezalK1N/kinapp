# Onglet Drive

Les dossiers d'équipe du NAS Synology (`/drive <groupe>`, `/For_PG`…) dans Kinapp, avec le
compte LDAP de chaque PG, plus un éditeur de documents en ligne (ONLYOFFICE Docs).
Demande de Rézal du 2026-12-16 : drive.rezal.fr (DSM) est délaissé, jugé moins pratique que
Google Drive.

## Principe

Kinapp **n'a aucun compte NAS à pouvoirs** pour le Drive. Chaque PG ouvre sa propre session
File Station :

1. Dans l'onglet Drive, le PG redonne son mot de passe (une fois tous les 7 jours).
2. Kinapp le vérifie d'abord contre **niki** (`get_provider().authenticate`). Un mauvais mot de
   passe ne part jamais au NAS : après quelques échecs, DSM bloque l'adresse IP qui se trompe,
   donc la VM Kinapp entière (Drive **et** Photos pour tout le monde).
3. Kinapp ouvre une session File Station avec le login niki du PG (`SYNO.API.Auth`,
   `session=FileStation`) et ne garde que le `sid`, chiffré (Fernet, clé tirée de `SECRET_KEY`),
   dans `DriveSession`. Le mot de passe n'est jamais écrit nulle part.
4. Chaque action (lister, miniature, télécharger, déposer, nouveau dossier, chercher) est relayée
   au NAS avec ce `sid`. **Les droits sont ceux du NAS**, rien n'est recopié dans Kinapp.

Essai du 2026-12-20 sur la VM (compte de Rézal) : login niki tel quel, mot de passe niki, pas
de double authentification, File Station autorisé, 4 dossiers visibles en écriture.

Défenses :
- Disjoncteur : si le NAS répond « IP bloquée » (407), plus aucune tentative de connexion
  pendant 30 min (cache partagé).
- 2 refus du NAS par PG et par heure au plus ; le verrou de connexion par identifiant est le
  même que celui de la page de connexion.
- Fichiers servis en pièce jointe (`attachment`, `nosniff`,
  `Content-Security-Policy: sandbox; default-src 'none'`) : jamais de HTML d'un PG exécuté sur
  kinapp.rezal.fr. Miniatures acceptées seulement si le NAS répond `image/*`.
- Limites par jour et par PG (`DRIVE_*_PER_DAY`), admins exemptés.
- Dépôt : jamais d'écrasement (un fichier qui existe devient « nom (2).ext ») ; taille
  `DRIVE_UPLOAD_MAX_MB` (95 Mo, sous la limite de 100 Mo du proxy).
- Chemins nettoyés (`drive/paths.py` : pas de `..`, de caractère de contrôle ni de `\`) ;
  `#recycle`, `@eaDir` et dossiers `@…` masqués.

## Périmètre V1 (choix de Rézal, 2026-12-20)

Parcourir, aperçus des images, télécharger, chercher, déposer des fichiers (plusieurs, glisser
déposer), créer un dossier, éditer les documents. Renommer, déplacer et supprimer restent sur
drive.rezal.fr pour l'instant (lien en bas de l'onglet). drive.rezal.fr est gardé tel quel.
Aucun changement sur le NAS.

## Code

- `backend/drive/` : `nas.py` (client File Station, reprend l'empreinte TLS de `photos/nas.py`),
  `session.py`, `secret.py` (chiffrement du `sid`, JWT HS256), `quota.py`, `paths.py`,
  `views.py` (API `/api/drive/…`), `office.py` (éditeur), `signals.py` (déconnexion du NAS quand
  la session est supprimée, profil supprimé compris).
- Front : `pages/Drive.tsx` (`/drive`), `pages/DriveDoc.tsx` (`/drive/doc?p=`), tuile « Drive » en
  tête de Services ; l'ancienne tuile drive.rezal.fr s'appelle « Drive Synology ».

API : `GET drive/status`, `POST drive/connect {password}` (401 `otp_required` si le compte a la
double authentification : pas gérée en V1), `POST drive/disconnect`, `GET drive/spaces`,
`GET drive/list?p=`, `GET drive/search?p=&q=`, `GET drive/thumb?p=`, `GET drive/download?p=`,
`POST drive/upload` (multipart `p`, `file`), `POST drive/mkdir {p, name}`,
`POST drive/office/open {p}`. Session NAS expirée = 401 `drive_login`, le front redemande le
mot de passe.

## Éditeur de documents (ONLYOFFICE Docs)

Conteneur `office` (`onlyoffice/documentserver:10.0`, édition Community gratuite, sans limite de
connexions depuis la 9.4), **sur le réseau interne seulement**, servi par Caddy sous `/office`.

- Ouverture : `POST drive/office/open` vérifie le fichier avec la session NAS du PG, crée une
  `OfficeSession` (jeton aléatoire, 24 h) et renvoie la config signée (JWT `ONLYOFFICE_JWT_SECRET`).
- L'éditeur lit le fichier chez Kinapp (`/api/drive/office/file/<jeton>`, JWT obligatoire), qui
  le relaie depuis le NAS avec la session de celui qui l'a ouvert.
- Enregistrement : quand tout le monde a fermé le document, l'éditeur appelle
  `/api/drive/office/callback/<jeton>` (statut 2 ou 6, payload signé). Kinapp télécharge la
  nouvelle version **à l'adresse interne de l'éditeur seulement** (pas de SSRF) et la renvoie au
  NAS avec la session d'un des éditeurs. Si le fichier a changé sur le NAS entre-temps, la version
  éditée est enregistrée à côté (« nom (2).docx »), jamais par-dessus.
- Coédition : même clé de document (empreinte de chemin + date + taille) = même session
  d'édition pour tous ceux qui l'ouvrent.
- Formats modifiables : docx, xlsx, pptx. En lecture : doc, odt, rtf, txt, xls, ods, csv, ppt,
  odp, pdf (à convertir sur le NAS ou à enregistrer sous un autre nom pour les modifier).
- **Téléphone** : l'éditeur « mobile » d'ONLYOFFICE est en lecture seule dans l'édition gratuite.
  Kinapp envoie toujours l'éditeur « ordinateur », qui marche au doigt mais reste petit sur un
  téléphone (vérifié sur un iPhone 13 simulé : modification enregistrée).

Essai complet en local (2026-12-20) : faux NAS, vrai conteneur ONLYOFFICE 10.0, Caddy du dépôt.
Un texte ajouté dans un docx, sur ordinateur et sur téléphone, est bien réenregistré sur le NAS.

## Mise en place sur la VM

1. **RAM** : ajouter 4 Go à la VM (ONLYOFFICE en prend 2 à 3 au repos).
2. Mettre à jour Kinapp comme d'habitude (`backup.sh`, `git pull`, `KINAPP_TAG`, build). La
   migration `drive.0001` crée les tables.
3. Dans le `.env` :
   ```
   COMPOSE_PROFILES=office
   ONLYOFFICE_INTERNAL_URL=http://office
   ONLYOFFICE_JWT_SECRET=<python3 -c "import secrets; print(secrets.token_hex(32))">
   ```
   (`DRIVE_*` : les valeurs par défaut suffisent ; même NAS et même empreinte que Photos.)
4. `docker compose pull office && docker compose up -d`. Le premier démarrage de l'éditeur
   prend 1 à 2 minutes. Vérifier : `curl -s -H "Host: kinapp.rezal.fr" http://127.0.0.1:<HTTP_PORT>/office/healthcheck`
   doit répondre `true`.
5. **Reverse proxy nginx de la rez** (Rézal) : pour kinapp.rezal.fr, laisser passer les
   WebSockets (l'éditeur en a besoin) et les envois de 100 Mo :
   ```
   proxy_http_version 1.1;
   proxy_set_header Upgrade $http_upgrade;
   proxy_set_header Connection $connection_upgrade;   # map $http_upgrade, voir doc nginx
   client_max_body_size 100m;
   ```
   Sans les WebSockets, l'éditeur s'ouvre mais reste bloqué au chargement.

Sans `COMPOSE_PROFILES=office` ni `ONLYOFFICE_*`, le Drive marche sans éditeur : les documents
se téléchargent simplement.

## Reste à faire

- Essai réel sur la VM (connexion, dépôt, édition à plusieurs).
- V2 si demandé : renommer, déplacer, supprimer (corbeille du NAS) ; double authentification.
- Rézal ne gère pas le NAS : si File Station est un jour retiré aux PG, l'onglet ne marche plus.
