@echo off
setlocal
cd /d "%~dp0"
set "PY=%~dp0_internal\python\python.exe"
set "SCRIPT=%~dp0_internal\app\rekord_compatibility.py"
set "DB=%APPDATA%\Pioneer\rekordbox\master.db"
echo LBR PERFORMANCE 3.0 - diagnostic experimental uniquement
echo Ferme Rekordbox et la version habituelle de LBR avant ce test.
echo Ce diagnostic travaille sur des copies et ne valide pas l'USB.
if not exist "%PY%" goto missing
if not exist "%SCRIPT%" goto missing
if not exist "%DB%" goto missing
echo.
choice /C ON /N /M "Lancer le diagnostic sur copie ? O/N : "
if not errorlevel 1 exit /b 1
if errorlevel 2 exit /b 0
"%PY%" -E -s -B "%SCRIPT%" --db "%DB%" > "%~dp0diagnostic-local.json" 2> "%~dp0diagnostic-local-errors.log"
set "RC=%ERRORLEVEL%"
type "%~dp0diagnostic-local.json"
echo.
echo Code retour : %RC%
echo Rapport : diagnostic-local.json (peut contenir des chemins prives).
pause
exit /b %RC%
:missing
echo Runtime, script ou master.db introuvable. Aucun test lance.
pause
exit /b 1
