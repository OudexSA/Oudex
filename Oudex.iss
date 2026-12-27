; Oudex installer (Inno Setup 6). Built by build_installer.ps1, which also writes AppVersion below.
;
; - The program goes to Program Files; the data stay in %APPDATA%\Oudex of each user.
; - Computers updated from an older version keep their previous data folder (see app\branding.py).
; - No data are shipped, unless the build was made with -WithDatabase.

#define AppName "Oudex"
#define AppVersion "4.7.0"
#define AppPublisher "Oudex"
#define AppExeName "Oudex.exe"

; Folder made by PyInstaller
#define BuildOutputDir "dist\Oudex"

; build_installer.ps1 defines Internal when it ships manifest.private.json: addresses and templates of a company.

[Setup]
; Never change AppId, nor the 32-bit install mode: Windows would keep the old version beside the new one.
AppId={{A1B2C3D4-E5F6-47A1-9B2C-1234567890AB}}
AppName={#AppName}
AppVersion={#AppVersion}
; Without the version, which is in AppVersion and in the name of the installer.
AppVerName={#AppName}
AppPublisher={#AppPublisher}
UninstallDisplayName={#AppName}

DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
WizardStyle=modern

PrivilegesRequired=admin
; What Python needs. Qt asks for Windows 10 1809, but no computer that runs an older Oudex is turned away.
ArchitecturesAllowed=x64compatible
MinVersion=10.0

SetupIconFile=Oudex.ico
; For screens at 100 % and 200 %. Made by tools\make_brand.py.
WizardImageFile=brand\wizard.bmp,brand\wizard-200.bmp
WizardSmallImageFile=brand\wizard-small.bmp,brand\wizard-small-200.bmp
UninstallDisplayIcon={app}\{#AppExeName}

OutputDir=installer_out
OutputBaseFilename={#AppName}_Setup_{#AppVersion}
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} Setup {#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoProductVersion={#AppVersion}

Compression=lzma2
SolidCompression=yes

CloseApplications=force
RestartApplications=no

; Asked only when Windows has none of the languages below.
ShowLanguageDialog=auto

[Languages]
; The first one is used when Windows has another language.
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "ar"; MessagesFile: "compiler:Languages\Arabic.isl"

[CustomMessages]
fr.StillOpen=Oudex est encore ouvert. Fermez-le, puis cliquez sur Réessayer.
en.StillOpen=Oudex is still open. Close it, then click Retry.
es.StillOpen=Oudex sigue abierto. Ciérrelo y haga clic en Reintentar.
ar.StillOpen=ما زال Oudex مفتوحًا. أغلقه ثم انقر «إعادة المحاولة».
fr.InternalVersion=Cet ordinateur a une version interne d'Oudex, préparée pour une société. Cet installateur public ne contient ni les modèles de facture de vos sociétés, ni l'adresse de vos mises à jour.%n%nUtilisez plutôt l'installateur interne, ou la mise à jour proposée dans Oudex. Vos données ne sont touchées dans aucun cas.%n%nInstaller quand même la version publique ?
en.InternalVersion=This computer has an internal version of Oudex, made for a company. This public installer has neither the invoice templates of your companies nor the address of your updates.%n%nUse the internal installer instead, or the update offered in Oudex. Your data are not touched in either case.%n%nInstall the public version anyway?
es.InternalVersion=Este equipo tiene una versión interna de Oudex, preparada para una sociedad. Este instalador público no contiene los modelos de factura de sus sociedades ni la dirección de sus actualizaciones.%n%nUtilice el instalador interno o la actualización que propone Oudex. Sus datos no se tocan en ningún caso.%n%n¿Instalar de todos modos la versión pública?
ar.InternalVersion=على هذا الحاسوب نسخة داخلية من Oudex أُعدّت لشركة. هذا المثبّت العام لا يحتوي على قوالب فواتير شركاتكم ولا على عنوان تحديثاتكم.%n%nاستعمل المثبّت الداخلي أو التحديث الذي يعرضه Oudex. لن تُمَسّ بياناتك في الحالتين.%n%nهل تريد تثبيت النسخة العامة رغم ذلك؟

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#BuildOutputDir}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
; Read by the shortcuts
Source: "Oudex.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "manifest.json"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; The guide of the versions before 4.5.1. The new ones are inside the program folder.
Type: files; Name: "{app}\docs\Guide utilisateur Oudex.pdf"
Type: dirifempty; Name: "{app}\docs"
; The previous name of the product
Type: files; Name: "{group}\TradeManagerPro.lnk"
Type: files; Name: "{autodesktop}\TradeManagerPro.lnk"
Type: files; Name: "{commonprograms}\TradeManagerPro\TradeManagerPro.lnk"
Type: dirifempty; Name: "{commonprograms}\TradeManagerPro"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\Oudex.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon; IconFilename: "{app}\Oudex.ico"

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
{ The previous version is set aside while the new one is copied. A cancelled or failed installation gives it
  back whole, and none of its libraries stays beside those of the new version. }
var
  SetAside: Boolean;

function InApp(Name: String): String;
begin
  Result := ExpandConstant('{app}\') + Name;
end;

procedure MoveFile(Name, Source, Target: String);
begin
  if FileExists(Source + Name) and not FileExists(Target + Name) then
    RenameFile(Source + Name, Target + Name);
end;

procedure SetPreviousVersionAside;
var
  Attempts: Integer;
begin
  DelTree(InApp('_internal.old'), True, True, True);
  if DirExists(InApp('_internal.previous')) then
    { The computer stopped during an installation: what it had begun to copy is worth nothing. }
    DelTree(InApp('_internal'), True, True, True)
  else begin
    if not DirExists(InApp('_internal')) then
      exit;
    Attempts := 0;
    while not RenameFile(InApp('_internal'), InApp('_internal.previous')) do begin
      Attempts := Attempts + 1;
      if Attempts < 10 then
        Sleep(300)   { an antivirus can hold a file for a moment }
      else if SuppressibleMsgBox(CustomMessage('StillOpen'), mbError, MB_RETRYCANCEL, IDCANCEL) = IDCANCEL then
        Abort;
    end;
  end;
  SetAside := True;
  MoveFile('{#AppExeName}', InApp(''), InApp('_internal.previous\'));
  MoveFile('TradeManagerPro.exe', InApp(''), InApp('_internal.previous\'));
end;

procedure GivePreviousVersionBack;
begin
  DelTree(InApp('_internal'), True, True, True);
  if FileExists(InApp('_internal.previous\{#AppExeName}')) then
    DeleteFile(InApp('{#AppExeName}'));
  MoveFile('{#AppExeName}', InApp('_internal.previous\'), InApp(''));
  MoveFile('TradeManagerPro.exe', InApp('_internal.previous\'), InApp(''));
  RenameFile(InApp('_internal.previous'), InApp('_internal'));
end;

{ Files of a company that a public installer does not have, and what the user chose. }
procedure KeepPrivateFiles;
var
  Found: TFindRec;
  Names: TStringList;
  I: Integer;
begin
  MoveFile('manifest.private.json', InApp('_internal.previous\'), InApp('_internal\'));
  MoveFile('telemetry_settings.json', InApp('_internal.previous\'), InApp('_internal\'));
  if not DirExists(InApp('_internal\storage')) then
    RenameFile(InApp('_internal.previous\storage'), InApp('_internal\storage'));
  Names := TStringList.Create;
  try
    if FindFirst(InApp('_internal.previous\templates\Template_*'), Found) then
      try
        repeat
          Names.Add(Found.Name);
        until not FindNext(Found);
      finally
        FindClose(Found);
      end;
    for I := 0 to Names.Count - 1 do
      MoveFile(Names[I], InApp('_internal.previous\templates\'), InApp('_internal\templates\'));
  finally
    Names.Free;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    SetPreviousVersionAside
  else if (CurStep = ssPostInstall) and SetAside then begin
    KeepPrivateFiles;
    SetAside := False;
    { Under another name first: a file still in use only makes the deletion wait for the next update. }
    RenameFile(InApp('_internal.previous'), InApp('_internal.old'));
    DelTree(InApp('_internal.old'), True, True, True);
  end;
end;

procedure DeinitializeSetup;
begin
  if SetAside then
    GivePreviousVersionBack;
end;

#ifndef Internal
{ Before 4.5.0 every version was internal, with its private values in manifest.json. }
function InitializeSetup: Boolean;
var
  Key, Version: String;
  Found, FirstPublic: Int64;
begin
  Result := True;
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{A1B2C3D4-E5F6-47A1-9B2C-1234567890AB}}_is1';
  if RegQueryStringValue(HKA, Key, 'DisplayVersion', Version) and StrToVersion(Version, Found) and StrToVersion('4.5.0', FirstPublic) then
    if ComparePackedVersion(Found, FirstPublic) < 0 then
      Result := SuppressibleMsgBox(CustomMessage('InternalVersion'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
end;
#endif
