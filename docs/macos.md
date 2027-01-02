# Grillo on macOS (preview)

Grillo is a Windows program. On a Mac the **whole Grillo** starts from the source code: the screen reader, the voice
assistant and the icon in the menu bar, with the Grillo menu, the settings and the first-start guide. The installer
and the updates are Windows only: on the Mac Grillo is updated with `git pull`.

## What the assistant does

- Talking and typing to the assistant, the voice (Kokoro, Piper) and the transcription on the Mac.
- Reading the window in front (`read_screen`, `read_text`) and clicking its controls (`click`), through the
  accessibility of macOS; `look_at_screen` and the Apple OCR (RapidOCR if Vision is missing) for what the
  accessibility does not show.
- Opening and closing apps (Italian and English names: "calcolatrice", "blocco note" opens TextEdit), listing the
  windows and bringing one to the front, pressing keys and writing text, searching files with Spotlight, the
  volume, the media keys, locking the Mac, sleep, restart and shut down (they ask first), the clipboard, opening
  web sites, timers.
- The shortcuts follow the Mac: `cmd+c`, `cmd+v`, `cmd+f`. The ones that close, quit, send or move to the Trash
  (`cmd+w`, `cmd+q`, `cmd+enter`, `cmd+backspace`) ask for confirmation.

- Web pages as on Windows: `read_page` reads the page in front with its links, fields and headings numbered, and
  `click` uses those numbers (a field takes the focus, a link is followed, an element just outside the view is
  scrolled to first and never clicked in the toolbar); `ask_page` answers a question from the text of the page,
  `browse_goal` says whether a mission on a site has arrived. They read the page with the engine of browse mode, so
  they should work also in the pages that apps show, but they have been tried only in Safari: on Wikipedia with
  `gpt-oss-120b` a page was read in about 0.2 seconds, a step of the model took 1-4 seconds, `ask_page` about 6
  seconds, `browse_goal` about 10. A text field clicked with `click` takes the focus, also when it was read with
  `read_screen`: this too was checked only in Safari.

### Shell commands

Where Windows has PowerShell, the assistant on the Mac has the shell (zsh). **Every command asks first**, and the question
reads the whole command, with its signs in words: `a > b` is «a space greater than space b». A letter that is not of the
alphabet of Grillo's language is named, as in an address that only looks like the real one; an accented letter of
Italian is named after its word. **The yes counts only when the question has been read to the end**; a no, or Esc,
counts at once. If you silence the voice halfway, pressing Y reads it again from the start. The braille display shows
the command as it is written. Before the command, Grillo says if the command can delete files, download and run
something, change settings, close programs or run a file. This warning does not recognize everything: listen to the
command.

The command runs in a sandbox of macOS, which also holds the programs it starts. From there it cannot:
- become administrator (`sudo`), nor use `ps` and `top`;
- command other apps, open them, read the screen, press keys or use the clipboard;
- read the keychain and Grillo's `.env`;
- change Grillo, its settings, its Python and the libraries it loads, or the files that run by themselves later
  (`LaunchAgents`, `.zshrc` and the other files of the shells, `.ssh`), also through the links that lead to them.
  This list cannot be complete: if your `.zshrc` loads a file of yours from somewhere else, a command can change that file.

A command lasts at most 60 seconds, and then what it started is closed, also if Grillo has fallen meanwhile. If something
does not let itself be closed, Grillo says that the command is not finished. Commands longer than 1000 characters, or with
invisible characters, are refused: they cannot be judged by ear. If macOS does not start the sandbox, no command runs.
«Allow shell commands» in the settings, Security and privacy, turns them off.

**The sandbox does not protect your files and the network**: after your yes a command can delete your documents or send
them to the internet, as on Windows. It can also leave a file that does harm if you open it later. The keys of the
services are kept out of the environment of Grillo's processes, where a command could read them; a key you export in your
shell stays in the environment of the other programs started from there.

The sandbox is `sandbox-exec`, which Apple calls deprecated; it was tried on macOS 15 with an Intel processor.

## What the reader does

It says the element that has the focus, what changes after a key, the text at the cursor, the menus and the
notices of the apps, with most of the commands of [the reader's guide](reader.md); those that do not work are
[listed below](#not-yet-in-the-mac-reader). The Grillo key is Caps Lock. While the
reader runs VoiceOver is off: Grillo turns it off at the start and turns it on again when it closes, if it was on.
Grillo + F5 hands the Mac to VoiceOver, and back.

**Windows that show only pixels** (a remote desktop, a virtual machine, a program drawn by hand) are read with
the Apple OCR (Vision), on the Mac and without a model: Grillo + Shift + B reads their text, Grillo + Shift + R turns
the window into a list of texts, icons and boxes to go through with the arrows and click with Enter (Shift + Enter
double click, Control + Enter right click, as Control + click is on the Mac; also Shift + F10, which on an Apple
keyboard needs Fn, because F10 alone mutes the Mac), and Grillo + B goes to the pixels by itself when a window
exposes almost no text. It needs the Screen Recording permission: without it Grillo says where to give it. Measured
on a Mac with Apple silicon: the first text after about 0.5-0.8 seconds, the review ready in about half a second.

**Web pages** are read in Safari, Chrome and Firefox. Edge is handled as Chrome, but it has not been tried.

- In browse mode the keys are [those of Windows](reader.md#keys-without-the-grillo-key): H the next heading, K the
  next link, F the next field, T the next table, with Shift backwards; the up and down arrows move one element at a
  time; Enter or Space activates. The rotor has headings, links, fields, buttons, landmarks, characters and words.
- The right and left arrows read the text of the element a character at a time, **Option** + right and left a word
  at a time (Control + arrows changes desktop on the Mac). At the end of the text you go on to the next element with
  text. Grillo + K, Grillo + Shift + K and Grillo + L read the word, the character and the text there. Shift with the
  arrows, and Shift + Option, stay with the browser, to select.
- In a text field the letters go to the field. Esc goes back to browse mode, Grillo + Space changes mode by hand.
- In a password field macOS keeps the keys for itself, in every app: Grillo says so, and its commands do not work until
  you leave the field with Tab. On a page F and E only bring you to the field, so the letters are never typed into it:
  Enter puts the focus there.
- In tables **Ctrl + Option + arrows** move one cell at a time. When the column changes you hear its header first.
- The parts of a page that change by themselves (live regions: a notice, a new message in a chat) are read when they
  change: only what is new, wherever it is. The urgent ones interrupt what is being said. The rules are in
  [reader.md](reader.md).
- The letters are Grillo's only with the focus in the page: in the address bar, in a menu and in another app they
  do what they always do.
- The start of the page is read first, so the keys work before the rest is there: after about 0.1 seconds on a
  GitHub page, half a second on a Wikipedia page of 27,000 elements.

### Web pages in apps

Many Mac apps show a web page inside their window: a message in Mail, the chats of Teams, Slack, Discord and
WhatsApp, the pages of Notion, the previews of VS Code. Where the focus is in such a page, browse mode works as in a
browser, with the same keys.

- In the fields you write: the letters go to the app.
- The parts that work with their own keys stay with the app: lists, trees, tabs, menus, grids and toolbars, and
  whatever the page declares an «application». There the letters and the arrows do what the app wants, as in NVDA.
  Outside the page (the sidebar of Mail, the list of the messages) the reader is the usual one.
- In focus mode **Esc goes to the app**: it closes a thread, a menu, the emoji picker. Grillo + Space goes back to
  browse mode. In the browsers Esc is still Grillo's.
- **Grillo + Space** in the page of an app puts it in focus mode, and Grillo remembers it for that app while Grillo
  runs, until Grillo + Space again: in an app where browse mode gets in the way you turn it off once.
- The Electron apps (Teams, Slack, Discord, VS Code) show their accessibility only when asked: Grillo asks.

### Other commands of the Mac reader

- **The status bar** (Grillo + End): Mac apps have no status bar of their own, so Grillo reads the texts at the bottom
  of the window, from left to right, as Finder shows them with View › Show Status Bar. Without any, «No status bar».
- **Giving a name to an element** (Grillo + E, Grillo + Shift + E) works also when its app gives it no identifier:
  Grillo recognizes it by the app, its kind and its place in the window. `labels.json` is the same as on Windows.
- **The rotor on the trackpad** (Grillo + Shift + T): the gestures of
  [the reader's guide](reader.md#the-rotor-on-the-touchpad), with the built-in trackpad or a Magic Trackpad. Grillo reads the fingers by itself: no trackpad setting is
  needed or changed. While it is on the pointer stays still and does not click; Esc or Grillo + Shift + T free it at
  once, and if Grillo falls macOS frees it by itself. The gestures with three and four fingers stay with macOS.

### Not yet in the Mac reader

- With `--reader` alone (not the whole Grillo): the keys that need the assistant or the icon (Grillo + V, H, Esc,
  N, D, Shift + D, R, G), and Grillo + 1 says the commands aloud instead of opening the window.
- Braille displays.

What the reader does for single Windows programs is not on the Mac, by choice: those programs, or the way they talk to
a screen reader, are Windows only. These are the charts of Task Manager (Grillo + Shift + G), the position in
Audacity (Grillo + P), LibreOffice through IAccessible2, and Java programs through their bridge.

In the whole Grillo the keys that ask the assistant's model were tried on a Mac (macOS 15) with an OpenAI-compatible
service: the summary (Grillo + R) and the answer to a written question (Grillo + G) with `gpt-oss-120b`, the summary
in about 4 seconds. Describing the screen (Grillo + D) and an image (Grillo + Shift + D) need the Screen Recording
permission: without it Grillo says where to give it and sends nothing to the model. The model that sees the images
was `gemini-3.1-flash-lite` (an answer in about 6 seconds; `gemini-2.5-flash-lite` is no longer offered); the
description of a real window has not been tried yet, because the Mac of the test had no Screen Recording permission.

The hands-free conversation (the setting «Grillo+V opens a conversation», off by default) is new and not yet tried on a
Mac by testers; see [the conversation](assistant.md#the-conversation).

Talking to the assistant (Grillo + V) works: it was tried on a Mac with Apple silicon with `gemini-3.5-flash-lite`
(`gpt-oss-120b` had reached its daily limit), and the conversation keeps its context from one question to the next.
Whisper `small` runs on the processor: about 1-2.3 seconds for 2-3 seconds of speech. It misheard short sentences,
2 of 4.

## Starting it

Python 3.12 and the libraries of `requirements-mac.txt`, then Grillo from Terminal:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-mac.txt
.venv/bin/python -m grillo
```

This is the normal start: the screen reader speaks within a couple of seconds, then the icon appears in the menu bar
(Grillo has no icon in the Dock) and the assistant starts. Only one Grillo runs at a time. Control C in Terminal, or
Grillo + Q, or "Exit Grillo" in the menu, closes all of it: Caps Lock goes back as it was, and so does VoiceOver,
with two exceptions. If the Mac was handed to VoiceOver with Grillo + F5, or Grillo gave up restarting a reader that
kept closing, VoiceOver stays on after Grillo closes, even if it was off when Grillo started: turning it off would
leave the Mac silent.

- The first time the **first-start guide** opens by itself: the voice, the speed, the assistant's service and key,
  the microphone. Grillo + N, "Guided setup", opens it again.
- **The voice**: Piper, if its voice is on the disk, or one of the **Apple voices** of Grillo's language (Alice,
  Federica, Luca…). It is chosen in the guide or in the settings, Reader voice.
- `python -m grillo --settings` opens the settings: in the Grillo that is running, or alone if Grillo is closed.
- Grillo + N opens the Grillo menu, Grillo + 1 the window with the commands, Grillo + U says that on the Mac Grillo is
  updated from its source code.
- If the screen reader closes by mistake, VoiceOver speaks at once and Grillo starts the reader again (after a few
  seconds it turns VoiceOver off). If it keeps closing, the system voice says so and VoiceOver stays on:
  Grillo turns it on if it is not running, even if it was off when Grillo started. If the
  Mac was handed to VoiceOver with Grillo + F5, it stays so.
- A known defect: after the screen reader has restarted, the first Grillo + F5 can be lost. If nothing happens,
  press it again.

For development, `--console` and `--overlay` start the assistant alone, with the console or the glass card, and
`--reader` the screen reader alone, which needs no API key. The API key and the models are set as on Windows (in the
settings, or `.env`, see [configuration.md](configuration.md)).

## Permissions

macOS gives the permissions to the program you start Grillo from (Terminal), not to Python. The first time, in
**System Settings › Privacy and security**:

- **Accessibility**: to read the windows and press keys. Without it the assistant talks, but does not act, and the
  reader cannot read.
- **Input monitoring**: for the reader, to hear the keys.
- **Screen recording**: for `look_at_screen`, the text read from the pixels (Grillo + Shift + B), screen
  review (Grillo + Shift + R) and the descriptions of the model (Grillo + D, Grillo + Shift + D).
- **Microphone**: macOS asks by itself the first time Grillo listens.

Grillo says at start which one is missing and opens its page. After turning it on, start Grillo again.

## How it is made

`grillo/desktop.py` gives the tools the same calls for the windows on both systems. `grillo/mac/` has what is
Mac only: `ax.py` (windows and controls with AXUIElement, the same kinds of control as UI Automation),
`keyboard.py` (keys, text and clicks with Quartz events), `system.py` (apps, volume, lock, shutdown, Spotlight)
and `permissions.py`. For the reader: `events.py` (the focus, the text and the notifications of the app in front),
`keys.py` (the Grillo key and the keys heard), `web.py` (the web pages) and `vision_ocr.py` (the Apple OCR, which
reads the picture at full Retina resolution and answers in points). On Windows nothing changes: the tools
and the reader still call the same Windows functions.

The whole Grillo is the same four processes as on Windows (`supervisor.py`, the core, the interface, the assistant),
connected by the same channel (`channel.py`): on the Mac a Unix socket in a folder only the user can open, with the
same random key. The single instance is a lock on `grillo.lock` in the data folder. The supervisor keeps whether
VoiceOver was on when Grillo started, and gives it to each core it starts (`GRILLO_VOICEOVER_AT_START`,
`GRILLO_HANDED_OVER`); after a fall it starts the new core only when the guardian of the old one has put Caps Lock and
VoiceOver back, also when the old core fell before it was ready (the guardian is found by its command line). A core
closed to start again (a reader setting, Finish in the guide) does not turn VoiceOver on: the new one would turn it
off again, and two voices would speak meanwhile.

The tests that need macOS (`tests/test_mac_*.py` and a few others) are skipped on Windows.
