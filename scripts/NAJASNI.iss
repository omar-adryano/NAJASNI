; NAJASNI (نجسني) Inno Setup installer
; Build after scripts\package_release.ps1 has staged dist\release\NAJASNI:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" scripts\NAJASNI.iss

#define MyAppName "نجسني"
#define MyAppId "NAJASNI"
#define MyAppVersion "1.2.0"
#define MyAppPublisher "NAJASNI"
#define MyAppExeName "NAJASNI.exe"
#define MyAppURL "https://example.invalid/najasni"

[Setup]
AppId={{A7E4B8D1-2D7A-4E9F-9A31-000000000001}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppId}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Do not create or enable startup automatically. Startup is an in-app opt-in.
PrivilegesRequired=lowest
OutputDir=..\dist\release
OutputBaseFilename=NAJASNI-Setup
SetupIconFile=..\assets\icons\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Install the full PyInstaller onedir bundle (includes NAJASNI.exe + _internal).
Source: "..\dist\release\NAJASNI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; Optional launch only after install; never enables startup.
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Remove installed binaries only. Never delete %APPDATA%\NAJASNI (user data).

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

procedure DeleteStartupValue(const RootKey: Integer; const ValueName: string);
begin
  if RegValueExists(RootKey, RunKey, ValueName) then
    RegDeleteValue(RootKey, RunKey, ValueName);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    { Remove the new value and the legacy MORV NUDGE value. Never enable startup. }
    DeleteStartupValue(HKCU, 'NAJASNI');
    DeleteStartupValue(HKCU, 'MORV NUDGE');
  end;
end;
