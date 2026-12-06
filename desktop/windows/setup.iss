#ifndef AppSource
  #define AppSource "..\dist\windows"
#endif
#ifndef Prerequisites
  #define Prerequisites "..\build\prerequisites"
#endif
#define AppVersion "1.5.4"
#ifndef ProductId
  #define ProductId "LocalCinema.Complete"
#endif
#ifndef ProgramGroup
  #define ProgramGroup "LocalCinema"
#endif
[Setup]
AppId={#ProductId}
AppName=LocalCinema
AppVersion={#AppVersion}
AppPublisher=AHCITY
AppPublisherURL=https://github.com/AHCITY/LocalCinema
DefaultDirName={localappdata}\Programs\LocalCinema
DefaultGroupName={#ProgramGroup}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern dark
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={uninstallexe}
LicenseFile=..\..\LICENSE
OutputDir=..\dist\windows
OutputBaseFilename=LocalCinema-Setup-v{#AppVersion}-x64
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
DisableProgramGroupPage=yes
UninstallDisplayName=LocalCinema
[Types]
Name: "both"; Description: "App + Server (media computer)"
Name: "client"; Description: "App only (watch movies)"
Name: "server"; Description: "Server only (share media)"
[Components]
Name: "client"; Description: "LocalCinema — watch your library"; Types: both client; Flags: fixed
Name: "server"; Description: "LocalCinema Server — manage and share media"; Types: both server; Flags: fixed
[Tasks]
Name: "desktopicon"; Description: "Create desktop shortcuts"; Flags: unchecked
[Files]
Source: "{#AppSource}\LocalCinema\*"; DestDir: "{app}\Client"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: client
Source: "{#AppSource}\LocalCinema.Server\*"; DestDir: "{app}\Server"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: server
Source: "{#Prerequisites}\MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
Source: "{#Prerequisites}\NDP48-Web.exe"; Flags: dontcopy
[Icons]
Name: "{group}\LocalCinema"; Filename: "{app}\Client\LocalCinema.exe"; Components: client
Name: "{autodesktop}\LocalCinema"; Filename: "{app}\Client\LocalCinema.exe"; Tasks: desktopicon; Components: client
Name: "{group}\LocalCinema Server"; Filename: "{app}\Server\LocalCinema.Server.exe"; Components: server
Name: "{autodesktop}\LocalCinema Server"; Filename: "{app}\Server\LocalCinema.Server.exe"; Tasks: desktopicon; Components: server
[Run]
Filename: "{localappdata}\Microsoft\WindowsApps\winget.exe"; Parameters: "install --exact --id Gyan.FFmpeg.Essentials --version 9.0.2 --scope user --source winget --silent --accept-source-agreements --accept-package-agreements --disable-interactivity"; Flags: runhidden waituntilterminated skipifdoesntexist; Components: server; Check: NeedsMediaTools; StatusMsg: "Installing FFmpeg for LocalCinema Server..."
Filename: "{app}\Client\LocalCinema.exe"; Description: "Open LocalCinema"; Flags: nowait postinstall skipifsilent; Components: client
Filename: "{app}\Server\LocalCinema.Server.exe"; Description: "Open LocalCinema Server"; Flags: nowait postinstall skipifsilent; Components: server
[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\';

function InstallLocation(const Product: String): String;
begin
  if not RegQueryStringValue(HKCU, UninstallKey + Product + '_is1', 'InstallLocation', Result) then
    Result := '';
end;

function HasExplicitSelection: Boolean;
var I: Integer; Arg: String;
begin
  Result := True;
  for I := 1 to ParamCount do begin
    Arg := Uppercase(ParamStr(I));
    if (Pos('/TYPE=', Arg) = 1) or (Pos('/COMPONENTS=', Arg) = 1) then exit;
  end;
  Result := False;
end;

procedure InitializeWizard;
var Client, Server: String; ClientInstalled, ServerInstalled: Boolean;
begin
  if (InstallLocation('{#ProductId}') <> '') or HasExplicitSelection then exit;
  Client := InstallLocation('LocalCinema.Client');
  Server := InstallLocation('LocalCinema.Server');
  ClientInstalled := (Client <> '') and FileExists(AddBackslash(Client) + 'Client\LocalCinema.exe');
  ServerInstalled := (Server <> '') and FileExists(AddBackslash(Server) + 'Server\LocalCinema.Server.exe');
  if ClientInstalled and not ServerInstalled then WizardSelectComponents('client,!server');
  if ServerInstalled and not ClientInstalled then WizardSelectComponents('!client,server');
  if ClientInstalled or ServerInstalled then
    Log('Legacy standalone installation detected. Its files are kept for rollback.');
end;

function ComparedLocation: Boolean;
var Previous: String;
begin
  Previous := InstallLocation('{#ProductId}');
  Result := (Previous <> '') and (CompareText(AddBackslash(Previous), AddBackslash(WizardDirValue)) = 0);
end;

function HasWebView: Boolean;
var Version: String;
begin
  Result := ((RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version)) or
    (RegQueryStringValue(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version))) and (Version <> '') and (Version <> '0.0.0.0');
end;

function HasDotNet: Boolean;
var Release: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM32, 'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full', 'Release', Release) and (Release >= 528040);
end;

function NeedsMediaTools: Boolean;
var LinkDir: String;
begin
  LinkDir := ExpandConstant('{localappdata}\Microsoft\WinGet\Links\');
  Result := not ((FileExists(LinkDir + 'ffmpeg.exe') and FileExists(LinkDir + 'ffprobe.exe')) or
    ((FileSearch('ffmpeg.exe', GetEnv('PATH')) <> '') and
     (FileSearch('ffprobe.exe', GetEnv('PATH')) <> '')));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer;
begin
  Result := '';
  if not (WizardIsComponentSelected('client') or WizardIsComponentSelected('server')) then begin
    Result := 'Select the App, Server manager, or both.';
    exit;
  end;
  if ComparedLocation and
     (((not WizardIsComponentSelected('client')) and FileExists(ExpandConstant('{app}\Client\LocalCinema.exe'))) or
      ((not WizardIsComponentSelected('server')) and FileExists(ExpandConstant('{app}\Server\LocalCinema.Server.exe')))) then begin
    Result := 'This upgrade keeps the installed components. Keep them selected, or uninstall LocalCinema before changing to a smaller installation. Your library and settings are kept.';
    exit;
  end;
  if not HasDotNet then begin
    ExtractTemporaryFile('NDP48-Web.exe');
    if not ShellExec('runas', ExpandConstant('{tmp}\NDP48-Web.exe'), '/q /norestart', '', SW_SHOW, ewWaitUntilTerminated, Code) then begin
      Result := '.NET Framework 4.8 is required. Run the Microsoft .NET installer, then retry setup.';
      exit;
    end;
    if Code = 3010 then NeedsRestart := True
    else if Code <> 0 then begin
      Result := '.NET Framework installation did not complete. Retry after installing it from Microsoft.';
      exit;
    end;
  end;
  if not HasWebView then begin
    ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
    if not Exec(ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'), '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, Code) or not HasWebView then
      Result := 'WebView2 could not be installed. Connect to the internet or install Microsoft WebView2 Evergreen Runtime, then retry.';
  end;
end;
