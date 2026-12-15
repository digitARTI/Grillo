# Grillo on macOS (preview)

Grillo is a Windows program. On a Mac the **voice assistant** works, in the console or with the glass overlay, and
part of the **screen reader**. Both are started from the source code: the installer and the updates are Windows only.

## What the assistant does

- Talking and typing to the assistant, the voice (Kokoro, Piper) and the transcription on the Mac.
- Reading the window in front (`read_screen`, `read_text`) and clicking its controls (`click`), through the
  accessibility of macOS; `look_at_screen` and RapidOCR for what the accessibility does not show.
- Opening and closing apps (Italian and English names: "calcolatrice", "blocco note" opens TextEdit), listing the
  windows and bringing one to the front, pressing keys and writing text, searching files with Spotlight, the
  volume, the media keys, locking the Mac, sleep, restart and shut down (they ask first), the clipboard, opening
  web sites, timers.
- The shortcuts follow the Mac: `cmd+c`, `cmd+v`, `cmd+f`. The ones that close, quit, send or move to the Trash
  (`cmd+w`, `cmd+q`, `cmd+enter`, `cmd+backspace`) ask for confirmation.

Not yet on the Mac: PowerShell, and the three tools that read web pages as pages (`read_page`, `ask_page`,
`browse_goal`). On a web page the assistant uses `read_screen` and `read_text`.

## What the reader does

It says the element that has the focus, what changes after a key, the text at the cursor, the menus and the
notices of the apps, with the commands of [the reader's guide](reader.md). The Grillo key is Caps Lock. While the
reader runs VoiceOver is off: Grillo turns it off at the start and turns it on again when it closes, if it was on.
Grillo + F5 hands the Mac to VoiceOver, and back.

**Web pages** are read in Safari, Chrome and Firefox. Edge is handled as Chrome, but it has not been tried.

- In browse mode the keys are [those of Windows](reader.md#keys-without-the-grillo-key): H the next heading, K the
  next link, F the next field, T the next table, with Shift backwards; the up and down arrows move one element at a
  time; Enter or Space activates. The rotor has headings, links, fields, buttons and landmarks.
- In a text field the letters go to the field. Esc goes back to browse mode, Grillo + Space changes mode by hand.
- In tables **Ctrl + Option + arrows** move one cell at a time. When the column changes you hear its header first.
- The parts of a page that change by themselves (live regions: a notice, a new message in a chat) are read when they
  change. The urgent ones interrupt what is being said.
- The letters are Grillo's only with the focus in the page: in the address bar, in a menu and in another app they
  do what they always do.
- The start of the page is read first, so the keys work before the rest is there: after about 0.1 seconds on a
  GitHub page, half a second on a Wikipedia page of 27,000 elements.

Not yet on the Mac: reading the text of a page by character and by word, the pages that other apps show (Mail,
Teams, Slack), and braille displays.

## Starting it

Python 3.12 and the libraries of `requirements-mac.txt`:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-mac.txt
.venv/bin/python -m grillo --console
```

`--overlay` starts it with the glass card instead of the console, `--reader` starts the screen reader alone, which
needs no API key. The API key and the models are set as on Windows
(`.env`, see [configuration.md](configuration.md)).

## Permissions

macOS gives the permissions to the program you start Grillo from (Terminal), not to Python. The first time, in
**System Settings › Privacy and security**:

- **Accessibility**: to read the windows and press keys. Without it the assistant talks, but does not act, and the
  reader cannot read.
- **Input monitoring**: for the reader, to hear the keys.
- **Screen recording**: for `look_at_screen` and OCR.
- **Microphone**: macOS asks by itself the first time Grillo listens.

Grillo says at start which one is missing and opens its page. After turning it on, start Grillo again.

## How it is made

`grillo/desktop.py` gives the tools the same calls for the windows on both systems. `grillo/mac/` has what is
Mac only: `ax.py` (windows and controls with AXUIElement, the same kinds of control as UI Automation),
`keyboard.py` (keys, text and clicks with Quartz events), `system.py` (apps, volume, lock, shutdown, Spotlight)
and `permissions.py`. For the reader: `events.py` (the focus, the text and the notifications of the app in front),
`keys.py` (the Grillo key and the keys heard) and `web.py` (the web pages). On Windows nothing changes: the tools
and the reader still call the same Windows functions.

The tests that need macOS (`tests/test_mac_*.py` and a few others) are skipped on Windows.
