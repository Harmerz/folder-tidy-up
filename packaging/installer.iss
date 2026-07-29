; Inno Setup script for Local AI File Organizer. PRD 31.
;
; Build the app first, then compile this:
;   .venv\Scripts\python.exe -m PyInstaller packaging\organizer.spec --noconfirm
;   iscc packaging\installer.iss
; Output: packaging\Output\LocalAIFileOrganizer-Setup.exe
;
; Per-user install (no admin prompt). The app only ever writes to the folder the user
; picks plus %LOCALAPPDATA%\LocalAIFileOrganizer, so it needs no elevated rights.

#define AppName "Local AI File Organizer"
#define AppVersion "0.1.0"
#define AppPublisher "Haikal Hilmi"
#define AppExe "LocalAIFileOrganizer.exe"

[Setup]
AppId={{7C3F1E2A-9B44-4E51-A0D6-2F5C8A17D934}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\LocalAIFileOrganizer
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=LocalAIFileOrganizer-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExe}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\LocalAIFileOrganizer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; .env.example ships as a template; the real .env is created on first run next to it
Source: "..\.env.example"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "gui"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "gui"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "gui"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; leave the user's history DB and settings alone - they may reinstall
Type: files; Name: "{app}\.env"
