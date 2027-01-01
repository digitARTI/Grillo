; SPDX-License-Identifier: GPL-3.0-or-later
; Copyright (C) 2026 digitARTI
; Grillo's installer (Inno Setup 6). It is built with tools/create_installer.py, which passes:
;   /DVersion=0.2.0   the version (without the «v»)
;   /DSource=...      the package folder made by tools/create_package.py (dist\Grillo)
; Two modes, chosen by themselves (design: reports/2026-12-12-uiaccess-design.md, sections 1, 2, 7, 8 and 10):
; - for the user, without administrator permissions, in %LOCALAPPDATA%\Grillo: the same folder as the updater
;   (docs/updates.md) and the window installer of grillo/installa.py. Always when silent without /ALLUSERS, for
;   standard accounts, and when the person says no to Windows;
; - for all the users, in Program Files, when the account is an administrator: InitializeSetup starts the installer
;   again with /ALLUSERS through Windows' «runas» question. Only there can grillo_lettore.exe have uiAccess (it is
;   signed on this PC by firma_locale.ps1), and sistema.ps1 prepares %PROGRAMDATA%\Grillo and the system task
;   \Grillo\Aggiorna (aggiorna_attivita.xml) that applies the updates the users cannot write in Program Files.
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
; {autopf}\Grillo for all the users, {localappdata}\Grillo for the user (DefaultDir in [Code])
DefaultDirName={code:DefaultDir}
DefaultGroupName=Grillo
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
; /ALLUSERS and /CURRENTUSER on the command line (IT departments, and the relaunch of InitializeSetup); no dialog.
PrivilegesRequiredOverridesAllowed=commandline
; For all the users the desktop and Startup shortcuts are still for the account that installs (design, section 1):
; on purpose, so no warning about user areas.
UsedUserAreasWarning=no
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
; All users only: an administrator puts the previous version back (python -I -m grillo.installa_passi --go-back)
en.GoBackShortcut=Grillo - previous version
it.GoBackShortcut=Grillo - versione precedente
en.GoBackComment=Puts the previous version of Grillo back (an administrator)
it.GoBackComment=Rimette la versione precedente di Grillo (un amministratore)
en.AllUsersFolder=For all the users Grillo is installed only in Program Files, not in %1.
it.AllUsersFolder=Per tutti gli utenti Grillo si installa solo in Programmi, non in %1.
en.StartupComment=Grillo, when you sign in to Windows
it.StartupComment=Grillo, all'accesso a Windows
; [Tasks] labels (the voice says them too, without the «&»)
en.TaskStartup=Start Grillo when you &sign in to Windows
it.TaskStartup=Avvia Grillo all'&accesso a Windows
en.TaskDesktop=Put Grillo on the &desktop
it.TaskDesktop=Metti Grillo sul &desktop
; The assistant and its voices, only at a first install: the megabytes are those of grillo/model_files.py and of the
; Piper voice of the language (tests/test_installer.py checks them), downloaded by Grillo at its first start.
en.TaskAssistant=Add the voice &assistant (downloads about 760 MB at the first start)
it.TaskAssistant=Aggiungi l'assistente &vocale (scarica circa 760 MB al primo avvio)
en.TaskPiper=&Piper voice for the assistant (about 63 MB)
it.TaskPiper=Voce &Piper per l'assistente (circa 63 MB)
en.TaskKokoro=&Kokoro voice for the assistant (about 354 MB)
it.TaskKokoro=Voce &Kokoro per l'assistente (circa 354 MB)
; The first question (scelta_voce.iss): which Windows voice Grillo speaks with.
en.VoiceQuestion=&Which voice should Grillo speak with?
it.VoiceQuestion=&Con quale voce deve parlare Grillo?
en.VoiceTry=&Try the voice
it.VoiceTry=&Prova la voce
en.VoiceHelp=The up and down arrows choose a voice, and each one says its name. Enter goes on with the chosen voice, Escape cancels the installation.
it.VoiceHelp=Le frecce su e giù scelgono una voce, e ognuna dice il suo nome. Invio va avanti con la voce scelta, Esc annulla l'installazione.
en.VoiceSample=This is how Grillo will speak.
it.VoiceSample=Così parlerà Grillo.
en.VoiceFamilyOnecore=Windows
it.VoiceFamilyOnecore=Windows
en.VoiceFamilySapi5=SAPI5
it.VoiceFamilySapi5=SAPI5
en.VoiceFamilyOther=SAPI5, another program
it.VoiceFamilyOther=SAPI5, altro programma
en.VoiceNoneInLanguage=There is no English voice on this PC: you can go on with one of the others.
it.VoiceNoneInLanguage=Su questo PC non c'è una voce italiana: puoi andare avanti con una delle altre.
en.VoiceOnly32Bit=Grillo cannot use these voices, made only for 32-bit programs: %1.
it.VoiceOnly32Bit=Grillo non può usare queste voci, fatte solo per programmi a 32 bit: %1.
; The name Windows shows among its assistive technologies
en.ATDescription=Grillo screen reader
it.ATDescription=Lettore di schermo Grillo
; [Run]
en.PreparingPython=Getting Python ready for the first start...
it.PreparingPython=Preparo Python per il primo avvio...
en.RunGrillo=&Start Grillo
it.RunGrillo=&Avvia Grillo
; Uninstalling
en.RemoveDataQuestion=Also remove Grillo's settings, the apps' memory, the logs and the saved keys? Answer No if you want to reinstall Grillo and find them again.
it.RemoveDataQuestion=Tolgo anche le impostazioni, la memoria delle app, i diari e le chiavi salvate di Grillo? Rispondi No se vuoi reinstallare Grillo e ritrovarle.
; The installer's voice (voce.iss). VoiceLanguages: the SAPI language ids (hex) of the voices to try, in order.
en.VoiceLanguages=409 809 c09 1009 1409 1809 4009
it.VoiceLanguages=410 810
en.VoiceChecked=checked
it.VoiceChecked=selezionata
en.VoiceNotChecked=not checked
it.VoiceNotChecked=non selezionata
en.VoiceStart=Installing Grillo, version %1.
it.VoiceStart=Installazione di Grillo, versione %1.
; The «.» of the version, in words (SpokenVersion).
en.VoicePoint=point
it.VoicePoint=punto
en.VoiceWelcome=Press Enter to go on, Escape to cancel.
it.VoiceWelcome=Premi Invio per andare avanti, Esc per annullare.
en.VoiceInfo=Grillo is a screen reader and a voice assistant. It is installed for your user, without administrator permissions. Press Enter to go on, Escape to cancel.
it.VoiceInfo=Grillo è un lettore di schermo e un assistente vocale. Si installa per il tuo utente, senza permessi di amministratore. Premi Invio per andare avanti, Esc per annullare.
en.VoiceInfoAllUsers=Grillo is a screen reader and a voice assistant. It is installed for all the users of this PC, so it can also read the apps started as administrator. Press Enter to go on, Escape to cancel.
it.VoiceInfoAllUsers=Grillo è un lettore di schermo e un assistente vocale. Si installa per tutti gli utenti del PC, così legge anche le app avviate come amministratore. Premi Invio per andare avanti, Esc per annullare.
; Said before Windows asks (the UAC window is on the secure desktop: no voice of ours can read it). Alt+Y / Alt+S:
; the «Yes» / «Sì» button of that window, in the Windows language. Who hears Italian has Windows in Italian; who hears
; English may have it in any other language, where the letter is another one.
en.VoiceAskAdmin=Your account is an administrator: I install Grillo for all the users of this PC, so it can also read the apps started as administrator. Windows now asks for permission in a window I cannot read: press Alt and Y to say yes, or Escape to say no. If Windows is not in English, instead of Y press the first letter of yes in its language.
it.VoiceAskAdmin=Il tuo account è amministratore: installo Grillo per tutti gli utenti del PC, così legge anche le app avviate come amministratore. Ora Windows chiede il permesso in una finestra che non posso leggere: premi Alt e S per dire sì, oppure Esc per dire no.
en.StaysAllUsers=Grillo is installed for all the users of this PC: only an administrator can update it. Nothing was changed.
it.StaysAllUsers=Grillo è installato per tutti gli utenti di questo PC: solo un amministratore può aggiornarlo. Non è cambiato niente.
en.VoiceStaysPerUser=Grillo is installed for your user only: it will not read the apps started as administrator.
it.VoiceStaysPerUser=Grillo si installa solo per il tuo utente: non leggerà le app avviate come amministratore.
en.VoiceFolder=Install folder: %1. Press Enter to keep it.
it.VoiceFolder=Cartella di installazione: %1. Premi Invio per tenerla.
en.VoiceOptions=Options, %1 check boxes. %2The arrows move among them, Space changes a check box, Enter goes on.
it.VoiceOptions=Opzioni, %1 caselle. %2Le frecce si spostano tra le caselle, Spazio cambia una casella, Invio va avanti.
en.VoiceBox=%1: check box %2.
it.VoiceBox=%1: casella %2.
en.VoiceReady=All ready. Press Enter to install, Escape to cancel.
it.VoiceReady=Tutto pronto. Premi Invio per installare, Esc per annullare.
en.VoicePreparing=Getting the installation ready.
it.VoicePreparing=Preparo l'installazione.
en.VoiceInstalling=Installing Grillo. It takes a few minutes: I will tell you how far along I am.
it.VoiceInstalling=Sto installando Grillo. Ci vuole qualche minuto: ti dico a che punto sono.
en.VoiceFinished=Grillo is installed. From now on you can start it whenever you want with Control, Alt and G. If you have trouble reading an app, try restarting Grillo as administrator. Press Enter to close. Grillo starts right away if the Start Grillo check box stays checked.
it.VoiceFinished=Grillo è installato. Da adesso lo avvii quando vuoi con Control, Alt e G. Se hai problemi a leggere un programma, prova a riavviare Grillo come amministratore. Premi Invio per chiudere. Grillo parte subito, se la casella Avvia Grillo resta selezionata.
; All users: %1 is a space and VoiceStartsNow when the installer that asked Windows starts Grillo after this one closes.
en.VoiceFinishedAllUsers=Grillo is installed for all the users of this PC. From now on you can start it whenever you want with Control, Alt and G. If you have trouble reading an app, try restarting Grillo as administrator. Press Enter to close.%1
it.VoiceFinishedAllUsers=Grillo è installato per tutti gli utenti del PC. Da adesso lo avvii quando vuoi con Control, Alt e G. Se hai problemi a leggere un programma, prova a riavviare Grillo come amministratore. Premi Invio per chiudere.%1
en.VoiceStartsNow=Then Grillo starts.
it.VoiceStartsNow=Poi Grillo parte.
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
en.VoiceDataStays=Personal data of each user stays in their folders.
it.VoiceDataStays=I dati personali di ogni utente restano nelle loro cartelle.

[Tasks]
; The names «avvio» and «desktop» never change: Inno keeps the user's choices by name (compat-contracts 4.3).
; On a reinstall or an update Inno pre-selects what the previous install recorded (UsePreviousTasks). A task the
; previous install did not have would get its default: «desktop» came with 0.1.11, so checkedonce, or an update of
; an older install puts an icon on a desktop that had none. checkedonce: on by default only on a first install;
; with an install already there it is shown unchecked on every upgrade (an existing desktop shortcut
; stays in place, but Inno records the task as deselected). «avvio» keeps no flag:
; every install since 0.1.1 recorded it, and on a first install (also over an old zip install, whose Startup
; shortcut [InstallDelete] removes) Grillo starting at sign-in is the default.
; For all the users they are for the account that installs, and not at all when silent (an IT department installs
; for everyone, not for its own account).
Name: "avvio"; Description: "{cm:TaskStartup}"; Check: ForWhoInstalls
Name: "desktop"; Description: "{cm:TaskDesktop}"; Flags: checkedonce; Check: ForWhoInstalls
; The assistant and its voices (design 2026-12-15, «L'installatore»), off by default: the package has no models, and
; Grillo downloads them at its first start only if they are asked for here. Only at a first install (FirstInstall):
; whoever has Grillo changes them in the settings, and an update never touches them. A voice turns the assistant on;
; the assistant turns no voice on (dontinheritcheck) and can be checked alone (checkablealone: without it Inno unchecks
; a box whose boxes below are all unchecked); turning it off turns them off. When silent they are off, and
; /MERGETASKS="assistente,assistente\kokoro" turns them on. They reach Grillo through scelte-installazione.json
; (WriteChoices): for all the users the elevated copy gives them back in its exit code.
Name: "assistente"; Description: "{cm:TaskAssistant}"; Flags: unchecked checkablealone; Check: FirstInstall and ForWhoInstalls
Name: "assistente\piper"; Description: "{cm:TaskPiper}"; Flags: unchecked dontinheritcheck; Check: FirstInstall and ForWhoInstalls
Name: "assistente\kokoro"; Description: "{cm:TaskKokoro}"; Flags: unchecked dontinheritcheck; Check: FirstInstall and ForWhoInstalls

[Files]
; First what [Code] takes during the setup (ExtractTemporaryFile): with SolidCompression Inno decompresses everything
; before the file it is asked for, and after the package the voice window waited 15 s in silence. The package then
; starts a new solid block (solidbreak), so taking these never decompresses any of it.
; The helper of the first question (scelta_voce.iss).
Source: "voci.ps1"; Flags: dontcopy
Source: "{#Source}\*"; DestDir: "{app}"; Excludes: "Install Grillo.cmd,Installa Grillo.cmd"; Flags: recursesubdirs createallsubdirs ignoreversion solidbreak
; All users: what runs elevated at install and uninstall, in Program Files where only the administrators write.
Source: "firma_locale.ps1"; DestDir: "{app}\installatore"; Flags: ignoreversion; Check: IsAdminInstallMode
Source: "sistema.ps1"; DestDir: "{app}\installatore"; Flags: ignoreversion; Check: IsAdminInstallMode
Source: "aggiorna_attivita.xml"; DestDir: "{app}\installatore"; Flags: ignoreversion; Check: IsAdminInstallMode

[InstallDelete]
; A reinstall starts again from the package: away with the files of an old version and the leftovers of updates.
; Never {app}\modelli: the package has no models any more, and those there (downloaded, or of an older package) stay.
Type: filesandordirs; Name: "{app}\grillo"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\grillo.vecchia"
Type: filesandordirs; Name: "{app}\grillo.guasta"
Type: filesandordirs; Name: "{app}\aggiornamenti"
Type: filesandordirs; Name: "{app}\installatore"
; The mark of the all-users install: [Code] writes it again, only for all the users.
Type: files; Name: "{app}\all-users.json"
; The package files of 0.1.x, renamed in 0.2 (README.txt, SOURCE_CODE.txt).
Type: files; Name: "{app}\LEGGIMI.txt"
Type: files; Name: "{app}\CODICE_SORGENTE.txt"
; Whoever installed from the old zip («Installa Grillo.cmd») has a Startup shortcut that runs «-m grillo»: away,
; so the choice of this installation counts (the check box below puts it back, with «-m avvio»).
; Never for all the users: that installer is elevated and does not touch the profile (the one that asked Windows
; does it, as the user).
Type: files; Name: "{userstartup}\Grillo.lnk"; Check: not IsAdminInstallMode
; The Settings and Uninstall shortcuts in both languages (0.1.x and the zip installs had the Italian ones): [Icons]
; then writes those of this installation's language. Inno does not remove shortcuts it no longer lists.
Type: files; Name: "{group}\Impostazioni di Grillo.lnk"
Type: files; Name: "{group}\Disinstalla Grillo.lnk"
Type: files; Name: "{group}\Grillo Settings.lnk"
Type: files; Name: "{group}\Uninstall Grillo.lnk"
Type: files; Name: "{group}\Grillo - versione precedente.lnk"
Type: files; Name: "{group}\Grillo - previous version.lnk"

[Icons]
; Ctrl+Alt+G starts Grillo from anywhere, like Ctrl+Alt+N for NVDA. Windows reads the key only from shortcuts in the
; Start menu and on the desktop: it is on the Start menu one, which is always there (the desktop icon can be removed).
Name: "{group}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:GrilloComment}"; HotKey: ctrl+alt+g
Name: "{userdesktop}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:DesktopComment}"; Tasks: desktop; Check: not IsAdminInstallMode
Name: "{group}\{cm:SettingsShortcut}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m grillo --settings"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:SettingsComment}"
Name: "{group}\{cm:UninstallShortcut}"; Filename: "{uninstallexe}"; Comment: "{cm:UninstallComment}"
; All users: back to the previous version, elevated (sistema.ps1 marks the .lnk «Run as administrator», see
; AllUsersSteps): the code of Program Files, isolated (-I), never what the user can write.
Name: "{group}\{cm:GoBackShortcut}"; Filename: "{app}\python\python.exe"; Parameters: "-I -m grillo.installa_passi --go-back --folder ""{app}"""; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:GoBackComment}"; Check: IsAdminInstallMode
Name: "{userstartup}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "{cm:StartupComment}"; Tasks: avvio; Check: not IsAdminInstallMode

[Registry]
; Windows reads this key to start Grillo on the secure desktop (the UAC prompt), as it does for NVDA. Only for all the
; users in Program Files\Grillo (HKLM, AllUsersInProgramFiles): the copy it starts runs as SYSTEM, and its launcher
; (132) and its Python code (143) refuse to start unless their folder is one only administrators can write. Gone with the uninstall (uninsdeletekey on the first line). No line for the per-user install.
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: string; ValueName: "ApplicationName"; ValueData: "Grillo"; Flags: uninsdeletekey; Check: AllUsersInProgramFiles
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: string; ValueName: "Description"; ValueData: "{cm:ATDescription}"; Check: AllUsersInProgramFiles
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: string; ValueName: "Profile"; ValueData: "<HCIModel><Accommodation type=""severe vision"" /></HCIModel>"; Check: AllUsersInProgramFiles
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: string; ValueName: "SimpleProfile"; ValueData: "screenreader"; Check: AllUsersInProgramFiles
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: string; ValueName: "ATExe"; ValueData: "grillo_protetto.exe"; Check: AllUsersInProgramFiles
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: string; ValueName: "StartExe"; ValueData: "{app}\python\grillo_protetto.exe"; Check: AllUsersInProgramFiles
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: string; ValueName: "StartParams"; ValueData: "--secure-desktop"; Check: AllUsersInProgramFiles
Root: HKLM64; Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"; ValueType: dword; ValueName: "TerminateOnDesktopSwitch"; ValueData: "0"; Check: AllUsersInProgramFiles

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-E -s -m compileall -q -j 0 ""{app}\python\Lib\site-packages"" ""{app}\grillo"""; WorkingDir: "{app}"; StatusMsg: "{cm:PreparingPython}"; Flags: runhidden
; Not for all the users: this installer runs as an administrator, and Grillo would too. The installer that asked
; Windows (InitializeSetup) starts it as the user once this one closes.
Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; Description: "{cm:RunGrillo}"; Flags: nowait postinstall skipifsilent; Check: not IsAdminInstallMode

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; Shortcuts Inno did not write itself (grillo/installa.py, in Grillo's language, or an earlier install in the
; other language): uninstalling removes both languages' names.
Type: files; Name: "{group}\Impostazioni di Grillo.lnk"
Type: files; Name: "{group}\Disinstalla Grillo.lnk"
Type: files; Name: "{group}\Grillo Settings.lnk"
Type: files; Name: "{group}\Uninstall Grillo.lnk"
Type: files; Name: "{group}\Grillo.lnk"
Type: files; Name: "{group}\Grillo - versione precedente.lnk"
Type: files; Name: "{group}\Grillo - previous version.lnk"
Type: dirifempty; Name: "{group}"

[Code]
// The installer's voice: which page it is on and what to press, for whoever does not have a screen reader yet.
#include "voce.iss"
// The first question of a first install, the voice, and the file of the choices.
#include "scelta_voce.iss"

var
  FirstTime: Boolean;  // a first install (DetectFirstInstall, once, in InitializeSetup)

const
  // Where Windows lists an install of this AppId: HKCU for the user, HKLM (64-bit view) for all the users.
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{21765D78-E765-48B9-B046-B7F8FE818924}_is1';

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

// --- the two modes ----------------------------------------------------------------------------------------------------

function DefaultDir(Param: String): String;
begin
  if IsAdminInstallMode then
    Result := ExpandConstant('{autopf}\Grillo')
  else
    Result := ExpandConstant('{localappdata}\Grillo');
end;

// The installer that started this one waits to work in the user's profile. /RELAUNCHED=no: it was started elevated, so
// it will make no shortcut and will not start Grillo.
function Relaunched(): Boolean;
begin
  Result := ExpandConstant('{param:RELAUNCHED|no}') = 'yes';
end;

// Start at sign-in and the desktop icon, for the account that installs. For all the users they are asked only when the
// installer that asked Windows is waiting: it makes them, as the user (GetCustomSetupExitCode tells it the choice).
// An install for all the users started elevated by itself (an IT department) touches no profile, so it has neither.
function ForWhoInstalls(): Boolean;
begin
  Result := (not IsAdminInstallMode) or Relaunched();
end;

// A command line parameter, whatever its case.
function HasParam(Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

// The parameters of this installer, for the relaunch: without those of the Inno loader and of the mode.
function RelaunchParams(): String;
var
  I: Integer;
  P, U: String;
begin
  Result := '';
  for I := 1 to ParamCount do
  begin
    P := ParamStr(I);
    U := Uppercase(P);
    if not ((Pos('/SL5=', U) = 1) or (Pos('/SPAWNWND=', U) = 1) or (Pos('/NOTIFYWND=', U) = 1)
            or (Pos('/DEBUGWND=', U) = 1) or (U = '/ALLUSERS') or (U = '/CURRENTUSER') or (Pos('/RELAUNCHED', U) = 1)
            or (Pos('/FIRST', U) = 1)) then
    begin
      if Pos(' ', P) > 0 then
        P := '"' + P + '"';
      Result := Result + ' ' + P;
    end;
  end;
  // The elevated copy does not look in the profile: it learns from here whether this is a first install.
  if FirstTime then
    Result := Result + ' /FIRST=yes';
end;

// The account is in the Administrators group (S-1-5-32-544), also when UAC splits its token and the group is there
// for deny only: whoami lists it either way, by SID, whatever the Windows language.
function InAdministrators(): Boolean;
var
  Groups: AnsiString;
  Listing: String;
  Code: Integer;
begin
  Result := False;
  Listing := ExpandConstant('{tmp}\gruppi.csv');
  if Exec(ExpandConstant('{cmd}'), '/C ""' + ExpandConstant('{sys}\whoami.exe') + '" /groups /fo csv /nh > "' + Listing + '""',
          '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0) and LoadStringFromFile(Listing, Groups) then
    Result := Pos('S-1-5-32-544', Groups) > 0;
  DeleteFile(Listing);
end;

function PerUserDir(): String;
begin
  Result := ExpandConstant('{localappdata}\Grillo');
end;

// A per-user install of this user (the one for all the users replaces it).
function PerUserInstalled(): Boolean;
begin
  Result := FileExists(PerUserDir() + '\grillo\installa.py') and FileExists(PerUserDir() + '\python\pythonw.exe');
end;

// The folder of the all-users install, if there is one ('' otherwise).
function AllUsersDir(): String;
var
  Dir: String;
begin
  Result := '';
  if RegQueryStringValue(HKLM64, UninstallKey, 'InstallLocation', Dir) then
  begin
    Dir := RemoveBackslashUnlessRoot(Dir);
    if FileExists(Dir + '\all-users.json') then
      Result := Dir;
  end;
end;

// No Grillo here yet, for this account or for all the users (an old zip install too): only then the voice question
// and the assistant's boxes. The elevated copy reads nothing of the profile: the installer that asked Windows tells it
// with /FIRST=yes (RelaunchParams).
function DetectFirstInstall(): Boolean;
begin
  if IsAdminInstallMode then
    Result := Relaunched() and (ExpandConstant('{param:FIRST|no}') = 'yes') and (AllUsersDir() = '')
              and not RegKeyExists(HKLM64, UninstallKey)
  else
    Result := not PerUserInstalled() and not RegKeyExists(HKCU, UninstallKey) and (AllUsersDir() = '')
              and not RegKeyExists(HKLM64, UninstallKey);
end;

// The Check of the assistant's boxes: decided before any file changes, so the end of the install sees the same answer.
function FirstInstall(): Boolean;
begin
  Result := FirstTime;
end;

// The desktop and Startup shortcuts the person chose in the all-users installer (Choice: 1 Startup, 2 desktop), made
// as the user. The uninstall for all the users is elevated and leaves them (docs: they point nowhere afterwards).
procedure MakeUserShortcuts(Folder: String; Choice: Integer);
var
  Python, Icon: String;
begin
  Python := Folder + '\python\pythonw.exe';
  Icon := Folder + '\grillo\risorse\grillo.ico';
  // A folder that cannot be reached (a desktop redirected to a network share that is not there) stops neither the
  // other shortcut nor the start of Grillo.
  if Choice and 1 <> 0 then
    try
      CreateShellLink(ExpandConstant('{userstartup}\Grillo.lnk'), CustomMessage('StartupComment'), Python,
                      '-E -s -m avvio', Folder, Icon, 0, SW_SHOWNORMAL);
    except
      Log('Startup shortcut not made: ' + GetExceptionMessage);
    end;
  if Choice and 2 <> 0 then
    try
      CreateShellLink(ExpandConstant('{userdesktop}\Grillo.lnk'), CustomMessage('DesktopComment'), Python,
                      '-E -s -m avvio', Folder, Icon, 0, SW_SHOWNORMAL);
    except
      Log('Desktop shortcut not made: ' + GetExceptionMessage);
    end;
end;

procedure StartGrillo(Folder: String);
var
  Code: Integer;
begin
  if FileExists(Folder + '\python\pythonw.exe') then
    Exec(Folder + '\python\pythonw.exe', '-E -s -m avvio', Folder, SW_SHOWNORMAL, ewNoWait, Code);
end;

// The per-user install, removed by the installer that asked Windows, as the user and never as an administrator (an
// administrator deleting in a folder the user can change could be led elsewhere by a junction). The program goes;
// memoria, logs, overlay.ini and aggiornamenti stay, and so do the assistant's models (modelli\whisper, classificatore,
// decisore, kokoro): for all the users the assistant finds them in the same place, %LOCALAPPDATA%\Grillo\modelli, its
// data folder. The Piper voices go: AllUsersSteps copied them to the install.
procedure RemovePerUserInstall(Dir: String);
var
  Find: TFindRec;
begin
  DelTree(Dir + '\grillo', True, True, True);
  DelTree(Dir + '\grillo.vecchia', True, True, True);
  DelTree(Dir + '\grillo.guasta', True, True, True);
  DelTree(Dir + '\grillo.nuova', True, True, True);
  DelTree(Dir + '\python', True, True, True);
  DelTree(Dir + '\nativo', True, True, True);
  if FindFirst(Dir + '\modelli\*', Find) then
  try
    repeat
      if (Find.Name <> '.') and (Find.Name <> '..') and (CompareText(Find.Name, 'whisper') <> 0)
         and (CompareText(Find.Name, 'classificatore') <> 0) and (CompareText(Find.Name, 'decisore') <> 0)
         and (CompareText(Find.Name, 'kokoro') <> 0) then
      begin
        if Find.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0 then
          DelTree(Dir + '\modelli\' + Find.Name, True, True, True)
        else
          DeleteFile(Dir + '\modelli\' + Find.Name);
      end;
    until not FindNext(Find);
  finally
    FindClose(Find);
  end;
  RemoveDir(Dir + '\modelli');
  DeleteFile(Dir + '\avvio.py');
  // The package's files (and those of 0.1.x). .env stays: it may hold what the user wrote there.
  DeleteFile(Dir + '\README.txt');
  DeleteFile(Dir + '\LEGGIMI.txt');
  DeleteFile(Dir + '\SOURCE_CODE.txt');
  DeleteFile(Dir + '\CODICE_SORGENTE.txt');
  DeleteFile(Dir + '\LICENSE');
  DeleteFile(Dir + '\THIRD_PARTY.md');
  DeleteFile(Dir + '\modelli.sha256');
  DeleteFile(Dir + '\policies.json');
  DeleteFile(Dir + '\Install Grillo.cmd');
  DeleteFile(Dir + '\Installa Grillo.cmd');
  if FindFirst(Dir + '\unins*', Find) then
  try
    repeat
      DeleteFile(Dir + '\' + Find.Name);
    until not FindNext(Find);
  finally
    FindClose(Find);
  end;
  RegDeleteKeyIncludingSubkeys(HKCU, UninstallKey);
  Log('The per-user install in ' + Dir + ' is removed; memoria, logs, overlay.ini, aggiornamenti and the assistant''s models stay.');
end;

// The shortcuts of this account's per-user install (the same names: Ctrl+Alt+G must start one Grillo only), removed
// as the user by the installer that asked Windows.
procedure RemovePerUserShortcuts();
var
  Group: String;
begin
  DeleteFile(ExpandConstant('{userdesktop}\Grillo.lnk'));
  DeleteFile(ExpandConstant('{userstartup}\Grillo.lnk'));
  Group := ExpandConstant('{userprograms}\Grillo');
  DeleteFile(Group + '\Grillo.lnk');
  DeleteFile(Group + '\Grillo Settings.lnk');
  DeleteFile(Group + '\Impostazioni di Grillo.lnk');
  DeleteFile(Group + '\Uninstall Grillo.lnk');
  DeleteFile(Group + '\Disinstalla Grillo.lnk');
  RemoveDir(Group);
end;

type
  TShellExecuteInfo = record
    cbSize, fMask: DWORD;
    Wnd: HWND;
    lpVerb, lpFile, lpParameters, lpDirectory: String;
    nShow: Integer;
    hInstApp: THandle;
    lpIDList: DWORD;
    lpClass: String;
    hkeyClass: THandle;
    dwHotKey: DWORD;
    hMonitor, hProcess: THandle;
  end;

function ShellExecuteEx(var Info: TShellExecuteInfo): BOOL; external 'ShellExecuteExW@shell32.dll stdcall setuponly';
function WaitForSingleObject(Handle: THandle; Milliseconds: DWORD): DWORD; external 'WaitForSingleObject@kernel32.dll stdcall setuponly';
function GetExitCodeProcess(Handle: THandle; var Code: DWORD): BOOL; external 'GetExitCodeProcess@kernel32.dll stdcall setuponly';
function CloseHandle(Handle: THandle): BOOL; external 'CloseHandle@kernel32.dll stdcall setuponly';

// This same installer again, through Windows' question. Not with ShellExec: Inno refuses to start {srcexe} with it
// (error 5, and Windows asks nothing). True and the exit code, or False and the Windows error (1223: the user said no).
function RunAgainAsAdmin(Params: String; var Code: Integer): Boolean;
var
  Info: TShellExecuteInfo;
  Ended: DWORD;
begin
  Info.cbSize := SizeOf(Info);
  Info.fMask := $00000040 or $00000400;  // SEE_MASK_NOCLOSEPROCESS, SEE_MASK_FLAG_NO_UI
  Info.lpVerb := 'runas';
  Info.lpFile := ExpandConstant('{srcexe}');
  Info.lpParameters := Params;
  Info.nShow := SW_SHOWNORMAL;
  Result := ShellExecuteEx(Info);
  Code := DLLGetLastError;
  if not Result then
    Exit;
  Code := -1;
  if Info.hProcess = 0 then
    Exit;
  WaitForSingleObject(Info.hProcess, $FFFFFFFF);
  if GetExitCodeProcess(Info.hProcess, Ended) then
    Code := Ended;
  CloseHandle(Info.hProcess);
end;

var
  ComeBack: Boolean;  // InitializeSetup stopped the per-user Grillo: if nothing is installed, it starts again

// First, at a first install that is not silent and not elevated (also with /CURRENTUSER): the voice Grillo speaks with
// (scelta_voce.iss), before Windows' question, so the window is the same in both modes. Cancelling it ends the setup.
// Then: not elevated, interactive, not /CURRENTUSER, and the account is an administrator: the installer starts again with
// /ALLUSERS through Windows' «runas» question, said by the voice first. If it starts, this one waits for it and
// closes: it then removes the per-user install (as the user) and starts Grillo for all the users. If Windows says no or
// fails, the install goes on for the user, and the voice says what that means.
function InitializeSetup(): Boolean;
var
  Code: Integer;
  Elevated, Stopped: Boolean;
  Waiting: String;
begin
  Result := True;
  FirstTime := DetectFirstInstall();
  Log(Format('First install: %d', [Ord(FirstTime)]));
  // Started elevated, nobody would hear the answer as the user: Grillo's guide asks it at the first start.
  if FirstInstall() and not WizardSilent and not IsAdminInstallMode and not IsAdmin then
    if not AskTheVoice() then
    begin
      Result := False;
      Exit;
    end;
  if IsAdminInstallMode or WizardSilent or HasParam('/CURRENTUSER') or not InAdministrators() then
    Exit;
  // Started as an administrator already: nothing of the user's install is run or removed by this one.
  Elevated := IsAdmin;
  Stopped := False;
  if PerUserInstalled() and not Elevated then
  begin
    StopGrillo(PerUserDir());  // Grillo cannot read Windows' question: the installer's voice says it
    GrilloStopped := True;
    Stopped := True;
  end;
  if Elevated then
    Waiting := 'no'  // and Windows asks nothing: nothing to announce
  else
  begin
    Waiting := 'yes';
    VoiceAskAdmin();
  end;
  if RunAgainAsAdmin('/ALLUSERS /RELAUNCHED=' + Waiting + RelaunchParams(), Code) then
  begin
    Log(Format('The all-users installer ended with %d', [Code]));
    if Elevated then
      Log('Started elevated: the profile is not touched (no per-user removal, no shortcuts)')
    // 100 + the boxes (GetCustomSetupExitCode): the install for all the users is done.
    else if (Code >= 100) and (Code <= 131) and (AllUsersDir() <> '') then
    begin
      RemovePerUserShortcuts();
      if PerUserInstalled() then
        RemovePerUserInstall(PerUserDir());
      MakeUserShortcuts(AllUsersDir(), Code - 100);
      // As the user, before Grillo starts: the elevated copy did not touch the profile.
      if FirstInstall() then
        WriteChoices(((Code - 100) and 4) <> 0, ((Code - 100) and 8) <> 0, ((Code - 100) and 16) <> 0);
      StartGrillo(AllUsersDir());
    end
    else if Stopped then
      StartGrillo(PerUserDir());  // nothing was installed: the reader comes back
    Result := False;
  end
  else if AllUsersDir() <> '' then
  begin
    // A second install, for the user only, next to the one for all the users would be no update.
    Log(Format('No install for all the users (%d), and there is already one: nothing is done', [Code]));
    if Stopped then
      StartGrillo(PerUserDir());
    SuppressibleMsgBox(CustomMessage('StaysAllUsers'), mbInformation, MB_OK, IDOK);
    Result := False;
  end
  else
  begin
    ComeBack := Stopped;
    Log(Format('No install for all the users (%d): for the user', [Code]));
    VoiceNote := CustomMessage('VoiceStaysPerUser');
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  // For all the users the folder is Program Files: there only can uiAccess work, and only there is it protected.
  Result := (PageID = wpSelectDir) and IsAdminInstallMode;
  // Started elevated by someone else (an IT, «Run as administrator»): the per-user options (desktop, start at sign-in)
  // would be applied by nobody, since this instance does not touch any profile. Their tasks are hidden too.
  if (PageID = wpSelectTasks) and not ForWhoInstalls() then
    Result := True;
end;

// For all the users, in Program Files\Grillo: the only folder accepted (PrepareToInstall), and the only one where the
// ATs key may point. Elsewhere (/DIR=C:\Grillo inherits Modify for the users) whoever replaced python312.dll would be
// SYSTEM on the next prompt: each [Registry] line of the key checks it again.
function AllUsersInProgramFiles(): Boolean;
begin
  Result := IsAdminInstallMode and (CompareText(RemoveBackslashUnlessRoot(ExpandConstant('{app}')), ExpandConstant('{commonpf64}\Grillo')) = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  App: String;
begin
  App := ExpandConstant('{app}');
  if IsAdminInstallMode and not AllUsersInProgramFiles() then
  begin
    Result := FmtMessage(CustomMessage('AllUsersFolder'), [App]);
    Exit;
  end;
  ComeBack := False;  // from here the files change: the end of the install starts Grillo
  StopGrillo(App);  // an open Grillo keeps its files in use
  GrilloStopped := True;                // from here, if Grillo was reading, nobody reads: the installer speaks
  Result := '';
end;

// --- what the all-users install does outside its files ----------------------------------------------------------------

// A script of {app}\installatore, elevated, with Windows' PowerShell (64-bit). Its log lines go to this installer's log
// and, when installing, to {app}\installatore\installazione.log. The exit code (0: done).
function RunScript(Script, Params: String): Integer;
var
  Diary: String;
  Lines: TArrayOfString;
  I, Code: Integer;
begin
  // In Program Files, not in {tmp}: the TEMP of an elevated installer is in the user's profile.
  Diary := ExpandConstant('{app}\installatore\' + Script + '.log');
  if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
          '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installatore\' + Script) + '" '
          + Params + ' -Diario "' + Diary + '"', ExpandConstant('{app}\installatore'), SW_HIDE, ewWaitUntilTerminated, Code) then
    Result := Code
  else
    Result := -1;
  Log(Format('%s %s: %d', [Script, Params, Result]));
  if LoadStringsFromFile(Diary, Lines) then
  begin
    for I := 0 to GetArrayLength(Lines) - 1 do
      Log(Lines[I]);
    if not IsUninstaller then
      SaveStringsToFile(ExpandConstant('{app}\installatore\installazione.log'), Lines, True);
  end;
  DeleteFile(Diary);
end;

// After the copy, for all the users: the mark, the voices of the per-user install, the local signature of the launcher
// (firma_locale.ps1) and %PROGRAMDATA%\Grillo, the system task and the go-back shortcut (sistema.ps1). A step that
// fails does not stop the install: Grillo then works as for the user, without uiAccess, and the log says why.
procedure AllUsersSteps();
var
  App, Voices: String;
  Code: Integer;
begin
  App := ExpandConstant('{app}');
  Voices := PerUserDir() + '\modelli\piper';
  if not SaveStringToFile(App + '\all-users.json', '{}' + #13#10, False) then
    Log('all-users.json NOT written');
  if PerUserInstalled() then
  begin
    // The Python of Program Files, isolated (-I), checks every voice against the catalog of the installed code.
    if Exec(App + '\python\python.exe', '-I -m grillo.installa_passi --copy-voices "' + Voices + '" --folder "' + App + '"',
            App, SW_HIDE, ewWaitUntilTerminated, Code) then
      Log(Format('Voices of the per-user install: %d', [Code]))
    else
      Log('Voices of the per-user install: not started');
  end;
  if RunScript('firma_locale.ps1', '-Azione Firma -Cartella "' + App + '"') <> 0 then
    Log('The launcher is not signed: Grillo will not read the apps started as administrator');
  if RunScript('sistema.ps1', '-Azione Prepara -Cartella "' + App + '" -Collegamento "'
               + ExpandConstant('{group}\') + CustomMessage('GoBackShortcut') + '.lnk"') <> 0 then
    Log('The system folders or task are not ready: updates will not be applied for all the users');
end;

procedure InitializeWizard();
begin
  // Started by another installer (yes or no): it has closed Grillo, or a Grillo that is not elevated cannot read this
  // elevated window. From the first page the voice speaks.
  if ExpandConstant('{param:RELAUNCHED|}') <> '' then
    GrilloStopped := True;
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
  begin
    VoiceAfterCopy();
    if IsAdminInstallMode then
      AllUsersSteps();
    // For the user, after a first install that went well (and before the «Start Grillo» of the last page). Silent and
    // with no box asked, nothing: the settings of an account that already had Grillo stay as they are.
    if (not IsAdminInstallMode) and FirstInstall() and ((not WizardSilent) or WizardIsTaskSelected('assistente')
       or WizardIsTaskSelected('assistente\piper') or WizardIsTaskSelected('assistente\kokoro')) then
      WriteChoices(WizardIsTaskSelected('assistente'), WizardIsTaskSelected('assistente\piper'),
                   WizardIsTaskSelected('assistente\kokoro'));
  end;
end;

// The installer that asked Windows waits for this one: 100 + 1 if Grillo starts at sign-in, + 2 for the desktop, + 4 for
// the assistant, + 8 for its Piper voice, + 16 for Kokoro (100 to 131). It makes those shortcuts and writes the choices
// file as the user (InitializeSetup). Inno asks for this code only when the install ended well.
function GetCustomSetupExitCode(): Integer;
begin
  Result := 0;
  if IsAdminInstallMode and Relaunched() then
  begin
    Result := 100;
    if WizardIsTaskSelected('avvio') then
      Result := Result + 1;
    if WizardIsTaskSelected('desktop') then
      Result := Result + 2;
    if WizardIsTaskSelected('assistente') then
      Result := Result + 4;
    if WizardIsTaskSelected('assistente\piper') then
      Result := Result + 8;
    if WizardIsTaskSelected('assistente\kokoro') then
      Result := Result + 16;
  end;
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  VoiceCancel();
end;

procedure DeinitializeSetup();
begin
  HelperStop();  // already stopped after the voice question; here only if something went wrong in between
  if ComeBack then
    StartGrillo(PerUserDir());  // cancelled before copying anything: the user is not left without a reader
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
    // For all the users the uninstaller is elevated: it does not open the profile (a junction there could lead it
    // elsewhere). Each user removes his own data: python -m grillo.installa_passi --clean-data, as himself.
    if IsAdminInstallMode then
      Log('All users: the settings, memory and keys of the users stay in their profiles')
    else if WantsDataRemoved() then
    begin
      Python := ExpandConstant('{app}\python\python.exe');
      if FileExists(Python) then
        Exec(Python, '-E -s -m grillo.installa_passi --clean-data --folder "' + ExpandConstant('{app}') + '"',
             ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
    end;
    // For all the users, before the files go (the scripts are in {app}\installatore): the task and
    // %PROGRAMDATA%\Grillo, the root of the local signature, then HKLM\Software\Grillo.
    if IsAdminInstallMode then
    begin
      RunScript('sistema.ps1', '-Azione Togli');
      RunScript('firma_locale.ps1', '-Azione Togli');
      RegDeleteKeyIncludingSubkeys(HKLM64, 'Software\Grillo');
      // The value Windows keeps for the user who asked for Grillo at the UAC prompt (the elevated uninstaller is that
      // user's own account); the key under ATs went with uninsdeletekey.
      RegDeleteValue(HKCU, 'Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp', 'grillo');
    end;
  end;
end;
