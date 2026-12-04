<?php
/**
 * Config du service Kinapp sur la VM HelloAsso : /etc/kinapp-recharge/config.php
 * (hors du dossier web), propriétaire root:www-data, droits 0640.
 * Ne jamais committer la vraie version : elle contient des secrets.
 */
return [
    // Même valeur que HELLOASSO_RECHARGE_SECRET dans le .env de Kinapp (64 caractères hex).
    'kinapp_secret' => 'A_REMPLACER',

    // IP d'où le backend Kinapp appelle (VM Kinapp, PC de dev). Rien d'autre n'est accepté.
    'allowed_ips' => ['10.0.0.77'],

    // Les retours HelloAsso doivent revenir sur Kinapp, et nulle part ailleurs.
    'allowed_return_prefixes' => ['https://kinapp.example.fr/recharger/'],

    // Identifiants HelloAsso : les MÊMES que ceux du site actuel (à recopier depuis sa
    // config, sans la modifier). Sandbox pour tester : https://api.helloasso-sandbox.com
    'helloasso_api' => 'https://api.helloasso.com',
    'helloasso_client_id' => 'A_REMPLACER',
    'helloasso_client_secret' => 'A_REMPLACER',
    'organization_slug' => 'A_REMPLACER',

    'min_cents' => 100,
    'max_cents' => 20000,

    // Dossier écrivable par www-data (créé à l'installation).
    'token_cache' => '/var/lib/kinapp-recharge/token.json',
    'log_file' => '/var/lib/kinapp-recharge/recharge.log',

    // true = ne contacte pas HelloAsso, renvoie le corps qui serait envoyé (pour tester).
    'dry_run' => true,

    // ⚠️ À ALIGNER sur qrcode/qrcode_verif.php : le webhook existant retrouve le PG à
    // créditer grâce à ces deux valeurs. Elles doivent avoir EXACTEMENT la même forme
    // que celles que crée qrcode_verif.php, sinon le paiement passe mais rien n'est crédité.
    'item_name' => fn(array $r) => 'Recharge Kfet ' . $r['label'],
    'metadata' => fn(array $r) => [
        'tel' => $r['tel_normalized'],
        'montant' => $r['amount_cents'] / 100,
        // En plus, pour retrouver la demande côté Kinapp (ignoré par le webhook) :
        'source' => 'kinapp',
        'kinapp_request_id' => $r['request_id'],
    ],
];
