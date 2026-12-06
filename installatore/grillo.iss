; SPDX-License-Identifier: GPL-3.0-or-later
; Copyright (C) 2026 digitARTI
; Grillo's installer (Inno Setup 6). It is built with tools/create_installer.py, which passes:
;   /DVersion=0.2.0   the version (without the «v»)
;   /DSource=...      the package folder made by tools/create_package.py (dist\Grillo)
; It installs for the user, without administrator permissions, in %LOCALAPPDATA%\Grillo: the same folder as the
; updater (docs/updates.md) and the window installer of grillo/installa.py.
; Pages in English (the default) or Italian: Inno picks the language of the Windows interface (Italian for any
; Italian locale, English for every other one). Design: docs/installer.md.

#ifndef Version
  #error Missing /DVersion=X.Y.Z
#endif
#ifndef Source
  #error Missing /DSource=package folder
#endif

[Setup]
; The AppId never changes: Windows and Inno recognise an existing Grillo by it (docs/compat-contracts.md 4.1).
AppId={{21765D78-E765-48B9-B046-B7F8FE818924}
AppName=Grillo
AppVersion={#Version}
AppVerName=Grillo {#Version}
AppPublisher=digitARTI
AppPublisherURL=https://github.com/digitARTI/Grillo
AppSupportURL=https://github.com/digitARTI/Grillo/issues
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Grillo
DefaultGroupName=Grillo
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputBaseFilename=Grillo-Setup-{#Version}
OutputDir=..\dist\installatore
SetupIconFile={#Source}\grillo\risorse\grillo.ico
UninstallDisplayIcon={app}\grillo\risorse\grillo.ico
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
; No language question (one more page to get through without a screen reader): the Windows interface language
; decides, and English when it is neither of the two.
ShowLanguageDialog=no
LanguageDetectionMethod=uilanguage
; Inno would reuse the language of the previous installation (0.1.x was installed in Italian, with this AppId):
; the Windows language decides at every install. [InstallDelete] removes the shortcuts of the other language.
UsePreviousLanguage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
; After a code-only update there are files Inno does not know about: uninstalling removes everything.

[Languages]
; The first one is the default, used when the Windows language is not in the list.
Name: "en"; MessagesFile: "compiler:Default.isl"; InfoBeforeFile: "info-en.txt"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"; InfoBeforeFile: "info-it.txt"

[CustomMessages]
; Start menu shortcuts: their names follow the installer language. [InstallDelete] removes those of the other
; language, so whoever reinstalls in the other language does not end up with two of each.
en.SettingsShortcut=Grillo Settings
it.SettingsShortcut=Impostazioni di Grillo
en.UninstallShortcut=Uninstall Grillo
it.UninstallShortcut=Disinstalla Grillo
en.GrilloComment=Grillo: screen reader and assistant
it.GrilloComment=Grillo: lettore di schermo e assistente
en.DesktopComment=Grillo: screen reader and assistant (Ctrl+Alt+G)
it.DesktopComment=Grillo: lettore di schermo e assistente (Ctrl+Alt+G)
en.SettingsComment=The Grillo settings
it.SettingsComment=Le impostazioni di Grillo
en.UninstallComment=Removes Grillo from this PC
it.UninstallComment=Toglie Grillo da questo PC
en.StartupComment=Grillo, when you sign in to Windows
it.StartupComment=Grillo, all'accesso a Windows
; [Tasks] labels (the voice says them too, without the «&»)
en.TaskStartup=Start Grillo when you &sign in to Windows
it.TaskStartup=Avvia Grillo all'&accesso a Windows
en.TaskDesktop=Put Grillo on the &desktop
it.TaskDesktop=Metti Grillo sul &desktop
; [Run]
en.PreparingPython=Getting Python ready for the first start...
it.PreparingPython=Preparo Python per il primo avvio...
en.RunGrillo=&Start Grillo
it.RunGrillo=&Avvia Grillo
; Uninstalling
en.RemoveDataQuestion=Do I also remove Grillo's settings, the apps' memory, the logs and the saved keys? Answer No if you want to reinstall Grillo and find them again.
it.RemoveDataQuestion=Tolgo anche le impostazioni, la memoria delle app, i log e le chiavi salvate di Grillo? Rispondi No se vuoi reinstallare Grillo e ritrovarle.
; The installer's voice (voce.iss). VoiceLanguages: the SAPI language ids (hex) of the voices to try, in order.
en.VoiceLanguages=409 809 c09 1009 1409 1809 4009
it.VoiceLanguages=410 810
en.VoiceChecked=checked
it.VoiceChecked=selezionata
en.VoiceNotChecked=not checked
it.VoiceNotChecked=non selezionata
en.VoiceStart=Installing Grillo, version %1.
it.VoiceStart=Installazione di Grillo, versione %1.
en.VoiceWelcome=Press Enter to go on, Escape to cancel.
it.VoiceWelcome=Premi Invio per andare avanti, Esc per annullare.
en.VoiceInfo=Grillo is a screen reader and a voice assistant. It is installed for your user, without administrator permissions. Press Enter to go on, Escape to cancel.
it.VoiceInfo=Grillo è un lettore di schermo e un assistente vocale. Si installa per il tuo utente, senza permessi di amministratore. Premi Invio per andare avanti, Esc per annullare.
en.VoiceFolder=Install folder: %1. Press Enter to keep it.
it.VoiceFolder=Cartella di installazione: %1. Premi Invio per tenerla.
en.VoiceOptions=Options. %1: check box %2. Down arrow: %3. Space changes the check box, Enter goes on.
it.VoiceOptions=Opzioni. %1: casella %2. Freccia giù: %3. Spazio cambia la casella, Invio va avanti.
en.VoiceReady=All ready. Press Enter to install, Escape to cancel.
it.VoiceReady=Tutto pronto. Premi Invio per installare, Esc per annullare.
en.VoicePreparing=Getting the installation ready.
it.VoicePreparing=Preparo l'installazione.
en.VoiceInstalling=Installing Grillo. It takes a few minutes: I will tell you how far along I am.
it.VoiceInstalling=Sto installando Grillo. Ci vuole qualche minuto: ti dico a che punto sono.
en.VoiceFinished=Grillo is installed. From now on you can start it whenever you want with Control, Alt and G. Press Enter to close. Grillo starts right away if the Start Grillo check box stays checked.
it.VoiceFinished=Grillo è installato. Da adesso lo avvii quando vuoi con Control, Alt e G. Premi Invio per chiudere. Grillo parte subito, se la casella Avvia Grillo resta selezionata.
en.VoiceQuarter=A quarter.
it.VoiceQuarter=Un quarto.
en.VoiceHalf=Halfway.
it.VoiceHalf=A metà.
en.VoiceThreeQuarters=Three quarters.
it.VoiceThreeQuarters=Tre quarti.
en.VoiceCopied=Copy finished. Getting Grillo ready for the first start, one more moment.
it.VoiceCopied=Copia finita. Preparo Grillo per il primo avvio, ancora un momento.
en.VoiceCancel=Do you want to cancel the installation? Yes cancels it, No goes on.
it.VoiceCancel=Vuoi annullare l'installazione? Sì la annulla, No la continua.
en.VoiceUninstall=Uninstalling Grillo. Windows asks for confirmation: Yes removes Grillo, No leaves it.
it.VoiceUninstall=Disinstallazione di Grillo. Windows chiede conferma: Sì toglie Grillo, No lo lascia.
en.VoiceDefaultNo=The answer already chosen is No.
it.VoiceDefaultNo=La risposta già scelta è No.
en.VoiceRemoved=Grillo has been removed from this PC.
it.VoiceRemoved=Grillo è stato tolto da questo PC.

[Tasks]
; The names «avvio» and «desktop» never change: Inno keeps the user's choices by name (compat-contracts 4.3).
; On a reinstall or an update Inno pre-selects what the previous install recorded (UsePreviousTasks). A task the
; previous install did not have would get its default: «desktop» came with 0.1.11, so checkedonce, or an update of
; an older install puts an icon on a desktop that had none. checkedonce: on by default only on a first install;
; with an install already there it is shown unchecked on every upgrade (an existing desktop shortcut
; stays in place, but Inno records the task as deselected). «avvio» keeps no flag:
; every install since 0.1.1 recorded it, and on a first install (also over an old zip install, whose Startup
; shortcut [InstallDelete] removes) Grillo starting at sign-in is the default.
Name: "avvio"; Description: "{cm:TaskStartup}"
Name: "desktop"; Description: "{cm:TaskDesktop}"; Flags: checkedonce

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Excludes: "Install Grillo.cmd,Installa Grillo.cmd"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
; A reinstall starts again from the package: away with the files of an old version and the leftovers of updates.
Type: filesandordirs; Name: "{app}\grillo"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\modelli"
Type: filesandordirs; Name: "{app}\grillo.vecchia"
Type: filesandordirs; Name: "{app}\grillo.guasta"
Type: filesandordirs; Name: "{app}\aggiornamenti"
; The package files of 0.1.x, renamed in 0.2 (README.txt, SOURCE_CODE.txt).
Type: files; Name: "{app}\LEGGIMI.txt"
Type: files; Name: "{app}\CODICE_SORGENTE.txt"
; Whoever installed from the old zip («Installa Grillo.cmd») has a Startup shortcut that runs «-m grillo»: away,
; so the choice of this installation counts (the check box below puts it back, with «-m avvio»).
Type: files; Name: "{userstartup}\Grillo.lnk"
; The Settings and Uninstall shortcuts in both languages (0.1.x and the zip installs had the Italian ones): [Icons]
; then writes those of this installation's language. Inno does not remove shortcuts it no longer lists.
Type: files; Name: "{group}\Impostazioni di Grillo.lnk"
Type: files; Name: "{group}\Disinstalla Grillo.lnk"
Type: files; Name: "{group}\Grillo Settings.lnk"
Type: files; Name: "{group}\Uninstall Grillo.lnk"

[Icons]
; Ctrl+Alt+G starts Grillo from anywhere, like Ctrl+Alt+N for NVDA. Windows reads the key only from shortcuts in the
; Start menu and on the desktop: it is on the Start menu one, which is always there (the desktop icon can be removed).
Name: "{group}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:GrilloComment}"; HotKey: ctrl+alt+g
Name: "{userdesktop}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:DesktopComment}"; Tasks: desktop
Name: "{group}\{cm:SettingsShortcut}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m grillo --settings"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:SettingsComment}"
Name: "{group}\{cm:UninstallShortcut}"; Filename: "{uninstallexe}"; Comment: "{cm:UninstallComment}"
Name: "{userstartup}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:StartupComment}"; Tasks: avvio

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-E -s -m compileall -q -j 0 ""{app}\python\Lib\site-packages"" ""{app}\grillo"""; WorkingDir: "{app}"; StatusMsg: "{cm:PreparingPython}"; Flags: runhidden
Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; Description: "{cm:RunGrillo}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; Shortcuts Inno did not write itself (grillo/installa.py, in Grillo's language, or an earlier install in the
; other language): uninstalling removes both languages' names.
Type: files; Name: "{group}\Impostazioni di Grillo.lnk"
Type: files; Name: "{group}\Disinstalla Grillo.lnk"
Type: files; Name: "{group}\Grillo Settings.lnk"
Type: files; Name: "{group}\Uninstall Grillo.lnk"
Type: files; Name: "{group}\Grillo.lnk"
Type: dirifempty; Name: "{group}"

[Code]
// The installer's voice: which page it is on and what to press, for whoever does not have a screen reader yet.
#include "voce.iss"

// grillo.installa_passi and its flags are compiled into every installer and uninstaller (docs/compat-contracts.md 5.7).
// StopGrillo keeps the Italian --ferma --cartella: before copying, it runs the grillo\ already installed, which may be
// 0.1.x-0.2.1 and know only those. The uninstaller runs a grillo\ at least as new as itself, which knows --clean-data
// --folder; every grillo\ from 0.2.2 on also accepts the Italian spellings, forever.
procedure StopGrillo(Folder: String);
var
  Python: String;
  Code: Integer;
begin
  Python := Folder + '\python\python.exe';
  if FileExists(Python) then
    Exec(Python, '-E -s -m grillo.installa_passi --ferma --cartella "' + Folder + '"', Folder, SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopGrillo(ExpandConstant('{app}'));  // an open Grillo keeps its files in use
  GrilloStopped := True;                // from here, if Grillo was reading, nobody reads: the installer speaks
  Result := '';
end;

procedure InitializeWizard();
begin
  VoiceStart();
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  VoicePage(CurPageID, '{#Version}');
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
begin
  VoiceProgress(CurProgress, MaxProgress);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    VoiceAfterCopy();
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  VoiceCancel();
end;

procedure DeinitializeSetup();
begin
  VoiceWait(5000);  // the last sentence finishes even if the window closes at once
end;

function InitializeUninstall(): Boolean;
begin
  VoiceUninstall();
  Result := True;
end;

// Settings, the apps' memory, logs and keys are removed only by an explicit choice: the default answer is «No»
// (also when silent), so whoever uninstalls to reinstall does not lose their keys. To remove them without
// questions: unins000.exe /VERYSILENT /CLEANDATA=yes (or /PULISCIDATI=si, the old name, which still works)
function WantsDataRemoved(): Boolean;
var
  Question: String;
begin
  if (ExpandConstant('{param:CLEANDATA|no}') = 'yes') or (ExpandConstant('{param:PULISCIDATI|no}') = 'si') then
    Result := True
  else
  begin
    Question := CustomMessage('RemoveDataQuestion');
    VoiceDataQuestion(Question);
    Result := SuppressibleMsgBox(Question, mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Python: String;
  Code: Integer;
begin
  if CurUninstallStep = usDone then
    VoiceRemoved();
  if CurUninstallStep = usUninstall then
  begin
    StopGrillo(ExpandConstant('{app}'));
    GrilloStopped := True;
    if WantsDataRemoved() then
    begin
      Python := ExpandConstant('{app}\python\python.exe');
      if FileExists(Python) then
        Exec(Python, '-E -s -m grillo.installa_passi --clean-data --folder "' + ExpandConstant('{app}') + '"',
             ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
    end;
  end;
end;
