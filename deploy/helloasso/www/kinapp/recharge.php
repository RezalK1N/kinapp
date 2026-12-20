<?php
/**
 * Kinapp -> HelloAsso : crée un paiement (checkout) prérempli pour une recharge Kfet.
 *
 * Fichier NOUVEAU et isolé, posé à côté du site hello.rezal.fr sans rien y changer.
 * Il fait exactement ce que fait qrcode/qrcode_verif.php (ligne « en attente » dans
 * consos_lydia, checkout HelloAsso avec metadata.order_ref = son id), avec en plus :
 * le payeur prérempli, des URL de retour vers Kinapp, et le PG désigné par son id Kfet.
 * Le crédit reste fait par le webhook existant (webhook_helloasso.php), inchangé.
 *
 * Appelé seulement par le backend Kinapp, par le VPN, avec une signature HMAC
 * (contrat dans docs/recharge.md du repo Kinapp). Config propre hors du site :
 * /etc/kinapp-recharge/config.php (modèle : deploy/helloasso/etc/config.example.php).
 * Identifiants HelloAsso et BDD : ceux du site, lus dans son config.php (non modifié).
 * Seule écriture : la ligne « en attente » de consos_lydia, comme qrcode_verif.php
 * (aucune en dry_run ni en sandbox).
 */

declare(strict_types=1);

const KINAPP_CONFIG = '/etc/kinapp-recharge/config.php';
const MAX_BODY = 8192;
const MAX_SKEW = 300; // secondes

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function reply(int $code, array $data): void
{
    http_response_code($code);
    echo json_encode($data, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    exit;
}

function fail(int $code, string $error): void
{
    reply($code, ['ok' => false, 'error' => $error]);
}

function journal(array $cfg, array $line): void
{
    if (empty($cfg['log_file'])) {
        return;
    }
    $line = ['at' => date('c')] + $line;
    @file_put_contents($cfg['log_file'], json_encode($line, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n",
        FILE_APPEND | LOCK_EX);
}

/** Appel HTTP (curl) ; renvoie [code HTTP, corps décodé ou null]. */
function http(string $url, array $headers, string $body): array
{
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_POSTFIELDS => $body,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_HTTPHEADER => $headers,
        CURLOPT_TIMEOUT => 15,
        CURLOPT_CONNECTTIMEOUT => 5,
        CURLOPT_FOLLOWLOCATION => false,
    ]);
    $raw = curl_exec($ch);
    $code = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    curl_close($ch);
    if ($raw === false) {
        return [0, null];
    }
    $data = json_decode($raw, true);
    return [$code, is_array($data) ? $data : null];
}

/** Coupe à $max caractères (mbstring si présent, sinon octets). */
function cut(string $v, int $max): string
{
    return function_exists('mb_substr') ? mb_substr($v, 0, $max) : substr($v, 0, $max);
}

function clean_text($v, int $max = 255): string
{
    $v = is_string($v) ? trim(preg_replace('/\s+/u', ' ', $v) ?? '') : '';
    return cut($v, $max);
}

/** Bloc `payer` de HelloAsso à partir de ce qu'envoie Kinapp (champs vides retirés). */
function build_payer(array $p): array
{
    $out = [
        'firstName' => clean_text($p['firstName'] ?? ''),
        'lastName' => clean_text($p['lastName'] ?? ''),
        'email' => clean_text($p['email'] ?? ''),
        'address' => clean_text($p['address'] ?? '', 255),
        'zipCode' => clean_text($p['zipCode'] ?? '', 20),
        'city' => clean_text($p['city'] ?? '', 255),
        'country' => strtoupper(clean_text($p['country'] ?? '', 3)),
    ];
    if ($out['email'] !== '' && filter_var($out['email'], FILTER_VALIDATE_EMAIL) === false) {
        $out['email'] = '';
    }
    if (!preg_match('/^[A-Z]{3}$/', $out['country'])) {
        $out['country'] = ''; // HelloAsso attend un code pays sur 3 lettres (FRA)
    }
    return array_filter($out, fn($v) => $v !== '');
}

function url_allowed(string $url, array $prefixes): bool
{
    foreach ($prefixes as $p) {
        if ($p !== '' && strncmp($url, $p, strlen($p)) === 0) {
            return true;
        }
    }
    return false;
}

/** Même conversion que qrcode_verif.php (BDD Kfet en latin1 -> UTF-8 pour HelloAsso). */
function latin1_to_utf8(string $s): string
{
    return function_exists('mb_convert_encoding') ? mb_convert_encoding($s, 'UTF-8', 'ISO-8859-1') : utf8_encode($s);
}

// ---------------------------------------------------------------------------------------
// 1. Contrôles : config, IP, signature, contenu. Rien n'est écrit avant d'avoir tout vérifié.

if (!is_readable(KINAPP_CONFIG)) {
    fail(503, 'not_configured');
}
$cfg = require KINAPP_CONFIG;

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    fail(405, 'method');
}
// Seulement le backend Kinapp, en direct par le VPN (pas via le reverse proxy public).
if (!in_array($_SERVER['REMOTE_ADDR'] ?? '', $cfg['allowed_ips'], true)) {
    fail(403, 'forbidden');
}

$body = (string) file_get_contents('php://input', false, null, 0, MAX_BODY + 1);
if (strlen($body) > MAX_BODY) {
    fail(413, 'too_large');
}
$ts = (int) ($_SERVER['HTTP_X_KINAPP_TIMESTAMP'] ?? 0);
$sig = (string) ($_SERVER['HTTP_X_KINAPP_SIGNATURE'] ?? '');
$expected = 'sha256=' . hash_hmac('sha256', $ts . '.' . $body, $cfg['kinapp_secret']);
if (strlen($cfg['kinapp_secret']) < 32 || !hash_equals($expected, $sig)) {
    fail(401, 'signature');
}
if (abs(time() - $ts) > MAX_SKEW) {
    fail(401, 'expired');
}

$req = json_decode($body, true);
if (!is_array($req) || ($req['v'] ?? null) !== 1) {
    fail(400, 'version');
}
$cents = $req['amount_cents'] ?? null;
if (!is_int($cents) || $cents < $cfg['min_cents'] || $cents > $cfg['max_cents']) {
    fail(400, 'amount');
}
$rid = (string) ($req['request_id'] ?? '');
if (!preg_match('/^[0-9a-f-]{36}$/', $rid)) {
    fail(400, 'request_id');
}
$kid = $req['kfet_user_id'] ?? null;
if (!is_int($kid) || $kid <= 0) {
    fail(400, 'account');
}
foreach (['return_url', 'back_url', 'error_url'] as $k) {
    if (!is_string($req[$k] ?? null) || !url_allowed($req[$k], $cfg['allowed_return_prefixes'])) {
        fail(400, $k);
    }
}
$payer = build_payer(is_array($req['payer'] ?? null) ? $req['payer'] : []);
$montant = number_format($cents / 100, 2, '.', '');
$log = ['request_id' => $rid, 'kfet_user_id' => $kid, 'amount_cents' => $cents];

// Test de bout en bout sans BDD ni HelloAsso : renvoie ce qui serait envoyé (aucun secret).
if (!empty($cfg['dry_run']) || !empty($req['dry_run'])) {
    journal($cfg, $log + ['result' => 'dry_run']);
    reply(200, ['ok' => false, 'error' => 'dry_run', 'checkout' => [
        'totalAmount' => $cents, 'initialAmount' => $cents, 'itemName' => 'Rechargement Kfet (<bucque>)',
        'backUrl' => $req['back_url'], 'errorUrl' => $req['error_url'], 'returnUrl' => $req['return_url'],
        'containsDonation' => true, 'metadata' => ['order_ref' => '<id consos_lydia>'], 'payer' => $payer,
    ]]);
}

// ---------------------------------------------------------------------------------------
// 2. Mode sandbox (test du préremplissage) : compte HelloAsso de test, AUCUNE écriture en
//    BDD Kfet (order_ref = 0, le webhook de prod n'est jamais appelé par la sandbox).

if (!empty($cfg['sandbox'])) {
    $sb = $cfg['sandbox'];
    $ha_client_id = $sb['client_id'];
    $ha_client_secret = $sb['client_secret'];
    $ha_api_url = 'https://api.helloasso-sandbox.com/v5';
    $ha_orga_slug = $sb['orga_slug'];
    $token_url = 'https://api.helloasso-sandbox.com/oauth2/token';
    $user = ['bucque' => 'TEST KINAPP'];
    $order_ref = 0;
    $log['sandbox'] = true;
} else {
    // 3. Config du site (BDD Kfet + identifiants HelloAsso), la même que qrcode_verif.php.
    //    Fournit $conn (mysqli), $ha_client_id, $ha_client_secret, $ha_api_url, $ha_orga_slug.
    ini_set('display_errors', '0');
    ob_start(); // le config.php du site ne doit rien ajouter à notre réponse JSON
    require_once $cfg['site_config'];
    ob_end_clean();
    foreach (['ha_client_id', 'ha_client_secret', 'ha_api_url', 'ha_orga_slug'] as $v) {
        if (empty($$v)) {
            journal($cfg, $log + ['result' => 'site_config_' . $v]);
            fail(503, 'site_config');
        }
    }
    if (!isset($conn) || !($conn instanceof mysqli)) {
        fail(503, 'site_db');
    }
    $token_url = 'https://api.helloasso.com/oauth2/token'; // comme qrcode_verif.php

    // Le PG à créditer, par son id Kfet (pas de recherche par téléphone).
    $st = $conn->prepare('SELECT id, bucque FROM users WHERE id = ? AND deleted = 0');
    $st->bind_param('i', $kid);
    $st->execute();
    $user = $st->get_result()->fetch_assoc();
    $st->close();
    if (!$user) {
        journal($cfg, $log + ['result' => 'unknown_account']);
        fail(400, 'account');
    }
}

// 4. Jeton HelloAsso (avant d'écrire quoi que ce soit en BDD).
[$code, $auth] = http($token_url, ['Content-Type: application/x-www-form-urlencoded'],
    http_build_query(['grant_type' => 'client_credentials', 'client_id' => $ha_client_id,
        'client_secret' => $ha_client_secret]));
if (empty($auth['access_token'])) {
    journal($cfg, $log + ['result' => 'token_' . $code]);
    fail(502, 'helloasso_token');
}

// 5. Ligne « en attente » dans consos_lydia, exactement comme qrcode_verif.php : c'est
//    elle que le webhook retrouve grâce à metadata.order_ref pour créditer le PG.
if (empty($cfg['sandbox'])) {
    $neg = -1 * (float) $montant;
    $now = time();
    $uid = (int) $user['id'];
    $st = $conn->prepare('INSERT INTO `consos_lydia`(montant, users_id, date) VALUES (?, ?, ?)');
    $st->bind_param('dii', $neg, $uid, $now);
    if (!$st->execute()) {
        journal($cfg, $log + ['result' => 'db_insert']);
        fail(503, 'site_db');
    }
    $order_ref = (int) $conn->insert_id;
    $st->close();
    $conn->close();
}
$log['order_ref'] = $order_ref;

// 6. Checkout HelloAsso : mêmes champs que qrcode_verif.php + payer + retours Kinapp.
$checkout = [
    'totalAmount' => $cents,
    'initialAmount' => $cents,
    'itemName' => cut(latin1_to_utf8('Rechargement Kfet (' . $user['bucque'] . ')'), 250),
    'backUrl' => $req['back_url'],
    'errorUrl' => $req['error_url'],
    'returnUrl' => $req['return_url'],
    'containsDonation' => true,
    'metadata' => ['order_ref' => (string) $order_ref],
];
$url = $ha_api_url . '/organizations/' . $ha_orga_slug . '/checkout-intents';
$headers = ['Authorization: Bearer ' . $auth['access_token'], 'Content-Type: application/json'];

// Payer complet ; si HelloAsso le refuse (400, ex. nom jugé invalide), mail seul, puis
// sans payer : la recharge doit marcher même si le préremplissage échoue.
$attempts = [];
if ($payer) {
    $attempts['full'] = $payer;
}
if (isset($payer['email']) && count($payer) > 1) {
    $attempts['email'] = ['email' => $payer['email']];
}
$attempts['none'] = null;

foreach ($attempts as $level => $p) {
    $out = $checkout + ($p ? ['payer' => $p] : []);
    [$code, $data] = http($url, $headers, (string) json_encode($out, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
    if (($code === 200 || $code === 201) && !empty($data['redirectUrl'])) {
        journal($cfg, $log + ['result' => 'ok', 'checkout_intent_id' => $data['id'] ?? null, 'payer' => $level]);
        reply(200, [
            'ok' => true,
            'redirect_url' => $data['redirectUrl'],
            'checkout_intent_id' => $data['id'] ?? null,
            'order_ref' => $order_ref,
            'payer_prefilled' => $level === 'full',
            'payer_level' => $level,
        ]);
    }
    journal($cfg, $log + ['result' => 'helloasso_' . $code, 'payer' => $level,
        'detail' => cut((string) json_encode($data['errors'] ?? $data['message'] ?? null), 300)]);
    if ($code !== 400) {
        break; // 401/403/409/5xx : réessayer sans payer ne changerait rien
    }
}
// La ligne « en attente » reste dans consos_lydia, comme quand qrcode_verif.php échoue.
fail(502, 'helloasso_checkout');
