# Rôles et groupes LDAP dans Kinapp

> **Depuis le 2026-12-23**, les droits de publication se règlent dans la page **Administration** de
> Kinapp (`/gestion`, tuile dans Services). Voir « Page Administration » juste dessous. Le reste décrit
> l'état du 2026-12-06.

## Page Administration (2026-12-23)

| Onglet | Qui le voit | Ce qu'on y fait |
| --- | --- | --- |
| Rôles | admins (`team_rezal`, `ViziO`, `MT`, `zt_cercle`), ou permission « Gérer les rôles » | membres (groupe LDAP, prom's, PG), droits par canal, permissions |
| PG | rôles, canaux ou suspension | rôles d'un PG et d'où ils viennent ; suspendre |
| Canaux et associations | permission « Gérer les associations et les canaux » | Zidents, nouveau canal, retirer un canal |
| Bool'ss | permission « Gérer les associations et les canaux » (tous), Zident (ceux de son association, jamais le sien) | accepter, refuser, retirer ; la couleur d'une boquette (admins). Un bool'ss ne donne aucun droit |
| Tags | permission « Gérer les associations et les canaux » | sujets proposés à la publication (« Soirée »…) ; chaque association a déjà son tag |
| À valider | qui valide au moins un canal | accepter, refuser |
| (page `/votes`) | permission « Organiser les votes » | séances, présents, votes, résultats (`docs/votes.md`) |
| (page `/sondages`) | Com int, Zidents, admins (pas de permission à part) | créer un sondage ; Com int accepte les notifications (`docs/sondages.md`) |
| Reconnaissance faciale | admins seulement | liste des PG autorisés à utiliser « Mes photos » (`photos.FaceAccess`, `docs/mes-photos.md`), albums où les chercher, avancement ; n'inscrit personne, l'accord et les photos viennent du PG ; un admin, jamais l'intéressé, vérifie ses photos |
| Journal | permission « Voir le journal » | qui a changé quoi, gardé `KINAPP_LOG_DAYS` jours |

Un Zident règle sa boquette sur sa page (`/boquettes/<clé>`, tuile « Ma Boquette ») : présentation, logo, rôle et
affichage des membres, qui publie ou propose. Les admins aussi, pour toutes. La liste des membres reste celle de niki.

Niveaux : Rien < Proposer < Publier < Valider. Un PG garde le plus fort de ses rôles ; dans un rôle, une
exception sur un canal remplace les lignes générales. Le rôle « Admins » est verrouillé. Les groupes
restent gérés dans niki : Kinapp les lit (5 min de délai au plus) et n'y écrit jamais. `/admin` reste en secours.

État au 2026-12-06, relevé dans le code (`backend/accounts/roles.py`, `backend/accounts/backends.py`,
`backend/kinapp/settings.py`). Rien n'est écrit dans le LDAP ni dans niki : Kinapp ne fait que lire.

## Comment ça marche

1. Le PG se connecte avec son compte **niki** (identifiant + mot de passe vérifiés dans niki).
2. Kinapp lit dans le **LDAP** (bind anonyme) les groupes dont il est membre :
   `ou=groups,dc=rezal,dc=fr`, groupes `groupOfNames`, filtre `(member=<DN du PG>)`,
   le PG étant `cn=<identifiant niki>` dans `ou=users`.
3. Chaque groupe connu est traduit en **rôle Kinapp** par `LDAP_GROUP_ROLE_MAP` (dans le `.env`,
   casse ignorée). Un groupe absent de la liste ne donne rien.
4. Les rôles sont enregistrés sur le profil **à la connexion seulement**. Tout PG connecté a
   en plus le rôle `resident`.
5. Les rôles qui donnent `admin` rendent le compte `is_staff` (bouton « Administration » du
   profil, accès à `/admin`).

Changer la correspondance groupe → rôle = modifier le `.env` et redémarrer, sans toucher au code.
Un groupe peut donner plusieurs rôles : `zt_cercle=zio|admin`.

## Correspondance actuelle

| Rôle Kinapp | Groupe(s) LDAP | Ce que ça permet dans l'appli | Statut |
| --- | --- | --- | --- |
| `resident` | aucun (tout compte niki actif) | Tout voir : accueil, infos, agenda, annuaire, Kfet perso + recherche PG, C'vis, Machines, Photos, Services, recharge | En service |
| `admin` | `team_rezal`, `ViziO`, `MT` | Tout ce que fait `comm` + modifier/supprimer les infos et événements **des autres** ; valider les demandes de lien Kfet ; services réservés (son.kin) ; accès `/admin` (mais vide, voir plus bas) ; voit les photos masquées ; pas de limite photos | En service |
| `zio` | `zt_cercle` | Donne aussi `admin` (règle dans le code, `IMPLIED_ROLES`) + service son.kin | En service |
| `zikfet` | `team_kfet` | Publier/épingler des infos, publier des événements, valider les demandes de lien Kfet, service son.kin | En service |
| `comm` | `Com_int` | Publier des infos (et les épingler) et des événements à l'agenda ; modifier/supprimer **les siens** | **Groupe à créer dans le LDAP** (ou à vérifier s'il existe déjà) |

Le super-utilisateur Django (créé par `createsuperuser`, hors LDAP) a tous les droits `admin`
et toutes les permissions de `/admin`.

### Droits par fonctionnalité

| Fonction | Qui | Réglage |
| --- | --- | --- |
| Publier, proposer ou valider une info / un événement, par canal | rôles de publication (2026-12-16) : Bureau et admins, Com int, Zidents, groupes… | page Administration (`/gestion`) → Rôles (voir `content/rights.py`) |
| Épingler une info à l'accueil | rôle de publication coché « épingle » (Bureau et admins au départ) | `/admin` |
| Modifier/supprimer une publication | son auteur, un admin, ou un valideur d'un de ses canaux (Com int) | code + `/admin` |
| Valider un lien compte ↔ fiche Kfet | admin, zikfet | code (`kfet/views.py`) |
| Voir solde et consos d'un autre PG | tout PG connecté | `KFET_OTHERS_PAGE_ROLES` (vide = tous), `KFET_SEARCH_SHOW_BALANCE` |
| Nouveau site Kfet (en test) | `team_rezal` : tout ; `Grip'ssO` : lecture seule (groupes lus en direct, 5 min au plus) | `CAISSE_ACCESS_GROUPS`, `CAISSE_ADMIN_GROUPS`, `CAISSE_VIEW_GROUPS` |
| Tuile son.kin dans Services | zikfet, zio, admin | champ « rôles requis » du service dans `/admin` |
| Ouvrir `/admin` | rôles qui donnent admin (`is_staff`) | automatique à la connexion |
| Modifier quelque chose dans `/admin` | super-utilisateur, ou compte à qui on a donné des permissions Django | à la main dans `/admin` → Utilisateurs |
| Pas de limite photos, voir les photos masquées | `is_staff` | code (`photos`) |

## Points d'attention

- **Délai de prise en compte** : les rôles sont relus à la connexion. La session dure 46 jours :
  un PG retiré d'un groupe LDAP garde ses droits Kinapp jusqu'à sa prochaine connexion
  (ou jusqu'à ce qu'un admin supprime ses sessions). Idem dans l'autre sens : un nouveau membre
  d'un groupe doit se déconnecter/reconnecter.
- **`/admin` vide pour les admins LDAP** : `is_staff` ouvre `/admin`, mais aucune permission Django
  n'est donnée. Il faut un super-utilisateur, ou donner les permissions à la main (fait le
  2026-12-06 pour `ThomasT` sur Photos). À chaque nouveau bureau, c'est à refaire.
- **Lecture anonyme limitée à 500 entrées** : sans incidence pour les rôles (on cherche un seul
  PG puis ses groupes), mais à garder en tête si un jour on liste les membres d'un groupe.
- **Pas de bucque/fam's/prom's dans le LDAP** : la fiche PG vient de niki, de la Kfet et du profil.

## Reste à faire côté LDAP / rôles

### Groupes à créer (par Rézal, dans le LDAP)

1. **`Com_int`** : la comm. Déjà branché dans la correspondance, il suffit de créer le groupe et
   d'y mettre les bonnes personnes. Vérifier d'abord s'il existe sous un autre nom.
2. **Groupe des publiants supplémentaires** (teams, VP…) si d'autres doivent publier des infos :
   créer le groupe dans niki, puis dans Administration → Rôles, l'ajouter aux membres d'un
   rôle (ou créer un rôle) avec ses droits par canal. Ni `.env` ni reconnexion. Aucun code.
3. **Groupe « débucqueurs »** : le jour où on débucque depuis Kinapp (pas encore codé). À prévoir
   probablement un groupe par lieu (Kfet, C'vis, BB) et un pour le débucquage en negat's,
   comme les 5 niveaux de GestionKIN.
4. **Groupe photos** (`phot_ss` ou le bureau) si on réserve le téléchargement des originaux :
   pas encore codé, aujourd'hui tout PG peut télécharger 50 originaux par jour.

### Droits à brancher dans Kinapp (code)

1. **Admins LDAP utilisables dans `/admin`** : créer un groupe Django « Admins Kinapp » avec les
   bonnes permissions et y mettre automatiquement les comptes `admin` à la connexion
   (et les en retirer). Évite de refaire les droits à la main à chaque bureau.
2. **Rôle `photos`** (si décidé) : originaux, publication des albums, demandes de retrait.
3. **Rôle(s) de débucquage** (si le débucquage arrive dans Kinapp).
4. **Fermer l'appli aux conscrits** : rien ne filtre aujourd'hui, tout compte niki actif entre.
   Trois options étudiées (thread « is gadz ») : lire `is_conscrit` dans niki (le plus simple si
   la case est remplie), lire `is_gadz` (demande de cocher les comptes dans niki), ou déduire
   « gadz » de la fiche Kfet. Bloqué sur le `GRANT SELECT (is_gadz, is_conscrit) ON
   appuser_utilisateur TO kinapp_ro` côté niki. Autre piste : un groupe LDAP « gadz ».
5. **Relecture des rôles plus fréquente** (optionnel) : relire les groupes LDAP une fois par jour
   au lieu d'à la connexion, pour qu'un retrait de groupe s'applique vite.

### Points à trancher (bureau)

- Qui publie et qui épingle : faut-il séparer (ex. tout le monde dans les teams publie, seule la
  comm épingle) ?
- `zikfet` (team_kfet) doit-il rester publiant d'infos et d'événements ?
- Voir le solde et les consos des autres : tout PG (actuel, comme le site Kfet) ou réservé à
  admin/zikfet (`KFET_OTHERS_PAGE_ROLES=admin,zikfet`) ?
- MT et ViziO doivent-ils vraiment être admin Kinapp (ils le sont aujourd'hui) ?
- Originaux photos : tout le monde, ou un groupe (phot_ss, bureau) ?
- Conscrits : option `is_conscrit`, `is_gadz`, fiche Kfet, ou groupe LDAP ?
