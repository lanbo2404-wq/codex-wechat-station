$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
if (Test-Path 'runtime\python\python.exe') { $python = Join-Path $root 'runtime\python\python.exe' }
if (-not (Test-Path $python)) { throw 'Run install.ps1 first.' }
if (-not (Test-Path 'config.json')) { throw 'Run install.cmd first.' }
$settings = Get-Content 'config.json' -Raw -Encoding UTF8 | ConvertFrom-Json
if ($settings.backendMode -eq 'bundled') {
& $python -c 'from local_backend import prepare; prepare()'
if ($LASTEXITCODE -ne 0) { throw 'Backend initialization failed.' }
if (-not $env:CODEX_BACKEND_PORT) { $env:CODEX_BACKEND_PORT = '3001' }
$backendUrl = 'http://127.0.0.1:' + $env:CODEX_BACKEND_PORT
$health = $null
try { $health = Invoke-RestMethod ($backendUrl + '/health') -TimeoutSec 3 } catch {}
$ownId = (Get-Content 'data\installation-id' -Raw).Trim()
if ($health -and ($health.service -ne 'codex-wechat-bundled-backend' -or $health.installation_id -ne $ownId)) { throw 'Backend port belongs to another installation. Set CODEX_BACKEND_PORT to a free port.' }
if (-not $health) {
  $backend = Start-Process -FilePath $python -ArgumentList @(('"' + (Join-Path $root 'local_backend.py') + '"')) -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $root 'data\backend.out.log') -RedirectStandardError (Join-Path $root 'data\backend.err.log')
  $backend.Id | Set-Content 'data\backend.pid'
  for ($attempt = 0; $attempt -lt 20; $attempt++) {
    Start-Sleep -Milliseconds 500
    try { $health = Invoke-RestMethod ($backendUrl + '/health') -TimeoutSec 2; break } catch {}
    if ($backend.HasExited) { throw 'Backend failed to start. Check data\backend.err.log and run doctor.cmd.' }
  }
  if (-not $health -or $health.installation_id -ne $ownId) { throw 'Could not confirm this backend. Check port conflicts.' }
}
$env:CODEX_CHAT_URL = $backendUrl + '/api/chat'
$env:CODEX_WECHAT_TOKEN_PATH = Join-Path $root 'codex-wechat-integration.token'
} else {
  Write-Host 'Using your existing AI backend. No model login or API key is configured by the WeChat bridge.'
}
Start-Process ('http://127.0.0.1:' + (Get-Content 'config.json' -Raw | ConvertFrom-Json).port + '/settings')
& $python (Join-Path $root 'app.py')
if ($LASTEXITCODE -ne 0) { throw 'The assistant exited with an error. See the output above.' }
