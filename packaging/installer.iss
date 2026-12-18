; Inno Setup script - build with:  iscc packaging\installer.iss   (after PyInstaller has created dist\ZAIDEX)
#define AppName "ZAIDEX"
#define AppVersion "2.2.0"
#define AppPublisher "ZAID"

[Setup]
AppId={{6C1D0E55-4C0B-4F43-9B6A-5A7F3E2B9D10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://t.me/zaiod
AppSupportURL=https://t.me/zaiod
AppCopyright=Copyright (c) 2026 ZAID
VersionInfoVersion=2.2.0.0
VersionInfoDescription=ZAIDEX - ONE TOOL. EVERY FORMAT.
SetupIconFile=..\assets\zaidex.ico
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=ZAIDEX-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\ZAIDEX.exe

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "shellmenu"; Description: "Add 'Convert with ZAIDEX' to the right-click menu"; Flags: checkedonce

[Files]
Source: "..\dist\ZAIDEX\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\ZAIDEX.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\ZAIDEX.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\zaidex-cli.exe"; Parameters: "shell register"; Flags: runhidden; Tasks: shellmenu
Filename: "{app}\ZAIDEX.exe"; Description: "Start ZAIDEX"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\zaidex-cli.exe"; Parameters: "shell unregister"; Flags: runhidden; RunOnceId: "UnregisterShell"
