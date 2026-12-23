<?php
// Umumiy yordamchilar: javob yuborish, baza, sessiya, parol.
declare(strict_types=1);

const MAX_BODY = 3000000;
const JSON_FLAGS = JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES | JSON_PRESERVE_ZERO_FRACTION;
const COOKIE = 'oltin';
const SESSION_LIFE = 30 * 86400;
const MIN_PASSWORD = 10;
const TRY_LIMIT = 5;
const TRY_WINDOW = 900;
const DONE_STATES = "('yopildi', 'bekor')";

/** Foydalanuvchiga ko'rsatiladigan xato. */
class PanelError extends RuntimeException
{
    public function __construct(public string $slug, string $text, int $code = 400, public array $extra = [])
    {
        parent::__construct($text, $code);
    }
}

function base_headers(): void
{
    header_remove('X-Powered-By');
    header('X-Content-Type-Options: nosniff');
    header('Referrer-Policy: no-referrer');
    header('Cache-Control: no-store');
    header('X-Robots-Tag: noindex, nofollow');
}

function send_json(array $data, int $code = 200): void
{
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($data, JSON_FLAGS);
}

/** JSON manzillar uchun: har qanday xato ham tushunarli JSON bo'lib qaytadi. */
function run_json(callable $main): void
{
    ini_set('display_errors', '0');
    base_headers();
    try {
        $main();
    } catch (PanelError $e) {
        send_json(['xato' => $e->slug, 'matn' => $e->getMessage()] + $e->extra, $e->getCode());
    } catch (Throwable $e) {
        error_log('oltin panel: ' . get_class($e) . ': ' . $e->getMessage() . ' @ ' . basename($e->getFile()) . ':' . $e->getLine());
        send_json(['xato' => 'ichki', 'matn' => 'Panelda ichki xato. Hosting xatolar jurnalini (error log) ko\'ring.'], 500);
    }
}

function read_body(): string
{
    $raw = file_get_contents('php://input', false, null, 0, MAX_BODY + 1);
    if ($raw === false || strlen($raw) > MAX_BODY) {
        throw new PanelError('hajm', 'So\'rov juda katta', 413);
    }
    return $raw;
}

// --- baza ---------------------------------------------------------------------------

/**
 * SQLite fayli tasodifiy nom bilan turadi: .htaccess ishlamaydigan hostingda ham
 * uni brauzerdan topib yuklab olib bo'lmaydi. Nomi baza.php ichida.
 */
function open_db(): PDO
{
    if (!extension_loaded('pdo_sqlite')) {
        throw new PanelError('sqlite', 'Hostingda pdo_sqlite yoqilmagan. cPanel > Select PHP Version > Extensions bo\'limida '
            . 'pdo_sqlite ni belgilang yoki hosting yordam xizmatidan so\'rang.', 500);
    }
    $dir = dirname(__DIR__) . '/data';
    $pointer = $dir . '/baza.php';
    if (!is_file($pointer)) {
        if ((!is_dir($dir) && !@mkdir($dir, 0755)) || !is_writable($dir)) {
            throw new PanelError('data', 'Panel «data» papkasiga yoza olmayapti. Hosting fayl menejerida shu papkaga yozish '
                . 'ruxsatini bering (Permissions: 755, bo\'lmasa 775).', 500);
        }
        $file = @fopen($pointer, 'x'); // ikkita so'rov birga kelsa, faqat bittasi yaratadi
        if ($file !== false) {
            fwrite($file, '<?php return \'' . bin2hex(random_bytes(16)) . ".sqlite';\n");
            fclose($file);
        }
    }
    for ($k = 0; !is_string($name = include $pointer) && $k < 20; $k++) {
        usleep(50000); // boshqa so'rov hozir yozayotgan bo'lsa
    }
    $db = new PDO("sqlite:$dir/$name", null, null, [
        PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
    ]);
    $db->exec('PRAGMA busy_timeout = 8000');
    if ((int) $db->query('PRAGMA user_version')->fetchColumn() < 1) {
        create_tables($db);
    }
    return $db;
}

function create_tables(PDO $db): void
{
    $db->exec('BEGIN IMMEDIATE');
    foreach ([
        'CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL)',
        'CREATE TABLE IF NOT EXISTS sessions (h TEXT PRIMARY KEY, seen INTEGER NOT NULL)',
        'CREATE TABLE IF NOT EXISTS attempts (ip TEXT NOT NULL, ts INTEGER NOT NULL)',
        'CREATE TABLE IF NOT EXISTS nonces (n TEXT PRIMARY KEY, ts INTEGER NOT NULL)',
        'CREATE TABLE IF NOT EXISTS commands (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, args TEXT NOT NULL,
            created INTEGER NOT NULL, ttl INTEGER NOT NULL, state TEXT NOT NULL, result TEXT NOT NULL DEFAULT \'\')',
        'CREATE TABLE IF NOT EXISTS trades (journal TEXT NOT NULL, id INTEGER NOT NULL, rev INTEGER NOT NULL, state TEXT NOT NULL,
            sid INTEGER, tf TEXT, closed INTEGER, usd REAL, r REAL, data TEXT NOT NULL, PRIMARY KEY (journal, id))',
        'CREATE INDEX IF NOT EXISTS trades_rev ON trades (journal, rev)',
        'CREATE TABLE IF NOT EXISTS events (journal TEXT NOT NULL, id INTEGER NOT NULL, ts INTEGER NOT NULL, level TEXT NOT NULL,
            text TEXT NOT NULL, PRIMARY KEY (journal, id))',
        'CREATE TABLE IF NOT EXISTS reports (key TEXT PRIMARY KEY, ts INTEGER NOT NULL, data TEXT NOT NULL)',
        'PRAGMA user_version = 1',
    ] as $sql) {
        $db->exec($sql);
    }
    $db->exec('COMMIT');
}

/** So'rovni bajaradi. Sonlar son bo'lib uzatiladi: aks holda SQLite ularni matn deb solishtiradi. */
function query(PDO $db, string $sql, array $args): PDOStatement
{
    $q = $db->prepare($sql);
    foreach (array_values($args) as $k => $value) {
        $type = is_int($value) ? PDO::PARAM_INT : ($value === null ? PDO::PARAM_NULL : PDO::PARAM_STR);
        $q->bindValue($k + 1, is_float($value) ? (string) $value : $value, $type);
    }
    $q->execute();
    return $q;
}

function rows(PDO $db, string $sql, array $args = []): array
{
    return query($db, $sql, $args)->fetchAll();
}

function run(PDO $db, string $sql, array $args = []): int
{
    return query($db, $sql, $args)->rowCount();
}

/** Bitta qiymat. Ichidagi bo'sh {} va [] farqi saqlansin deb obyekt holida o'qiladi. */
function kv(PDO $db, string $key, mixed $default = null): mixed
{
    $found = rows($db, 'SELECT v FROM kv WHERE k = ?', [$key]);
    return $found ? json_decode($found[0]['v']) : $default;
}

function kv_set(PDO $db, string $key, mixed $value): void
{
    run($db, 'REPLACE INTO kv VALUES (?, ?)', [$key, json_encode($value, JSON_FLAGS)]);
}

// --- parol va sessiya -----------------------------------------------------------------

function reset_file(): string
{
    return dirname(__DIR__) . '/data/parolni-tiklash.txt';
}

/** Parol hali qo'yilmagan yoki egasi hostingda tiklash faylini yaratgan. */
function needs_password(PDO $db): bool
{
    return kv($db, 'password') === null || is_file(reset_file());
}

function set_password(PDO $db, mixed $password): void
{
    if (!is_string($password) || strlen($password) < MIN_PASSWORD) {
        throw new PanelError('parol', 'Parol kamida ' . MIN_PASSWORD . ' ta belgidan iborat bo\'lsin', 400);
    }
    kv_set($db, 'password', password_hash($password, PASSWORD_DEFAULT));
    run($db, 'DELETE FROM sessions');
    if (kv($db, 'robot_key') === null) {
        kv_set($db, 'robot_key', bin2hex(random_bytes(32)));
    }
    if (is_file(reset_file())) {
        unlink(reset_file());
    }
}

/** Parolni tekshiradi. Bir manzildan 15 daqiqada 5 ta xato urinishdan keyin kutishga majbur qiladi. */
function check_password(PDO $db, mixed $password): void
{
    $ip = hash('sha256', $_SERVER['REMOTE_ADDR'] ?? '');
    run($db, 'DELETE FROM attempts WHERE ts < ?', [time() - TRY_WINDOW]);
    run($db, 'INSERT INTO attempts VALUES (?, ?)', [$ip, time()]); // avval yoziladi: birdan yuborilgan urinishlar ham sanaladi
    $count = (int) rows($db, 'SELECT COUNT(*) AS n FROM attempts WHERE ip = ?', [$ip])[0]['n'];
    if ($count > TRY_LIMIT) {
        throw new PanelError('kutish', 'Juda ko\'p xato urinish. 15 daqiqadan keyin qayta kiring.', 429);
    }
    if (!is_string($password) || !password_verify($password, (string) kv($db, 'password', ''))) {
        throw new PanelError('parol', 'Parol noto\'g\'ri', 401);
    }
    run($db, 'DELETE FROM attempts WHERE ip = ?', [$ip]);
}

function is_https(): bool
{
    $https = strtolower((string) ($_SERVER['HTTPS'] ?? ''));
    return ($https !== '' && $https !== 'off') || strtolower((string) ($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '')) === 'https';
}

function send_cookie(string $value, int $expires): void
{
    setcookie(COOKIE, $value, [
        'expires' => $expires,
        'path' => rtrim(str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'])), '/') . '/',
        'secure' => is_https(),
        'httponly' => true,
        'samesite' => 'Strict',
    ]);
}

function start_session(PDO $db): string
{
    $token = bin2hex(random_bytes(32));
    run($db, 'DELETE FROM sessions WHERE seen < ?', [time() - SESSION_LIFE]);
    run($db, 'INSERT INTO sessions VALUES (?, ?)', [hash('sha256', $token), time()]);
    send_cookie($token, time() + SESSION_LIFE);
    return $token;
}

/** Kirgan odamning belgisi yoki null. Bazada faqat xeshi turadi. */
function session_token(PDO $db): ?string
{
    $token = $_COOKIE[COOKIE] ?? '';
    if (!is_string($token) || !preg_match('/^[0-9a-f]{64}$/', $token)) {
        return null;
    }
    $found = rows($db, 'SELECT seen FROM sessions WHERE h = ? AND seen >= ?', [hash('sha256', $token), time() - SESSION_LIFE]);
    if (!$found) {
        return null;
    }
    if ((int) $found[0]['seen'] < time() - 3600) {
        run($db, 'UPDATE sessions SET seen = ? WHERE h = ?', [time(), hash('sha256', $token)]);
    }
    return $token;
}

function csrf(string $token): string
{
    return hash_hmac('sha256', 'csrf', $token);
}

// --- buyruqlar --------------------------------------------------------------------------

/** Muddati o'tgan buyruqlarni belgilaydi: eski «hammasini yop» soatlab keyin bajarilib qolmasin. */
function expire_commands(PDO $db): void
{
    run($db, "UPDATE commands SET state = 'eskirdi', result = 'Robot vaqtida ulanmadi, buyruq bekor qilindi'
              WHERE state IN ('navbatda', 'yuborildi') AND created + ttl <= ?", [time()]);
}

function add_command(PDO $db, string $name, array $args, int $ttl): void
{
    expire_commands($db);
    $json = json_encode((object) $args, JSON_FLAGS);
    $same = rows($db, "SELECT id FROM commands WHERE name = ? AND args = ? AND state IN ('navbatda', 'yuborildi')", [$name, $json]);
    if (!$same) {
        run($db, "INSERT INTO commands (name, args, created, ttl, state) VALUES (?, ?, ?, ?, 'navbatda')", [$name, $json, time(), $ttl]);
        run($db, 'DELETE FROM commands WHERE id <= (SELECT MAX(id) FROM commands) - 200');
    }
}

function set_running(PDO $db, bool $on): void
{
    kv_set($db, 'running', $on);
    kv_set($db, 'settings_version', bin2hex(random_bytes(8)));
}

function settings_now(PDO $db): array
{
    return [
        'version' => kv($db, 'settings_version', 'yangi'),
        'running' => (bool) kv($db, 'running', false),
        'values' => (object) kv($db, 'settings', []),
    ];
}
