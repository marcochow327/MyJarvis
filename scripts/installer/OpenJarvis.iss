[Setup]
AppName=Jarvis 全息指揮艙 (OpenJarvis)
AppVersion=1.0.1
DefaultDirName={localappdata}\Programs\OpenJarvis
DefaultGroupName=OpenJarvis
OutputBaseFilename=OpenJarvis-Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=..\..\frontend\src-tauri\icons\icon.ico

[Files]
Source: "..\..\JarvisDesktop.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\src\*"; DestDir: "{app}\src"; Flags: recursesubdirs ignoreversion
Source: "..\..\configs\*"; DestDir: "{app}\configs"; Flags: recursesubdirs ignoreversion
Source: "..\..\scripts\launcher\JarvisTray.exe"; DestDir: "{app}\scripts\launcher"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\Jarvis Desktop"; Filename: "{app}\JarvisDesktop.exe"; IconFilename: "{app}\JarvisDesktop.exe"
Name: "{group}\Jarvis Desktop"; Filename: "{app}\JarvisDesktop.exe"

[Run]
Filename: "{app}\JarvisDesktop.exe"; Description: "立即啟動 Jarvis 全息指揮艙"; Flags: nowait postinstall skipifsilent
