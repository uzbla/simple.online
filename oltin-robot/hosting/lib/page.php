<?php
// Sahifalar: parol qo'yish, kirish va panelning o'zi.
declare(strict_types=1);

function page_main(): void
{
    ini_set('display_errors', '0');
    base_headers();
    header('Content-Type: text/html; charset=utf-8');
    header("Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        . "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'");
    try {
        $db = open_db();
        $post = ($_SERVER['REQUEST_METHOD'] ?? '') === 'POST';
        $error = '';
        if ($post) {
            try {
                page_post($db);
                header('Location: ./', true, 303);
                return;
            } catch (PanelError $e) {
                http_response_code($e->getCode());
                $error = $e->getMessage();
            }
        }
        if (needs_password($db)) {
            show_password_form(true, $error);
        } elseif (($token = session_token($db)) !== null) {
            show_app(csrf($token));
        } else {
            show_password_form(false, $error);
        }
    } catch (PanelError $e) {
        http_response_code(500);
        show_page('Sozlash kerak', '<main class="gate"><h1>Panel ishga tushmadi</h1><p>' . h($e->getMessage()) . '</p></main>');
    } catch (Throwable $e) {
        error_log('oltin panel: ' . get_class($e) . ': ' . $e->getMessage() . ' @ ' . basename($e->getFile()) . ':' . $e->getLine());
        http_response_code(500);
        show_page('Xato', '<main class="gate"><h1>Panelda ichki xato</h1><p>Hosting xatolar jurnalini (error log) ko\'ring.</p></main>');
    }
}

function page_post(PDO $db): void
{
    $action = $_POST['amal'] ?? '';
    if ($action === 'ornatish') {
        if (!needs_password($db)) {
            throw new PanelError('parol', 'Parol allaqachon qo\'yilgan', 403);
        }
        if (($_POST['parol'] ?? '') !== ($_POST['parol2'] ?? null)) {
            throw new PanelError('parol', 'Ikkala parol bir xil emas', 400);
        }
        set_password($db, $_POST['parol']);
    } elseif ($action === 'kirish') {
        check_password($db, $_POST['parol'] ?? null);
    } else {
        throw new PanelError('amal', 'Noma\'lum amal', 400);
    }
    start_session($db);
}

function h(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

/** Manzil fayl mazmuniga bog'liq: panel yangilansa, brauzer eski nusxani ishlatmaydi. */
function asset(string $file): string
{
    return $file . '?v=' . substr((string) md5_file(dirname(__DIR__) . "/$file"), 0, 8);
}

function show_page(string $title, string $body): void
{
    [$icon, $css, $ui, $app] = array_map('asset', ['assets/icon.svg', 'assets/app.css', 'assets/ui.js', 'assets/app.js']);
    echo <<<HTML
    <!doctype html>
    <html lang="uz">
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="robots" content="noindex">
    <title>$title</title>
    <meta name="theme-color" content="#14275a">
    <link rel="icon" href="$icon">
    <link rel="stylesheet" href="$css">
    <script src="$ui" defer></script>
    <script src="$app" defer></script>
    </head>
    $body
    </html>
    HTML;
}

function show_password_form(bool $new, string $error): void
{
    $title = $new ? 'Panelga parol qo\'ying' : 'Panelga kirish';
    $hint = $new ? '<p>Bu parol bilan robotni istalgan joydan boshqarasiz. Kamida ' . MIN_PASSWORD
        . ' ta belgi. Exness yoki MT5 parolini ishlatmang.</p>' : '';
    $second = $new ? '<label>Parolni takrorlang<input type="password" name="parol2" required autocomplete="new-password"></label>' : '';
    $first = $new ? 'autocomplete="new-password" minlength="' . MIN_PASSWORD . '"' : 'autocomplete="current-password"';
    $action = $new ? 'ornatish' : 'kirish';
    $button = $new ? 'Parolni saqlash' : 'Kirish';
    $alert = $error === '' ? '' : '<p class="alert" role="alert">' . h($error) . '</p>';
    show_page($title, <<<HTML
    <body class="gate-page">
    <main class="gate">
    <h1>$title</h1>
    $hint
    $alert
    <form method="post" action="./">
    <input type="hidden" name="amal" value="$action">
    <label>Parol<input type="password" name="parol" required autofocus $first></label>
    $second
    <button>$button</button>
    </form>
    </main>
    </body>
    HTML);
}

/** Panel ochildi, demak o'rnatgich ishini tugatdi. Yangiroq versiyaniki hali kerak, boshqa dasturnikiga ham tegilmaydi. */
function remove_installer(): void
{
    $panel = dirname(__DIR__);
    $places = basename($panel) === 'oltin' ? [$panel, dirname($panel)] : [$panel]; // o'rnatgich faqat «oltin» papkasini yaratadi
    foreach ($places as $folder) {
        $file = $folder . '/install.php';
        $code = @is_file($file) ? (string) @file_get_contents($file) : '';
        if (str_contains(substr($code, 0, 200), 'Oltin robot paneli')
            && preg_match("/define\('PANEL_VERSION', '([\d.]+)'\)/", $code, $m) && version_compare($m[1], PANEL_VERSION, '<=')) {
            @unlink($file);
        }
    }
}

function show_app(string $csrf): void
{
    remove_installer();
    $version = PANEL_VERSION;
    $robot = is_file(dirname(__DIR__) . '/oltin-robot.zip') ? ' data-robot="' . asset('oltin-robot.zip') . '"' : '';
    show_page('Oltin robot', "<body data-csrf=\"$csrf\" data-version=\"$version\"$robot><div id=\"app\"></div></body>");
}
