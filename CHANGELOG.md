# Changelog

What changed in each version, in short. The whole notes, in English and Italian, with the installers, are on the
[releases page](https://github.com/digitARTI/Grillo/releases).

## 0.2.24 (2027-01-02)

- The terminal inside Visual Studio Code, on Windows and macOS: a key is said only when its letter has appeared on the
  screen, as in the console. Passwords that are not shown were read aloud, and with them the whole field. On Windows
  VS Code must have its support for screen readers on (F1, then Shift+Alt+F1, then Escape); until then what you type in
  its terminal is not said, and Grillo tells you once.
- PuTTY, on Windows: what you type is no longer said, because PuTTY does not tell whether it shows or hides it.
  Passwords were read aloud.

## 0.2.23 (2027-01-02)

- macOS (preview): Grillo can be installed as an app with one command in Terminal, without git or Python. The permissions
  are given to Grillo; Grillo plus U updates the code and, when the libraries change, the whole package. The app is not
  signed by Apple ([how to install](docs/macos.md)).
- macOS, Grillo installed as an app: it starts by itself when you log in to the Mac, as on Windows. The first-start guide
  has the same page, with the daily check for a new version; afterwards it is in the settings, page General. If you had
  already finished the guide, for example with Grillo from the source code, you do not see that page and the start is on:
  to turn it off, open the settings (Grillo+N, Settings), page General, «Start Grillo when you log in to the Mac».
- macOS from the source code: the app and a copy of the source cannot run together, because they share the settings.
- On Windows too: if two parts of Grillo fail after an update, Grillo now restarts once, not twice.
- On Windows too: the packages carry more license texts, among them the LGPL of PySide6 (the Qt libraries).
- Updates: with a full disk, a new version that does not work no longer stays at every start without a word. Grillo goes
  back to the previous version, or says that it could not.
- Updates: Grillo no longer says «Grillo is updated» while it is going back to the previous version.
- Updates: the reader turned off in the settings within two minutes of an update no longer undoes it, and no longer
  discards that version for ever. A reader that had fallen still does.
- Mac: «Report a problem», Grillo+Shift+N, as on Windows: the same file on the Desktop and in the clipboard, ready for
  Command+V in a chat, the recording with two presses, and the same two items in the Grillo menu. It also says the
  processor, the permissions of macOS given or missing and whether VoiceOver is on. The name of the Mac and its owner's
  name are taken out like those of a PC.
- macOS: voices and models are downloaded as on Windows. «Download the missing models…» is in the Grillo menu, a change in
  the settings that needs a download says how many megabytes and asks first, and with Piper the voice of the other
  language can be downloaded too. The assistant no longer downloads Whisper and Kokoro by itself without asking: the first
  guide says how much it needs. Every file is checked. What you already downloaded is used as it is; if something else is
  missing, such as the decider or the classifier of the commands, Grillo says so once, not at every start.
- macOS: the downloads work also with a Python that has no certificates of its own. On both systems, when the identity of
  the site cannot be verified Grillo says that, and no longer tells you to check the connection.
- Mac: the charts of Activity Monitor can be explored point by point with Grillo+Shift+G, as those of Task Manager on
  Windows: CPU, memory, disk, network and, in the GPU History window, the graphics cards. Grillo measures the values.
- macOS: braille displays, with the same keys, tables and settings as on Windows. Displays of the HID standard, those with
  the protocols of their manufacturers and those BRLTTY drives. Tried only with fake displays: no real one yet
  ([what is different](docs/macos.md#braille-displays-on-the-mac)).
- macOS: the assistant is off until you turn it on, as on Windows: in the guided setup or in the settings, «Start the
  assistant». Whoever already used Grillo on the Mac and never touched that setting finds it on as before.
- If the settings file cannot be read, because another program holds it or its permissions are wrong, Grillo no longer
  puts a nearly empty one in its place at the next change: it says so, and leaves your settings as they are.
- Mac: the progress of a copy, a download or an installation is said as on Windows: the percentages, how it ended and
  where the focus is.
- Mac: programs without their own support, as on Windows: Grillo says what a key changed in the window, and Grillo+Shift+P
  follows an element, which Grillo+P then reads.
- Mac: the assistant can run a shell command, as with PowerShell on Windows. Every command asks first, and the yes counts
  only after the whole question; it runs in a sandbox of macOS, which does not protect your documents
  ([what it stops](docs/macos.md#shell-commands)). It can be turned off in the settings.
- Mac: Audacity has its support, as on Windows. Grillo says what a cut, a split, a paste, an undo or a move of the
  cursor did, and Grillo+P the position and the selection. With Audacity in English or Italian.
- Mac: in Terminal Grillo reads by itself what the commands write, as in the console of Windows: over 50 lines only the
  last 20, a question that waits on its line too, and any key stops it. Programs that take the whole window (less, nano,
  vim, top) are not read by themselves. A key is said only when its letter appears: a password typed inside `ssh` or
  `screen` is not.
- Windows: in the Command Prompt and in PowerShell a key is said only when its letter appears on the screen. Before, the
  letters of a password that the program hides (`ssh`, a Python program) were read aloud, one by one and as a whole word.
  Where PowerShell shows asterisks you hear «star».
- Mac: Java programs (Swing) are read right. Fields that can be written in are no longer «read only», nor the chosen item
  «not selected», nor the rows of a table «unavailable». In a table left and right say the cell with its column. Grillo
  also says the message of a dialog, the position in lists and tabs, what opens and closes, and the menus inside the
  window.
- Mac: LibreOffice Writer can be read. The arrows said the first paragraph again and again; now they say the character,
  the word or the line where the cursor is, also in tables, headers and notes, and Shift plus arrows the selection.
  In Calc a cell is said as on Windows («B1, 42»), and Grillo+L says its content.
- Mac: in Thunderbird the keys are Thunderbird's in the folders, in the list of the messages and where you write: Down
  chooses the next message. Grillo took the whole window for a page. In the text of a message the arrows and the
  letters are still Grillo's. A row of the list is not said twice when its message becomes read.

## 0.2.22 (2027-01-01)

- Windows: «Report a problem», Grillo+Shift+N. It saves on the Desktop a text file with the versions, the settings,
  the logs and what the program in front gives to the reader, and puts it in the clipboard, ready for Control+V in a
  chat. Pressed twice in a row it records, until you press it again or for five minutes. Also in the Grillo menu. The
  file holds no texts of the screen (only their length), keys pressed, passwords, names of files, user name or PC
  name; if you turned on «Write the texts in the logs», Grillo says so, and an error in the logs may quote a text. The
  lines of the logs written by 0.2.21 and before are left out: those versions did not say whether they hold texts.
- Diagnostics: «Copy the report» copies the same state, now with the versions, the errors and without names and email
  addresses, in plain English.
- The logs say whether the texts are written in them, and no longer hold the name of an audio device that is not found
  or the identifier of an element with a label.

## 0.2.21 (2026-12-31)

- Assistant, confirmations on Windows: OK now asks first in any dialog that blocks another window of its program,
  whatever draws it, with the question of the dialog. Only the standard Windows dialogs were recognized.
- Assistant: after keys that send, or an action you said yes to, that changed nothing on the screen, it looks again
  before answering. If nothing shows even then, Grillo tells you that it does not know whether it was done, and to check.
  A button that only takes the focus counts as no change.
- Assistant: it no longer says that it pressed, sent or booked what it never pressed. If it insists, Grillo adds «In
  this request I did not press «…»». An answer without «I» or «has been» («Message sent.») is not recognized, and
  nothing is corrected if keys or commands were used in the request.
- Windows: at every start, after the greeting, Grillo suggests restarting it as administrator if you have trouble
  reading an app; the installer says it too, at the end and in the page of information. Grillo does not say it when it
  is already running as administrator.

## 0.2.20 (2026-12-26)

- Version numbers: with some Windows voices the «0.2» of «Grillo 0.2.19» was heard as a date («zero febbraio»), at the
  notices of the updates. The dots of a version now reach every voice in words, «zero point 2 point 19», wherever it is
  written (Firefox 145.0.2, 10.0.19045, a network address, a file name), also in the installer. On the screen and in
  braille nothing changes; dates, times, amounts and decimal numbers are said as before.
- Live regions (the parts of a page that change by themselves, such as a chat), on Windows and on the Mac: you hear only
  what is new, at the top, in the middle or at the end. A short chat is no longer read again when «is typing» goes away,
  a message is deleted or a time changes. Two equal messages in a row are both said. A page that asks for the additions
  only (`aria-relevant="additions"`) no longer says the texts that change. What is removed is never said.

## 0.2.19 (2026-12-23)

- mp3DirectCut: B, N and the keys 1 to 6 say the selection also while a cut is prelistened (F4 to F9), when Grillo said
  nothing; a cut says from where to where; Up and Down say the edge of the selection even when the cursor is already
  there; Delete with only the start set says the new part, not «Cut 0.0 seconds». A cut, a paste, an undo or a
  selection chosen in the Edit menu is said too, and the window you are back in no longer covers it; in the menus and in
  the two time fields the keys are no longer taken for commands. After a prelistening that ended by itself, Space no
  longer says «Stopped at», and Delete says a cut only when the file lost what was selected.
- Web pages: a new setting, «Change voice according to the language of the page» (off by default): a text marked in
  another language is read by a voice of that language, if there is one. With Piper, Grillo offers to download the
  voice of the other language (Italian or English); you can refuse, and a voice of the system is used.
- Windows, live regions (the parts of a page that change by themselves): as on the Mac, you hear only what was added at
  the end, also in a long chat, where the new message could be lost; the urgent ones interrupt the voice; changes close
  together are read once. Of a long text you hear the opening, how many items were skipped and the last one;
  a long paragraph that does not fit is said in part, then «Text cut short».
- Assistant, confirmations: the time to answer starts when the voice has finished the question, and a key pressed as the
  question starts does not count. A yes counts only for what was asked: if meanwhile the button, the active field, the
  question of the dialog or the recipient changed, or a dialog opened in front of the window, nothing is done and Grillo
  says so. Before a message is sent the question says the recipient too, but only when it is certain: whole addresses,
  and one message in the window. Names that hide a button that sends, deletes or buys (letters of other alphabets,
  invisible characters) ask as well.
- Assistant: the text goes only in the field that was clicked, or in the one that the click opened: if that field is
  gone or the cursor is elsewhere nothing is written or deleted, and Grillo says so; if the assistant then writes
  elsewhere, you hear in which field. What was stopped is said to be not done only if nothing after it may have done the
  same; otherwise you hear that a step was stopped and to check the result. After an action that failed or that you
  refused, the others of the same step are not done. The assistant now knows whether a check box, a radio button or a
  tab is on. A button behind a dialog is no longer pressed, nor said to be. On the Mac the active field is asked to the
  program in front: on some Macs the system never answers, and nobody noticed that it had changed.
- The pictures of the screen for the model: password fields could stay uncovered, and no longer do, in a window in front
  of the one described, in a browser just opened or going to another page, in a page that scrolls and, on the Mac, in
  long pages. When it cannot be known whether they are all covered, the picture is not taken, and Grillo says why (it
  said that the model did not know the name). On the Mac long pages are also much faster. A picture takes about a
  second.
- Assistant: the text of a PowerShell command that breaks or does not finish in time no longer ends up in the log.

## 0.2.18 (2026-12-21)

- mp3DirectCut: Space and S say where playback got when they stop it; B and N say «Selection start» and «Selection
  end», also during playback, when Grillo said nothing; Up and Down say which edge of the selection they reached.
- Dates: more ways to write them are said with the name of the month, not as «02»: 1/02, 1.02.26, 10 02 2026,
  10 / 02 / 2026, and in file names 10_02_26 or 10-02-26. A number such as 02 in a file name reaches the voice in words
  («zero two»): some Windows voices could take the separate digits for a date.

## 0.2.17 (2026-12-20)

- Thunderbird: the text of a message is read in browse mode, as a web page; the list, the folders and the window where
  one writes keep Thunderbird's keys. Another message is read from its start. A thread says when it is collapsed or
  expanded, a row marked as read is not said twice, the remote content bar is said with its first button, and the
  status bar is quiet (Grillo plus End still reads it). Tried with Thunderbird 162.
- Web pages, in browse mode: Control plus Home and End go to the start and the end of the page; a list's bullet is
  not said alone; an image link without a description is called by its address; the place of an image or an attachment
  is not spoken.
- Assistant, new and wanting testers' feedback: a hands-free conversation. With «Grillo+V opens a conversation» in the
  settings (off by default) you press Grillo+V once and talk; it closes with «that's all», Grillo+V or a silence. It uses
  Whisper on the computer; confirmations stay on the keyboard.
- macOS: the assistant reads web pages as on Windows (read_page, ask_page, browse_goal, and click by their numbers);
  a field clicked in a page takes the focus; Grillo plus D and Shift plus D say when the Screen Recording permission
  is missing instead of describing the wallpaper.
- Assistant: a tool argument that the model leaves empty (null) takes its default, on Windows and on the Mac: some
  models sent it so, and the tool failed.
- The log says how long the recorded speech was and how long Whisper took to transcribe it (numbers only).
- mp3DirectCut: after the arrows, Page Up and Down, Home and End Grillo says the new position; after B, N, Control plus
  A and the other selection keys the selection; after Delete what was cut. Grillo plus P, read selection and the status
  bar command work there too.
- Programs without their own support, on Windows: after a key Grillo says what changed in the text fields and
  short labels of the window, when the focus says nothing by itself (setting «Say what changes in programs without
  their own support»). Grillo plus Shift plus P follows an element in a program: Grillo says it when a key changes it,
  and Grillo plus P reads it.

## 0.2.16 (2026-12-19)

- Assistant: a click, Enter or Space on a button, a link or a menu item without a name asks first, and so does OK
  (Continue, Proceed) in a dialog that asks about deleting, replacing, losing changes, sending, paying or uninstalling.
  The confirmation says the dialog's question. On Windows only the standard dialogs.
- Assistant: keys and text go only where it saw them going. If a notification, a dialog or you moved the focus in the
  meantime, it sends nothing and is told where the focus is now.
- Web pages, in browse mode: Right and Left read the text of the element a letter at a time, Control plus the arrows
  (Option on the Mac) a word at a time; Grillo plus K, Shift plus K and L read there, and the rotor has characters and
  words. Shift with the arrows still selects. On Windows this is the only change: Right, Left and Control plus the
  arrows in browse mode are now Grillo's, as in NVDA.
- macOS: browse mode in the pages that apps show (Mail, Teams, Slack, Discord, WhatsApp, Notion); in focus mode Esc
  goes to the app, and Grillo plus Space is remembered for each app while Grillo runs.
- macOS: Grillo plus End reads the texts at the bottom of the window, Grillo plus E names an element also without an
  identifier, and Grillo plus Shift plus T turns on the rotor on the trackpad.

## 0.2.15 (2026-12-19)

- Dates and times are said in words: «12/03/24» is «12 marzo 24», not «twelve slash zero three», with every separator,
  two or four digit years, short months and weekdays, seconds and ranges. A date and its time are said apart
  («5 marzo 2026, ore 9 e 5»). The dates of Explorer and Properties are read too.
- «What time is it» says «le 9 e 5» in Italian; a spin box says «5», not «zero five»; the date of the Date and Time
  control panel is read.
- Web: a date field keeps browse mode, and each part says its value.
- Windows: the calendars that were silent speak. WinForms month calendar and date picker (Left and Right say the
  part), the taskbar calendar (weekday and month of each day), the WPF date picker (its field has a name, Grillo plus B
  reads each day once).
- Windows: a dialog that opens says its message, not only its button.
- macOS: screen review (Grillo plus Shift plus B, Grillo plus Shift plus R) and the Apple OCR; date pickers say their
  date; Option plus arrow says the word it reaches.

## 0.2.14 (2026-12-18)

- macOS: `python -m grillo` starts the whole Grillo, as on Windows: reader, assistant, the icon in the menu bar, the
  settings window and the first-start wizard. Grillo plus N, Grillo plus 1, Grillo plus H and the assistant's keys work
  on the Mac too. If the reader stops it starts again, and VoiceOver is left as it was.
- macOS: an Apple voice can be the reader's voice.
- macOS: Tab reaches every control of Grillo's windows, and combo boxes say their label and value.

## 0.2.13 (2026-12-17)

- Windows: in copies and installations Grillo says how far the progress bar is, every 10%, then how it ended and where
  the focus is. Setting «Progress of operations»: voice, only the end, off.
- The display firmware builds again with the current ESP32 tools, whose versions are now fixed.

## 0.2.12 (2026-12-17)

- The voice speaks at once at start: while Piper loads, the sentences are said by the system voice.
- macOS: after a minute of silence Grillo lets the audio output rest, and the Mac can go to sleep by itself.
- Very large web pages are read again less often.
- A mistake of Grillo's own code that used to pass in silence leaves a line in the log, without texts of the screen.
- The installer brings `tools\diagnosi.bat`, for the programs Grillo cannot read.
- The display board speaks Grillo's language (firmware 0.4, to be flashed by hand).

## 0.2.11 (2026-12-17)

- Everything in the language chosen; names for more letters and symbols in spelling; clearer sentences.

## 0.2.10 (2026-12-16)

- The next key no longer waits for a long sentence. A program that does not answer is said once. The voice goes on from
  another output if its own disappears. Grillo+Esc stops the assistant while the model answers.

## 0.2.9 (2026-12-16)

- Security: the assistant asks in more cases, the logs no longer hold your texts, imported settings ask before new
  addresses, stricter updates for all users.

## 0.2.8 (2026-12-16)

- The installer is 195 MB instead of 1.78 GB: voices and models are downloaded only if you ask.

## 0.2.7 (2026-12-16)

- Grillo+U works again and can fetch the installer. The installer asks for an administrator.

## 0.2.6 (2026-12-15)

- The Windows permission prompts (UAC) are read, with the all-users install. Many fields that were silent, lists with
  columns, selection, lock keys. A preview for macOS from the source code. Use 0.2.7 instead: 0.2.6 does not see later
  versions.

## 0.2.5 (2026-12-14)

- The console is read again on Windows 10. Administrator windows say why Grillo is silent.

## 0.2.4 (2026-12-14)

- The graphs of Task Manager can be explored.

## 0.2.3 (2026-12-14)

- Spelling. Audacity and REAPER. Programs started as administrator (uiAccess). Security: a standard user can no longer
  override the policies for the others.

## 0.2.2 (2026-12-06)

- The reader closes at once with the Windows voices too. Command-line options in English.

## 0.2.1 (2026-12-06)

- Grillo speaks English and Italian. Choice of microphone and output. LibreOffice and the command prompt.

## 0.1.x (until 2026-12-05)

- The first versions, in Italian only: see the releases page.
