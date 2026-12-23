<?php
// Robot bilan aloqa. Har ikki tomon xabari maxfiy kalit bilan imzolanadi.
declare(strict_types=1);

const CLOCK_LIMIT = 300;
const KEEP_EVENTS = 5000;
const WATCH_SECONDS = 30;

function sign(string $key, string $who, int $t, string $n, string $d): string
{
    return hash_hmac('sha256', "$who|$t|$n|$d", $key);
}

function robot_main(): void
{
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
        throw new PanelError('usul', 'Bu manzil faqat robot uchun. Panel: index.php', 405);
    }
    $in = json_decode(read_body(), true);
    $shape = is_array($in) && is_int($in['t'] ?? null) && is_string($in['n'] ?? null) && is_string($in['d'] ?? null)
        && is_string($in['s'] ?? null) && preg_match('/^[0-9a-f]{32}$/', $in['n']);
    if (!$shape) {
        throw new PanelError('shakl', 'So\'rov shakli noto\'g\'ri', 400);
    }
    $db = open_db();
    $key = (string) kv($db, 'robot_key', '');
    ['t' => $t, 'n' => $n, 'd' => $d, 's' => $s] = $in;
    if ($key === '' || !hash_equals(sign($key, 'robot', $t, $n, $d), $s)) {
        throw new PanelError('imzo', 'Kalit mos emas. sozlama.ini faylini paneldan qaytadan yuklab oling.', 403);
    }
    if (abs(time() - $t) > CLOCK_LIMIT) {
        throw new PanelError('vaqt', 'Robot turgan kompyuter soati noto\'g\'ri', 400, ['server_time' => time()]);
    }
    $data = json_decode($d);
    $ping = ($data->ping ?? null) === true; // `tekshir` buyrug'i: faqat kalit va soatni sinaydi
    if (!$data instanceof stdClass || (!$ping && !preg_match('/^[0-9a-f]{16}$/', (string) ($data->journal ?? '')))) {
        throw new PanelError('shakl', 'So\'rov ichi noto\'g\'ri', 400);
    }
    $db->exec('BEGIN IMMEDIATE');
    run($db, 'DELETE FROM nonces WHERE ts < ?', [time() - 3 * CLOCK_LIMIT]);
    if (run($db, 'INSERT OR IGNORE INTO nonces VALUES (?, ?)', [$n, time()]) === 0) {
        throw new PanelError('takror', 'Bu so\'rov allaqachon qabul qilingan', 409);
    }
    if (!$ping) {
        save_from_robot($db, $data);
    }
    $answer = json_encode($ping ? ['now' => time()] : answer_robot($db, $data), JSON_FLAGS);
    $db->exec('COMMIT');
    send_json(['t' => time(), 'n' => $n, 'd' => $answer, 's' => sign($key, 'panel', time(), $n, $answer)]);
}

function save_from_robot(PDO $db, stdClass $data): void
{
    $journal = $data->journal;
    $before = kv($db, 'journal');
    if ($before !== $journal) {
        kv_set($db, 'journal', $journal);
    }
    if ($before !== null && $before !== $journal) { // boshqa hisob: demo uchun berilgan ruxsat haqiqiy pulga o'tib ketmasin
        set_running($db, false);
        kv_set($db, 'switched', true);
        run($db, "UPDATE commands SET state = 'eskirdi', result = 'Boshqa hisob ulandi, buyruq bekor qilindi'
                  WHERE state IN ('navbatda', 'yuborildi')");
    }
    kv_set($db, 'status', $data->status ?? new stdClass());
    kv_set($db, 'seen', time());
    if (($data->catalog ?? null) instanceof stdClass) {
        kv_set($db, 'catalog', $data->catalog);
    }
    foreach ((array) ($data->trades ?? []) as [$rev, $t]) {
        run($db, 'REPLACE INTO trades VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [$journal, (int) $t->id, (int) $rev, (string) $t->state,
            (int) $t->sid, (string) $t->tf, $t->closed, (float) $t->result_usd, (float) $t->result_r, json_encode($t, JSON_FLAGS)]);
    }
    foreach ((array) ($data->events ?? []) as $e) {
        run($db, 'INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?, ?)',
            [$journal, (int) $e->id, (int) $e->ts, (string) $e->level, (string) $e->text]);
    }
    if (!empty($data->events)) {
        run($db, 'DELETE FROM events WHERE journal = ? AND id <= (SELECT MAX(id) FROM events WHERE journal = ?) - ' . KEEP_EVENTS,
            [$journal, $journal]);
    }
    foreach ((array) ($data->reports ?? []) as $r) {
        $r->journal = $journal;
        run($db, 'REPLACE INTO reports VALUES (?, ?, ?)', [(string) $r->key, time(), json_encode($r, JSON_FLAGS)]);
    }
    foreach ((array) ($data->acks ?? []) as $a) {
        run($db, "UPDATE commands SET state = ?, result = ? WHERE id = ? AND state IN ('navbatda', 'yuborildi')",
            [$a->ok ? 'bajarildi' : 'xato', (string) $a->text, (int) $a->id]);
    }
}

function answer_robot(PDO $db, stdClass $data): array
{
    expire_commands($db);
    $commands = [];
    foreach (rows($db, "SELECT * FROM commands WHERE state IN ('navbatda', 'yuborildi') ORDER BY id") as $c) {
        $commands[] = ['id' => (int) $c['id'], 'name' => $c['name'], 'args' => json_decode($c['args']),
                       'age' => max(0, time() - (int) $c['created'])];
    }
    run($db, "UPDATE commands SET state = 'yuborildi' WHERE state = 'navbatda'");
    $last = fn (string $sql): int => (int) rows($db, $sql, [$data->journal])[0]['n'];
    $watched = time() - (int) kv($db, 'viewed', 0) < WATCH_SECONDS;
    $out = [
        'now' => time(),
        'poll' => $watched ? 2 : 10,
        'cursor' => [
            'trades' => $last('SELECT COALESCE(MAX(rev), 0) AS n FROM trades WHERE journal = ?'),
            'events' => $last('SELECT COALESCE(MAX(id), 0) AS n FROM events WHERE journal = ?'),
        ],
        'catalog' => kv($db, 'catalog')?->version,
        'commands' => $commands,
    ];
    $settings = settings_now($db);
    if ($settings['version'] !== ($data->settings_version ?? null)) {
        $out['settings'] = $settings;
    }
    return $out;
}
