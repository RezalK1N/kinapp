# Notes et absences (Lise)

Onglets Notes (`/notes`) et Absences (`/absences`) de Services, 2026-12-22.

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
- Le total d'heures n'est pas dans Lise : table « UE et heures » de `/admin` (rôle `rezal`,
  à la prochaine connexion), remplie par
  `manage.py ue_import heures.xlsx [--onglet NOM] [--apply]` (essai à blanc par défaut ; colonnes
  nom et heures, et si possible code, semestre, mots-clés). UE inconnue = heures seules.
- Lise ne donne pas de code pour une absence : on cherche le code, le nom ou les mots-clés de l'UE
  dans l'intitulé du cours (`ecole/ue.py`). Deux UE possibles = aucune.
- Les heures restantes ne s'affichent pas si une absence n'a pas pu être lue.

## API

- `POST /api/lise/connect` `{lise_id, password, remember}`, `POST /api/lise/disconnect` (tous les appareils)
- `GET /api/lise/notes|absences` : copie, sans toucher à Lise. `POST` : relit Lise.
  401 `lise_login` = mot de passe à redonner, 502 = Lise a changé, 503 = Lise en panne.

## Vérifier sur le vrai Lise

Codé sans compte Lise : seule la page de connexion a été vue. À faire une fois sur la VM :

```sh
docker compose exec api python manage.py lise_essai 2024-1234
```

Le mot de passe est demandé sans s'afficher et n'est pas gardé ; la sortie ne contient ni note ni
matière. En cas d'échec, elle liste les menus vus : corriger `PAGES` dans `ecole/scolarite.py`.

Réglages : `LISE_PORTAL_*` (`LISE_PORTAL_URL` vide = onglets coupés).
