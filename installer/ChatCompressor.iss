; Inno Setup 6 script for the Google AI Studio Chat Compressor installer.
;
; Built by build_installer.py:
;     ISCC.exe /DAppVersion=1.0.0 installer\ChatCompressor.iss
;
; The installer:
;   * lets the user choose the installation directory and creates it,
;   * copies the single-file application, the license and the readme there,
;   * adds Desktop and Start Menu shortcuts,
;   * registers itself in "Apps & features" with a working uninstaller.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#define AppName "Google AI Studio Chat Compressor"
#define AppShortName "Chat Compressor"
#define AppExe "ChatCompressor.exe"
#define AppPublisher "Ivan Kholodilo"
#define AppURL "https://github.com/Icold21/google-ai-studio-chat-compressor"

[Setup]
AppId={{8E2C4B0A-7D3F-4A61-9C2B-5F71C0A1E4D3}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} installer
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppShortName}
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=yes
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=GoogleAIStudioChatCompressor-Setup-{#AppVersion}
SetupIconFile=..\chat_compressor\gui\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce

[Files]
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion isreadme

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent
