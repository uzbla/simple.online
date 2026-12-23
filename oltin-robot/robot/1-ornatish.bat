@echo off
rem Robot uchun kerakli dasturlarni shu papkaning o'ziga (.venv) o'rnatadi, hammasini tekshiradi va robotni ochadi.
rem Qayta ishga tushirilsa, yangidan o'rnatadi.
setlocal
chcp 65001 >nul
title Oltin robot: o'rnatish
cd /d "%~dp0"
if not exist "oltin_robot\cli.py" goto zip

echo Python qidirilmoqda...
set "PY313=%LocalAppData%\Programs\Python\Python313"
set "PY="
call :qidir
if defined PY goto kutubxona

echo.
echo Kompyuterda robotga mos Python topilmadi.
echo Uni python.org saytidan yuklab o'rnatish uchun istalgan tugmani bosing.
pause >nul
set "FAYL=%TEMP%\python-3.13.17-amd64.exe"
curl.exe --fail --location --output "%FAYL%" https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.exe || goto qolda
echo Python o'rnatilmoqda, biroz kuting...
start /wait "" "%FAYL%" /passive InstallAllUsers=0 Include_launcher=0 Include_test=0 TargetDir="%PY313%"
call :qidir
if not defined PY goto qolda

:kutubxona
%PY% --version
echo Kutubxonalar o'rnatilmoqda. Internet tezligiga qarab bir necha daqiqa oladi...
%PY% -m venv --clear .venv || goto xato
set "VPY=.venv\Scripts\python.exe"
%VPY% -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt || goto xato
%VPY% -c "import MetaTrader5" >nul 2>nul && goto tayyor
echo MetaTrader5 yangi numpy bilan ochilmadi, eskirog'i sinab ko'rilmoqda...
%VPY% -m pip install --disable-pip-version-check --only-binary=:all: --quiet "numpy<2" 2>nul
%VPY% -c "import MetaTrader5" || goto ochilmadi

:tayyor
echo.
echo Hammasi o'rnatildi. Endi panel, MT5 va hisob tekshiriladi.
echo.
rem Robot "call" siz ochiladi: shu oyna ochiq turganda fayllar yangilansa, cmd eski joyiga qaytib adashmaydi.
%VPY% -m oltin_robot tayyorla || goto tamom
".\3-ishga-tushirish.bat"
goto tamom

:zip
echo Avval ZIP faylni oching: ustiga sichqonchaning o'ng tugmasini bosib, "Extract All" ni tanlang.
echo Keyin 1-ornatish.bat ni ochilgan papkadan ishga tushiring.
goto tamom

:qolda
echo.
echo Python'ni o'zingiz o'rnating. Hozir sahifa ochiladi: undan "Windows installer (64-bit)" ni yuklab oching.
echo U o'rnatilgach, 1-ornatish.bat ni yana ishga tushiring.
start "" https://www.python.org/downloads/release/python-31317/
goto tamom

:ochilmadi
echo.
echo MetaTrader5 kutubxonasi o'rnatildi, lekin ochilmadi. Oxirgi xato qatoriga qarang:
echo "Application Control policy" yozilgan bo'lsa, uni Windows'dagi Smart App Control to'sib qo'ygan.
echo "module could not be found" yozilgan bo'lsa, Microsoft Visual C++ (x64) ni o'rnatib, qaytadan urinib ko'ring:
echo https://aka.ms/vs/17/release/vc_redist.x64.exe
goto tamom

:xato
echo.
echo O'rnatib bo'lmadi, sababi yuqorida yozilgan.
echo Robot hozir ishlab turgan bo'lsa, uning oynasini yoping. Internetni tekshirib, qaytadan urinib ko'ring.

:tamom
echo.
pause
exit /b

:qidir
for %%V in (3.13 3.12 3.14 3.11 3.10) do if not defined PY call :sina py -%%V
if not defined PY call :sina "%PY313%\python.exe"
if not defined PY call :sina python
exit /b

:sina
%* -c "import struct, sys; sys.exit(struct.calcsize('P') != 8 or not (3, 10) <= sys.version_info[:2] <= (3, 14))" <nul >nul 2>nul && set PY=%*
exit /b
