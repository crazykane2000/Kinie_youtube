#define AppName "Catpops Media Studio Pro"
#define AppExe "CatpopsMediaStudio.exe"

[Setup]
AppId=Catpops.Media.Studio.Pro
AppName={#AppName}
AppVersion=0.1.0
AppPublisher=Catpops
DefaultDirName={localappdata}\Programs\Catpops Media Studio Pro
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DefaultGroupName={#AppName}
OutputDir=..\dist
OutputBaseFilename=CatpopsMediaStudio_Setup
SetupIconFile=..\assets\kinie-yt.ico
UninstallDisplayIcon={app}\{#AppExe}
WizardStyle=modern
InfoBeforeFile=..\README.md
Compression=lzma2

[Files]
Source: "..\dist\CatpopsMediaStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open Catpops Media Studio Pro"; Flags: nowait postinstall skipifsilent
