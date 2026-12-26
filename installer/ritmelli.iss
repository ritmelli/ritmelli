; The setup of Ritmelli, for Inno Setup 6.7.3. build.ps1 compiles it with /DVersion, /DApp
; (the frozen dist\ritmelli) and, for a test build, /DTestBuild.
; The AppId, the 64-bit mode, the folder, the language names, the task, the firewall rule,
; the shortcut and the five RunOnceId are those v0.7.0 left on each PC: with the same ones,
; this setup updates v0.7.0 in place and its uninstaller undoes both.

; the megabytes, the download address and the list of the voice files, VoicesMB, VoicesUrl
; and VoicesList, and the [Files] lines that copy what [Code] downloaded to {app}\vozes:
; voices.py writes them from the voice manifest next to the frozen folder, with the license
; of the voices
#include App + "\..\voices.iss"

[Setup]
AppId={{320EB2BD-48BC-420D-8F52-C22F644E47D4}
AppName=Ritmelli
AppVersion={#Version}
AppVerName=Ritmelli {#Version}
AppPublisher=Behling Informática Ltda.
AppCopyright=Software livre sob a GPLv3 / Free software under the GPLv3
VersionInfoVersion={#Version}
; the folder of the installation before, which Inno reads from its uninstall key; no page
; to pick another
DefaultDirName={autopf}\Ritmelli
UsePreviousAppDir=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
; the firewall and the filter of the microphones need an administrator
PrivilegesRequired=admin
; x64 Windows only: the filter DLL is x64, and on ARM Windows audiodg.exe does not load it
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
OutputBaseFilename=Ritmelli-{#Version}-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=auto
; the open app holds its files: the setup closes it, and never starts it again as the
; administrator
CloseApplications=force
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no
UninstallDisplayIcon={app}\ritmelli.exe
UninstallDisplayName=Ritmelli
SetupLogging=yes
SetupIconFile={#App}\_internal\icone\ritmelli.ico
; the images of the app icon, at 100% and 200%
WizardSmallImageFile=wizard-small-55.png,wizard-small-110.png
WizardImageFile=wizard-large-164.png,wizard-large-328.png
; Explorer keeps the icon of a shortcut by the path of the exe, which stays the same:
; without this, the shortcut kept the old icon after an update
ChangesAssociations=yes

[Languages]
; the license of Ritmelli on an information page: the GPLv3 needs no accepting. The
; license of the voices asks for it, on the license page
Name: "en"; MessagesFile: "compiler:Default.isl"; InfoBeforeFile: "license-en.txt"; LicenseFile: "{#App}\..\voices-license.txt"
; the corrected pt-BR translation of Inno (the official one uses "pra" and capital letters
; mid-sentence): pt-BR.isl, next to this file
Name: "pt"; MessagesFile: "pt-BR.isl"; InfoBeforeFile: "license-pt.txt"; LicenseFile: "{#App}\..\voices-license.txt"

[Messages]
; the license page (InfoBefore) says it is the license and needs no accepting; the Ready page
; warns that the sound may cut out (Inno hides Welcome: DisableWelcomePage defaults to yes)
pt.WizardInfoBefore=Licença
en.WizardInfoBefore=License
pt.InfoBeforeLabel=O Ritmelli é software livre. Não é necessário aceitar esta licença para instalar ou usar o Ritmelli.
en.InfoBeforeLabel=Ritmelli is free software. You do not need to accept this license to install or use Ritmelli.
pt.WizardLicense=Licença das vozes
en.WizardLicense=Voices License
pt.LicenseLabel3=O pedal de troca de voz usa vozes que o instalador baixa do GitHub (cerca de {#VoicesMB} MB). Elas têm uma licença própria, separada da do Ritmelli. Aceite-a para continuar.
en.LicenseLabel3=The voice changer pedal uses voices that the installer downloads from GitHub (about {#VoicesMB} MB). They have their own license, separate from Ritmelli's. The Portuguese text is the binding one, and the English translation follows it. Accept it to continue.
pt.ReadyLabel2a=Durante a instalação, o som do computador pode ser interrompido por alguns segundos. Se você estiver em uma partida ou em uma chamada de voz, conclua-a primeiro.%n%nClique em Instalar para continuar a instalação ou em Voltar para revisar ou alterar alguma configuração.
en.ReadyLabel2a=During installation, your computer's sound may cut out for a few seconds. If you are in a match or a voice call, finish it first.%n%nClick Install to continue with the installation, or click Back if you want to review or change any settings.
pt.ReadyLabel2b=Durante a instalação, o som do computador pode ser interrompido por alguns segundos. Se você estiver em uma partida ou em uma chamada de voz, conclua-a primeiro.%n%nClique em Instalar para continuar a instalação.
en.ReadyLabel2b=During installation, your computer's sound may cut out for a few seconds. If you are in a match or a voice call, finish it first.%n%nClick Install to continue with the installation.
; uninstalling leaves the data folder in %LOCALAPPDATA% in place
pt.ConfirmUninstall=Tem certeza de que deseja remover o %1 deste computador? Os discos da prateleira e as suas escolhas continuam guardados e voltam a aparecer se você o instalar novamente. Durante a remoção, o som do computador pode ser interrompido por alguns segundos.
en.ConfirmUninstall=Are you sure you want to remove %1 from this computer? Your records on the shelf and your settings will be kept and will reappear if you reinstall it. During removal, your computer's sound may cut out for a few seconds.
pt.FinishedLabel=O Ritmelli foi instalado e está disponível no menu Iniciar.%n%nNo jogo e nas chamadas de voz, continue usando o seu microfone habitual: o Ritmelli toca a música nele. No Discord, selecione Estúdio em Perfil de entrada, pois os outros perfis podem cortar a música.
en.FinishedLabel=Ritmelli has been installed and is available in the Start menu.%n%nIn games and voice calls, keep using your usual microphone: Ritmelli plays the music through it. In Discord, select Studio under Input Profile. The other profiles can cut out the music.

[CustomMessages]
pt.Open=Abrir o Ritmelli
en.Open=Open Ritmelli
pt.Firewall=Liberando o Ritmelli no firewall para que o celular possa se conectar ao computador...
en.Firewall=Allowing Ritmelli through the firewall so your phone can connect to the computer...
pt.MicSetup=Preparando os microfones (o som pode ser interrompido por alguns segundos)...
en.MicSetup=Preparing your microphones (the sound may cut out for a few seconds)...
pt.VoicesTitle=Baixando as vozes
en.VoicesTitle=Downloading the Voices
pt.VoicesDescription=O instalador está baixando as vozes do pedal de troca de voz do GitHub (cerca de {#VoicesMB} MB).
en.VoicesDescription=Setup is downloading the voices of the voice changer pedal from GitHub (about {#VoicesMB} MB).
pt.VoicesError=Não foi possível baixar as vozes do pedal de troca de voz (%1).%n%nConfira a conexão com a internet e clique em Instalar para tentar novamente.
en.VoicesError=Setup couldn't download the voices for the voice changer pedal (%1).%n%nCheck your internet connection and click Install to try again.
pt.UnprotectedFolder=O Ritmelli não pode ser instalado em %1, porque essa pasta não está protegida contra alterações de outros usuários e programas (%2).%n%nAs tarefas do Ritmelli rodam como sistema e só usam uma pasta que apenas os administradores podem alterar.
en.UnprotectedFolder=Ritmelli can't be installed in %1, because that folder isn't protected from changes by other users and programs (%2).%n%nRitmelli's tasks run as the system and only use a folder that only administrators can change.

; the page with the privacy policy: choices.iss brings its own sections, and its event is marked
#include "choices.iss"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; the _internal\ and bin\ of the version before go whole, so none of its files stays
; behind. microfone\, atualizacao\ and vozes\ stay: the audio service holds the filter DLL,
; the update task runs this setup from atualizacao\, and the voices are 325 MB
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\bin"

[Files]
; the protected folder rule, which [Code] runs from {tmp}. First of the files inside the
; setup: with the solid compression, a file at the end would come out only after the whole app
Source: "protected_folder.ps1"; Flags: dontcopy
; the filter DLL comes only inside _internal\microfone: the mic setup copies it to
; {app}\microfone after it stops the audio service, and here the Restart Manager would try
; to close audiodg.exe
Source: "{#App}\*"; DestDir: "{app}"; Excludes: "\bin"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
; the text of each third-party part, which third_party.py writes next to the frozen folder
Source: "{#App}\..\TERCEIROS.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Ritmelli"; Filename: "{app}\ritmelli.exe"
Name: "{autodesktop}\Ritmelli"; Filename: "{app}\ritmelli.exe"; Tasks: desktopicon

[Registry]
; the session link, which the page of an invite opens. Each setup registers it, an update in
; silence too. Without --link, the exe would read the address as a mode and exit with 2
Root: HKLM; Subkey: "Software\Classes\ritmelli"; ValueType: string; ValueData: "URL:Ritmelli"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Classes\ritmelli"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKLM; Subkey: "Software\Classes\ritmelli\DefaultIcon"; ValueType: string; ValueData: "{app}\ritmelli.exe,0"
Root: HKLM; Subkey: "Software\Classes\ritmelli\shell\open\command"; ValueType: string; ValueData: """{app}\ritmelli.exe"" --link ""%1"""

[Run]
; the phone reaches the PC on the home network. Private and public: many home Wi-Fi
; networks are public in Windows, and private alone left the phone out
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Ritmelli"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""Ritmelli"" dir=in action=allow program=""{app}\ritmelli.exe"" enable=yes profile=private,public"; StatusMsg: "{cm:Firewall}"; Flags: runhidden
; the filter on each microphone that lacks it, the filter DLL in {app}\microfone (replaced
; only when its sources changed), and the task that does the same later. The audio
; restarts only when something changed. The result goes to {tmp}, where mudos.iss reads it
Filename: "{app}\ritmelli.exe"; Parameters: "--microfone instala-todos --tarefa --saida ""{tmp}\microfone.json"""; StatusMsg: "{cm:MicSetup}"; Flags: runhidden
; the update task: at logon and every 4 hours, as SYSTEM
Filename: "{app}\ritmelli.exe"; Parameters: "--atualizador tarefa"; Flags: runhidden
; as the person who installed, not as the administrator
Filename: "{app}\ritmelli.exe"; Description: "{cm:Open}"; Flags: postinstall nowait skipifsilent runasoriginaluser

[UninstallRun]
; Of the lines with one RunOnceId in the uninstall log, only the newest runs: so the lines
; older setups left never run against this exe. The update task goes first: after the
; taskkill, a round waiting for Ritmelli to close would run the setup amid the uninstall.
Filename: "{app}\ritmelli.exe"; Parameters: "--atualizador remove"; Flags: runhidden; RunOnceId: "Atualizador"
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM ritmelli.exe"; Flags: runhidden; RunOnceId: "Fecha"
Filename: "{app}\ritmelli.exe"; Parameters: "--microfone remove"; Flags: runhidden; RunOnceId: "Microfone"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Ritmelli"""; Flags: runhidden; RunOnceId: "Firewall"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Vitrola"""; Flags: runhidden; RunOnceId: "FirewallVitrola"

[UninstallDelete]
; what the update task downloaded: the setups, its state and its log
Type: filesandordirs; Name: "{app}\atualizacao"
; the voices: what this setup copied goes by the uninstall log, and what v0.7.0 downloaded,
; by this line
Type: filesandordirs; Name: "{app}\vozes"

; the result of the mic setup in the log, on the last page and in the exit code. Outside
; [Code]: mudos.iss brings its own sections, and its events are marked so they do not
; clash with these
#include "mudos.iss"

[Code]
// The text in PowerShell single quotes: each single quote doubled, the typographic ones too,
// which PowerShell also reads as single quotes (U+2018 to U+201B)
function PsQuote(S: String): String;
begin
  StringChangeEx(S, '''', '''''', True);
  StringChangeEx(S, #$2018, #$2018#$2018, True);
  StringChangeEx(S, #$2019, #$2019#$2019, True);
  StringChangeEx(S, #$201A, #$201A#$201A, True);
  StringChangeEx(S, #$201B, #$201B#$201B, True);
  Result := '''' + S + '''';
end;

// Runs a .ps1 of the setup, extracted to {tmp}, as text by the system PowerShell: the script
// execution policy of the PC does not count. Args come quoted. The .ps1 answers in the file
// Answer; '' without an answer.
function RunPs(Script, Args, Answer: String): String;
var
  ResultCode: Integer;
  Content: AnsiString;
begin
  Result := '';
  // no Windows path has a double quote: with one, the command in double quotes would end midway
  if (Pos('"', Args) > 0) or (Pos('"', Answer) > 0) then begin
    Log(Script + ': argument with a double quote refused');
    Exit;
  end;
  ExtractTemporaryFile(Script);
  // the answer of a run before never counts for this one
  if FileExists(Answer) and not DeleteFile(Answer) then begin
    Log(Script + ': could not remove the previous answer ' + Answer);
    Exit;
  end;
  if not Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
              '-NoProfile -NonInteractive -Command "& ([scriptblock]::Create([IO.File]::ReadAllText(' +
              PsQuote(ExpandConstant('{tmp}\') + Script) + '))) ' + Args + ' -Answer ' + PsQuote(Answer) + '"',
              '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Log(Script + ': PowerShell did not run (' + SysErrorMessage(ResultCode) + ')')
  else if ResultCode <> 0 then
    Log(Script + ': PowerShell exited with ' + IntToStr(ResultCode))
  else if LoadStringFromFile(Answer, Content) then
    Result := Trim(String(Content));
end;

// The protected folder rule (protected_folder.ps1) with the root {autopf}: '' if the folder
// passes; else, the reason
function UnprotectedReason(Folder: String): String;
begin
  Result := RunPs('protected_folder.ps1', '-Folder ' + PsQuote(Folder) + ' -Root ' + PsQuote(ExpandConstant('{autopf}')),
                  ExpandConstant('{tmp}\protected_folder.txt'));
  if Result = 'OK' then
    Result := ''
  else if Result = '' then
    Result := 'the check did not answer';
  if Result = '' then
    Log('protected folder: ' + Folder)
  else
    Log('unprotected folder: ' + Folder + ': ' + Result);
end;

// Before any file changes: the destination, a /DIR= too, passes the rule the exe checks
// before each task run, or the setup stops here, and in silence exits with 7
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Destination, Reason: String;
begin
  Result := '';
  Destination := WizardDirValue;
  Reason := UnprotectedReason(Destination);
  if Reason <> '' then
    Result := FmtMessage(CustomMessage('UnprotectedFolder'), [Destination, Reason]);
end;

var
  VoicesPage: TDownloadWizardPage;
  VoicesSeen: TStringList;

procedure InitializeWizard;
begin
  VoicesPage := CreateDownloadPage(CustomMessage('VoicesTitle'), CustomMessage('VoicesDescription'), nil);
  VoicesPage.ShowBaseNameInsteadOfUrl := True;
end;

// The voice file (tag\name) is not in {app}\vozes with its sha256. It is the Check of each
// [Files] line of voices.iss, and DownloadVoices asks the same: the answer for each file is
// kept, so each file is read once
function VoiceMissing(FileName, Sha256: String): Boolean;
var
  Path: String;
begin
  if VoicesSeen = nil then
    VoicesSeen := TStringList.Create;
  if VoicesSeen.IndexOf('missing|' + FileName) >= 0 then
    Result := True
  else if VoicesSeen.IndexOf('there|' + FileName) >= 0 then
    Result := False
  else begin
    Path := ExpandConstant('{app}\vozes\') + FileName;
    Result := not FileExists(Path) or (CompareText(GetSHA256OfFile(Path), Sha256) <> 0);
    if Result then
      VoicesSeen.Add('missing|' + FileName)
    else
      VoicesSeen.Add('there|' + FileName);
  end;
end;

// Downloads to {tmp}, as voices-<tag>-<name>, each file of VoicesList that is missing, checked
// by its sha256: on the download page, or straight in silence. '' when they came; else, why not
function DownloadVoices: String;
var
  Lines, Fields: TArrayOfString;
  Tag, Name, Sha256, Url: String;
  I, N: Integer;
begin
  Result := '';
  try
    Lines := StringSplit('{#VoicesList}', [';'], stExcludeEmpty);
    if not WizardSilent then
      VoicesPage.Clear;
    N := 0;
    for I := 0 to GetArrayLength(Lines) - 1 do begin
      Fields := StringSplit(Lines[I], ['|'], stAll);
      Tag := Fields[0];
      Name := Fields[1];
      Sha256 := Fields[2];
      if VoiceMissing(Tag + '\' + Name, Sha256) then begin
        Url := '{#VoicesUrl}/' + Tag + '/' + Name;
        Log('voices: downloading ' + Tag + '\' + Name);
        if WizardSilent then
          DownloadTemporaryFile(Url, 'voices-' + Tag + '-' + Name, Sha256, nil)
        else
          VoicesPage.Add(Url, 'voices-' + Tag + '-' + Name, Sha256);
        N := N + 1;
      end;
    end;
    if (N > 0) and not WizardSilent then begin
      VoicesPage.Show;
      try
        VoicesPage.Download;
      finally
        VoicesPage.Hide;
      end;
    end;
  except
    Result := GetExceptionMessage;
  end;
end;

// On the click of Install, and at the same point in silence, before anything changes: first the
// destination, then the voices that are missing. A refused destination downloads nothing: with
// the window, the setup stays on the Ready page; in silence, the Check of each voice line of
// [Files] still reads {app}\vozes, and PrepareToInstall refuses it again and exits with 7. Voices
// that do not come keep the setup on the Ready page, and in silence it exits with 1, with the app
// before whole
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Reason: String;
begin
  Result := True;
  if CurPageID <> wpReady then
    Exit;
  Reason := UnprotectedReason(WizardDirValue);
  if Reason <> '' then begin
    if not WizardSilent then begin
      MsgBox(FmtMessage(CustomMessage('UnprotectedFolder'), [WizardDirValue, Reason]), mbCriticalError, MB_OK);
      Result := False;
    end;
    Exit;
  end;
  Reason := DownloadVoices;
  if Reason <> '' then begin
    Log('voices: not downloaded: ' + Reason);
    if WizardSilent or not VoicesPage.AbortedByUser then
      SuppressibleMsgBox(FmtMessage(CustomMessage('VoicesError'), [Reason]), mbCriticalError, MB_OK, IDOK);
    Result := False;
  end;
end;

// After the install: the folder of a release that left the voice manifest, such as the voice
// before a new version of it
procedure CurStepChanged(CurStep: TSetupStep);
var
  Found: TFindRec;
  Folder: String;
begin
  if CurStep <> ssPostInstall then
    Exit;
  Folder := ExpandConstant('{app}\vozes\');
  if FindFirst(Folder + '*', Found) then
    try
      repeat
        if (Found.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0) and (Found.Name <> '.') and (Found.Name <> '..') and
           (Pos(';' + Lowercase(Found.Name) + '|', ';' + Lowercase('{#VoicesList}')) = 0) then begin
          Log('voices: removing ' + Found.Name);
          DelTree(Folder + Found.Name, True, True, True);
        end;
      until not FindNext(Found);
    finally
      FindClose(Found);
    end;
end;

#ifdef TestBuild
// A test build installs only on a PC with the hook, which points the update task at a test
// manifest. On any other PC it changes nothing and exits with 1: whoever runs it by hand
// keeps the version they have, and is never left on one above every 0.7.x.
function InitializeSetup: Boolean;
var
  Manifest: String;
begin
  Result := RegQueryStringValue(HKLM64, 'SOFTWARE\Ritmelli\Atualizador', 'Manifesto', Manifest) and (Manifest <> '');
  if not Result then
    Log('test build: no Manifesto in HKLM\SOFTWARE\Ritmelli\Atualizador, so nothing is installed');
end;
#endif
