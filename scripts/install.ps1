[CmdletBinding()]
param([switch]$CoreOnly,[switch]$WithTests)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$venv = Join-Path $root '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$oldEnv = $env:UV_PROJECT_ENVIRONMENT
$oldEncoding = [Console]::OutputEncoding
Push-Location -LiteralPath $root
try {
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    if (-not (Get-Command uv.exe -ErrorAction SilentlyContinue)) {throw 'Install Astral uv for Windows first: https://docs.astral.sh/uv/'}
    if (Test-Path -LiteralPath $venv) {
        if (((Get-Item -LiteralPath $venv -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            -not (Test-Path -LiteralPath "$venv\Lib\site-packages\holmes_research_mcp-1.0.0.dist-info") -and
            -not (Test-Path -LiteralPath "$venv\Lib\site-packages\holmes_research_mcp-1.1.0.dist-info") -and
            -not (Test-Path -LiteralPath "$venv\.hrm-managed")) {throw 'Unknown .venv. Use a clean HRM directory.'}
    }
    $env:UV_PROJECT_ENVIRONMENT = $venv
    $params = @('sync','--frozen','--managed-python','--python','3.12','--link-mode','copy')
    if (-not $WithTests) {$params += '--no-dev'}
    & uv.exe @params
    if ($LASTEXITCODE -ne 0) {throw 'Dependency installation failed.'}
    [IO.File]::WriteAllText((Join-Path $venv '.hrm-managed'),$root)
    & $python -I -c 'import tkinter,win32crypt,mcp,holmes_research_mcp'
    if ($LASTEXITCODE -ne 0) {throw 'Runtime self-test failed.'}
    & $python -I -m holmes_research_mcp init
    if ($LASTEXITCODE -ne 0) {throw 'Local database initialization failed.'}
    if (-not $CoreOnly) {
        & $python -I -m holmes_research_mcp client install all --apply
        if ($LASTEXITCODE -ne 0) {throw 'Client installation stopped. Inspect project configuration.'}
    }
    Write-Output "HRM installed at $root"
} finally {
    Pop-Location
    $env:UV_PROJECT_ENVIRONMENT = $oldEnv
    [Console]::OutputEncoding = $oldEncoding
}
