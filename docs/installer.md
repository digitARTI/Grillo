# Signed installer (design)

Status: done and tested on Windows (silent install and uninstall). **Unsigned** for now: SignPath did not accept the
request; the releases have the installer `Grillo-Setup-X.Y.Z-unsigned.exe`, with its SHA-256. The test with a screen
reader is the owner's. Back to the [README](../README.md).

## Why

Before the installer, whoever received Grillo extracted a 1.6 GB zip and opened «Install Grillo.cmd»: a file that
cannot be signed, so Windows and the antivirus warn, and the warning must be got past from the keyboard. The goal is a
single file, `Grillo-Setup-X.Y.Z.exe`, signed with a recognized certificate, that installs with the standard Windows
pages (tested for years with NVDA and JAWS), built in a repeatable way from the public code.

## Goals

- An Inno Setup installer that replaces the zip with the `.cmd` as the normal way to receive Grillo.
- Signing with the certificate of the SignPath Foundation (free for open source projects), done by a build in GitHub
  Actions that starts when a release is published.
- Repeatable build: library versions locked in a file for Windows, and `THIRD_PARTY.md` generated from that file.
- Compatible with the code-only updater ([updates.md](updates.md)) and with the per-user folder.

## Non-goals

- No commercial certificate and no payment. No guarantee that SmartScreen stops warning: reputation is built over
  time, even with the signature.
- No installer for all the users of the PC (it would need administrator rights): it stays in the user's folder.
- The code-only update is not signed this way: the Ed25519 signature protects it, and it contains no executables.

## How it works

**The installer** (`installatore/grillo.iss`, compiled with Inno Setup, pages in English or Italian):
- it does not ask for administrator rights (`PrivilegesRequired=lowest`) and installs in `%LOCALAPPDATA%\Grillo`;
- it contains the same tree that `tools/create_package.py` produces (`python\`, `grillo\`, `modelli\`, `avvio.py`,
  licenses), compressed with LZMA2;
- if Grillo is open, it uses Inno's «close the applications», with the standard window;
- after the copy it prepares Python's `.pyc` files as `installa.py` does, removes the leftovers of old updates
  (`grillo.vecchia`, `aggiornamenti`) and creates the shortcuts in the Start menu: «Grillo» (which runs
  `python -m avvio`, with the key **Ctrl+Alt+G**), «Grillo Settings» (`python -m grillo --settings`) and
  «Uninstall Grillo». The names of these two follow the language chosen by the installer: in Italian they are
  «Impostazioni di Grillo» and «Disinstalla Grillo». A reinstall in the other language replaces them, it does not
  add a second pair;
- a check box, on by default, to start Grillo when you sign in to Windows, one, on by default, for the desktop icon,
  and one to start it at the end. A reinstall or an update keeps the previous choices; the desktop icon is on by
  default only on a first install: on an upgrade the desktop option is off, and an existing desktop shortcut is left in place. So updating an install that never offered it (0.1.1-0.1.10) does not add one. The Ctrl+Alt+G key is on the Start menu shortcut, which is always there: Windows
  reads these keys only from shortcuts in the Start menu and on the desktop, and it works even without the icon;
- uninstalling (`unins000.exe`) removes the folder, and asks whether to also remove the settings, the memory of the
  apps and the keys in the Credential Manager. **The default answer is «No», even in silent mode:** whoever uninstalls
  to reinstall, or a tool that does it silently, does not lose their keys. To remove them without questions:
  `unins000.exe /VERYSILENT /CLEANDATA=yes` (`/PULISCIDATI=si` works too, the only one the uninstaller of a version
  installed earlier knows).

**The installer's voice** (`installatore/voce.iss`, included in `grillo.iss`). Whoever installs Grillo for the first
time often does not have a screen reader yet. The installer and the uninstaller say by themselves, with a Windows voice
in the installer's language (SAPI, no extra files), which page you are on and what to press:
- at the opening the version and «Enter to go on, Esc to cancel»; then every page (folder, options with the state of
  the automatic start check box, «ready»), the progress in quarters during the copy, the preparation of Python and the
  end;
- when uninstalling, the confirmation, the question about the data («the answer already chosen is No») and that Grillo
  has been removed;
- **it is silent if a screen reader is open** (NVDA, JAWS, Narrator, or a reader that declares itself to Windows,
  Grillo included until it is stopped) and in silent mode;
- to test it without listening: `/VOICELOG=file` (or `/VOCELOG=file`, the 0.1.x name) writes every sentence to
  that file, at zero volume, even with `/VERYSILENT`.
- Limits: it does not follow every Tab inside a page and does not say Inno's error messages; the Windows warnings
  before the installer (SmartScreen) do not depend on Grillo.

**The language.** The installer pages are in English or in Italian (Inno's `Default.isl` and `Italian.isl`). Inno
chooses from the language of the Windows interface, without asking: Italian for any Italian locale, English for
every other language. The texts of the installer (task labels, info page, shortcut names, the voice) are in
`[CustomMessages]` of `grillo.iss`, in both languages. The uninstaller speaks the language of the installation. And
Grillo starts in the language of Windows (setting `general.language`, `auto` by default: see
[configuration.md](configuration.md#language)).

**The build** ([.github/workflows/rilascio.yml](../.github/workflows/rilascio.yml)), which `tools/publish_release.py`
starts after creating the draft release:
1. GitHub's Windows runner, Python 3.12, libraries from the file of locked versions;
2. `tools/download_models.py`, `tools/create_package.py` and the compilation with `iscc`;
3. the installer goes to SignPath with the official action, which signs it and gives it back;
4. the signed file is added to the **draft** release, next to the three files of the update signed with the Ed25519
   key, which is still prepared on the owner's computer with `tools/publish_release.py`: that key never goes to CI.

**The order of publication.** Nobody sees the new version until the owner presses «Publish release» on the draft:
neither the users nor the updater (which reads only published releases). So an update that needs the full package
(higher `BASE`) is not announced before the installer is there, and if the build or the signature fail nothing has
come out. The script creates the draft with the three update files and starts the CI with the exact commit; the CI adds
the signed installer; the owner checks and publishes.

**The size.** A release asset cannot exceed 2 GiB: the installer is about 1.5 GiB. `create_installer.py` stops, with a
message, if it goes over 2 GiB minus 64 MiB. If one more model made it overflow, the largest one would be downloaded at
the first start instead of being in the package.

**The locked models.** `tools/download_models.py` downloads every Hugging Face repository at a precise commit and
compares every file with its SHA-256 in `modelli.sha256`: a different file stops the build. To update a model, change
the commit in `REVISIONS` and regenerate the list with `--generate-hash`, checking the diff.

**The CI.** The Inno Setup version is fixed (6.7.1, the same as the runner image). It starts only by hand
(`workflow_dispatch`): never from pull requests or forks, so the SignPath secret is not available to other people's
code. The actions are pinned by commit, the token has read-only permissions except `contents: write` in the one job
that adds the file to the draft.

**Whoever installed from the zip.** The installer goes in the same folder and creates shortcuts with the same names:
it replaces them. The automatic start of the old installer (`-m grillo`) is removed and, with the check box on, put
back with `-m avvio`. Settings, memory and logs stay. The old uninstall from the Start menu is replaced by Inno's. To
be tested on Windows. `requirements-windows.lock` lists every library with its exact version (generated with
`pip install --dry-run --report` for Windows and Python 3.12). `create_package.py` checks that it is consistent.
`tools/generate_third_party.py` regenerates `THIRD_PARTY.md` from the file; the CI checks that the two match.

**Whoever installed 0.1.x.** The shortcuts of 0.1.x had Italian names («Impostazioni di Grillo», «Disinstalla
Grillo»), and the installers of 0.1.x had `-non-firmato` at the end of the file name. A new installer removes the
old shortcuts and writes those of its language (in Italian, the same names); the settings, the keys and the
memory stay. The package files changed name too: «Installa Grillo.cmd», `LEGGIMI.txt` and `CODICE_SORGENTE.txt`
are now «Install Grillo.cmd», `README.txt` (English, then Italian) and `SOURCE_CODE.txt`.

**The signature.** To get it you need: a public repo with an OSI license (there is one), two-factor authentication for
whoever signs, a published signing policy (`CODE_SIGNING_POLICY.md`), the thank-you line in the README and the request
to SignPath. The signer appears as «SignPath Foundation». The request and turning on two-factor authentication are up
to the owner of the repo, they are not done by a program.

## Compatibility with the updater

- The folder and the shortcut are those the updater already knows (`grillo\`, `avvio.py`).
- Inno remembers the files it put there: after a code-only update there are new or removed ones. That is why
  uninstalling deletes the whole folder (`[UninstallDelete]`) and does not rely on the list alone.
- A new installer over an installation that was already updated starts from scratch and resets the update state.

## Phases

1. **Locked versions and generated `THIRD_PARTY.md`** (can be done and tested here, on a Mac).
2. **The Inno script**, the uninstall step for the user's data and the test on Windows. On Windows you need Inno Setup
   (a free program, `winget install JRSoftware.InnoSetup`): it must be installed on the test PC.
3. **The CI and the documents** about signing (`CODE_SIGNING_POLICY.md`, README, `docs/`), with signing still off
   until SignPath answers: the build produces an unsigned installer that can be tested.
4. **The owner's part:** two-factor authentication on GitHub, the request to SignPath, the `SIGNPATH_API_TOKEN` secret
   in the repo and the first test with a screen reader.

## Risks

- An installer of about 1.6 GB: GitHub's runners can take it, but the build is long (twenty or thirty minutes) and
  downloading the models from there can fail: the script retries and checks the sizes.
- The uninstaller `unins000.exe` will not be signed (it is generated during compilation, before the remote signing):
  it is a known limit.
- **To test with a screen reader:** the uninstall question must be read in full, have «No» as the default answer and
  remove nothing if you press Enter or close the window.
- Inno's pages are well tested, but the combination with our start (shortcuts, updater, uninstalling the data) is not
  tested until it is tried on Windows with a screen reader.
- SignPath may refuse or ask for changes to the request; without a signature the installer stays usable as an unsigned
  file.

## For maintainers

- **IT installs for all the users** (uiAccess, Task 8; the rest of this document is updated with Task 9):
  `Grillo-Setup-X.Y.Z.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS`, from an elevated process. An installer
  started already elevated touches no user's profile: no desktop or sign-in shortcut, no per-user install removed,
  Grillo not started; the page of those options is hidden, since nobody would apply them. Every user finds Grillo in
  the common Start menu. The uninstall for all the users leaves each user's data in their profile (each one removes
  it as himself: `python -m grillo.installa_passi --clean-data`); the voice says so.
- **Test the build without publishing:** on GitHub, Actions tab, the installer workflow (`rilascio.yml`), «Run
  workflow». It produces the unsigned installer in the build artifact (14 days). The `SIGNPATH_API_TOKEN` secret is not
  needed.
- **Publish a version:** `tools/publish_release.py X.Y.Z --key ~/.grillo-firma/uso.key` (`--chiave`, the Italian
  flag of 0.2.1 and earlier, still works). It creates the draft and starts the CI (input `version`, `versione` up to
  0.2.1); when `gh run list --workflow=rilascio.yml` says it has finished, open the draft and publish it.
- **Test it locally on Windows:** `winget install JRSoftware.InnoSetup`, then `tools\create_package.py` and
  `tools\create_installer.py X.Y.Z`.
- **The automatic start** is on by default in the installer (the owner's choice); whoever already uses NVDA or JAWS
  turns it off in the installer page or in the settings.
- **Without a signature (today):** the CI uploads to the draft `Grillo-Setup-X.Y.Z-unsigned.exe` and its `.sha256`,
  and writes the hash in the notes. The README explains how to get past the Windows warnings. To build reputation:
  publish releases, become known in the community, send every file to Microsoft as a false positive if the antivirus
  blocks it, and in the future consider winget. With a commercial signature (for example Certum Open Source, for
  individuals) or with SignPath accepted, the secret is enough and the CI signs by itself.
- **Turn on signing:** (1) two-factor authentication on GitHub; (2) a request to the SignPath Foundation (project,
  repository, [signing policy](../CODE_SIGNING_POLICY.md)); (3) in SignPath a project `grillo` with the policy
  `release-signing` and the organization connected to GitHub; (4) in the repo the secret `SIGNPATH_API_TOKEN` and the
  variable `SIGNPATH_ORGANIZATION_ID`. From then on every published release signs and uploads the installer by itself.
- **Change a library:** resolve `requirements-windows.lock` again, run `tools/generate_third_party.py`, and raise
  `BASE` in `grillo/version.py` if the new code does not run with the old libraries.
