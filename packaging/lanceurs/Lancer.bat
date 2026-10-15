@echo off
rem Tronconneur d appels d urgence (Windows) : double-cliquer. Aucune installation requise.
rem Si Windows SmartScreen avertit : "Informations complementaires", puis "Executer quand meme".
setlocal
chcp 65001 >nul
set "ICI=%~dp0"
set "PYTHONPATH=%ICI%app;%ICI%lib"
set PYTHONNOUSERSITE=1
set HF_HUB_OFFLINE=1
set PYTHONUTF8=1
set "TRONCONNEUR_RACINE=%ICI%"
"%ICI%python\python.exe" -m tronconneur %*
if errorlevel 1 pause
