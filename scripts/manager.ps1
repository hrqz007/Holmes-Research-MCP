$ErrorActionPreference='Stop'
$python=Join-Path $PSScriptRoot '..\.venv\Scripts\pythonw.exe'
Start-Process -FilePath $python -ArgumentList @('-I','-m','holmes_research_mcp','gui') -WorkingDirectory (Resolve-Path -LiteralPath "$PSScriptRoot\..").Path -WindowStyle Normal
