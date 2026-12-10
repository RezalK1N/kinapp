# Onglet Recharger (HelloAsso)

Recharger un compte Kfet depuis Kinapp, avec le nom et le mail du PG préremplis sur la
page de paiement HelloAsso.

## Qui fait quoi

```
PG ──► Kinapp (onglet Recharger)
         │ 1. POST signé (HMAC), par le VPN : id de la fiche Kfet, montant, payeur
         ▼
       VM HelloAsso : kinapp/recharge.php   (fichier NOUVEAU, rien d'existant modifié)
         │ 2. comme qrcode_verif.php : ligne « en attente » dans consos_lydia (= order_ref),
         │    puis checkout HelloAsso avec metadata.order_ref, + payer prérempli
         ▼
       HelloAsso ◄── 3. le PG paie (carte, Apple Pay) ; contribution : il peut la mettre à 0
         │ 4. notification à webhook_helloasso.php (EXISTANT, inchangé)
         ▼
       webhook : retrouve consos_lydia par order_ref, ajoute la conso « helloasso » (8309),
       crédite users.credit (anti-doublon par helloasso_payment_id)
         ▲
Kinapp lit la Kfet (lecture seule) et affiche « crédité » quand la ligne apparaît.
```

- Kinapp ne voit jamais de carte, n'a pas les identifiants HelloAsso, n'écrit ni dans la
  Kfet ni dans niki. Seule la VM écrit, exactement comme pour hello.rezal.fr.
- hello.rezal.fr continue de marcher exactement pareil : aucun de ses fichiers ne bouge.
  `recharge.php` lit le `config.php` du site (BDD + identifiants HelloAsso) sans le modifier.
- Différences avec `qrcode_verif.php` : PG désigné par son id Kfet (pas par téléphone),
  `payer` prérempli, retours vers Kinapp, requêtes SQL préparées.
- La contribution volontaire HelloAsso ne peut pas être mise à 0 par l'API (aucun champ,
  aucun réglage d'asso documenté). Kinapp affiche un rappel pour que le PG la mette à 0.

## Contrat Kinapp → VM (version 1)

```
POST http://<VM HelloAsso>/kinapp/recharge.php
X-Kinapp-Timestamp: <secondes Unix>
X-Kinapp-Signature: sha256=<hex HMAC-SHA256(secret, "<timestamp>.<corps brut>")>
Content-Type: application/json

{"v": 1, "request_id": "<uuid>", "kfet_user_id": 123, "amount_cents": 2000,
 "label": "Bucque 46-224", "payer": {"firstName": "…", "lastName": "…", "email": "…"},
 "return_url": "https://<kinapp>/recharger/retour/<uuid>",
 "back_url": "https://<kinapp>/recharger/annule/<uuid>",
 "error_url": "https://<kinapp>/recharger/erreur/<uuid>"}
```

Réponses : `200 {"ok": true, "redirect_url", "checkout_intent_id", "order_ref", "payer_prefilled"}`,
sinon `{"ok": false, "error": "…"}` (`signature`, `expired`, `forbidden`, `amount`,
`account`, `site_config`, `helloasso_checkout`…). Avec `"dry_run": true` (ou `dry_run`
dans la config), la VM ne touche ni la BDD ni HelloAsso et renvoie
`{"error": "dry_run", "checkout": <corps qui serait envoyé>}`.

Contrôles côté VM : IP de l'appelant dans `allowed_ips` (le reverse proxy public est donc
refusé), signature, horodatage à ± 5 min, montant entre `min_cents` et `max_cents`, URL
de retour qui commencent par l'adresse de Kinapp, fiche Kfet existante et non supprimée.
Rien n'est écrit en BDD avant d'avoir obtenu le jeton HelloAsso. Si HelloAsso refuse le
payer (400), la VM réessaie avec le mail seul, puis sans payer : la recharge marche même
si le préremplissage échoue (`payer_prefilled = false`, visible dans `/admin` > Rechargements).

Contrôles côté Kinapp : PG connecté, montant 1 à 200 € (réglable), 5 demandes max par
10 min, fiche Kfet non supprimée, redirection acceptée seulement vers `helloasso.com` /
`helloasso-sandbox.com` en https.

## Déploiement sur la VM HelloAsso, pas à pas

À faire avec un accès SSH (sudo) à la VM. Le site servi est `/var/www/html`
(`/var/www/helloasso` est une ancienne copie). Rien d'existant n'est modifié.

1. **Vérifier** : PHP et extensions, et que le dossier n'existe pas déjà.
   ```sh
   php -v ; php -m | grep -i -E '^(curl|mbstring|mysqli|mysqlnd)$'
   ls /var/www/html/kinapp 2>/dev/null && echo "existe déjà : STOP"
   ```
2. **Sauvegarde** (avant toute écriture)
   ```sh
   sudo tar czf /root/hello-avant-kinapp-$(date +%F).tgz /var/www/html /etc/apache2
   ```
3. **Poser les fichiers neufs** (copier `deploy/helloasso/` du repo Kinapp sur la VM, par
   exemple dans `~/kinapp-deploy`, puis depuis ce dossier) :
   ```sh
   sudo mkdir /var/www/html/kinapp
   sudo cp www/kinapp/recharge.php /var/www/html/kinapp/
   sudo mkdir -p /etc/kinapp-recharge /var/lib/kinapp-recharge
   sudo cp etc/config.example.php /etc/kinapp-recharge/config.php
   sudo chown root:www-data /etc/kinapp-recharge/config.php && sudo chmod 640 /etc/kinapp-recharge/config.php
   sudo chown www-data:www-data /var/lib/kinapp-recharge && sudo chmod 700 /var/lib/kinapp-recharge
   ```
4. **Remplir `/etc/kinapp-recharge/config.php`** (`sudo nano …`) :
   - `kinapp_secret` : générer `python3 -c "import secrets; print(secrets.token_hex(32))"`,
     la même valeur va dans `HELLOASSO_RECHARGE_SECRET` du `.env` de Kinapp.
   - `allowed_ips` : IP VPN de la VM Kinapp (et du PC de dev pour tester).
   - `allowed_return_prefixes` : `https://<adresse de Kinapp>/recharger/`.
   - laisser `site_config` sur `/var/www/html/config.php` et `dry_run => true`.
5. **Tester le branchement sans rien écrire** : dans le `.env` de Kinapp, mettre
   `HELLOASSO_RECHARGE_URL=http://<IP VPN de la VM>/kinapp/recharge.php`, le secret et
   `KINAPP_PUBLIC_URL`, puis :
   ```sh
   python manage.py recharge_check
   ```
   Attendu : `OK : signature, IP et URL acceptées`, avec le corps qui serait envoyé à
   HelloAsso (payer rempli, `metadata.order_ref`).
6. **Préremplissage en sandbox** (facultatif, sans aucun risque pour la Kfet) : créer un
   compte d'asso de test sur helloasso-sandbox.com, décommenter `sandbox` dans la config
   avec ses identifiants API, `dry_run => false`. Lancer une recharge depuis Kinapp : la
   page HelloAsso doit afficher nom, prénom et mail déjà remplis. Dans ce mode, rien n'est
   écrit dans la Kfet et rien n'est crédité. Recommenter `sandbox` ensuite.
7. **Production** : `dry_run => false` (et `sandbox` commenté). Faire une recharge de 1 €
   sur son propre compte depuis Kinapp, mettre la contribution à 0, payer. Kinapp doit
   passer à « crédité » en quelques secondes, et `/var/lib/kinapp-recharge/recharge.log`
   montre la demande (`payer: full` = préremplissage accepté).
8. **Retour arrière** : `sudo rm -r /var/www/html/kinapp /etc/kinapp-recharge
   /var/lib/kinapp-recharge` et vider `HELLOASSO_RECHARGE_URL` dans Kinapp (l'onglet
   renvoie alors vers hello.rezal.fr).

Journal de la VM : `/var/lib/kinapp-recharge/recharge.log` (une ligne JSON par demande :
id, fiche Kfet, montant, order_ref, résultat, niveau de préremplissage ; ni nom, ni mail,
ni téléphone).

## Risques et parades

| Risque | Parade |
| --- | --- |
| Faux appel à la VM pour créer des paiements | IP autorisées + signature HMAC + horodatage ; au pire un lien de paiement inutile, aucun crédit sans paiement |
| Fausse notification de paiement | Géré par le webhook existant de la VM (hors Kinapp), même mécanisme que hello.rezal.fr |
| Doublon (notification renvoyée) | `consos.helloasso_payment_id` UNIQUE + `consos_lydia.transaction_identifier` déjà rempli |
| Mauvais PG crédité | Fiche choisie par id (plus de recherche par téléphone), bucque + fam's + prom's affichées avant de payer |
| Paiement abandonné | Ligne « en attente » qui reste dans consos_lydia, comme aujourd'hui avec hello.rezal.fr |
| Redirection piégée | Kinapp n'envoie que vers helloasso.com en https |
| Contribution laissée par erreur | Rappel visible avant le paiement ; ne change pas le crédit Kfet |
| Remboursement ou litige HelloAsso | Pas géré automatiquement (comme aujourd'hui) : débit à la main dans la Kfet |

## Historique Kfet de Kinapp : doublons (constaté le 2026-12-04, corrigé le 2026-12-10)

Le site écrit chaque recharge deux fois : la ligne `consos_lydia` (créée par
`recharge.php` / `qrcode_verif.php` **avant** le paiement, c'est l'`order_ref` que le
webhook retrouve) et une conso « helloasso » (8309, écrite par le webhook au paiement).
L'historique Kinapp (`kfet/stats.py`) affichait les deux : chaque recharge apparaissait
en « Rechargement Lydia » + « helloasso », et un paiement abandonné laissait quand même
un « Rechargement Lydia » (en novembre 2026, 1037 des 1339 lignes consos_lydia doublaient
une conso, ~300 étaient des paiements jamais faits).

Correctif : `stats.history` ne lit plus `consos_lydia` du tout. Un rechargement = une
conso de montant < 0 (produit « helloasso », avant « Lydia » 3222), ce qui est exactement
ce qui a crédité `users.credit`. La ligne « en attente » reste créée sur la VM : le
webhook en a besoin, et la supprimer voudrait dire modifier le webhook en prod.
Le `GRANT SELECT` sur `consos_lydia` n'est plus utile à Kinapp (peut être retiré).
