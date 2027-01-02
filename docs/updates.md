# Updates from the GitHub releases (design)

Status: done; to be tested on Windows with a screen reader (see «Test on Windows» at the end). Back to the
[README](../README.md).

## Why

People who use Grillo must be able to receive fixes, including accessibility fixes, without downloading the whole
package again. Grillo sees the screen and every key pressed: a tampered update would be serious, so verification
matters more than convenience.

## Goals

- Check the releases of `digitARTI/Grillo` and say aloud that a new one is out.
- Download and install only the code (the `grillo\` folder), when the user asks.
- Verify a signature before touching any file.
- Go back to the previous version if the new one does not start.
- Never interrupt a task in progress or a confirmation, and never leave the user without a screen reader.

## Non-goals

- Updating Python, the libraries or the models: those need the full package. Exception: the Piper voices of the
  catalog (below, «New voices»).
- Installing without asking. No updates at fixed times, no data about the user sent anywhere.
- Updating the installations made before this feature: those are reinstalled by hand, once.

## How it works

**Version.** `grillo/version.py` has `VERSION` (for example `0.2.0`) and `BASE` (an integer). `BASE` goes up when
the new code does not work with the rest of the old package (libraries, `nativo\`, models): a code-only update works only
with the same `BASE`. The manifest also lists
the `pacchetti_minimi` (minimum packages: name and version) that the new code needs: Grillo compares them with the
installed ones (`importlib.metadata`) and, if something is missing, falls back to the spoken notice alone, pointing to
the full package.

**Existing installations.** They have neither the updater nor the signature library (PyNaCl). The first package
with this feature has `BASE` 2 and is installed by hand, once. If PyNaCl does not load, Grillo never downloads
anything: it only gives notice.

**Release.** The tag is `vX.Y.Z`. There are three assets for the code:

- `grillo-X.Y.Z.zip`: the whole `grillo\` folder, without binaries (no `.exe`, `.dll`, `.pyd`, `.bat`, `.cmd`,
  `.lnk`);
- `grillo-X.Y.Z.json`: the manifest, with version, `BASE`, file name, size, SHA-256 of the zip and the release notes
  in a few lines. Its keys (`versione`, `base`, `note`, `pacchetti_minimi`...) keep their Italian names forever,
  because every installed version reads them;
- `grillo-X.Y.Z.json.sig`: the Ed25519 signature of the manifest.

With the installer come `grillo-X.Y.Z-installer.json` and its `.sig`, made by `tools/sign_installer.py`.

The public keys are in the code (`KEYS` in `grillo/aggiorna.py`), a list of two: the one in use and a spare one,
already recognized. The secret keys stay only on the owner's computer, in two different places, with a backup copy
for each: never in the repo nor in a release. The script `tools/generate_key.py` creates them,
`tools/publish_release.py` builds zip, manifest and signature and uploads them with `gh release create`. The script
refuses to start if the secret key file is inside the repo folder, and before uploading it checks that no release
file contains the bytes of the key.

**Rotating the key.** A release signed with either key can bring a new list of public keys. If the key in use is lost or
stolen, a release signed with the spare removes it from the list: whoever updates no longer accepts it. Older versions
still do, until they update: it cannot be revoked remotely. The steps are in
[releasing.md](releasing.md#the-signing-keys).

**Check.** At start and then once a day, silently, in the supervisor: an anonymous request to
`api.github.com/repos/digitARTI/Grillo/releases/latest`, with a generic `User-Agent` (`Grillo/version`). Network
errors, proxies and limits go only to the log. If the version is newer than its own, with the same `BASE`, with the
minimum packages satisfied and not discarded, Grillo says once: «Grillo X is available. Press Grillo plus U to
update.» If the `BASE` is higher the full installer is needed (below, «When the full installer is needed»).

**New voices** ([grillo/download_voices.py](../grillo/download_voices.py)). The code knows the Piper voices of the
catalog (`grillo/model_urls.py`: repository, fixed revision, SHA-256 and size of every file), in Italian and in
English. Whoever installed Grillo before a voice joined the package (for example Serena and Ugo, from 0.1.6) would
never have it, because updates bring only the code. So:

- if there is no new code and catalog voices are missing, Grillo says so once («The voice Ugo is available. Press
  Grillo plus U to download it»; in «notify» mode without the key). To know it, it looks only at the `modelli\piper`
  folder: no extra request. On Windows only the voices your settings use count: the package has no voices, and the
  others are not announced;
- with Grillo plus U, if the code is already up to date, it downloads them from Hugging Face (`huggingface.co` and its
  network `*.hf.co`, https only, also after redirects) and checks size and SHA-256: a file that does not match is
  dropped and nothing is left half done. The SHA-256 values are in the signed code;
- in the settings the missing voices appear as «Serena (to download)»: if you choose one, Apply asks whether to
  download it, with the megabytes. With Yes Grillo downloads it in the background and says when it is ready; with No
  the previous voice stays. The same goes for the assistant and its models
  ([installer.md](installer.md#voices-and-models-on-request));
- with updates off Grillo does not announce and Grillo plus U does not download; from the settings you always can,
  because the user asks and there is the question.

To add a voice to the catalog: put it in `PIPER_VOICES` (Italian) or `ENGLISH_PIPER_VOICES` in
`grillo/model_urls.py`, with revision, SHA-256 and size (the same as in `modelli.sha256`, which
`tests/test_download_voices.py` checks). There is no need to raise `BASE`.

**Update.** With Grillo plus U (or from the Grillo menu):

1. it downloads into `%LOCALAPPDATA%\Grillo\aggiornamenti\X.Y.Z\`, saying the progress;
2. it verifies the signature of the manifest, then the SHA-256 and the size of the zip;
3. it checks every entry of the zip: it is under `grillo/`, no `..`, absolute paths or links, no executable file; the
   version is not older than the installed one;
4. if at that moment a confirmation is waiting or the assistant is working, it does not restart: it says «The update
   is ready. When the assistant has finished, press Grillo plus U again, or it will apply at the next start.» A second
   Grillo plus U, with the assistant free, restarts without downloading again; without the second press the update
   is applied anyway at the next start;
5. before the restart it says «I am restarting to update, I will be back in a few seconds.» If the restart does not
   succeed, it plays the three error tones and says so as soon as the voice is back.

**When the full installer is needed** (since 0.2.7). The new version needs files outside `grillo\`. Grillo asks before
downloading anything:

1. the first Grillo plus U says the size and asks to press it again within two minutes to download the installer;
2. the second one downloads it into `%TEMP%\Grillo-installatore`, saying every 25 percent. The work goes on meanwhile;
   Grillo plus U says the percentage. If the network drops or Grillo closes, the next download goes on from there;
3. when it is ready Grillo says so, and opens nothing by itself: another Grillo plus U opens the installer, which closes
   Grillo and speaks by itself. The installers already used are deleted at the next start.

The installer has its own signed manifest, `grillo-X.Y.Z-installer.json` with its `.sig` (`versione`, `installatore`,
`dimensione`, `sha256`): the signature is checked before the download, the size and the SHA-256 after it and again
before opening. Grillo still only names the releases page when the release has no such manifest, in «notify» mode (in the
daily notice), when it runs elevated (the installer would not start it again), and for a standard account of an all-users
install (the installer would make a second one). Versions up to 0.2.6 do not know this way. Who installed 0.2.6 (the only
one with `BASE` 5) is told that it is up to date, and installs a later version by hand.

A Mac with Grillo installed as an app differs in a few points: [below](#the-mac-installed-as-an-app).

**Applying.** A launcher, `avvio.py`, sits in the install folder, outside `grillo\`: an update never replaces it.
Before starting Grillo it loads `grillo\aggiorna.py` from its path (standard library only) and renames `grillo\` to
`grillo.vecchia\` and the new folder to `grillo\`, then rebuilds the `.pyc` files. This is done with Grillo stopped,
so files of two versions never mix. Whoever applies it never leaves the user without a voice: if it succeeds, the new
version says «Grillo is updated to version X.» and reads the notes.

**Going back.** A file `in_prova.json` counts the starts. After two minutes without any process giving up, Grillo
deletes it: the update succeeded. If instead the new version does not load (an error at start, even a syntax error),
or the supervisor gives up restarting a process, or the starts in a row do not reach two minutes of running,
`avvio.py` puts `grillo.vecchia\` back, marks the version as discarded and at the restart says «The update did not
start: I put the previous version back.» The Grillo menu also has «Update Grillo» and «Go back to the previous
version» (this too at the next restart, with Grillo stopped). A reader turned off in the settings is not a process that
gave up, unless it had fallen before. With a full disk the file is written in the place of the old contents, or after deleting the download already
unpacked and the `.pyc` files, and so are the folders renamed; if that is not enough, Grillo says so and does not restart.

**Setting.** `updates.mode`: `ask` (the default: gives notice and waits for the key), `notify` (only the notice) or
`off` (`chiedi`, `avvisa` and `spento` from 0.1.x work too). It is a setting like the others: the administrator can
fix it with the policies (`"locked": {"updates.mode": "off"}`), and the first start wizard offers it with a check box,
«Check every day for a new version of Grillo». The check is the first network request Grillo makes without the user
asking: the README, Privacy section, says so clearly.

## The all-users install

In the all-users install ([installer.md](installer.md#the-all-users-install)) Grillo lives in `Program Files`, where a
normal program cannot write, and `avvio.py` no longer writes in the install folder: it reads the state and starts.
(The per-user install changes in nothing.) The updates go through a **system task**, `\Grillo\Aggiorna`, which the
installer creates; the task is `python -I -m grillo.installa_passi --apply-pending --folder "<install>"`, with the
code of the protected folder. Windows asks for no confirmation: the confirmation window of Windows sits on the secure
desktop, which Grillo cannot read.

**What the user's Grillo does.** It checks, downloads and verifies as always (same sentences, same Grillo plus U, same
`updates.mode`), in `%LOCALAPPDATA%\Grillo\aggiornamenti`. Then it puts a request in its own **arrival folder**,
`%LOCALAPPDATA%\Grillo\arrivo` (in the profile of each user, where the others cannot write): `richiesta.json`, with an
`id`, and next to it the files of the request under fixed names. It starts the task and waits for the outcome. The
folder of arrival is cleaned by whoever asks: the system never writes, renames or deletes anything there.

**What the task does.** It treats everything it finds as **not trusted**:
1. it looks for the requests of the users who are signed in (the sessions of the PC), at most a fixed number per run, one
   at a time, the oldest first, and never one that was already served;
2. it reads each file **as that user** (impersonation), without following links, and checks that it is a normal file, that
   it stays where it should, that the owner is that user or the Administrators group (his elevated Grillo) and that the size is under the limit; each session has at most 30 seconds, plus 1 second for every 10 MB of the large files,
   then that request is dropped and the next one is served;
3. it copies the files into a folder that only SYSTEM and the administrators can write (`stato\lavoro`);
4. it checks the Ed25519 signature of the manifest with the public keys of the **installed** code, the SHA-256 and the
   size of the zip, the `BASE` and the minimum packages, that there are no binaries in the zip, and that the version is
   not older than the installed one (nor already discarded);
5. it extracts into `grillo.nuova`, next to `grillo` (same disk, the protection of `Program Files`) and swaps: `grillo.nuova` →
   `grillo`, the old one in `grillo.vecchia`. If the swap was interrupted (`grillo` is missing and `grillo.vecchia` is
   there) it repairs it;
6. it writes the outcome in a **new file**, `%PROGRAMDATA%\Grillo\stato\esiti\<SID>.<id>.json`, which only that user can
   read, never in place of a file the user can open. The log of the task is `stato\attivita.log`.

It refuses to apply while a Grillo of that install is running for **another user**, in any session (it answers «busy»
and Grillo tries again at the next request). The Grillo of whoever asks, in any of their sessions, does not count: it is
still open during the swap, and restarts after it. The new Grillo then says «Grillo is updated to version X.» as always.
The same task installs the Piper voices of the catalog in `modelli\piper`: the SHA-256 values come from the installed
code, never from the arrival folder. It still accepts Kokoro (`modelli\kokoro`, checked against the installed
`modelli.sha256`) from older versions, which asked it for that. The models that only the assistant uses (Whisper, the
classifier, the decider and Kokoro) go in each user's `%LOCALAPPDATA%\Grillo\modelli`. If the system folders
`%PROGRAMDATA%\Grillo` and `stato` are not what the task made, or there is a strange entry in them (another owner, a
link), the task stops and says in its log which entry to remove: an administrator removes it by hand (the task never
deletes what it did not create).

**Going back.** The task **never goes back**: it refuses the request. Only an administrator goes back, with
`python -I -m grillo.installa_passi --go-back --folder <install>`, elevated, in one step to `grillo.vecchia`, and the
version is discarded (`stato\scartate.json`, which the users' Grillo reads so as not to propose it again). It starts
from the item «Go back to the previous version» of the menu of Grillo (Grillo says «An administrator's confirmation is
needed: the Windows window opens.», because it cannot read that window; if the person cancels it says that an
administrator is needed), or from the Start menu shortcut «Grillo - previous version». It refuses if Grillo is running
for another user. **If `grillo` does not start, `avvio.py` does not go back by itself nor asks the task**: it writes it
in the log and in a message that tells an administrator to use that shortcut.

**Limits.** A user can keep the task busy and delay the others by 15 minutes at most (its time limit); the files of the
packages (Python, libraries, models) still need the full installer, as always, and the full installer for all the users
asks an administrator again.

## The Mac installed as an app

This is Grillo installed with `install-grillo.sh` ([macos.md](macos.md)), not Grillo run from the source code, which is
updated with `git pull`. The mark is `mac-app.json` in the Grillo folder. The check, the daily notice and Grillo plus U
work as above, and so do the «Update Grillo» and «Go back to the previous version» items of the menu.

**Which update.** The Mac ignores `base` and `pacchetti_minimi`, which are about the Windows libraries. It compares the
manifest's `base_mac` (1 if missing) with the one in its `mac-app.json`: if the manifest's is higher, the whole package of
the Mac's chip is needed; otherwise the code is taken, from the same zip as on Windows.

**Restart.** Nothing starts a new process by itself. Grillo closes and exits with code 75, and the launcher inside
`Grillo.app` starts `-m avvio` again, so the new Grillo keeps the app's permissions. The launcher does not keep the
environment: a sentence for the next start (for example after going back) waits in `aggiornamenti/avviso-riavvio.txt`,
which is read once and deleted.

**The trial of new code** is the one described above, with the file `in_prova.json`: after two minutes of running the
version counts as good. If the previous version cannot be put back, Grillo says that it could not and closes without
asking for another restart.

**The whole package.** The sentences and the consent are those of the Windows installer: the first Grillo plus U says the
size, the second downloads, the third installs. The release has, for each chip:

- `Grillo-mac-<arch>-X.Y.Z.tar.gz`, the package, with `install-grillo.sh` inside;
- `Grillo-mac-<arch>-X.Y.Z.tar.gz.sig`, an RSA signature made with the key of our certificate, which `install-grillo.sh`
  checks when a person runs the command;
- `grillo-X.Y.Z-mac-<arch>.json` and `.json.sig`, the manifest signed with the Ed25519 update key (`versione`, `arch`,
  `base_mac`, `pacchetto`, `dimensione`, `sha256`), which Grillo plus U checks. A manifest marked `trial`, made to try a
  package, is refused.

Grillo checks size and SHA-256 after the download and again before installing, extracts into
`aggiornamenti/mac-package/extracted` (only this user can enter it; absolute paths, `..`, links leading outside and device
files refuse the package) and runs the `install-grillo.sh` of that package with `--from <folder> --open`, in a session of
its own. The script closes Grillo, swaps the files and opens it again; what it says goes to `logs/install.log`. While it
works, the assistant starts nothing new. A package whose `base_mac` is lower than the code asks for is not offered.

**When it fails.** A package install has **no trial period and no automatic rollback**. If the script fails, Grillo says
«I could not install Grillo X»: at once if it was still open, otherwise at its next start, which it knows from
`aggiornamenti/mac-install.json`. During a swap that does not complete, the script puts the old files back. With `--open`
the person is not left without Grillo in silence: the script opens it again and, if it cannot, or Grillo does not close,
or the old files could not be put back (then it opens nothing), it says so with the Mac's `say`. The extracted folder is
removed when the script ends or at the next start; the downloaded file stays for another try.

## Security

- The signature is verified before the zip is read. Without a valid signature nothing is written outside
  `aggiornamenti\`.
- The addresses are fixed in the code (hosts `api.github.com` and `github.com`, `https` only). No environment variable
  changes the address or the key: in tests they are passed as function arguments.
- No going back to a version older than the installed one, except the rollback described above.
- Whoever makes a fork changes the address and the public key in the code.
- The new dependency is PyNaCl (only the Ed25519 verification), chosen because it weighs little in the package.

## Phases

1. **The module.** `version.py`, `aggiorna.py` (check, download, verification, preparation, applying, rollback,
   state), `generate_key.py`, `publish_release.py`. Tests on a Mac with a fake release served locally: right and wrong
   signature, different hash, zip with `..`, old version, start that falls.
2. **The integration.** The supervisor checks and announces ([grillo/updater.py](../grillo/updater.py)), the Grillo
   plus U command, the setting, the menu item, the success message from the reader, the start step.
3. **Documents and test on Windows.** README, accessibility, and the real test on Windows with a screen reader, done by
   the owner: swapping the folders with Grillo stopped, rollback, announcements.

## Risks

- On Windows renaming `grillo\` fails if a process has a file open: the start step must try again and, if it does not
  succeed, give up without touching anything and say so aloud.
- Tests to write, besides those of phase 1: no applying while a confirmation is waiting or the assistant works; a key
  list with the first one wrong and the second one right; a minimum package not satisfied; PyNaCl missing; a publishing
  script that refuses a key inside the repo.
- Phases 1 and 2 cannot really be tested without Windows. A test on a Mac does not count as a test of the folder swap.
- If both secret keys are lost, the existing installations can no longer accept new versions: each must be kept in its
  own place, with a copy ([releasing.md](releasing.md#the-signing-keys)).

## How to publish a release (for maintainers)

The steps, when to raise `BASE`, urgent fixes and what to do if a key is lost or stolen are in
[releasing.md](releasing.md).

## Test on Windows (to do)

The logic, the network (on a local server) and the launcher are tested on any PC with `tools/check_updates.py`,
`tools/check_startup.py` and `tools/check_settings.py`. What is left to test by hand on Windows, with a real screen
reader:

- Grillo plus U with a test release: the sentences said, the restart, and that Grillo starts again with the new
  version;
- renaming `grillo\` with Grillo stopped (an antivirus or an open file can prevent it): it must try again and, if it
  does not succeed, say so without leaving Grillo without `grillo\`;
- a broken new version: the old one must come back, with the sentence said;
- the behavior with a company proxy or without network;
- that the «Grillo» shortcut created by the installer (which now runs `-m avvio`) works.
