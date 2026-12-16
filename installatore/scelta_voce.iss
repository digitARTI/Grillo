// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 digitARTI
// The first question of a first install: which Windows voice Grillo speaks with (design 2026-12-15, «La prima domanda:
// la voce»), and the file that takes the answers to Grillo. Included in the [Code] section of grillo.iss, after voce.iss.
//
// The window comes before Windows' question for all the users, so it is the same in both modes; InitializeSetup shows
// it only at a first install, not silent, and in a copy that is not elevated (an elevated one leaves the question to
// Grillo's guide). The installer is 32-bit and Grillo is 64-bit: voci.ps1, started with the 64-bit PowerShell, lists the
// voices Grillo can use and lets them speak (its header has the protocol: voci.txt, comando.txt). The window never
// stops an install: no PowerShell, a policy against scripts, no voice, a helper that does not answer within
// HelperTimeout: the installer goes on and Grillo uses its default voice.
//
// While the helper speaks the installer's own voice (voce.iss) is silent: the window is over before the wizard and the
// question of Windows. With another screen reader open the voices speak only with «Try the voice». With /VOICELOG
// every sentence goes to that file too and the helper runs with -Muto: nothing is heard.
//
// The choices file (grillo/first_run.py reads it, with its closed list of values): %LOCALAPPDATA%\Grillo\
// scelte-installazione.json of whoever installs, written only by the copy that is not elevated, after a first install
// that ended well. For all the users the elevated copy gives back its boxes in its exit code (GetCustomSetupExitCode).

const
  HelperTimeout = 5000;  // ms: the longest wait for the list of the voices (on elitedesk it is ready in 0.4 s)

var
  HelperFolder: String;          // {tmp}\voci, '' while the helper is not started
  HelperLines: TArrayOfString;   // voci.txt
  VoiceRows: array of Integer;   // the line of voci.txt (1-based, as «parla» wants) of each row of the list
  VoiceList: TNewListBox;
  VoiceQuiet: Boolean;           // another screen reader is open: the voices speak only with «Try the voice»
  ChosenEngine, ChosenVoice: String;  // the family and the name chosen; '' = Grillo's default

function GetCurrentProcessId(): Cardinal;
  external 'GetCurrentProcessId@kernel32.dll stdcall';
function GetLocaleInfoW(Locale, LCType: Cardinal; Data: String; Size: Integer): Integer;
  external 'GetLocaleInfoW@kernel32.dll stdcall';

// A command for voci.ps1, written aside and renamed: the helper sees it whole. One not taken yet is replaced.
procedure HelperSend(Command: String);
var
  Lines: TArrayOfString;
  Aside: String;
begin
  if HelperFolder = '' then
    Exit;
  SetArrayLength(Lines, 1);
  Lines[0] := Command;
  Aside := HelperFolder + '\comando.tmp';
  if SaveStringsToUTF8File(Aside, Lines, False) then
  begin
    DeleteFile(HelperFolder + '\comando.txt');
    if not RenameFile(Aside, HelperFolder + '\comando.txt') then
      DeleteFile(Aside);
  end;
end;

// Says the text with the voice of that line of voci.txt, silencing what the helper was saying.
procedure HelperSay(Line: Integer; Text: String);
begin
  if VoiceLog() <> '' then
    SaveStringToFile(VoiceLog(), Text + #13#10, True);
  HelperSend('parla' + #9 + IntToStr(Line) + #9 + Text);
end;

// The helper stops talking and ends (it ends anyway when this installer is gone).
procedure HelperStop();
begin
  HelperSend('esci');
  HelperFolder := '';
end;

// voci.ps1 started with the 64-bit PowerShell, without waiting for it; True when its list of the voices is there,
// whole, within HelperTimeout.
function StartHelper(): Boolean;
var
  Params, Listing: String;
  Code, Waited: Integer;
begin
  Result := False;
  HelperFolder := ExpandConstant('{tmp}\voci');
  try
    ForceDirectories(HelperFolder);
    ExtractTemporaryFile('voci.ps1');
  except
    Log('The voices helper is not ready: ' + GetExceptionMessage);
    HelperFolder := '';
    Exit;
  end;
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File "'
            + ExpandConstant('{tmp}\voci.ps1') + '" -Cartella "' + HelperFolder + '" -Padre ' + IntToStr(GetCurrentProcessId());
  // /VOICELOG: volume zero and the speech to memory, as the installer's own voice has volume zero there.
  if VoiceLog() <> '' then
    Params := Params + ' -Muto';
  if not Exec(ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe'), Params, ExpandConstant('{win}'),
              SW_HIDE, ewNoWait, Code) then
  begin
    Log(Format('The voices helper did not start (%d)', [Code]));
    HelperFolder := '';
    Exit;
  end;
  Listing := HelperFolder + '\voci.txt';
  Waited := 0;
  while not FileExists(Listing) and (Waited < HelperTimeout) do
  begin
    Sleep(50);
    Waited := Waited + 50;
  end;
  Result := LoadStringsFromFile(Listing, HelperLines) and (GetArrayLength(HelperLines) > 0)
            and (HelperLines[GetArrayLength(HelperLines) - 1] = 'fine');
  if Result then
    Log(Format('The voices helper listed %d voices in about %d ms', [GetArrayLength(HelperLines) - 1, Waited]))
  else
  begin
    Log('The voices helper did not list the voices in time: Grillo keeps its default voice');
    HelperStop();
  end;
end;

// A line of voci.txt: family<TAB>name<TAB>language (the name between the first tab and the last).
procedure VoiceFields(Line: String; var Family, Name, Language: String);
var
  First, Last, I: Integer;
begin
  Family := '';
  Name := '';
  Language := '';
  First := Pos(#9, Line);
  Last := 0;
  for I := Length(Line) downto 1 do
    if (Last = 0) and (Line[I] = #9) then
      Last := I;
  if (First = 0) or (Last <= First) then
    Exit;
  Family := Copy(Line, 1, First - 1);
  Name := Copy(Line, First + 1, Last - First - 1);
  Language := Copy(Line, Last + 1, Length(Line));
end;

// The name of a language in the language of Windows («italiano»), from its hex id (410); the id if Windows does not know it.
function LanguageName(Hex: String): String;
var
  Buffer: String;
  Size: Integer;
begin
  Result := Hex;
  Buffer := StringOfChar(' ', 100);
  Size := GetLocaleInfoW(StrToIntDef('$' + Hex, 0), $6F, Buffer, 100);  // 0x6F = LOCALE_SLOCALIZEDLANGUAGENAME
  if Size > 1 then
    Result := Copy(Buffer, 1, Size - 1);
end;

function FamilyLabel(Family: String): String;
begin
  if Family = 'onecore' then
    Result := CustomMessage('VoiceFamilyOnecore')
  else if Family = 'sapi5' then
    Result := CustomMessage('VoiceFamilySapi5')
  else
    Result := CustomMessage('VoiceFamilyOther');
end;

// The rows of the list: first the voices in the installer's language (VoiceLanguages), then the others with their
// language; those Grillo cannot use (solo32) only named in Notes.
procedure ReadVoices(var Notes: String);
var
  Ours, Family, Name, Language, Only32: String;
  Pass, I, Rows: Integer;
  Mine: Boolean;
begin
  Ours := ' ' + Lowercase(Trim(CustomMessage('VoiceLanguages'))) + ' ';
  SetArrayLength(VoiceRows, 0);
  Rows := 0;
  Only32 := '';
  for Pass := 1 to 2 do
    for I := 0 to GetArrayLength(HelperLines) - 1 do
    begin
      if HelperLines[I] = 'fine' then
        Continue;
      VoiceFields(HelperLines[I], Family, Name, Language);
      if (Name = '') then
        Continue;
      if Family = 'solo32' then
      begin
        if Pass = 1 then
        begin
          if Only32 <> '' then
            Only32 := Only32 + ', ';
          Only32 := Only32 + Name;
        end;
        Continue;
      end;
      if (Family <> 'onecore') and (Family <> 'sapi5') and (Family <> 'sapi5_other') then
        Continue;
      Mine := Pos(' ' + Language + ' ', Ours) > 0;
      if Mine and (Pass = 1) then
        VoiceList.Items.Add(Name + ' (' + FamilyLabel(Family) + ')')
      else if not Mine and (Pass = 2) then
        VoiceList.Items.Add(Name + ' (' + FamilyLabel(Family) + ', ' + LanguageName(Language) + ')')
      else
        Continue;
      SetArrayLength(VoiceRows, Rows + 1);
      VoiceRows[Rows] := I + 1;
      Rows := Rows + 1;
    end;
  Notes := '';
  if Rows > 0 then
  begin
    VoiceFields(HelperLines[VoiceRows[0] - 1], Family, Name, Language);
    if Pos(' ' + Language + ' ', Ours) = 0 then
      Notes := CustomMessage('VoiceNoneInLanguage');
  end;
  if Only32 <> '' then
    Notes := Trim(Notes + ' ' + FmtMessage(CustomMessage('VoiceOnly32Bit'), [Only32]));
end;

// Says the text with the voice of the chosen row.
procedure SayWithChosenVoice(Text: String);
var
  Row: Integer;
begin
  Row := VoiceList.ItemIndex;
  if (Row >= 0) and (Row < GetArrayLength(VoiceRows)) then
    HelperSay(VoiceRows[Row], Text);
end;

// The chosen row says its name and a sentence, with its own voice.
procedure SayChosenVoice();
begin
  if VoiceList.ItemIndex >= 0 then
    SayWithChosenVoice(VoiceList.Items[VoiceList.ItemIndex] + '. ' + CustomMessage('VoiceSample'));
end;

// The arrows: the voice reached speaks, unless another screen reader is reading the list.
procedure VoiceListMoved(Sender: TObject);
begin
  if not VoiceQuiet then
    SayChosenVoice();
end;

procedure TryVoiceClick(Sender: TObject);
begin
  SayChosenVoice();
end;

// The window: True to go on (with ChosenEngine and ChosenVoice, or Grillo's default), False if the person cancelled.
function VoiceWindow(): Boolean;
var
  Form: TSetupForm;
  Question, Note: TNewStaticText;
  TryButton, NextButton, CancelButton: TNewButton;
  Notes, Family, Name, Language: String;
  Margin, Width, Answer: Integer;
begin
  Result := True;
  Form := CreateCustomForm(ScaleX(480), ScaleY(340), False, False);
  try
    Form.Caption := FmtMessage(SetupMessage(msgSetupWindowTitle), ['Grillo']);
    Margin := ScaleX(12);
    Width := Form.ClientWidth - 2 * Margin;
    // The label comes first: screen readers give its text to the list as its name.
    Question := TNewStaticText.Create(Form);
    Question.Parent := Form;
    Question.Left := Margin;
    Question.Top := ScaleY(12);
    Question.Caption := CustomMessage('VoiceQuestion');
    VoiceList := TNewListBox.Create(Form);
    VoiceList.Parent := Form;
    VoiceList.Left := Margin;
    VoiceList.Top := Question.Top + Question.Height + ScaleY(6);
    VoiceList.Width := Width;
    VoiceList.Height := ScaleY(180);
    Question.FocusControl := VoiceList;
    ReadVoices(Notes);
    if VoiceList.Items.Count = 0 then
    begin
      Log('No voice Grillo can use in the list: Grillo keeps its default voice');
      Exit;
    end;
    VoiceList.ItemIndex := 0;
    VoiceList.OnClick := @VoiceListMoved;
    Note := TNewStaticText.Create(Form);
    Note.Parent := Form;
    Note.Left := Margin;
    Note.Top := VoiceList.Top + VoiceList.Height + ScaleY(8);
    Note.Width := Width;
    Note.AutoSize := False;
    Note.WordWrap := True;
    Note.Height := ScaleY(60);
    Note.Caption := Notes;
    TryButton := TNewButton.Create(Form);
    TryButton.Parent := Form;
    TryButton.Caption := CustomMessage('VoiceTry');
    TryButton.OnClick := @TryVoiceClick;
    NextButton := TNewButton.Create(Form);
    NextButton.Parent := Form;
    NextButton.Caption := SetupMessage(msgButtonNext);
    NextButton.ModalResult := mrOk;
    NextButton.Default := True;
    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Caption := SetupMessage(msgButtonCancel);
    CancelButton.ModalResult := mrCancel;
    CancelButton.Cancel := True;
    TryButton.Width := Form.CalculateButtonWidth([TryButton.Caption]);
    NextButton.Width := Form.CalculateButtonWidth([NextButton.Caption, CancelButton.Caption]);
    CancelButton.Width := NextButton.Width;
    TryButton.Height := ScaleY(23);
    NextButton.Height := TryButton.Height;
    CancelButton.Height := TryButton.Height;
    TryButton.Top := Form.ClientHeight - TryButton.Height - ScaleY(12);
    NextButton.Top := TryButton.Top;
    CancelButton.Top := TryButton.Top;
    TryButton.Left := Margin;
    CancelButton.Left := Form.ClientWidth - Margin - CancelButton.Width;
    NextButton.Left := CancelButton.Left - ScaleX(8) - NextButton.Width;
    Form.ActiveControl := VoiceList;
    VoiceQuiet := (VoiceLog() = '') and (KnownReaderOpen() or ReaderDeclared());
    if not VoiceQuiet then
      SayWithChosenVoice(Spoken('VoiceQuestion') + ' ' + Trim(Notes + ' ' + CustomMessage('VoiceHelp')) + ' '
                         + VoiceList.Items[0] + '. ' + CustomMessage('VoiceSample'));
    repeat
      Answer := Form.ShowModal();
      if Answer = mrOk then
      begin
        // No row selected (it cannot be emptied from the keyboard, but just in case): Grillo's default voice.
        if (VoiceList.ItemIndex >= 0) and (VoiceList.ItemIndex < GetArrayLength(VoiceRows)) then
        begin
          VoiceFields(HelperLines[VoiceRows[VoiceList.ItemIndex] - 1], Family, Name, Language);
          ChosenEngine := Family;
          ChosenVoice := Name;
          Log('Voice chosen: ' + Family + ', ' + Name);
        end
        else
          Log('No voice selected: Grillo keeps its default voice');
      end
      else
      begin
        if not VoiceQuiet then
          SayWithChosenVoice(CustomMessage('VoiceCancel'));
        if MsgBox(SetupMessage(msgExitSetupMessage), mbConfirmation, MB_YESNO) = IDYES then
          Result := False
        else
          Answer := mrNone;
      end;
    until Answer <> mrNone;
  finally
    Form.Free();
  end;
end;

// The voice question of a first install (InitializeSetup): False only if the person cancelled the installation.
function AskTheVoice(): Boolean;
begin
  Result := True;
  if not StartHelper() then
    Exit;
  try
    Result := VoiceWindow();
  except
    Log('The voice window failed: ' + GetExceptionMessage + '. Grillo keeps its default voice');
  end;
  HelperStop();
end;

// A JSON string: the backslash and the quote escaped, control characters left out (a voice name has none).
function JsonText(S: String): String;
var
  I: Integer;
begin
  Result := '"';
  for I := 1 to Length(S) do
    if S[I] = '\' then
      Result := Result + '\\'
    else if S[I] = '"' then
      Result := Result + '\"'
    else if Ord(S[I]) >= 32 then
      Result := Result + S[I];
  Result := Result + '"';
end;

function JsonBool(B: Boolean): String;
begin
  if B then
    Result := 'true'
  else
    Result := 'false';
end;

// The boxes and the voice of a first install, for Grillo's first start (grillo/first_run.py), in UTF-8. Only the copy
// that is not elevated calls it: the file is in the profile of whoever installs.
procedure WriteChoices(Assistant, Piper, Kokoro: Boolean);
var
  Lines: TArrayOfString;
  Folder: String;
begin
  Folder := ExpandConstant('{localappdata}\Grillo');
  SetArrayLength(Lines, 1);
  Lines[0] := '{"versione": 1, "assistente": ' + JsonBool(Assistant) + ', "piper": ' + JsonBool(Piper)
              + ', "kokoro": ' + JsonBool(Kokoro) + ', "motore": ' + JsonText(ChosenEngine) + ', "voce": '
              + JsonText(ChosenVoice) + '}';
  if ForceDirectories(Folder) and SaveStringsToUTF8File(ExpandConstant('{localappdata}\Grillo\scelte-installazione.json'), Lines, False) then
    Log('Choices for the first start: ' + Lines[0])
  else
    Log('The choices for the first start were NOT written: Grillo starts with its defaults');
end;
