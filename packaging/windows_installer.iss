; Inno Setup Installer Script for Typen (Windows 10 & Windows 11)
; Build: ISCC.exe /DMyAppVersion=1.3.0 /DMyChannel=stable packaging\windows_installer.iss
; MyChannel "stable" (the Windows build) yields plain 1.3.0; anything else is a
; pre-release suffix (beta.1 -> 1.3.0-beta.1).
#ifndef MyAppVersion
  #define MyAppVersion "3.0.3"
#endif
#ifndef MyChannel
  #define MyChannel "stable"
#endif
#define MyAppName "Typen"
#define MyAppPublisher "Omnii"
#define MyAppExeName "typen.exe"
#if MyChannel == "stable"
  #define MyFullVersion MyAppVersion
#else
  #define MyFullVersion MyAppVersion + "-" + MyChannel
#endif

[Setup]
AppId={{8D4F62C1-4B9E-497A-9F3E-71B8C2094E1A}
; The Windows build is the stable one (macOS and Linux are still in beta), so the
; product name carries no channel tag. Upgrades key on AppId, not AppName.
AppName={#MyAppName}
AppVersion={#MyFullVersion}
AppVerName={#MyAppName} {#MyFullVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion={#MyAppVersion}.1
VersionInfoProductTextVersion={#MyFullVersion}
DefaultDirName={autopf}\{#MyAppName}
UsePreviousAppDir=yes
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist\installer
OutputBaseFilename=Typen-{#MyFullVersion}-win64-setup
SetupIconFile=typen.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
; Stop the tray daemon ourselves in PrepareToInstall so Restart Manager does not
; prompt "files in use / force close" on upgrades. Post-install [Run] relaunches.
CloseApplications=no
RestartApplications=no
; Optional Authenticode signing of Setup.exe and the uninstaller from inside Inno.
; build_windows_beta.ps1 signs Setup.exe itself after compilation, so this is only
; used when compiling manually with a configured Inno "SignTool" (Tools -> Configure Sign Tools)
; and passing /DSignTool=<name>.
#ifdef SignTool
SignTool={#SignTool} sign /fd SHA256 /td SHA256 /tr http://timestamp.digicert.com /d $q{#MyAppName}$q $f
SignedUninstaller=yes
#endif

[Tasks]
Name: "startup"; Description: "Start {#MyAppName} automatically when Windows starts"; GroupDescription: "Startup Options:"
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\Typen\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; One entry, "Typen": starts the background service when it is not running, and
; opens the Typen window when it already is (see launcher._run_daemon).
[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "System-wide autocorrect. Opens Typen when it is already running."
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "TypenDesktop"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: startup
; Pre-rename builds registered the autostart value as "AutoCorrectDesktop"; remove it so Typen never starts twice.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "AutoCorrectDesktop"; Flags: deletevalue

[Run]
; Interactive installs: optional post-install launch (skipped when /SILENT).
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName} in the background (tray icon)"; Flags: nowait postinstall skipifsilent; Check: NotUpdatedByApp
; In-app Update & restart passes /UPDATEDBYAPP=1 with /VERYSILENT — always relaunch.
Filename: "{app}\{#MyAppExeName}"; Flags: nowait postinstall skipifdoesntexist; Check: IsUpdatedByApp

[UninstallRun]
Filename: "taskkill"; Parameters: "/F /IM {#MyAppExeName}"; Flags: runhidden; RunOnceId: "KillTypen"

[Code]
var
  GUpdatedByApp: Boolean;

function IsUpdatedByApp: Boolean;
begin
  Result := GUpdatedByApp;
end;

function NotUpdatedByApp: Boolean;
begin
  Result := not GUpdatedByApp;
end;

function InitializeSetup(): Boolean;
begin
  { /UPDATEDBYAPP=1 from the desktop app's silent updater. }
  GUpdatedByApp := ExpandConstant('{param:UPDATEDBYAPP|0}') = '1';
  Result := True;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
var
  Uninstall: String;
begin
  { Older Inno builds reject DisableWelcomePage=auto. Skip the welcome page on upgrade. }
  Result := (PageID = wpWelcome) and RegQueryStringValue(
    HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{{8D4F62C1-4B9E-497A-9F3E-71B8C2094E1A}_is1',
    'UninstallString',
    Uninstall
  );
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExePath: String;
  LegacyExePath: String;
  ResultCode: Integer;
begin
  Result := '';
  ExePath := ExpandConstant('{app}\{#MyAppExeName}');
  { Pre-rename builds shipped AutoCorrectDesktop.exe: keep recognising it so upgrades stop the old daemon. }
  LegacyExePath := ExpandConstant('{app}\AutoCorrectDesktop.exe');
  if FileExists(ExePath) then
    Exec(ExePath, '--stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode)
  else if FileExists(LegacyExePath) then
    Exec(LegacyExePath, '--stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);

  Sleep(1000);
  Exec(
    ExpandConstant('{sys}\taskkill.exe'),
    '/F /IM {#MyAppExeName}',
    '',
    SW_HIDE,
    ewWaitUntilTerminated,
    ResultCode
  );
  Exec(
    ExpandConstant('{sys}\taskkill.exe'),
    '/F /IM AutoCorrectDesktop.exe',
    '',
    SW_HIDE,
    ewWaitUntilTerminated,
    ResultCode
  );
  Sleep(500);
end;

{ ------------------------------------------------------------------------------------------
  Uninstall: warn that Typen Wrapped is lost if data is erased, then let the user keep their
  data and preferences (restored on reinstall, like an IDE's user-data folder) or erase them.
  Silent uninstalls and in-app updates never prompt and always keep data.
  Honest limit: deleting typen.exe or the data folder by hand skips this; no app can stop that.
  ------------------------------------------------------------------------------------------ }
var
  GEraseUserData: Boolean;

function InitializeUninstall(): Boolean;
var
  Choice: Integer;
  Labels: TArrayOfString;
begin
  Result := True;
  GEraseUserData := False;
  if UninstallSilent then
    Exit;

  { Step 1: the warning. }
  SetArrayLength(Labels, 2);
  Labels[0] := 'Continue';
  Labels[1] := 'Cancel uninstall';
  if TaskDialogMsgBox(
    'Uninstall Typen?',
    'Your Typen Wrapped history, including this year''s sealed Wrapped, will be lost forever if you also erase your data.' + #13#10#13#10 +
    'On the next screen you can keep your data and preferences instead, so they come back if you reinstall Typen.' + #13#10#13#10 +
    'Note: deleting typen.exe or the data folder by hand skips this prompt. No app can stop that.',
    mbConfirmation, MB_YESNO, Labels, 0) <> IDYES then
  begin
    Result := False;
    Exit;
  end;

  { Step 2: keep (default) or erase. Erase needs an explicit second confirmation. }
  while True do
  begin
    SetArrayLength(Labels, 3);
    Labels[0] := 'Keep my Typen data and preferences (recommended)';
    Labels[1] := 'Erase everything permanently';
    Labels[2] := 'Cancel uninstall';
    Choice := TaskDialogMsgBox(
      'What should happen to your data?',
      'Keep: only the program is removed. Your dictionary, snippets, settings and Typen Wrapped stay in your user folder and are restored if you reinstall.' + #13#10#13#10 +
      'Erase: removes all of it, including your Typen Wrapped history and any saved API keys. This cannot be undone.',
      mbConfirmation, MB_YESNOCANCEL, Labels, 0);
    if Choice = IDYES then
      Exit;
    if Choice <> IDNO then
    begin
      Result := False;
      Exit;
    end;
    SetArrayLength(Labels, 2);
    Labels[0] := 'Erase permanently';
    Labels[1] := 'Go back';
    if TaskDialogMsgBox(
      'Erase everything permanently?',
      'Your Typen Wrapped history (every year, including the sealed current one) will be lost forever. There is no way to recover it.',
      mbError, MB_YESNO, Labels, 0) = IDYES then
    begin
      GEraseUserData := True;
      Exit;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ExePath: String;
  ResultCode: Integer;
begin
  if CurUninstallStep <> usUninstall then
    Exit;
  ExePath := ExpandConstant('{app}\{#MyAppExeName}');
  if not FileExists(ExePath) then
    Exit;
  { Stop the daemon first so no file in the data folder is held open. }
  Exec(ExePath, '--stop', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(800);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExeName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(300);
  if GEraseUserData then
    Exec(ExePath, '--erase-user-data --confirm', '', SW_HIDE, ewWaitUntilTerminated, ResultCode)
  else
    Exec(ExePath, '--keep-user-data', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
