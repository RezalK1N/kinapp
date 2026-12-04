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

niki est une appli Django : ses comptes sont dans une table de type `auth_user`, avec
un mot de passe haché au format Django (`pbkdf2_sha256$…`). Kinapp lit cette table
**en lecture seule** et vérifie le hash avec les outils de Django. niki n'a rien à
changer.

À faire côté serveur de BDD niki :

```sql
-- PostgreSQL
CREATE USER kinapp_ro WITH PASSWORD '…';
GRANT CONNECT ON DATABASE niki TO kinapp_ro;
GRANT USAGE ON SCHEMA public TO kinapp_ro;
GRANT SELECT (username, password, first_name, last_name, email, is_active) ON auth_user TO kinapp_ro;

-- MySQL / MariaDB
CREATE USER 'kinapp_ro'@'<ip de la VM kinapp>' IDENTIFIED BY '…';
GRANT SELECT (username, password, first_name, last_name, email, is_active) ON niki.auth_user TO 'kinapp_ro'@'<ip de la VM kinapp>';
```

Puis dans `.env` :

```
NIKI_METHOD=db
NIKI_DATABASE_URL=postgres://kinapp_ro:…@<ip>:5432/niki    # ou mysql://…
NIKI_DB_TABLE=auth_user
```

Si niki utilise un modèle d'utilisateur personnalisé, changer `NIKI_DB_TABLE` et les
`NIKI_DB_COL_*`. Si niki utilise un hasheur que Django n'a pas par défaut (argon2,
bcrypt), ajouter la lib correspondante (`argon2-cffi`, `bcrypt`) et le hasheur dans
`PASSWORD_HASHERS`. Si la BDD niki est en MySQL, ajouter `mysqlclient` aux dépendances.

### Autres méthodes

- `NIKI_METHOD=http` : niki expose un endpoint `POST` qui reçoit
  `{"username", "password"}` (avec `Authorization: Bearer <NIKI_API_TOKEN>`) et répond
  `200 {"first_name", "last_name", "email"}` si c'est bon, autre chose sinon.
- `NIKI_METHOD=ldap_bind` : si les comptes niki sont aussi dans le LDAP, Kinapp fait
  un bind avec les identifiants du PG.

## LDAP : rôles et fiche PG

```
LDAP_URI=ldap://<ip>
LDAP_BIND_DN=cn=kinapp,ou=services,dc=…     # compte en lecture seule
LDAP_BIND_PASSWORD=…
LDAP_USER_BASE=ou=people,dc=…
LDAP_USER_FILTER=(uid={username})
LDAP_GROUP_BASE=ou=groups,dc=…
LDAP_GROUP_FILTER=(|(member={dn})(memberUid={username}))
LDAP_GROUP_ROLE_MAP=comm=comm,bureau=admin,zikfet=zikfet,zio=zio
LDAP_ATTR_BUCQUE=…   # attributs LDAP qui portent la bucque, la fam's, la prom's (si présents)
```

`LDAP_GROUP_ROLE_MAP` associe le `cn` d'un groupe LDAP à un rôle Kinapp. Un PG qui
n'est dans aucun groupe listé est simple résident.

## Questions encore ouvertes

- Quel identifiant relie le compte niki, l'entrée LDAP et la fiche PG de la BDD consos ?
  (indispensable pour la Kfet intégrée)
- Liste exacte des groupes LDAP et du rôle de chacun.
