param([int]$Port = 4173)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot 'tmp\retrieval-env\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'No existe tmp/retrieval-env. Consulta docs/local-app.md para instalar las dependencias.'
}
& $pythonPath -m integration.server --port $Port
exit $LASTEXITCODE
