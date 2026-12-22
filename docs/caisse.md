# Nouveau site Kfet (caisse)

Successeur de GestionKIN, dans Kinapp : `/caisse`, app Django `backend/caisse`, écrans
`frontend/src/caisse`. En test, réservé à la team Rézal. Le cahier des charges complété est dans
le Claude Doc « Cahier des charges du site Kfet ».

## Principe

- **Base à part** : les soldes, les PG et les produits sont une copie de l'ancienne Kfet. Rien
  n'est écrit dans GestionKIN ni dans niki, et aucun effet sur l'argent réel avant la bascule.
- **Journal** : une opération (`Ticket`) n'est jamais modifiée ni effacée. Annuler crée le ticket
  inverse. Le solde d'un PG est la somme de ses tickets (`manage.py caisse_verif` le contrôle).
- **Un débit à la fois** : chaque écriture prend le verrou `Counter`. Deux caisses qui débitent le
  même PG passent l'une après l'autre. Testé sous PostgreSQL (`ConcurrencyTests`, sauté en SQLite).
- **Pas de double débit** : le navigateur envoie un identifiant unique (`key`) par opération ; le
  renvoyer rend l'opération déjà faite.

## Qui entre, qui fait quoi

1. La porte : `CAISSE_ACCESS_GROUPS` (groupes LDAP, `team_rezal` par défaut) et
   `CAISSE_VIEW_GROUPS` (`Grip'ssO` par défaut : consulte tout, stats et exports compris, ne modifie
   rien). Lus en direct (cache 5 min) : ajouter ou retirer quelqu'un du groupe dans niki suffit.
2. Les droits : `CAISSE_ADMIN_GROUPS` a tout ; les autres ont ce que donne l'onglet Administration
   (`Right`), par point de vente ou partout : débucquer, négat's, produits réservés, recharger et
   corriger, produits et appros, PG, stats, Bourse, administration.
3. Le poste : sans le droit « hors des caisses », l'argent et le stock ne se touchent que depuis
   une adresse déclarée pour le point de vente (`Entity.register_ips`). `CAISSE_PROXIES` = nombre
   de proxys devant l'API, pour lire la bonne adresse. À vérifier en prod : l'onglet
   Administration affiche « Ce poste : … », ce doit être l'adresse du PC et pas celle du proxy.

## Interface graphique de la base

Lien « Base de données » du site, qui ouvre `/admin/caisse/` : toutes les tables, recherche, tri,
filtres, modification, export CSV. Soldes, opérations, appros et bourses y sont en lecture seule :
un solde se change par une correction avec motif. Le droit Django « Base du site Kfet » est donné
au rôle `rezal` **à la connexion** : se déconnecter et se reconnecter une fois.

## Mise en route

1. Déployer (la migration `caisse/0001` passe avec le service `migrate`).
2. Première copie : bouton du site à la première ouverture, ou
   `docker compose exec api python manage.py caisse_import` (essai à blanc), puis `--apply`.
   Refaire la copie (`--apply --reset`) efface toutes les opérations du nouveau site : possible
   seulement avec `CAISSE_TEST_MODE=true`.
3. Facultatif, pour une copie complète, sur le MySQL de la Kfet (pour chaque hôte de `kinapp_ro`) :

   ```sql
   GRANT SELECT (color, infos) ON <base>.categories TO 'kinapp_ro'@'<hôte>';
   GRANT SELECT (ref, prix_fixe, admin_level) ON <base>.produits TO 'kinapp_ro'@'<hôte>';
   GRANT SELECT (debucquable, description, blairal, chrono, date_negats) ON <base>.users TO 'kinapp_ro'@'<hôte>';
   ```

   Sans eux la copie marche quand même, mais il manque : codes courts, prix libres, produits
   réservés, couleurs, catégories « biffute », PG bloqués, téléphones, chronos. Les produits de
   rechargement autres que ceux de `CAISSE_SKIP_PRODUCT_IDS` arrivent alors comme des produits.

## Bourse

Règles dans la docstring de `caisse/market.py`, reprises de l'ancien site. Pas de tâche de fond :
le cycle avance quand quelqu'un lit les cours. Projecteur : `/caisse/bourse/ecran`.

## Jour de la bascule

1. Fermer l'ancienne caisse, refaire la copie, comparer les totaux, `caisse_verif`.
2. `CAISSE_TEST_MODE=false` : plus aucune nouvelle copie possible.
3. Brancher HelloAsso et l'onglet Kfet des PG sur la nouvelle base (**à coder**, aujourd'hui les
   deux restent sur l'ancienne).
4. Déclarer les PC de caisse, donner les droits, `CAISSE_ACCESS_GROUPS=` (vide = tous ceux qui
   ont un droit).

## Pas repris

Lecture automatique des factures, commandes par un robot externe (mot de passe envoyé à chaque
commande), historique d'avant la bascule (lisible dans l'onglet Kfet).
