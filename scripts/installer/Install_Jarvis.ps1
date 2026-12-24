$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root
if (Get-Command uv -ErrorAction SilentlyContinue) {
    uv sync --extra desktop --extra voice --extra ultron-desktop
}
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$env:USERPROFILE\Desktop\Jarvis Desktop.lnk")
$lnk.TargetPath = Join-Path $root "JarvisDesktop.exe"
$lnk.WorkingDirectory = $root
$lnk.IconLocation = (Join-Path $root "JarvisDesktop.exe") + ",0"
$lnk.Save()
Write-Output "[Install_Jarvis] Desktop shortcut created."
