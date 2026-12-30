@echo off
rem Ouvre PERFORMANCE 3.1 Alpha 2 (interface Qt, bibliotheques fictives uniquement) dans le conteneur du banc.
for /d %%D in ("%~dp0..\..\portable-3.0.1\extrait\*") do set "PY=%%D\_internal\python\python.exe"
"%PY%" -B -s -X utf8 "%~dp0lancer.py" %*
if errorlevel 1 pause
