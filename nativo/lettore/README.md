# grillo_lettore

The program that starts Grillo's core (`grillo --core`) with the uiAccess permission, the one needed to
read the apps started as administrator. The manifest asks for the permission; Windows grants it only to a
signed program in a protected folder (`Program Files`), that is, in the install for all
users. The supervisor starts it (`grillo/supervisor.py`).

It starts nothing else: assistant, interface and supervisor remain normal `pythonw.exe` processes.

## What it does

1. DLLs are looked for only in Windows, in its own folder and in `..\nativo` (`SetDefaultDllDirectories`,
   `AddDllDirectory`): the inherited `PATH` does not count for DLLs.
2. It builds a closed environment. Only a fixed list of Grillo's variables stays (`GRILLO` in the source:
   `GRILLO_CHANNEL`, `GRILLO_MUTE`, `GRILLO_LANGUAGE`...) and one of the user's variables (`KEEP`: `TEMP`,
   `USERPROFILE`, `LOCALAPPDATA`, `APPDATA`, `BRLAPI_AUTH`...). `GRILLO_SETTINGS` and
   `GRILLO_POLICIES` do not pass (nor do `GRILLO_IMPOSTAZIONI` and `GRILLO_CRITERI`): they are for the tests and
   would get around the PC's policies. The other variables are recomputed and never inherited:
   - `SystemRoot`, `windir` and `SystemDrive` come from Windows, and `COMSPEC` is the `cmd.exe` of System32;
   - the protected folders are read from HKLM: `ProgramFiles`, `ProgramFiles(x86)`, `ProgramW6432`,
     `CommonProgramFiles*` from `...\Windows\CurrentVersion`, `ProgramData`, `ALLUSERSPROFILE` and `PUBLIC` from
     `ProfileList`. The core looks for files there (the policies in ProgramData, LibreOffice's accessibility
     DLL), and so do the COM servers. A missing value removes the variable;
   - `PATH` becomes `System32;Windows;System32\Wbem;<install>\nativo`, so programs started
     by name are looked for only there too;
   - `PATHEXT` goes back to the Windows default.
   Everything else disappears. Among the rest: `__PYVENV_LAUNCHER__` (even with `-I` Python takes it as its own
   executable, and with it another `._pth` or another `pyvenv.cfg`), `PYTHON*`, `QT_*`, `OPENSSL_*` and
   `JAVA_HOME` (the core would look there for the Java bridge).
3. The current folder becomes the install folder.
4. It loads `python312.dll` by the full path of its folder.
5. It starts Python isolated: `-I -X utf8 -c <startup>`. The startup code puts the install folder (the parent of
   the folder of `python312.dll`) first in `sys.path`, sets
   `sys.argv = ["grillo", "--core"]` and runs the `grillo` package as `__main__`.
6. It accepts a single argument: the uuid of the start file written by the supervisor (see below). If it is a uuid4
   written the way Python writes it (`8-4-4-4-12` lowercase hexadecimal digits, version 4), the core receives
   `--start-file <uuid>` and the `GRILLO` variables of the environment go away (also those of `HKCU\Environment`,
   which AppInfo passes on): they come only from the file; anything else on the command line is ignored. It returns
   Python's exit code. Codes of its own: 120 if `python312.dll`
   does not load, 121 if `Py_Main` is missing, 122 if a path is too long or the install folder
   cannot become the current one, 123 if it cannot set up the environment.

It is a "window" program (`/SUBSYSTEM:WINDOWS`): it does not open a console, like `pythonw.exe`.

## The start file

A uiAccess program can be started only with `ShellExecuteEx`, which goes through the AppInfo service. AppInfo does
**not** pass the caller's environment to the new process, but the user's default one (tested on Windows 10 22H2):
Grillo's variables, `GRILLO_CHANNEL` included, would not arrive. For this reason:

0. only a **non-elevated** supervisor uses the launcher. If Grillo runs as administrator (an elevated token, or an
   administrator that UAC does not split: UAC off, the built-in Administrator; `core_launch.elevated`), the core
   starts with `Popen` and its environment, without launcher or start file: an elevated core already reads the apps
   started as administrator. The supervisor's log says each time which way it took ("The core starts with the
   uiAccess launcher" or "This Grillo is elevated: the core starts without the uiAccess launcher…"), and the
   diagnostics say "readable";

1. the supervisor writes `%LOCALAPPDATA%\Grillo\avvio\<uuid4>.json` (the folder given by `SHGetKnownFolderPath`, not
   the environment variable), a new file that never overwrites another one, with only the variables of the
   `GRILLO` list above (in Python: `START_VARIABLES` of `grillo/core_launch.py`, a test compares them). It does so
   without ever following a junction, because a normal program of the user can write in `%LOCALAPPDATA%` too (an
   elevated supervisor never writes here, point 0; the precautions stay anyway):
   - `Grillo` and `avvio` must be real folders, not junctions or links (if they are missing it creates them);
   - the file is created by handle (`CREATE_NEW`, without following reparse points), at first with a DACL only for
     SYSTEM; if its final path is not the expected one, it is deleted through the same handle and the start falls back;
   - only then are the data written and, still on the handle, owner = the token's user and DACL user + SYSTEM;
   - the cleanup of old files opens and deletes by handle, and only if the file really is in `avvio`;
2. it passes the launcher **only the uuid**, never the key: any program can read the command line of a
   process;
3. the launcher checks the uuid and passes it to the core (point 6 of "What it does");
4. the core opens the file by handle, without following reparse points, and checks on the handle that:
   - the final path (`GetFinalPathNameByHandle`) is exactly `<LOCALAPPDATA>\Grillo\avvio\<uuid>.json`, with
     `LOCALAPPDATA` the one of `SHGetKnownFolderPath`: no junctions from there down;
   - the owner is the token's user.

   The known folder does **not** come from the token: `SHGetKnownFolderPath` reads `User Shell Folders` in HKCU, which
   the user can change. The path check rules out junctions below that folder, not
   the user moving it. The real guarantee is the owner: a file of the token's user, which only that user (and SYSTEM)
   can write. A program of the same user can still read or prepare a start file, just as it can already
   read the environment of the core without uiAccess (accepted risk, below). The core also checks that the file:
   - has a single link and is at most 64 KiB;
5. it reads it through the same handle, deletes it (`FILE_DISPOSITION_INFO` on the same handle) and puts in the
   environment only the names in the list. If the file is missing or a check fails, it writes so in the log and stops
   as when the channel key is missing (code 3): the supervisor falls back to the core without uiAccess;
6. the supervisor, at every start, deletes the start files left for more than a minute (only those named
   `<uuid4>.json`).

Without the launcher (per-user install, or the fallback) the core starts with `Popen` and its environment, as
always: there is no start file.

Accepted risk: for a few moments the channel key is in a file that the programs of the same user
can read, as already happens with the environment of the core without uiAccess. The channel still limits the commands
that arrive while an administrator app is in the foreground (`grillo/command_gate.py`).

## Remaining risks

`TEMP`, `TMP` and the user's folders come from whoever starts it. They still point to
folders of the user, and none of them makes it load code.

## Files

| File | What it is | License |
|---|---|---|
| `grillo_lettore.c` | The program | GPL-3.0-or-later, Grillo's |
| `uiaccess.manifest` | The manifest of `grillo_lettore.exe`: `uiAccess="true"` | GPL-3.0-or-later, Grillo's |
| `prova.manifest` | The same, with `uiAccess="false"`: for `grillo_lettore_prova.exe` | GPL-3.0-or-later, Grillo's |
| `compila.ps1` | The build script | GPL-3.0-or-later, Grillo's |

## Building

You need MSVC for x64: Visual Studio 2022, or its Build Tools, with the C++ x64 tools. The script finds
`vcvars64.bat` with `vswhere`, or you give it with `-VcVars`:

    powershell -ExecutionPolicy Bypass -File nativo\lettore\compila.ps1

The results are `nativo\grillo_lettore.exe` and `nativo\grillo_lettore_prova.exe`, which are in the repo already
built: the compiler is not needed to work on Grillo or to make the package. They are built with `/MT`, so
the program depends only on `KERNEL32.dll`, without `vcruntime140.dll`.

`tools\create_package.py` puts `grillo_lettore.exe` in the `python\` folder of the package, next to
`python312.dll`. `grillo_lettore_prova.exe` does not go in the package: without the permission, it can be started from
any folder and without a signature, and only the tests use it (`tests/test_launcher_windows.py`).

Updates bring only the code and cannot contain programs: the launcher comes only with the
full installer (a change to the programs in `nativo\` needs a new `BASE`, see `tools/publish_release.py`).

It is built with `/Brepro` (compiler and linker): no date and time in the program, so the same source with the
same compiler gives the same bytes. Whoever rebuilds it can compare the SHA-256 values below.

Built on 2026-12-13 (redone after the live test: the uuid of the start file) with the Visual Studio 2022 Build
Tools (v143: `cl` 19.44.35230, `link` 14.44.35230.0) on Windows 10, twice with the same result, tested with
`tests/test_launcher_windows.py`, `tests/test_supervisor_windows.py` and `tests/test_start_file_windows.py`:

| File | SHA-256 |
|---|---|
| `grillo_lettore.exe` | `c8df82d23d01a42e3c86b76d05175f30536a7078253698ad21419fc467cba029` |
| `grillo_lettore_prova.exe` | `a31f8b096528012bd040efbdf790531882ca6f55eacf9ccee13d8fe1d2553f64` |
