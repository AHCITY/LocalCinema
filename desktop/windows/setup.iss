#ifndef AppSource
  #define AppSource "..\dist\windows"
#endif
#ifndef Prerequisites
  #define Prerequisites "..\build\prerequisites"
#endif
#ifndef BuildKind
  #define BuildKind "both"
#endif
#if BuildKind == "client"
  #define AppTitle "LocalCinema"
  #define FolderName "LocalCinema Client"
  #define AppIdentifier "LocalCinema.Client"
  #define OutputName "LocalCinema-Client-Setup-v1.4.1-x64"
  #define IconPath "Client\LocalCinema.exe"
#elif BuildKind == "server"
  #define AppTitle "LocalCinema Server"
  #define FolderName "LocalCinema Server"
  #define AppIdentifier "LocalCinema.Server"
  #define OutputName "LocalCinema-Server-Setup-v1.4.1-x64"
  #define IconPath "Server\LocalCinema.Server.exe"
#else
  #define AppTitle "LocalCinema App and Server"
  #define FolderName "LocalCinema"
  #define AppIdentifier "LocalCinema.Complete"
  #define OutputName "LocalCinema-Setup-v1.4.1-x64"
  #define IconPath "Client\LocalCinema.exe"
#endif
[Setup]
AppId={#AppIdentifier}
AppName={#AppTitle}
AppVersion=1.4.1
AppPublisher=AHCITY
AppPublisherURL=https://github.com/AHCITY/LocalCinema
DefaultDirName={localappdata}\Programs\{#FolderName}
DefaultGroupName=LocalCinema
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern dark
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={uninstallexe}
LicenseFile=..\..\LICENSE
OutputDir=..\dist\windows
OutputBaseFilename={#OutputName}
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
DisableProgramGroupPage=yes
UninstallDisplayName={#AppTitle}
#if BuildKind == "both"
[Types]
Name: "both"; Description: "App + Server (media computer)"
Name: "client"; Description: "App only (watch movies)"
Name: "server"; Description: "Server only (share media)"
Name: "custom"; Description: "Custom"; Flags: iscustom
[Components]
Name: "client"; Description: "LocalCinema — watch your library"; Types: both client
Name: "server"; Description: "LocalCinema Server — manage and share media"; Types: both server
#endif
[Tasks]
Name: "desktopicon"; Description: "Create desktop shortcuts"; Flags: unchecked
#if BuildKind == "both"
  #define ClientComponent "; Components: client"
  #define ServerComponent "; Components: server"
#else
  #define ClientComponent ""
  #define ServerComponent ""
#endif
[Files]
#if BuildKind != "server"
Source: "{#AppSource}\LocalCinema\*"; DestDir: "{app}\Client"; Flags: ignoreversion recursesubdirs createallsubdirs{#ClientComponent}
#endif
#if BuildKind != "client"
Source: "{#AppSource}\LocalCinema.Server\*"; DestDir: "{app}\Server"; Flags: ignoreversion recursesubdirs createallsubdirs{#ServerComponent}
#endif
Source: "{#Prerequisites}\MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
Source: "{#Prerequisites}\NDP48-Web.exe"; Flags: dontcopy
[Icons]
#if BuildKind != "server"
Name: "{group}\LocalCinema"; Filename: "{app}\Client\LocalCinema.exe"{#ClientComponent}
Name: "{autodesktop}\LocalCinema"; Filename: "{app}\Client\LocalCinema.exe"; Tasks: desktopicon{#ClientComponent}
#endif
#if BuildKind != "client"
Name: "{group}\LocalCinema Server"; Filename: "{app}\Server\LocalCinema.Server.exe"{#ServerComponent}
Name: "{autodesktop}\LocalCinema Server"; Filename: "{app}\Server\LocalCinema.Server.exe"; Tasks: desktopicon{#ServerComponent}
#endif
[Run]
#if BuildKind != "server"
Filename: "{app}\Client\LocalCinema.exe"; Description: "Open LocalCinema"; Flags: nowait postinstall skipifsilent{#ClientComponent}
#endif
#if BuildKind != "client"
Filename: "{app}\Server\LocalCinema.Server.exe"; Description: "Open LocalCinema Server"; Flags: nowait postinstall skipifsilent{#ServerComponent}
#endif
[Code]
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

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer;
begin
  Result := '';
#if BuildKind == "both"
  if not (WizardIsComponentSelected('client') or WizardIsComponentSelected('server')) then begin
    Result := 'Select the App, Server manager, or both.';
    exit;
  end;
#endif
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
