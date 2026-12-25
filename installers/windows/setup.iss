; Builds AuditTracker-Setup.exe with Inno Setup 6. The GitHub workflow "Setup file" runs this.
#define Root "..\.."
[Setup]
AppId={{7B1E0A52-6C0B-4C57-9E0C-3D7B0B6C2A11}
AppName=Audit Tracker
AppVersion={#AppVersion}
AppPublisher=Office Audit Tracker
DefaultDirName={commonpf64}\AuditTracker Setup
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=admin
OutputDir={#Root}\dist
OutputBaseFilename=AuditTracker-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Audit Tracker

[Messages]
WelcomeLabel2=This sets up the Audit Tracker on this PC. Everything it needs is included.%n%nOther computers in the office then open it in their browser.
ReadyLabel2b=Click Install to continue. Your existing tracker data, if any, is backed up and kept.
FinishedHeadingLabel=The Audit Tracker is ready

[Files]
Source: "{#Root}\app\*"; DestDir: "{tmp}\src\app"; Excludes: "__pycache__"; Flags: recursesubdirs deleteafterinstall
Source: "{#Root}\manage.py"; DestDir: "{tmp}\src"; Flags: deleteafterinstall
Source: "{#Root}\requirements.txt"; DestDir: "{tmp}\src"; Flags: deleteafterinstall
Source: "{#Root}\installers\windows\*"; DestDir: "{tmp}\src\installers\windows"; Flags: recursesubdirs deleteafterinstall
Source: "{#Root}\installers\windows\uninstall.ps1"; DestDir: "{app}"

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\uninstall.ps1"""; Flags: runhidden; RunOnceId: "RemoveTracker"

[Code]
var
  Failed: Boolean;
  Summary: String;

function ReadText(Name: String): String;
var
  Lines: TArrayOfString;
  I: Integer;
begin
  Result := '';
  if LoadStringsFromFile(Name, Lines) then
    for I := 0 to GetArrayLength(Lines) - 1 do
      Result := Result + Lines[I] + #13#10;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
  Log, Args: String;
begin
  if CurStep <> ssPostInstall then
    exit;
  WizardForm.StatusLabel.Caption := 'Setting up the tracker. This takes about a minute...';
  Log := ExpandConstant('{commonappdata}\AuditTracker-install.log');
  Args := '-NoProfile -ExecutionPolicy Bypass -Command "& { & ''' + ExpandConstant('{tmp}\src\installers\windows\install.ps1') +
    ''' -Unattended *>&1 | Out-File -Encoding utf8 ''' + Log + '''; exit $LASTEXITCODE }"';
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Args, '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Code := 1;
  Failed := Code <> 0;
  if Failed then
    SuppressibleMsgBox('The setup did not finish.' + #13#10#13#10 + ReadText(Log), mbCriticalError, MB_OK, IDOK)
  else
    Summary := ReadText(ExpandConstant('{commonappdata}\AuditTracker\FIRST-LOGIN.txt'));
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID <> wpFinished then
    exit;
  if Failed then begin
    WizardForm.FinishedHeadingLabel.Caption := 'The setup did not finish';
    WizardForm.FinishedLabel.Caption := 'Nothing of your data was changed. Details: ' + ExpandConstant('{commonappdata}\AuditTracker-install.log');
  end else begin
    WizardForm.FinishedLabel.AutoSize := True;
    WizardForm.FinishedLabel.Caption := 'Open it with the Audit Tracker icon on the desktop.' + #13#10#13#10 + Summary;
  end;
end;

procedure OpenTracker();
var
  Code: Integer;
begin
  ShellExecAsOriginalUser('open', ExpandConstant('{commondesktop}\Audit Tracker.url'), '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

function GetCustomSetupExitCode(): Integer;
begin
  if Failed then Result := 1 else Result := 0;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpFinished) and not Failed and not WizardSilent then
    OpenTracker();
end;
