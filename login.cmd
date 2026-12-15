@echo off
cd /d "%~dp0"
powershell -NoProfile -Command "if((Test-Path 'config.json') -and ((Get-Content 'config.json' -Raw -Encoding UTF8 | ConvertFrom-Json).backendMode -eq 'bundled')){exit 0}; exit 2"
if errorlevel 1 (
 echo Existing-backend mode: no new Codex login is needed. Use start.cmd.
 pause
 exit /b 0
)
if not exist "runtime\codex\bin\codex.exe" (
 echo Download the full Windows x64 release ZIP first.
 pause
 exit /b 1
)
if not exist "data\codex-home" mkdir "data\codex-home"
set "CODEX_HOME=%~dp0data\codex-home"
"%~dp0runtime\codex\bin\codex.exe" login
pause
