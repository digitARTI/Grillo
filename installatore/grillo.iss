; SPDX-License-Identifier: GPL-3.0-or-later
; Copyright (C) 2026 digitARTI
; L'installatore di Grillo (Inno Setup 6). Si compila con tools/crea_installatore.py, che passa:
;   /DVersione=0.2.0   la versione (senza la «v»)
;   /DOrigine=...      la cartella del pacchetto fatta da tools/crea_pacchetto.py (dist\Grillo)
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
Name: "{group}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "Grillo: lettore di schermo e assistente"
Name: "{group}\Impostazioni di Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m grillo --impostazioni"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "Le impostazioni di Grillo"
Name: "{group}\Disinstalla Grillo"; Filename: "{uninstallexe}"; Comment: "Toglie Grillo da questo PC"
Name: "{userstartup}\Grillo"; Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; IconFilename: "{app}\grillo\risorse\grillo.ico"; Comment: "Grillo, all'accesso a Windows"; Tasks: avvio

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-E -s -m compileall -q -j 0 ""{app}\python\Lib\site-packages"" ""{app}\grillo"""; WorkingDir: "{app}"; StatusMsg: "Preparo Python per il primo avvio..."; Flags: runhidden
Filename: "{app}\python\pythonw.exe"; Parameters: "-E -s -m avvio"; WorkingDir: "{app}"; Description: "&Avvia Grillo"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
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
  Result := '';
end;

// Impostazioni, memoria delle app, log e chiavi si tolgono solo con una scelta esplicita: la risposta predefinita
// è «No» (anche in silenzio), così chi disinstalla per reinstallare non perde le sue chiavi. Per toglierle senza
// domande: unins000.exe /VERYSILENT /PULISCIDATI=si
function VuoleTogliereDati(): Boolean;
begin
  if ExpandConstant('{param:PULISCIDATI|no}') = 'si' then
    Result := True
  else
    Result := SuppressibleMsgBox('Tolgo anche le impostazioni, la memoria delle app, i log e le chiavi salvate di Grillo? ' +
                                 'Rispondi No se vuoi reinstallare Grillo e ritrovarle.',
                                 mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Python: String;
  Codice: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    Ferma(ExpandConstant('{app}'));
    if VuoleTogliereDati() then
    begin
      Python := ExpandConstant('{app}\python\python.exe');
      if FileExists(Python) then
        Exec(Python, '-E -s -m grillo.installa_passi --pulisci-dati --cartella "' + ExpandConstant('{app}') + '"',
             ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Codice);
    end;
  end;
end;
