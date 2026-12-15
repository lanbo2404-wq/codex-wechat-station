$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root
if (-not (Test-Path '.venv\Scripts\python.exe')) {
  py -3.12 -m venv .venv
}
& '.\.venv\Scripts\python.exe' -m pip install --upgrade pip
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
if (-not (Test-Path 'config.json')) { Copy-Item 'config.example.json' 'config.json' }
Write-Host '瀹夎瀹屾垚銆傝鐧诲綍骞舵墦寮€寰俊锛屽啀杩愯 start.ps1銆?
