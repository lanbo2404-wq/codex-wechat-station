@echo off
cd /d "%~dp0"
if exist "runtime\python\python.exe" (
 "runtime\python\python.exe" doctor.py
) else (
 echo Bundled Python missing. Download the full Windows x64 ZIP.
)
pause
