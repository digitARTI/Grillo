# grillo_protetto

The program Windows starts for the assistive technology registered as `grillo`
(`HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo`): it starts Grillo's secure copy
(`grillo --secure-desktop`, `grillo/secure_desktop.py`), the one that reads the Windows prompts (UAC) on the secure
desktop. It is in the `python\` folder of the install for all users, next to `python312.dll`.

The manifest says `asInvoker` and `uiAccess="false"`: it asks for no permissions. Windows starts it as SYSTEM on the
`Winlogon` desktop when a prompt opens, but also in the user's session, as the user, on the `Default` desktop
(at the "on" notice and when the prompt closes). Those copies must exit at once and silently.

## What it does

1. DLLs are looked for only in Windows (`SetDefaultDllDirectories`).
2. **Before anything else** it checks that the process is SYSTEM (`GetTokenInformation(TokenUser)` +
   `IsWellKnownSid(WinLocalSystemSid)`) and that the input desktop is called `Winlogon` (`OpenInputDesktop` +
   `GetUserObjectInformationW(UOI_NAME)`). If not it exits, with 130 or 131: no file written, no window,
   no sound, Python is not loaded. This is the path of every start in the user's session.
3. Only after point 6, when the folders are proven to be the administrators' alone: DLLs are looked for in its own
   folder and in `..\nativo` too (`AddDllDirectory`), and `..\nativo` enters `PATH` (until then only System32).
4. It builds a closed environment, as in `grillo_lettore`, but without any of Grillo's variables. Only
   `COMPUTERNAME`, `NUMBER_OF_PROCESSORS`, `OS` and the `PROCESSOR_*` ones stay. `SystemRoot`, `windir`, `SystemDrive`,
   `COMSPEC`, `PATH`, `PATHEXT` and the protected folders (`ProgramFiles`, `ProgramData`...) are recomputed from
   Windows and from HKLM, as in the reader's launcher. Python finds the user's folders again, from the known folders of
   the process, never from the environment.
5. The current folder becomes the install folder.
6. Before loading `python312.dll` it checks the code that will run as SYSTEM: in `python\` `python312.dll`,
   `Lib`, `Lib\site-packages` and `DLLs`, and `python3.dll`, `vcruntime140.dll` and `vcruntime140_1.dll` if they are
   there; in the install folder `grillo` and `grillo\__main__.py`, and `nativo` if it is there. Each one must be in
   `Program Files` (`ProgramFilesDir` of HKLM), reached without links or junctions (`GetFinalPathNameByHandleW` gives
   the same path), and it and every folder up to and including `Program Files` must be changeable only by
   administrators:
   - the owner is SYSTEM (`S-1-5-18`), Administrators (`S-1-5-32-544`) or TrustedInstaller
     (`S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464`);
   - there is a DACL (a null DACL is not enough);
   - no entry of the DACL gives another SID a right that changes things: `FILE_WRITE_DATA`, `FILE_APPEND_DATA`,
     `FILE_WRITE_EA`, `FILE_WRITE_ATTRIBUTES`, `DELETE`, `WRITE_DAC`, `WRITE_OWNER`, and for folders
     `FILE_DELETE_CHILD` (generic rights are translated first). On folders the inherit-only entries
     (`INHERIT_ONLY_ACE`) count too: `Users:(CI)(IO)(M)` on `python\` would leave the DLL alone but would make
     `Lib` and `site-packages` modifiable. The only exception is an inherit-only "CREATOR OWNER" (as on
     `Program Files`): it becomes whoever creates, and in a folder of the administrators only an administrator creates.
     On a file the inherit-only entries apply to nothing. The other entries that allow (object, callback,
     compound) must not have any of those rights, whoever they name; an entry of unknown type, or one for
     "CREATOR OWNER" or "OWNER RIGHTS" that applies, is enough to refuse. The entries that deny and the integrity label
     do not count: only what certainly belongs to the administrators is accepted;
   - any error in reading the permissions counts as a refusal.

   **Accepted risk:** the files inside these folders (the modules of `Lib`, the `.pyd` files of `DLLs`, the packages of
   `site-packages`, the modules of `grillo`) are not checked one by one. In a folder of the administrators alone,
   inherit-only entries included, creating or changing them takes an administrator; an administrator who by hand gave a
   user the right on a single file is outside this check.

   No user token: the SYSTEM token that Windows gives an assistive technology does not have `SeTcbPrivilege`,
   so `WTSQueryUserToken` fails there (1314). If the check does not pass it exits with 132, before loading any
   DLL of the install. The same rule, on the same paths, is in Python (`elevation.admin_only`,
   `secure_desktop.code_trusted`, 143), but it comes too late to protect `python312.dll`, `vcruntime140.dll` and
   the standard library: with an install in a folder the user can write (for example `/DIR=C:\Grillo`)
   whoever replaced the DLL would become SYSTEM. The installer already does not register the `ATs` key outside
   `Program Files\Grillo`; this is the second lock.
7. It loads `python312.dll` by the full path of its folder.
8. It starts Python isolated: `-I -X utf8 -c <startup>`. The startup code puts the install folder (the parent of
   the folder of `python312.dll`) first in `sys.path`, sets
   `sys.argv = ["grillo", "--secure-desktop"]` and runs the `grillo` package as `__main__`.

It ignores its arguments, `StartParams` included. It is a "window" program (`/SUBSYSTEM:WINDOWS`): it does not open a
console.

## Exit codes

| Code | Meaning |
|---|---|
| 130 | The process is not SYSTEM |
| 131 | The input desktop is not `Winlogon` |
| 132 | `python312.dll` or one of its folders is not the administrators' alone (owner and DACL, point 6), or is not in `Program Files` |
| 120 | `python312.dll` does not load |
| 121 | `Py_Main` is missing |
| 122 | A path is too long, or the install folder cannot become the current one |
| 123 | It cannot set up the environment |
| others | Python's: 140–144 are the checks of `grillo --secure-desktop` |

## Files

| File | What it is | License |
|---|---|---|
| `grillo_protetto.c` | The program | GPL-3.0-or-later, Grillo's |
| `protetto.manifest` | Its manifest: `asInvoker`, `uiAccess="false"` | GPL-3.0-or-later, Grillo's |
| `compila.ps1` | The build script | GPL-3.0-or-later, Grillo's |

## Building

You need MSVC for x64: Visual Studio 2022, or its Build Tools, with the C++ x64 tools. The script finds
`vcvars64.bat` with `vswhere`, or you give it with `-VcVars`:

    powershell -ExecutionPolicy Bypass -File nativo\protetto\compila.ps1

The result is `nativo\grillo_protetto.exe`, which is in the repo already built. It is built with `/MT`: it depends only
on `KERNEL32.dll`, `ADVAPI32.dll` and `USER32.dll`. It has no test twin: without `uiAccess` it can be started from any
folder. `tools\create_package.py` puts it in the `python\` folder of the package, and `tools/package_check.py`
refuses a package that does not have it. It comes only with the full installer (a change to the programs in `nativo\`
needs a new `BASE`, see `tools/publish_release.py`).

It is built with `/Brepro` (compiler and linker): the same source with the same compiler gives the same bytes.

### The test build

`compila.ps1 -Prova [-Uscita <file>]` builds with `/DGRILLO_PROVA` a program that does only the check of point 6,
on the install named by the variable `GRILLO_PROVA_INSTALL` (all the paths of point 6) or, if it is missing, on the file
or folder named by `GRILLO_PROVA_FILE`, with `Program Files` taken from HKLM or, if it is there, from the variable
`GRILLO_PROVA_ROOT` (a folder of the test's), and exits with 0 or 132.
The real program gets there only as SYSTEM on the `Winlogon` desktop, which an automatic test does not have:
`tests/test_secure_launcher_windows.py` builds the test build by itself (in a temporary folder) and checks
that it refuses a DLL in a folder of the user, outside `Program Files` or behind a junction, that it accepts a file
of `Program Files` that only administrators change, and that on a tree of folders with permissions chosen by the test
it gives the same verdict as `elevation.admin_only` (owner not an administrator, a right that changes things for Users,
null DACL, a "CREATOR OWNER" that applies, inherit-only entries and entries that deny); that on a whole test install
it gives the same verdict as `secure_desktop.code_trusted` (it refuses if `Lib`, `site-packages`, `DLLs`, `grillo`,
`nativo` or one of the DLLs is modifiable, or if a required part is missing); and that `Program Files` and the Windows
folders it contains pass (read only). It never goes in the package or in the repo.

Built on 2026-12-15 (point 6 on all the code, inherit-only entries included) with the Visual Studio 2022 Build Tools
(v143: `cl` 19.44.35230, `link` 14.44.35230.0) on Windows 10, twice with the same result, tested with
`tests/test_secure_launcher_windows.py`. It still depends only
on `KERNEL32.dll`, `ADVAPI32.dll` and `USER32.dll` (`dumpbin /dependents`):

| File | SHA-256 |
|---|---|
| `grillo_protetto.exe` | `0aca2fe6731822bc555fac0d70f0cd324addd3ddf4ddfa159386e103eabd8b93` |
