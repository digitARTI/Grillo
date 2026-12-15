# The assistant on macOS (preview)

Grillo is a Windows program. On a Mac only the **voice assistant** works, started from the source code, in the
console or with the glass overlay. The screen reader, the installer and the updates are Windows only.

## What works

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

## Starting it

Python 3.12 and the libraries of `requirements-mac.txt`:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-mac.txt
.venv/bin/python -m grillo --console
```

`--overlay` starts it with the glass card instead of the console. The API key and the models are set as on Windows
(`.env`, see [configuration.md](configuration.md)).

## Permissions

macOS gives the permissions to the program you start Grillo from (Terminal), not to Python. The first time, in
**System Settings › Privacy and security**:

- **Accessibility**: to read the windows and press keys. Without it the assistant talks, but does not act.
- **Screen recording**: for `look_at_screen` and OCR.
- **Microphone**: macOS asks by itself the first time Grillo listens.

Grillo says at start which one is missing and opens its page. After turning it on, start Grillo again.

## How it is made

`grillo/desktop.py` gives the tools the same calls for the windows on both systems. `grillo/mac/` has what is
Mac only: `ax.py` (windows and controls with AXUIElement, the same kinds of control as UI Automation),
`keyboard.py` (keys, text and clicks with Quartz events), `system.py` (apps, volume, lock, shutdown, Spotlight)
and `permissions.py`. On Windows nothing changes: the tools still call the same Windows functions.

The tests of `tests/test_mac_assistant.py` run on macOS only; the others run on both systems.
