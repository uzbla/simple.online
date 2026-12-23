<?php
// Eski PHP da ham o'qiladigan qilib yozilgan: xabar ko'rinsin.
if (PHP_VERSION_ID < 80000) {
    header('Content-Type: text/plain; charset=utf-8', true, 500);
    echo 'Panel uchun PHP 8.0 yoki yangirog\'i kerak, hostingda ' . PHP_VERSION . ' turibdi. '
        . 'cPanel > Select PHP Version (yoki MultiPHP Manager) bo\'limida 8.1 yoki undan yangisini tanlang.';
    exit;
}
define('PANEL_VERSION', '1.2.0');
require __DIR__ . '/lib/common.php';
require __DIR__ . '/lib/page.php';
page_main();
