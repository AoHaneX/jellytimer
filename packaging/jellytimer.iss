; Inno Setup script for the Windows installer of JellyTimer.
; Built by scripts/build_windows.ps1, which passes AppVersion, OutputBaseName, SourceDir, OutputDir and IconFile.
; Saved as UTF-8 with BOM so that Inno Setup reads the French messages correctly.

#ifndef AppVersion
  #error AppVersion must be defined: run scripts/build_windows.ps1
#endif
#ifndef OutputBaseName
  #error OutputBaseName must be defined: run scripts/build_windows.ps1
#endif

#define AppName "JellyTimer"
#define AppExe "JellyTimer.exe"

[Setup]
; Never change AppId: Windows uses it to recognise updates and the uninstaller.
AppId={{6CBE0493-0B43-4F21-8BD2-0EA1B35FBF4D}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=AoHane
AppPublisherURL=https://github.com/AoHaneX/jellytimer
AppSupportURL=https://github.com/AoHaneX/jellytimer/issues
AppUpdatesURL=https://github.com/AoHaneX/jellytimer/releases
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\JellyTimer
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Installs for the current user without administrator rights; an administrator can choose all users.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
LicenseFile=..\LICENSE
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBaseName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; JellyTimer lives in the notification area: close it before updating or uninstalling.
CloseApplications=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
french.RemoveUserData=Supprimer aussi vos alarmes, programmes, sons importés, préférences et historique JellyTimer ?%n%nChoisissez « Non » pour les conserver en vue d'une réinstallation.
english.RemoveUserData=Also remove your JellyTimer alarms, programs, imported sounds, preferences and history?%n%nChoose "No" to keep them for a later reinstallation.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Remove the runtime of a previous version so that no outdated library is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "BlueShrimp.JellyTimer"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "BlueShrimp.JellyTimer"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
// Same locations as jellytimer.paths.data_dir() and jellytimer.platform.autostart.
const
  DataFolder = '{localappdata}\BlueShrimp\JellyTimer';
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValue = 'JellyTimer';

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Folder: String;
begin
  // The sign-in entry would point to a removed program: always remove it, first.
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, RunKey, RunValue);
  if CurUninstallStep <> usPostUninstall then
    Exit;
  // Personal data is kept unless the user explicitly asks otherwise; silent uninstalls always keep it.
  if UninstallSilent then
    Exit;
  if MsgBox(CustomMessage('RemoveUserData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    Exit;
  Folder := ExpandConstant(DataFolder);
  DelTree(Folder, True, True, True);
  RemoveDir(ExtractFileDir(Folder));
end;
