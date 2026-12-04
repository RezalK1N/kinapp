<?php
/**
 * Kinapp -> HelloAsso : crée un paiement (checkout) prérempli pour une recharge Kfet.
 *
 * Fichier NOUVEAU et isolé, posé à côté du site hello.rezal.fr sans rien y changer.
 * Il ne crédite rien : le crédit reste fait par le webhook existant de la VM, qui
 * reçoit la notification HelloAsso comme pour un paiement lancé depuis qrcode.php.
 * Il n'écrit ni dans la Kfet ni ailleurs (sauf son propre journal et le cache du jeton).
 *
 * Appelé seulement par le backend Kinapp, par le VPN, avec une signature HMAC
 * (contrat dans docs/recharge.md du repo Kinapp). Config hors du site :
 * /etc/kinapp-recharge/config.php (modèle : deploy/helloasso/etc/config.example.php).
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
function http(string $method, string $url, array $headers, ?string $body, int $timeout = 15): array
{
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_CUSTOMREQUEST => $method,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_HTTPHEADER => $headers,
        CURLOPT_TIMEOUT => $timeout,
        CURLOPT_CONNECTTIMEOUT => 5,
        CURLOPT_FOLLOWLOCATION => false,
    ]);
    if ($body !== null) {
        curl_setopt($ch, CURLOPT_POSTFIELDS, $body);
    }
    $raw = curl_exec($ch);
    $code = (int) curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    curl_close($ch);
    if ($raw === false) {
        return [0, null];
    }
    $data = json_decode($raw, true);
    return [$code, is_array($data) ? $data : null];
}

/** Jeton OAuth2 HelloAsso (client credentials), gardé en cache jusqu'à 1 min avant expiration. */
function helloasso_token(array $cfg): ?string
{
    $cache = $cfg['token_cache'] ?? '';
    if ($cache && is_readable($cache)) {
        $c = json_decode((string) file_get_contents($cache), true);
        if (is_array($c) && ($c['expires_at'] ?? 0) > time() + 60 && !empty($c['access_token'])) {
            return $c['access_token'];
        }
    }
    [$code, $data] = http('POST', rtrim($cfg['helloasso_api'], '/') . '/oauth2/token',
        ['Content-Type: application/x-www-form-urlencoded'],
        http_build_query([
            'grant_type' => 'client_credentials',
            'client_id' => $cfg['helloasso_client_id'],
            'client_secret' => $cfg['helloasso_client_secret'],
        ]));
    if ($code !== 200 || empty($data['access_token'])) {
        return null;
    }
    if ($cache) {
        $tmp = $cache . '.' . getmypid();
        if (@file_put_contents($tmp, json_encode([
            'access_token' => $data['access_token'],
            'expires_at' => time() + (int) ($data['expires_in'] ?? 1800),
        ])) !== false) {
            @chmod($tmp, 0600);
            @rename($tmp, $cache);
        }
    }
    return $data['access_token'];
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
    ];
    if ($out['email'] !== '' && filter_var($out['email'], FILTER_VALIDATE_EMAIL) === false) {
        $out['email'] = '';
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

// ---------------------------------------------------------------------------------------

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
if (!is_int($req['kfet_user_id'] ?? null) || !preg_match('/^0\d{9}$/', (string) ($req['tel_normalized'] ?? ''))) {
    fail(400, 'account');
}
foreach (['return_url', 'back_url', 'error_url'] as $k) {
    if (!is_string($req[$k] ?? null) || !url_allowed($req[$k], $cfg['allowed_return_prefixes'])) {
        fail(400, $k);
    }
}

$checkout = [
    'totalAmount' => $cents,
    'initialAmount' => $cents,
    'itemName' => cut(($cfg['item_name'])($req), 250),
    'backUrl' => $req['back_url'],
    'errorUrl' => $req['error_url'],
    'returnUrl' => $req['return_url'],
    'containsDonation' => false,
    'metadata' => ($cfg['metadata'])($req),
];
$payer = build_payer(is_array($req['payer'] ?? null) ? $req['payer'] : []);
$log = ['request_id' => $rid, 'kfet_user_id' => $req['kfet_user_id'], 'amount_cents' => $cents];

// Test de bout en bout sans HelloAsso : renvoie ce qui serait envoyé (aucun secret dedans).
if (!empty($cfg['dry_run']) || !empty($req['dry_run'])) {
    journal($cfg, $log + ['result' => 'dry_run']);
    reply(200, ['ok' => false, 'error' => 'dry_run', 'checkout' => $checkout + ['payer' => $payer]]);
}

$token = helloasso_token($cfg);
if ($token === null) {
    journal($cfg, $log + ['result' => 'token_error']);
    fail(502, 'helloasso_token');
}
$url = rtrim($cfg['helloasso_api'], '/') . '/v5/organizations/' . rawurlencode($cfg['organization_slug'])
    . '/checkout-intents';
$headers = ['Content-Type: application/json', 'Authorization: Bearer ' . $token];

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
    $bodyOut = $checkout + ($p ? ['payer' => $p] : []);
    [$code, $data] = http('POST', $url, $headers, json_encode($bodyOut, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
    if (($code === 200 || $code === 201) && !empty($data['redirectUrl'])) {
        journal($cfg, $log + ['result' => 'ok', 'checkout_intent_id' => $data['id'] ?? null, 'payer' => $level]);
        reply(200, [
            'ok' => true,
            'redirect_url' => $data['redirectUrl'],
            'checkout_intent_id' => $data['id'] ?? null,
            'payer_prefilled' => $level === 'full',
            'payer_level' => $level,
        ]);
    }
    journal($cfg, $log + ['result' => 'helloasso_' . $code, 'payer' => $level,
        'detail' => cut(json_encode($data['errors'] ?? $data['message'] ?? null) ?: '', 300)]);
    if ($code !== 400) {
        break; // 401/403/409/5xx : réessayer sans payer ne changerait rien
    }
}
fail(502, 'helloasso_checkout');
