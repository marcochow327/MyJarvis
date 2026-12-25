param(
    [string[]]$Effects = @(
        "fire/torch",
        "holy/blessing",
        "lightning/chain-lightning",
        "melee/double-slash",
        "water/splash",
        "arcane/mana-burst"
    ),
    [string]$OutDir = "dist\pixelfx_pilot"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Push-Location $root
try {
    if (-not (Test-Path "dist\pixelfx_repo\tools\render.mjs")) {
        if (Test-Path "dist\pixelfx_repo") { Remove-Item -Recurse -Force "dist\pixelfx_repo" }
        git clone --depth 1 https://github.com/patch-gg/pixelfx.git dist\pixelfx_repo
        if ($LASTEXITCODE -ne 0) { throw "git clone pixelfx failed" }
    }

    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
    & node dist\pixelfx_repo\tools\render.mjs @Effects --sheet --no-actor --out $OutDir
    if ($LASTEXITCODE -ne 0) { throw "pixelfx render failed" }

    Copy-Item -Force dist\pixelfx_repo\LICENSE (Join-Path $OutDir "LICENSE")
    if (Test-Path dist\pixelfx_repo\NOTICE.md) {
        Copy-Item -Force dist\pixelfx_repo\NOTICE.md (Join-Path $OutDir "NOTICE.md")
    }
    Write-Output "[pixelfx] Exported $($Effects.Count) effects to $OutDir"
} finally {
    Pop-Location
}
