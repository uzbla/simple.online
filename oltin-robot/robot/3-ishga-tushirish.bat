@echo off
rem Robotni ishga tushiradi. Oyna yopilsa, robot ham to'xtaydi.
setlocal
chcp 65001 >nul
title Oltin robot ishlayapti, bu oynani yopmang
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto ornatilmagan

:boshi
.venv\Scripts\python.exe -m oltin_robot ishga
if %errorlevel%==0 goto tamom
if %errorlevel%==2 goto tamom
echo.
echo Robot kutilmaganda to'xtadi. 10 soniyadan keyin o'zi qayta ishga tushadi.
ping -n 11 127.0.0.1 >nul
goto boshi

:ornatilmagan
echo Avval 1-ornatish.bat ni ishga tushiring.

:tamom
echo.
pause
exit /b
