@echo off
if not exist "%~dp0scripts\Install-Mod.ps1" goto zip
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\Install-Mod.ps1"
pause
exit /b
:zip
echo Unzip the whole folder first: right-click the zip, then Extract All.
pause
