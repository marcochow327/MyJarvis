[Setup]
AppName=MyJarvis
AppVersion=1.0.1
DefaultDirName={localappdata}\Programs\MyJarvis
DefaultGroupName=MyJarvis
OutputBaseFilename=MyJarvis-Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=..\..\frontend\src-tauri\icons\icon.ico

[Files]
Source: "..\..\MyJarvis.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\src\*"; DestDir: "{app}\src"; Flags: recursesubdirs ignoreversion
Source: "..\..\configs\*"; DestDir: "{app}\configs"; Flags: recursesubdirs ignoreversion
Source: "..\..\scripts\launcher\MyJarvisTray.exe"; DestDir: "{app}\scripts\launcher"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\MyJarvis"; Filename: "{app}\MyJarvis.exe"; IconFilename: "{app}\MyJarvis.exe"
Name: "{group}\MyJarvis"; Filename: "{app}\MyJarvis.exe"

[Run]
Filename: "{app}\MyJarvis.exe"; Description: "立即啟動 MyJarvis"; Flags: nowait postinstall skipifsilent
