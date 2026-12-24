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

$ico = Join-Path $root "frontend\src-tauri\icons\icon.ico"

# Stop running tray/launcher processes so csc.exe can overwrite the .exe files
Get-Process -Name "JarvisTray","JarvisDesktop" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 300

# 1. JarvisDesktop.exe
$srcCs = Join-Path $root "scripts\launcher\JarvisDesktop.cs"
$outExe = Join-Path $root "JarvisDesktop.exe"
& $csc /nologo /target:winexe /optimize+ "/win32icon:$ico" /reference:System.Windows.Forms.dll "/out:$outExe" "$srcCs"
if ($LASTEXITCODE -ne 0) {
    throw "[build_exe] csc.exe failed for JarvisDesktop.exe ($LASTEXITCODE)"
}

# 2. JarvisTray.exe
$trayCs = Join-Path $root "scripts\launcher\JarvisTray.cs"
$trayExe = Join-Path $root "scripts\launcher\JarvisTray.exe"
if (Test-Path $trayCs) {
    & $csc /nologo /target:winexe /optimize+ "/win32icon:$ico" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Net.Http.dll "/out:$trayExe" "$trayCs"
    if ($LASTEXITCODE -ne 0) {
        throw "[build_exe] csc.exe failed for JarvisTray.exe ($LASTEXITCODE)"
    }
    try {
        $ping = Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/jarvis/ping" -UseBasicParsing -TimeoutSec 1
        if ($ping.StatusCode -eq 200) {
            Start-Process -FilePath $trayExe -WorkingDirectory $root
        }
    } catch { }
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
