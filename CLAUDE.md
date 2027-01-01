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

## Archis retirés de l'annuaire (2026-12-06)

Demande de Rézal : les archis (prom's 223 et moins) n'apparaissent plus du tout dans
l'annuaire (`accounts/directory.entries()` filtre après les surcharges du Profil).
`proms_numbers` lit le texte libre (« Bo223 », « .23 » = 223, « 2022 » = 222, « 223/224 ») ;
biprom's masquée si une des deux est ≤ 223 ; prom's vide ou illisible = gardée.
Seuil `KINAPP_DIRECTORY_ARCHI_MAX_PROMS` (223, 0 = désactivé), à monter chaque année.
`manage.py annuaire_archis` (lecture seule) donne le nombre masqué et les prom's illisibles.
Reste à faire : lancer cette commande sur la VM pour le chiffre réel.

## Accès réservé aux gadz et conscrits (2026-12-10)

Demande de Rézal : seuls les comptes niki cochés **« is gadz » ou « is conscrit »**
(`appuser_utilisateur.is_gadz` / `is_conscrit`) se connectent et apparaissent dans l'annuaire.
L'annuaire garde en plus la règle des archis (prom's ≥ 224). La connexion n'a **aucune
condition de prom's** (précisé par Rézal).
- `accounts/gadz.py` : `flag_columns()` teste si `kinapp_ro` peut lire ces colonnes (cache
  10 min) ; illisibles = case ignorée (comportement d'avant, erreur dans les logs) pour ne pas
  bloquer tout le monde si le GRANT manque. Réglages `NIKI_DB_COL_IS_GADZ` / `NIKI_DB_COL_IS_CONSCRIT`.
- Connexion : `NikiProvider` lit les cases (`Identity.registered`), `KinappBackend` lève
  `NotRegistered` (aucun compte local créé), `login_view` répond 403 « Vous n'êtes pas enregistré
  gadzarts, veuillez vous rapprocher du Rézal. » (mot de passe bon seulement ; sinon message
  habituel, compteur d'échecs remis à zéro). Compte mock `nongadz` pour le voir en dev.
- Annuaire : `directory._niki_entries` ajoute `(p.is_gadz OR p.is_conscrit)` au WHERE.
- `manage.py acces_gadz` (lecture seule de niki) : comptes cochés, profils Kinapp désormais
  refusés ; `--deconnecter` ferme leurs sessions déjà ouvertes (sinon ils restent connectés
  jusqu'à 46 j).

GRANT `SELECT (is_gadz, is_conscrit)` sur `appuser_utilisateur` fait par Rézal (vérifié le
2026-12-11 avec `\dp`). Essai à blanc de `acces_gadz` sur la VM le 2026-12-11 : 1052 comptes niki actifs,
825 cochés (558 gadz, 288 conscrits), 112 profils Kinapp dont 5 désormais refusés. Reste à faire :
`--deconnecter`, **seulement avec l'accord de Rézal**. Vérifier
que les gadz sont bien cochés dans niki avant (script de marquage préparé sur Touille,
`~/kinapp-niki-gadz`, jamais exécuté par Claude).

## Agenda (vue semaine, 2026-12-04)

L'onglet Agenda est une grille semaine façon agenda scolaire (`frontend/src/pages/Agenda.tsx`,
placement dans `frontend/src/agenda.ts`, styles `.wk*` dans `styles.css`) : lundi à vendredi,
plus samedi et/ou dimanche seulement s'il y a un événement ou un cours ce jour-là (Rézal, 2026-12-05),
8h à 23h (`DAY_START`/`DAY_END`), bandeau gris un bloc de 2 h sur deux, trait fin à chaque
heure, ligne rouge « maintenant », clic sur un créneau = détail sous la grille.
Hauteur d'une heure : 30 px mobile, 36 px ≥ 560 px, 44 px ≥ 900 px.
Règles de placement : sans fin = 1 h ; coupé à 8h/23h (bord pointillé) ; un événement
entièrement hors plage reste visible au bord, le jour où il commence seulement ;
chevauchements côte à côte.

Cours Lise du PG ajoutés par-dessus, voir plus bas.

Ajout d'événement depuis l'agenda (2026-12-16, demande de Rézal) : bouton « + Ajouter un événement »
en haut de l'Agenda (si `can_publish`). Le mode ajout affiche samedi et dimanche, ouvre sous la grille
`EventForm` (exporté de `Publish.tsx`, `defaultStart`, `onCancel`) ; un toucher sur la grille fixe le
début (créneau de 30 min, repère pointillé `.wk-draft`). Visibilité = « Publier pour » du formulaire
(tout le monde / audiences / moi seul). L'onglet Publier reste.
Événements perso (2026-12-16, Rézal) : tout PG connecté peut ajouter un événement visible par lui
seul (`EventPermission`, `content/permissions.py` ; le sérialiseur force `only_author` s'il n'a aucun
droit de canal, refuse les autres canaux). Il ne touche qu'à ses événements perso ; bouton « Supprimer »
dans le détail de l'Agenda. Les infos restent réservées aux publieurs. Pas testé en navigateur (build + tsc seulement).

Journée entière (Rézal, 2026-12-20) : un événement qui couvre toute la plage 8h-23h d'un jour
(`agenda.isAllDay` : vacances Lise, week-end) n'est plus un bloc de la colonne mais une **pastille**
en haut du jour (ligne `.wk-allday` sous les dates, `.wk-pill`, mêmes couleurs, clic = détail).
Un événement de plusieurs jours a une pastille par jour couvert entièrement, un bloc les autres jours.
Samedi/dimanche s'affichent aussi s'ils n'ont qu'une pastille.

Couleurs (Rézal, 2026-12-06) : activités de la rez en **vert** (`--ev-rez: #17834a`),
contrôles en **rouge** (`kind-exam` : types TEST/TEST_OH/EXAMEN, ou mot « test » dans le
module, le titre ou la description Lise), TP bleu franc, ED violet, CM jaune orangé.

Balayage (swipe) gauche/droite, 2026-12-06 (`frontend/src/swipe.ts`, hook `useSwipe`) :
- Partout (`Layout.tsx`, sur `<main>`) : page suivante/précédente dans l'ordre de la barre
  (Accueil → Infos → Agenda → Photos → …), une sous-page compte comme son onglet, rien
  au-delà des bords. La page arrive en glissant du bon côté (`data-dir` sur `main`).
- Agenda : le geste change de **semaine** seulement sur la bande du haut (ligne « ‹ dates › »
  et ligne des jours, marquées `data-swipe="local"`, hook en `onlyLocal`) ; partout ailleurs
  (titre, grille des heures, détail) il change d'onglet comme les autres pages (Rézal,
  2026-12-06 : la grille entière en semaines gênait). Visionneuse photo en `local` (photo suivante).
- Ignoré : champs de saisie, dialogues, zones qui défilent de côté, `.no-swipe`.
  Seuils : 60 px, nettement horizontal (×1,6), moins de 0,7 s.

API : `GET /api/events?from=&to=` renvoie les événements qui **chevauchent** la période
(une soirée commencée la veille compte). Filtre `?source=`.

Modèle `content.Event` prêt pour plusieurs sources : `source` (`kinapp` par défaut,
`ecole`), `external_id` (unique par source quand rempli), `start`, `end`, `title`,
`location`, `description`. Un événement hors `kinapp` n'est pas modifiable via l'API
(403, `can_edit = false`) : il appartient à sa synchro. Couleurs : rouge = rez,
bleu ardoise `#2e6f8e` = école, légende affichée dès que deux sources sont présentes.

### Cours de l'école (Lise), 2026-12-05

Détail, risques et vérifications : `docs/edt-lise.md`. Branche `claude/project-thread-tdot6e`.
- Source (trouvée dans better-lise, appli open source de gadz) : flux iCal **public**
  `https://lise.ensam.eu/ical_apprenant/<identifiant Lise>` (format `2024-1234`). Aucun mot de
  passe Lise, jamais demandé ni stocké.
- Le PG saisit son identifiant une fois dans Profil (`Profile.lise_id`, migration
  `accounts/0008`, `PATCH /api/me`, masqué dans l'admin). `GET /api/edt?from=&to=` lit le flux
  de SON identifiant seulement (`backend/ecole/lise.py`, app `ecole`) : cache mémoire 1 h,
  copie de secours 7 j, pas de nouvel essai 10 min après un échec, toujours 200
  (`reason` = `no_id` / `not_configured` / `unreachable`, `stale`). Rien en base, cours hors
  de `content.Event`. Identifiant jamais dans les logs (empreinte HMAC).
- Front : l'Agenda fusionne événements de la rez et cours (case « Afficher mes cours (Lise) »).
- Saisie (2026-12-11) : le champ du Profil garde le clavier numérique (`inputMode="numeric"`, sans tiret sur iPhone) ; `formatLiseId` (Profile.tsx) ne garde que les chiffres et insère le tiret après 4. Saisie avec ou sans tiret tolérée, l'API reçoit toujours `2024-1234`. Le pop-up d'invitation Lise devrait réutiliser ce formatage.
  Couleurs : CM jaune orangé `--ev-cm`, ED violet `--ev-ed`, TP bleu franc `--ev-tp`
  (`#1565d8`, demandé par Rézal le 2026-12-06), autres cours `--ev-ecole`
  (`:root` de `styles.css`). Titre = module
  (`- MODULES :`), type lu dans `- TYPE_ACTIVITE :` (`ED_TD` affiché « ED »).
- Retouches du 2026-12-06 (vrai flux lu) : le champ `- DESCRIPTION :` (« Droit et SST »,
  consignes de contrôle) est repris en tête de `description` et dans `details` (1re ligne
  affichée en italique dans la grille sur ordi). Sans module (vacances, manif), ce texte
  sert de titre. Un champ vide n'avale plus la ligne suivante (avant : module = « - GROUPES : … »).
  Types ajoutés : TEST/TEST_OH = « Contrôle » (classe `exam`), MANIF, INDISP.
  Matières renommées : `lise.MODULE_TITLES` (texte cherché sans accents ni casse → nom
  affiché), pour l'instant « Organiser excellence opérationnelle » → « GIPA ». Liste
  complète à recevoir de Rézal. Ce module n'apparaît pas dans le flux de l'identifiant du
  PC de dev (semaines du 30/11 au 19/04) : correspondance à vérifier sur la prod.
- Réglages `LISE_*` (`LISE_ICAL_URL`, vide = désactivé ; `LISE_Z_IS_LOCAL` si décalage horaire).
  Cache LocMem passé à 4677 entrées.

Reste à faire : tester avec un vrai identifiant (https, fuseau des dates, profondeur du flux),
ouvrir la VM vers `lise.ensam.eu:443`, mettre les codes couleur de Rézal, faire valider par le
bureau l'usage du flux (conditions de l'école). Idée : menus du RU comme better-lise.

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

### Pour un arbre multi-années, il manquait (fait le 2026-12-11, voir « Arbre de fam's »)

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

## Arbre de fam's (2026-12-11, PR #29, en prod)

Demande de Rézal : onglet **« Arbre de fam's »** dans Services (`/arbre`), arbre généalogique de
la fam's du PG connecté, seulement pour sa fam's (noms et numéros). L'annuaire garde son filtre
(gadz/conscrits, prom's ≥ 224) : l'arbre est une vue à part.
- **Source** : Google Sheet « Généalogie des fam'ss (210-226) » (Drive partagé avec Rézal ; le PDF
  envoyé en est l'impression), onglet « Feuille 1 ». Une colonne par prom's (210-213, 215-220,
  225, 226 : fam's, bucque, nom/prénom, blairal selon les années ; pas de 214) et un bloc commun
  221-224 où une ligne = une fam's, avec des notes « Microté par la X » (colonne vide après 223 et
  224) et « Fusion avec la X ». niki n'a ni prom's ni fam's pour les 226 et quasi rien avant 220 :
  le tableau est la seule source complète. Les onglets « Copie de Feuille 1 », « Feuille 3 » sont
  des copies (ignorés).
- `backend/fams/` : `parse.py` (fam's écrites à la main → jetons `main` / `micro`, voir sa
  docstring : µ μ u ù mic micro m _ exposants indices espaces = micro ; - * x / = composée ;
  « 68+1 » = 69 (affiché « 68+1 » tel qu'écrit), « 7+62+53 (122) » = 122 (affiché « 122 »,
  `display_fams`) ; « 16+ » = jeton `16p`, **autre fam's que la 16** ; suffixes cl*/tt/ch/li/me/bo
  ignorés : 86cl* = 86, 164tt = 164 (ajouts au fil des années) ; XLVI = 46 ; « 162-> » = 162 ;
  la description entre {} ou () prime. Règles confirmées par Rézal le 2026-12-11),
  `sheet.py` (colonnes repérées par leur en-tête, `LAYOUT`/`BLOCK` ; même prom's + même bucque + même
  nom = une personne, fam's réunies), `tree.py` (règle), `service.py` (API), modèle `FamsMember`
  (/admin, champ `locked` = corrigé à la main, gardé par les imports).
- **Règle de rattachement** (`tree.py`) : deux PG de prom's voisines sont reliés s'ils ont un jeton
  en commun. Partant du PG connecté, on monte vers les plus jeunes en ajoutant toute la fam's d'un PG
  qui la partage (fusion : « 46 » + « 46-77 » → la 77 entre) mais seulement le jeton microté d'un
  micro (« 127µ20 » porte la 20, pas la lignée 127), puis on redescend de 226 à 210 avec ce jeu :
  une fam's composée qui se sépare donne plusieurs branches. Année sans personne pour un jeton =
  la branche saute l'année. PG seul dans son arbre (« 189µ50-100 ») = on prend aussi ses micro.
  Tailles réelles : médiane 19 PG, max 63 (« 9-139-112-80 » en 226). XLVI-77 : une seule branche de
  210 à 226 (pas de fusion réelle en 215, c'était l'exemple de Rézal, testé dans `TreeTests`).
- **Accès** : `GET /api/fams/arbre`, **sans paramètre** (règles d'usage acceptées). Le PG connecté
  est retrouvé par son compte niki (rapproché à l'import : nom+prénom, sinon blairal), sinon nom +
  prom's ; à défaut, fam's/prom's niki/Kfet (`default_fams`), **jamais** la fam's saisie dans le
  Profil (sinon on lirait les numéros d'une autre fam's). Numéro : niki à jour si le compte est
  rapproché, sinon celui du tableau ; vide si « masquer mon numéro ».
- `manage.py fams_import <xlsx> [--apply]` (essai à blanc par défaut ; lit niki pour rapprocher,
  `--sans-niki` sinon) : remplace toutes les fiches non verrouillées. Fichier jamais dans le dépôt.
  Fait sur la base locale du PC de dev le 2026-12-11 : 2296 PG, 661 rapprochés de niki (226 : 106,
  225 : 118, 221-224 : 75 à 118 par prom's). Blairal dans le tableau : 210-213, 216, 220, 225,
  226 seulement ; ailleurs seulement via niki.
- Front : `famtree.ts` (placement en rangées, barycentres), `pages/ArbreFams.tsx` (canvas : glisser,
  molette, pincer, +/−/recentrer ; tronc en bas = prom's la plus jeune ; épaisseur des branches =
  nombre d'anciens ; toi en vert ; **micros** (PG atteint seulement par une fam's qu'il microte,
  `micro: true` dans l'API, ex. Big Brother 134µ…XLVI-77 en 225) : nœud deux fois plus petit, gris,
  semi-transparent, bucque en petit, trait fin pointillé à 35 % d'opacité, n'épaissit pas les
  branches (Rézal : ils ne font pas partie de la fam's) ; clic = le PG grossit, la vue glisse, fiche
  bucque / nom / fam's / prom's / numéro en **texte simple** ; « Voir en liste » en dessous).
  Pas de bouton Appeler/SMS ni de lien tel: (Rézal : pas d'appel par erreur) ; `index.html` a
  `format-detection telephone=no` pour qu'iOS ne rende pas les numéros cliquables tout seul. Styles `.ft-*`,
  couleurs `--bark`, `--leaf`, `--me`. Icône `tree`.
- RGPD : ligne ajoutée au registre (à valider par le bureau : information des anciens).
Vérifié : 14 tests `fams` (169 au total), `tsc`, build, captures mobile clair/sombre et ordi
(API simulée dans Playwright avec les vrais arbres, numéros remplacés).
En prod le 2026-12-11 : `fams_import --apply` sur la VM avec l'export xlsx du Sheet (même résultat
qu'en local : 2296 PG, 661 rapprochés de niki, 2 comptes trouvés deux fois laissés sans lien).
### Rangement par fam's et modification de l'arbre (2026-12-16)

Demande de Rézal. Dans une même an'ss, `famtree.ts` ne trie plus par bucque : les PG de même
fam's restent côte à côte (groupe placé au barycentre de ses liens, sinon numéro de fam's puis bucque).
Chaque PG de l'arbre peut le corriger : `POST /api/fams/membres` (ajouter un archi : prom's,
fam's au format du tableau, bucque/nom), `PATCH|DELETE /api/fams/membres/<id>`. Seules les fiches
**de son propre arbre** (`service.tree_ids`) : 404 sinon ; une fiche ajoutée ou modifiée qui ne se
rattache pas à l'arbre est refusée (400, annulée). Fiches modifiées = `locked` (gardées par
`fams_import`) ; `FamsMember.added_by` (migration `fams/0002`) = ajoutée dans Kinapp, seule
suppressible par la fam's (celles du tableau : /admin). Pas de blairal modifiable. Front : bouton
« + Ajouter un archi » et « Corriger / Retirer » dans la fiche (`MemberForm`). Pas d'historique des
modifications ni de validation par le bureau : à voir si des abus. Vérifié : 25 tests `fams`, tsc, build ;
pas de capture d'écran faite.

Reste à faire : réimporter quand le tableau change (226 à compléter chaque année) : exporter le
Sheet en xlsx (connecteur Drive), le copier dans `~/kinapp-donnees/` sur la VM (600), `docker cp`
dans le conteneur `api`, essai à blanc puis `--apply`.

## Onglet Machines (2026-12-04)

`machines.rezal.fr` est un CNAME public vers le reverse proxy de la rez (nginx 1.14, IP
publique de la box), qui redirige http → https et relaie vers la VM machines (nginx 1.18,
IP dans la mémoire, joignable en direct depuis le VPN, nom `.kin`). La page est un
`index.php` rendu côté serveur (Semantic UI) : machines A, B, C (« disponible » ou « en
cours, fin vers HHhMM ») et sèche-linge (toujours « ne peut être déterminée »). Aucune API
JSON.

Source réelle (lue sur la machine le 2026-12-04) : c'est un Raspberry Pi (Raspbian 11,
nginx 1.18 + PHP 7.4-fpm, SSH `pi`, site dans `/var/www/html`). Données dans un MySQL
local, base `LavageKIN`, table `transactions (id, id_machine, date)` : une ligne = un
paiement Lydia. `index.php` prend la dernière transaction de chaque machine (1, 2, 3 =
A, B, C) : en cours si `date + 40 min` est dans le futur. Aucun capteur, sèche-linge
jamais suivi. Le PHP formate l'heure avec `g\hi` (12 h sans AM/PM), d'où le bug ci-dessous.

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
  « en cours »/« terminera », « ne peut » → `unknown`).
- Heure de fin : le site l'écrit **sur 12 h sans AM/PM** (« 8h59 » vu à 20h40 = 20h59,
  trouvé par Rézal, vérifié sur la vraie page). `status.end_time` prend h ou h + 12, la
  veille, le jour même ou le lendemain, dans la fenêtre [maintenant − 1 h, maintenant
  + 11 h[ ; `end` = « HH:MM » sur 24 h, `end_passed` si la fin est passée (moins d'1 h).
- Échec réseau, HTTP ≠ 200, ou aucune machine reconnue → 200 avec `available = false`
  et `reason` (`unreachable` / `not_configured`), jamais d'erreur.

**Dépendance au HTML du site** : si la page change (textes, classes `column`), l'onglet
passe en « indisponible ». Les tests (`machines/tests.py`) utilisent une copie fictive de
la page.

C'est la borne de paiement : `~/prog/main.py` (écran LCD, clavier, relais) lit le QR
Lydia, démarre la machine par relais et insère la ligne dans `transactions`. Les 40 min
sont fixes : une machine arrêtée avant ou lancée sans paiement n'est pas vue. Petit bug
du site sans effet pour Kinapp : la couleur d'en-tête de C suit l'état de B.

Reste à faire (optionnel) : lire `LavageKIN.transactions` directement. MariaDB 10.5
n'écoute que sur 127.0.0.1 (vérifié) : il faudrait l'ouvrir au réseau et créer un compte
en SELECT, donc changer la prod. Le HTML donne la même information (heure à la minute
près) : la lecture de la page suffit. Le service « Machines » (lien vers le site, migration `portal/0002`) existe
toujours dans Services.

## Rechargement HelloAsso (2026-12-04)

But de Rézal : recharger son compte Kfet depuis Kinapp, infos du payeur préremplies,
contribution HelloAsso à 0 € d'office.

### Site actuel (hello.rezal.fr, VM helloasso, IP dans la mémoire)

Apache + PHP. `qrcode/qrcode.php` : formulaire montant + PG, envoyé à `qrcode_verif.php`.
Côté Kfet, le crédit est écrit directement dans le MySQL : produit `helloasso` (id 8309,
depuis début novembre 2026, ~670 recharges/mois, surtout 10/20/30 €, montants entiers =
la contribution n'est pas créditée), colonnes `consos.acheteur_helloasso` et
`consos.helloasso_payment_id` (UNIQUE), table `suivi_tresorerie` (paiements HelloAsso
autres que les recharges). Avant, produit « Lydia » (3222).
Des points de sécurité de la VM ont été signalés à Rézal (détail hors du repo public).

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

### Implémenté (2026-12-04, branche `claude/recharge`, PR #5)

Détail, contrat, déploiement pas à pas et doublons de l'historique : `docs/recharge.md`.
- Mécanisme du site (code lu le 2026-12-04) : `qrcode_verif.php` insère une ligne « en
  attente » dans `consos_lydia` (montant négatif) et envoie son id en `metadata.order_ref` ;
  le webhook retrouve cette ligne, insère la conso produit 8309, remplit
  `consos_lydia.transaction_identifier`/`id_consos` et crédite `users.credit`. Le site lit
  ses identifiants HelloAsso et la BDD dans son `config.php` (variables `$conn`, `$ha_*`).
- Kinapp : app `backend/recharge` (`RechargeRequest` avec `order_ref`, `GET/POST
  /api/recharge`, `GET /api/recharge/<uuid>`, commande `recharge_check` = test à blanc), page
  `frontend/src/pages/Recharger.tsx` (nav après Kfet, routes `/recharger/retour|annule|erreur/:id`,
  styles `.rc-*`). Réglages `HELLOASSO_RECHARGE_*`, `KINAPP_PUBLIC_URL` ; URL ou secret vide =
  « pas encore branché » + lien vers hello.rezal.fr. Kinapp n'a ni carte, ni secret HelloAsso,
  n'écrit ni Kfet ni niki ; redirection acceptée seulement vers helloasso.com en https.
  « Crédité » = conso produit 8309, même PG, même montant, après la demande.
- VM : fichier NEUF `deploy/helloasso/www/kinapp/recharge.php` (même logique que
  qrcode_verif.php, PG par id, `payer` prérempli, SQL préparé, modes `dry_run` et `sandbox`
  sans écriture) + config `/etc/kinapp-recharge/config.php` (secret partagé, IP, retours).
- **Pas encore déployé** et PHP jamais exécuté (pas de PHP sur le PC). Préremplissage à
  confirmer en sandbox ou par une recharge réelle de 1 €.
- Corrigé le 2026-12-10 (branche `claude/project-thread-cg34yi`) : l'historique Kfet
  (`kfet/stats.history`) lisait aussi `consos_lydia`, d'où « Rechargement Lydia » +
  « helloasso » pour chaque recharge, et une ligne Lydia dès la demande même sans paiement.
  `consos_lydia` = demandes « en attente » créées par `recharge.php` avant paiement
  (l'`order_ref` dont le webhook a besoin, on la garde) : Kinapp ne la lit plus du tout.
  Rechargement affiché = conso de montant < 0 (produit 8309, avant 3222), seule source
  qui crédite. `dry_run => false` en prod, crédits HelloAsso vérifiés par Rézal.

### Adresse préremplie (2026-12-16, branche `claude/project-thread-h1d9qc`)

Demande de Rézal : tout le monde habite à la même adresse, donc le payeur HelloAsso reçoit
`address`, `zipCode`, `city`, `country` (FRA) en plus du nom et du mail. Réglages `.env`
`HELLOASSO_PAYER_ADDRESS`, `HELLOASSO_PAYER_ZIP_CODE`, `HELLOASSO_PAYER_CITY`,
`HELLOASSO_PAYER_COUNTRY` (vide = rien envoyé ; adresse hors dépôt). `_payer` (views.py) les
envoie, `recharge.php` (`build_payer`) les garde dans le bloc `payer`, la page Recharger les
affiche. **Reste à faire** : régler les 3 variables dans le `.env` de la VM et redéployer
`recharge.php` sur la VM HelloAsso (sinon l'adresse n'est pas préremplie).

## Confidentialité, mentions légales, règles d'usage (2026-12-04)

Minimum RGPD, **à faire relire par le bureau** (pas un avis juridique). Registre :
`docs/registre-traitements.md` (finalités, données, durées, droits, « à compléter »).
- Pages `/confidentialite` et `/mentions-legales` (`frontend/src/pages/Legal.tsx`, styles
  `.lg*`), lisibles sans connexion, liées depuis le login et le profil. Coordonnées via
  `GET /api/legal` (AllowAny) = variables `KINAPP_LEGAL_*` du `.env` (vide = « [… à
  compléter] » en rouge). La phrase sur la visibilité Kfet suit `KFET_SEARCH_SHOW_BALANCE`
  et `KFET_OTHERS_PAGE_ROLES` (par défaut : tout PG connecté voit solde et consos d'un autre).
- Règles d'usage (`TERMS` dans `Legal.tsx`) : écran `TermsGate` tant que
  `Profile.terms_version` ≠ `KINAPP_TERMS_VERSION` (changer la version redemande à tous).
  `POST /api/me/accept-terms`. `GET /api/annuaire` renvoie 403 sans acceptation.
- Suppression : Profil → « Supprimer mon profil Kinapp » → `POST /api/me/delete`
  `{"confirm": true}` : efface le compte Django local, `Profile`, `KfetLink` et les
  sessions ; actus/événements gardés sans auteur, rechargements gardés sans payeur
  (`RechargeRequest.user` passé en SET_NULL, migration `recharge/0002`). Refusé pour un
  superutilisateur. Jamais d'écriture dans niki ni la Kfet : l'annuaire (niki) affiche
  toujours la personne, et « masquer mon numéro » est effacé avec le profil (dit à l'écran).
- Conservation : `manage.py purge_profils [--dry-run] [--days N]` supprime les profils
  sans connexion depuis `KINAPP_RETENTION_DAYS` (365) ; à mettre en cron en prod.

## Mise en prod en Docker (2026-12-04)

Guide pas à pas : `docs/deploiement.md` (VM Proxmox, Docker, nginx/Caddy + Let's Encrypt,
vérifications, sauvegarde, mise à jour, retour arrière). Config uniquement par `.env`,
modèle neutre `.env.production.example` (IP en 192.0.2.x, `example.org`).
- `docker-compose.yml` (projet `kinapp`) : `db` (postgres:17, réseau `internal` sans
  sortie), `migrate` (one-shot, l'API attend `service_completed_successfully`), `api`
  (gunicorn, `backend/docker/gunicorn.conf.py`), `jobs` (`backend/docker/jobs.py` :
  kfet_stats chaque heure si la Kfet est branchée, purge_profils chaque jour), `web`
  (Caddy, seul exposé). Logs json-file 5 × 10 Mo, `restart: unless-stopped`, healthchecks
  (`/api/health` pour l'API, admin Caddy :2019 pour le web).
- Images multi-stage : `backend/Dockerfile` (venv construit à part depuis
  `requirements.lock`, versions exactes ; régénérer le lock après un changement de
  `requirements.txt`), `frontend/Dockerfile` (build Vite puis Caddy, `caddy validate`).
  Point d'entrée `backend/docker/entrypoint.sh` : `serve` / `migrate` / `jobs` / commande.
  Migrations jamais lancées par `serve` sauf `KINAPP_MIGRATE_ON_START=1`.
- Images nommées `${KINAPP_IMAGE_API}:${KINAPP_TAG}` : retour arrière = ancien tag.
- Derrière le reverse proxy de la rez : `SITE_ADDRESS=:80` et `TRUSTED_PROXIES` = IP du
  proxy (sinon Caddy n'en croit pas `X-Forwarded-Proto` et Django refuse le CSRF).
- Django prod : `DJANGO_CSRF_TRUSTED_ORIGINS` vide = `https://<ALLOWED_HOSTS>` ;
  `SECURE_SSL_REDIRECT` (défaut off, fait par le proxy), `DJANGO_HSTS_SECONDS` (défaut 0),
  `X_FRAME_OPTIONS = DENY`, `CONN_MAX_AGE` 60 s, statiques whitenoise compressés.
  `GET /api/health` (sans connexion) ne teste que la base Kinapp.
- Sauvegardes : `deploy/kinapp/backup.sh` (pg_dump custom + tar des media, rotation
  `BACKUP_KEEP_DAYS`), `deploy/kinapp/restore.sh` (sauvegarde de sécurité puis
  remplacement, confirmation « restaurer »).
- CI `.github/workflows/images.yml` : `docker compose config`, démarrage complet de la
  pile avec l'exemple de `.env` (health, front, manifest, statiques, cookie Secure,
  `check --deploy`), build des deux images ; push sur GHCR pour `main` et `v*`.

Pas testé sur le PC de dev (pas d'accès au démon Docker, pas de plugin compose) : build
des images, `docker compose config`, démarrage réel. C'est la CI de la PR qui le vérifie.
Testé en local : réglages de prod avec gunicorn (health, Host refusé, statiques, cookie
CSRF Secure, CSRF accepté derrière https), `entrypoint.sh migrate`, boucle `jobs`.

Reste à faire : créer la VM, remplir le `.env`, DNS + reverse proxy (Rézal), autoriser
l'IP de la VM sur niki (pg_hba) et la Kfet (`GRANT … @'<IP VM>'`), cron de `backup.sh`.

## État du déploiement (2026-12-05)

VM Kinapp créée (Ubuntu 24.04), installée par SSH depuis le PC de dev : disque étendu,
Docker + Compose (réseaux déplacés, le LAN de la rez recoupe les plages par défaut), ufw +
règles `DOCKER-USER` (SSH, 80, 443 depuis le réseau local), dépôt dans `/opt/kinapp`
(`main`, `KINAPP_TAG` = commit), `.env` (600) avec secrets générés sur la VM, pile démarrée,
migrations à jour, `/api/health` OK, `check --deploy` : HSTS et SSL_REDIRECT seulement.
`backup.sh` testé, cron chaque nuit. Depuis les conteneurs : LDAP, page machines, Lise,
HelloAsso joignables. Adresses réelles hors du dépôt.

Site public en HTTPS vérifié (health, front, manifest, admin, CSRF). Le reverse proxy de la
rez visait déjà une ancienne adresse prévue pour Kinapp, sur un autre port que 80 : en
attendant, la VM porte cette adresse en second (fichier netplan
`60-kinapp-adresse-temporaire.yaml`), `HTTP_PORT` du `.env` et le pare-feu suivent le port
du proxy, `TRUSTED_PROXIES` = IP du proxy. Les sorties partent bien de l'adresse principale.

niki et la Kfet autorisent l'IP de la VM et sont branchés (vérifié : comptes niki lus,
`kfet_stats` passe). Côté MySQL Kfet, `RENAME USER` d'un ancien hôte vers l'IP de la VM.

Mise à jour de la prod (procédure suivie à chaque fois, depuis Touille en SSH, clé
`id_ed25519_kinapp`, dossier `/opt/kinapp`) : `deploy/kinapp/backup.sh`, copie du `.env` à côté des
sauvegardes, `git pull`, `KINAPP_TAG` = commit court, `docker compose build`, `docker compose up -d`
(le service `migrate` passe avant l'API), puis `/api/health` en local (`-H "Host: kinapp.rezal.fr"`,
port `HTTP_PORT`) et en public. Les anciennes images restent pour le retour arrière.

Mise à jour du 2026-12-11 : PR #26 à #30 et #18 fusionnées dans `main` (616c4f8, #28 à #30 et #18
fusionnées en local car GitHub voyait un faux conflit, deux bases de fusion ; #17 fermée, reprise
ici), déployées (`KINAPP_TAG=616c4f8`, sauvegarde `2026-12-11_2024` juste avant). Migrations
`content` 0004 à 0009 et `fams.0001` appliquées, health OK, front public = build local, connexion
testée (réponse normale de niki à un faux compte). Sauvegarde
automatique remise le 2026-12-22 (accord de Rézal) : crontab de `rezal`, `15 3 * * *` car la VM est en
UTC (4h15 à Paris l'hiver, 5h15 l'été), journal `/var/backups/kinapp/backup.log`, essayée une fois.

Mise à jour automatique de la PWA (2026-12-11, PR #31, déployée `ba316f9`) : l'appli installée gardait
l'ancien code car la page ouverte en arrière-plan ne se rechargeait jamais. `frontend/src/pwa.ts`
cherche une nouvelle version à chaque retour dans l'appli (visibilité, focus) et recharge la page une
fois quand le nouveau service worker prend la main (pas à la 1re installation, pas de vérification en
tâche de fond pour ne pas couper une saisie). Côté serveur rien à changer (`index.html`, `sw.js`,
manifeste en `no-cache`, `/assets/*` immuable). Les téléphones déjà installés ont l'ancien code :
une dernière fois, fermer l'appli et la rouvrir deux fois.
Corrigé le 2026-12-22 : la nouvelle version restait en attente tant qu'un onglet était ouvert, car
`vite-plugin-pwa` n'active `skipWaiting`/`clientsClaim` que si `injectRegister` est « auto » (ici
`false`). Ils sont maintenant écrits dans `vite.config.ts`.

Reste à faire (côté Rézal) : faire pointer DNS interne et proxy vers l'adresse principale
(même port) puis supprimer le fichier netplan temporaire (`netplan apply`) ;
`KINAPP_LEGAL_CONTACT_EMAIL` (le reste des mentions légales est rempli) ;
`createsuperuser` (facultatif au lancement) ; test de connexion avec un vrai compte et vérifications
de `docs/deploiement.md` §6. Ensuite retirer le droit sudo temporaire
(`/etc/sudoers.d/90-kinapp-install`) et décider du sort de la clé SSH sans phrase de passe
du PC de dev. VAPID (`manage.py vapid_keys`) : après fusion de la PR des notifications.
Recharge : désactivée tant que `recharge.php` n'est pas posé.

À corriger (vu dans le code) : un admin niki reçoit `is_staff` mais aucune permission Django,
donc `/admin` s'ouvre vide pour lui ; seul un superutilisateur peut y modifier quelque chose.

## Retouches esthétiques (2026-12-05)

Branche `claude/retouches-ui`, partie de `claude/deploiement` (PR #7).
- Icône : l'esperluette fournie par Rézal, noire sur fond blanc, dans `frontend/public/`
  (`favicon.ico`, `favicon-96.png`, `pwa-192.png`, `pwa-512.png`, `pwa-512-maskable.png`,
  `apple-touch-icon.png` ; `icon.svg` supprimé). Sert aussi de logo (barre latérale,
  connexion, règles d'usage). Une PWA déjà installée peut garder l'ancienne icône un moment.
- Accueil, « Raccourcis » : tuile fixe « Recharger » (`Home.tsx`, lien interne), suivie des
  services cochés « raccourci » dans /admin. Migration `portal/0004` décoche Kfet et
  Machines (les tuiles restent dans Services, l'onglet Machines aussi). `ServiceTile` ouvre
  dans le même onglet une URL qui commence par « / ».
- Signature « Usiné par Clio XLVI-77 KIN225 » : `.credit` dans `Layout.tsx`, en bas de
  chaque page connectée (pas sur la connexion).
- Corrigé : connecté, les pages Confidentialité et Mentions légales étaient écrasées sur
  14 px (classe `.lg` en double avec la légende de Services) ; Legal utilise `.lgl`.

Vérifié : build, 78 tests, captures mobile et ordi en mode mock. Branche poussée. Reste à faire :
ouvrir la PR (cible `claude/deploiement`), appliquer `migrate` là où Kinapp tourne.

## Recharger : recherche d'un PG d'abord (2026-12-05)

Page `Recharger.tsx` réorganisée en 3 étapes : 1. Qui recharger ? (champ de recherche PG
toujours affiché, réutilise `SearchPg` et `GET /api/kfet/search` de l'onglet Kfet, + bouton
« Mon compte » si la fiche Kfet est reliée ; plus de présélection ni de « Changer » caché),
2. Combien ? (présélections + montant libre), 3. Paiement HelloAsso (payeur = utilisateur
connecté, prérempli ; rappel contribution à 0 €). Backend inchangé.
Préremplissage : seul le **payeur** (nom, prénom, mail) peut l'être, jamais le montant de
la contribution. Le montant et le PG crédité passent par `metadata.order_ref` (VM).
Le blocage réel reste le déploiement de `recharge.php` sur la VM HelloAsso
(`docs/recharge.md`) : tant que `HELLOASSO_RECHARGE_URL` est vide, la page renvoie vers
hello.rezal.fr.

## Salut de l'accueil (2026-12-05)

`Home.tsx` affiche « Sal's <bucque> » (un seul s) si la prom's du profil est la plus récente
(1res années, aujourd'hui 226), « Sal'ss <bucque> » sinon. « Plus récente » = `proms_choices[0]`
de `/api/me` (année en cours − 1800, `accounts/views.py`), donc juste d'une année à l'autre sans
valeur codée. Repli : bucque, sinon prénom, sinon nom affiché ; prom's vide = « Sal'ss ».

## Kfet sur l'accueil (2026-12-05, revu)

Kfet n'était plus dans la barre de navigation (`Layout.tsx`, y revient le 2026-12-11) : entrée pleine largeur
`.kfet-wide` en haut de l'accueil (`Home.tsx`, avant `.home-cols`), qui mène à `/kfet`
(page et URL inchangées). Reste à faire : rien.

Revu : la tuile Kfet `.kfet-wide` est maintenant dans la colonne `aside` de l'accueil, juste sous la carte « Prochain événement ». La tuile fixe « Recharger » est retirée des Raccourcis (l'onglet/la page `/recharger` restent). Conflit probable dans `Home.tsx` avec le thread « Informations » (actus).

## Informations et notifications push (2026-12-05)

Choix de Rézal : « Actualités » devient **Informations**. Modèle `content.News` gardé (même
table, API `/api/news`), verbose « information ». `title` = objet, `body` = message.
- Affichage façon WhatsApp (`components/InfoCard.tsx`) : `Prénom Nom "Bucque Fams"` (champ
  `author.line`, `notifs.push.author_line`), puis `[Objet]`, puis le message.
- Accueil : seulement les infos **épinglées** (`news?pinned=1`) + lien « Toutes les infos ».
  Page `/infos` (`pages/Infos.tsx`, nav après Accueil) : épinglées en haut, repliées (objet +
  auteur, `<details>`), puis les autres (77 dernières). `?i=<id>` (lien des notifs) la déroule.
  Filtres : plus tard, selon les demandes.
- Épinglage = `pinned_until` (remplace le booléen `pinned`, migration `content/0003`) : 7 jours
  max (`KINAPP_INFO_PIN_MAX_DAYS`), date de fin choisie par l'auteur possible, renouvelable
  (`pinned: true` relance 7 j). API : `pinned` en lecture = épinglée maintenant.
- Droits (réglables dans le `.env`, rôles Kinapp) : `KINAPP_INFO_PUBLISHER_ROLES` et
  `KINAPP_INFO_PINNER_ROLES`, par défaut admin, zio, zikfet, comm. Rézal ajoutera d'autres rôles
  publiants (groupes LDAP à créer) : ajouter le groupe dans `LDAP_GROUP_ROLE_MAP` puis le rôle
  dans `KINAPP_INFO_PUBLISHER_ROLES`. `/api/me` : `can_post_info`, `can_pin_info`.
  Événements de l'agenda : `PUBLISHER_ROLES` = comm, admin, zikfet, zio (ZiKfet ajoutée).
- Notifications (app `backend/notifs`, `pywebpush`) : chaque info publiée notifie les PG
  réglés sur « toutes » ; une info épinglée (à la publication, ou épinglée plus tard, au plus
  1 fois / 24 h) notifie aussi « seulement les épinglées », titre `📌 [Objet]`, Urgency high,
  reste à l'écran (`requireInteraction`). Jamais l'auteur. Une modif de texte ne renotifie pas.
  Envoi après commit dans un fil (8 en parallèle), abonnements 404/410 supprimés.
- `PushSubscription` (user CASCADE, endpoint unique, p256dh, auth), 10 appareils max par PG.
  `Profile.notif_level` = all (défaut) / pinned / none (migration `accounts/0009`).
  API : `GET push/config`, `POST push/subscribe`, `POST push/unsubscribe`, `POST push/test`
  (1/min). **Sécurité** : le serveur POSTe vers l'endpoint fourni par le navigateur, donc seuls
  https + services push connus (`PUSH_ALLOWED_HOSTS` : FCM, Apple, Mozilla, Windows), sans
  redirection.
- Front : `public/push-sw.js` (chargé par le SW via `workbox.importScripts`), `src/push.ts`,
  `components/NotifPrompt.tsx` (dans `Layout`) : fenêtre « Active les notifications » à la
  première ouverture (le navigateur impose la demande ; « Plus tard » = redemandé 3 j après) ;
  iPhone hors écran d'accueil = bandeau explicatif (push seulement en PWA installée, iOS 16.4+).
  Si l'autorisation est déjà donnée, l'abonnement est réenregistré à chaque ouverture.
  Profil → Notifications : Toutes / Épinglées / Aucune, Activer / Couper sur cet appareil, Essayer.
- Clés VAPID **uniquement dans le `.env`** : `manage.py vapid_keys` (une seule fois, changer de
  clés désabonne tout le monde), `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`.
  Vide = notifications désactivées. Https obligatoire en prod.
- RGPD : registre et page Confidentialité mis à jour (abonnements = données perso, services
  push hors UE, contenu chiffré de bout en bout).
- Barre du bas : revue le 2026-12-11, voir « Barre du bas réduite ».

Vérifié : 109 tests backend (dont chiffrement réel avec les clés générées, sans envoi),
build, captures mobile et ordi. **Pas testé** : réception réelle d'une notification (Chromium
headless ne gère pas le push) ; à tester en prod avec Profil → « Essayer », sur Android et
sur iPhone (appli installée). Sur mobile l'accueil empile encore les infos épinglées sous
« Prochain événement » et « Raccourcis » (`home-cols` en column-reverse) : à régler avec la
réorganisation de l'accueil.
Reste à faire : générer les clés VAPID sur la VM, liste des rôles publiants (Rézal).

### Audiences « Publier pour » (2026-12-11, branche `claude/infos-audiences`)

**Remplacé le 2026-12-16 par les rôles de publication** (section suivante) : les champs
`publisher_groups`, `open_to_publishers`, `members_can_publish` et les réglages
`KINAPP_INFO_PUBLISHER_ROLES` / `KINAPP_INFO_PINNER_ROLES` ne décident plus rien.

Demande de Rézal : un entonnoir, plus le rôle est élevé, plus on diffuse large. Étape 1 faite.
- Modèle `content.Audience` (/admin, « audiences des informations ») : `key`, `label`, `kind`
  (`proms` = prom's lue dans `Profile.effective_proms` via `directory.proms_numbers`, « Bo225 »
  et « 225/226 » comptent ; `group` = membres d'un groupe LDAP), `value` (« 225 » ou
  « team_cercle »), `publisher_groups` (groupes LDAP qui y publient, virgules, casse ignorée),
  `members_can_publish` (membres du groupe publient pour lui, **éteint partout**), `active`, `order`.
  Migration `content/0005` crée 225, 226, Cercle (`team_cercle`), publiables par `zt_cercle`
  (ZiO), `ViziO`, `MT`, `Com_int` (noms vérifiés dans le LDAP le 2026-12-11). `content/0006`
  ajoute `team_rezal` aux publieurs de 225 et 226 (pas du Cercle), demande de Rézal.
- `News.audiences` (M2M, `content/0004`) : vide = tout le monde (droits d'avant inchangés :
  `KINAPP_INFO_PUBLISHER_ROLES`). Sinon seuls les membres d'une des audiences **et l'auteur**
  voient l'info (liste, accueil, détail, modif : 404 pour les autres, admins compris) et
  reçoivent la notif (`notifs.push.recipients` → `audiences.filter_recipients`). 225 + 226 = bi-prom's.
- `content/audiences.py` : groupes LDAP lus **en direct** (une recherche pour tous les groupes,
  cache 5 min, copie de secours 3 j ; membres hors `LDAP_USER_BASE` ignorés, ex. `cn=admin`),
  donc pas besoin de reconnexion ni de toucher à `LDAP_GROUP_ROLE_MAP`/.env.
- API : `audiences` en écriture = liste de clés (multipart : `audiences=` vide = tout le monde),
  en lecture `[{key,label}]`. Refus 400 si audience non autorisée ; un PG sans droit « tout le
  monde » doit en cocher une. `/api/me` : `info_audiences`, `can_post_info_everyone`,
  `can_post_info` = l'un ou l'autre. Front : fieldset « Publier pour » dans `Publish.tsx`,
  ligne « Pour : … » sur les cartes (`InfoCard.AudienceLine`).
- Corrigé au passage : en multipart, `pinned` absent valait False et bloquait toute info d'un
  PG qui ne peut pas épingler (`OptionalBooleanField`). Les publieurs par audience seuls n'épinglent pas.

Membres de boquette (BB, B²…) qui publient pour la leur = cocher `members_can_publish`. Rien à coder.
Reste à faire : `migrate` en prod ; retirer les anciens membres de `zt_cercle` (7 membres).

### Zidents de boquette : infos et événements pour leur boquette (2026-12-11, même branche)

Demande de Rézal : chaque Zt de boquette publie une info **ou un événement d'agenda** visible
des seuls membres de sa boquette (ex. Zt Elec pour `team_elec`) ; s'il ne coche rien, visible
par lui seul. Le LDAP ne distingue pas les Zt des membres : choix retenu, **sans écriture dans
niki/LDAP**, une liste de logins dans chaque audience.
- `Audience.publisher_users` (logins niki, virgules, casse ignorée ; /admin) : ces PG publient
  pour l'audience (`audiences.can_publish_to`). Une audience `group` par boquette (`team_<club>`).
- `manage.py zt_boquettes <kifekoi.xlsx> [--apply]` (essai à blanc par défaut) : lit INSTITUTIONS,
  BOQUETTES, PASSASS (club toutes les 4 colonnes : rôle, nom, kgib's, tél), garde les rôles qui
  commencent par Zt/Zte/Vzt (sous-rôles compris : « Zt Forum », « Zte Sound »), rapproche le nom
  des comptes niki (accents/casse ignorés), sinon le tél. (seulement s'il n'est qu'à une personne
  dans le Kifekoi et que le nom ressemble), crée/complète l'audience du groupe LDAP (`team_<slug>`,
  alias `guinche`, `phot_ss` ; l'audience Cercle existante est réutilisée) et **remplace** ses
  `publisher_users`. Lecteur xlsx en stdlib (pas d'openpyxl). Le Kifekoi ne va jamais dans le dépôt.
  Essai à blanc du 2026-12-11 sur le Kifekoi KIN225 : 39 audiences, 20 Zidents sans compte niki
  reconnu (listés par la commande, à ajouter à la main dans /admin) ; 4 boquettes sans Zt reconnu.
- `only_author` (News et Event, `content/0007`) : rien de coché par un PG sans droit « tout le
  monde » = visible par l'auteur seul, aucune notif (`push.recipients`). Avant, c'était un refus 400.
  Décocher toutes les cases en modif rend aussi privé. Un PG avec le droit « tout le monde » : rien
  de coché = tout le monde, comme avant.
- Événements : `Event.audiences` + `only_author`, même logique que les infos (`AudiencesMixin` dans
  `serializers.py`, filtre `audiences.visible_q` pour liste, détail, `events/next`). Droit « tout le
  monde » des événements = `PUBLISHER_ROLES` ; sinon une audience publiable suffit
  (`permissions.can_post_any_event`). Mêmes audiences que les infos.
- Prom's ouvertes à tous (demande de Rézal) : `Audience.open_to_publishers` (`content/0008`, coché
  sur 224, 225, 226 ; audience **224 créée**, 99 PG dans l'annuaire). Tout PG qui publie déjà
  quelque chose (rôle infos/événements « tout le monde », ou une audience non ouverte : Zt, Cercle…)
  peut cibler ces prom's (`audiences._is_publisher`). Prom's suivante : ajouter l'audience dans
  /admin en cochant « ouverte à tous les publieurs ».
- Cercle et Rézal sont **deux entités séparées** : team_rezal (admins Kinapp) ne publie pas pour
  le Cercle et ne lit pas ses publications, **/admin compris** (`admin.AudienceFilteredAdmin`
  filtre infos et événements avec `visible_q`). Seule porte restante : un admin peut modifier les
  audiences dans /admin. Au 2026-12-11, 2 membres de team_rezal sont aussi dans zt_cercle
  (anciens membres à retirer dans niki, sinon ils publient pour le Cercle).
- `/api/me` : `can_publish` = événement pour tout le monde ou pour une audience,
  `can_publish_everyone` ; `info_audiences` sert aux deux formulaires. Front : `AudienceBox` et
  `useTargets` partagés dans `Publish.tsx`, « Pour : … » / « Visible par toi seul » dans `EventRow`
  et `InfoCard`, « · toi seul » dans Mes publications.
En prod le 2026-12-11 (PR #27 et #28) : `zt_boquettes --apply` sur la VM avec le Kifekoi KIN225,
39 audiences enregistrées, 20 Zidents sans compte niki reconnu (liste dans la sortie de la commande).
Reste à faire (Rézal) : compléter dans /admin les Zidents non reconnus (ou un fichier
`--corrections`, hors dépôt) ; trancher les sous-rôles (« Zt Muscu », « Zte Sound »…) qui ne doivent
pas publier ; relancer la commande à chaque nouveau Kifekoi (copie dans `~/kinapp-donnees/` sur la VM).

### Rôles de publication, propositions et validation (2026-12-16, branche `claude/project-thread-mtwdqt`)

Demande de Rézal : gérer dans /admin qui publie dans quel canal, rôles personnalisables façon
Discord (publier, accepter des propositions, rien) ; Com int publie et retire pour tout le monde ;
un Zt publie pour son association et **propose** aux prom's (validé par Com int) ; « Mes droits »
affiche les associations du PG et son rôle dans chacune.
- Modèles (`content/models.py`, migration `content/0010`) : `Audience` = « canal de publication »
  (garde `publisher_users` = Zidents du Kifekoi) ; `PublishRole` (membres : groupes LDAP, logins,
  rôles Kinapp, « tous les Zidents », « tous les PG » ; `can_pin` = épingle à l'accueil) ;
  `RoleRight` (cible : Tout le monde, Toutes les prom's, Son association = là où il est Zident,
  Ses associations = là où il est membre, ou un canal précis ; niveau `Level` : aucun < proposer <
  publier < valider). Un PG garde le plus fort de ses rôles ; dans un rôle, un droit sur un canal
  précis **remplace** les droits généraux (ex. « Toutes les prom's : publier » + « 226 : aucun »).
  Mêmes droits pour infos et événements. Rien n'est écrit dans niki/LDAP ; groupes lus en direct.
- Calcul : `content/rights.py` (`rights_for(user)`, gardé le temps d'une requête, remis à zéro
  par `request_started`) ; `accounts.roles.can_publish/can_post_info/can_pin_info` en dépendent.
- Migration 0010 reprend l'existant : « Bureau et admins » (rôles Kinapp des anciens réglages :
  tout le monde + prom's = publier, épingle), « Com int » (groupe Com_int : tout le monde + prom's
  = valider), « Groupe <g> » pour chaque ancien groupe publieur (zt_cercle, ViziO, MT → Cercle +
  224-226 ; team_rezal → 224-226), « Zidents » (son association = publier, prom's et tout le monde
  = proposer), « Membres <canal> » si `members_can_publish` était coché. Retour arrière possible.
  **Changement voulu** : un Zt ne publie plus directement pour une prom's, il propose.
- Propositions : `News`/`Event` ont `status` (published / pending / refused), `reviewed_by`,
  `reviewed_at`, `review_note`. Un canal coché où l'auteur n'a que « proposer » met **toute** la
  publication en attente. En attente ou refusée = visible de l'auteur (`?mine=1`, détail) et des
  valideurs seulement, absente du fil, de l'agenda et de `events/next`. Valideur = droit
  « valider » sur **chacun** des canaux qui attendent (`rights.can_review`). API : `?review=1`
  (file d'attente), `POST news|events/<id>/review {"decision": "accept"|"refuse", "note"}`.
  Un auteur qui modifie une proposition refusée la repropose ; s'il retire le canal à valider,
  elle est publiée. `audiences: ["tous"]` = tout le monde explicitement (proposition possible).
- Modération : droit « valider » sur un canal de la publication = modifier/retirer celle des
  autres (Com int retire les infos pour tous ; ne voit toujours pas celles du Cercle).
- Notifs : info publiée seulement à l'acceptation (`push.recipients` ignore les non publiées) ;
  « 📝 … à valider » aux valideurs (`push.schedule_review`) ; ✅/❌ à l'auteur (`schedule_decision`).
- `/api/me` : `info_audiences` avec `mode` (publish/propose), `everyone_mode`, `can_review`,
  `publish_roles`, `associations` ([{label, role: Zident|Membre, level}]), `channel_rights`,
  `other_groups` (groupes LDAP sans canal : Com_int…).
- /admin « Infos et agenda » : Rôles de publication (droits en ligne, colonne résumé, bouton
  « Vérifier les droits d'un PG » = `/admin/content/publishrole/verifier/?login=`), Canaux (droits
  précis des rôles en ligne). Le rôle Kinapp `rezal` reçoit le groupe Django « Droits de
  publication » (`roles.ADMIN_GROUPS`, désormais une liste, specs « appli » ou « appli.modèle ») :
  team_rezal peut donc modifier tous les rôles, y compris se donner le Cercle (même porte qu'avant).
- Front : `Publish.tsx` (cases « proposition », bouton « Proposer », bloc « À valider » en tête
  `#a-valider` avec Accepter / Refuser + motif, état dans Mes publications), `Profile.tsx`
  (`MyRights` : rôles, associations, où je peux publier), `InfoCard` (« Retirer » pour un valideur
  sur l'info d'un autre, page Infos). Styles en fin de `styles.css`.
Vérifié : 185 tests (13 nouveaux dans `ProposalTests`), migration aller/retour sur SQLite avec des
anciens champs remplis, `tsc`, build, captures mobile (API réelle, groupes LDAP simulés) et /admin.
Reste à faire : `migrate` en prod (à la mise à jour) puis relire les rôles dans /admin avec Rézal ;
le rôle exact dans l'association (Trez, Vzt…) n'est pas stocké (seulement Zident / Membre :
`zt_boquettes` ne garde que les logins des Zt) ; notifications des propositions pas testées en
vrai (push headless impossible).

## Fam's libre dans le profil (2026-12-05)

Le champ Fam's du Profil accepte tout texte imprimable de 20 caractères max (« XLVI-77 »,
« 129μ16 », « 46 bis »), plus seulement un nombre. `custom_fams` passe à 20 (migration
`accounts/0010`, renumérotée à la fusion : `0009` = réglage des notifications), contrôle côté serveur = pas de caractères de contrôle (`validate_field`),
affichage échappé par React. Prom's reste un menu 2XX. Dans l'annuaire, le tri par fam's
place les valeurs non numériques en fin de liste. Reste à faire : rien.

## Onglet Photos (NAS Synology), 2026-12-06

Étude de faisabilité (Claude Doc « Galerie photos du NAS ») puis code, branche
`claude/project-thread-heg5n4`. Détail et mise en place : `docs/photos.md`.
- NAS : Synology RS2416+, DSM 7.2.2. **Pas de Synology Photos** : un dossier d'équipe
  Synology Drive par groupe LDAP (`/volume1/drive <groupe>`). Les photos sont dans
  `drive photss` (190 Go, ~19 500 jpg, albums = dossiers sous `Prom'ss/`, `Drive 225/`,
  `Team/`). À ne pas publier : `#recycle`, `Transfert Drive 225` (archives brutes).
  Le service d'accueil des utilisateurs n'est pas activé (pas de clé SSH possible) et
  Rézal n'administre pas le NAS : on n'y change rien.
- App `backend/photos` : `Album` (dossier, caché par défaut, publié dans /admin), `Photo`
  (index, `hidden`), `RemovalRequest`. `nas.py` = client File Station (Auth, List,
  Download seulement ; empreinte du certificat `NAS_PHOTOS_FINGERPRINT`). `index.py` +
  commande `photos_index` (`--list` = test sans écriture) dans `jobs` chaque heure, ou dans la
  minute après le bouton « Actualiser maintenant » de l'admin Albums (fichier `.actualiser` du cache).
  Miniatures WebP 400/1600 px sans EXIF dans `PHOTOS_CACHE_DIR` (`/data/photos`, disque à
  part via `PHOTOS_CACHE_HOST`), servies par Caddy après contrôle Django (`X-Accel-Redirect`).
- Front : onglet Photos (nav après Agenda), `pages/Photos.tsx` : albums, grille par pages de
  60 au défilement, vue en grand (balayage, flèches), télécharger l'original (limité par
  jour), « Demander le retrait » (masquée tout de suite). Styles `.ph-*`.
- Sécurité (compte volé) : limites par PG et par jour (8000 miniatures, 1500 en grand, 50
  originaux ; admins exemptés), dépassement = 429 + `QuotaAlert` dans l'admin. Connexion :
  verrou par identifiant après `KINAPP_LOGIN_MAX_FAILURES` (5) échecs pendant
  `KINAPP_LOGIN_LOCK_MINUTES` (15), en plus de la limite par IP. Compteurs dans le cache
  `shared` (DatabaseCache, table `kinapp_cache`, `createcachetable` lancé par `entrypoint.sh
  migrate`).
- RGPD : Confidentialité, registre et règles d'usage complétés (photos) ;
  `KINAPP_TERMS_VERSION` passé à `2026-12-photos` (tout le monde réaccepte).

En prod depuis le 2026-12-06 (compte NAS, 2e disque `/srv/kinapp-photos`, `.env` faits ;
connexion et Download en POST vérifiés ; 31 albums trouvés, « P2 Blackout » publié pour le
test : 365 photos, ~180 Ko par photo, ~0,5 s par photo). Droits /admin : rôle `rezal`
(`team_rezal=admin|rezal` dans `LDAP_GROUP_ROLE_MAP`) → groupe Django « Gestion des photos »
(toutes les permissions de l'app photos), ajouté ou retiré à chaque connexion
(`accounts/backends.sync_admin_groups`, `roles.ADMIN_GROUPS`). Reste à faire : choix des albums par Rézal,
bureau : relire le volet droit à l'image.

### Les phot'ss gèrent l'onglet (2026-12-16, branche `claude/project-thread-ufgi40`)

Demande de Rézal : phot'ss modifie l'onglet, fait des dossiers et choisit quelle prom's voit quoi.
Détail dans `docs/photos.md` (« Gestion par les phot'ss »).
- Qui : groupe LDAP `phot_ss` (`PHOTOS_MANAGER_GROUPS`, lu en direct via `content.audiences.user_groups`,
  pas de reconnexion), plus rôles admin/rezal et superutilisateurs (`photos/access.can_manage`).
- `photos.Folder` (titre, `parent`, `order`) : dossiers **Kinapp** pour ranger les albums, rien sur le
  NAS. `Album.folder`, `Album.proms` (« 225,224 », vide = tout le monde, futures prom's comprises),
  `RemovalRequest.handled_by` (migration `photos/0003`). Albums toujours = dossiers du NAS.
- Visibilité (`access.album_visible`) : publié + prom's du profil (`audiences.user_proms`) dans la
  liste ; appliquée à la liste, l'album, les images, l'original et le retrait (404). Dossier montré
  s'il contient un album visible (compté dans chaque parent). Les gestionnaires voient tout,
  y compris les photos masquées et les albums non publiés.
- API `photos/gestion…` (`photos/manage.py`) : vue d'ensemble, dossiers (POST/PATCH/DELETE : le
  contenu remonte d'un cran, pas de dossier dans lui-même), album (PATCH titre/date/dossier/publié/
  prom's/couverture ; publier demande une actualisation), photos de l'album par 120, photo (masquer ;
  remettre = refus du retrait en cours), retraits (sans le nom du demandeur), actualiser.
  `/api/photos/albums` renvoie aussi `folders` et `can_manage` (et `proms` des albums aux gestionnaires).
- Front : `Photos.tsx` (dossiers en tuiles, fil d'Ariane, route `/photos/dossier/:fid`, bouton
  « Gérer »), `PhotosManage.tsx` (`/photos/gestion`, `/photos/gestion/:id`), styles `.ph-folder*`, `.pm-*`.
- Repris au passage : le verrou « une seule passe d'indexation à la fois » (469f122, resté sur la
  branche heg5n4, jamais fusionné).
Vérifié : 7 tests `GestionTests` (181 au total), `tsc`, build, captures iPhone (données fictives).
Reste à faire : `migrate` en prod ; vérifier que les bonnes personnes sont dans `phot_ss` (anciens
membres ?) ; régler la visibilité des albums cachés le 2026-12-06 (avant septembre) au lieu de tout cacher.
Plus tard si demandé : envoyer des photos depuis Kinapp (il faudrait un compte NAS en écriture).

## Onglet Drive et éditeur de documents (2026-12-20, branche `claude/project-thread-6wegj2`)

Demande de Rézal (2026-12-16) : drive.rezal.fr (DSM) est délaissé ; onglet Drive dans Kinapp où
chacun accède, avec son compte LDAP, aux dossiers d'équipe que le NAS lui ouvre, et modifie les
documents en ligne façon Google Docs. Détail, sécurité et mise en place : `docs/drive.md`.
- **Session NAS du PG**, aucun compte NAS à pouvoirs : le mot de passe est redemandé dans l'onglet,
  vérifié d'abord contre niki (un faux ne part jamais au NAS : le blocage d'IP de DSM couperait
  Drive et Photos pour tous ; disjoncteur 30 min sur un 407), puis session File Station ouverte avec
  le login niki tel quel ; seul le `sid` est gardé, chiffré (`DriveSession`, 7 j). Droits = ceux du NAS.
  Essai du 2026-12-20 sur la VM : login + mot de passe niki OK, pas d'OTP, File Station autorisé.
- V1 (choix de Rézal, 2026-12-20) : parcourir, miniatures, télécharger (pièce jointe, CSP sandbox),
  chercher, déposer (jamais d'écrasement, « nom (2).ext », 95 Mo), nouveau dossier. Renommer,
  déplacer, supprimer : sur drive.rezal.fr (gardé tel quel). Aucun changement sur le NAS.
- `backend/drive/` (nas, session, secret, quota, paths, views, office, signals), migration `drive/0001`.
  Front `pages/Drive.tsx` (`/drive`), `pages/DriveDoc.tsx` (`/drive/doc?p=`), tuile « Drive » en tête
  de Services, l'ancienne tuile drive.rezal.fr renommée « Drive Synology ».
- Éditeur : **ONLYOFFICE Docs 10.0** (Community), service compose `office` sous le profil `office`
  (`COMPOSE_PROFILES=office`, réseau interne seulement, +4 Go de RAM), servi par Caddy sous `/office`
  (`X-Forwarded-Host {hostport}/office`, `X-Frame-Options SAMEORIGIN` là seulement ; le SW de la PWA
  exclut `/office/`). Config signée JWT (`ONLYOFFICE_JWT_SECRET`) ; le fichier est lu et réenregistré
  avec la session NAS de l'éditeur ; callback téléchargé à l'adresse interne seulement ; fichier
  changé sur le NAS entre-temps = version éditée enregistrée à côté. docx/xlsx/pptx modifiables,
  le reste en lecture. L'éditeur « mobile » d'ONLYOFFICE est en lecture seule en Community :
  Kinapp envoie toujours le type « desktop » (marche au doigt, petit sur téléphone).
- RGPD : registre et page Confidentialité complétés (Drive, jeton chiffré, éditeur local).
Vérifié : 26 tests `drive` (232 au total), `tsc`, build, essai complet en local (faux NAS, vrai
conteneur ONLYOFFICE, Caddy du dépôt, Playwright ordi et iPhone : dépôt, édition d'un docx
réenregistrée sur le NAS).
Reste à faire (Rézal) : fusionner, +4 Go de RAM à la VM, `.env` (`COMPOSE_PROFILES`,
`ONLYOFFICE_INTERNAL_URL`, `ONLYOFFICE_JWT_SECRET`), WebSockets et `client_max_body_size 100m` sur
le nginx de la rez, essai réel. V2 si demandé : renommer/déplacer/supprimer, double authentification.
Correctif après le 1er essai réel (2026-12-20) : chaque dépôt déconnectait le PG du Drive. DSM lit le
`_sid` d'un `SYNO.FileStation.Upload` dans l'adresse, pas dans le formulaire multipart (sinon 119) ;
`nas.upload` le met dans l'URL (le faux NAS des tests fait pareil). Les enregistrements de l'éditeur
passaient par le même envoi. `with_nas` ne déconnecte plus sur un 119 si une lecture légère
(`list_share`) prouve que le jeton marche (502 à la place). Fichiers à macros et modèles (xlsm, xlsb,
xltx, docm, pptm, ppsx…) ouverts en lecture dans l'éditeur.

## Groupes LDAP des clubs (Kifekoi KIN225, 2026-12-11)

**Les groupes LDAP sont gérés par niki**, pas à la main : `appuser/models.py` de niki a un
modèle `Groupe` (table qui prolonge `auth_group`) dont le `post_save` crée le `LdapGroup`
(`groupOfNames`, `description` = pk Django, membre par défaut `cn=admin,dc=rezal,dc=fr`), et
un signal `m2m_changed` sur les groupes d'un utilisateur qui le retire de **tous** les groupes
LDAP puis le remet dans ses groupes niki (un groupe ajouté seulement dans le LDAP serait perdu ;
un `auth_group` créé sans passer par `Groupe` fait planter tout ajout). Pour attribuer un
groupe : menu « Groupes » de la fiche utilisateur dans l'admin niki. Niki tourne avec le
python système (`/usr/bin/python3`, pas le `venv` du dossier), `manage.py shell` dans `~/niki`.
Le LDAP n'est joignable en SSH que via la console web Proxmox (hôte « archi », réseau 192.168).

Fait à partir du Kifekoi KIN225 (Excel de Rézal, hors dépôt) par un script `manage.py shell`
sur niki (essai à blanc puis application) : 53 groupes créés (`team_<club>` pour chaque
institution, boquette et passa'ss, ex. `team_cercle`, `team_hentai`, `team_ultra`, plus
`Com_int`), 343 ajouts. Groupes existants complétés : `team_kfet`, `guinche`, `team_elec`,
`phot_ss`, `team_rezal` (rôle admin dans Kinapp), `zt_cercle` (rôle zio : seulement Zte et
Vzt du Cercle ; le bureau complet est dans `team_cercle`). Personne n'a été retiré des
anciens groupes (membres de l'an dernier toujours là). 16 personnes du Kifekoi n'ont pas de
compte niki : Rézal les ajoutera à la main dans niki quand elles en auront un (liste et
groupes dans les fichiers du projet, `ldap-roles/`). 13 personnes ont deux comptes niki :
les deux sont dans les groupes.

Reste à faire : retirer les anciens membres des groupes à droits (`team_rezal`, `team_kfet`,
`zt_cercle`) ; éventuels groupes de responsables `zt_<club>` ; nouveaux groupes à mapper dans
`LDAP_GROUP_ROLE_MAP` s'ils doivent donner des droits Kinapp (rôles relus à la connexion).

## Dev local sur le PC de Rézal (2026-12-11)
`~/kinapp` sur `main`. Dev sans Docker : venv `backend/.venv`, base Kinapp locale SQLite.
`.env.prod` = copie du .env de prod (ignoré via `.git/info/exclude`). Le `.env` de dev (600)
en reprend niki (`kinapp_ro`, auth niki/db), la Kfet (`kinapp_ro`), le LDAP et les machines,
mais avec `DJANGO_DEBUG=true`, `ALLOWED_HOSTS=localhost,127.0.0.1` et une clé propre au dev.
Lecture seule garantie : NikiRouter écrit toujours sur `default`, pas de SQL d'écriture,
recharge HelloAsso non configurée. Nécessite le VPN. Lancer : `cd backend && .venv/bin/python
manage.py runserver 7746` et `cd frontend && npm run dev` (http://localhost:4677).

## Barre du bas réduite, plus de rouge (2026-12-11)

Demande de Rézal, branche `claude/barre-du-bas`.
- Barre (`Layout.tsx`, mobile en bas et ordi à gauche) : Infos, Agenda, Accueil, Kfet, Services,
  plus **Publication** (`/publier`) si `can_publish` ou `can_post_info` (rôles LDAP). 5 ou 6
  entrées sans défilement ; `data-count` sur `.nav` règle la taille des icônes (`--ico` 26 px,
  23 px à 6) et des libellés. Le balayage suit cet ordre.
- Services (`pages/Services.tsx`) : tuiles internes `SERVICE_PAGES` en tête (Photos, C'vis,
  Recharger, Machines, Annuaire), puis « Liens » = services de /admin (un service dont l'URL est
  une de ces pages est masqué pour éviter le doublon). Ces pages comptent comme l'onglet Services
  (onglet actif, balayage). La tuile Kfet de l'accueil reste.
- Rouge retiré des bords et accents : `theme-color` (barre d'état / bords du navigateur et de la
  PWA) = couleur du fond, `#ffffff` en clair, `#10191e` en sombre (`index.html`, media
  queries ; manifest `theme_color` `#ffffff`). Onglet actif, pastille profil, info épinglée,
  carte « complète ton profil », recharge, machine en cours, cloche : `var(--ink)` (noir en
  clair, blanc en sombre). Gardé en rouge car porteur de sens : erreurs, contrôles et ligne
  « maintenant » de l'agenda, solde négatif, rupture de stock, boutons de suppression, barres
  des stats Kfet.
Une PWA installée peut garder l'ancienne couleur de manifest jusqu'à sa mise à jour.

## Îlots « Complète ton profil » et identifiant Lise (2026-12-11)

PR #28, en prod le 2026-12-11. `components/ProfileNudge.tsx`,
placé en tête de `.main` dans `Layout.tsx`, styles `.island` en fin de `styles.css`.
- Îlot sombre (`var(--ink)`, donc inversé en thème sombre), collé en haut pendant le défilement,
  laissant la place à la pastille du profil sur mobile, centré sur ordi. Affiché tant que bucque,
  fam's, prom's ou kgib's est vide (`missingFields`, valeurs effectives de `/api/me` : niki/Kfet
  comptent). Liste ce qui manque, mène à `/profil#mes-infos`. **Pas de bouton fermer** : il
  disparaît dès l'enregistrement (`updateMe` rafraîchit `me`). Sur le Profil, il reste comme rappel.
- Sinon, si `lise_id` est vide : îlot clair refermable « Tes cours dans l'Agenda » → `/profil#mes-cours`.
  Jamais les 2 premiers jours (`localStorage kinapp-lise-first`), puis au plus tous les 5 jours
  après « × » ou un clic (`kinapp-lise-later`). Pas sur la page Profil.
- Le Profil défile jusqu'à l'ancre du hash (`.anchor` = scroll-margin sous l'îlot). La carte
  « Renseigne ton kgib's » de l'accueil (`.nudge`) est supprimée, l'îlot la remplace.
Vérifié : `tsc`, build, captures mobile clair/sombre, ordi sombre, Profil, Agenda (API `me`
simulée dans Playwright).

## Heure saisie au clavier dans Publier (2026-12-11)
`components/DateTimeInput.tsx` remplace les `datetime-local` de `Publish.tsx` (début/fin d'événement,
fin d'épinglage d'une info) : date native + heure en champ texte `inputMode="numeric"`, « : » inséré
automatiquement, validation 00:00–23:59 (setCustomValidity bloque l'envoi). value/onChange restent au
format `YYYY-MM-DDTHH:MM`. Style `.dt-input` dans styles.css (variables de thème, 16 px contre le zoom iOS).
PR #29, en prod le 2026-12-11.

## Photos des infos : 10 par info, compressées par le serveur (2026-12-11)

Demande de Rézal, PR #30, en prod le 2026-12-11.
- Bug corrigé : l'image d'une info avait une marge négative (`.news img`, -14 px en haut) qui la
  remontait sur l'objet. Maintenant sous l'objet, largeur du contenu de la carte, 245 px de haut
  au plus (avant : pleine largeur, 280 px), soit ~12 % de moins en diagonale.
- Modèle `content.NewsImage` (news, image, width, height, order ; fichier supprimé par
  `post_delete`). `News.image` retiré : la migration `content/0009` déplace l'image existante en
  première photo, recompressée (si la recompression échoue, le fichier d'origine est gardé ;
  migration réversible, vérifiée).
- `content/images.py` (même principe que `photos/images.py`, le « script des photos du Drive ») :
  Pillow vérifie le contenu (JPEG/MPO/PNG/WebP/GIF, pas l'extension), refuse > 60 Mpx,
  `exif_transpose`, côté long à 2048 px, WebP qualité 80, **aucune métadonnée**, nom aléatoire
  (`/media` est servi sans contrôle). L'original n'est jamais écrit dans les media (mémoire ou
  fichier temporaire de Django, fermé tout de suite). Réglages `.env` : `KINAPP_INFO_IMAGES_MAX`
  (10), `KINAPP_INFO_IMAGE_MAX_MB` (8), `KINAPP_INFO_IMAGE_PX` (2048), `KINAPP_INFO_IMAGE_QUALITY` (80).
  Stockage : volume Docker `media` (déjà sauvegardé par `backup.sh`), ~0,2-0,5 Mo par photo.
- API `/api/news` : écriture `images` (fichiers, ajoutés à la suite), `remove_images` (ids),
  `remove_image: true` = tout retirer ; lecture `images: [{id,url,width,height}]` et `image` = la
  première. Compression à la validation : une photo illisible ou trop lourde = 400, rien d'enregistré.
  Admin : photos en ligne dans la fiche d'une info (retrait seulement).
- Front : `components/PhotoCarousel.tsx` (défilement aimanté, points, « 2/3 », flèches au survol
  sur ordi, toucher = ouvre la photo) dans `InfoCard` (accueil et fil). `Publish.tsx` : `PhotoPicker`
  (plusieurs fichiers, aperçus avec ×, contrôle 8 Mo et 10 max avant l'envoi).
- Limites d'envoi : Caddy `request_body max_size 100MB` sur `/api/*`. **À faire par Rézal** : le
  reverse proxy nginx de la rez doit passer `client_max_body_size` à `100m` pour Kinapp (le guide
  disait 10m, `docs/deploiement.md` corrigé), sinon un envoi de plusieurs photos finit en 413.
- RGPD : registre et page Confidentialité (photos recompressées sans localisation, original non gardé).
Vérifié : 173 tests (dont orientation EXIF, métadonnées absentes, faux fichier, 8 Mo, 10 max,
suppression des fichiers), migration aller/retour sur une copie de la base, build, captures iPhone
(publication de 3 photos, accueil, balayage). Dev local : migration 0009 appliquée à `db.sqlite3`.
Pas testé : HEIC d'Android (refusé avec un message clair ; iOS convertit en JPEG à l'envoi).

## Rôles et groupes LDAP : récapitulatif (2026-12-06, PR #18)

Tableau rôle → groupe LDAP → droits → statut dans `docs/roles.md` (écrit le 2026-12-06, pas
remis à jour depuis : `Com_int` existe maintenant et le filtre gadz/conscrits est codé). À retenir :
- Rôles relus **à la connexion seulement** (session 46 j) : un retrait de groupe LDAP ne
  s'applique qu'à la reconnexion.
- Les admins LDAP ont `is_staff` sans permission Django : droits donnés à la main, sauf
  « Gestion des photos » (rôle `rezal`, ajouté à la connexion).
- Pas encore codés : rôle photos (originaux réservés ?), rôles de débucquage.

## Services : liens externes (2026-12-16)

`frontend/src/pages/Services.tsx` : `EXTERNAL_PAGES` = tuiles qui ouvrent un site dans un nouvel
onglet (Promoam, Imprimante = zachine, Plex, Drive = drive.rezal.fr, Wifi = niki.rezal.fr), placées
après les pages internes. Un lien de l'admin avec la même adresse est masqué (pas de doublon).
Icônes `school` et `printer` ajoutées dans `Icon.tsx`. Onglet Drive intégré : voir « Onglet Drive et éditeur de documents ». Reste à faire :
(thread à part), le reste du message de Rézal du 2026-12-16 (arbre, rôles de publication, agenda, photos).

### Propositions signées et Mes publications filtrées (2026-12-20)

Demande de Rézal. File « À valider » : « **Hibou, au nom de Elec** propose un événement pour
Prom's 225 » (`requested_by` dans l'API = `rights.requested_by` : bucque, sinon nom de famille,
puis les associations où l'auteur est Zident (`publisher_users`), celles cochées dans la publication
s'il est Zt de plusieurs). Même texte dans la notif « à valider ». Ligne Prénom Nom "Bucque Fams" dessous.
Mes publications suit le bouton Info / Événement du formulaire ; événements rangés en « À venir »
(par date croissante) / « Passés » (fin dépassée, plus récents d'abord). Test
`test_event_proposal_says_who_and_for_which_association`.

### « Moi seul » dans Publier pour (2026-12-16, suite de la #38)

Constat de Rézal : un PG qui peut publier pour tout le monde (admin, Com int) ne pouvait pas faire un
événement perso, car rien de coché = tout le monde. Case **« Moi seul »** (`AudienceBox`, clé `moi`) ajoutée
pour qui a un droit de publier ailleurs : `audiences: ["moi"]` met `only_author` sans validation ni notif,
refusée combinée à d'autres canaux (`content/serializers.py`). Un PG sans aucun droit n'a pas la case
(rien de coché = déjà lui seul). Test `test_publisher_can_keep_event_for_self_only`.

## Nouveau site Kfet (caisse), en test (2026-12-22, branche `claude/project-thread-i3my3b`)

Demande de Rézal : remplaçant de GestionKIN dans Kinapp, réservé à la team Rézal tant que ce n'est
pas stable. Détail, mise en route et bascule : `docs/caisse.md`. Cahier des charges complété :
Claude Doc « Cahier des charges du site Kfet ».
- Choix de Rézal : **base à part**. Soldes, PG et produits copiés de l'ancienne Kfet, aucune
  écriture là-bas, aucun effet sur l'argent réel, bascule un jour choisi ensemble.
- `backend/caisse/` : `ledger.py` (seul endroit qui touche à l'argent : verrou `Counter`, tickets
  jamais modifiés, annulation = ticket inverse, clé unique contre le double débit),
  `access.py` (porte `CAISSE_ACCESS_GROUPS`, droits par lieu `Right`, PC de caisse par IP),
  `market.py` (Bourse, règles de l'ancien site), `importer.py` (copie), `views.py`, `admin.py`.
  **Ne jamais écrire `Account.balance` hors de `ledger.py`** (`Account.save()` l'ignore exprès).
- Front `frontend/src/caisse/` (chargé à part, hors `Layout`), route `/caisse/*`, tuile
  « Nouveau site Kfet » dans Services si `can_caisse`. Tout au clavier (Ctrl+K, Alt+…).
- « Une interface graphique pour la base » (Rézal) = `/admin/caisse/`, lien « Base de données » :
  tables, recherche, modification, export CSV ; soldes et opérations en lecture seule. Droit donné
  au rôle `rezal` à la connexion (se reconnecter une fois).
- Commandes : `caisse_import [--apply] [--reset]`, `caisse_verif` (soldes = somme des tickets).
- Grip'ss O (2026-12-22, Rézal : « pour qu'ils puissent le voir ») : groupe niki `Grip'ssO` =
  `CAISSE_VIEW_GROUPS` (valeur par défaut), entre et consulte tout (droit « stats » partout, exports
  compris). Depuis le 2026-12-24, ils ont aussi la trésorerie. L'onglet Administration peut leur donner plus. Comme `team_rezal`, lu en
  direct dans le LDAP : un changement de groupe dans niki s'applique en 5 min au plus. À l'inverse,
  les rôles Kinapp (admin, ZiO, comm, « Base de données ») ne sont relus qu'à la connexion.
- Retours des trésoriers (2026-12-24, Rézal), détail dans `docs/caisse.md` :
  - **Repas** (`Meal`, `MealGuest`, `ledger.meal_*`) : le trésorier ouvre (total, solde minimum), on inscrit
    pendant le repas, il clôture et ça débite. Sous le minimum, seul un trésorier inscrit.
  - **Degré 0 à 5** sur l'article et sur la personne (`Product.level`, `Right.level`, remplace `restricted`).
    Recharger, donner du solde et corriger ne sont plus des cases : ils s'ouvrent à partir d'un degré réglé dans
    Administration (`Config`, `access.BY_LEVEL`).
  - **Droit « Trésorerie »** (`CAISSE_TREASURER_GROUPS`, Grip'ssO par défaut, donc plus en lecture seule) :
    repas, revient et marge (**jamais envoyés aux autres par l'API**, à garder pour tout nouvel écran), onglet
    Trésorerie (chiffre d'affaires et dépenses de chaque lieu par mois, exports, clés d'export ; Rézal, 2026-12-24 :
    le CA par mois suffit pour équilibrer les comptes O, donc pas de somme « à envoyer »).
  - Exports dans `exports.py`, lisibles par un script avec une clé (`ApiKey`).
  - Codes : `importer.refresh_products` (`caisse_codes`, bouton dans Administration) les reprend sans refaire la copie.
    GRANT `produits(ref, prix_fixe, admin_level)` et `categories(color, infos)` fait avec Rézal le 2026-12-24 pour les
    deux hôtes ; 216 des 391 produits à la carte y ont un code reprenable.
  - Biffute : onglet renommé « À servir », avec son explication.
  - Vérifié : 361 tests (10 nouveaux), `caisse` aussi sous PostgreSQL, migration avec des données, essai dans un
    navigateur avec un débucqueur, un trésorier et un admin fictifs.
Vérifié : 265 tests (31 nouveaux), test de 25 ventes simultanées sous PostgreSQL, `tsc`, build, essai
dans un navigateur ordi et téléphone avec de faux PG.
PR #44 (PWA) puis #45 (grip'ss O) déployées le même jour (`c137cbe`, sauvegarde `2026-12-22_1256`) ;
vérifié sur la VM : le groupe est lu, ses membres entrent avec le seul droit « stats ».
En prod le 2026-12-22 (PR #43, `KINAPP_TAG=17ec4cf`, sauvegarde `2026-12-22_1056` juste avant) :
migration appliquée, première copie faite (19 lieux, 107 catégories, 368 produits, 790 PG), `caisse_verif` = 0
écart. « Ce poste » montre bien l'adresse du navigateur et pas celle d'un proxy (vu de l'extérieur ;
à revérifier depuis un PC de caisse).
Déploiement possible sans Touille : console Proxmox d'archi, puis SSH vers la VM depuis le
conteneur `ssh-rebond-temp` (Rézal tape le mot de passe).
Reste à faire : mettre en ligne la PR 53 puis `caisse_codes --apply` ; GRANT facultatif sur `users` (PG bloqués,
chronos) ; déclarer les PC de caisse. Pour la bascule : HelloAsso et l'onglet Kfet à brancher sur la nouvelle base.

### Caisse légère pour Raspberry Pi 2 (2026-12-25, branche `claude/project-thread-bw6h1r`)

Demande de Rézal : page de caisse très légère pour les postes fixes, au clavier seul. Détail et installation d'un
poste : `docs/caisse.md`, « Caisse légère ».
- **`/comptoir/`** = `frontend/public/comptoir/` (HTML, CSS, JS **sans framework ni build**, à garder ainsi) : connexion
  niki, bucque, `3*code`, `+` / `-`, Entrée. Même API que `/caisse`, aucune route nouvelle, rien dans niki.
- File locale des ventes (clé unique, donc jamais de double débit), F4 = ventes refusées après coup, F8 = annuler
  la dernière. PG et produits en mémoire seulement.
- Serveur : `session` donne `username` et `allow_dip` ; refus à la porte avec `code` (`not_allowed`, `terms`) ; `poste: true` à la
  connexion = session de 12 h. Caddy sert `/comptoir/` à part ; le service worker de l'appli l'ignore (`vite.config.ts`).
- Lien « Caisse légère » dans le menu de `/caisse`. Démo à faux PG pour les admins : artifact « Caisse légère K'fet, démo ».
Vérifié : tests `caisse` et `accounts`, `tsc`, build, parcours complet dans un navigateur (coupure, réponse perdue, session
perdue, changement de caissier), processeur bridé 20 fois : moins de 0,15 s par touche avec 796 PG et 360 articles.
Reste à faire : retours des admins sur la démo ; mise en ligne (aucune migration) ; **essai sur un vrai Pi 2** (le guide
officiel annonce Chromium à partir du Pi 3) ; déclarer l'adresse des postes.

## Page Administration des rôles, façon Discord (2026-12-23, branche `claude/project-thread-dhxc2e`)

Demande de Rézal : `/admin` pas assez clair ni modulable. Page Kinapp **`/gestion`** (tuile « Administration » ou
« Mon association » dans Services, bouton dans « Mes droits » du Profil). Tableau des onglets : `docs/roles.md`.
**Ne pas l'appeler `/admin…`** : Caddy, Vite et le service worker envoient `/admin*` à Django.
- Choix de Rézal : tout reste piloté par les groupes LDAP (lus en direct, **jamais écrits**) ; un rôle s'attribue par
  groupe, prom's ou PG ; tous les admins (team_rezal, ViziO, MT, zt_cercle) gèrent tous les rôles ; les Zidents gèrent
  leur association ; validation, journal, suspension. Séparer infos et agenda (`RoleRight.event_level`, vide = pareil)
  est à l'essai : à retirer si Rézal n'y voit pas d'intérêt.
- Modèles (`content/0011`) : `PublishRole` + `proms`, `color`, `locked`, `added_by`, `can_suspend`,
  `can_manage_channels`, `can_view_log`, `can_manage_roles` ; `ChannelGrant` (membre autorisé par le Zident, compte
  seulement tant qu'il est dans le groupe LDAP) ; `Suspension` ; `ActionLog` (`content/log.py`, purgé par
  `purge_profils`, `KINAPP_LOG_DAYS`). Rôle « Admins » verrouillé créé par la migration.
- Calcul : `content/rights.py` (par type `news` / `event`, `perms`, `why`). API : `content/manage.py`
  (`/api/administration…`). Front : `pages/Administration.tsx`, styles `.ad-*`.
- Sécurité : une prom's **saisie dans le Profil** ne donne jamais un rôle (Kfet, sinon niki, sinon arbre) ; le statut
  admin est revérifié dans le LDAP en direct ; un gestionnaire non admin ne touche qu'aux rôles dont il a lui-même tous
  les droits ; un admin ne peut pas être suspendu ; pas de permission d'administration sur un rôle « Tous les PG ».
- **Changements de comportement** : les admins valident aussi (et reçoivent les notifs « à valider ») ; un Zident valide
  les propositions pour son association. Les admins ne lisent toujours pas les publications du Cercle ; le journal en cache les titres.
- `/api/me` : `role_sources`, `event_audiences`, `event_everyone_mode`, `admin_perms`, `managed_associations`, `suspension`.
  `/admin` garde les mêmes tables, en secours.
Reste à faire : `migrate` en prod, puis relire les rôles avec Rézal (les rôles « Groupe … » repris de l'ancien réglage
se recoupent, à fusionner) ; notifications pas testées en vrai.

## Onglets Notes et Absences (Lise), 2026-12-22, branche `claude/project-thread-xm7ce4`

Demande de Rézal : consulter ses notes et ses absences, sans retaper son mot de passe à chaque fois.
Détail : `docs/notes-absences.md`.
- Source : pages de Lise lues avec le **compte de l'école du PG** (pas d'API ; étapes reprises de
  better-lise). `backend/ecole/scolarite.py` (session, menus, tableaux), `dom.py` (petit arbre HTML).
- Mot de passe : une fois **par appareil** si « Rester connecté » est coché (180 j), sinon accès de 12 h.
  `ecole/coffre.py` : chiffré avec `SECRET_KEY` + une clé qui n'est que dans un cookie HttpOnly de
  l'appareil (table `ecole_lisedevice`, migration `ecole/0001`). Kinapp ne peut donc pas lire Lise en
  tâche de fond : une notification « nouvelle note » demanderait de changer ce choix.
- Front : `pages/Scolarite.tsx` (`/notes`, `/absences`), tuiles dans Services, styles `.sc-*`.
- Confidentialité et registre complétés (Kinapp garde désormais un mot de passe, celui de l'école, si
  le PG le demande).
Vérifié : tests `ecole/test_scolarite.py` contre un faux Lise, build, parcours complet dans un navigateur.
Essayé sur le vrai Lise le 2026-12-23 (voir plus bas).
Reste à faire : vérifier la charte informatique de l'école (mot de passe confié à un tiers).

### Tri des notes, absences par UE (2026-12-22, même branche)

Demande de Rézal. Notes triées par date, matière ou semestre. Absences : compteur non justifié, « Vue
générale » et « Par UE » (heures non justifiées, % du total de l'UE, heures encore possibles avant 20 %).
- `ecole/ue.py` rattache notes et absences aux UE (`ecole.Subject`, migration `ecole/0002`, /admin « UE et
  heures » pour le rôle `rezal`), calculé à l'affichage. `manage.py ue_import <xlsx|csv> [--apply]`.
- 2026-12-23, demande de Rézal : les absences affichent le code de l'UE (RESA, COSA, GIPA, PJT, LV1, LV2,
  APE…) et plus « UE Ingénierie ». Il voulait lire les heures dans l'emploi du temps : impossible, le flux
  iCal ne contient que la semaine en cours et la suite. Heures par UE prises dans better-lise (migration
  `ecole/0004`), donc plus besoin d'Excel. Année et semestre du PG : voir `docs/notes-absences.md`.
- Reste à faire : faire confirmer les heures par UE ; noms de cours des GIM et des 1A pas vus en vrai.

### Moyennes par UE, codes reliés par vote (2026-12-23, même branche)

Demande de Rézal : l'Excel des coefficients n'a que des noms informels, donc les PG relient eux-mêmes
chaque code Lise à une ligne de l'Excel ; après 5 votes on ne demande plus et le choix le plus voté sert à tous.
- Onglet `/moyennes` (`pages/Moyennes.tsx`, tuile Services), `ecole/moyennes.py` (vote et calcul),
  modèles `CourseUnit`, `Evaluation`, `EvaluationVote` (effacés une fois le lien fait), `EvaluationLink`
  (migration `ecole/0003`, corrigeable dans /admin par `rezal`). Ni note ni moyenne en base. Règles
  détaillées (égalité, provisoire, filière devinée, REPA : deux modules sur trois) : `docs/notes-absences.md`.
- `manage.py coefs_import <xlsx> [--apply]` ; `read_cells` (zt_boquettes) lit aussi les cellules fusionnées.
  L'Excel nomme des enseignants : jamais dans le dépôt.
- Vérifié : 304 tests, vrai Excel relu ligne à ligne (2 filières, 20 UE), parcours dans un navigateur
  avec un faux Lise.
- En prod le 2026-12-23, coefficients GIE et GIM importés (20 UE, 61 évaluations).
- Reste à faire : vérifier sur de vraies notes que le code est le même pour toute la prom's ; Excel des
  autres années si voulu.

### Premier essai sur le vrai Lise (2026-12-23)

Connexion et 71 notes OK. Corrigé : Lise met 14 s à ouvrir sa première page après la connexion (délais
passés à 30 / 45 s, lectures simultanées limitées par processus, 4 threads gunicorn) ; dates des
absences sur deux chiffres. Limite de connexion à Lise par PG et plus par IP (la rez en partage une).

## Charte du designer (2026-12-24, branche `claude/project-thread-qcg6w8`)

Demande de Rézal : reprendre la charte et les agencements de la maquette du designer, sans perdre une fonction.
**Remplace** ce que disent les sections plus haut sur la barre du bas, le salut, la tuile Kfet, les raccourcis de
l'accueil et le thème clair (supprimé : un seul thème, sombre).
- Styles : variables dans `:root` de `styles.css` (fond `#081426`, carte `--card`, trait `--line`, accent `--acc`, bouton
  `--btn`), charte dans `charte.css` (chargé après). Logo de l'asso `src/assets/logo-rezal.png` (posé en masque CSS, prend
  la couleur du texte) ; l'icône de l'appli installée ne change pas. Titres : Infal'ss, K'fet, Phot'ss, Baba'ss.
- Barre (`Layout.tsx`) : Accueil, Infal'ss, Agenda, gros bouton logo, K'fet, Phot'ss, Compte. Le gros bouton ouvre la
  bulle des services ; sur ordi, page `/services` et bouton « Publier » dans le menu de gauche. Sur téléphone, publier =
  bouton rond de la page Infal'ss.
- Services (`Services.tsx`) : tuiles rangées KIN / Lise / Liens, chaque catégorie se replie (retenu dans `localStorage`,
  `kinapp.services.<id>`). Nouvelle page = une ligne dans `KIN`, `LISE` ou `EXTERNAL`.
- K'fet : `Pie.tsx` (toucher une part ou sa légende affiche son montant), `Columns.tsx` (mois, moyenne), boutons Mon
  compte / Stats K'fet / Recharger, « Voir l'historique » = `/kfet/historique` et `/kfet/pg/:id/historique`. L'accueil
  appelle `kfet/me?light=1` (solde sans les stats).
- Phot'ss : cadres et dossiers colorés, la couverture de l'album reste une photo. Agenda : mêmes fonctions, nouveau
  style ; `?d=&e=` ouvre un événement. Compte : volets dépliants, ouverts par l'ancre (`#mes-infos`, `#mes-cours`…).
- **Bool'ss** (`content/bools.py`, modèle `Bool`) : « Trez · Oenol's », demandé dans Compte, boquette suggérée pendant la
  frappe (canaux, puis boquettes déjà validées ; texte libre accepté). Validé dans Administration → Bool'ss par qui gère
  les canaux ou par le Zident de la boquette (jamais le sien). **Ne donne aucun droit** : affichage seulement, à côté du
  nom si l'auteur le choisit en publiant (`News.boolss`). Couleur par boquette (`Audience.color`). 10 max par PG.
- **J'aime** (`NewsLike`) : seul le nombre est renvoyé, jamais qui. **Photo de profil** (`Profile.avatar`, `/api/me/avatar`) :
  carré WebP 256 px sans EXIF, fichier effacé avec le profil.
- Migrations : `content/0012`, `accounts/0011`. Confidentialité, registre et `docs/roles.md` complétés.
- Pas repris de la maquette : vidéos et documents joints aux infal'ss.
Vérifié : 338 tests, `tsc`, build, captures téléphone et ordi (admin et PG simple ; Kfet, photos et cours simulés).
En prod le 2026-12-24 (PR #50, `KINAPP_TAG=cc53211`, sauvegarde `2026-12-24_0845`, copie du `.env` à côté), par la console
Proxmox : migrations appliquées, health OK ; Accueil, K'fet, Phot'ss et Services vus sur ordi avec un vrai compte.
Reste à faire : donner une couleur à chaque boquette (Administration → Canaux) ; retours de Rézal sur téléphone.

### Retour du designer (2026-12-24, même branche)

Choix de Rézal dans la liste du designer. **Remplace** ce qui précède sur la page Publier, « Publier pour » et la légende.
- **Publier** = bulle (`components/Compose.tsx`, `Bubble.tsx`) ouverte par l'adresse : `/infos?publier=info|evenement`,
  `?modifier=<id>[&evenement=1]`, `?mes=1` (mes publications). `/publier` redirige (anciennes notifications). « À valider »
  en tête (`ReviewQueue.tsx`). `EventForm` sert aussi dans l'Agenda.
- « Publier pour » : **« Moi seul » coché par défaut**, « Tout le monde » seul ; prom's cumulables entre elles, boquettes
  entre elles, jamais les deux (refus 400 côté serveur aussi).
- **Tags** (`content/tags.py`, `Tag`) : 1 à 5 par publication, sujets gérés dans Administration → Tags, plus un tag par
  association (`asso-<clé>`, créé à la 1re utilisation, mis d'office). Un tag ne change pas qui voit. Le filtre des infal'ss est
  retenu sur l'appareil ; `?tag=a,b` et `?q=` marchent sur `/api/news` et `/api/events`.
- **PDF** (`content/documents.py`, `NewsDocument`) : 5 par info, 10 Mo (`KINAPP_INFO_DOCS_MAX`, `KINAPP_INFO_DOC_MAX_MB`), servis par
  Django à qui voit l'info, jamais par `/media`. Vidéos : pas faites (poids, pas de conversion).
- Recherche partout : `SearchBox.tsx`, `text.ts` (sans accents, tous les mots). Agenda : événements de la rez + 4 mois de cours.
- **Boquettes** (`content/boquettes.py`, `pages/Boquettes.tsx`, `/boquettes[/<clé>]`, `AssociationPage`, `AssociationMember`) : page écrite
  par le Zident (invisible tant qu'elle n'est pas publiée), membres = groupe LDAP ∩ annuaire, rôle affiché, masquer, qui
  publie. **Ajouter ou retirer un membre se fait dans niki.** Un membre peut se masquer lui-même. Remplace l'onglet du Zident dans `/gestion`.
- Services : Recharger retiré, Votes si permission « votes » (les autres passent par le bandeau d'accueil), `http://son.kin` si admin.
- Recharger = bulle (`components/Recharge.tsx`) ; la page `/recharger` reste pour les retours HelloAsso.
- Agenda et accueil : `AgendaBits.tsx` (légende = filtres, retenus sur l'appareil ; rez : heure, lieu, titre). « Contrôle » s'appelle
  « Merdoy'ss ». L'accueil montre toujours la journée heure par heure.
- Compte : Nom et Prénom modifiables (`custom_first_name`/`custom_last_name`, priment sur niki dans Kinapp) ; choisir Toutes ou Épinglées
  active les notifications de l'appareil. Auteur affiché partout « Bucque Nom fam's » (notifications comprises).
- Migrations `content/0014`, `0015` (premiers tags), `accounts/0012`.
Vérifié : 378 tests (avec la PR #53), `tsc`, build, parcours complet dans un navigateur (publier, filtrer, valider, page de boquette), captures téléphone et ordi.
Pas testé en vrai : activation des notifications, PDF dans l'appli installée sur iPhone.
Reste à faire : déployer (`migrate`, avec les PR #52 et #53) ; les Zidents remplissent leur page ; relire la liste des tags.

## Votes et élections (2026-12-24, branche `claude/project-thread-w2i6fj`)

Demande de Rézal. Détail, sécurité et limites : `docs/votes.md`.
- App `backend/votes/`, page `/votes` (tuile Services, bandeau d'accueil pendant une séance), gestion
  `/votes/:id/gestion`, écran des codes `/votes/:id/entree`. Organisateurs = permission « Organiser les
  votes » (`PublishRole.can_manage_votes`, migration `content/0013`), donnée dans Administration → Rôles.
- Une **séance** regroupe plusieurs **votes** : on est présent une fois, puis on vote pour chaque association.
- **Deux codes à 6 chiffres** (choix de Rézal) : l'entrée, coupé quand l'amphi démarre ou au premier vote
  lancé, puis un par vote. Ils changent toutes les 30 s. Ajout d'un présent à la main ; validation à la
  porte en option. NFC écarté : lien transférable, et ouvre Safari sur iPhone.
- **Retrait du vote d'un absent** (Rézal) : les organisateurs voient qui a voté, jamais pour qui. Un lien
  chiffré PG / bulletin existe jusqu'au dépouillement, puis tout est détruit. Déroulé `open` → `review`
  (contrôle) → `closed` (dépouillé) → publié. Pas de résultat avant, pas de retrait après : ne pas changer cet ordre.
- Tout ce qui écrit dans l'urne passe par `votes/ballot.py` ; jamais de date dans `Participation` ni `Ballot`.
- `KINAPP_VOTE_DAYS` (30) : effacement des présents et votants par `purge_profils`.
Vérifié : 351 tests (16 pour les votes), 120 votants simultanés sous PostgreSQL, parcours complet dans un navigateur.
En prod le 2026-12-24 (PR #51, `KINAPP_TAG=5c3cf67`, sauvegarde `2026-12-24_0929`), par la console Proxmox.
Corrigé juste après : un double clic sur « Créer la séance » en créait deux (pages `Votes` et `VotesManage`).
Reste à faire : donner la permission aux organisateurs, faire un vote d'essai en vrai.

## Notification « solde K'fet sous 1 € » (2026-12-25, branche `claude/project-thread-td41nm`)

Demande de Rézal. Détail : `docs/kfet.md`.
- `backend/kfet/solde.py` (`manage.py kfet_solde`, toutes les 2 min dans `jobs`, une seule requête en lecture seule sur
  l'ancienne Kfet) : prévient au **passage** sous `KFET_LOW_BALANCE` (1 €, strictement), une fois, réarmé quand le solde remonte.
  L'état est dans `KfetLink.balance_low` (oui / non, jamais le montant ; migration `kfet/0004`). Premier relevé : rien
  n'est envoyé, donc ceux déjà sous 1 € au déploiement ne reçoivent rien.
- Seulement les PG reliés à leur fiche Kfet, avec un appareil abonné. Réglage `Profile.notif_balance` (migration
  `accounts/0013`), activé par défaut, case dans Compte → Notifications ; « Aucune » coupe aussi cette notification.
- `jobs.py` écarte désormais les connexions mortes à la base avant chaque tâche.
Vérifié : 386 tests (8 nouveaux, envoi simulé), build, case essayée dans un navigateur. Réception réelle pas testée.
En prod le 2026-12-25 avec la PR #56 (`KINAPP_TAG=084b379`, sauvegarde `2026-12-25_1742`, copie du `.env` à côté), par la
console Proxmox : migrations appliquées, health OK, `/comptoir/` servi, premier relevé fait (106 PG suivis, 0 prévenu).
Reste à faire : vérifier la réception d'une vraie notification. À la bascule vers le nouveau site Kfet, lire le
solde dans `caisse` (`solde._balances`).

## Sondages (2026-12-25, branche `claude/project-thread-04bn4j`)

Demande de Rézal : remplacer les Google Forms. Séparé des votes d'élection. Détail : `docs/sondages.md`.
- App `backend/surveys/` (`rules.py` = droits, réponses, anonymat, résultats ; `notify.py` ; `views.py`, `/api/sondages…`),
  page `/sondages` (tuile Services, bandeau d'accueil `SurveyBanner` tant qu'on n'a pas répondu).
- Créent : Com int, Zidents, admins (`rules.can_create`, donc pas tous ceux qui publient des infos). Pour toute la rez, des
  prom's ou des boquettes, y compris une boquette dont on n'est pas : là, son Zident ou Com int valide.
- **Aucune notification sans l'accord de Com int**, même pour un admin ou un Zident dans sa boquette (plus strict que
  les infos). « Com int » = rôle qui valide « Tout le monde », hors rôle verrouillé des admins (`rules.is_com_int`). L'état de la
  notification (`Survey.notify`) est à part de celui du sondage (`status`) : il peut être en ligne pendant que l'accord attend.
- Questions : choix unique ou multiples, texte, note de 1 à 5, date ou créneaux. Une réponse par PG, modifiable jusqu'à la clôture.
  Verrouillées dès la première réponse. Passer par `rules.answer` / `rules.lock` pour écrire.
- Résultats et export CSV : l'auteur et les PG qu'il désigne seulement, **pas les admins de Kinapp** (modèles absents de /admin exprès).
- Anonyme : `Response.who` est une empreinte, remplacée par du hasard à la clôture ; ne pas ajouter de date à ces réponses.
- `KINAPP_SURVEY_DAYS` (365) : effacement par `purge_profils`. Brouillon d'un nouveau sondage gardé dans `localStorage`.
Vérifié : 406 tests (21 nouveaux, envoi des notifications simulé), les 21 aussi sous PostgreSQL avec 40 PG qui répondent en même temps,
`tsc`, build, parcours complet dans un navigateur (téléphone et ordi).
En prod le 2026-12-31 (`KINAPP_TAG=33265ee`). Reste à faire : réception réelle d'une notification.

## « Mes photos » (reconnaissance des visages), 2026-12-31, branche `claude/project-thread-8xfbzb`

Demande de Rézal : chaque PG volontaire retrouve les photos où il apparaît. Plan, licences, mesures et mode d'emploi
de l'essai : `docs/mes-photos.md`. AIPD (brouillon) : Claude Doc « AIPD « Mes photos » ».
- Fait : **plan, outil et premier essai** (`visages/`, image Docker à part, hors du compose de Kinapp).
- Dans Kinapp : seulement **qui y a droit**. Administration → « Reconnaissance faciale » (admins vérifiés en direct), modèle
  `photos.FaceAccess` (migration `photos/0004`), API `administration/reconnaissance`, `photos/faces.py`. Personne par défaut, admins
  compris ; être dans la liste n'inscrit pas. Toute la suite passera par `faces.allowed(user)`.
- **Onglet « Mes photos »** (2026-12-31, demande de Rézal) : `/photos/moi` (`PhotosMe.tsx`), montré aux seuls PG de la liste. Accord
  explicite puis 2 à 4 photos, prises en direct (`components/Camera.tsx`, d'où `camera=(self)` dans le Caddyfile) ou importées, vérifiées par un **autre** admin dans « Reconnaissance
  faciale » ; toute photo ajoutée est à revérifier. `FaceSelfie` (migration `photos/0005`), fichiers chiffrés par `photos/selfies.py`
  dans `PHOTOS_CACHE_DIR/visages/`, hors base et hors `backup.sh`, 90 jours au plus. `manage.py visages_export` les donne à l'outil
  d'essai. Kinapp ne calcule aucune empreinte et n'affiche aucun résultat. Texte d'accord changé = changer `CONSENT_VERSION`.
- **Bloquant avant l'ouverture** : les non-volontaires sont analysés au passage, ce que le Comité européen de la
  protection des données juge illégal sans leur accord. Ne pas coder l'ouverture à tous sans issue écrite dans l'AIPD.
- Modèles : YuNet (MIT) + **SFace et MagFace iResNet50 ensemble** (Apache 2.0 ; réglage `mixte`, médiane des références, visage
  + miroir) : sur visages publics, 19 % d'oublis au lieu de 27 % à 1 erreur sur 10 000. AuraFace écarté après l'essai. **Jamais ceux d'InsightFace** (recherche non commerciale).
- `onnxruntime` reste en **1.28** : à partir de la 1.29 il envoie des statistiques à Microsoft par défaut.
- Premier essai, avec SFace seul (1449 photos, un volontaire, VM Kinapp) : 0,9 s par photo ; 5 photos retrouvées sur 15 avec un selfie, **8 sur 15 sans
  erreur avec 4 photos de face combinées par la médiane**. Profils et photos sombres jamais retrouvés. Tout effacé de la VM.
- Choix prévus : 3 ou 4 selfies de face ; la VM de calcul ne garde rien ; empreintes chiffrées dans Kinapp hors de `backup.sh` ;
  selfies effacés après validation ; accès vérifié à chaque affichage. VM à part : processeur « host » dans Proxmox (AVX).
Onglet en prod le 2026-12-31 avec les Sondages (`KINAPP_TAG=33265ee`, sauvegarde `2026-12-31_1804`, copie du `.env` à côté).
Onglet « Mes photos » (PR #62) en prod le 2026-12-31 (`KINAPP_TAG=3330b3e`, sauvegarde `2026-12-31_1815`, copie du `.env` à côté).
Bouton « Prendre une photo » (PR #63) en prod le 2026-12-31 (`KINAPP_TAG=64ddbae`, sauvegarde `2026-12-31_1842`).
- **Deuxième essai** (même album, 2 volontaires, photos de « Mes photos », trié le 2027-01-01) : `mixte2` au seuil 0,36 montre 30 photos,
  toutes bonnes (9 et 21). Ratées : environ 6 sur 15 pour l'un, au moins 3 sur 24 pour l'autre (profils, photos sombres). 3,1 s par photo sur la VM Kinapp,
  environ 13 h pour 15 000. MagFace ne regarde que les visages proches d'un volontaire selon SFace. Tout effacé de la VM.
**Choix de Rézal (2027-01-01) pour les non-volontaires** : essai limité (fait), puis avis de la CNIL avant l'ouverture à tous.
Reste à faire : compléter l'AIPD (responsable, suivi, avis d'un DPO et de résidents), signature du bureau, envoi à la CNIL ;
**accord de Rézal avant de traiter toutes les photos** ; puis coder la fonction.
