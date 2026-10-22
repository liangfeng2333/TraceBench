param([string]$Python = "python")

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Push-Location $projectRoot
$testPreviousTemp = $env:TEMP
$testPreviousTmp = $env:TMP
try {
    $testTempPath = Join-Path $projectRoot "build/test-temp"
    New-Item -ItemType Directory -Force -Path $testTempPath | Out-Null
    $env:TEMP = $testTempPath
    $env:TMP = $testTempPath
    $env:QT_QPA_PLATFORM = "offscreen"
    & $Python -m compileall -q autotesting drivers tests
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $Python -m unittest discover -s tests
    exit $LASTEXITCODE
}
finally {
    $env:TEMP = $testPreviousTemp
    $env:TMP = $testPreviousTmp
    Pop-Location
}
