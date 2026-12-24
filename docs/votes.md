# Votes et élections

Page `/votes` (tuile « Votes » dans Services, bandeau sur l'accueil quand une séance est ouverte).
Code : `backend/votes/` (règles dans `ballot.py`), `frontend/src/pages/Votes.tsx` (électeur),
`VotesManage.tsx` (organisateur), `VoteDoor.tsx` (écran des codes), `votes.ts`, `votes.css`.

## Qui organise

La permission **« Organiser les votes »** d'un rôle (Administration → Rôles). Les admins l'ont
d'office. Un rôle qui n'a que cette permission n'ouvre pas la page Administration.

## Déroulé

1. **Préparer** : une séance (« Élections des boquettes ») et ses votes. Un vote = un titre, une
   association, des personnes ou des teams, un temps, un nombre de choix, et qui vote (tous les
   présents, ou une prom's / une association). Le vote blanc est toujours proposé ; un choix seul en
   lice reçoit un « Contre ».
2. **Ouvrir la séance** : l'« Écran des codes » (tablette, projecteur) affiche le code de l'entrée.
   Chaque PG le tape dans Kinapp : il est présent. Option : un organisateur valide chaque arrivée.
   Quelqu'un sans téléphone à jour s'ajoute à la main (écrit dans le journal, nombre montré à tous).
3. **Démarrer l'amphi** : le code de l'entrée ne marche plus (automatique au premier vote lancé).
   Un retardataire s'ajoute à la main.
4. **Lancer un vote** : l'écran affiche le code de ce vote, à taper pour ouvrir son bulletin. Le
   temps se prolonge ou s'arrête à la main.
5. **Contrôler** : à la fin du temps, les organisateurs voient qui a voté et peuvent retirer le vote
   d'un absent (possible aussi pendant le vote). Le nombre de votes retirés est montré avec le résultat.
6. **Dépouiller**, puis **publier** : avant la publication, seuls les organisateurs voient le résultat.
   « Nouveau tour » prépare un vote avec les choix gardés.

Séance « à distance » (case « Seuls les présents votent » décochée) : pas de code, chaque PG concerné
vote d'où il veut, aucun retrait possible.

## Sécurité

- **Codes** : 6 chiffres tirés d'un secret propre à la séance ou au vote (HMAC), renouvelés toutes les
  30 s, le précédent encore accepté. 10 erreurs par PG puis 5 min d'attente.
- **Limite connue** : un présent peut transmettre les deux codes en direct à un absent, qui vote avec
  son propre compte. C'est pour ça que les organisateurs relisent la liste des votants et comptent la
  salle ; la validation à la porte évite le problème.
- **Une voix par PG** : contrainte unique en base et verrou sur le scrutin (testé avec 120 PG votant
  3 fois chacun en même temps sous PostgreSQL : 120 bulletins).
- **Prom's** : celle de la Kfet, de niki ou de l'arbre, jamais celle saisie dans le Profil.
- **Secret** : les organisateurs voient qui a voté, jamais pour qui. Pour pouvoir retirer le vote d'un
  absent, un lien chiffré entre le PG et son bulletin existe **jusqu'au dépouillement**, puis lien et
  bulletins sont détruits (pas de recomptage possible). Pendant ce temps, quelqu'un qui aurait à la
  fois la base et le `.env` du serveur pourrait techniquement faire le lien.
- **Pas de retrait à la carte** : aucun résultat n'existe avant le dépouillement et aucun retrait après.
- Lancement, arrêt, retraits, ajouts à la main, dépouillement : écrits dans le journal.
- Présents et votants effacés `KINAPP_VOTE_DAYS` (30) jours après la séance (`purge_profils`) ; les
  résultats restent.

## NFC

Écarté comme sécurité (2026-12-24) : une carte ordinaire contient un lien fixe, facile à transférer, et sur
iPhone elle ouvre Safari, pas l'appli installée. Une carte à l'entrée peut quand même servir de
raccourci : y écrire l'adresse de la page `/votes`.
