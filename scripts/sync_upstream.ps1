param(
    [string]$Remote = "openultron",
    [string]$Branch = "main"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $dirty = git status --porcelain
    if ($dirty) {
        throw "Working tree is not clean. Commit or stash your changes before syncing upstream."
    }

    git config merge.ours.driver true
    Write-Output "Fetching $Remote/$Branch..."
    git fetch $Remote $Branch
    if ($LASTEXITCODE -ne 0) { throw "git fetch failed" }

    Write-Output "Merging $Remote/$Branch (--no-commit --no-ff)..."
    git merge --no-commit --no-ff "$Remote/$Branch"
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Merge has conflicts. Resolve them, then run tests before committing."
        exit 1
    }

    Write-Output "Running verification suite..."
    $env:PYTHONPATH = Join-Path $root "src"
    & (Join-Path $root ".venv\Scripts\python.exe") -m unittest discover -s (Join-Path $root "tests\jarvis_desktop") -p "test_*.py" -v
    if ($LASTEXITCODE -ne 0) { throw "Python tests failed" }

    Push-Location (Join-Path $root "frontend")
    try {
        npm test
        if ($LASTEXITCODE -ne 0) { throw "Vitest failed" }
        npx tsc -b --noEmit
        if ($LASTEXITCODE -ne 0) { throw "TypeScript check failed" }
    } finally {
        Pop-Location
    }

    Write-Output "Upstream merge staged cleanly and all checks passed. Run 'git commit' to finish."
} finally {
    Pop-Location
}
