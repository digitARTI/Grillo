# grillo_nvdactl

The program that receives what applications say to NVDA. It hosts the local service that
`nvdaControllerClient.dll` talks to (name `NvdaCtlr.<session>.<desktop>`) and passes the text to
Grillo's reader on standard output. `grillo/receivers.py` starts it and closes it.

It is a separate program, and not a library inside the reader, because Windows leaves the name of the
service to the process that opened it for as long as that process lives: to leave it to the real NVDA,
the process must exit.

## Files

| File | What it is | License |
|---|---|---|
| `nvdaController.idl`, `nvdaController.acf` | NVDA's interfaces, copied without changes from `nvaccess/nvda` (`nvdaHelper/interfaces/nvdaController/`, branch `master`, 2026-12-04) | LGPL 2.1, by NV Access |
| `nvdactl.c` | The program | GPL-3.0-or-later, Grillo's |
| `compila.ps1` | The build script | GPL-3.0-or-later, Grillo's |

The code of the service inside NVDA (`rpcSrv.cpp`, `nvdaController.cpp`, GPL v2) was not copied.

## Building

You need MSYS2 with `mingw-w64-x86_64-gcc` and `mingw-w64-x86_64-tools` (which brings `widl`):

    powershell -ExecutionPolicy Bypass -File nativo\nvdactl\compila.ps1

The result is `nativo\grillo_nvdactl.exe`, which is in the repo already built: the compiler is not needed to
work on Grillo or to make the package. It is outside `grillo\` because updates bring only the code and cannot
contain programs: `tools\create_package.py` puts it in the package, next to `avvio.py`. Whoever installed Grillo
before it existed does not receive it with an update: their NVDA receiver stays off until they reinstall.

SHA-256 of the program in the repo:

| File | SHA-256 |
|---|---|
| `grillo_nvdactl.exe` | `a4d7bcd4bcf2293d91a437d761f52fe6d311ac946a253303a80bf21063392276` |

It says which file was checked in, not that it comes from this source: this copy was built with the build time inside, and
the compiler version was not noted, so a new build has another SHA-256. The script now leaves the build time out: whoever
replaces the program writes here its SHA-256 and the output of `gcc --version`, and raises `BASE`
([docs/releasing.md](../../docs/releasing.md)).

`widl` does not know the `[callback]` attribute: the script removes from the working copy of the IDL the
single line of `onSsmlMarkReached`, which Grillo never calls. It is the last function of its
interface, so the numbers of the others do not change.

## What it answers

| Function | Answer |
|---|---|
| `testIfRunning` | 0 |
| `speakText` | 0, and a line `testo<TAB>…` to the reader (at most the first 20,000 characters) |
| `speakSsml` | 0, and a line `ssml<TAB>…`; symbol level, priority and bookmarks are ignored |
| `brailleMessage` | 0, and a line `braille<TAB>…`: the reader shows it on the braille display as a notice |
| `cancelSpeech` | 0, without doing anything |
| `getProcessId` | the process of this program |
| `isSpeaking` | 120 (not implemented) |

Tested on 2026-12-04 on Windows 11 with the 64-bit and 32-bit client of NVDA 2026.2. Not tested:
`isSpeaking` (it is in the clients from NVDA 2026.3 on).
