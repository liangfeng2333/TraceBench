param([string]$Python = "python")

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $projectRoot
try {
    $env:QT_QPA_PLATFORM = "offscreen"
    & $Python -m compileall -q autotesting drivers tests
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $Python -m unittest discover -s tests
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
