[CmdletBinding()]
param([switch]$KeepRuntime)
$ErrorActionPreference='Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$venv = Join-Path $root '.venv'
if (-not (Test-Path -LiteralPath $venv)) { Write-Output 'Runtime already absent.'; return }
$actual = (Resolve-Path -LiteralPath $venv).Path
$marker = Join-Path $venv '.hrm-managed'
if ($actual -ne $venv -or (Split-Path -Parent $actual) -ne $root -or
    ((Get-Item -Force -LiteralPath $actual).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    -not (Test-Path -LiteralPath $marker) -or [IO.File]::ReadAllText($marker) -ne $root) {throw 'Unverified runtime path.'}
if (-not $KeepRuntime) {
    & (Join-Path $venv 'Scripts\python.exe') -I -m holmes_research_mcp check-detached
    if ($LASTEXITCODE -ne 0) {throw 'Check global clients and grants. Runtime preserved.'}
}
& (Join-Path $venv 'Scripts\python.exe') -I -m holmes_research_mcp client uninstall all --apply
if ($LASTEXITCODE -ne 0) {throw 'Configuration conflict. Runtime preserved.'}
if (-not $KeepRuntime) {
    if (Get-ChildItem -Force -LiteralPath $actual -Recurse -Attributes ReparsePoint | Select-Object -First 1) {throw 'Unexpected reparse point in .venv.'}
    Remove-Item -LiteralPath $actual -Recurse -Force
}
Write-Output 'Removed default project entries. Source, private data, backups, custom projects and remote tasks retained.'
