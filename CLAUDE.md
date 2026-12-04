# Kinapp : contexte pour Claude

Portail PWA de la rez (Django 5.2 + DRF dans `backend/`, React 19 + Vite dans `frontend/`).
Vue d'ensemble dans `README.md`, branchements dans `docs/identite.md` et `docs/kfet.md`.
Le repo est public : aucune IP réelle, aucun secret, aucune donnée personnelle ici
(les vraies valeurs sont dans le `.env` local).

## Sources de données (toutes en lecture seule)

| Source | Ce qu'on y lit | Accès Kinapp |
| --- | --- | --- |
| niki (Postgres) | comptes `auth_user` + fiche `appuser_utilisateur` (bucque, fams, proms, chambre, phone) | `kinapp_ro`, SELECT par colonnes |
| Kfet GestionKIN (MySQL 5.5, latin1) | `users` (bucque, fams, proms, nom, prenom, credit…), `consos`, `consos_lydia` | `kinapp_ro`, SELECT par colonnes |
| LDAP | groupes → rôles ; fiches `inetOrgPerson` (cn, sn, givenName, mail, uid). Pas de bucque/fams/proms | bind anonyme, limité à 500 entrées |

L'annuaire part des comptes niki **actifs** (`accounts/directory.py`) puis complète
bucque/fam's/prom's avec la fiche Kfet. Les fiches Kfet `deleted = 1` sont ignorées
partout (`kfet/linking.py`, `kfet/views.py`).

## Agenda (vue semaine, 2026-12-04)

L'onglet Agenda est une grille semaine façon agenda scolaire (`frontend/src/pages/Agenda.tsx`,
placement dans `frontend/src/agenda.ts`, styles `.wk*` dans `styles.css`) : 7 colonnes,
8h à 23h (`DAY_START`/`DAY_END`), bandeau gris un bloc de 2 h sur deux, trait fin à chaque
heure, ligne rouge « maintenant », clic sur un créneau = détail sous la grille.
Hauteur d'une heure : 30 px mobile, 36 px ≥ 560 px, 44 px ≥ 900 px.
Règles de placement : sans fin = 1 h ; coupé à 8h/23h (bord pointillé) ; un événement
entièrement hors plage reste visible au bord, le jour où il commence seulement ;
chevauchements côte à côte.

API : `GET /api/events?from=&to=` renvoie les événements qui **chevauchent** la période
(une soirée commencée la veille compte). Filtre `?source=`.

Modèle `content.Event` prêt pour plusieurs sources : `source` (`kinapp` par défaut,
`ecole`), `external_id` (unique par source quand rempli), `start`, `end`, `title`,
`location`, `description`. Un événement hors `kinapp` n'est pas modifiable via l'API
(403, `can_edit = false`) : il appartient à sa synchro. Couleurs : rouge = rez,
bleu ardoise `#2e6f8e` = école, légende affichée dès que deux sources sont présentes.

### Chantier futur : planning de l'école

But : fusionner planning scolaire et extrascolaire dans la même grille. À faire :
1. Trouver l'API de l'école (format, auth, planning par PG ou par groupe/prom's ?).
2. Une commande `sync_ecole` (cron) qui fait `update_or_create(source="ecole",
   external_id=…)` et supprime ce qui a disparu côté école sur la période synchronisée.
3. Si le planning dépend du PG (groupe de TD…), ajouter un lien événement ↔ public
   (groupe ou utilisateur) et filtrer `GET /api/events` selon l'utilisateur connecté.
4. Secrets de l'API école dans `.env` uniquement.

## Onglet C'vis (2026-12-04)

`GET /api/cvis/products` (`backend/kfet/cvis.py`) + page `frontend/src/pages/Cvis.tsx`
(entrée de nav après Kfet, styles `.cv-*`). Produits = `produits` dont la catégorie
appartient à l'entité `KFET_CVIS_ENTITY_ID` (2 = « C'VIS » : Snack Sucré, Repas, Biaude,
Hygiène…). Groupés par catégorie, recherche sans accents, filtre catégorie, « vendus en
30 j » tiré de `consos`. Cache 5 min. Par défaut seuls les produits « à la carte » sont
envoyés ; `?all=1` ajoute les ~1100 anciens (la catégorie historique « CVIS »).

Stock = `produits.dispos` (trouvé dans le code du site, `ConsosController` le décrémente
à chaque conso ; -1 = stock non suivi, renvoyé `null`). Pas de table de stock à part.
Droits : `kinapp_ro` ne lit que `id, name, categorie_id` de `produits` ; `prix`, `deleted`,
`dispos` (et `ref`) existent mais sont refusés tant que le GRANT n'est pas fait.
`cvis.readable_columns()` teste ces colonnes (cache 10 min) et s'en passe si refusées :
sans `deleted`, « à la carte » = vendu dans les `KFET_CVIS_ACTIVE_DAYS` (180) derniers
jours. Front : « N en stock », « Plus que N » (≤ 3), « Rupture » (0, filtre dédié).
`kinapp_ro` MySQL existe pour deux hôtes (PC de dev et VM de prod), pas en `'%'` : chaque
GRANT est à faire pour les deux.

GRANT `SELECT (prix, deleted, dispos)` fait par Rézal le 2026-12-04 sur les deux hôtes.
Vérifié : 149 produits à la carte (deleted = 0), 116 avec stock suivi dont 45 à 0, prix
pour tous. Le site ramène le stock à 0 au lieu de le passer en négatif : un produit à 0
qui se vend encore n'a souvent juste pas été réapprovisionné dans la Kfet.

Reste à faire : aligner la liste sur l'action `carte` de `ProduitsController` (filtres
exacts du site, non vus).

## Anciens PG et arbre généalogique (exploration du 2026-12-04)

Constat : les prom's 217 à 220 sont dans la Kfet mais marquées `deleted = 1` (ce que la
Kfet affiche comme « non-débucquable »). La colonne `users.debucquable` existe mais
`kinapp_ro` n'a pas le droit de la lire.

Fiches Kfet par prom's (deleted = supprimées / total, bucque et fam's remplies) :

| Prom's | Fiches | dont deleted | bucque | fam's | nom+prénom |
| --- | --- | --- | --- | --- | --- |
| 215–216 | 6 | 5 | 6 | 6 | 5 |
| 217 | 139 | 139 | 139 | 138 | 115 |
| 218 | 148 | 148 | 148 | 148 | 141 |
| 219 | 145 | 145 | 145 | 145 | 101 |
| 220 | 151 | 141 | 151 | 149 | 146 |
| 221–225 | ~750 | ~19 | toutes | ~toutes | ~95 % |

Avant 215 : quasi rien (une vingtaine de fiches isolées 165–211). La Kfet démarre en 2017.

niki : quasi rien sur les anciens (218 : 2, 219 : 6, 220 : 27 comptes, tous actifs ;
217 absente). 503 fiches ont une prom's vide, 213 sont au format « .24 »/« .25 ».
72 comptes inactifs, tous récents (.24, 221–223 ou prom's vide).

LDAP : aucune bucque/fam's/prom's. Recoupement nom/mail avec les fiches Kfet faible pour
217–220 (6 à 42 par prom's sur ~145), et la lecture anonyme s'arrête à 500 entrées.

Conclusion : **la Kfet est la seule source pour 217–220** (bucque + fam's quasi
complètes, nom souvent présent). Rien d'exploitable avant 217.

Format des fam's (217–225, 1322 fiches) : 682 simples (« 46 »), 363 « 46-77 », 272
autres (« 46x77 », « 46µ77 », « 46bis », « 46*77 », « 46+77 », flèches…), 5 vides.
Numéros 1 à ~335. 72 numéros présents dans les 9 prom's. 80 couples (prom's, fam's) ont
plusieurs fiches (bis, doublons). Prom's avec préfixe de tabagn's (« Bo225 », « Cl223 »,
« LI 219 », « Me215 ») ou texte libre (« 219 birse », « Hors prom's 218 »).

### Pour un arbre multi-années, il manque

1. Une table Kinapp « PG historique » (prom's, tabagn's, fam's normalisées en liste de
   numéros, bucque, lien optionnel vers un compte), importée de la Kfet (y compris
   `deleted = 1`) puis corrigeable à la main.
2. Un parseur de fam's (séparateurs `- x µ * + /`, bis/ter, flèches) et de prom's
   (préfixe tabagn's, texte libre).
3. La règle de filiation à valider avec Rézal (même numéro de fam's en prom's n−1 ?).
4. Les prom's d'avant 217 : aucune source dans l'infra, saisie manuelle ou fichier des
   anciens à trouver.
5. Côté droits : `GRANT SELECT (debucquable)` sur `users` si on veut distinguer
   « supprimé » de « non-débucquable ».

## Onglet Machines (2026-12-04)

`machines.rezal.fr` est un CNAME public vers le reverse proxy de la rez (nginx 1.14, IP
publique de la box), qui redirige http → https et relaie vers la VM machines (nginx 1.18,
IP dans la mémoire, joignable en direct depuis le VPN, nom `.kin`). La page est un
`index.php` rendu côté serveur (Semantic UI) : machines A, B, C (« disponible » ou « en
cours, fin vers HHhMM ») et sèche-linge (toujours « ne peut être déterminée »). Aucune API
JSON. D'où le PHP tire l'état (capteur, BDD, fichier) : inconnu sans accès à la VM.

Kinapp lit cette page : `GET /api/machines` (`backend/machines/status.py`, app `machines`)
+ page `frontend/src/pages/Machines.tsx` (nav après C'vis, styles `.mc-*`).
- Config : `MACHINES_URL` (vide = « pas encore branché »), `MACHINES_TIMEOUT` (3 s),
  `MACHINES_TTL` (60 s). L'URL réelle (IP de la VM) est dans le `.env` seulement.
- Lecture seule stricte : un GET sans redirection, rien d'autre.
- Cache 60 s du résultat, succès comme échec, avec un verrou : une lecture de la page par
  minute et par processus, quelle que soit l'affluence. Le front se rafraîchit chaque
  minute quand l'onglet est visible.
- Parsing tolérant (`html.parser`, sans dépendance) : une `div` de classe `column` (pas
  la grille) = une machine ; nom = premier texte ; état par mots-clés (« disponible »,
  « en cours »/« terminera », « ne peut » → `unknown`) ; heure `8h53` → `end` « 08:53 »
  rattachée au bon jour (± minuit), `end_passed` si dépassée.
- Échec réseau, HTTP ≠ 200, ou aucune machine reconnue → 200 avec `available = false`
  et `reason` (`unreachable` / `not_configured`), jamais d'erreur.

**Dépendance au HTML du site** : si la page change (textes, classes `column`), l'onglet
passe en « indisponible ». Les tests (`machines/tests.py`) utilisent une copie fictive de
la page. Constat du 2026-12-04 au soir : les heures de fin affichées par le site semblent
fausses (8h53 puis 8h59 vues à 20 h, deux machines « en cours ») ; Kinapp affiche alors
« devait finir vers 8h59, sans doute terminée ».

Reste à faire : trouver la vraie source de données (capteur, BDD, fichier lu par le PHP)
avec le collègue de Rézal qui a accès à la VM machines, puis la lire directement à la
place du HTML. Le service « Machines » (lien vers le site, migration `portal/0002`) existe
toujours dans Services.

## Rechargement HelloAsso (étude du 2026-12-04, rien d'implémenté)

But de Rézal : recharger son compte Kfet depuis Kinapp, infos du payeur préremplies,
contribution HelloAsso à 0 € d'office.

### Site actuel (hello.rezal.fr, VM helloasso, IP dans la mémoire)

Vu seulement en HTTP (pas d'accès SSH depuis Claude, code PHP non lu) : Apache 2.4.58
Ubuntu derrière le reverse proxy de la rez. `/` redirige vers `qrcode/qrcode.php` :
formulaire `montant` + `tel` (datalist de tous les PG) + champ caché `caissier`, envoyé
en POST à `qrcode_verif.php`, qui crée sans doute le checkout HelloAsso et redirige.
Ancienne version (`qrcode.html`) : QR Lydia + téléphone saisi à la main.
Côté Kfet, le crédit est écrit **directement dans le MySQL** : produit `helloasso`
(id 8309, depuis début novembre 2026, ~670 recharges/mois, surtout 10/20/30 €, montants
entiers = la contribution n'est pas créditée), colonnes `consos.acheteur_helloasso` et
`consos.helloasso_payment_id` (UNIQUE, donc anti-doublon déjà en place), table
`suivi_tresorerie` (helloasso_payment_id UNIQUE). Avant, produit « Lydia » (3222).

Problèmes trouvés (à corriger côté VM, pas par Kinapp) :
- `qrcode.php` est public sur Internet et contient ~770 PG (bucque, fam's, prom's, nom,
  prénom) avec leur **téléphone** en clair dans le HTML, plus le téléphone du caissier.
- Listing de répertoire activé (`/qrcode/`, `/css/`) : fichiers `test_form.php`,
  `qrcode_curlopt.php`, `*_old.*` visibles et exécutables.
- `admin.php` (login/mot de passe) exposé sur Internet.

### Ce que permet l'API HelloAsso (doc officielle, dev.helloasso.com, lue le 2026-12-04)

- `POST /v5/organizations/{slug}/checkout-intents` (droit « Checkout » du clientId) :
  `totalAmount`/`initialAmount` en centimes, `itemName`, `backUrl`, `errorUrl`,
  `returnUrl`, `containsDonation`, `metadata` (JSON renvoyé dans les notifications),
  `payer` optionnel (`firstName`, `lastName`, `email`, `dateOfBirth`, `address`, `city`,
  `zipCode`, `country` sur 3 lettres, `companyName`). La doc dit « pre-fill payer info » ;
  si le payeur peut encore les modifier n'est pas documenté (tester en sandbox,
  `api.helloasso-sandbox.com`). `redirectUrl` valable 15 min.
- **Contribution volontaire** : aucun champ pour la masquer, la mettre à 0 ou changer le
  taux, ni réglage d'organisation documenté. C'est le seul revenu de HelloAsso ; leur
  guide d'intégration demande au contraire de l'expliquer avant le paiement. Seul le
  payeur peut la baisser à 0 sur la page HelloAsso. On peut au mieux l'écrire dans
  Kinapp (« tu peux mettre la contribution à 0 € »), ou demander à HelloAsso.
- Validation : ne jamais se fier au `returnUrl` ; webhook Order/Payment (non signé,
  relances jusqu'à ~27 h) puis vérification par `GET checkout-intents/{id}` (champ
  `order`, paiements `state = Authorized`, `amount`, `amountTip` à part). Abandon après
  45 min sans paiement.

### Implémenté (2026-12-04, branche `claude/recharge`)

Détail, contrat et déploiement pas à pas : `docs/recharge.md`.
- Kinapp : app `backend/recharge` (`RechargeRequest`, `GET/POST /api/recharge`,
  `GET /api/recharge/<uuid>`, commande `recharge_check` = test à blanc), page
  `frontend/src/pages/Recharger.tsx` (nav après Kfet, routes `/recharger/retour|annule|erreur/:id`,
  styles `.rc-*`). Réglages `HELLOASSO_RECHARGE_*`, `KINAPP_PUBLIC_URL` ; URL ou secret vide =
  « pas encore branché » + lien vers hello.rezal.fr.
- Kinapp n'a ni carte, ni secret HelloAsso, n'écrit ni Kfet ni niki. Il envoie à la VM un
  POST signé HMAC (fiche Kfet, téléphone, montant, payeur = prénom/nom/mail du compte) et
  redirige vers le `redirectUrl` HelloAsso (https helloasso.com seulement). « Crédité » =
  ligne `consos` du produit 8309, même PG, même montant, après la demande.
- VM : fichier NEUF `deploy/helloasso/www/kinapp/recharge.php` + config hors du site
  `/etc/kinapp-recharge/config.php` (modèle dans `deploy/helloasso/etc/`). Le crédit reste
  fait par le webhook existant. Payer refusé par HelloAsso → réessai mail seul puis sans payer.
- **Pas encore déployé ni testé sur la VM** (pas d'accès SSH, pas de PHP sur le PC). À faire :
  aligner `item_name`/`metadata` de la config sur `qrcode_verif.php` (sinon paiement non
  crédité), `recharge_check` en dry run, préremplissage en sandbox, puis recharge réelle de 1 €.
