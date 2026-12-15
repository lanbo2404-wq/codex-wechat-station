$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root
if ($env:OS -ne 'Windows_NT') { throw 'Windows 10/11 is required.' }
if (Test-Path 'runtime\python\python.exe') {
  $python = Join-Path $root 'runtime\python\python.exe'
} else {
if (-not (Test-Path '.venv\Scripts\python.exe')) {
  if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Install 64-bit Python 3.12 with the Python launcher (py), then retry.' }
  py -3.12 -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw 'Failed to create the Python 3.12 virtual environment.' }
}
$python = Join-Path $root '.venv\Scripts\python.exe'
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'Failed to update pip.' }
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the pip error above.' }
}
& $python -c 'import fastapi,uvicorn,psutil,pypdf,docx,openpyxl,fitz'
if ($LASTEXITCODE -ne 0) { throw 'Bundled dependencies are missing. Download the full Windows x64 ZIP again.' }
if (-not (Test-Path 'runtime\codex\bin\codex.exe')) { throw 'Codex runtime missing. Download the full Windows x64 release ZIP, not GitHub Source code.' }
if (-not (Test-Path 'config.json')) { Copy-Item 'config.example.json' 'config.json' }
& $python -c 'from local_backend import prepare; prepare()'
if ($LASTEXITCODE -ne 0) { throw 'Local backend initialization failed.' }
Write-Host 'Ready. Run login.cmd to sign in to Codex, open logged-in WeChat, then run start.cmd. Run doctor.cmd for diagnostics.'
