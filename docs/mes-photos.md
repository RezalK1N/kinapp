# « Mes photos » : retrouver les photos où l'on apparaît

État au 2027-01-01 : plan, outil, deux essais (voir « Résultats »), et la fonction dans Kinapp (voir « Dans Kinapp »).

## Point ouvert : les personnes visibles qui ne sont pas inscrites

Chercher un volontaire oblige à calculer l'empreinte de tous les visages de chaque photo. Le
Comité européen de la protection des données juge illégal un système très proche (lignes
directrices 3/2019, exemple 6 : reconnaître des clients VIP consentants parmi des clients qui ne
le sont pas), même si les autres empreintes sont effacées aussitôt. Donc : essai seulement sur un
album où toutes les personnes visibles sont d'accord, et avis de la CNIL (ou autre issue de
l'AIPD) avant d'aller plus loin. Solution de repli sans biométrie : un bouton « Je suis sur cette
photo » que chacun utilise pour soi.

**Choix de Rézal (2027-01-01)** : d'abord « avis de la CNIL avant l'ouverture à tous » ; puis, le même jour, après la réponse de l'école
(l'asso n'est pas rattachée à elle et elle donne son accord) et un sondage de la promotion (tous d'accord), ouverture à tous ceux
qu'il ajoute. L'album n'est donc cherché que si un admin le coche, et l'avis de la CNIL reste à demander : ni l'école ni un
sondage ne peuvent donner l'accord à la place des autres prom's, des anciens ou des invités.

## Modèles et licences (vérifiés le 2026-12-31)

| Modèle | Rôle | Licence | Décision |
| --- | --- | --- | --- |
| InsightFace (buffalo, antelopev2, SCRFD) | tout | code MIT, mais **modèles réservés à la recherche non commerciale** | Écarté : une appli de résidence n'est pas de la recherche |
| YuNet (OpenCV Zoo) | trouver les visages | MIT | Retenu |
| SFace (OpenCV Zoo) | empreinte | Apache 2.0 ; entraîné sur CASIA-WebFace, VGGFace2 et MS-Celeb-1M, bases d'images prises sur le web | Retenu après l'essai |
| MagFace iResNet50 (Meng et al., CVPR 2021) | empreinte | Apache 2.0 (dépôt des auteurs) ; entraîné sur MS1MV2, tiré de MS-Celeb-1M : même zone grise que SFace sur l'origine des images | Ajouté le 2026-12-31, en plus de SFace |
| AdaFace, LVFace, EdgeFace | empreinte | poids soumis à la licence des images d'entraînement, ou recherche non commerciale | Écartés |
| AuraFace v1 (fal) | empreinte | Apache 2.0 ; entraîné sur des données annoncées comme utilisables commercialement | Écarté après l'essai : plus lent, plus d'oublis |

Piège : le dépôt d'AuraFace contient aussi quatre fichiers identiques à ceux d'InsightFace
(`scrfd_10g_bnkps`, `1k3d68`, `2d106det`, `genderage`, mêmes empreintes SHA-256). Seul
`glintr100.onnx` est à prendre.

Mesures faites sur 4 cœurs (Xeon 2,1 GHz), sans GPU, sur des visages publics (base LFW) :

| | SFace | AuraFace |
| --- | --- | --- |
| Empreinte d'un visage | 15 ms | 62 ms |
| Oublis, réglé à 1 fausse ressemblance sur 10 000 (visage de 93 px) | 1,4 % | 3,9 % |
| Idem, visage de 38 px | 2,5 % | 5,1 % |

Ouvrir une image de 24 Mpx et y trouver les visages prend environ 0,4 s. Avec 5 visages par photo :
0,5 à 0,7 s par photo, soit 2 à 3 h pour 15 000 photos, hors lecture du NAS. LFW est une base
facile (visages de face, personnalités publiques) : seul l'essai sur un vrai album dira ce que
donnent les soirées, les profils et le flou.

« Aucun envoi à l'extérieur » : depuis la version 1.29, `onnxruntime` (le moteur qui fait tourner les
modèles) envoie par défaut des statistiques d'usage à Microsoft. L'image fixe la 1.28, qui n'a pas ce
code, et pose `ORT_DISABLE_TELEMETRY=1` ; le pare-feu de la VM doit bloquer le reste.

## Résultats du premier essai (2026-12-31)

Album « Usin'ss 225-26 » (1449 photos, 5415 visages), un seul volontaire, sur la VM Kinapp. Rézal a confirmé
l'accord des personnes visibles. Photo de référence : l'avatar Kinapp (256 px). Tout a été effacé de la VM ensuite.

**Temps** (VM Kinapp, 1,5 cœur, NAS compris) : 0,9 s par photo avec SFace, 2,6 s avec AuraFace, soit 3,9 h ou 10,8 h
pour 15 000 photos. Cette VM a un processeur QEMU générique, **sans AVX** : pour une VM à part, choisir le
type de processeur « host » dans Proxmox.

**Erreurs et oublis.** Le volontaire avait coché 8 photos ; l'outil lui en a fait découvrir 7 autres, donc 15 vraies.

| Référence (SFace) | Retrouvées sans aucune erreur | Avec 5 erreurs au plus |
| --- | --- | --- |
| 1 photo | 5 sur 15 (seuil 0,44) | 6 |
| 4 photos de face, **médiane** des ressemblances | 8 sur 15 (seuil 0,41) | 8 |
| 4 photos de face, meilleure ressemblance | 0 | 4 |

- AuraFace avec 1 photo : 1 sur 15 sans erreur. **SFace est retenu.**
- Les 7 oublis sont tous de profil ou dans le noir. Baisser le seuil de YuNet à 0,5 y trouve les visages, mais pas
  la bonne personne. Ajouter une référence de profil (sombre) a fait exploser les erreurs.
- Donc pour l'inscription : **3 ou 4 selfies de face**, combinés par la médiane, seuil vers 0,41 à revoir.
- Limites : une seule personne ; seuils choisis après coup sur le même album ; 3 des 4 références venaient de cet
  album (la photo jugée et sa rafale étaient exclues de ses propres références) ; une photo que ni le volontaire
  ni l'outil n'ont vue n'est pas comptée ; les propositions sous les seuils n'ont pas toutes été revues.
  À refaire avec deux ou trois autres personnes avant de fixer le seuil.

## Amélioration après l'essai (2026-12-31)

Sans photo de la rez (tout est effacé) : visages publics, 120 personnes. Références : 4 photos plutôt de face
(LFW). À reconnaître : d'autres photos des mêmes personnes, souvent de profil (CPLFW), telles quelles, assombries
artificiellement et réduites à 32 px. Parmi 298 464 comparaisons avec quelqu'un d'autre, seuil réglé à 1 erreur
sur 10 000 :

| Réglage | Oublis |
| --- | --- |
| SFace, médiane de 4 photos (retenu au premier essai) | 27 % |
| MagFace, même chose, visage + son miroir | 20 % |
| **SFace + MagFace, moyenne, visage + son miroir (`mixte`)** | **19 %** (seuil 0,37) |

À 1 erreur sur 100 000 : 37 % avec SFace, 24 % avec `mixte` (seuil 0,40). Incertitude : 4 points environ.

- Éclaircir les visages sombres avant l'analyse **augmente** les oublis : pas repris.
- Deuxième lecture (`mixte2`) : les visages reconnus avec certitude servent de références de plus. Sur un mélange de ces
  visages, 20 % d'oublis deviennent 17 % : trop peu de cas pour conclure, à mesurer sur le vrai album. Les empreintes des
  autres personnes ne sont pas gardées, l'album est donc relu (temps doublé).
- YuNet est réglé à 0,5 (au lieu de 0,7) pour trouver les visages de profil. Effet à vérifier au prochain essai.
- Gros plans (selfies) : au-dessus de 300 px de large, YuNet rate le visage ou le compte plusieurs fois (vu le 2026-12-31 sur les
  photos de deux volontaires). L'image est maintenant relue au quart de sa taille pour ces visages : sur 40 visages publics agrandis
  en 1536 px, 31 lus correctement au lieu de 18 (32 à leur taille d'origine).
- MagFace ne regarde que les visages qui ressemblent un peu à un volontaire selon SFace (0,15 ou plus) : sur 320 visages
  publics, un visage étranger sur cinq lui est encore montré, et aucun des 313 bons n'est perdu. La deuxième lecture ne
  reprend que les photos hésitantes ou reconnues (0,20 ou plus).
- MagFace contient 4 % de poids minuscules qui le ralentissaient 5 fois ; `convertir.py` les met à zéro, réponse identique.
- Temps : 0,3 s par visage sur un cœur pour `mixte`.

Ces chiffres servent à comparer les réglages entre eux. Le deuxième essai, ci-dessous, mesure de vraies soirées.

## Résultats du deuxième essai (2026-12-31)

Même album (1449 photos, 6895 visages trouvés), deux volontaires avec leurs photos de « Mes photos » (4 et 3), réglages
ci-dessus. Les volontaires n'ont pas coché l'album : ils ont trié, par oui ou non, ce que l'outil proposait à partir de 0,28.

| Réglage (seuil 0,36) | Bonnes photos sur les 34 connues | Erreurs |
| --- | --- | --- |
| SFace seul | 23 | 1 |
| `mixte` | 28 | 0 |
| **`mixte2` (deuxième lecture), retenu** | **30** | **0** |

- Par volontaire, avec `mixte2` : 9 photos montrées, toutes bonnes, et 21 montrées, toutes bonnes.
- **Seuil retenu : 0,36.** À 0,34 le résultat est le même ; à 0,30, 33 bonnes photos mais 11 erreurs.
- Photos jamais proposées : inconnues par construction. Pour le premier volontaire, on en connaissait 15 au premier essai, donc il
  en manque encore environ 6 sur 15 (profil, photos sombres). Pour l'autre, 3 photos ratées repérées dans les hésitations (21 sur 24
  au mieux).
- **Temps** (VM Kinapp, 1,5 cœur, sans AVX, NAS compris) : 2,1 s par photo, 3,1 s avec la deuxième lecture, soit 76 minutes pour
  l'album et environ 13 h pour 15 000 photos. Kinapp est resté utilisable pendant le calcul.
- Limites : deux personnes, un seul album ; seuil choisi après coup sur les mêmes photos ; on n'a pas vérifié si des photos de
  référence venaient de cet album, ce qui flatterait le résultat.
- Tout a été effacé de la VM le 2027-01-01 (photos, résultats, accès NAS, conteneur et image).

## Dans Kinapp (2027-01-01)

Demande de Rézal : chaque PG ajouté dans « Reconnaissance faciale » donne ses photos et reçoit son dossier, ou l'heure à
laquelle il sera prêt.

**Parcours**
1. Un admin ajoute le PG (Administration → « Reconnaissance faciale », `FaceAccess`). Il voit alors « Mes photos » dans Phot'ss.
2. Le PG donne son accord et 2 à 4 photos (`components/Camera.tsx` ou galerie). Le service vérifie tout de suite qu'il y a un
   visage et un seul sur chacune. Les admins reçoivent une notification.
3. Un **autre** admin confirme que c'est bien lui (refus = photos effacées). C'est ce qui empêche de chercher quelqu'un d'autre.
4. L'empreinte est calculée, les photos de référence sont effacées, la recherche démarre. La page donne l'heure de fin estimée
   et montre les photos trouvées au fur et à mesure. Notification à la fin, puis au plus une fois par jour s'il y a du nouveau.
5. « Ce n'est pas moi » retire la photo pour de bon (annulable tout de suite).

**Où l'on cherche** : seulement les albums publiés **cochés par un admin** au même endroit (`Album.face_search`, rien
d'office, même pour un nouvel album). Tous les visages de ces albums sont analysés au passage : ne cocher que les albums où les
personnes visibles sont d'accord. Décocher efface ce qui y a été trouvé. « Tout cocher » demande confirmation.

**Technique**
- `visages/serveur.py` (conteneur `visages`) : calcule, ne garde rien. Ni réseau extérieur, ni `.env`, ni disque en écriture.
  1,5 cœur au plus, priorité basse. Pour passer sur une VM plus rapide : y lancer ce conteneur et changer `VISAGES_URL`
  (à protéger alors par un pare-feu et du https : aujourd'hui il n'est joignable que par les conteneurs de Kinapp).
- `manage.py visages` (conteneur `visages-recherche`, `photos/search.py`) : lit le NAS en lecture seule, une photo à la fois, les
  albums les plus récents d'abord. `Photo.faces_at` = dernière lecture, `face_count` = 0 : jamais relue. Un nouvel inscrit fait
  relire toutes les photos qui ont un visage (les empreintes des autres ne sont pas gardées), pour tous ceux qui attendent à la fois.
  Deuxième lecture (`mixte2`) des photos hésitantes, seuil 0,36.
- Empreinte et 12 visages sûrs au plus : fichier chiffré dans `PHOTOS_CACHE_DIR/visages/` (`photos/selfies.py`). Résultats :
  table `photos_facematch`. Ni l'un ni l'autre n'est dans `backup.sh` ; `restore.sh` remet toutes les photos à lire, et un PG
  dont le fichier manque doit se réinscrire.
- Droit de voir la photo vérifié à **chaque affichage** (`search.results` : `album_visible`, photo ni masquée ni disparue).
- Retirer son accord, perdre l'accès ou supprimer son profil efface tout. Au bout d'un an (`CONSENT_DAYS`) aussi.
- Changer le texte d'accord = changer `CONSENT_VERSION` : la recherche s'arrête pour chacun jusqu'à son nouvel accord, sans
  nouvelle vérification. Les deux volontaires de l'essai sont dans ce cas.

**Durée** (VM Kinapp) : environ 3 s par photo, donc 20 minutes pour 400 photos, 1 h 15 pour 1450 et 13 h pour 15 000. Inscrire
les gens par groupes évite de tout relire pour chacun. Des inscriptions tous les jours sur 15 000 photos occuperaient la VM en
continu : il faudra alors la VM à part (processeur « host »).

**Mise en route** (une fois) : dans le `.env`, ajouter `visages` à `COMPOSE_PROFILES` et `VISAGES_URL=http://visages:7747`, puis la
mise à jour habituelle (`docs/deploiement.md`). L'image pèse 1,8 Go et sa construction en demande davantage : vérifier `df -h`.
Suivi : `docker compose logs -f visages-recherche`. Arrêt : `docker compose stop visages-recherche visages`.

**Reste ouvert** : la base légale pour les personnes visibles non inscrites (voir plus haut et l'AIPD). Un sondage de la promotion et
l'accord de l'école ne valent pas l'accord de chaque personne visible, surtout des autres prom's et des invités.

## Essai sur un album (`visages/`)

L'outil ne touche ni à Kinapp ni au NAS (lecture seule). Il refuse un album de plus de 1500 photos.

1. **Où** : la VM Kinapp suffit pour l'essai (Rézal, 2026-12-31), avec des limites pour ne pas gêner
   l'appli. Mesuré sur 2 cœurs : 1,3 Go de mémoire, 1,8 Go de disque pour l'image. Vérifier d'abord la
   place libre (`free -h`, `df -h`). La VM à part se décidera après, pour toutes les photos.
2. **Accès au NAS** : le compte en lecture seule que Kinapp utilise déjà. Ne donner à l'outil que ces
   réglages, pas tout le `.env` :
   ```
   sudo mkdir -p /srv/essai/selfies
   grep '^NAS_PHOTOS_' /opt/kinapp/.env | sudo tee /srv/essai/nas.env >/dev/null && sudo chmod 600 /srv/essai/nas.env
   ```
3. **Photos des volontaires** : 3 ou 4 par personne, dans `/srv/essai/selfies/<nom>/`. Kinapp ne les donne plus (elles sont
   effacées dès l'empreinte calculée) : chaque volontaire les fournit exprès pour l'essai.
   ```
   sudo chown -R 4677:4677 /srv/essai/selfies && sudo chown 4677 /srv/essai && sudo chmod 700 /srv/essai
   docker build -t visages-essai visages
   essai() { sudo docker run --rm --cpus 2 --memory 3g --env-file /srv/essai/nas.env -v /srv/essai:/donnees visages-essai "$@"; }
   essai analyser --album "/drive photss/<dossier>/<album>"
   ```
4. **Correction à l'aveugle** : copier `/srv/essai/correction.html` sur l'ordinateur de chaque
   volontaire (il contient les photos de l'album en petit : ne pas le publier). Chacun coche les
   photos où il est, sans voir le résultat, et rend son `verite-<bucque>.json`, à poser dans
   `/srv/essai`.
5. `essai bilan` : temps par photo, erreurs et oublis pour `sface`, `mixte` et `mixte2`, à chaque seuil.
6. `essai effacer` : supprime selfies, résultats et miniatures ; seul `bilan.md` reste. Effacer aussi
   `nas.env` et les copies de `correction.html`.

Tests de l'outil : `cd visages && python -m unittest` (sans modèle ni photo de personne).
