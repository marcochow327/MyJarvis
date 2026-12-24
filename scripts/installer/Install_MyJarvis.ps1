$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root
if (Get-Command uv -ErrorAction SilentlyContinue) {
    uv sync --extra desktop --extra voice --extra ultron-desktop
}
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$env:USERPROFILE\Desktop\MyJarvis.lnk")
$lnk.TargetPath = Join-Path $root "MyJarvis.exe"
$lnk.WorkingDirectory = $root
$lnk.IconLocation = (Join-Path $root "MyJarvis.exe") + ",0"
$lnk.Save()
Write-Output "[Install_MyJarvis] Desktop shortcut created."
