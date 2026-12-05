// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 digitARTI
// La voce dell'installatore e del disinstallatore di Grillo: si include nella sezione [Code] di grillo.iss.
//
// Chi installa Grillo per la prima volta spesso non ha ancora un lettore di schermo: le pagine di Inno Setup
// per lui sono mute. Qui l'installatore dice da solo, con la voce di Windows (SAPI, niente file in più), a che
// pagina si è e che cosa premere. Se un lettore di schermo è già aperto tace, per non coprirlo. In modalità
// silenziosa (/SILENT, /VERYSILENT) non parla.
//
// Per le prove: con il parametro /VOCELOG=file ogni frase si scrive anche in quel file, la voce ha volume zero
// e parla anche in modalità silenziosa. Così si controlla senza ascoltare.

var
  Voce: Variant;
  VoceProvata, VoceOk, GrilloFermato, InizioDetto: Boolean;
  UltimoQuarto: Integer;

function SystemParametersInfoW(uiAction, uiParam: Cardinal; var pvParam: Integer; fWinIni: Cardinal): Boolean;
  external 'SystemParametersInfoW@user32.dll stdcall';

function VoceLog(): String;
begin
  Result := ExpandConstant('{param:VOCELOG|}');
end;

// NVDA, JAWS o l'Assistente vocale di Windows sono aperti?
function LettoreNotoAperto(): Boolean;
var
  Posto, Servizio, Trovati: Variant;
begin
  Result := False;
  try
    Posto := CreateOleObject('WbemScripting.SWbemLocator');
    Servizio := Posto.ConnectServer('.', 'root\CIMV2');
    Trovati := Servizio.ExecQuery('SELECT Name FROM Win32_Process WHERE Name=''nvda.exe'' OR Name=''jfw.exe'' OR Name=''Narrator.exe''');
    Result := Trovati.Count > 0;
  except
  end;
end;

// Windows sa che c'è un lettore di schermo (lo dicono anche Grillo e i lettori che qui non si conoscono).
function LettoreDichiarato(): Boolean;
var
  Acceso: Integer;
begin
  Acceso := 0;
  Result := SystemParametersInfoW(70, 0, Acceso, 0) and (Acceso <> 0);  // 70 = SPI_GETSCREENREADER
end;

function Silenziosa(): Boolean;
begin
  if IsUninstaller then
    Result := UninstallSilent
  else
    Result := WizardSilent;
end;

function VoceDeveTacere(): Boolean;
begin
  if VoceLog() <> '' then
    Result := False
  else if Silenziosa() then
    Result := True
  else if LettoreNotoAperto() then
    Result := True
  else
    // Dopo aver fermato Grillo la sua dichiarazione può restare accesa: non conta più.
    Result := (not GrilloFermato) and LettoreDichiarato();
end;

procedure VoceApri();
var
  Italiane: Variant;
begin
  VoceProvata := True;
  try
    Voce := CreateOleObject('SAPI.SpVoice');
    VoceOk := True;
  except
    VoceOk := False;
  end;
  if not VoceOk then
  begin
    if VoceLog() <> '' then
      SaveStringToFile(VoceLog(), '(la voce di Windows non si apre)' + #13#10, True);
    Exit;
  end;
  try
    Italiane := Voce.GetVoices('Language=410', '');
    if Italiane.Count > 0 then
      Voce.Voice := Italiane.Item(0);
  except
    // resta la voce predefinita di Windows
  end;
  if VoceLog() <> '' then
  begin
    try
      Voce.Volume := 0;
      SaveStringToFile(VoceLog(), '(voce: ' + Voce.Voice.GetDescription(0) + ')' + #13#10, True);
    except
      SaveStringToFile(VoceLog(), '(voce: non so quale)' + #13#10, True);
    end;
  end;
end;

// Dice una frase, interrompendo quella di prima, senza fermare l'installazione.
procedure Di(Testo: String);
begin
  if VoceDeveTacere() then
    Exit;
  if VoceLog() <> '' then
    SaveStringToFile(VoceLog(), Testo + #13#10, True);
  if not VoceProvata then
    VoceApri();
  if not VoceOk then
    Exit;
  try
    Voce.Speak(Testo, 3);  // 1 = senza aspettare, 2 = toglie quello che stava dicendo
  except
    VoceOk := False;
    if VoceLog() <> '' then
      SaveStringToFile(VoceLog(), '(la voce di Windows non parla: ' + GetExceptionMessage + ')' + #13#10, True);
  end;
end;

// Prima di chiudere: lascia finire l'ultima frase.
procedure VoceAspetta(Millisecondi: Integer);
begin
  if VoceOk then
  begin
    try
      Voce.WaitUntilDone(Millisecondi);
    except
    end;
  end;
end;

function Casella(Compito: String): String;
begin
  if WizardIsTaskSelected(Compito) then
    Result := 'selezionata'
  else
    Result := 'non selezionata';
end;

function CasellaAvvio(): String;
begin
  Result := Casella('avvio');
end;

procedure VoceCasellaCambiata(Sender: TObject);
begin
  // Le caselle sono nell'ordine di [Tasks] in grillo.iss: 0 avvio, 1 desktop.
  if WizardForm.TasksList.ItemIndex = 1 then
    Di('Metti Grillo sul desktop: ' + Casella('desktop') + '.')
  else
    Di('Avvia Grillo all''accesso a Windows: ' + CasellaAvvio() + '.');
end;

procedure VoceInizio();
begin
  UltimoQuarto := 0;
  WizardForm.TasksList.OnClickCheck := @VoceCasellaCambiata;
end;

procedure VocePagina(Pagina: Integer; Versione: String);
var
  Inizio: String;
begin
  Inizio := '';
  if not InizioDetto then  // sulla prima pagina che compare, qualunque sia
  begin
    InizioDetto := True;
    Inizio := 'Installazione di Grillo, versione ' + Versione + '. ';
  end;
  case Pagina of
    wpWelcome:
      Di(Inizio + 'Premi Invio per andare avanti, Esc per annullare.');
    wpInfoBefore:
      Di(Inizio + 'Grillo è un lettore di schermo e un assistente vocale. Si installa per il tuo utente, ' +
         'senza permessi di amministratore. Premi Invio per andare avanti, Esc per annullare.');
    wpSelectDir:
      Di(Inizio + 'Cartella di installazione: ' + WizardDirValue + '. Premi Invio per tenerla.');
    wpSelectTasks:
      Di(Inizio + 'Opzioni. Avvia Grillo all''accesso a Windows: casella ' + CasellaAvvio() +
         '. Freccia giù: Metti Grillo sul desktop. Spazio cambia la casella, Invio va avanti.');
    wpReady:
      Di(Inizio + 'Tutto pronto. Premi Invio per installare, Esc per annullare.');
    wpPreparing:
      Di('Preparo l''installazione.');
    wpInstalling:
      Di('Sto installando Grillo. Ci vuole qualche minuto: ti dico a che punto sono.');
    wpFinished:
      Di('Grillo è installato. Da adesso lo avvii quando vuoi con Control, Alt e G. ' +
         'Premi Invio per chiudere. Grillo parte subito, se la casella Avvia Grillo resta selezionata.');
  end;
end;

procedure VoceAvanzamento(Fatto, Tutto: Integer);
var
  Quarto: Integer;
begin
  if Tutto <= 0 then
    Exit;
  Quarto := (Fatto * 4) div Tutto;
  if (Quarto > UltimoQuarto) and (Quarto < 4) then
  begin
    UltimoQuarto := Quarto;
    case Quarto of
      1: Di('Un quarto.');
      2: Di('A metà.');
      3: Di('Tre quarti.');
    end;
  end;
end;

procedure VoceDopoLaCopia();
begin
  Di('Copia finita. Preparo Grillo per il primo avvio, ancora un momento.');
end;

procedure VoceAnnulla();
begin
  Di('Vuoi annullare l''installazione? Sì la annulla, No la continua.');
end;

procedure VoceDisinstallazione();
begin
  Di('Disinstallazione di Grillo. Windows chiede conferma: Sì toglie Grillo, No lo lascia.');
end;

procedure VoceDomandaDati(Domanda: String);
begin
  Di(Domanda + ' La risposta già scelta è No.');
end;

procedure VoceTolto();
begin
  Di('Grillo è stato tolto da questo PC.');
  VoceAspetta(5000);
end;
