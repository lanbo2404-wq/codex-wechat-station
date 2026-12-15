$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw 'Run install.ps1 first.' }
& $python (Join-Path $root 'app.py')
if ($LASTEXITCODE -ne 0) { throw 'The assistant exited with an error. See the output above.' }
