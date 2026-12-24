$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
$distDir = Join-Path $root "dist"
New-Item -ItemType Directory -Force -Path $distDir | Out-Null

if (Test-Path $iscc) {
    & $iscc (Join-Path $PSScriptRoot "MyJarvis.iss")
    Write-Output "[installer] Built Inno Setup installer in $distDir"
} else {
    $zipPath = Join-Path $distDir "MyJarvis-Portable.zip"
    if (Test-Path $zipPath) { Remove-Item -Force $zipPath }
    $items = @(
        (Join-Path $root "MyJarvis.exe"),
        (Join-Path $root "README.md"),
        (Join-Path $root "pyproject.toml"),
        (Join-Path $root "configs"),
        (Join-Path $root "jarvis-chrome-bridge"),
        (Join-Path $root "scripts\launcher\MyJarvisTray.exe"),
        (Join-Path $root "scripts\installer\Install_MyJarvis.ps1")
    ) | Where-Object { Test-Path $_ }
    Compress-Archive -Path $items -DestinationPath $zipPath -CompressionLevel Optimal
    $info = Get-Item $zipPath
    Write-Output "[installer] Built portable package: $zipPath ($($info.Length) bytes)"
}
