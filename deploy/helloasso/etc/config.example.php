<?php
/**
 * Config du service Kinapp sur la VM HelloAsso : /etc/kinapp-recharge/config.php
 * (hors du dossier web), propriétaire root:www-data, droits 0640.
 * Ne jamais committer la vraie version : elle contient un secret.
 *
 * Les identifiants HelloAsso et la BDD Kfet ne sont PAS ici : recharge.php lit le
 * config.php du site (le même que qrcode_verif.php), sans le modifier.
 */
return [
    // Même valeur que HELLOASSO_RECHARGE_SECRET dans le .env de Kinapp (64 caractères hex).
    'kinapp_secret' => 'A_REMPLACER',

    // IP d'où le backend Kinapp appelle (VM Kinapp, PC de dev). Rien d'autre n'est accepté.
    'allowed_ips' => ['10.0.0.77'],

    // Les retours HelloAsso doivent revenir sur Kinapp, et nulle part ailleurs.
    'allowed_return_prefixes' => ['https://kinapp.example.fr/recharger/'],

    // config.php du site hello (BDD Kfet + identifiants HelloAsso de prod).
    'site_config' => '/var/www/html/config.php',

    'min_cents' => 100,
    'max_cents' => 20000,

    // Journal (une ligne JSON par demande, sans nom, mail ni téléphone).
    'log_file' => '/var/lib/kinapp-recharge/recharge.log',

    // true = ne touche ni la BDD ni HelloAsso, renvoie le corps qui serait envoyé.
    'dry_run' => true,

    // Test du préremplissage sur un compte HelloAsso de TEST (helloasso-sandbox.com) :
    // décommenter. Rien n'est écrit dans la Kfet et rien n'est crédité dans ce mode.
    // 'sandbox' => [
    //     'client_id' => 'A_REMPLACER',
    //     'client_secret' => 'A_REMPLACER',
    //     'orga_slug' => 'A_REMPLACER',
    // ],
];
