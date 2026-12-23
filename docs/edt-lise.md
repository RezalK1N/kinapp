# Cours de l'école (Lise) dans l'agenda

Étude et mise en place du 2026-12-05.

## D'où vient l'emploi du temps

Lise est le portail scolaire de l'ENSAM. better-lise (appli open source de gadz, MIT,
`github.com/LouisChabanon/better-lise`, fichier `actions/GetCalendar.ts`) montre que
Lise publie l'EDT de chaque élève dans un **flux iCal public** :

```
https://lise.ensam.eu/ical_apprenant/<identifiant Lise>
```

- Identifiant au format `2024-1234` (better-lise le valide avec `^\d{4}-\d{4}$`).
- **Aucune connexion, aucun mot de passe.** better-lise n'utilise le mot de passe Lise que
  pour les notes et absences (scraping JSF avec `JSESSIONID`) : voir `notes-absences.md`.
- Chaque `VEVENT` donne `DTSTART`, `DTEND`, `SUMMARY`, `LOCATION` (salle), `UID`, et une
  `DESCRIPTION` en lignes `- MODULES : …`, `- TYPE_ACTIVITE : CM|ED_TD|TPS|EXAMEN|PROJET|…`,
  `- GROUPES : …`, `- INTERVENANTS : …`, `- DESCRIPTION : …` (texte libre, souvent vide ;
  ses retours à la ligne arrivent en suites d'espaces). Vu dans un vrai flux le 2026-12-06 :
  `SUMMARY` n'est qu'une suite de codes (`FITE_S7_GICA_AI_2627 (ED_TD) …`), types
  `CM`, `ED_TD`, `TPS`, `TEST`, `TEST_OH`, `MANIF`, `INDISP` (vacances).
- better-lise appelle le flux en `http://`. Kinapp utilise `https://` par défaut
  (`LISE_ICAL_URL`), sans suivre de redirection.

Non vérifié (Lise n'est pas joignable depuis l'environnement de dev de Claude) :
le https, le fuseau des dates (`TZID`, flottant ou `Z`) et la profondeur du flux (semestre,
année). À tester avec un vrai identifiant :

```sh
curl -sI https://lise.ensam.eu/ical_apprenant/<ID>        # 200 et text/calendar ?
curl -s  https://lise.ensam.eu/ical_apprenant/<ID> | grep -m3 DTSTART
```

Si un cours de 8h s'affiche à 9h ou 10h dans Kinapp, mettre `LISE_Z_IS_LOCAL=1`.

## Choix

- Le PG saisit **une fois** son identifiant Lise dans son profil (`Profile.lise_id`).
  Jamais de mot de passe, rien à chiffrer.
- Le **serveur** lit le flux (pas le téléphone : Lise est sans CORS, et http dans
  better-lise), et seulement pour l'identifiant du PG connecté : `GET /api/edt` n'accepte
  aucun identifiant en paramètre.
- Rien en base : cache mémoire d'1 h par identifiant, copie de secours 7 jours, pas de
  nouvel essai pendant 10 min après un échec. Clés de cache et journaux par empreinte HMAC
  (clé `SECRET_KEY`) : l'identifiant n'apparaît jamais dans les logs (les erreurs de
  `requests` contiennent l'URL : seul leur type est journalisé).
- Cours séparés de `content.Event` : un EDT est personnel, il n'a rien à faire dans la
  table partagée des événements de la rez.
- Lise en panne : la grille garde la copie de secours avec « Lise ne répond pas : cours
  tels qu'ils étaient … », sinon un message, et l'agenda de la rez marche comme avant.

## Risques

- Le flux est public : quiconque connaît un identifiant voit l'EDT correspondant (c'est
  déjà le cas sur Lise). Kinapp ne peut pas vérifier que l'identifiant saisi est le bon,
  il ne l'expose à personne d'autre et ne permet pas d'en interroger un autre.
- RGPD : identifiant Lise = donnée personnelle, base = consentement (saisie volontaire,
  retrait en l'effaçant). Registre et page Confidentialité à jour.
- Conditions d'utilisation de l'école : on lit l'export prévu pour s'abonner dans un
  agenda, au plus une fois par heure et par PG. À valider par le bureau (prévenir la DSI ?).
- Si Lise change l'URL ou la forme de la description : seuls les cours passent en
  « indisponible » ; au pire le titre brut (`SUMMARY`) est affiché.

## Code

- `backend/ecole/lise.py` : lecture et analyse de l'iCal (sans dépendance), cache,
  `forget()` appelé quand l'identifiant change et à la suppression du profil.
- `backend/ecole/views.py` : `GET /api/edt?from=&to=` (62 jours max), toujours 200 :
  `available`, `reason` (`no_id`, `not_configured`, `unreachable`), `stale`, `updated_at`,
  `has_courses`, `events` (même forme que les événements, `source = "ecole"`, `kind`,
  `kind_class` = `cm` / `ed` / `tp` / `exam` / `autre`).
- `PATCH /api/me {"lise_id": "2024-1234"}` (vide = effacer).
- Front : `Agenda.tsx` (case « Afficher mes cours (Lise) », mémorisée dans le navigateur),
  `Profile.tsx` (`LiseForm`), couleurs `--ev-cm`, `--ev-ed`, `--ev-tp`, `--ev-ecole` dans `styles.css`.
- Noms de matières corrigés : `MODULE_TITLES` dans `ecole/lise.py`.

## Déploiement

1. La VM Kinapp doit joindre `lise.ensam.eu:443` en sortie.
2. `manage.py migrate` (`accounts/0008_lise_id`).
3. Tester avec son propre identifiant, vérifier l'heure d'un cours connu.
