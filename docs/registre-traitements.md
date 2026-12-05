# Registre des traitements : Kinapp

> **À faire relire par le bureau.** Ce registre et les pages Confidentialité / Mentions
> légales sont un minimum de bonne foi rédigé avec l'aide d'un outil, pas un avis
> juridique. Le bureau (responsable du traitement) doit les relire, les compléter et
> les tenir à jour. Les vraies coordonnées ne vont pas dans ce repo public : elles sont
> dans le `.env` (`KINAPP_LEGAL_*`) et dans la copie interne de ce registre.

Mise à jour : 2026-12-04.

## Fiche

| Rubrique | Contenu |
| --- | --- |
| Responsable du traitement | L'association qui gère la résidence (`KINAPP_LEGAL_ORG_NAME`), représentée par son président·e |
| Contact | Adresse du bureau (`KINAPP_LEGAL_CONTACT_EMAIL`) |
| Nom du traitement | Kinapp, portail des résidents |
| Finalités | Connexion des résidents avec leur compte niki ; annuaire interne ; consultation du compte Kfet (solde, historique, stats) et rechargement ; agenda et actus de la rez ; état des machines à laver ; affichage des cours de l'école dans l'agenda (option) |
| Base légale | Intérêt légitime de l'association à faire fonctionner la résidence pour ses membres (art. 6.1.f) ; exécution du service demandé pour le rechargement ; consentement pour les cours Lise (le PG saisit son identifiant, le retire en l'effaçant) |
| Personnes concernées | Résidents ayant un compte niki actif (~300) ; auteurs des contenus |
| Destinataires | Résidents connectés ayant accepté les règles d'usage (annuaire, et selon réglages solde/consos via la recherche Kfet) ; admins Kinapp (bureau, rezal) pour la maintenance ; HelloAsso pour un paiement (le PG est redirigé chez eux) ; Lise (ENSAM) reçoit l'identifiant Lise dans l'URL du flux iCal lu pour le PG |
| Transferts hors UE | Aucun par Kinapp (hébergement en propre). HelloAsso : voir leur politique |
| Sécurité | Accès réservé aux comptes niki actifs ; HTTPS ; comptes en lecture seule (par colonnes) sur niki et la Kfet ; aucun mot de passe stocké (vérifié par niki) ; secrets dans le `.env` hors repo ; limite de tentatives de connexion |

## Données

| Catégorie | Données | Source | Stockée dans Kinapp ? |
| --- | --- | --- | --- |
| Identité | identifiant niki, nom, prénom, mail | niki (lecture seule) | Oui, recopiée à chaque connexion |
| Infos de la rez | bucque, fam's, prom's, chambre (kgib's), téléphone | niki, fiche Kfet (lecture seule) | Copie légère (bucque, fam's, prom's, téléphone pour retrouver la fiche Kfet) |
| Saisies du PG | bucque, kgib's, fam's, prom's, « masquer mon numéro » | Le PG | Oui |
| Droits | groupes LDAP → rôles | LDAP (lecture seule) | Oui (liste des rôles) |
| Kfet | solde, consos, rechargements, stats | Kfet GestionKIN (lecture seule) | Non (lu à la demande, cache court) ; lien compte ↔ fiche Kfet |
| Rechargements | montant, fiche créditée, état, références HelloAsso | Kinapp + VM HelloAsso | Oui |
| Contenus | actus, événements, auteur | Les publiants | Oui |
| Cours de l'école | identifiant Lise (`2024-1234`, jamais de mot de passe), emploi du temps | Le PG (identifiant), Lise (flux iCal public, lecture seule) | Identifiant : oui, visible par le PG seul (masqué dans l'admin). Cours : non, cache mémoire 1 h, copie de secours 7 j max |
| Règles d'usage | version acceptée, date | Le PG | Oui |
| Technique | cookie de session, date de dernière connexion, journaux serveur | Kinapp | Oui |

Pas de donnée sensible (santé, opinions…), pas de mot de passe, pas de profilage.

## Durées de conservation

| Donnée | Durée |
| --- | --- |
| Profil Kinapp (compte local, saisies, règles acceptées, lien Kfet) | Jusqu'à suppression par le PG, ou `KINAPP_RETENTION_DAYS` (365 j par défaut) sans connexion : `manage.py purge_profils` (à lancer chaque jour par cron) |
| Rechargements | Gardés pour la comptabilité de l'asso (durée à fixer par le bureau) ; le lien vers le compte Kinapp est retiré à la suppression du profil |
| Actus et événements | Tant qu'ils sont utiles ; l'auteur est retiré à la suppression du profil |
| Cours Lise (cache) | 1 h, puis copie de secours 7 jours au plus ; effacés du cache quand l'identifiant change ou que le profil est supprimé |
| Sessions | Durée de session Django (2 semaines par défaut) ; effacées à la suppression du profil |
| niki, Kfet, LDAP | Hors Kinapp : règles propres à chaque outil |

## Droits des personnes

- **Accès** : page Profil et onglet Kfet ; pour un export complet, demande au bureau
  (l'admin Django donne le profil et les rechargements).
- **Rectification** : page Profil (saisies Kinapp) ; niki et la Kfet pour le reste.
- **Suppression** : Profil → « Supprimer mon profil Kinapp » (`POST /api/me/delete`).
  Efface compte local, profil, lien Kfet et sessions. Kinapp n'écrit **jamais** dans niki
  ni dans la Kfet : l'annuaire (lu dans niki) affiche encore la personne, il faut une
  demande au bureau pour la retirer de niki.
- **Opposition** : « masquer mon numéro » ; pour sortir de l'annuaire, demande au bureau.
- **Réclamation** : CNIL (cnil.fr).

## Règles d'usage

Acceptées à la première connexion (version `KINAPP_TERMS_VERSION`, changer la version
les redemande à tous). L'annuaire (`GET /api/annuaire`) est refusé tant qu'elles ne sont
pas acceptées. Texte : `frontend/src/pages/Legal.tsx` (`TERMS`).

## À compléter par le bureau

1. Les champs `KINAPP_LEGAL_*` du `.env` (nom de l'asso, adresse, contact, hébergeur).
2. La durée de conservation des rechargements (comptabilité).
3. Qui sont exactement les admins Kinapp et la liste des personnes ayant accès au serveur.
4. Le choix des réglages Kfet (`KFET_SEARCH_SHOW_BALANCE`, `KFET_OTHERS_PAGE_ROLES`) :
   aujourd'hui un résident connecté peut voir le solde et les consos d'un autre. La page
   Confidentialité le dit tel quel ; à restreindre si le bureau le juge préférable.
5. Les cours Lise : vérifier que les conditions d'utilisation de l'école permettent de lire le
   flux iCal public pour les élèves qui le demandent, et prévenir la DSI de l'ENSAM si le
   bureau le juge utile. Le flux est public : quiconque connaît un identifiant voit l'EDT.
6. La procédure en cas de fuite de données (qui prévient qui, sous 72 h à la CNIL si risque).
