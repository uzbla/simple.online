<?php
// Oltin robot paneli: o'rnatgich. Shu bitta faylni sayt papkasiga (public_html) yuklang va brauzerda oching:
// https://saytingiz.uz/install.php. Panel ochilgach, bu faylni uning o'zi o'chiradi.
//
// Kod PHP 5.4 ham o'qiy oladigan qilib yozilgan: PHP eski bo'lsa, oq sahifa emas, tushuntirish chiqadi.
// Fayl oxirida panelning hamma fayllari turadi, ularni yigish.py qo'shadi.

ini_set('display_errors', '0');
header('Content-Type: text/html; charset=utf-8');
header('Cache-Control: no-store');
header('X-Robots-Tag: noindex, nofollow');
header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'self'; "
    . "base-uri 'none'; frame-ancestors 'none'");
if (function_exists('umask')) {
    umask(0022); // aks holda ba'zi hostinglarda sayt yangi fayllarni o'qiy olmaydi
}

$files = payload();
$inside = version_in(__DIR__) !== ''; // panelning o'z papkasiga yuklangan bo'lsa, o'shani yangilaydi
$dir = __DIR__ . ($inside ? '' : '/oltin');
$home = $inside ? './' : 'oltin/';
$old = version_in($dir);
$new = $files ? version_of($files['index.php']) : '';
$problems = problems($files, $dir, $old, $new);

if (!$problems && $_SERVER['REQUEST_METHOD'] === 'POST') {
    $failed = install($files, $dir);
    if ($failed === '') {
        // 307: brauzer shu formani panelning o'ziga ham yuboradi. Parolni o'sha tekshiradi va saqlaydi.
        header('Location: ' . $home, true, $old === '' ? 307 : 303);
        exit;
    }
    http_response_code(500);
    $problems[] = 'Yozib bo\'lmadi: ' . $home . $failed . '. Hostingda joy tugagan yoki shu papkaga yozish yopiq bo\'lishi '
        . 'mumkin (Permissions: 755 kerak). Tuzatib, qaytadan urinib ko\'ring.';
}
show_installer($files, $problems, $home, $old, $new);

/** Fayl oxiridagi panel fayllari: nomi => mazmuni. Fayl chala yuklangan bo'lsa, bo'sh. */
function payload()
{
    $self = file_get_contents(__FILE__);
    $lines = explode("\n", trim(substr($self, strrpos($self, '__halt_compiler();') + 18)));
    $json = isset($lines[1]) ? trim($lines[1]) : '';
    if (md5($json) !== trim($lines[0])) {
        return [];
    }
    $files = json_decode($json, true);
    foreach ($files as $name => $body) {
        $files[$name] = is_array($body) ? base64_decode($body[0]) : $body; // robot ZIP i matn emas
    }
    return $files;
}

function version_of($code)
{
    return preg_match("/define\('PANEL_VERSION', '([\d.]+)'\)/", $code, $m) ? $m[1] : '';
}

function version_in($dir)
{
    return is_file($dir . '/index.php') ? version_of((string) file_get_contents($dir . '/index.php')) : '';
}

/** O'rnatishga nima xalal beryapti va nima qilish kerak. */
function problems($files, $dir, $old, $new)
{
    $out = [];
    if (!$files) {
        $out[] = 'install.php hostingga to\'liq yuklanmagan. Uni o\'chirib, qaytadan yuklang.';
    }
    if (PHP_VERSION_ID < 80000) {
        $out[] = 'PHP 8.0 yoki yangirog\'i kerak, hostingda ' . PHP_VERSION . ' turibdi. cPanel > Select PHP Version (yoki '
            . 'MultiPHP Manager) bo\'limida 8.1 yoki undan yangisini tanlang.';
    }
    if (!extension_loaded('pdo_sqlite')) {
        $out[] = 'Hostingda pdo_sqlite yoqilmagan. cPanel > Select PHP Version > Extensions bo\'limida pdo_sqlite ni belgilang '
            . 'yoki hosting yordam xizmatidan so\'rang.';
    }
    $probe = __DIR__ . '/oltin-sinov-' . mt_rand() . '.tmp'; // nomi har safar boshqa: tugma ikki marta bosilgan bo'lishi mumkin
    if (@file_put_contents($probe, '1') === false || !@unlink($probe)) {
        $out[] = 'PHP bu papkaga yoza olmayapti. Fayl menejerida shu papkaning Permissions qiymatini 755 qiling. Bo\'lmasa, '
            . 'install.php o\'rniga oltin-panel.zip ni yuklab, Extract qiling.';
    }
    // Avval ro'yxat, keyin versiya: shu paytda boshqa so'rov o'rnatayotgan bo'lsa, index.php birinchi bo'lib paydo bo'ladi.
    $others = is_dir($dir) ? preg_grep('/^(\.|\.\.|index\.php\.\d+\.tmp)$/', scandir($dir), PREG_GREP_INVERT) : [];
    if ($others && version_in($dir) === '' && !is_file($dir . '/data/baza.php')) {
        $out[] = 'Bu yerda «oltin» degan boshqa papka bor, unga tegilmadi. Uning nomini o\'zgartiring yoki install.php ni '
            . 'boshqa papkaga yuklang.';
    }
    if ($files && $old !== '' && version_compare($old, $new, '>')) {
        $out[] = 'Hostingda yangiroq versiya turibdi: ' . $old . '. Bu install.php eski (' . $new . '), uni o\'chirib tashlang.';
    }
    return $out;
}

/** Hamma faylni yozadi. Yozib bo'lmagan faylning nomini qaytaradi, hammasi joyida bo'lsa bo'sh matn. */
function install($files, $dir)
{
    foreach ($files as $name => $body) { // index.php birinchi: ish yarmida uzilsa ham papka panelniki ekani bilinadi
        $path = $dir . '/' . $name;
        $folder = dirname($path);
        $temp = $path . '.' . mt_rand() . '.tmp';
        if ((!is_dir($folder) && !@mkdir($folder, 0755, true) && !is_dir($folder))
            || @file_put_contents($temp, $body) !== strlen($body) || !@rename($temp, $path)) {
            @unlink($temp);
            return $name;
        }
        if (function_exists('opcache_invalidate')) {
            @opcache_invalidate($path, true); // aks holda yangilangandan keyin eski kod biroz ishlab turadi
        }
    }
    return '';
}

/** Sahifa https siz ochilgan bo'lsa, https manzili. */
function https_address()
{
    $host = isset($_SERVER['HTTP_HOST']) ? $_SERVER['HTTP_HOST'] : '';
    $https = isset($_SERVER['HTTPS']) ? strtolower($_SERVER['HTTPS']) : '';
    $proxy = isset($_SERVER['HTTP_X_FORWARDED_PROTO']) ? strtolower($_SERVER['HTTP_X_FORWARDED_PROTO']) : '';
    if (($https !== '' && $https !== 'off') || $proxy === 'https' || !preg_match('/^[a-z0-9.-]+$/i', $host)) {
        return '';
    }
    return 'https://' . $host . $_SERVER['SCRIPT_NAME'];
}

function esc($text)
{
    return htmlspecialchars($text, ENT_QUOTES, 'UTF-8');
}

function show_installer($files, $problems, $home, $old, $new)
{
    $fresh = $old === '';
    $title = $problems ? 'Hozircha o\'rnatib bo\'lmaydi' : ($fresh ? 'Oltin robot panelini o\'rnatish' : 'Oltin robot panelini yangilash');
    $body = '';
    foreach ($problems as $text) {
        $body .= '<p class="alert" role="alert">' . esc($text) . "</p>\n";
    }
    if ($problems) {
        $body .= '<p><a href="">Qayta tekshirish</a></p>';
    } else {
        $about = $fresh ? 'Panel saytingizning <b>oltin</b> papkasiga joylashadi, boshqa fayllaringiz o\'zgarmaydi.'
            : 'Hostingda ' . $old . ' versiya turibdi, bu faylda ' . $new . '. Parol, sozlamalar va savdolar joyida qoladi.';
        $body .= '<p>' . $about . "</p>\n<p>✓ Hosting mos: PHP " . PHP_VERSION . ", SQLite bor, papkaga yozsa bo'ladi.</p>\n";
        $https = https_address();
        if ($https !== '') {
            $body .= '<p class="alert">Sahifa https siz ochilganga o\'xshaydi. Robot panelga faqat https orqali ulanadi, parolni ham '
                . 'himoyasiz yubormang. <a href="' . esc($https) . '">https orqali oching</a>. Ochilmasa, cPanel > SSL/TLS Status '
                . "bo'limida bepul sertifikatni yoqing.</p>\n";
        }
        $body .= "<form method=\"post\">\n" . ($fresh ? password_fields() : '')
            . '<button>' . ($fresh ? 'O\'rnatish' : ($old === $new ? 'Qayta o\'rnatish' : 'Yangilash')) . "</button>\n</form>";
    }
    if (!$fresh) {
        $body .= "\n<p><a href=\"" . $home . '">Panelni ochish</a></p>';
    }
    $css = $files ? $files['assets/app.css'] : '';
    $icon = $files ? 'data:image/svg+xml;base64,' . base64_encode($files['assets/icon.svg']) : 'data:,';
    $name = trim('Oltin robot ' . $new);
    echo <<<HTML
<!doctype html>
<html lang="uz">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>$name: o'rnatish</title>
<meta name="theme-color" content="#14275a">
<link rel="icon" href="$icon">
<style>
$css
.gate p { margin-top: 12px; }
.gate a { color: inherit; }
</style>
</head>
<body class="gate-page">
<main class="gate">
<h1>$title</h1>
$body
</main>
</body>
</html>

HTML;
}

/** Panelning o'zi kutadigan maydonlar: bu forma 307 bilan unga ham boradi. */
function password_fields()
{
    return <<<HTML
<input type="hidden" name="amal" value="ornatish">
<label>Panelga parol qo'ying<input type="password" name="parol" required minlength="10" autocomplete="new-password"></label>
<label>Parolni takrorlang<input type="password" name="parol2" required minlength="10" autocomplete="new-password"></label>
<p>Bu parol bilan robotni istalgan joydan boshqarasiz. Kamida 10 ta belgi. Exness yoki MT5 parolini ishlatmang.</p>

HTML;
}

__halt_compiler();
