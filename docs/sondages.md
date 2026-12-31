# Sondages

Page `/sondages` (tuile dans Services, bandeau sur l'accueil tant qu'un sondage ouvert attend ta
réponse), à la place des Google Forms. Rien à voir avec les votes d'élection (`docs/votes.md`).
Code : `backend/surveys/` (règles dans `rules.py`, notifications dans `notify.py`),
`frontend/src/pages/Surveys.tsx` (liste, réponse, suivi), `SurveyForm.tsx` (écriture),
`components/SurveyQuestion.tsx`, `SurveyResults.tsx`, `surveys.ts`, `surveys.css`.

## Qui crée, pour qui

Com int, les Zidents et les admins. Le sondage s'adresse à toute la rez, à des prom's (deux cochées =
une biprom's) ou à des boquettes, jamais un mélange prom's et boquettes.

| Qui crée | En ligne tout de suite | Après validation |
| --- | --- | --- |
| Com int, admin | partout | |
| Zident | sa boquette | toute la rez, prom's (Com int ou admin), autre boquette (son Zident ou Com int) |

Les droits viennent des rôles de la page Administration (`content/rights.py`), relevés dans
`rules.level` pour qu'un Zident puisse proposer à une autre boquette et qu'un admin publie partout.

## Notification : Com int d'abord

L'auteur coche « Prévenir par une notification ». Elle ne part **jamais** sans l'accord de Com int, même
pour un admin ou pour un Zident dans sa boquette. Le sondage, lui, peut être en ligne pendant ce temps.
Com int peut accepter le tout, accepter sans notification, ou refuser.
« Com int » = un PG qui a un rôle avec le droit « valider » sur « Tout le monde », hors rôle verrouillé des
admins (`rules.is_com_int`). Un membre de Com int n'attend personne pour ses propres sondages.
La notification part une seule fois, à ceux qui n'ont pas encore répondu et dont le réglage est « Toutes ».

## Questions et réponses

Choix unique, choix multiples, texte libre, note de 1 à 5, date ou créneau (l'auteur propose des
créneaux et chacun coche ceux qui lui vont ; sans créneau, chacun donne sa date). Chacune peut être
obligatoire. Une réponse par PG, modifiable jusqu'à la clôture (un an au plus). Dès la première réponse,
les questions, l'anonymat et les destinataires ne changent plus. Une clôture est définitive.

## Résultats

Seulement pour les « admins du sondage » : l'auteur et les PG qu'il désigne. Ni les autres PG, ni les admins de
Kinapp, ni Com int. Export CSV (séparateur `;`, lisible par Excel). Seul l'auteur modifie ou supprime ; un PG
désigné voit, exporte et peut clore. Un valideur peut retirer un sondage, sans en voir les réponses.

## Anonymat

- Avec les noms : dit au PG avant qu'il réponde, avec la liste de ceux qui le liront.
- Anonyme : aucun nom, aucune date, ni à l'écran ni dans l'export. Pour qu'on puisse modifier sa réponse, elle
  est retrouvée par une empreinte (HMAC) jusqu'à la clôture, puis l'empreinte est remplacée par du hasard et le
  secret effacé (`rules.settle`, à la première lecture après la clôture ou par `purge_profils`).
- Limites : avant la clôture, quelqu'un qui aurait la base **et** le `.env` du serveur pourrait faire le lien. Et si
  très peu de gens répondent, le contenu d'une réponse peut suffire à deviner son auteur.

## Conservation

Le sondage et ses réponses sont effacés `KINAPP_SURVEY_DAYS` (365) jours après la clôture (`purge_profils`). Les
réponses d'un PG partent avec son profil, sauf celles déjà anonymisées.
