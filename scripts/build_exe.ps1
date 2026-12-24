$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$staticDir = Join-Path $root "src\ultron\server\static"

$required = @(
    (Join-Path $staticDir "index.html"),
    (Join-Path $staticDir "mediapipe\hand_landmarker.task"),
    (Join-Path $staticDir "mediapipe\selfie_segmenter_landscape.tflite")
)
foreach ($req in $required) {
    if (-not (Test-Path $req)) {
        throw "[build_exe] Missing required build artifact: $req"
    }
}

$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path $csc)) {
    throw "[build_exe] C# compiler not found: $csc"
}

$srcCs = Join-Path $root "scripts\launcher\JarvisDesktop.cs"
$ico = Join-Path $root "frontend\src-tauri\icons\icon.ico"
$outExe = Join-Path $root "JarvisDesktop.exe"

& $csc /nologo /target:winexe /optimize+ "/win32icon:$ico" /reference:System.Windows.Forms.dll "/out:$outExe" "$srcCs"
if ($LASTEXITCODE -ne 0) {
    throw "[build_exe] csc.exe failed with exit code $LASTEXITCODE"
}

$lnkPath = Join-Path $env:USERPROFILE "Desktop\Jarvis Desktop.lnk"
if (Test-Path $lnkPath) {
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut($lnkPath)
    $lnk.TargetPath = $outExe
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = "$outExe,0"
    $lnk.Save()
}

$info = Get-Item $outExe
Write-Output "[build_exe] Updated JarvisDesktop.exe ($($info.Length) bytes, $($info.LastWriteTime))"
