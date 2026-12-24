$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    Write-Output "=== Python Unit Tests ==="
    $env:PYTHONPATH = Join-Path $root "src"
    & (Join-Path $root ".venv\Scripts\python.exe") -m unittest discover -s (Join-Path $root "tests\jarvis_desktop") -p "test_*.py" -v
    if ($LASTEXITCODE -ne 0) { throw "Python tests failed" }

    Write-Output "=== Frontend Vitest ==="
    Push-Location (Join-Path $root "frontend")
    try {
        npm test
        if ($LASTEXITCODE -ne 0) { throw "Vitest failed" }

        Write-Output "=== TypeScript, Vite & Windows Launcher Build ==="
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend or launcher build failed" }
    } finally {
        Pop-Location
    }

    Write-Output "ALL_TESTS_PASSED"
} finally {
    Pop-Location
}
