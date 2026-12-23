// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 digitARTI
// The voice of Grillo's installer and uninstaller: it is included in the [Code] section of grillo.iss.
//
// Whoever installs Grillo for the first time often does not have a screen reader yet: for them the Inno Setup
// pages are mute. Here the installer says by itself, with the Windows voice (SAPI, no extra files), which page
// it is on and what to press, in the installer's language (the texts are the Voice* [CustomMessages] of
// grillo.iss). If a screen reader is already open it stays silent, so as not to cover it. In silent mode
// (/SILENT, /VERYSILENT) it does not speak.
//
// The first question of a first install, the voice Grillo speaks with, is scelta_voce.iss: it speaks with the voices
// of the list, before any sentence of this one.
//
// For tests: with the parameter /VOICELOG=file (or /VOCELOG=file, the old name) every sentence is also written
// to that file, the voice has volume zero and it speaks in silent mode too. So it can be checked without
// listening.

var
  Voice: Variant;
  VoiceTried, VoiceOk, GrilloStopped, StartSaid: Boolean;
  LastQuarter: Integer;
  LastPage: Integer;  // the page said last (VoicePage); no page has the number 0
  // A sentence said once, after the first page's start: why the install stays for the user (InitializeSetup).
  VoiceNote: String;
  // What each box of the options page said last (CheckBoxSentence): a box that changes another is heard with it.
  BoxesSaid: array of String;

function SystemParametersInfoW(uiAction, uiParam: Cardinal; var pvParam: Integer; fWinIni: Cardinal): Boolean;
  external 'SystemParametersInfoW@user32.dll stdcall';

function VoiceLog(): String;
begin
  Result := ExpandConstant('{param:VOICELOG|}');
  if Result = '' then
    Result := ExpandConstant('{param:VOCELOG|}');
end;

// Are NVDA, JAWS or Windows Narrator open?
function KnownReaderOpen(): Boolean;
var
  Locator, Service, Found: Variant;
begin
  Result := False;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Found := Service.ExecQuery('SELECT Name FROM Win32_Process WHERE Name=''nvda.exe'' OR Name=''jfw.exe'' OR Name=''Narrator.exe''');
    Result := Found.Count > 0;
  except
  end;
end;

// Windows knows there is a screen reader (Grillo says so too, and so do readers unknown here).
function ReaderDeclared(): Boolean;
var
  IsOn: Integer;
begin
  IsOn := 0;
  Result := SystemParametersInfoW(70, 0, IsOn, 0) and (IsOn <> 0);  // 70 = SPI_GETSCREENREADER
end;

function Silent(): Boolean;
begin
  if IsUninstaller then
    Result := UninstallSilent
  else
    Result := WizardSilent;
end;

function VoiceMustBeQuiet(): Boolean;
begin
  if VoiceLog() <> '' then
    Result := False
  else if Silent() then
    Result := True
  else if KnownReaderOpen() then
    Result := True
  else
    // After Grillo is stopped its declaration may stay on: it no longer counts.
    Result := (not GrilloStopped) and ReaderDeclared();
end;

// The first Windows voice in one of the installer language's ids (VoiceLanguages); otherwise the default voice.
procedure ChooseVoice();
var
  Ids, Id: String;
  Space: Integer;
  Found: Variant;
begin
  Ids := Trim(CustomMessage('VoiceLanguages')) + ' ';
  while Ids <> '' do
  begin
    Space := Pos(' ', Ids);
    Id := Copy(Ids, 1, Space - 1);
    Ids := TrimLeft(Copy(Ids, Space + 1, Length(Ids)));
    if Id <> '' then
    begin
      try
        Found := Voice.GetVoices('Language=' + Id, '');
        if Found.Count > 0 then
        begin
          Voice.Voice := Found.Item(0);
          Exit;
        end;
      except
        // the default Windows voice stays
      end;
    end;
  end;
end;

procedure VoiceOpen();
begin
  VoiceTried := True;
  try
    Voice := CreateOleObject('SAPI.SpVoice');
    VoiceOk := True;
  except
    VoiceOk := False;
  end;
  if not VoiceOk then
  begin
    if VoiceLog() <> '' then
      SaveStringToFile(VoiceLog(), '(the Windows voice does not open)' + #13#10, True);
    Exit;
  end;
  ChooseVoice();
  if VoiceLog() <> '' then
  begin
    try
      Voice.Volume := 0;
      SaveStringToFile(VoiceLog(), '(voice: ' + Voice.Voice.GetDescription(0) + ')' + #13#10, True);
    except
      SaveStringToFile(VoiceLog(), '(voice: unknown)' + #13#10, True);
    end;
  end;
end;

// Says a sentence, interrupting the previous one, without stopping the installation.
procedure Say(Text: String);
begin
  if VoiceMustBeQuiet() then
    Exit;
  if VoiceLog() <> '' then
    SaveStringToFile(VoiceLog(), Text + #13#10, True);
  if not VoiceTried then
    VoiceOpen();
  if not VoiceOk then
    Exit;
  try
    Voice.Speak(Text, 3);  // 1 = without waiting, 2 = removes what it was saying
  except
    VoiceOk := False;
    if VoiceLog() <> '' then
      SaveStringToFile(VoiceLog(), '(the Windows voice does not speak: ' + GetExceptionMessage + ')' + #13#10, True);
  end;
end;

// Before closing: lets the last sentence finish.
procedure VoiceWait(Milliseconds: Integer);
begin
  if VoiceOk then
  begin
    try
      Voice.WaitUntilDone(Milliseconds);
    except
    end;
  end;
end;

// A [CustomMessages] text without the «&» of the keyboard accelerator.
function Spoken(Name: String): String;
begin
  Result := CustomMessage(Name);
  StringChangeEx(Result, '&', '', True);
end;

// A check box of the options page as it is on screen: its label (with the megabytes of a download) and its state. Which
// boxes there are depends on the install (the assistant's only at a first one), so it reads the list itself. A box
// with some of its boxes below checked (grey) is checked: its task is selected.
function CheckBoxSentence(Index: Integer): String;
var
  Caption, State: String;
begin
  Caption := WizardForm.TasksList.ItemCaption[Index];
  StringChangeEx(Caption, '&', '', True);
  if WizardForm.TasksList.State[Index] = cbUnchecked then
    State := CustomMessage('VoiceNotChecked')
  else
    State := CustomMessage('VoiceChecked');
  Result := FmtMessage(CustomMessage('VoiceBox'), [Caption, State]);
end;

// Every box of the options page, in order: what the page says when it opens.
function AllCheckBoxes(): String;
var
  I: Integer;
begin
  Result := '';
  for I := 0 to WizardForm.TasksList.Items.Count - 1 do
    Result := Result + CheckBoxSentence(I) + ' ';
end;

// The arrows reach a box, or Space changes it: the box is said with its state.
procedure VoiceCheckBoxMoved(Sender: TObject);
begin
  if WizardForm.TasksList.ItemIndex >= 0 then
    Say(CheckBoxSentence(WizardForm.TasksList.ItemIndex));
end;

// The check list moves its selection by itself on the arrows, Home, End and the page keys, without a click event: the
// box reached is said when the key is released.
procedure VoiceCheckBoxKey(Sender: TObject; var Key: Word; Shift: TShiftState);
begin
  if (Key = 33) or (Key = 34) or (Key = 35) or (Key = 36) or (Key = 38) or (Key = 40) then
    VoiceCheckBoxMoved(Sender);
end;

procedure RememberBoxes();
var
  I: Integer;
begin
  SetArrayLength(BoxesSaid, WizardForm.TasksList.Items.Count);
  for I := 0 to WizardForm.TasksList.Items.Count - 1 do
    BoxesSaid[I] := CheckBoxSentence(I);
end;

// Space (or a click) changes a box: it is said, and so is every other box it changed (a voice of the assistant turns
// the assistant on, turning the assistant off turns its voices off), in the same words.
procedure VoiceCheckBoxChanged(Sender: TObject);
var
  I, Current: Integer;
  Text: String;
begin
  Current := WizardForm.TasksList.ItemIndex;
  if Current < 0 then
    Exit;
  Text := CheckBoxSentence(Current);
  if GetArrayLength(BoxesSaid) = WizardForm.TasksList.Items.Count then
    for I := 0 to WizardForm.TasksList.Items.Count - 1 do
      if (I <> Current) and (CheckBoxSentence(I) <> BoxesSaid[I]) then
        Text := Text + ' ' + CheckBoxSentence(I);
  RememberBoxes();
  Say(Text);
end;

// «0.2.19» as «zero point 2 point 19»: a voice looked for a date in it and said «zero febbraio» for the 0.2. The same
// words as grillo/versions.py.
function SpokenVersion(Version: String): String;
begin
  Result := '.' + Version + '.';
  while Pos('.0.', Result) > 0 do
    StringChangeEx(Result, '.0.', '.zero.', True);
  Result := Copy(Result, 2, Length(Result) - 2);
  StringChangeEx(Result, '.', ' ' + CustomMessage('VoicePoint') + ' ', True);
end;

procedure VoiceStart();
begin
  LastQuarter := 0;
  WizardForm.TasksList.OnClick := @VoiceCheckBoxMoved;  // the mouse
  WizardForm.TasksList.OnKeyUp := @VoiceCheckBoxKey;
  WizardForm.TasksList.OnClickCheck := @VoiceCheckBoxChanged;
end;

procedure VoicePage(Page: Integer; Version: String);
var
  Start: String;
begin
  // Inno tells twice in a row that the Preparing page came: a page is said when it comes, not again while it stays.
  if Page = LastPage then
    Exit;
  LastPage := Page;
  Start := '';
  if not StartSaid then  // on the first page that appears, whichever it is
  begin
    StartSaid := True;
    Start := FmtMessage(CustomMessage('VoiceStart'), [SpokenVersion(Version)]) + ' ';
    if VoiceNote <> '' then
      Start := Start + VoiceNote + ' ';
  end;
  case Page of
    wpWelcome:
      Say(Start + CustomMessage('VoiceWelcome'));
    wpInfoBefore:
      if IsAdminInstallMode then
        Say(Start + CustomMessage('VoiceInfoAllUsers'))
      else
        Say(Start + CustomMessage('VoiceInfo'));
    wpSelectDir:
      Say(Start + FmtMessage(CustomMessage('VoiceFolder'), [WizardDirValue]));
    wpSelectTasks:
    begin
      RememberBoxes();
      // on one line: a line that starts with «[» would be read as a section of grillo.iss
      Say(Start + FmtMessage(CustomMessage('VoiceOptions'), [IntToStr(WizardForm.TasksList.Items.Count), AllCheckBoxes()]));
    end;
    wpReady:
      Say(Start + CustomMessage('VoiceReady'));
    wpPreparing:
      Say(CustomMessage('VoicePreparing'));
    wpInstalling:
      Say(CustomMessage('VoiceInstalling'));
    wpFinished:
      if not IsAdminInstallMode then
        Say(CustomMessage('VoiceFinished'))
      else if ExpandConstant('{param:RELAUNCHED|no}') = 'yes' then
        // the installer that asked Windows starts Grillo, as the user, once this one closes
        Say(FmtMessage(CustomMessage('VoiceFinishedAllUsers'), [' ' + CustomMessage('VoiceStartsNow')]))
      else
        Say(FmtMessage(CustomMessage('VoiceFinishedAllUsers'), ['']));
  end;
end;

procedure VoiceProgress(Done, Total: Integer);
var
  Quarter: Integer;
begin
  if Total <= 0 then
    Exit;
  Quarter := (Done * 4) div Total;
  if (Quarter > LastQuarter) and (Quarter < 4) then
  begin
    LastQuarter := Quarter;
    case Quarter of
      1: Say(CustomMessage('VoiceQuarter'));
      2: Say(CustomMessage('VoiceHalf'));
      3: Say(CustomMessage('VoiceThreeQuarters'));
    end;
  end;
end;

// Before Windows' question for all the users (InitializeSetup): what it is and what to press, said to the end, because
// that window is on the secure desktop and no voice of ours reads it. Only a reader Windows lets read there (NVDA,
// JAWS, Narrator) keeps it quiet: Grillo has just been closed, and could not read it anyway.
procedure VoiceAskAdmin();
var
  Before: Boolean;
begin
  Before := GrilloStopped;
  GrilloStopped := True;  // a declaration Grillo left on does not count here
  Say(CustomMessage('VoiceAskAdmin'));
  GrilloStopped := Before;
  VoiceWait(30000);
end;

procedure VoiceAfterCopy();
begin
  Say(CustomMessage('VoiceCopied'));
end;

procedure VoiceCancel();
begin
  Say(CustomMessage('VoiceCancel'));
end;

procedure VoiceUninstall();
begin
  Say(CustomMessage('VoiceUninstall'));
end;

procedure VoiceDataQuestion(Question: String);
begin
  Say(Question + ' ' + CustomMessage('VoiceDefaultNo'));
end;

procedure VoiceRemoved();
begin
  // For all the users the data is not asked about and not removed: the voice says where it stays.
  if IsAdminInstallMode then
    Say(CustomMessage('VoiceRemoved') + ' ' + CustomMessage('VoiceDataStays'))
  else
    Say(CustomMessage('VoiceRemoved'));
  VoiceWait(5000);
end;
