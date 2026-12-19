; The Curator for Windows: one Setup.exe, built by .github/workflows/windows.yml.
; It installs for this Windows user only (no admin prompt) into Music\Curator, the folder the
; curator has always lived in, so it updates itself from GitHub the same way afterwards.
; Your music, signals, notes and settings are never part of the installer: installing over an
; older copy keeps them, and uninstalling leaves them where they are.

#ifndef AppVersion
  #define AppVersion "0"
#endif
#ifndef Stage
  #define Stage "..\build\stage"
#endif

[Setup]
AppId={{6B0C4F7E-3D2A-4C55-9E8B-C0A7E5D1F2A9}
AppName=The Curator
AppVersion={#AppVersion}
AppVerName=The Curator {#AppVersion}
AppPublisher=holodeck-overflow
AppPublisherURL=https://github.com/holodeck-overflow/the-curator
DefaultDirName={%USERPROFILE}\Music\Curator
UsePreviousAppDir=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\build
OutputBaseFilename=TheCurator-Setup
SetupIconFile=curator.ico
UninstallDisplayIcon={app}\app\The Curator\The Curator.exe
UninstallDisplayName=The Curator
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Put The Curator on the desktop"; GroupDescription: "Shortcuts:"

[InstallDelete]
; shortcuts made by the old "Build Curator app.bat"
Type: files; Name: "{userprograms}\Curator.lnk"
Type: files; Name: "{userdesktop}\Curator.lnk"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\The Curator"; Filename: "{app}\app\The Curator\The Curator.exe"; WorkingDir: "{app}\app\The Curator"; Comment: "Music taste curator"
Name: "{userdesktop}\The Curator"; Filename: "{app}\app\The Curator\The Curator.exe"; WorkingDir: "{app}\app\The Curator"; Comment: "Music taste curator"; Tasks: desktopicon

[Run]
Filename: "{app}\app\The Curator\The Curator.exe"; Description: "Open The Curator now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/c taskkill /f /im ""The Curator.exe"" & exit 0"; Flags: runhidden; RunOnceId: "StopApp"

[Messages]
FinishedLabel=The Curator is installed. It's in your Start menu, and it keeps itself up to date.%n%nYour music, signals and settings stay in this folder if you ever uninstall it.
