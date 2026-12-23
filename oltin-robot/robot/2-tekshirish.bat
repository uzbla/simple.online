@echo off
rem Panel, MT5 va hisob robotga tayyormi, shuni tekshiradi.
setlocal
chcp 65001 >nul
title Oltin robot: tekshirish
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto ornatilmagan

.venv\Scripts\python.exe -m oltin_robot tekshir || goto tamom
echo.
choice /c hy /n /m "Demo hisobda 0.01 lotlik sinov savdosi ham qilinsinmi? U darhol yopiladi. [h = ha, y = yo'q] "
if errorlevel 2 goto tamom
echo.
.venv\Scripts\python.exe -m oltin_robot tekshir --savdo
goto tamom

:ornatilmagan
echo Avval 1-ornatish.bat ni ishga tushiring.

:tamom
echo.
pause
exit /b
