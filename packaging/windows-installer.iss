; Inno Setup script - builds CueScribe-Setup.exe from dist\CueScribe
#define AppVersion GetEnv("CUESCRIBE_VERSION")
#if AppVersion == ""
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6C1C2E5B-8D7A-4E5E-9C1B-3F7A2D9E0C41}
AppName=CueScribe
AppVersion={#AppVersion}
AppPublisher=CueScribe
DefaultDirName={autopf}\CueScribe
DefaultGroupName=CueScribe
OutputDir=..\dist
OutputBaseFilename=CueScribe-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\CueScribe.exe
Compression=lzma2/max
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
PrivilegesRequiredOverridesAllowed=dialog

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\CueScribe\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\CueScribe"; Filename: "{app}\CueScribe.exe"
Name: "{group}\Uninstall CueScribe"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CueScribe"; Filename: "{app}\CueScribe.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CueScribe.exe"; Description: "Launch CueScribe"; Flags: nowait postinstall skipifsilent
