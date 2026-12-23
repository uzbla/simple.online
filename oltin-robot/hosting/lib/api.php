<?php
// Brauzer uchun manzil: holatni o'qish va buyruq berish. Faqat parol bilan kirgan odamga.
declare(strict_types=1);

const LAST_TRADES = 300;
const CLOSE_TTL = 600;
const TEST_TTL = 3600;

function api_main(): void
{
    $db = open_db();
    $token = needs_password($db) ? null : session_token($db);
    if ($token === null) {
        throw new PanelError('kirish', 'Panelga qaytadan kiring', 401);
    }
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
        api_read($db, (string) ($_GET['q'] ?? ''));
        return;
    }
    if (!hash_equals(csrf($token), (string) ($_SERVER['HTTP_X_CSRF'] ?? ''))) {
        throw new PanelError('csrf', 'Sahifani yangilang va qayta urinib ko\'ring', 403);
    }
    $in = json_decode(read_body());
    if (!$in instanceof stdClass || !is_string($in->amal ?? null)) {
        throw new PanelError('shakl', 'So\'rov shakli noto\'g\'ri', 400);
    }
    api_write($db, $in->amal, $in, $token);
}

// --- o'qish -----------------------------------------------------------------------------

function api_read(PDO $db, string $what): void
{
    switch ($what) {
        case 'holat':
            send_json(read_state($db, (int) ($_GET['rev'] ?? 0), (int) ($_GET['event'] ?? 0)));
            return;
        case 'katalog':
            send_json(['catalog' => kv($db, 'catalog')]);
            return;
        case 'hisobot':
            $out = [];
            $journal = kv($db, 'journal');
            foreach (rows($db, 'SELECT ts, data FROM reports ORDER BY key') as $r) {
                $report = json_decode($r['data']);
                $report->at = (int) $r['ts'];
                $report->here = ($report->journal ?? $journal) === $journal; // spred va komissiya har hisobda boshqacha
                $out[] = $report;
            }
            send_json(['reports' => $out]);
            return;
        case 'natija':
            send_json(read_results($db));
            return;
        case 'csv':
            send_csv($db, (int) ($_GET['tz'] ?? 0));
            return;
        case 'sozlama_ini':
            send_file('sozlama.ini', 'text/plain; charset=utf-8', robot_ini($db));
            return;
        case 'robot':
            $zip = @file_get_contents(dirname(__DIR__) . '/oltin-robot.zip');
            if ($zip === false) {
                throw new PanelError('robot', 'Robot dasturi hostingda topilmadi. Panelni install.php bilan qayta o\'rnating', 404);
            }
            send_file('oltin-robot.zip', 'application/zip', zip_add($zip, 'sozlama.ini', robot_ini($db)));
            return;
    }
    throw new PanelError('soroq', 'Noma\'lum so\'rov', 400);
}

function read_state(PDO $db, int $rev, int $event): array
{
    kv_set($db, 'viewed', time());
    expire_commands($db);
    $journal = (string) kv($db, 'journal', '');
    $where = $rev > 0
        ? 'rev > ?'
        : '(state NOT IN ' . DONE_STATES . ' OR id > (SELECT MAX(id) FROM trades WHERE journal = ?) - ' . LAST_TRADES . ')';
    $trades = rows($db, "SELECT rev, data FROM trades WHERE journal = ? AND $where ORDER BY rev", [$journal, $rev > 0 ? $rev : $journal]);
    $events = array_reverse(rows($db, 'SELECT id, ts, level, text FROM events WHERE journal = ? AND id > ? ORDER BY id DESC LIMIT 200',
        [$journal, $event]));
    $commands = rows($db, 'SELECT id, name, args, created, state, result FROM commands ORDER BY id DESC LIMIT 10');
    return [
        'now' => time(),
        'seen' => (int) kv($db, 'seen', 0),
        'journal' => $journal,
        'switched' => (bool) kv($db, 'switched', false),
        'status' => kv($db, 'status'),
        'catalog' => kv($db, 'catalog')?->version,
        'settings' => settings_now($db),
        'trades' => array_map(fn ($t) => json_decode($t['data']), $trades),
        'rev' => $trades ? max($rev, (int) end($trades)['rev']) : $rev,
        'events' => array_map(fn ($e) => ['id' => (int) $e['id'], 'ts' => (int) $e['ts'], 'level' => $e['level'], 'text' => $e['text']], $events),
        'event' => $events ? (int) end($events)['id'] : $event,
        'commands' => array_map(fn ($c) => ['id' => (int) $c['id'], 'name' => $c['name'], 'args' => json_decode($c['args']),
            'created' => (int) $c['created'], 'state' => $c['state'], 'result' => $c['result']], $commands),
        'reports' => (int) rows($db, 'SELECT COALESCE(MAX(rowid), 0) AS n FROM reports')[0]['n'],
    ];
}

/** Jonli natija: strategiyalar bo'yicha va vaqt bo'yicha yig'ilgan. */
function read_results(PDO $db): array
{
    $journal = (string) kv($db, 'journal', '');
    $strategies = rows($db, "SELECT sid || ':' || tf AS key, COUNT(*) AS trades, SUM(r > 0) AS wins, SUM(r) AS r, SUM(usd) AS usd, MIN(closed) AS first
                             FROM trades WHERE journal = ? AND state = 'yopildi' GROUP BY sid, tf ORDER BY sid", [$journal]);
    $curve = [];
    $total = 0.0;
    foreach (rows($db, "SELECT closed, usd FROM trades WHERE journal = ? AND state = 'yopildi' ORDER BY closed, id", [$journal]) as $t) {
        $total += (float) $t['usd'];
        $curve[] = [(int) $t['closed'], round($total, 2)];
    }
    $step = (int) ceil(count($curve) / 500);
    if ($step > 1) { // grafik uchun yetarli, oxirgi nuqta doim qoladi
        $last = end($curve);
        $curve = array_values(array_filter($curve, fn ($k) => $k % $step === 0, ARRAY_FILTER_USE_KEY));
        $curve[] = $last;
    }
    return [
        'strategies' => array_map(fn ($s) => ['key' => $s['key'], 'trades' => (int) $s['trades'], 'wins' => (int) $s['wins'],
            'r' => round((float) $s['r'], 2), 'usd' => round((float) $s['usd'], 2), 'first' => (int) $s['first']], $strategies),
        'curve' => $curve,
    ];
}

function send_csv(PDO $db, int $tz): void
{
    $names = [];
    foreach (kv($db, 'catalog')->strategies ?? [] as $s) {
        $names[(int) $s->sid] = $s->name;
    }
    $shift = max(-840, min(840, $tz)) * 60;
    $time = fn ($ts) => $ts === null ? '' : gmdate('Y-m-d H:i', (int) $ts + $shift);
    $cell = function ($x): string {
        if (is_int($x) || is_float($x)) {
            return str_replace('.', ',', (string) $x);
        }
        $x = (string) $x;
        if ($x !== '' && strpbrk($x[0], "=+-@\t\r") !== false) {
            $x = "'" . $x; // Excel matnni formula deb bajarib yubormasin
        }
        return strpbrk($x, ";\"\n") === false ? $x : '"' . str_replace('"', '""', $x) . '"';
    };
    $unit = kv($db, 'status')?->account?->currency ?? 'USD';
    header('Content-Type: text/csv; charset=utf-8');
    header('Content-Disposition: attachment; filename="oltin-savdolar.csv"');
    $lines = [['Raqam', 'Strategiya', 'Nomi', 'Taymfreym', 'Tomon', 'Ochildi', 'Yopildi', 'Lot', 'Kirish', 'SL', 'TP',
               "Risk, $unit", "Natija, $unit", 'Natija, R', 'Sabab']];
    foreach (rows($db, "SELECT data FROM trades WHERE journal = ? AND state = 'yopildi' ORDER BY closed, id",
        [(string) kv($db, 'journal', '')]) as $row) {
        $t = json_decode($row['data']);
        $lines[] = [$t->id, $t->sid, $names[$t->sid] ?? '', $t->tf, $t->side > 0 ? 'BUY' : 'SELL', $time($t->opened), $time($t->closed),
                    $t->lots, $t->entry, $t->sl0, $t->tp ?? '', round($t->risk_usd, 2), $t->result_usd, $t->result_r, $t->reason];
    }
    echo "sep=;\r\n";
    foreach ($lines as $line) {
        echo implode(';', array_map($cell, $line)), "\r\n";
    }
}

function send_file(string $name, string $type, string $body): void
{
    header('Content-Type: ' . $type);
    header('Content-Disposition: attachment; filename="' . $name . '"');
    header('Content-Length: ' . strlen($body));
    echo $body;
}

/** Tayyor ZIP ga siqilmagan bitta fayl qo'shadi. PHP dagi ZipArchive hamma hostingda ham yoqilmagan. */
function zip_add(string $zip, string $name, string $body): string
{
    $end = (int) strrpos($zip, "PK\x05\x06");
    ['count' => $count, 'size' => $size, 'at' => $at] = unpack('vcount/Vsize/Vat', $zip, $end + 10);
    [$year, $month, $day, $hour, $minute] = array_map('intval', explode(' ', date('Y n j G i')));
    $meta = pack('v5V3v2', 20, 0, 0, $hour << 11 | $minute << 5, $year - 1980 << 9 | $month << 5 | $day,
        crc32($body), strlen($body), strlen($body), strlen($name), 0);
    $entry = "PK\x03\x04" . $meta . $name . $body;
    $row = "PK\x01\x02" . pack('v', 20) . $meta . pack('v3V2', 0, 0, 0, 0, $at) . $name;
    return substr($zip, 0, $at) . $entry . substr($zip, $at, $size) . $row
        . "PK\x05\x06" . pack('v4V2v', 0, 0, $count + 1, $count + 1, $size + strlen($row), $at + strlen($entry), 0);
}

function robot_ini(PDO $db): string
{
    $host = (string) ($_SERVER['HTTP_HOST'] ?? '');
    if (!preg_match('/^[a-z0-9.-]+(:\d+)?$/i', $host)) {
        throw new PanelError('manzil', 'Sayt manzilini aniqlab bo\'lmadi', 400);
    }
    $local = (bool) preg_match('/^(localhost|127\.0\.0\.1)(:|$)/', $host);
    $folder = rtrim(str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'])), '/');
    $key = kv($db, 'robot_key');
    $text = <<<INI
    ; Oltin robot sozlamasi. Ichida maxfiy kalit bor, bu faylni hech kimga bermang.
    ; MT5 paroli bu yerga yozilmaydi: robot MT5 da ochiq turgan hisobga ulanadi.
    [hosting]
    manzil = %s
    kalit = %s

    [mt5]
    ; Robot MT5 ni topa olmasa, terminal64.exe ning to'liq yo'lini yozing
    yol =
    ; Bo'sh qolsa, oltin belgisini (XAUUSD, XAUUSDm ...) robot o'zi topadi
    belgi =
    ; Haqiqiy pulli hisobda ishlashga ruxsat berish uchun ha deb yozing va robotni qayta oching
    haqiqiy_hisob = yo'q

    INI;
    return str_replace("\n", "\r\n", sprintf($text, ($local ? 'http' : 'https') . '://' . $host . $folder, $key));
}

// --- yozish -------------------------------------------------------------------------------

function api_write(PDO $db, string $action, stdClass $in, string $token): void
{
    switch ($action) {
        case 'chiqish':
            run($db, 'DELETE FROM sessions WHERE h = ?', [hash('sha256', $token)]);
            send_cookie('', 1);
            break;
        case 'parol':
            confirm_password($db, $in->eski ?? null);
            set_password($db, $in->yangi ?? null);
            send_json(['ok' => true, 'csrf' => csrf(start_session($db))]); // eski sahifa ishlashda davom etsin
            return;
        case 'kalit':
            confirm_password($db, $in->parol ?? null);
            kv_set($db, 'robot_key', bin2hex(random_bytes(32)));
            break;
        case 'sozlama':
            $values = checked_settings($db, $in->values ?? null);
            kv_set($db, 'settings', (object) ($values + (array) kv($db, 'settings', [])));
            kv_set($db, 'settings_version', bin2hex(random_bytes(8)));
            break;
        case 'yurish':
            if (!is_bool($in->on ?? null)) {
                throw new PanelError('shakl', 'Qiymat noto\'g\'ri', 400);
            }
            set_running($db, $in->on);
            if ($in->on) {
                kv_set($db, 'switched', false);
            }
            break;
        case 'yop':
            $id = $in->savdo ?? null;
            if (!is_int($id) || !rows($db, 'SELECT id FROM trades WHERE journal = ? AND id = ? AND state NOT IN ' . DONE_STATES,
                [(string) kv($db, 'journal', ''), $id])) {
                throw new PanelError('savdo', 'Bu savdo allaqachon yopilgan', 404);
            }
            add_command($db, 'yop', ['savdo' => $id], CLOSE_TTL);
            break;
        case 'hammasini_yop':
            set_running($db, false);
            add_command($db, 'hammasini_yop', [], CLOSE_TTL);
            break;
        case 'test':
            $keys = strategy_keys($db, $in->kalitlar ?? null, ['JAMI']);
            if (!$keys) {
                throw new PanelError('test', 'Kamida bitta strategiya tanlang', 400);
            }
            add_command($db, 'test', ['kalitlar' => $keys], TEST_TTL);
            break;
        case 'test_toxtat':
            add_command($db, 'test_toxtat', [], CLOSE_TTL);
            break;
        default:
            throw new PanelError('amal', 'Noma\'lum amal', 400);
    }
    send_json(['ok' => true]);
}

/** Kirgan odamning parolini qayta so'raydi. Sessiya bor, shuning uchun xato 403. */
function confirm_password(PDO $db, mixed $password): void
{
    try {
        check_password($db, $password);
    } catch (PanelError $e) {
        throw $e->getCode() === 401 ? new PanelError('parol', $e->getMessage(), 403) : $e;
    }
}

function strategy_keys(PDO $db, mixed $keys, array $also = []): array
{
    $known = [...(kv($db, 'catalog')->keys ?? []), ...$also];
    if (!is_array($keys)) {
        throw new PanelError('strategiya', 'Strategiyalar ro\'yxati noto\'g\'ri', 400);
    }
    foreach ($keys as $k) {
        if (!is_string($k) || !in_array($k, $known, true)) {
            throw new PanelError('strategiya', 'Noma\'lum strategiya', 400);
        }
    }
    return array_values(array_unique($keys));
}

/** Sozlamani robot yuborgan ro'yxat bo'yicha tekshiradi. Robot uni o'zida yana bir marta tekshiradi. */
function checked_settings(PDO $db, mixed $values): array
{
    $catalog = kv($db, 'catalog');
    if ($catalog === null) {
        throw new PanelError('robot', 'Avval robotni ulang: sozlamalar ro\'yxatini robot yuboradi', 409);
    }
    if (!$values instanceof stdClass) {
        throw new PanelError('shakl', 'Sozlama shakli noto\'g\'ri', 400);
    }
    $fields = array_column($catalog->fields, null, 'key');
    $out = [];
    foreach (get_object_vars($values) as $name => $value) {
        if ($name === 'strategies') {
            $out[$name] = strategy_keys($db, $value);
            continue;
        }
        $f = $fields[$name] ?? null;
        $good = $f !== null && match ($f->kind) {
            'belgi' => is_bool($value),
            'butun' => is_int($value) && $value >= $f->lo && $value <= $f->hi,
            default => (is_int($value) || is_float($value)) && $value >= $f->lo && $value <= $f->hi,
        };
        if (!$good) {
            $range = $f && $f->kind !== 'belgi' ? " ({$f->lo} dan {$f->hi} gacha)" : '';
            throw new PanelError('sozlama', ($f->label ?? $name) . ": qiymat noto'g'ri$range", 400);
        }
        $out[$name] = $value;
    }
    return $out;
}
