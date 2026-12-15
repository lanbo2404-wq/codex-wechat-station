@echo off
cd /d "%~dp0"
if not exist "runtime\codex\bin\codex.exe" (
 echo Download the full Windows x64 release ZIP first.
 pause
 exit /b 1
)
if not exist "data\codex-home" mkdir "data\codex-home"
set "CODEX_HOME=%~dp0data\codex-home"
"%~dp0runtime\codex\bin\codex.exe" login
pause
