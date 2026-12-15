$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$interpreters = @((Join-Path $root 'runtime\python\python.exe'), (Join-Path $root '.venv\Scripts\python.exe'))
$scripts = @((Join-Path $root 'app.py'), (Join-Path $root 'local_backend.py'))
$owned = @(Get-CimInstance Win32_Process | Where-Object {
  $candidate = $_
  ($interpreters -contains $candidate.ExecutablePath) -and
  (@($scripts | Where-Object { $candidate.CommandLine -match [regex]::Escape($_) }).Count -gt 0)
})
foreach ($process in $owned) {
  & taskkill.exe /PID $process.ProcessId /T /F
  if ($LASTEXITCODE -ne 0) { Write-Warning ('Process may already have exited: ' + $process.ProcessId) }
}
Write-Host 'Stopped processes owned by this installation. WeChat remains open.'
