$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root
if ($env:OS -ne 'Windows_NT') { throw 'Windows 10/11 is required.' }
if (-not (Test-Path '.venv\Scripts\python.exe')) {
  if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Install 64-bit Python 3.12 with the Python launcher (py), then retry.' }
  py -3.12 -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw 'Failed to create the Python 3.12 virtual environment.' }
}
& '.\.venv\Scripts\python.exe' -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'Failed to update pip.' }
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check the pip error above.' }
if (-not (Test-Path 'config.json')) { Copy-Item 'config.example.json' 'config.json' }
Write-Host 'Installation complete. Configure the Codex HTTP backend and token, open logged-in WeChat, then run start.ps1.'
