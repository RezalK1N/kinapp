# Onglet Recharger (HelloAsso)

Recharger un compte Kfet depuis Kinapp, avec le nom et le mail du PG préremplis sur la
page de paiement HelloAsso.

## Qui fait quoi

```
PG ──► Kinapp (onglet Recharger)
         │ 1. POST signé (HMAC), par le VPN
         ▼
       VM HelloAsso : kinapp/recharge.php   (fichier NOUVEAU, rien d'existant modifié)
         │ 2. crée le checkout HelloAsso (payer prérempli + metadata)
         ▼
       HelloAsso ◄── 3. le PG paie (carte, Apple Pay) ; contribution : il peut la mettre à 0
         │ 4. notification au webhook EXISTANT de la VM
         ▼
       VM HelloAsso crédite la Kfet, comme pour hello.rezal.fr
         ▲
Kinapp lit la Kfet (lecture seule) et affiche « crédité » quand la ligne apparaît.
```

- Kinapp ne voit jamais de carte, n'a pas les identifiants HelloAsso, n'écrit ni dans la
  Kfet ni dans niki.
- hello.rezal.fr continue de marcher exactement pareil : aucun de ses fichiers ne bouge.
- La contribution volontaire HelloAsso ne peut pas être mise à 0 par l'API (aucun champ,
  aucun réglage d'asso documenté). Kinapp affiche un rappel pour que le PG la mette à 0.

## Contrat Kinapp → VM (version 1)

```
POST http://<VM HelloAsso>/kinapp/recharge.php
X-Kinapp-Timestamp: <secondes Unix>
X-Kinapp-Signature: sha256=<hex HMAC-SHA256(secret, "<timestamp>.<corps brut>")>
Content-Type: application/json

{"v": 1, "request_id": "<uuid>", "kfet_user_id": 123, "tel": "<blairal tel quel>",
 "tel_normalized": "06…", "amount_cents": 2000, "label": "Bucque 46-224",
 "payer": {"firstName": "…", "lastName": "…", "email": "…"},
 "return_url": "https://<kinapp>/recharger/retour/<uuid>",
 "back_url": "https://<kinapp>/recharger/annule/<uuid>",
 "error_url": "https://<kinapp>/recharger/erreur/<uuid>"}
```

Réponses : `200 {"ok": true, "redirect_url", "checkout_intent_id", "payer_prefilled"}`,
sinon `{"ok": false, "error": "…"}` (`signature`, `expired`, `forbidden`, `amount`,
`helloasso_checkout`…). Avec `"dry_run": true` (ou `dry_run` dans la config), la VM ne
contacte pas HelloAsso et renvoie `{"error": "dry_run", "checkout": <corps qui serait envoyé>}`.

Contrôles côté VM : IP de l'appelant dans `allowed_ips` (le reverse proxy public est donc
refusé), signature, horodatage à ± 5 min, montant entre `min_cents` et `max_cents`, URL
de retour qui commencent par l'adresse de Kinapp. Si HelloAsso refuse le payer (400), la
VM réessaie avec le mail seul, puis sans payer : la recharge marche même si le
préremplissage échoue (`payer_prefilled = false`, visible dans `/admin` > Rechargements).

Contrôles côté Kinapp : PG connecté, montant 1 à 200 € (réglable), 5 demandes max par
10 min, fiche Kfet non supprimée avec un téléphone **unique** (la VM retrouve le PG par
son téléphone, comme hello.rezal.fr), redirection acceptée seulement vers
`helloasso.com` / `helloasso-sandbox.com` en https.

## Déploiement sur la VM HelloAsso, pas à pas

À faire par quelqu'un qui a un accès SSH (sudo) à la VM. Rien d'existant n'est modifié.

1. **Regarder sans toucher**
   ```sh
   grep -ri documentroot /etc/apache2/sites-enabled/   # dossier du site, appelé <DOCROOT> ensuite
   php -v ; php -m | grep -i -E '^(curl|mbstring)$'     # PHP 8 + curl attendus
   ls <DOCROOT>/kinapp 2>/dev/null && echo "existe déjà : STOP"
   ```
2. **Sauvegarde** (avant toute écriture)
   ```sh
   sudo tar czf /root/hello-avant-kinapp-$(date +%F).tgz <DOCROOT> /etc/apache2
   ```
3. **Poser les fichiers neufs** (depuis le repo Kinapp, dossier `deploy/helloasso/`)
   ```sh
   sudo mkdir <DOCROOT>/kinapp
   sudo cp www/kinapp/recharge.php <DOCROOT>/kinapp/
   sudo mkdir -p /etc/kinapp-recharge /var/lib/kinapp-recharge
   sudo cp etc/config.example.php /etc/kinapp-recharge/config.php
   sudo chown root:www-data /etc/kinapp-recharge/config.php && sudo chmod 640 /etc/kinapp-recharge/config.php
   sudo chown www-data:www-data /var/lib/kinapp-recharge && sudo chmod 700 /var/lib/kinapp-recharge
   ```
4. **Remplir `/etc/kinapp-recharge/config.php`** (`sudo nano`) :
   - `kinapp_secret` : générer `python3 -c "import secrets; print(secrets.token_hex(32))"`,
     la même valeur va dans `HELLOASSO_RECHARGE_SECRET` du `.env` de Kinapp.
   - `allowed_ips` : IP VPN de la VM Kinapp (et du PC de dev pour tester).
   - `allowed_return_prefixes` : `https://<adresse de Kinapp>/recharger/`.
   - `helloasso_client_id`, `helloasso_client_secret`, `organization_slug` : **les mêmes
     que le site actuel** ; les lire dans sa config (`grep -n -i -E 'client|slug|organization' <DOCROOT>/qrcode/qrcode_verif.php`),
     sans modifier ce fichier.
   - `item_name` et `metadata` : **à aligner sur `qrcode_verif.php`**. Le webhook
     existant retrouve le PG à créditer grâce à ces valeurs : chercher dans
     `qrcode_verif.php` le tableau envoyé à `checkout-intents` et reprendre exactement
     la même forme (`$_POST['tel']` → `$r['tel']` ou `$r['tel_normalized']`,
     `$_POST['montant']` → `$r['amount_cents'] / 100`). En cas de doute, envoyer
     `qrcode_verif.php` et le fichier du webhook (sans les secrets) pour que ce soit
     aligné à coup sûr.
   - laisser `dry_run => true` pour l'instant.
5. **Tester le branchement sans paiement** : dans le `.env` de Kinapp, mettre
   `HELLOASSO_RECHARGE_URL=http://<IP VPN de la VM>/kinapp/recharge.php`, le secret et
   `KINAPP_PUBLIC_URL`, puis :
   ```sh
   python manage.py recharge_check
   ```
   Attendu : `OK : signature, IP et URL acceptées`, avec le corps qui serait envoyé à
   HelloAsso (payer rempli, metadata). Vérifier que la metadata a la même forme que
   celle de `qrcode_verif.php`.
6. **Préremplissage en sandbox** (conseillé) : compte d'asso de test sur
   helloasso-sandbox.com, ses identifiants API dans la config avec
   `helloasso_api => 'https://api.helloasso-sandbox.com'`, `dry_run => false`. Lancer une
   recharge depuis Kinapp : la page HelloAsso doit afficher nom, prénom et mail déjà
   remplis. Un paiement sandbox ne crédite pas la Kfet (ses notifications vont au
   webhook du compte sandbox).
7. **Production** : remettre les vrais identifiants et `helloasso_api` de prod,
   `dry_run => false`. Faire une recharge de 1 € sur son propre compte depuis Kinapp,
   mettre la contribution à 0, payer. Kinapp doit passer à « crédité » en quelques
   secondes. Si le paiement passe mais que rien n'est crédité : remettre `dry_run =>
   true`, créditer à la main comme d'habitude, et revoir `metadata` (étape 4).
8. **Retour arrière** : `sudo rm -r <DOCROOT>/kinapp /etc/kinapp-recharge
   /var/lib/kinapp-recharge` et vider `HELLOASSO_RECHARGE_URL` dans Kinapp (l'onglet
   renvoie alors vers hello.rezal.fr).

Journal de la VM : `/var/lib/kinapp-recharge/recharge.log` (une ligne JSON par demande :
id, fiche Kfet, montant, résultat, niveau de préremplissage ; ni nom, ni mail, ni téléphone).

## Risques et parades

| Risque | Parade |
| --- | --- |
| Faux appel à la VM pour créer des paiements | IP autorisées + signature HMAC + horodatage ; au pire un lien de paiement inutile, aucun crédit sans paiement |
| Fausse notification de paiement | Inchangé : c'est le webhook existant de la VM qui décide (il devrait revérifier chaque paiement par l'API HelloAsso, les notifications n'étant pas signées) |
| Doublon (notification renvoyée) | `consos.helloasso_payment_id` est UNIQUE dans la Kfet |
| Mauvais PG crédité | Fiche choisie par id, bucque + fam's + prom's affichées avant de payer, téléphone unique exigé |
| Redirection piégée | Kinapp n'envoie que vers helloasso.com en https |
| Contribution laissée par erreur | Rappel visible avant le paiement ; ne change pas le crédit Kfet |
| Remboursement ou litige HelloAsso | Pas géré automatiquement (comme aujourd'hui) : débit à la main dans la Kfet |
