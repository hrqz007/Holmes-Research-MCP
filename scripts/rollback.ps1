param([Parameter(Mandatory=$true)][ValidateSet('minimax','bunny','kimi','antigravity','codex','all')][string]$Client,[switch]$Apply)
$ErrorActionPreference='Stop'
$python=Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'
$flags=@()
if ($Apply) {$flags+='--apply'}
& $python -I -m holmes_research_mcp client rollback $Client @flags
if ($LASTEXITCODE -ne 0) {throw 'Cannot roll back a changed or untracked configuration.'}
