; SPDX-License-Identifier: GPL-3.0-or-later
; Copyright (C) 2026 digitARTI
; L'installatore di Grillo (Inno Setup 6). Si compila con tools/create_installer.py, che passa:
;   /DVersione=0.2.0   la versione (senza la «v»)
;   /DOrigine=...      la cartella del pacchetto fatta da tools/create_package.py (dist\Grillo)
; Installa per l'utente, senza permessi di amministratore, in %LOCALAPPDATA%\Grillo: la stessa cartella
; dell'aggiornatore (docs/aggiornamenti.md) e dell'installatore a finestra di grillo/installa.py.
; Progetto: docs/installatore.md.

#ifndef Versione
  #error Manca /DVersione=X.Y.Z
#endif
#ifndef Origine
  #error Manca /DOrigine=cartella del pacchetto
#endif

[Setup]
AppId={{21765D78-E765-48B9-B046-B7F8FE818924}
AppName=Grillo
AppVersion={#Versione}
AppVerName=Grillo {#Versione}
AppPublisher=digitARTI
AppPublisherURL=https://github.com/digitARTI/Grillo
AppSupportURL=https://github.com/digitARTI/Grillo/issues
VersionInfoVersion={#Versione}
DefaultDirName={localappdata}\Grillo
DefaultGroupName=Grillo
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputBaseFilename=Grillo-Setup-{#Versione}
OutputDir=..\dist\installatore
SetupIconFile={#Origine}\grillo\risorse\grillo.ico
UninstallDisplayIcon={app}\grillo\risorse\grillo.ico
InfoBeforeFile=info.txt
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ShowLanguageDialog=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
; Dopo un aggiornamento del solo codice ci sono file che Inno non conosce: la disinstallazione toglie tutto.

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "avvio"; Description: "Avvia Grillo all'&accesso a Windows"
Name: "desktop"; Description: "Metti Grillo sul &desktop"

[Files]
Source: "{#Origine}\*"; DestDir: "{app}"; Excludes: "Installa Grillo.cmd"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
; Una reinstallazione riparte dal pacchetto: via i file di una versione vecchia e gli avanzi degli aggiornamenti.
Type: filesandordirs; Name: "{app}\grillo"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\modelli"
Type: filesandordirs; Name: "{app}\grillo.vecchia"
Type: filesandordirs; Name: "{app}\grillo.guasta"
Type: filesandordirs; Name: "{app}\aggiornamenti"
; Chi aveva installato dal vecchio zip («Installa Grillo.cmd») ha un avvio automatico che lancia «-m grillo»: via, così
; vale la scelta di questa installazione (la casella sotto lo rimette, con «-m avvio»).
Type: files; Name: "{userstartup}\Grillo.lnk"

[Icons]
; Ctrl+Alt+G avvia Grillo da qualsiasi punto, come Ctrl+Alt+N per NVDA. Windows legge il tasto solo dai collegamenti
; nel menu Start e sul desktop: sta su quello del menu Start, che c'è sempre (l'icona sul desktop si può togliere).
Name: "{group}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "Grillo: lettore di schermo e assistente"; HotKey: ctrl+alt+g
Name: "{userdesktop}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "Grillo: lettore di schermo e assistente (Ctrl+Alt+G)"; Tasks: desktop
Name: "{group}\Impostazioni di Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m grillo --impostazioni"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "Le impostazioni di Grillo"
Name: "{group}\Disinstalla Grillo"; Filename: "{uninstallexe}"; Comment: "Toglie Grillo da questo PC"
Name: "{userstartup}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "Grillo, all'accesso a Windows"; Tasks: avvio

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-E -s -m compileall -q -j 0 ""{app}\python\Lib\site-packages"" ""{app}\grillo"""; WorkingDir: "{app}"; StatusMsg: "Preparo Python per il primo avvio..."; Flags: runhidden
Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; Description: "&Avvia Grillo"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
// La voce dell'installatore: a che pagina si è e che cosa premere, per chi non ha ancora un lettore di schermo.
#include "voce.iss"

procedure Ferma(Cartella: String);
var
  Python: String;
  Codice: Integer;
begin
  Python := Cartella + '\python\python.exe';
  if FileExists(Python) then
    Exec(Python, '-E -s -m grillo.installa_passi --ferma --cartella "' + Cartella + '"', Cartella, SW_HIDE, ewWaitUntilTerminated, Codice);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Ferma(ExpandConstant('{app}'));  // Grillo aperto tiene in uso i suoi file
  GrilloFermato := True;           // da qui, se leggeva Grillo, non legge più nessuno: parla l'installatore
  Result := '';
end;

procedure InitializeWizard();
begin
  VoceInizio();
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  VocePagina(CurPageID, '{#Versione}');
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
begin
  VoceAvanzamento(CurProgress, MaxProgress);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    VoceDopoLaCopia();
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  VoceAnnulla();
end;

procedure DeinitializeSetup();
begin
  VoceAspetta(5000);  // l'ultima frase finisce anche se la finestra si chiude subito
end;

function InitializeUninstall(): Boolean;
begin
  VoceDisinstallazione();
  Result := True;
end;

// Impostazioni, memoria delle app, log e chiavi si tolgono solo con una scelta esplicita: la risposta predefinita
// è «No» (anche in silenzio), così chi disinstalla per reinstallare non perde le sue chiavi. Per toglierle senza
// domande: unins000.exe /VERYSILENT /CLEANDATA=yes (o /PULISCIDATI=si, il nome di prima, che vale ancora)
const
  DOMANDA_DATI = 'Tolgo anche le impostazioni, la memoria delle app, i log e le chiavi salvate di Grillo? ' +
                 'Rispondi No se vuoi reinstallare Grillo e ritrovarle.';

function VuoleTogliereDati(): Boolean;
begin
  if (ExpandConstant('{param:CLEANDATA|no}') = 'yes') or (ExpandConstant('{param:PULISCIDATI|no}') = 'si') then
    Result := True
  else
  begin
    VoceDomandaDati(DOMANDA_DATI);
    Result := SuppressibleMsgBox(DOMANDA_DATI, mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Python: String;
  Codice: Integer;
begin
  if CurUninstallStep = usDone then
    VoceTolto();
  if CurUninstallStep = usUninstall then
  begin
    Ferma(ExpandConstant('{app}'));
    GrilloFermato := True;
    if VuoleTogliereDati() then
    begin
      Python := ExpandConstant('{app}\python\python.exe');
      if FileExists(Python) then
        Exec(Python, '-E -s -m grillo.installa_passi --pulisci-dati --cartella "' + ExpandConstant('{app}') + '"',
             ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Codice);
    end;
  end;
end;
