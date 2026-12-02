; Inno Setup script for the Windows installer. Built by .github/workflows/desktop.yml:
;   iscc /DAppVersion=0.3.0 packaging\kestrel.iss
; Installs for the current user only, so it needs no administrator rights.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{7C43AD8F-D038-4C61-9959-EF9E7DCEA0AA}
AppName=Kestrel
AppVersion={#AppVersion}
AppPublisher=Kestrel
AppPublisherURL=https://github.com/monkee123-dash/kestrel
DefaultDirName={localappdata}\Programs\Kestrel
DefaultGroupName=Kestrel
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Kestrel-{#AppVersion}-windows-setup
SetupIconFile=kestrel.ico
UninstallDisplayIcon={app}\Kestrel.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\Kestrel\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Kestrel"; Filename: "{app}\Kestrel.exe"
Name: "{autodesktop}\Kestrel"; Filename: "{app}\Kestrel.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Kestrel.exe"; Description: "Open Kestrel now"; Flags: nowait postinstall skipifsilent
