# Registre des traitements : Kinapp

> **À faire relire par le bureau.** Ce registre et les pages Confidentialité / Mentions
> légales sont un minimum de bonne foi rédigé avec l'aide d'un outil, pas un avis
> juridique. Le bureau (responsable du traitement) doit les relire, les compléter et
> les tenir à jour. Les vraies coordonnées ne vont pas dans ce repo public : elles sont
> dans le `.env` (`KINAPP_LEGAL_*`) et dans la copie interne de ce registre.

Mise à jour : 2026-12-25 (sondages).

## Fiche

| Rubrique | Contenu |
| --- | --- |
| Responsable du traitement | L'association qui gère la résidence (`KINAPP_LEGAL_ORG_NAME`), représentée par son président·e |
| Contact | Adresse du bureau (`KINAPP_LEGAL_CONTACT_EMAIL`) |
| Nom du traitement | Kinapp, portail des résidents |
| Finalités | Connexion des résidents avec leur compte niki ; annuaire interne ; consultation du compte Kfet (solde, historique, stats) et rechargement ; agenda et informations de la rez ; notifications push des nouvelles informations et du solde Kfet bas (option) ; état des machines à laver ; affichage des cours de l'école dans l'agenda (option) ; consultation par le PG de ses propres notes et absences (option) ; galerie des photos de la vie de la rez (albums choisis par les admins) ; accès de chaque PG aux dossiers d'équipe du NAS que le NAS lui ouvre déjà, et édition de documents en ligne (onglet Drive) |
| Base légale | Intérêt légitime de l'association à faire fonctionner la résidence pour ses membres (art. 6.1.f) ; exécution du service demandé pour le rechargement ; consentement pour les cours Lise (le PG saisit son identifiant, le retire en l'effaçant) et pour les notes et absences (connexion volontaire, retirée par « Oublier mon accès à Lise ») ; consentement pour les notifications (autorisation demandée par le navigateur, retirée dans le Profil ou les réglages de l'appareil) |
| Personnes concernées | Résidents ayant un compte niki actif (~300) ; auteurs des contenus |
| Destinataires | Résidents connectés ayant accepté les règles d'usage (annuaire, et selon réglages solde/consos via la recherche Kfet) ; admins Kinapp (bureau, rezal) pour la maintenance ; HelloAsso pour un paiement (le PG est redirigé chez eux) ; Lise (ENSAM) reçoit l'identifiant Lise dans l'URL du flux iCal lu pour le PG, et le mot de passe de l'école quand le PG ouvre ses notes ou absences ; le service push du navigateur (Google FCM, Apple, Mozilla, Microsoft) transporte chaque notification, chiffrée de bout en bout (RFC 8291) |
| Transferts hors UE | Aucun par Kinapp (hébergement en propre). HelloAsso : voir leur politique. Notifications : les services push (Google, Apple, Microsoft, Mozilla) peuvent traiter l'adresse d'abonnement et des métadonnées (heure, taille) hors UE ; le contenu leur est illisible |
| Sécurité | Accès réservé aux comptes niki actifs ; photos servies seulement après contrôle de la session, NAS jamais exposé (seul le serveur Kinapp le lit, compte en lecture seule) ; HTTPS ; comptes en lecture seule (par colonnes) sur niki et la Kfet ; aucun mot de passe niki stocké (vérifié par niki) ; mot de passe de l'école (Lise) gardé seulement si le PG coche « Rester connecté », chiffré avec une clé dont la moitié n'existe que dans un cookie HttpOnly de son appareil ; secrets dans le `.env` hors repo ; limite de tentatives de connexion ; Drive : mot de passe vérifié par niki puis transmis une seule fois au NAS pour ouvrir la session du PG, jamais stocké ; seul le jeton de session NAS est gardé, chiffré ; droits appliqués par le NAS lui-même ; fichiers téléchargés servis en pièce jointe (jamais exécutés dans Kinapp) ; éditeur de documents hébergé sur le serveur Kinapp, sans service extérieur |

## Données

| Catégorie | Données | Source | Stockée dans Kinapp ? |
| --- | --- | --- | --- |
| Identité | identifiant niki, nom, prénom, mail | niki (lecture seule) | Oui, recopiée à chaque connexion |
| Infos de la rez | bucque, fam's, prom's, chambre (kgib's), téléphone | niki, fiche Kfet (lecture seule) | Copie légère (bucque, fam's, prom's, téléphone pour retrouver la fiche Kfet) |
| Saisies du PG | bucque, nom et prénom (s'il corrige ceux de niki), kgib's, fam's, prom's, « masquer mon numéro », photo de profil (facultative, WebP 256 px sans EXIF, original jamais gardé ; affichée à côté de ses informations) | Le PG | Oui |
| Bool'ss et « j'aime » | bool'ss demandés (nom, boquette, état, réponse, validé par qui) ; informations aimées (seul le nombre est affiché) | Le PG ; les admins ou le Zident de la boquette pour la réponse | Oui |
| Droits | groupes LDAP → rôles | LDAP (lecture seule) | Oui (liste des rôles) |
| Kfet | solde, consos, rechargements, stats | Kfet GestionKIN (lecture seule) | Non (lu à la demande, cache court) ; lien compte ↔ fiche Kfet |
| Rechargements | montant, fiche créditée, état, références HelloAsso | Kinapp + VM HelloAsso | Oui |
| Pages des boquettes | texte, logo et photo de la page ; membres affichés (bucque, nom, prénom, fam's, prom's, photo de profil), rôle dans la boquette, « ne plus m'afficher » | Le Zident de la boquette ; membres : groupe LDAP géré dans niki | Texte, rôle et masquage seulement ; la liste des membres est relue dans le LDAP |
| Contenus | informations (objet, message, jusqu'à 10 photos recompressées par le serveur en WebP 2048 px sans EXIF ni GPS, l'original n'est jamais gardé ; jusqu'à 5 PDF gardés tels quels, lus seulement par qui voit l'info ; tags ; épinglage), événements, auteur (affiché : bucque, nom, fam's) | Les publiants (rôles de la page Administration) ; une proposition est lue par ses valideurs (Com int, admins, Zident de l'association) avant publication | Oui |
| Modération | rôles attribués par login, journal des changements de droits, validations et suspensions (qui, quand, quoi ; jamais le titre d'une publication d'association), suspensions (date de fin, motif, visible du PG concerné) | PG qui gèrent les rôles ou ont la permission journal / suspension | Oui |
| Notifications | par appareil : adresse d'abonnement (`endpoint` du service push), clés de chiffrement publiques du navigateur, dates de création et de dernier passage ; par compte : choix toutes / épinglées / aucune, « solde Kfet bas » oui / non, et si le solde est sous le seuil (oui / non, jamais le montant) | Le navigateur du PG, après son autorisation | Oui (table `notifs_pushsubscription`, champs `Profile.notif_level` et `notif_balance`, `KfetLink.balance_low`) |
| Cours de l'école | identifiant Lise (`2024-1234`, jamais de mot de passe), emploi du temps | Le PG (identifiant), Lise (flux iCal public, lecture seule) | Identifiant : oui, visible par le PG seul (masqué dans l'admin). Cours : non, cache mémoire 1 h, copie de secours 7 j max |
| Notes et absences | identifiant et mot de passe de l'école (option), cookies de session Lise, dernière copie des notes (matière, note, appréciation, intervenant) et absences (motif compris) | Le PG, Lise (avec le compte du PG, lecture seule) | Oui, un bloc chiffré par appareil (table `ecole_lisedevice`), illisible sans la clé de l'appareil ; rien dans l'admin |
| Moyennes (vote) | code Lise d'une évaluation et ligne de l'Excel choisie, jamais la note ni la moyenne | Le PG | Oui (table `ecole_evaluationvote`), jusqu'à la fin du vote sur ce code (5 votes) : il ne reste alors que le lien code / évaluation, sans nom. Effacé aussi avec le profil |
| Photos | images où des résidents sont reconnaissables (albums publiés), chemin et date du fichier, demandes de retrait (photo, demandeur, motif) | NAS de l'asso, dossiers des phot'ss (compte en lecture seule) | Copie réduite (400 et 1600 px, sans EXIF ni GPS) des photos des albums publiés ; jamais l'original |
| Arbre des fam's | prom's, fam's, bucque, nom, prénom, téléphone des PG des prom's 210 à 226 (anciens compris) | Tableau « Généalogie des fam'ss » tenu par les PG (import `manage.py fams_import`), téléphone niki à jour si le compte est rapproché | Oui (table `fams_famsmember`). Montré seulement aux PG de la même fam's, dans l'arbre de leur fam's ; « masquer mon numéro » respecté |
| Drive | compte NAS du PG, jeton de session NAS (chiffré), dates ; noms et contenus des fichiers des dossiers d'équipe ouverts par le PG ; documents ouverts dans l'éditeur (chemin, dates) | NAS de l'asso, avec le compte du PG (ses droits, rien de plus) | Jeton de session : oui (table `drive_drivesession`). Fichiers : non, relayés à la demande ; un document en cours d'édition est gardé par l'éditeur le temps de l'édition puis réenregistré sur le NAS |
| Nouveau site Kfet (en test) | copie des fiches Kfet (bucque, fam's, prom's, nom, prénom, mail, téléphone, description, solde, chrono) ; opérations (produits, montants, auteur, adresse IP du poste) ; participants des repas ; droits de caisse ; clés d'export (empreinte) ; journal d'administration | Kfet GestionKIN (lecture seule), débucqueurs | Oui, visible pendant les tests de la team Rézal et des trésoriers (groupe Grip'ssO), qui peuvent exporter soldes et opérations |
| Votes et élections | noms des candidats ; PG présents à une séance (validé ou ajouté par qui) ; PG ayant voté à un scrutin (vu des organisateurs, jamais pour qui) ; bulletins sans nom, reliés à leur auteur par un lien chiffré jusqu'au dépouillement seulement (retrait du vote d'un absent) ; résultats | Les organisateurs, les électeurs | Oui (tables `votes_*`) |
| Sondages | questions, réponses (avec l'identifiant du PG et la date, ou sans rien de tel si le sondage est anonyme : une empreinte sert à modifier sa réponse jusqu'à la clôture, puis elle est effacée), PG désignés pour lire les résultats | Com int, Zidents et admins (questions), les PG visés (réponses). Lues seulement par l'auteur du sondage et ceux qu'il désigne, affichés avant de répondre | Oui (tables `surveys_*`) |
| Règles d'usage | version acceptée, date | Le PG | Oui |
| Technique | cookie de session, date de dernière connexion, journaux serveur | Kinapp | Oui |

Pas de profilage. Pas de mot de passe niki ; mot de passe de l'école seulement à la demande du PG (voir
« Notes et absences »). Le motif d'une absence peut toucher à la santé (« Maladie ») : il n'est montré
qu'au PG lui-même et n'est stocké que chiffré.

## Durées de conservation

| Donnée | Durée |
| --- | --- |
| Profil Kinapp (compte local, saisies, règles acceptées, lien Kfet) | Jusqu'à suppression par le PG, ou `KINAPP_RETENTION_DAYS` (365 j par défaut) sans connexion : `manage.py purge_profils` (à lancer chaque jour par cron) |
| Rechargements | Gardés pour la comptabilité de l'asso (durée à fixer par le bureau) ; le lien vers le compte Kinapp est retiré à la suppression du profil |
| Journal de l'administration | `KINAPP_LOG_DAYS` (365 j par défaut), effacé par `manage.py purge_profils` |
| Suspensions | Effacées avec le profil |
| Votes | Bulletins et liens : détruits au dépouillement. Présents et votants : `KINAPP_VOTE_DAYS` (30 j) après la séance, effacés par `purge_profils` (la suppression du profil ne les efface pas avant, pour qu'on ne puisse pas voter deux fois). Résultats : gardés |
| Sondages | `KINAPP_SURVEY_DAYS` (365 j) après la clôture, effacés par `purge_profils`. À la suppression du profil : ses réponses aussi, sauf celles déjà anonymisées |
| Rôle affiché sur la page d'une boquette | Jusqu'à son retrait par le Zident ou à la suppression du profil (« ne plus m'afficher » est gardé, pour rester respecté) |
| Photo de profil, bool'ss, « j'aime » | Jusqu'au retrait par le PG ou à la suppression du profil |
| Informations et événements | Tant qu'ils sont utiles ; l'auteur est retiré à la suppression du profil. Épinglage à l'accueil : 7 jours au plus |
| Abonnements aux notifications | Jusqu'à ce que le PG coupe les notifications sur l'appareil, que le service push réponde que l'abonnement n'existe plus (effacé au premier envoi raté), ou suppression du profil (cascade). 10 appareils au plus par compte |
| Cours Lise (cache) | 1 h, puis copie de secours 7 jours au plus ; effacés du cache quand l'identifiant change ou que le profil est supprimé |
| Notes et absences | 12 h, ou 180 jours si le PG coche « Rester connecté » ; effacées par « Oublier mon accès à Lise » (tous les appareils), la déconnexion de Kinapp (cet appareil) ou la suppression du profil. Accès expirés effacés chaque jour par `purge_profils` |
| Photos (copies réduites) | Tant que l'album est publié et la photo présente sur le NAS ; effacées quand la photo disparaît du NAS. Une photo retirée n'est plus montrée (le fichier du NAS se supprime à part, par le bureau). Demandes de retrait : gardées pour la trace, le demandeur est retiré à la suppression de son profil |
| Accès à la reconnaissance des visages (liste des PG autorisés par un admin) | Jusqu'au retrait par un admin ou à la suppression du profil |
| « Mes photos », personnes inscrites (**biométrie**, accord explicite, art. 9.2.a) : 2 à 4 photos de référence, vues une fois par un admin ; empreinte du visage, et au plus 12 visages sûrs de la même personne ; photos où elle est reconnue ; date et version de l'accord. Fichiers chiffrés, rien dans les sauvegardes | Photos de référence : jusqu'au calcul de l'empreinte, 90 jours au plus. Le reste : jusqu'au retrait de l'accord ou de l'accès, à la suppression du profil, 1 an au plus sans nouvel accord |
| « Mes photos », autres personnes visibles dans les albums cochés par un admin (**biométrie, base légale à régler** : voir l'AIPD et l'avis demandé à la CNIL) : empreinte calculée en mémoire pour la comparaison ; nombre de visages par photo | Empreinte : le temps de lire la photo, jamais écrite. Nombre de visages : avec la photo |
| Arbre des fam's | Jusqu'au prochain import du tableau (qui remplace tout, sauf les fiches corrigées à la main) ; une personne peut demander au bureau le retrait de son numéro ou de sa fiche (fiche corrigée et verrouillée dans l'admin). **À valider par le bureau** : information des anciens dont le numéro est montré à leur fam's |
| Drive | Session NAS : 7 jours (`DRIVE_SESSION_HOURS`), ou jusqu'à « Déconnecter le Drive » ou la suppression du profil (session fermée sur le NAS). Sessions d'édition : 24 h. Copies de travail de l'éditeur : effacées par l'éditeur après l'enregistrement |
| Nouveau site Kfet | Pendant les tests : jusqu'à la prochaine copie, qui efface tout. Ensuite : durée comptable **à fixer par le bureau** (opérations et adresses IP) |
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
- **Opposition** : « masquer mon numéro » ; notifications : Profil → « Aucune » ou « Couper sur
  cet appareil », ou réglages du téléphone ; pour sortir de l'annuaire, demande au bureau.
- **Droit à l'image** : sur chaque photo, « Demander le retrait » la masque tout de suite
  pour tous ; un admin confirme ou remet la photo (admin Django → Demandes de retrait).
  Pour l'effacer du NAS, demande au bureau.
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
   Même question, plus forte, pour les notes et absences : Kinapp y utilise le compte de l'école du
   PG, ce que sa charte informatique peut interdire (mot de passe confié à un tiers).
6. Les notifications sont proposées à la première ouverture et réglées sur « toutes » une fois
   acceptées (choix de Rézal, 2026-12-05) : à confirmer, et rappeler aux publiants qu'une info
   part en notification chez tout le monde (pas de donnée personnelle d'un tiers dans l'objet).
7. La procédure en cas de fuite de données (qui prévient qui, sous 72 h à la CNIL si risque).
