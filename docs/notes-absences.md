# Notes et absences (Lise)

Onglets Notes (`/notes`), Moyennes (`/moyennes`) et Absences (`/absences`) de Services, 2026-12-22.

## D'où elles viennent

Lise n'a pas d'API et ne montre notes et absences qu'une fois connecté (contrairement à
l'emploi du temps, voir `edt-lise.md`). Kinapp ouvre une session avec le compte du PG et lit
les deux pages, comme better-lise (MIT, `github.com/LouisChabanon/better-lise`).

1. `POST /login` (`username`, `password`) : 302 et cookie `JSESSIONID`. C'est le formulaire de
   Lise, pas l'authentification centrale (Microsoft), donc pas de double authentification.
2. `GET /` : formulaire JSF. Ajax « chargerSousMenu » pour ouvrir un sous-menu de la barre
   latérale, puis envoi du formulaire avec le numéro de l'entrée (`form:sidebar_menuid`).
3. Tableaux `form:dataTableFavori` (notes) et `form:table` (absences), colonnes lues par position.

L'entrée est cherchée par son nom ; les numéros de better-lise ne servent que d'indice.
Page non reconnue = erreur affichée, jamais une liste vide.

## Faut-il retaper son mot de passe ?

Une fois par appareil, si on coche « Rester connecté sur cet appareil » (180 jours).
- Le mot de passe de l'école est chiffré avec le `SECRET_KEY` **et** une clé aléatoire qui n'est
  que dans un cookie HttpOnly de l'appareil (`ecole/coffre.py`). La base, une sauvegarde ou le
  `.env` ne suffisent pas à le relire. Limite : le serveur le voit en clair pendant la lecture,
  donc un serveur compromis pourrait le capter.
- Case non cochée : seuls les cookies Lise et la copie sont gardés, 12 h.
- Mot de passe refusé par Lise (changé) : oublié et redemandé, jamais réessayé. Trois refus =
  15 minutes d'attente, par PG et par compte Lise visé.
- Revers : pas de lecture en tâche de fond, donc pas de notification « nouvelle note ».

La dernière copie s'affiche tout de suite ; Lise est relue si elle a plus de 30 minutes.

## Tri, UE et règle des 20 %

- Notes : tri par date (celle de Lise), matière ou semestre, filtre par semestre. Semestre et UE
  sont lus dans le code Lise (`FITE_S7_MDSA_DS1` -> S7, MDSA ; forme vue dans better-lise, à
  confirmer sur de vrais codes).
- Absences : vue générale, et vue par UE avec heures non justifiées, part du total de l'UE et
  heures restantes avant 20 % (`LISE_ABSENCE_LIMIT_PERCENT`). Une absence sans motif compte
  comme non justifiée ; tout autre motif que « Non excusé » compte comme justifié.
- Le total d'heures n'est pas dans Lise, et l'emploi du temps iCal ne remonte pas avant la semaine
  en cours (vérifié le 2026-12-23) : impossible d'y compter les heures d'une UE. Les heures livrées
  (migration `ecole/0004`, 1A et 2A) viennent de better-lise (`ue_data.json`, licence MIT). Table « UE et heures » de `/admin` (rôle `rezal`,
  à la prochaine connexion), corrigeable à la main ou par
  `manage.py ue_import heures.xlsx [--onglet NOM] [--apply]` (essai à blanc par défaut ; colonnes
  nom et heures, et si possible code, semestre, mots-clés). UE inconnue = heures seules.
- Lise ne donne pas de code pour une absence : on cherche le code, le nom ou les mots-clés de l'UE
  dans l'intitulé du cours (`ecole/ue.py`) : « UEI Réaliser-Système » = RESA. La « matière » n'est que
  le bloc (« UE Ingénierie »). RESI (1A) ou RESA (2A) : année lue dans les codes de l'emploi du temps
  du PG, sinon dans son identifiant ; S7 ou S8 : date (S7 d'août à janvier). Deux UE possibles = aucune.
- Les heures restantes ne s'affichent pas si une absence n'a pas pu être lue.

## Moyennes par UE

- Coefficients : l'Excel « Calcul des notes 2A » (onglets GIE et GIM), importé par
  `manage.py coefs_import <xlsx> [--apply]` (essai à blanc par défaut). Il nomme des enseignants :
  jamais dans le dépôt. Un nouvel import met à jour les lignes de même nom et garde leurs votes ;
  une ligne renommée perd les siens.
- L'Excel n'a pas les codes de Lise. Chaque PG relie ses notes à une ligne de l'Excel (ou « Pas dans
  l'Excel »). Au bout de 5 votes sur un code (`LISE_MOYENNES_VOTES`), le choix le plus voté vaut pour
  tous et la question n'est plus posée ; égalité en tête = le vote suivant départage. En attendant,
  chacun a sa moyenne avec son propre choix, marquée « provisoire ».
- On ne vote que pour une note qu'on a. Le nombre de votes est affiché, pas leur contenu.
- Un lien faux : `/admin` « codes Lise reliés », le corriger, ou le supprimer pour refaire voter.
- Calcul (`ecole/moyennes.py`), à chaque affichage, rien en base : moyenne pondérée des notes déjà
  tombées. Plusieurs notes sur une même ligne (« TPs ») = leur moyenne. Pas de note = ignorée, pas zéro.
  Moyennes de bloc (UEF, UEI, LV) pondérées par les coefficients d'UE. Pas de revalid'ss.
- Filière (GIE ou GIM) devinée par semestre avec les codes d'UE, modifiable à la main (gardé dans le
  navigateur). Votes séparés par filière.
- REPA (GIM) : les coefficients font 1,40, car chacun fait deux modules sur trois (usinage, fonderie,
  assemblage ; confirmé par Rézal le 2026-12-23). Kinapp divise par les coefficients des notes reçues,
  donc le module non fait ne compte pas. Usinage + fonderie fait 1,057 : l'Excel, qui ne divise pas,
  donne alors une moyenne 5,7 % trop haute, pas Kinapp.
- Supposé, à vérifier : une même évaluation a le même code Lise pour toute la prom's (sinon chaque
  code demande ses 5 votes).

## API

- `GET /api/lise/moyennes?S7=GIM`, `POST /api/lise/moyennes/vote` `{sheet, code, evaluation}` (null = pas dans l'Excel)
- `POST /api/lise/connect` `{lise_id, password, remember}`, `POST /api/lise/disconnect` (tous les appareils)
- `GET /api/lise/notes|absences` : copie, sans toucher à Lise. `POST` : relit Lise.
  401 `lise_login` = mot de passe à redonner, 502 = Lise a changé, 503 = Lise en panne.

## Vérifié sur le vrai Lise (2026-12-23, avec Rézal)

- Connexion et lecture bonnes : 71 notes lues, tableau complet ; menus et numéros conformes.
- La première page après une connexion prend 14 s (session construite par Lise), les suivantes 0,1 à
  3 s. Délais : 30 s par requête, 45 s en tout. Deux lectures à la fois par processus
  (`LISE_PORTAL_PARALLEL`, à garder sous `GUNICORN_THREADS` = 4) ; au-delà, 503 `busy` et l'appli
  réessaie toute seule.
- Absences : dates sur deux chiffres (« 12/11/26 »), motif vide si non justifiée.

Pour refaire l'essai (Lise a changé, nouvelle panne) :

```sh
docker compose exec api python manage.py lise_essai 2024-1234
```

Le mot de passe est demandé sans s'afficher et n'est pas gardé ; la sortie ne contient ni note ni
matière. En cas d'échec, elle liste les menus vus : corriger `PAGES` dans `ecole/scolarite.py`.

Réglages : `LISE_PORTAL_*` (`LISE_PORTAL_URL` vide = onglets coupés).
