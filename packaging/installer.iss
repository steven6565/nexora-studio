; Nexora Studio 1.0 — Inno Setup 6 script
; Build with: iscc packaging\installer.iss  (run build.bat first)

#define AppName "Nexora Studio"
#define AppVersion "1.2.0"
#define AppPublisher "Nexora"
#define AppExe "NexoraStudio.exe"

[Setup]
AppId={{7C1E6B2A-9E44-4F8B-9B1D-2E7A5C3D1F80}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\Nexora Studio
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=NexoraStudio-Setup
SetupIconFile=..\assets\nexora.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "downloadbrowser"; Description: "Download Chromium now (required for QA Runs, about 150 MB)"; GroupDescription: "Browser:"; Flags: unchecked

[Files]
Source: "..\dist\NexoraStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--install-browser"; Description: "Download Chromium for QA Runs"; Flags: postinstall runascurrentuser waituntilterminated; Tasks: downloadbrowser
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
