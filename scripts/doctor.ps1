param([switch]$Offline)
$ErrorActionPreference='Stop'
$python=Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
$flags=@()
if (-not $Offline) {$flags+='--live'}
& $python -I -m holmes_research_mcp doctor @flags
if ($LASTEXITCODE -ne 0) {throw 'Diagnostics incomplete. See status and error_code above.'}
