<?php
if (PHP_VERSION_ID < 80000) {
    header('Content-Type: application/json', true, 500);
    echo '{"xato":"php","matn":"Hostingda PHP 8.0 yoki yangirog\'i kerak"}';
    exit;
}
require __DIR__ . '/lib/common.php';
require __DIR__ . '/lib/robot.php';
run_json('robot_main');
