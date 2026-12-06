# Identité : niki + LDAP

Kinapp ne stocke aucun mot de passe. À chaque connexion :

1. le **mot de passe** est vérifié contre **niki** ;
2. les **rôles** (comm, admin, zikfet, zio) et la **fiche PG** (bucque, fam's, prom's)
   sont lus dans le **LDAP** ;
3. Kinapp met à jour sa copie légère du profil (`accounts.Profile`).

Le code est dans `backend/accounts/providers/`. On choisit le mode avec
`KINAPP_AUTH_MODE` : `mock` en dev, `niki` en prod (le mode `mock` refuse de démarrer
quand `DJANGO_DEBUG=false`).

## niki : lecture de sa BDD (méthode par défaut, `NIKI_METHOD=db`)

niki est une appli Django sur PostgreSQL (base `nikiDB`). Les comptes utilisent
l'héritage multi-tables de Django :

- `auth_user` : `id`, `username`, `password` (hash Django `pbkdf2_sha256$…`),
  `first_name`, `last_name`, `email`, `is_active` ;
- `appuser_utilisateur` : `user_ptr_id` (→ `auth_user.id`), `bucque`, `fams`,
  `proms`, `chambre`, `phone`.

Kinapp lit ces deux tables **en lecture seule** (LEFT JOIN, donc un compte sans fiche
PG peut quand même se connecter), vérifie le hash avec les outils de Django, refuse
les comptes `is_active = false`, et prend la bucque, la fam's et la prom's dans la
fiche niki (le LDAP ne sert que de secours pour ces champs). niki n'a rien à changer.

À faire côté PostgreSQL de niki :

```sql
CREATE USER kinapp_ro WITH PASSWORD '…';
GRANT CONNECT ON DATABASE "nikiDB" TO kinapp_ro;
GRANT USAGE ON SCHEMA public TO kinapp_ro;
GRANT SELECT (id, username, password, first_name, last_name, email, is_active) ON auth_user TO kinapp_ro;
GRANT SELECT (user_ptr_id, bucque, fams, proms, chambre, phone) ON appuser_utilisateur TO kinapp_ro;
```

Puis dans `.env` (le nom de base garde ses majuscules dans l'URL) :

```
NIKI_METHOD=db
NIKI_DATABASE_URL=postgres://kinapp_ro:…@<ip>:5432/nikiDB
```

Kinapp ne lit **que** ces colonnes : en ajouter une dans le code demande d'élargir
le `GRANT`, sinon PostgreSQL refuse la requête.

## Annuaire

La page Annuaire liste les PGs actifs qui ont une fiche niki : bucque, fam's, prom's,
nom, chambre, téléphone. Réservée aux PGs connectés. Chacun peut masquer son numéro
depuis son profil (réglage stocké côté Kinapp). La liste est relue dans niki toutes
les `KINAPP_DIRECTORY_TTL` secondes (460 par défaut).

Les noms de tables et de colonnes se changent avec les `NIKI_DB_*` (voir
`backend/kinapp/settings.py`). Si niki passe à un hasheur que Django n'a pas par
défaut (argon2, bcrypt), ajouter la lib (`argon2-cffi`, `bcrypt`).

### Autres méthodes

- `NIKI_METHOD=http` : niki expose un endpoint `POST` qui reçoit
  `{"username", "password"}` (avec `Authorization: Bearer <NIKI_API_TOKEN>`) et répond
  `200 {"first_name", "last_name", "email"}` si c'est bon, autre chose sinon.
- `NIKI_METHOD=ldap_bind` : si les comptes niki sont aussi dans le LDAP, Kinapp fait
  un bind avec les identifiants du PG.

## LDAP : rôles

LDAP de la rez : base `dc=rezal,dc=fr`, utilisateurs dans `ou=users` identifiés par
`cn` (= identifiant niki ; `uid` est numérique), groupes `groupOfNames` dans
`ou=groups`. Le bind anonyme est autorisé, donc `LDAP_BIND_DN` peut rester vide. Le
LDAP ne contient pas de bucque : la fiche PG vient de niki et de ce que le PG saisit
dans Kinapp.

```
LDAP_URI=ldap://<ip>
LDAP_USER_BASE=ou=users,dc=rezal,dc=fr
LDAP_USER_FILTER=(cn={username})
LDAP_GROUP_BASE=ou=groups,dc=rezal,dc=fr
LDAP_GROUP_FILTER=(member={dn})
LDAP_GROUP_ROLE_MAP=team_rezal=admin,ViziO=admin,MT=admin,zt_cercle=zio,team_kfet=zikfet,Com_int=comm
```

`LDAP_GROUP_ROLE_MAP` associe le `cn` d'un groupe (casse ignorée) à un rôle Kinapp
(`comm`, `admin`, `zikfet`, `zio`). Un PG qui n'est dans aucun groupe listé est simple
résident. Changer la correspondance ne demande qu'un redémarrage, pas de code.

| Groupe LDAP | Rôle Kinapp |
| --- | --- |
| `team_rezal`, `ViziO`, `MT` | admin |
| `Com_int` (à créer dans le LDAP) | comm |
| `team_kfet` | zikfet |
| `zt_cercle` | zio (qui donne aussi les droits admin) |

Un groupe peut donner plusieurs rôles avec `|` : `zt_cercle=zio|admin`.

Récapitulatif complet des rôles, des droits et de ce qui reste à faire : `docs/roles.md`.

## Saisi par le PG dans Kinapp

Les chambres de niki ne sont pas à jour et la bucque n'y est remplie que pour une
partie des PGs. Chaque PG peut donc saisir, depuis son profil, ses propres **bucque**,
**kgib's** (chambre), **fam's** (nombre de 1 à 999) et **prom's** (liste 2XX : l'année
2026 donne 226), et masquer son numéro. C'est stocké dans la BDD de Kinapp
(jamais écrit dans niki) et ça prime sur niki dans l'annuaire.

## Questions encore ouvertes

- Quel identifiant relie le compte niki, l'entrée LDAP et la fiche PG de la BDD consos ?
  (indispensable pour la Kfet intégrée)
