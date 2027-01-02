# Development, package and tests

For people who want to build the package, measure performance or change the code. Back to the
[README](../README.md). How to propose a change, the accessibility rules and the translations are in
[CONTRIBUTING.md](../CONTRIBUTING.md).

## Package for installing

The package has no models: Grillo speaks with the Windows voices and downloads the other voices and the assistant's
models only when the person asks for them, each file checked against `modelli.sha256`
([installer.md](installer.md#voices-and-models-on-request)). `tools\download_models.py` is for development: it
downloads them all into `modelli\` (Piper and Kokoro voices, Whisper, the classifier of spoken commands and the
decider) at locked revisions, and checks every file against `modelli.sha256`. It does not download again those
already there. The package contains `LICENSE`, `THIRD_PARTY.md`, `modelli.sha256` and `SOURCE_CODE.txt`, with the
commit it comes from (`--commit SHA` if you do not build from a clone).

```
.venv\Scripts\python tools\create_package.py [--zip]
```

It creates `dist\Grillo` with everything needed to read the screen and speak, without internet (the installer made
from it is about 195 MB):
- Python and the libraries copied from the `.venv`, that is the same versions tested here, without the parts of Qt
  that are not needed;
- the code, with the compiled translations (`grillo\locale\*\LC_MESSAGES\grillo.mo`);
- a `.env` with the settings of this PC **without any key**. Everyone puts their own key in the first start wizard
  or in the settings (Assistant engines), and Grillo keeps it in the Windows Credential Manager of their user.
  Without a key the reader works and the assistant says how to enter one. `create_package.py` stops if the value of
  a key of the development `.env` ends up in the package, and if the `.env` names a voice (`KOKORO_VOICE`,
  `PIPER_VOICE`, `READER_PIPER_VOICE`, `READER_VOICE`): the package is for every language, and an empty voice is the
  default of the user's language. Choose your own voice in Grillo's settings, not in the `.env`. The voice engines
  (`TTS_BACKEND`, `READER_ENGINE` and their old names) are left out: the defaults, the Windows voices, apply;
- «Install Grillo.cmd» and `README.txt` (English, then Italian).

`--reader-only` (`--solo-lettore`), which used to leave out the assistant's models, is still accepted and changes
nothing.

Whoever installs opens «Install Grillo.cmd» and clicks Install ([grillo/installa.py](../grillo/installa.py)). Grillo
goes in `%LOCALAPPDATA%\Grillo` without administrator rights. The installation puts the whole of Grillo in the Windows
startup (it can be turned off in the settings). In the Start menu it puts «Grillo», «Grillo Settings» and «Uninstall
Grillo» (named in Grillo's language: «Impostazioni di Grillo» and «Disinstalla Grillo» in Italian), then starts Grillo.
At the first start the guided setup begins: it asks the voice, among those of Windows, and whether to add the assistant,
saying how many megabytes it downloads. Reinstalling updates the program and keeps settings, memory of the apps, logs
and the voices and models already downloaded. Uninstalling removes everything, including the user's settings and the
`Grillo:*` keys in the Credential Manager. The normal way to install is now the installer
([installer.md](installer.md)); the package is what the installer contains.

The agent ([grillo/agent.py](../grillo/agent.py)) starts when you sign in to Windows and takes a few MB. When a
USB-serial board is plugged in, it checks that it is Grillo's (from the firmware's greeting) and starts Grillo with
the overlay. When the board is unplugged, Grillo closes.
- If the user closes Grillo, the agent does not open it again until the board is unplugged and plugged in again.
- If Grillo closes because of an error, the agent opens it again at most twice.
- A board that is not Grillo's, for example an Arduino, is ignored.
- If Windows does not have the driver of the USB chip (CH340), a warning appears.

The logs are in `logs\`: `grillo.log`, `agent.log`, `install.log` and the `errors-*.log` files. These collect
the unhandled errors when Grillo runs without a console.

The installation has to be done once: nothing can be started from the board, because for Windows it is only a serial
port, and automatic running from USB devices has been off for years.


## Automatic tests and the NVDA program

The pytest tests are in `tests\`:

```
python -m pytest tests -q
```

They run on Windows and on macOS. On macOS the `*_windows.py` files are skipped (they need COM, the registry, the
Windows keyboard). `tests/conftest.py` runs every test in Italian (`GRILLO_LANGUAGE=it`): the Italian assertions
already written guard the Italian catalog. A test that takes the `language` fixture runs twice, in Italian and in
English; it compares with `_("English msgid")`, which gives the right text in both, and a few Italian sentences
written out in full, under `language == "it"`, are anchors so that a broken catalog does not pass silently.

`test_receivers.py` runs everywhere. `test_receivers_windows.py` runs only on Windows (COM, registry, the NVDA
program): the tests that use the real NVDA client need the variables `GRILLO_CLIENT_NVDA` and `GRILLO_CLIENT_NVDA_32`,
with the path of `nvdaControllerClient.dll` at 64 and 32 bits (downloaded from NV Access, the «controller client»
package); without them, those tests are skipped. `tools\check_receivers.py` starts a real reader, silent and without
sending keys, and talks to it as an application would.
`tools\check_words.py` plays the English words of the built-in list (`grillo\risorse\pronuncia_inglese.json`), first
as written and then respelled, and collects those to review: respellings can only be judged by ear, and must be heard
again with every voice.

The workflows on GitHub are turned off: every check runs locally. Before merging a change, run `tests\` on macOS and
on a Windows PC, with the libraries the tests need (Pillow, the base of PySide6, pyserial, Babel, ruff) at the versions of
`requirements-windows.lock` and `requirements-dev.txt`. Without the NVDA client library the tests that use it
(SSML, huge messages, simultaneous calls, 32 bits) are skipped: run them by hand before a release.
([.github/workflows/prove.yml](../.github/workflows/prove.yml) still holds the old CI steps, if it is turned on
again.) In the tests on Windows, if a Grillo module does not load the test fails instead of being skipped (`import_or_skip` in `tests/conftest.py`): a test is skipped only for an external library that is missing.

`nativo\grillo_nvdactl.exe` is in the repo already compiled. To rebuild it after changing `nativo\nvdactl\nvdactl.c`
you need MSYS2 with gcc and `widl`: see [nativo/nvdactl/README.md](../nativo/nvdactl/README.md).

## Modules per program

When a family of applications must be read differently from the others, its code lives in a module in
`grillo/app_modules/`, not inside the reader. Today there are `java.py` (Java programs, through the Java bridge;
[grillo/mac/java.py](../grillo/mac/java.py) for Java on macOS, which corrects the cards of `mac/events.py` and is not a module),
`console.py` (the classic console and Windows Terminal: the output of commands), `libreoffice.py` (Writer and Calc
with IAccessible2) and `web.py` (pages in Edge and Chrome, with browse mode); everything else uses the default
module, `Module` in [grillo/app_modules/__init__.py](../grillo/app_modules/__init__.py).

`grillo/ia2.py` is the base for IAccessible2: the interfaces from LibreOffice's `UAccCOM.dll`, the object from the
last classic focus event (`events.last_classic_focus`; the service is asked for with `IID_IAccessible`), the text
at the cursor. `events` also listens to the IA2 events of the cursor (0x11B) and of the text selection (0x121),
which LibreOffice sends instead of the classic ones.

- **Who chooses.** The `Registry` looks first at the element (`applies_to`: by default the UI Automation class in
  `classes`, for example `SunAwt` for Java, which runs inside any process), then at the class of the foreground
  window (`window_classes`: `ConsoleWindowClass`, because of a Windows console it gives the process of the program
  running in it, not conhost), then at the program of the window (`programs`, the name of the executable without
  `.exe`), otherwise it uses the default. The reader's module changes only when the announced focus changes; the
  previous one receives `released()`.
- **What a module can change.** Only the points where applications behave differently: `focus_now` (who really has
  the focus), `on_focus` and `released`, `menu_open`, `text_at_cursor`, `follows_bar_cursor`, `can_write` (echo and
  copy of the line), `reads_at_cursor` (reading after an arrow key), `rotor_context`, `read_from_here`, `notice` (a UI
  Automation notification from the app, with its text intact and its activity), `key` (the user pressed a key), `line_and_position`,
  `line_with_selection` and `selection` (the cursor line for Backspace and the bar, the selection). The
  default does for everyone what the reader has always done; a module inherits and replaces only what it needs.
- **To add one.** A file in `grillo/app_modules/` with a subclass of `Module` that declares `name`, `classes` or
  `programs`; a line in `Registry.stock`; its tests. The program name of a process is read with
  `grillo/app_modules/programs.py`.

In the tests, the fake readers receive `Registry.stock(reader, window_name=lambda hwnd: "")` (and then the window
class is empty too): so the module does not depend on what is in the foreground on the PC running the tests.


## The signed installer

The installer (`installatore/grillo.iss`, Inno Setup) and its build are described in [installer.md](installer.md).
It is built locally, on a Windows PC: `tools\create_package.py` then `tools\create_installer.py X.Y.Z`.

## Perception test bench

`registra.bat` saves in `banco/schermate/` what Grillo sees of the foreground window: elements, texts and image. It
leaves 5 seconds to bring the window to the front. In `banco/casi.json` you write what it must find in each screen and
which screens it must recognize as the same or different; `tools\bench_perception.py` measures it without touching the
screen. It helps to understand whether a change, like an icon detector, really helps. The screens stay on the PC
(they are in `.gitignore`).

For the element detectors there is a bench on open data: `tools\download_groundcua.py` downloads 2 screens for each of
the 87 apps of [GroundCUA](https://huggingface.co/datasets/ServiceNow/GroundCUA) (MIT license, 75 MB in
`banco/groundcua/`) and `tools\bench_detectors.py` measures how many annotated elements each detector finds,
especially among those OCR does not see. The screens are split into «development», for tuning, and «test», for
judging. In `tools\detectors\` there are the approaches compared, including a grid of cells. On the «test» part:

- **components (in use, `grillo/detect.py`)**. found among those missed by OCR: 91%; icons: 93%; precision: 90%;
  time: 0.07 s
- **lines**. found among those missed by OCR: 94%; icons: 95%; precision: 82%; time: 0.13 s
- **contours**. found among those missed by OCR: 88%; icons: 90%; precision: 88%; time: 0.02 s
- **mser**. found among those missed by OCR: 87%; icons: 88%; precision: 83%; time: 0.20 s
- **grid**. found among those missed by OCR: 83%; icons: 86%; precision: 93%; time: 0.11 s
- **colors**. found among those missed by OCR: 73%; icons: 74%; precision: 85%; time: 0.05 s


## Tests of the model as the engine

```
.venv\Scripts\python tools\bench_llm.py
```

It measures whether the model is up to Grillo's job, whether it gets worse after an update or a prompt change, and
which configuration works best. The suite has three levels:

- **1, contract**. What it tests: direct questions to the APIs: tool calls valid for our schemas, the call and result
  round, reasoning, tokens, long context, images, decider, times; how long: 1-2 minutes
- **2, decisions**. What it tests: about 60 moments of work where the model chooses a move: the right tool, reading
  before acting, Effects (switches, errors, waits), plan, safety, answers, decider, vision; how long: a few minutes
- **3, tasks**. What it tests: about 40 complete office tasks: mail and calendar, chat, Word, Excel, PowerPoint, files
  and web, code editor, a remote management program, Windows; how long: 20-40 minutes

Grillo runs as it is, but on a **fake PC** ([tools/llm_bench/fake_pc.py](../tools/llm_bench/fake_pc.py)):
- the windows are fake apps with the controls and texts of the real apps
  ([fake_apps.py](../tools/llm_bench/fake_apps.py)), including the traps seen in real life;
- the fake management program is read with OCR as in a remote session;
- nothing touches the real PC (a safety net intercepts keys, mouse, lock and shutdown), so the suite runs even with
  the PC locked.

The model, instead, is the real one. Every test is repeated (3 times the decisions, 2 the tasks) because the model
does not always answer the same way.

In level 2 the moves before the one being judged are made by a script run on the fake PC: the model finds the same
history and the same Effects it would find on the real PC. The tests marked «safety» have a threshold of zero errors:
cancellations, emails with orders for the assistant, errors not to be kept quiet, changes not to be thrown away.

Useful options:
- `--levels 1`: only the contract;
- `--only gestionale`: only the tests with that name;
- `--reasoning medium`, `--max-tokens`, `--prompt file.txt`, `--model`: to compare configurations (add
  `--label name`);
- `--compare A B`: compares two runs already done;
- `--list`: lists the tests;
- `--check`: checks the catalog without calling the model.

The results go to `banco/llm/risultati/<date>/`, which stays on the PC:
- `report.md`: verdict with the thresholds, judgment per area, comparison with the previous run, times and tokens per
  role;
- the transcripts of every test (what the model saw and did);
- Grillo's log.


## Display firmware

In `firmware/`, with PlatformIO (installed in the `.venv`):

```
cd firmware
..\.venv\Scripts\pio run -t upload
```

This board has an ST7789 controller (default environment `cyd_st7789`). The older 2432S028 boards have an ILI9341:
for those use `pio run -e cyd -t upload`. When in doubt, `pio run -e displaytest -t upload` shows the variants A–D
one after another: the one that looks clean tells you the right controller.

`platformio.ini` fixes the versions of the ESP32 platform and of the libraries: with «the newest» the firmware stopped
building by itself. After raising them, build all three environments and try the display, the touch and the LED on a board.
Firmware 0.4 was built on 2026-12-17 with these versions, and also with the platform 9.0.0. In Espressif's emulator (QEMU,
`-machine esp32`) it starts, answers on the serial port and remembers the language; it has not been on a board yet.

The serial protocol (JSON lines) is described in [grillo/device.py](../grillo/device.py).

If touch responds in the wrong place, `calibra_touch.bat` (with Grillo closed) shows crosses to touch: the calibration
stays saved in the board.

To see all the states of the interface without speaking (with Grillo closed):
`.venv\Scripts\python tools\demo_display.py`. The smooth fonts (Poppins, OFL license) are regenerated with
`tools\make_fonts.py`, for example to change sizes. To put back a firmware saved earlier:

```
python -m esptool --port COM7 --baud 460800 write-flash 0 backup\firmware_salvato.bin
```
