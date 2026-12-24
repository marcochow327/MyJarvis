$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    Write-Output "=== Python Unit Tests ==="
    $env:PYTHONPATH = Join-Path $root "src"
    & (Join-Path $root ".venv\Scripts\python.exe") -m unittest discover -s (Join-Path $root "tests\jarvis_desktop") -p "test_*.py" -v
    if ($LASTEXITCODE -ne 0) { throw "Python tests failed" }

    Write-Output "=== Wake Word Tests ==="
    $env:PYTHONPATH = (Join-Path $root "src") + ";" + (Join-Path $root "tests")
    & (Join-Path $root ".venv\Scripts\python.exe") -c "import test_wake_word as tw; tw.test_match_jarvis_command(); tw.test_match_cantonese_wake_alias(); tw.test_match_alternate_cantonese_wake_alias(); tw.test_match_new_cantonese_wake_aliases(); tw.test_open_mic_is_not_a_wake_alias(); print('test_wake_word: 5 passed')"
    if ($LASTEXITCODE -ne 0) { throw "Wake word tests failed" }

    Write-Output "=== Frontend TypeScript, Vitest & Windows Launcher Build ==="
    Push-Location (Join-Path $root "frontend")
    try {
        npx tsc -b --noEmit
        if ($LASTEXITCODE -ne 0) { throw "TypeScript check failed" }

        npm test
        if ($LASTEXITCODE -ne 0) { throw "Vitest failed" }

        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend or launcher build failed" }
    } finally {
        Pop-Location
    }

    Write-Output "ALL_TESTS_PASSED"
} finally {
    Pop-Location
}
