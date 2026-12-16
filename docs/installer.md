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
- Standard accounts: the `uiAccess` permission would not take the reader to the level of the apps started as
  administrator, so there is no gain: the install stays per-user for them. If an administrator already installed for
  all the users, a standard account uses that install, but its reader starts without the uiAccess launcher, as in a
  per-user install.
- The lock screen and the sign-in screen: they need more than the permission prompt (settings of the machine when no
  user is signed in, no password ever read). A later project that reuses what the prompt builds.
- The code-only update is not signed this way: the Ed25519 signature protects it, and it contains no executables.

## How it works

**The installer** (`installatore/grillo.iss`, compiled with Inno Setup, pages in English or Italian):
- it starts without administrator rights (`PrivilegesRequired=lowest`) and, by default, installs per-user in
  `%LOCALAPPDATA%\Grillo`; on an administrator account it asks once, by itself, to install for all the users (see
  [The all-users install](#the-all-users-install));
- it contains the same tree that `tools/create_package.py` produces (`python\`, `grillo\`, `avvio.py`, licenses,
  `modelli.sha256`), compressed with LZMA2. It has no voices and no models: Grillo downloads them only when the person
  asks (see [Voices and models on request](#voices-and-models-on-request));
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
- at a first install only, a first window that asks which voice Grillo speaks with, and three check boxes, off by
  default, for the assistant and its voices (see [Voices and models on request](#voices-and-models-on-request));
- uninstalling (`unins000.exe`) removes the folder, and asks whether to also remove the settings, the memory of the
  apps and the keys in the Credential Manager. **The default answer is «No», even in silent mode:** whoever uninstalls
  to reinstall, or a tool that does it silently, does not lose their keys. To remove them without questions:
  `unins000.exe /VERYSILENT /CLEANDATA=yes` (`/PULISCIDATI=si` works too, the only one the uninstaller of a version
  installed earlier knows).

**The installer's voice** (`installatore/voce.iss`, included in `grillo.iss`). Whoever installs Grillo for the first
time often does not have a screen reader yet. The installer and the uninstaller say by themselves, with a Windows voice
in the installer's language (SAPI, no extra files), which page you are on and what to press:
- at the opening the version and «Enter to go on, Esc to cancel»; then every page (folder, options, «ready»), the
  progress in quarters during the copy, the preparation of Python and the end. The options page says how many check
  boxes it has and each one with its state; then the arrows say every box they reach, and Space says the new state;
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

**The workflows on GitHub are turned off** (December 2026): every check and build runs locally.
`tools/publish_release.py` creates the draft without starting the CI; the installer is built on a Windows PC with the
same steps as the workflow below (`tools\create_package.py --commit SHA`, `tools\create_installer.py X.Y.Z`; the
workflow also runs `tools\download_models.py`, which the package no longer needs) and added to the draft, with its
`.sha256`, by hand. The workflow stays in the repo for when signing with SignPath becomes possible:
`gh workflow enable Installer` turns it on again, and `publish_release.py --ci` starts it.

**The build** ([.github/workflows/rilascio.yml](../.github/workflows/rilascio.yml)), turned off for now, which
`tools/publish_release.py --ci` starts after creating the draft release:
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

**The size.** The installer is about 195 MB: it has Python and the libraries, and no models. A release asset cannot
exceed 2 GiB; `create_installer.py` stops, with a message, if it goes over 2 GiB minus 64 MiB.

**The locked models.** Every model Grillo can download has a fixed revision, a size and a SHA-256, in the code
(`grillo/model_files.py`, and `grillo/model_urls.py` for the Piper voices), and they must match `modelli.sha256`
(`tests/test_model_files.py` checks it). `modelli.sha256` goes in the package. `tools/download_models.py` stays for
development: it downloads every repository at a precise commit and compares every file with `modelli.sha256`. To
update a model, change the commit in `REVISIONS` and regenerate the list with `--generate-hash`, checking the diff;
a new `modelli.sha256` needs a higher `BASE`.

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

## The all-users install

Why: an app started as administrator is invisible to a screen reader that lacks the `uiAccess` permission, and Windows
gives that permission only to a signed program that sits in a protected folder such as `Program Files`. What it means for
the user is in [reader.md](reader.md#apps-started-as-administrator). Here is how the installer does it.

**Two modes, chosen by the installer itself**, with no technical question:
- **The account is an administrator** (member of the Administrators group, also with a split token): the voice of the
  installer says that Windows is about to ask for permission in a window it cannot read, and which keys to press. The
  installer starts itself again with `/ALLUSERS` (`ShellExecute` «runas»). If the person confirms, the elevated copy
  installs **for all the users** in `Program Files\Grillo`; the first copy, which is not elevated, then does the work in
  the user's profile and starts Grillo. If the person refuses the Windows prompt (or Windows cannot start the elevated
  copy), the install goes on **per-user** as before, and the voice says in one sentence that apps started as
  administrator will not be read. If the elevated copy starts but fails, or its window is cancelled, the installer ends
  without installing anything else: the per-user Grillo, if it was open, is started again.
- **The account is not an administrator:** it installs per-user as before, and asks nothing: with the password of another
  administrator it would install in the wrong profile, and with no gain.

In the all-users install the settings stay per user (`%APPDATA%\Grillo`), and so do the memory of the assistant, the logs
and the downloaded models, in `%LOCALAPPDATA%\Grillo`. The folder of the install (`Program Files\Grillo`) is the only
folder accepted: with `/DIR=` somewhere else the permission would not work, and the system task would run code that the
users can write. The marker of this install is the file `all-users.json` in its folder.

**Whoever goes from per-user to all-users.** Reinstalling as administrator moves to the new install: the per-user files,
shortcuts, uninstall entry and sign-in shortcut are removed (by the non-elevated copy, in the user's profile); settings,
keys and memory in `%APPDATA%` stay; the Piper voices already downloaded are copied (`installa_passi --copy-voices`).
The assistant's models (`modelli\whisper`, `classificatore`, `decisore`, `kokoro`) stay where they are, in
`%LOCALAPPDATA%\Grillo\modelli`: the all-users install looks for them there.
Two Grillo that fight over the mutex never stay. Per-user installs of other accounts are left alone: the mutex is per
session.

**The local certificate.** After copying the files, the elevated installer (`installatore/firma_locale.ps1`):
1. creates a self-signed certificate **unique to that PC**, with the fixed subject `CN=Grillo (firma locale di questo PC)`,
   only the code signing use, RSA 3072, SHA-256, 20 years, key **not exportable**, in the machine store;
2. puts the certificate (without the key) in `LocalMachine\Root`;
3. signs `python\grillo_lettore.exe` (Authenticode, SHA-256, no timestamp);
4. **deletes the private key** and the certificate from `LocalMachine\My`, and checks that they are gone;
5. writes the fingerprint in `HKLM\Software\Grillo`, value `CertificatoLocale`;
6. removes the root of the previous signature, and the copies of the certificate that Windows leaves in
   `LocalMachine\CA` (the intermediate authorities) when it creates one.

Every complete install redoes everything: the key is never kept. **Why a root certificate:** Windows checks that whoever
signed is trusted, and there is no cheaper way to be trusted than to be in the roots of the PC. Grillo adds one that is
limited to signing code and has no private key left, so it cannot sign anything more. **How to see it or remove it:**
`certlm.msc`, «Trusted Root Certification Authorities», «Certificates». The uninstaller removes every root with that
subject by itself, and the copies among the intermediate authorities (those left by the versions up to 0.2.7 too). If a step fails the install completes anyway: the launcher stays unsigned, so without the permission,
and Grillo works as in the per-user install and says so. If the package already carries a launcher signed by a valid
public authority, the six steps are skipped (the future path with a purchased certificate: only this step changes).

**The system task and the folders.** `installatore/sistema.ps1` remakes `%PROGRAMDATA%\Grillo` (with `stato`, `stato\esiti`
and `stato\lavoro` inside, protected: only SYSTEM and the administrators write; the users can read `Grillo` itself and, each, their own
  outcome file)
and registers the task `\Grillo\Aggiorna` through the Task Scheduler API: it runs as SYSTEM, has no schedule, anyone
signed in can start it but not change it, at most 15 minutes, one instance at a time. What it does is in
[updates.md](updates.md#the-all-users-install). The machine policies of the old folder are copied into the new one
(see the risks below). The task is not given a common inbox: each user's is in the profile
(`%LOCALAPPDATA%\Grillo\arrivo`).

**Shortcuts.** The Start menu is the common one. The desktop icon and the start with Windows are only for the account
that installs, and never in a silent install. **Ctrl+Alt+G** works for every user. A shortcut «Grillo - previous version»
(`python -I -m grillo.installa_passi --go-back`) is marked «Run as administrator» and is created only here; the name has
a hyphen, not a colon, because a colon is not allowed in a file name. The box «Start Grillo» at the end is absent: Grillo
would start elevated. The non-elevated copy starts it when the window closes.

**The Windows permission prompt (secure desktop).** Only the all-users install registers Grillo as an assistive
technology, as NVDA does, so that Windows starts it on the prompt (what it reads is in
[reader.md](reader.md#windows-prompts-user-account-control)):
- the key `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo` (the 64-bit view), with eight
  values: `ApplicationName`, `Description`, `Profile`, `SimpleProfile`, `ATExe` (`grillo_protetto.exe`), `StartExe`
  (`{app}\python\grillo_protetto.exe`), `StartParams` (`--secure-desktop`) and `TerminateOnDesktopSwitch` (0). The
  per-user install writes nothing, and each line of the key is written only when the folder is `Program Files\Grillo`
  (`AllUsersInProgramFiles`, the same rule that refuses `/DIR=` elsewhere): Windows starts that program as SYSTEM;
- `python\grillo_protetto.exe`, a native launcher without `uiAccess` (`nativo\grillo_protetto.exe` in the repository).
  Windows starts it as SYSTEM on the prompt, and also as the user on the normal desktop; it exits at once unless it is
  SYSTEM on the secure desktop, and before loading `python312.dll` it checks that the DLL and its folders up to
  `Program Files` can be changed only by SYSTEM, the administrators and TrustedInstaller (owner and permissions; else exit
  code 132). Only the full installer brings it (`nativo/` is in `NEEDS_BASE`), and the package
  check refuses a package without it;
- the folder `%PROGRAMDATA%\Grillo\stato\protetto`, made by the installer with the system task's DACLs. It holds a
  `<SID>.json` per user (the copy of that user's settings, written only by the task, readable by SYSTEM and the
  administrators) and `reader.log`;
- the user's Grillo writes `HKCU\Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp\grillo` (3 when it
  starts, 2 when it ends) and presses Win+U, which makes Windows read it. It does this only if the `ATs` key points to
  this install and neither NVDA nor JAWS is open.

**Whoever already has the all-users install must run the new installer again.** The `ATs` key is in `HKLM`, and the
code-only update does not write it: it would give the system task one more power. Until the key is there, the updated
Grillo does not tell Windows anything and everything stays as it is today.

**Silent install by an IT department.** `Grillo-Setup-X.Y.Z.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS`, from an
elevated process: it never asks for elevation by itself (without `/ALLUSERS` a silent install is per-user), and an
installer already elevated touches no user's profile: no per-user shortcuts, no cleanup in a profile, Grillo not
started. The cleanup of the per-user install of the account that installs is not done either. The same holds for the
installer started with «Run as administrator» without `/ALLUSERS`: it starts the all-users one with `/RELAUNCHED=no`,
which hides those options and does not say that Grillo starts; Windows asks nothing, so the voice does not announce it.
**A silent install no longer brings the assistant** (before, the package had all its models): see
[Silent installs](#silent-installs).

**Uninstalling for all the users.** Removes the files, the task `\Grillo\Aggiorna` and its folder, the key `ATs\grillo`, the value `grillo` in
`AccessibilityTemp` of the account that uninstalls, the root certificate
(by subject, and by the fingerprint in the registry), `%PROGRAMDATA%\Grillo` (but the machine policies, which stay
there alone) and `HKLM\Software\Grillo`. **It leaves the
personal data of every user** (the question about the data is skipped, and `--clean-data` is not run): each user removes
theirs from their own account, with `python -m grillo.installa_passi --clean-data`: settings, memory, keys, and the
models that account downloaded into `%LOCALAPPDATA%\Grillo\modelli` with their request (`richiesta.json`); only the
names Grillo downloads, never through a link. The inbox folders are in the profiles and go with each user's data.

**Risks that remain** (the technical list is in [reader.md](reader.md#risks-that-remain-technical)): to verify on Windows
11 24H2, with antivirus programs other than Defender, and with a standard account. The machine policies
(`policies.json`, `criteri.json`) in `%PROGRAMDATA%\Grillo` are kept when that folder is remade, at the install and at
the uninstall, only if an administrator put them there: a plain file, one name only, owned by SYSTEM or the
administrators, that nobody else can change. Otherwise they are not copied and the install log says so: put them back
then. The Grillo started with uiAccess, which works on elevated windows, reads two files of the user's profile that any
normal program of that user can change: the settings (`%APPDATA%\Grillo\settings.json`) and the last copy of the
machine policies (`%LOCALAPPDATA%\Grillo\criteri-macchina.json`, used only when the IT's file is held by another
program). Neither can name a program or a library to load; through the copy, a program of the user can loosen the
policies of that user's own Grillo, not those of the others.

**Known limit: two installs.** An account can end up with a per-user install next to the all-users one: an
administrator who refuses the Windows prompt when an all-users install is already there, or a standard account that
runs the installer. Then there are two Grillo shortcuts with the same **Ctrl+Alt+G** (the common Start menu and the
user's own), and which one Windows starts is not defined. Only one Grillo runs at a time in a session (the mutex), but
the per-user one does not read apps started as administrator. To keep only the all-users one, remove «Grillo» of that
account from Settings, Apps (the per-user entry), or install again as administrator and confirm the prompt.

## Voices and models on request

Design: [reports/2026-12-15-installatore-leggero-design.md](../reports/2026-12-15-installatore-leggero-design.md). Windows only:
on the Mac the defaults and the downloads stay as they were.

The package has no voices and no models. Grillo speaks with a voice of Windows from the first start, also without
internet. The other voices and the assistant's models are downloaded by Grillo, never by the installer, and only when
the person asks for them.

**The first question: the voice.** At a first install that is not silent, before the Windows permission prompt, a
window asks «Which voice should Grillo speak with?» (`installatore/scelta_voce.iss`):
- the list has the voices Grillo can use: the Windows OneCore voices, Microsoft's SAPI5 voices and the 64-bit SAPI5
  voices of other programs. First those in the installer's language, then the others, with their language. The first
  one is already chosen: Enter is enough;
- moving with the arrows, each voice says its name and a sentence. With another screen reader open the voices speak
  only with «Try the voice», so as not to talk over it;
- voices made only for 32-bit programs are named in a note: Grillo cannot use them. If no voice is in the installer's
  language, the note says so, and you can go on with another one;
- Escape asks whether to cancel the installation.

The installer is a 32-bit program, Grillo a 64-bit one: a helper, `installatore/voci.ps1`, started with the 64-bit
PowerShell, lists the voices and makes them speak. If it cannot start, or the list is not ready within 5 seconds, the
window does not appear, the install goes on and Grillo uses its default voice. The window does not appear in an update,
in a silent install or in an installer started already elevated. Whoever did not see it (an install from the zip, the
other accounts of the PC, an installer started as administrator) finds the same question as the first page of the
guided setup.

**The check boxes.** On the options page, only at a first install, and only for the account that installs (like the
shortcuts), three boxes, all off:
- «Add the voice assistant (downloads about 760 MB at the first start)», task `assistente`: Whisper, the classifier
  of spoken commands and the decider;
- «Piper voice for the assistant (about 63 MB)», task `assistente\piper`;
- «Kokoro voice for the assistant (about 354 MB)», task `assistente\kokoro`.

The assistant can be checked alone. Checking a voice checks the assistant too; unchecking the assistant unchecks the
voices. The megabytes are those of `grillo/model_files.py` and of the Piper voice of the language
(`tests/test_installer.py` checks them). At the first start they become settings of the account that installed:
- the assistant alone: `general.start_assistant` on, and `assistant.voice_engine` `reader`, the voice chosen for the
  reader;
- with Piper: `assistant.voice_engine` `piper`; with Kokoro: `kokoro`;
- with both voices: Kokoro, and the Piper voice of Grillo's language in reserve (`assistant.voice_piper`);
- no box: `general.start_assistant` off.

The voice chosen in the first window becomes `reader.engine` and its voice. These values win over the settings left
by an older install, and never over a setting locked by the IT. So a reinstall after an uninstall that kept the data
asks again, and the new answers count.

**How the choices reach Grillo.** The installer that is not elevated writes them in the profile of whoever installs,
`%LOCALAPPDATA%\Grillo\scelte-installazione.json`, after a first install that went well (also with `/DIR=`). The
elevated copy of the all-users install reads nothing in the profile: the first copy tells it that this is a first
install with `/FIRST=yes`, and it gives the boxes back in its exit code, 100 plus 1 (start at sign-in), 2 (desktop),
4 (assistant), 8 (Piper) and 16 (Kokoro). At its first start Grillo reads the file as data, with a closed list of
values (`grillo/first_run.py`), deletes it and applies it. The exact formats are in
[compat-contracts.md](compat-contracts.md#16-the-light-installer).

**The download** ([grillo/model_fetch.py](../grillo/model_fetch.py), [grillo/model_download.py](../grillo/model_download.py)).
Grillo downloads in the background what was asked for: Whisper first, then the decider, the classifier and the voice.
- It says the megabytes when it starts and tells when everything is ready; never percentages, and one error per
  session. As soon as Whisper is there the assistant starts; until then Grillo plus V answers that the assistant is
  getting ready. Without the classifier the spoken commands use the fixed grammar, and without the decider the brain
  chooses, as before.
- Without network it tries again after 1, 5 and 15 minutes, then every hour, and at the next start. With no room on
  the disk it tries again at the next start. The request is remembered in `modelli\richiesta.json` of the user's data
  until everything is there.
- Every file comes from a fixed revision and takes its place only when its size and SHA-256 match `modelli.sha256`.
  An interrupted download goes on from where it stopped. The room on the disk is checked first.
- Only these hosts, over https, also after a redirect: `huggingface.co`, `*.huggingface.co` and `*.hf.co`; for Kokoro
  also `github.com` and `*.githubusercontent.com`, where its files are published.

**What counts as a request:** the installer's boxes; the guided setup, whose assistant box says the megabytes; a
change in the settings, which asks first with the megabytes (No is the default, and No keeps the setting as it was);
the item «Download the missing models…» of the Grillo menu, which says the megabytes and asks. Turning updates off
does not stop it: the person asked. If something the settings use is missing and nobody asked for it, Grillo says so
once at start and points to that menu item. **A change made by a machine policy is not a request**: each account
confirms with that menu item. Turning the assistant off stops its download.

**Where the files go.** The Piper voices go in `{app}\modelli\piper`, where the reader with `uiAccess` loads them; in
the all-users install the system task puts them there, as before. Whisper, the classifier, the decider and Kokoro are
loaded only by the assistant: they go in the user's data folder, `modelli\` (in a per-user install the install
folder, for all the users `%LOCALAPPDATA%\Grillo\modelli`). They are looked for first in `{app}\modelli`, where
whoever updates from an older package has them. With more accounts, each one downloads its own.

**Whoever already has Grillo.** The installer no longer deletes `{app}\modelli`, and neither does `installa.py`. At
the first start of this version, once per account, before starting the reader, Grillo keeps the defaults of before for
what is really on the disk, where nobody chose a value and no policy sets it: the Piper voice of Grillo's language →
`reader.engine` `piper`; Kokoro → `assistant.voice_engine` `kokoro`; Whisper → `general.start_assistant` on. The
setting `general.old_defaults_kept` remembers that it was done. So an update, normal or silent, keeps the same voices
and the assistant, and downloads nothing. `BASE` does not change: a code-only update is enough.

**The Windows permission prompt.** The copy of Grillo on the prompt speaks with SAPI5 when the settings say OneCore,
the new default (OneCore as SYSTEM was never measured), and also when it has no readable copy of the settings.

### Silent installs

A silent install no longer brings the assistant, as the package before did: the boxes are off.
- **Per user:** `/MERGETASKS="assistente"` turns the assistant on, `/MERGETASKS="assistente,assistente\kokoro"` also
  Kokoro, `assistente\piper` Piper. They count only at a first install; an update keeps the choices already made. A
  silent install without them writes nothing for Grillo: the settings stay at their defaults.
- **For all the users** (`/ALLUSERS`, from an elevated process): no box and no voice question. The IT sets
  `general.start_assistant` (and the voice engines, if it wants) in the machine policies, and each account confirms
  the download with «Download the missing models» in the Grillo menu: Grillo tells it at start what is missing.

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

- The voices of Windows sound less natural than Piper, and they are the first voice whoever installs hears. The voice
  page of the guided setup says that other voices are in the settings.
- A company network can block Hugging Face or GitHub: there the assistant does not start, and the reader works.
- The uninstaller `unins000.exe` will not be signed (it is generated during compilation, before the remote signing):
  it is a known limit.
- **To test with a screen reader:** the uninstall question must be read in full, have «No» as the default answer and
  remove nothing if you press Enter or close the window.
- Inno's pages are well tested, but the combination with our start (shortcuts, updater, uninstalling the data) is not
  tested until it is tried on Windows with a screen reader.
- SignPath may refuse or ask for changes to the request; without a signature the installer stays usable as an unsigned
  file.

## For maintainers

- **IT installs for all the users** (see [The all-users install](#the-all-users-install)):
  `Grillo-Setup-X.Y.Z.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS`, from an elevated process. An installer
  started already elevated touches no user's profile: no desktop or sign-in shortcut, no per-user install removed,
  Grillo not started; the page of those options is hidden, since nobody would apply them. Every user finds Grillo in
  the common Start menu.
  The assistant is off by default: see [Silent installs](#silent-installs).
  The uninstall for all the users leaves each user's data in their profile (each one removes it as himself: `python -m grillo.installa_passi --clean-data`); the voice says so. The machine policies in
  `%PROGRAMDATA%\Grillo` stay, at the install and at the uninstall, if an administrator put them there (see the
  risks); the install log says `kept:` or `not kept:` for each, and those not kept are moved to a `Grillo.<random>`
  folder it names. Grillo itself reads them only if the file and the folder belong to SYSTEM or the Administrators
  and nobody else can change them; otherwise it ignores them and says why in the settings window. If another program
  holds the file open so that nobody can read it, after 3 seconds Grillo uses the last copy it read, kept in the
  user's profile (`%LOCALAPPDATA%\Grillo\criteri-macchina.json`); a policies file that is removed is gone at once.
  The policies protect the settings from the other users of the PC, not from the user himself: whoever can set
  `GRILLO_POLICIES`, `GRILLO_CRITERI` or `PROGRAMDATA` in his own environment (or write that copy) can choose other
  policies for his own Grillo.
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
