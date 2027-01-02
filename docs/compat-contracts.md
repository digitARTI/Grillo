# Compatibility contracts for the English rename

This document lists every name that leaves a Grillo process or stays on disk, and decides what happens to it
when the code moves from Italian to English. Task 8 (identifiers) and Task 9 (settings keys, files,
environment variables) follow it. Nothing here changes code.

The items were found by reading the code of this branch (`claude/inglese`), the installer, the release
tooling and the released `avvio.py`/`grillo/aggiorna.py` (tags `v0.1.1` to `v0.1.19`; the `avvio.py`
contract has not changed since `v0.1.1`).

## How to read it

### Why some names cannot move

An automatic update replaces **only the `grillo\` folder** (the zip may contain nothing else, see
`grillo/aggiorna.py:controlla_zip`). Everything below stays as the user's last full install left it, and
the new `grillo\` code meets it on the first start after the update:

- `avvio.py` in the install folder: the launcher of every shortcut. It loads `grillo\aggiorna.py` by path
  and calls functions in it, before the new code is in charge.
- `python\`, `modelli\`, `nativo\` (including `grillo_nvdactl.exe`), `criteri.json` and `.env` beside the
  program.
- Start-menu, desktop and Startup shortcuts, and the Inno uninstaller `unins000.exe`, which runs Python
  modules of whatever `grillo\` is there when the user uninstalls.
- Registry entries written by the installer (the uninstall key, its display icon path).
- The user's data in `%APPDATA%\Grillo`, the IT policies in `%PROGRAMDATA%\Grillo`, the Windows credentials.

There is also **rollback**: if the new version does not start, or the user asks for the previous version,
`grillo.vecchia\` (an older `grillo\`, possibly 0.1.15) comes back and reads the same files and folders.

The channel between Grillo's own processes is different: the supervisor and its children always run from
the same `grillo\` folder, and the folders are swapped only by `avvio.py` with Grillo stopped (it checks
the `Local\Grillo` mutex). Old and new message names never meet.

### Decisions

| Decision | Meaning |
|---|---|
| **Unchanged** | The name stays as it is, forever. Task 8 may give the Python identifier around it an English name, but the string, file, flag or key itself does not change. |
| **Alias** | The English name is the main one; the old name is accepted forever, on input. Where both are present, the rule is given in the row. |
| **Rename+migrate** | The new name is written. The old one is read once, to migrate, and the old data is **copied, never moved or deleted** (see decision 1 at the end). |
| **Rename** | Only Grillo's own code, from the same `grillo\` folder, writes and reads it: rename freely, no compatibility code. |

"0.1.x" below means every released version up to this one, including 0.1.15.

### New contracts created by this release

A few English names introduced now are read by `avvio.py` or written into shortcuts. `avvio.py` is replaced
only by a full install, so from this release on these names are **frozen** like the old ones:

- the new settings file name and its `values` → `general.language` path (read by the new `avvio.py`);
- the new policies file name and its `defaults` / `locked` sections (read by the new `avvio.py`);
- `GRILLO_NOTICE` (written by the new `avvio.py`, read by the supervisor);
- any English command-line flag that a new installer writes into a shortcut (for example `--settings`);
- the shortcut names `Grillo Settings.lnk` and `Uninstall Grillo.lnk` (4.6, 4.7) and the package files
  `Install Grillo.cmd`, `README.txt`, `SOURCE_CODE.txt` (1.19): a later rename must delete them, as the
  Italian ones are deleted now (4.4);
- what the new `avvio.py` accepts when it reads the language: both the old and the new environment
  variables for the settings and policies files (`GRILLO_IMPOSTAZIONI`/`GRILLO_SETTINGS`,
  `GRILLO_CRITERI`/`GRILLO_POLICIES`), both `nessuno` and `none`, both `policies.json` and `criteri.json`
  at each level (`criteri.json` winning where they disagree), and the Italian sections `predefinite`/`bloccate` as well as `defaults`/`locked`;
- `grillo/aggiorna.py` reading its catalog when it is loaded, before any folder swap (row 1.20).

---

## 1. Install folder (`%LOCALAPPDATA%\Grillo`)

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 1.1 | `%LOCALAPPDATA%\Grillo` | `grillo/installa.py:44`, `installatore/grillo.iss:26` | installers, shortcuts, `tools/diagnosi.bat` | Unchanged | | Product name. |
| 1.2 | `grillo\` (the package) | whole tree; `avvio.py:195` `runpy.run_module("grillo")` | 0.1.x `avvio.py` (runs it), 0.1.x `controlla_zip` (zip entries must start with `grillo/`, `aggiorna.py:268-291`), shortcuts `-m grillo` | Unchanged | | Every installed launcher and updater depends on it. |
| 1.3 | `grillo\aggiorna.py` and its functions `applica`, `all_avvio`, `fallita`, the class name `ErroreAggiornamento` | `grillo/aggiorna.py:84,345,388,436` | 0.1.x `avvio.py` loads the file by path (`avvio.py:90-103`) and calls the three functions; it tests `type(e).__name__ == "ErroreAggiornamento"` (`avvio.py:186`) to decide whether to speak the exception text | Unchanged | | Old `avvio.py` stays installed after the update. The file must also keep loading with the standard library only. English aliases may be added next to them; the old names must remain the real ones (an alias class would change `__name__`). Call contract, also frozen: each function takes one positional argument, the install root as a `pathlib.Path`; `applica` returns the applied version string or `None`; `all_avvio` and `fallita` return the text to speak or `None`; only the message of an `ErroreAggiornamento` is spoken as is. |
| 1.4 | `grillo\installa.py` (module) | `grillo/installa.py` | zip-install Start-menu shortcut `-m grillo.installa --rimuovi` (0.1.x); marker file checked by `is_grillo_dir` (`grillo/installa_passi.py:24-26`) | Unchanged | | Old shortcuts call it; a newer installer checks for this file in an older install folder. If ever moved, `is_grillo_dir` must accept both names. |
| 1.5 | `grillo\installa_passi.py` (module) | `grillo/installa_passi.py` | Inno `PrepareToInstall` and the uninstaller (`installatore/grillo.iss:96,176`), run against the code already installed | Unchanged | | A new installer calls it in an old install; an old uninstaller calls it in a newer `grillo\`. |
| 1.6 | `grillo\risorse\grillo.ico` | `installatore/grillo.iss:34,72-76`; `grillo/installa.py:184` | icon of every shortcut created by 0.1.x installers; `UninstallDisplayIcon` stored in the registry at install time | Unchanged | | The path is baked into existing shortcuts and the uninstall entry; renaming `risorse\` would blank them after an update. Other files may leave `risorse\`; this one may not. |
| 1.7 | `grillo\__init__.py` | | 0.1.x `controlla_zip` rejects a zip without it (`aggiorna.py:288`) | Unchanged | | |
| 1.8 | `python\` (`python.exe`, `pythonw.exe`) | `tools/crea_pacchetto.py`, `installatore/grillo.iss` | shortcuts, uninstaller, `is_grillo_dir` | Unchanged | | Already English; not touched by updates. |
| 1.9 | `modelli\` and its subfolders `piper\`, `kokoro\`, `whisper\`, `classificatore\multilingual-e5-small\`, `decisore\<model>\` | `grillo/config.py:36`, `grillo/instrada.py:68`, `grillo/decisore_locale.py:24`, `grillo/scarica_voci.py:42` | the full installer up to 0.2.7; since the light installer (section 16) only downloads asked for by the user: the Piper voices in `<install>\modelli\piper\`, the other groups in the `modelli\` of the user's data folder, looked up in `<install>\modelli\` first (`grillo/model_files.py` `folders`) | Unchanged | | An update cannot move them (they are outside `grillo\`). Renaming needs a `BASE` bump plus a fallback lookup: not worth it. The same subfolders in both places. |
| 1.10 | `nativo\grillo_nvdactl.exe`, `nativo\liblouis\` | `grillo/ricevitori.py:242`, `grillo/braille_traduci.py:27` | full installer only; on the Mac the whole package, which brings of `nativo/` only `liblouis/` with `liblouis.dylib`, the tables and the license (`tools/create_mac_package.py` `copy_liblouis`, `install-grillo.sh` `ITEMS`) | Unchanged | | Outside `grillo\`; updates cannot ship programs (`aggiorna.py` `VIETATE`). |
| 1.11 | `avvio.py` (module `avvio`) | `avvio.py` | every shortcut `-m avvio`; the supervisor relaunches `-m avvio --dopo PID` (`grillo/supervisore.py:91`) | Unchanged | | Installed shortcuts and the supervisor of any version call it by this name. |
| 1.12 | `logs\` | `grillo/__main__.py:454` | all processes; the diagnostics window; users are told to send it | Unchanged | | Already English. |
| 1.13 | Log file names: `supervisore.log`, `lettore.log`, `assistente.log`, `interfaccia.log`, `grillo.log`, `<role>-<pid>.log`, `errori-<role>.log`, `braille.log`, `agente.log`, `installazione.log` | `grillo/__main__.py:455-477`, `grillo/agente.py:95`, `grillo/installa.py:472`, read by `grillo/interfaccia/finestre.py:482` | written and read by the same version | Rename (done) | `supervisor.log`, `reader.log`, `assistant.log`, `interface.log`, `grillo.log`, `<name>-<pid>.log`, `errors-<name>.log`, `braille.log`, `agent.log`, `install.log` | Done. Nothing else reads them. The 0.1.x files left on disk are not migrated or deleted: they simply stop growing. `docs/` and the error messages that name them (`installa.py`, `assistant.py`) are updated. |
| 1.14 | `memoria\` | `grillo/memory.py:28`; kept by `installa.py:46` `NOT_COPIED` | assistant (all versions, including after rollback) | Unchanged | | See section 10 and decision 6. |
| 1.15 | `overlay.ini` (keys `x`, `edge`, `bottom`) | `grillo/overlay.py:616,993` | overlay; kept by `installa.py:46` | Unchanged | | Already English. |
| 1.16 | `criteri.json` beside the program (package policies; `--reader-only` packages of 0.1.x write `{"predefinite": {"generale.avvia_assistente": false}}`; those of 0.2 up to 0.2.7 write `policies.json` with `{"defaults": {"general.start_assistant": false}}`; since the light installer `--reader-only` writes nothing) | `grillo/impostazioni.py:823`, `avvio.py:60`, `tools/crea_pacchetto.py:400` | written once by the package; read by every later `grillo\` | Alias | `policies.json` | Old packages keep this file with Italian section and setting keys after any number of updates. Same rule as 8.1. |
| 1.17 | `.env` beside the program | `grillo/impostazioni.py:824-847` | written by `crea_pacchetto`; imported into the user's settings when it changes | Unchanged | | Standard name. The variable names inside are section 6. |
| 1.18 | `LICENSE`, `THIRD_PARTY.md` | `tools/crea_pacchetto.py:402` | users | Unchanged | | Already English. |
| 1.19 | `CODICE_SORGENTE.txt`, `LEGGIMI.txt`, `Installa Grillo.cmd` | `tools/create_package.py` (`INSTALL_CMD_NAME`, `README_NAME`, `SOURCE_NAME`); `grillo/installa.py` `NOT_COPIED`, `OLD_FILES`; `tools/create_installer.py`; `installatore/grillo.iss` `[Files]` `Excludes`, `[InstallDelete]` | people opening the package; the build checks the `.cmd` exists | Renamed (decision 7, Task 11) | `SOURCE_CODE.txt`, `README.txt` (English, then Italian), `Install Grillo.cmd` (English, then Italian) | The installer has English pages now. Old installs may hold `LEGGIMI.txt`/`CODICE_SORGENTE.txt`: the Inno installer deletes them (`[InstallDelete]`) and `installa.py` deletes `CODICE_SORGENTE.txt` on reinstall; both old names stay in `NOT_COPIED` and the Inno `Excludes`, and `create_package.py` still recognises a 0.1.x package folder by `Installa Grillo.cmd`. |
| 1.20 | gettext domain `grillo`, `grillo\locale\<lang>\LC_MESSAGES\grillo.mo` | `grillo/i18n.py`; `grillo/aggiorna.py:37-64` | `grillo/i18n.py` in the running package; `grillo/aggiorna.py` when `avvio.py` loads it by path | Unchanged | | Product name. **Contract:** loaded by path, `aggiorna.py` reads its catalog when the file is loaded, **before any folder swap** (commit `4204ede`, test `test_il_ritorno_indietro_parla_nella_lingua_anche_senza_locale_dopo_lo_scambio`). After a rollback swap, `grillo\` is an older version that may have no `locale\` (0.1.15 to 0.1.19), and the texts of `all_avvio`, `_ritorna` and `fallita` are translated after the swap. Before this fix they came out in English. |
| 1.21 | `python\Lib\site-packages\grillo.pth`, content `../../..` | `tools/crea_pacchetto.py:210-211` | the packaged Python at every start: it puts the install folder on `sys.path`, so `-m avvio` and `-m grillo` work from any working folder | Unchanged | | Outside `grillo\`, so updates never touch it, and every shortcut depends on it. Its name and content stay. |

## 2. Updater state (install folder)

All of these are written by one version and read by another: the running version downloads and prepares,
the old `aggiorna.py` applies, the new one counts the starts, an old one may come back on rollback.

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 2.1 | `grillo.vecchia\` | `grillo/aggiorna.py:349,382,390`; `avvio.py:93,103` | 0.1.x `avvio.py` (`_recupera`, fallback load), 0.1.x `aggiorna.py`, `installa.py:136`, `installatore/grillo.iss:62` | Unchanged | | The old launcher looks for it by name. |
| 2.2 | `grillo.guasta\` | `grillo/aggiorna.py:382` | 0.1.x `aggiorna.py`, `installa.py:137`, `installatore/grillo.iss:63` | Unchanged | | Same pair of folders, same readers. |
| 2.3 | `aggiornamenti\` | `grillo/aggiorna.py:79` | every `aggiorna.py`, `installa.py:138`, `installatore/grillo.iss:64` | Unchanged | | Shared by old and new updater code. |
| 2.4 | `aggiornamenti\nuova\`, `aggiornamenti\scarico\`, `grillo-<v>.zip`, `grillo-<v>.zip.parte` | `grillo/aggiorna.py:242-264,327,348`; `grillo/aggiornatore.py:174` | prepared by the running version, applied by the `aggiorna.py` that `avvio.py` loads at the next start | Unchanged | | Keeping the whole tree frozen removes any doubt about which version prepares and which applies. |
| 2.5 | `pronto.json`, keys `versione`, `base`, `note` | `grillo/aggiorna.py:331,347`; `grillo/aggiornatore.py:160` | written by the running version, read by `applica` at the next start | Unchanged | | Shared between versions. |
| 2.6 | `in_prova.json`, keys `versione`, `avvii`, `fallita`, `richiesto` | `grillo/aggiorna.py:356-462` | written by the **old** `applica` during the update, read by the **new** `all_avvio` and `segna_riuscito`; read by the old code on rollback | Unchanged | | Crosses the version boundary in both directions. With a full disk it is written over the old contents: spaces may follow the JSON, and `avvii` 9 stands for `fallita`. |
| 2.7 | `stato.json`, keys `scartate`, `ultima` | `grillo/aggiorna.py:315-321,371,449,458` | every version | Unchanged | | Same. |

## 3. Release and manifest

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 3.1 | Repository `digitARTI/Grillo`, API `…/releases/latest` | `grillo/aggiorna.py:97-98` | 0.1.x clients | Unchanged | | Installed clients ask this URL. |
| 3.2 | Tag `v<X.Y.Z>` | `tools/pubblica_release.py:126` | 0.1.x clients (`tag_name`, `lstrip("v")`, `aggiorna.py:203`) | Unchanged | | |
| 3.3 | Assets `grillo-<v>.zip`, `grillo-<v>.json`, `grillo-<v>.json.sig` | `tools/pubblica_release.py:50,65,74`; `grillo/aggiorna.py:205-218` | 0.1.x clients | Unchanged | | Fixed by the plan. |
| 3.4 | Manifest keys `versione`, `base`, `pacchetti_minimi`, `note`, `sha256`, `dimensione`, `file` | `tools/pubblica_release.py:62-63`; `grillo/aggiorna.py:209-218` | 0.1.x clients (all except `file`, which nobody reads) | Unchanged | | Fixed by the plan; `file` stays to avoid two manifest formats. |
| 3.5 | Zip layout and the 0.1.x limits a new zip must pass: only `grillo/…` entries, no absolute paths, no `..`, no `:`, no links; must contain `grillo/__init__.py`; download at most `MAX_ZIP` = 50 MB; unpacked at most `MAX_DECOMPRESSO` = 200 MB; no file with an extension in `VIETATE` (`.exe .dll .pyd .bat .cmd .lnk .msi .scr .ps1 .vbs .com`); no path part that ends in a dot or a space, or whose name before the first dot is a reserved device name (`RISERVATI`: `CON PRN AUX NUL COM1-9 LPT1-9`) | `grillo/aggiorna.py:76-82,242-264,268-291` | 0.1.x clients check every new release with these rules | Unchanged | | A release that breaks any of them is refused by every installed 0.1.x Grillo. The limits may only get looser in new code; the release must still pass the oldest ones. |
| 3.6 | User-Agent `Grillo/<version>` | `grillo/aggiorna.py:177` | GitHub | Unchanged | | Product name. |
| 3.7 | Installer asset `Grillo-Setup-<v>.exe` and its `.sha256` | `installatore/grillo.iss` `OutputBaseFilename`; `tools/create_installer.py`; `.github/workflows/rilascio.yml` | people, links in docs, `CODE_SIGNING_POLICY.md` | Unchanged | | Already English; links and the signing policy name it. The unsigned one has the suffix of 3.8. |
| 3.8 | Suffix `-non-firmato.exe` of the unsigned installer asset; workflow artifact `installatore-non-firmato` | `.github/workflows/rilascio.yml:77,107` | the suffix is a public asset name, named in `README.md`, `README.it.md`, `CODE_SIGNING_POLICY.md` and `docs/installer.md`; the artifact name only inside the workflow | Renamed (Task 11) | suffix `-unsigned.exe` (asset `Grillo-Setup-<v>-unsigned.exe` and its `.sha256`); artifact `installer-unsigned` | Changed together with the documents, which say that 0.1.x had `-non-firmato`. The updater never reads the installer asset (it asks only for 3.3), so installed clients are not affected. The artifact is passed to SignPath by id, not by name. |
| 3.9 | Workflow file `rilascio.yml`, inputs `version` (was `versione`), `tag`, `commit`, env `VERSION` (was `VERSIONE`), `FIRMA` | `.github/workflows/rilascio.yml`; `tools/publish_release.py` (`gh workflow run … -f version=`) | `publish_release.py`, `CODE_SIGNING_POLICY.md:9,20`, `docs/installer.md` | File name: Unchanged (decision 8). Inputs and env: Done: English names, no alias | inputs `version`, `tag`, `commit`; env `VERSION` | No alias is needed: only `publish_release.py` dispatches the workflow, and `gh workflow run` uses the workflow file on `main`, which the script has just pushed from the same checkout, so sender and receiver always change together. An old `publish_release.py` (0.2.1 or earlier, sending `versione=`) no longer starts a build: use the one of the commit you release. `FIRMA` is internal to the file and stays. |
| 3.10 | SignPath `project-slug: grillo`, `signing-policy-slug: release-signing` | `.github/workflows/rilascio.yml:88-89` | SignPath configuration | Unchanged | | External configuration. |
| 3.11 | Inno defines `/DVersione=`, `/DOrigine=` | `installatore/grillo.iss:11-16`; `tools/create_installer.py` | the build only | Renamed (Task 11) | `/DVersion=`, `/DSource=` (`create_installer.py --source`, `--origine` still accepted) | Both files changed together. |
| 3.12 | `grillo/versione.py`: `VERSIONE`, `BASE` | `grillo/versione.py`; `tools/pubblica_release.py`; `grillo/aggiorna.py:155-158` | the same version's code and the release tool | Rename | e.g. `VERSION`, `BASE` | Each version imports only its own copy. The release tool rewrites the file, so update its template at the same time. |
| 3.13 | Tool scripts and flags called by the release workflow: `tools\genera_terze_parti.py --check` (was `--controlla`, still accepted), `tools\scarica_modelli.py` (up to 0.2.8), `tools\crea_pacchetto.py --commit <sha>`, `tools\crea_installatore.py <version>` | `.github/workflows/rilascio.yml:50,57,69,71` | the CI build of every release | Rename only together with the workflow | per Task 8 | The workflow calls them by path and flag. Rename a script or a flag in the same commit as the workflow lines, and run the workflow once ("Run workflow" without a tag) before the next release. Re-dispatching it for a commit from 0.2.1 or earlier fails (the file comes from `main` and calls `generate_third_party.py --check`, unknown to old commits): to rebuild an old release, dispatch the workflow from that tag's file (`gh workflow run rilascio.yml --ref vX.Y.Z …`) with the old input names. |

## 4. Installers and shortcuts

There is **no Run registry value and no scheduled task**: start with Windows is the Startup-folder shortcut
`Grillo.lnk` (`grillo/installa.py` `autostart`, `installatore/grillo.iss` `[Icons]` `{userstartup}\Grillo`).

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 4.1 | AppId `{21765D78-E765-48B9-B046-B7F8FE818924}` (uninstall key `…_is1`) | `installatore/grillo.iss:18` | Windows, Inno upgrades | Unchanged | | Fixed by the plan. |
| 4.2 | `AppName`, `DefaultDirName={localappdata}\Grillo`, `DefaultGroupName=Grillo` | `installatore/grillo.iss:19,26,27` | Windows | Unchanged | | Product name. |
| 4.3 | `[Tasks]` names `avvio`, `desktop` (and `assistente`, `assistente\piper`, `assistente\kokoro`, 16.1) | `installatore/grillo.iss` `[Tasks]` | Inno stores the chosen task names in the uninstall key and pre-selects them on the next install | Unchanged | | Renaming makes upgrades forget the user's choices. The labels (`Description`) are `{cm:TaskStartup}`, `{cm:TaskDesktop}`, in English and Italian (decision 7, Task 11). |
| 4.4 | `[InstallDelete]`: `{app}\grillo`, `python`, `grillo.vecchia`, `grillo.guasta`, `aggiornamenti`, `LEGGIMI.txt`, `CODICE_SORGENTE.txt`, `{userstartup}\Grillo.lnk`, `{group}\` `Impostazioni di Grillo.lnk`, `Disinstalla Grillo.lnk`, `Grillo Settings.lnk`, `Uninstall Grillo.lnk` | `installatore/grillo.iss` `[InstallDelete]` | the new installer, over an old install | Unchanged (entries added in Task 11) | | These are the names an old install may contain (sections 1 and 2, 1.19, 4.6, 4.7). If any folder is ever renamed, the old name must stay listed here too. The shortcuts of both languages are deleted before `[Icons]` writes those of the installer language. `modelli` left the list with the light installer (section 16): the package has no models, and those there were downloaded or came with an older package. |
| 4.5 | Shortcut `Grillo.lnk` (Start menu, desktop, Startup), target `pythonw -E -s -m avvio`, hotkey Ctrl+Alt+G | `installatore/grillo.iss` `[Icons]`; `grillo/installa.py` `LINKS`, `START_KEY` | Windows; `general.start_with_windows` creates/deletes the Startup one (`installa.py` `autostart`) | Unchanged | | Product name; the target is item 5.1. |
| 4.6 | Shortcut name `Impostazioni di Grillo` | `installatore/grillo.iss` `[CustomMessages]` `SettingsShortcut`; `grillo/installa.py` `SETTINGS_LINK` | Start menu | Renamed by language (decision 7, Task 11) | `Grillo Settings` (English installer, or Grillo in English for the zip install); `Impostazioni di Grillo` in Italian | User-visible, so it follows the language of the installer (Inno) or of Grillo (`installa.py`). Both installers delete the shortcut under both names before writing it (Inno: 4.4; `installa.py`: on install; its uninstall removes the whole Start menu folder). New shortcuts run `--settings` (5.4). |
| 4.7 | Shortcut name `Disinstalla Grillo` (Inno: `unins000.exe`; zip install: `-m grillo.installa --remove`, `--rimuovi` up to 0.2.1) | `installatore/grillo.iss` `[CustomMessages]` `UninstallShortcut`; `grillo/installa.py` `UNINSTALL_LINK` | Start menu | Renamed by language (decision 7, Task 11) | `Uninstall Grillo`; `Disinstalla Grillo` in Italian | Same as 4.6. The zip-install target is 5.5. |
| 4.8 | Uninstaller parameter `/PULISCIDATI=si` | `installatore/grillo.iss:145,152` | admins' scripts, `docs/installatore.md`; read by the `unins000.exe` of the version that installed | Alias | `/CLEANDATA=yes` | Each uninstaller only knows the name it was compiled with: new installers accept both. |
| 4.9 | Installer parameter `/VOCELOG=<file>` | `installatore/voce.iss` `VoiceLog` | installer tests | Alias (Task 11) | `/VOICELOG=<file>` | Tests only; the new name is read first, the old one still works. |
| 4.10 | `[Run]` and `StopGrillo` (0.1.x: `Ferma`): `python -m compileall …`, `-m grillo.installa_passi --ferma --cartella "<dir>"`; the uninstaller's `--clean-data --folder` (`--pulisci-dati --cartella` up to 0.2.1) | `installatore/grillo.iss` `[Run]`, `StopGrillo`, `CurUninstallStepChanged` | see 5.7 | Unchanged (`StopGrillo`); the uninstaller's call uses the English names | | `StopGrillo` runs the `grillo\` already installed before copying, which may be 0.2.1 or older and know only `--ferma --cartella`: it keeps writing them. The uninstaller runs a `grillo\` at least as new as itself. |

## 5. Command lines and module entry points

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 5.1 | `python -m avvio` | `avvio.py` | every Grillo shortcut and the installer `[Run]` | Unchanged | | 0.1.x shortcuts. |
| 5.2 | `--after PID` (was `--dopo PID`) | `avvio.py` `main`; sent by `grillo/supervisor.py` `relaunch` (`--dopo`) and `avvio.py` `_relaunch` (`--after`) | the supervisor of **any** version calls the installed `avvio.py`, which may be 0.1.x | Done: English names, Italian aliases kept forever | `--after` | The supervisor keeps writing `--dopo` forever, because the receiver may be an old `avvio.py` (`tests/test_cli_flags.py` checks it). `avvio.py` accepts both; its own relaunch calls the same file, so it writes `--after`. |
| 5.3 | `python -m grillo` (no arguments) | `grillo/__main__.py:439` | Startup and Start-menu shortcuts of the first zip installs (`-E -s -m grillo`, see the `[InstallDelete]` comment) | Unchanged | | Old shortcuts may still exist. |
| 5.4 | `--settings` (was `--impostazioni`) | `grillo/__main__.py` `build_parser` | Start-menu shortcut `Impostazioni di Grillo` of every 0.1.x installer | Done: English names, Italian aliases kept forever | `--settings` | Old shortcuts stay after code-only updates. Since Task 11 both installers write `--settings` (`installatore/grillo.iss`, `grillo/installa.py` `LINKS`), so `--settings` is frozen too. `--impostazioni` is hidden from `--help`. |
| 5.5 | `python -m grillo.installa --remove`, `--folder` (were `--rimuovi`, `--cartella`) | `grillo/installa.py` `parse_arguments` | zip-install shortcut `Disinstalla Grillo` (0.1.x–0.2.1: `--rimuovi`; from 0.2.2: `--remove`); `Installa Grillo.cmd` runs `-m grillo.installa` | Done: English names, Italian aliases kept forever | `--remove`, `--folder` | Old shortcuts call `--rimuovi`. The new shortcut calls the `grillo\` beside it, which is at least as new. |
| 5.6 | `grillo.installa` test flags `--shortcuts`, `--now`, `--no-start` (were `--collegamenti`, `--subito`, `--non-avviare`) | `grillo/installa.py` `parse_arguments` | tests and `tools/` | Done: English names, Italian aliases kept forever | `--shortcuts`, `--now`, `--no-start` | Users' scripts may use the old names. |
| 5.7 | `python -m grillo.installa_passi --stop`, `--clean-data`, `--folder` (were `--ferma`, `--pulisci-dati`, `--cartella`) | `grillo/installa_passi.py` `parse_arguments` | Inno installer (against the old install) and the old uninstaller (against a newer `grillo\`) | Done: English names, Italian aliases kept forever | `--stop`, `--clean-data`, `--folder` | The Italian names are compiled into every `unins000.exe` up to 0.2.1, and `StopGrillo` still writes them (see 4.10). |
| 5.8 | `--core`, `--assistant`, `--interface` (hidden; were `--nucleo`, `--assistente`, `--interfaccia`) | `grillo/__main__.py` `build_parser`; sent by `grillo/supervisor.py` `CHILD_FLAGS` | the supervisor | Done: English names, Italian aliases kept forever | `--core`, `--assistant`, `--interface` | Parent and child normally come from the same `grillo\`; the old names stay for a child started by an older supervisor and for scripts. The roles inside the channel (`nucleo`, …) do not change (section 13). |
| 5.9 | `--reader`, `--console`, `--overlay`, `--with-board`, `--port` (were `--lettore`, `--con-scheda`, `--porta`) | `grillo/__main__.py` `build_parser` | developers, benches, docs; `grillo/agent.py` (same version); an old `avvio.py` passes its arguments on | Done: English names, Italian aliases kept forever | `--reader`, `--console`, `--overlay`, `--with-board`, `--port` | No installed artifact uses them, but users' scripts may. |
| 5.10 | `python -m grillo.agente` | `grillo/agente.py` | none today (only an old docstring says an installer registered it; no released installer did) | Rename | per Task 8 | No shortcut in any released installer calls it. |
| 5.11 | `python -m grillo.overlay --notice TEXT` (was `--avviso`) | `grillo/overlay.py` `parse_arguments`; `grillo/agent.py` | the agent, same version | Done: English names, Italian aliases kept forever | `--notice` | |
| 5.12 | `python -m grillo.impostazioni [--schema] [--importa-env FILE]` | `grillo/impostazioni.py:880-885` | developers, `docs/configurazione.md` | Rename | `python -m grillo.settings`; `--import-env` (`--importa-env` still accepted) | Development command; update the docs. |

## 6. Environment variables

The settings schema keeps a list of variable names per setting (`Impostazione.env`); they are read in
development (`.env`), by benches, and when a package's `.env` is imported. Installed packages carry `.env`
files with the old names.

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 6.1 | `GRILLO_AVVISO` | `avvio.py:114,193,204`; read `grillo/supervisore.py:69` | written by 0.1.x `avvio.py`, read by the supervisor | Alias | `GRILLO_NOTICE` | An old `avvio.py` keeps writing the old name. The supervisor reads both (new first). The new `avvio.py` writes the new name. |
| 6.2 | `GRILLO_CANALE` | `grillo/canale.py:37` | supervisor → its children | Rename | `GRILLO_CHANNEL` | Same version only. |
| 6.3 | `GRILLO_RIAVVIO` | `grillo/supervisore.py:120`; `grillo/lettore.py:2180` | supervisor → reader | Rename | `GRILLO_RESTARTED` | Same version only. |
| 6.4 | `GRILLO_MUTO` | `grillo/parlato.py:122`; `grillo/installa.py:250,453` | developers, tests, `tools/prova_unica.py`, `docs/assistente.md` | Alias | `GRILLO_MUTE` | Developer and test setups may have it set. |
| 6.5 | `GRILLO_IMPOSTAZIONI` (value `nessuno` = no file) | `grillo/impostazioni.py:811-815,821`; `avvio.py:58` | tests, tools, developers | Alias | `GRILLO_SETTINGS` (value `none`, `nessuno` still accepted) | |
| 6.6 | `GRILLO_CRITERI` (same `nessuno`) | `grillo/impostazioni.py:822`; `avvio.py:59` | same | Alias | `GRILLO_POLICIES` | |
| 6.7 | `GRILLO_SCELTA_LOCALE` | `grillo/impostazioni.py:453`; `grillo/scelta.py:59` | `.env`, benches, `docs/assistente.md` | Alias | `GRILLO_LOCAL_CHOICE` | Schema variable. |
| 6.8 | `GRILLO_OVERLAY_TEMA` (values `sistema`/`chiaro`/`scuro`) | `grillo/impostazioni.py:483` | `.env`, `tools/demo_overlay.py` | Alias | `GRILLO_OVERLAY_THEME` | Schema variable; values follow 7.4. |
| 6.9 | `LETTORE_MOTORE`, `LETTORE_PIPER`, `LETTORE_VOCE`, `LETTORE_VELOCITA`, `LETTORE_VOLUME` | `grillo/impostazioni.py:260-287` | packaged `.env` files, developers | Alias | `READER_ENGINE`, `READER_PIPER_VOICE`, `READER_VOICE`, `READER_RATE`, `READER_VOLUME` | Installed `.env` files contain them. |
| 6.10 | `COMPATIBILE_API_KEY`, `COMPATIBILE_BASE_URL`, `COMPATIBILE_MODEL`, `COMPATIBILE_REASONING` | `grillo/impostazioni.py:401-413` (from the service id `compatibile`) | `.env` | Alias | `COMPATIBLE_*` | Follows the service id (7.4). |
| 6.11 | Already English: `TTS_BACKEND`, `KOKORO_VOICE`, `PIPER_VOICE`, `LLM_*`, `DECIDER_*`, `VISION_*`, `<SERVICE>_API_KEY/_BASE_URL/_MODEL/_REASONING` for the other eight services, `DECIDER`, `DECIDER_LOCAL_MODEL`, `DECIDER_TIMEOUT`, `TYPESAFE_URL`, `TYPESAFE_API_KEY`, `JEV_MODEL`, `WHISPER_MODEL`, `MIC_DEVICE`, `OCR_ENGINE`, `SERIAL_PORT` | `grillo/impostazioni.py:223-490`; `tools/crea_pacchetto.py:54` | `.env` | Unchanged | | Values inside follow 7.4 (`DECIDER=locale` is in every package `.env`). |
| 6.12 | `GRILLO_LANGUAGE`, `GRILLO_LANGUAGE_FROM_LAUNCHER` | `grillo/i18n.py:54`; `avvio.py:48,149-174`; `grillo/supervisore.py:84` | developers, tests, `avvio.py` → supervisor | Unchanged | | Already English, new in this release. |
| 6.13 | `GRILLO_CLIENT_NVDA`, `GRILLO_CLIENT_NVDA_32` | `tests/test_ricevitori_windows.py:134,206`; `tools/prova_ricevitori.py:69` | test machines | Unchanged | | Already English. |
| 6.14 | `BRLAPI_AUTH`, `APPDATA`, `LOCALAPPDATA`, `PROGRAMDATA`, `USERNAME`, `TEMP` | various | Windows, BRLTTY | Unchanged | | Not ours. |
| 6.15 | `GRILLO_VOICEOVER_AT_START` (`1`/`0`), `GRILLO_HANDED_OVER` (`1`) | `grillo/supervisor.py` `_voiceover_environment`; read `grillo/reader_start.py` `main` | macOS: supervisor → core | Unchanged | | New, already English. Same version only: the supervisor and the core it starts come from the same `grillo/`. A core started without them (the reader alone) finds out VoiceOver by itself. |
| 6.16 | `GRILLO_PRIVATE` (the number of a pipe's descriptor) | `grillo/private_env.py` `start`, `_receive` | macOS: supervisor → its children | Unchanged | | New, already English. Same version only. On the Mac `GRILLO_CHANNEL` and the keys arrive through that pipe, as a JSON object, and not as variables. |

## 7. User settings (`%APPDATA%\Grillo\impostazioni.json`) and credentials

Format today: `{"versione": 1, "valori": {"<key>": value, …}, "importato": {"da", "impronta", "quando",
"ignorate"}}`. 0.1.x keeps unknown keys in `valori` and writes them back (`grillo/impostazioni.py:737-738`),
and writes `"versione": 1`.

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 7.1 | `impostazioni.json` | `grillo/impostazioni.py:821`; `avvio.py:58` | every version; the new `avvio.py`; all other user files sit beside it (`file_utente.parent`) | Rename+migrate | `settings.json` | First start: if `settings.json` is missing and `impostazioni.json` exists, translate keys and values into the new file; leave the old file untouched for a rollback. The new `avvio.py` reads `settings.json`, then `impostazioni.json`. Changes made in 0.1.x after a rollback are not carried forward (the new file exists); deleting `settings.json` with Grillo closed copies the old file again. A file named by `GRILLO_SETTINGS`/`GRILLO_IMPOSTAZIONI` is read in either format and never copied. Each user file (7.1, 9.1, 9.7, 9.9, 9.11) is copied on its own: a file first created during a rollback is copied when the new version is back, while edits to files already copied are not carried forward; when the old file is newer than its copy, the log names both and says the old one is not read. `cronologia.jsonl` is copied only while `security.history` is on (otherwise a leftover `history.jsonl` is removed). |
| 7.2 | File keys `versione`, `valori`, `importato` (`da`, `impronta`, `quando`, `ignorate`) | `grillo/impostazioni.py:681,727-728,795-797` | settings code; `avvio.py:62` reads `valori` | Rename+migrate | `version` (2), `values`, `imported` (`from`, `fingerprint`, `when`, `ignored`) | Only inside the new file. The fingerprint must be carried over, or the package `.env` is imported again over the user's choices. |
| 7.3 | The 106 setting keys | `grillo/impostazioni.py:223-490` | user file, policies, exported files, `python -m grillo.impostazioni`, docs | Rename+migrate in the user file; Alias in policies and imported files | table 7.A | |
| 7.4 | Choice values stored in settings | `grillo/impostazioni.py` (`scelte`, `alias`) | user file, policies, `.env` | Alias (through the existing `Impostazione.alias` map) | table 7.B | Policies and `.env` files with old values must keep working; the migration also rewrites the values. |
| 7.5 | Damaged-file names `impostazioni.json.rotto-<timestamp>`, temporary `*.tmp` | `grillo/impostazioni.py:683,711` | nobody reads them back | Rename | `<file>.damaged-<timestamp>` | |
| 7.6 | Exported settings: default name `impostazioni-grillo.json`, keys `versione`, `valori` | `grillo/interfaccia/finestra_impostazioni.py:685-713` | users move them between PCs and versions | Alias on import (old container and setting keys); Rename the default name | `grillo-settings.json`, keys as 7.2 | A file exported by 0.1.x must import into the new version. The reverse does not work: 0.1.x looks only for `valori` and Italian keys, so a new export imported into 0.1.x imports nothing (it says so, without harm). Accepted; say it in the docs. |
| 7.7 | Credential target names `Grillo:<setting key>` for the 13 secret settings: `Grillo:motori.{cervello,decisore,vista}.chiave`, `Grillo:servizi.{openai,openrouter,deepseek,groq,mistral,gemini,ollama,lmstudio,compatibile}.chiave`, `Grillo:decisore.typesafe_chiave` | `grillo/impostazioni.py:504-507` | every version; uninstall deletes `Grillo:*` | Unchanged (decision 2) | | Target names embed the setting key. |
| 7.8 | Credential prefix `Grillo:`, `UserName` `Grillo`, enumeration filter `Grillo:*` | `grillo/impostazioni.py:504,531`; `grillo/installa_passi.py:64` | every version, every uninstaller | Unchanged | | Uninstallers of any version delete by this filter. |
| 7.9 | Credential `Comment` `Grillo: <label>` | `grillo/impostazioni.py:531` | shown in Credential Manager | Rename | (follows the label language) | Display text, never read. |

### 7.A Setting keys

Categories: `generale`→`general`, `lettore`→`reader`, `assistente`→`assistant`, `tastiera`→`keyboard`,
`braille`, `web`, `motori`→`engines`, `servizi`→`services`, `decisore`→`decider`, `ascolto`→`listening`,
`intelligenti`→`smart`, `sicurezza`→`security`, `aspetto`→`appearance`, `scheda`→`board`,
`aggiornamenti`→`updates`. The category ids in `CATEGORIE` are only UI and need no compatibility.

| Line | Current key | New key |
|---|---|---|
| 223 | `aggiornamenti.modo` | `updates.mode` |
| 230 | `general.language` | unchanged |
| 234 | `generale.avvisa_altri_lettori` | `general.warn_other_readers` |
| 237 | `lettore.ricevi_nvda` | `reader.receive_nvda` |
| 241 | `lettore.ricevi_jaws` | `reader.receive_jaws` |
| 244 | `generale.avvia_lettore` | `general.start_reader` |
| 248 | `generale.avvia_assistente` | `general.start_assistant` |
| 251 | `generale.avvio_con_windows` | `general.start_with_windows` |
| 253 | `generale.suoni` | `general.sounds` |
| 256 | `generale.guida_fatta` | `general.first_start_done` |
| 260 | `lettore.motore` | `reader.engine` |
| 268 | `lettore.voce_piper` | `reader.voice_piper` |
| 271 | `lettore.voce_onecore` | `reader.voice_onecore` |
| 274 | `lettore.voce_sapi5` | `reader.voice_sapi5` |
| 277 | `lettore.voce_sapi5_altre` | `reader.voice_sapi5_other` |
| 280 | `lettore.parole_inglesi` | `reader.english_words` |
| 284 | `lettore.velocita` | `reader.rate` |
| 286 | `lettore.volume` | `reader.volume` |
| 288 | `lettore.fili_piper` | `reader.piper_threads` |
| 296 | `assistente.motore_voce` | `assistant.voice_engine` |
| 304 | `assistente.voce_kokoro` | `assistant.voice_kokoro` |
| 306 | `assistente.voce_piper` | `assistant.voice_piper` |
| 311 | `tastiera.tasto_grillo` | `keyboard.grillo_key` |
| 316 | `tastiera.eco_caratteri` | `keyboard.echo_characters` |
| 319 | `tastiera.eco_parole` | `keyboard.echo_words` |
| 323 | `web.rileggi_dopo` | `web.reread_after` |
| 328 | `braille.attivo` | `braille.enabled` |
| 333 | `braille.produttori` | `braille.manufacturer_drivers` |
| 340 | `braille.driver` | unchanged |
| 348 | `braille.brltty` | unchanged |
| 352 | `braille.porta` | `braille.port` |
| 357 | `braille.tabella` | `braille.table` |
| 364 | `braille.tempo_messaggi` | `braille.message_timeout` |
| 367 | `braille.formattazione` | `braille.formatting` |
| 371 | `braille.cursore_lampeggia` | `braille.cursor_blink` |
| new | `reader.secure_desktop` (read the Windows permission prompt; default on) | unchanged: born in English, no Italian alias. Read by the supervisor (`grillo/ease_of_access.py`) and, as `secure_settings.KEYS` says, copied for the secure desktop (section 15) |
| new | `security.log_texts` (write the texts in the logs; default off) | unchanged: born in English, no Italian alias |
| 383-398 | `motori.<role>.<field>`, role `cervello`/`decisore`/`vista`, field `servizio`/`modello`/`indirizzo`/`chiave`/`ragionamento` (15 keys) | `engines.<role>.<field>`, role `brain`/`decider`/`vision`, field `service`/`model`/`url`/`key`/`reasoning` |
| 400-413 | `servizi.<service>.<field>`, 9 services, field `chiave`/`indirizzo`/`modello`/`ragionamento` (36 keys) | `services.<service>.<field>`, service `compatibile`→`compatible`, field `key`/`url`/`model`/`reasoning` |
| 418 | `decisore.motore` | `decider.engine` |
| 423 | `decisore.modello_locale` | `decider.local_model` |
| 426 | `decisore.attesa` | `decider.timeout` |
| 428 | `decisore.typesafe_indirizzo` | `decider.typesafe_url` |
| 430 | `decisore.typesafe_chiave` | `decider.typesafe_key` |
| 431 | `decisore.jev_modello` | `decider.jev_model` |
| 436 | `ascolto.whisper` | `listening.whisper` |
| 439 | `ascolto.microfono` | `listening.microphone` |
| 443 | `intelligenti.ocr` | `smart.ocr` |
| 447 | `intelligenti.classificatore` | `smart.classifier` |
| 451 | `intelligenti.scelta_locale` | `smart.local_choice` |
| 454 | `intelligenti.contesto_lettore` | `smart.reader_context` |
| 460 | `intelligenti.soglia_comandi` | `smart.command_threshold` |
| 465 | `sicurezza.attesa_conferma` | `security.confirm_timeout` |
| 468 | `sicurezza.powershell` | `security.powershell` |
| 470 | `sicurezza.memoria_app` | `security.app_memory` |
| 473 | `sicurezza.cronologia` | `security.history` |
| 478 | `aspetto.overlay` | `appearance.overlay` |
| 482 | `aspetto.tema` | `appearance.theme` |
| 487 | `scheda.porta` | `board.port` |

The old→new map is one table in code, used by the migration, by the policies reader and by the settings
import. The migration also keeps unknown keys (as today), so a key added by a later version survives.

### 7.B Stored choice values

| Setting (new key) | Current values | New values (old ones stay as aliases) |
|---|---|---|
| `updates.mode` | `chiedi`, `avvisa`, `spento` | `ask`, `notify`, `off` |
| `reader.engine` | `piper`, `onecore`, `sapi5`, `sapi5_altre` (+ aliases `windows`, `sapi`, `sapi5_custom`, `personalizzate`) | `sapi5_altre`→`sapi5_other`; the rest unchanged; all existing aliases kept |
| `assistant.voice_engine` | `kokoro`, `piper`, `lettore` (+ alias `windows`) | `lettore`→`reader`; alias `windows` kept |
| `keyboard.grillo_key` | `entrambi`, `ins`, `blocmaiusc`, `applicazioni`, `bloccscorr` | `both`, `insert`, `capslock`, `applications`, `scrolllock` |
| `engines.*.service`, service ids in `services.*` | …, `compatibile` | `compatible`; the other ids unchanged |
| `engines.*.reasoning`, `services.*.reasoning` | `""`, `si`, `no` (+ aliases `vero`, `falso`, `sì`, `true`, …) | `yes` instead of `si`; all aliases kept |
| `decider.engine` | `locale`, `llm`, `jev` | `locale`→`local` |
| `appearance.theme` | `sistema`, `chiaro`, `scuro` | `system`, `light`, `dark` |
| `general.language`, `braille.driver`, `smart.ocr` | `auto`/`en`/`it`; `auto`/`hid`/…/`brltty`; `windows`/`rapidocr` | unchanged |
| `braille.table` | liblouis table ids and `grillo8` | unchanged (external ids; `grillo8` is a product name) |
| ports, voices, models (`braille.port`, `board.port`, `reader.voice_*`, `assistant.voice_*`, `listening.whisper`, `decider.local_model`, …) | `auto`, `off`, `COMn`, voice and model ids | unchanged (external ids) |

Yes/no settings are stored as JSON booleans; the yes/no words of every language profile stay accepted.

## 8. IT policies (`%PROGRAMDATA%\Grillo\criteri.json`)

Written by hand or by deployment tools; one file may serve PCs with different Grillo versions.

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 8.1 | `criteri.json` (machine and package, 1.16) | `grillo/impostazioni.py:822-823`; `avvio.py:59-60` | admins; every version; `avvio.py` | Alias (decision 3) | `policies.json` | At each level (package, machine) both files are read when both exist, and merged: a lock or a default from either applies. Where both set the same key to different values, `criteri.json` wins (the admin's existing file) and the disagreement is reported as a problem. Reason: BUILTIN\Users can create files in `%PROGRAMDATA%\Grillo`, so a new `policies.json` (even `{}`) must never hide a lock of `criteri.json`. Revised in fix round 1 of Task 9; the first version read only one file per level. `GRILLO_POLICIES`/`GRILLO_CRITERI` name a single machine file. |
| 8.2 | Sections `predefinite`, `bloccate` | `grillo/impostazioni.py:744`; `avvio.py:61-63` | same | Alias | `defaults`, `locked` | Accepted in either file. Both names in one file: merged, the English one wins on the same key. |
| 8.3 | Setting keys and values inside | table 7.A / 7.B | same | Alias | 7.A / 7.B | Old keys and values accepted forever. Admins with mixed fleets keep the old names, which every version reads; 0.1.x ignores English keys (reports "unknown setting"). |

## 9. Other user files (`%APPDATA%\Grillo`)

All of them except `touchpad_ripristino.json` sit beside the settings file (`IMPOSTAZIONI.file_utente.parent`); `touchpad_ripristino.json` is always in `%APPDATA%\Grillo` itself, even when `GRILLO_IMPOSTAZIONI` moves the settings. The folder
`%APPDATA%\Grillo` and `%PROGRAMDATA%\Grillo` are **unchanged** (product name; the uninstall step deletes the
whole folder, `grillo/installa_passi.py:55-58`).

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 9.1 | `tasti.json` | `grillo/comandi.py:271-275` | keyboard-commands window; every version | Rename+migrate | `keys.json` | Written by the UI. Copy-migration as 7.1, with the command ids translated. `keys.json` itself also accepts the old ids. |
| 9.2 | `tasti.json` content: `{<command id>: [ctrl, shift, vk(, alt)] \| null}` — the 46 command ids (table 9.A) | `grillo/comandi.py:64-121,278-311` | same | Alias (decision 5) | table 9.A | The ids are the reader's method names, which Task 8 renames; a hand-edited or restored old file must keep working. The list format is unchanged. |
| 9.3 | `braille.json` (file name) | `grillo/lettore.py:2108`; `grillo/braille_presentazione.py:206` | written by hand | Unchanged | | Already English. |
| 9.4 | `braille.json` vocabulary: sections `ordine`, `ruoli`, `stati`, `per_ruolo`, `app`; pieces `intestazione`, `nome`, `ruolo`, `stato`, `posizione`, `contesto`; default role `elemento`; 30 role ids (`pulsante`, `casella di controllo`, …) and 17 state ids (`selezionata`, `non selezionata`, …) | `grillo/braille_presentazione.py:41,46-69,148,162-205` | written by hand; documented in the module docstring and docs | Alias (decision 4) | `order`, `roles`, `states`, `per_role`, `app`; `header`, `name`, `role`, `state`, `position`, `context`; `element`; English role and state ids (`grillo/braille_presentation.py` `ROLE_ALIASES`, `STATE_ALIASES`: e.g. `button`, `check box`, `checked`; the item-with-a-check-box states `spuntato`, `non spuntato`, `spuntato in parte` are `ticked`, `not ticked`, `half ticked`, because in English they are spoken like `checked`) | A file written by hand cannot be migrated behind the user's back. `per_role` may also use the spoken role text, as today. With an Italian and an English name in one file, the English one wins. |
| 9.5 | `braille_tasti.json` (file name) | `grillo/lettore.py:373,806` | written by hand | Alias (decision 4) | `braille_keys.json` | The new name is read first; if it is missing, the old one. |
| 9.6 | `braille_tasti.json` vocabulary: gesture names (`punto1`…`punto8`, `spazio`, `spazio_sinistro`/`_destro`, `avanti`, `indietro`, `joystick_*`, `dpad_*`, `bilanciere_*`, `tasto_*`, `instradamento<n>_<k>`, `carattere:<c>`), action prefixes `barra:`, `tasti:`, `comando:`, bar actions `avanti`, `indietro`, `studio`, key names (`maiusc`, `invio`, `canc`, `inizio`, `fine`, `pagsu`, `paggiu`, `su`, `giu`, `sinistra`, `destra`, `applicazioni`, `spazio`, …) | `grillo/braille_tasti.py:30-66,90-130`; `grillo/braille_hid.py:48-52`; `grillo/braille_brlapi.py:48-109`; `grillo/braille_produttori/*.py` | written by hand | Alias (decision 4) | `dot1`…`dot8`, `space`, `space_left`/`space_right`, `forward`, `back`, `joystick_up`/`down`/`left`/`right`/`center`, `dpad_*` likewise, `rocker_up`/`down`/`pressed`, `key_<name>` (BrlAPI keys: `key_home`, `key_end`, `key_delete`, `key_tab`…), `routing<n>_<k>`, `char:<c>`; `display:`, `keys:`, `command:`; `forward`, `back`, `study`; `shift`, `enter`, `delete`, `insert`, `home`, `end`, `pageup`, `pagedown`, `up`, `down`, `left`, `right`, `applications`, `space` (`grillo/braille_keys.py` `gesture_name`, `action_name`) | Same as 9.4. Command ids after `comando:`/`command:` follow 9.A. The drivers may still produce Italian key names: the reader turns them into the English ones before using the map. |
| 9.7 | `dizionario.json` | `grillo/dizionario.py:35-37` | dictionary window; every version | Rename+migrate | `dictionary.json` | Written by the UI. |
| 9.8 | `dizionario.json` keys `scritto`, `detto`, `maiuscole` | `grillo/dizionario.py:40-52,76-83` | same; the built-in `grillo/risorse/pronuncia_inglese.json` uses the same keys | Rename+migrate | `written`, `spoken`, `match_case` | Migrated with the file; the built-in list ships inside `grillo\` and changes with the code. |
| 9.9 | `etichette.json` | `grillo/etichette.py:63` | Grillo+E; every version | Rename+migrate | `labels.json` | Written by the reader. |
| 9.10 | `etichette.json` keys: `<exe>\|<UIA control type>\|id=<AutomationId>` or `<exe>\|<type>\|<class>\|x,y,w,h` | `grillo/etichette.py:35-49` | same | Unchanged | | No Italian in it; changing the format would forget every label. |
| 9.11 | `cronologia.jsonl` | `grillo/interfaccia/finestre.py:338` | history window | Rename+migrate | `history.jsonl` | Turning the history off, or deleting it, removes the old copy too: the user asked for nothing to stay on disk. |
| 9.12 | `cronologia.jsonl` keys `ora`, `ruolo`, `testo` (role values `user`, `grillo`) | `grillo/interfaccia/finestre.py:341-357` | same | Rename+migrate | `time`, `role`, `text` | Migrated with the file. |
| 9.13 | `touchpad_ripristino.json` (keys are Windows `TOUCHPAD_PARAMETERS` field names) | `grillo/touchpad.py:156-158,183` | written when touchpad mode starts, removed when the gestures are restored; read at the next reader start, which can be a **different** version (a crash with an update pending, or a rollback) | Unchanged | | Crash-recovery state that any version may have to read. A rollback version looks only for this name (`grillo/touchpad.py:158`), and with copy semantics a renamed file would never go away. The content already uses Windows' English field names. |
| 9.14 | `followed.json`: `{"<program>": [{"id": "<AutomationId>", "tipo": <UIA control type>, "nome": "<name>"}]}`, the program is the executable in lowercase without `.exe`; on the Mac `id` is the AXIdentifier, or the place in the window (`/AXGroup:1/AXStaticText:0`) | `grillo/app_modules/watch.py` `Followed` | Grillo+Shift+P, since 0.2.17 | New | | Changing the format or the keys would forget what the user follows. Items are kept whole when the file is rewritten, so a key can be added later; never rename one. |

### 9.A Command ids (`keys.json` keys, `command:` actions)

Defined in `grillo/commands.py`; the old→new map is `grillo/migrate.py` `COMMAND_ALIASES`, kept forever for
reading (decision 5). The new ids are the reader's method names as Task 8 renamed them (Task 9 also renamed the
method `aggiorna` to `update`), so some differ from the proposals first written here (`say_all`, `rotor_next`,
`switch_voice`, `rate_up`, `quit`...).

| 0.1.x | Now | 0.1.x | Now |
|---|---|---|---|
| `aggiorna` | `update` | `leggi_selezione` | `read_selection` |
| `aiuto` | `help` | `leggi_stato` | `read_status_bar` |
| `annulla` | `cancel` | `leggi_titolo` | `read_title` |
| `cambia_eco_caratteri` | `change_character_echo` | `menu` | `menu` |
| `cambia_eco_parole` | `change_word_echo` | `modalita_touchpad` | `touchpad_mode` |
| `cambia_modalita` | `change_mode` | `oggetto_attiva` | `object_activate` |
| `cambia_voce` | `change_voice` | `oggetto_contenitore` | `object_parent` |
| `cerca` | `find` | `oggetto_contenuto` | `object_first_child` |
| `cerca_precedente` | `find_previous` | `oggetto_corrente` | `object_current` |
| `cerca_successivo` | `find_next` | `oggetto_precedente` | `object_previous` |
| `chiedi` | `ask` | `oggetto_successivo` | `object_next` |
| `chiudi` | `close` | `parla_assistente` | `talk_to_assistant` |
| `descrivi_immagine` | `describe_image` | `piu_forte` | `louder` |
| `descrivi_schermata` | `describe_screen` | `piu_lento` | `slower` |
| `dove_sono` | `where_am_i` | `piu_piano` | `quieter` |
| `etichetta` | `label` | `piu_veloce` | `faster` |
| `etichetta_vista` | `vision_label` | `revisione` | `review` |
| `leggi_da_qui` | `read_from_here` | `riassumi` | `summarize` |
| `leggi_finestra` | `read_window` | `ripeti_risposta` | `repeat_answer` |
| `leggi_focus` | `read_focus` | `rotore_destra` | `rotor_right` |
| `leggi_ocr` | `read_ocr` | `rotore_giu` | `rotor_down` |
| `leggi_ora` | `read_time` | `rotore_sinistra` | `rotor_left` |
| `leggi_riga` | `read_line` | `rotore_su` | `rotor_up` |

## 10. Assistant memory (`<install>\memoria\<app>.json`)

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 10.1 | Folder `memoria\` (one file per app, unknown app → `sconosciuta.json`) | `grillo/memory.py:28,98,133-140` | assistant of every version (also after rollback); kept by both installers | Unchanged (decision 6) | | A cache of hints, never shown to users. |
| 10.2 | JSON keys `app`, `schermate` {`nome`, `titolo`, `visite`, `elementi`, `creata`, `visto`}, `transizioni` [{`da`, `a`, `azione`, `esiti`, `volte`, `creata`, `effetto`, `visto`}], `note` [{`testo`, `schermata`, `quando`}], `prossima` | `grillo/memory.py:94,150-215` | same | Unchanged (decision 6) | | Shared with a rolled-back version; Task 8 maps English code names to these strings in one place. |
| 10.3 | Feature strings `titolo:<title>`, `<kind>:<name>` with Italian control kinds (`pulsante`, `scheda`, `voce di menu`, `campo di testo`, `casella`, `menu a tendina`, `opzione`, `scritta`) from `grillo/screen.py`; outcomes `ok`, `failed`, `no effect` | `grillo/memory.py:39-69`; `grillo/llm.py:300-305` | same | Unchanged | | The stored kind strings stay Italian forever. If Task 8 renames the kinds in `screen.py`, it maps them to these Italian strings in one place, where features are built (`memory.features`), so saved screens keep matching and a rolled-back version can still read them. |
| 10.4 | Action signatures in `azione`, made of LLM tool names and their arguments (`apri_programma {...}`, `clicca`, …) | `grillo/llm.py:307-314`; `grillo/tools.py` | stored hints only | Rename | per Task 8 | Old signatures just stop matching new ones; they are hints, nothing breaks. |

## 11. Windows named objects and registry

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 11.1 | Mutex `Local\Grillo` | `grillo/config.py:12`; `avvio.py:24` | supervisor, console/overlay Grillo, agent; 0.1.x `avvio.py` checks it before swapping folders | Unchanged | | The old launcher must see a running new Grillo, or it would swap folders under it. |
| 11.2 | Mutex `Local\GrilloLettore` | `grillo/lettore.py:2145` | the reader (installed, `--reader`, benches) | Unchanged | | Two readers of different versions (installed + a development copy) must still exclude each other: two keyboard hooks. |
| 11.3 | Mutex `Local\GrilloAgente` | `grillo/agente.py:102` | the board agent | Unchanged | | Same reason across versions. |
| 11.4 | Event `Local\GrilloApriImpostazioni` | `grillo/supervisore.py:34,272,335` | `--impostazioni` process → running supervisor, from the same `grillo\` | Rename | `Local\GrilloOpenSettings` | Both ends always come from the same folder (the swap happens with Grillo stopped). |
| 11.5 | Named pipe `\\.\pipe\Grillo-<session>-<user>-<pid>-<random>` | `grillo/canale.py:108` | supervisor and children | Rename (keep the `Grillo-` prefix) | | Address passed in the environment, same version. On macOS it is a Unix socket `<folder 0700>/grillo-<pid>-<random>.sock` in a private folder from `mkdtemp`: same rule (free name, same version in every process). |
| 11.6 | Window class `GrilloGuardiaTastiera<id>` (message-only window) | `grillo/guardia_tasti.py:69,154` | this process only | Rename | `GrilloKeyboardGuard<id>` | Nobody looks it up. |
| 11.7 | Window and console title `Grillo`, Qt application name `Grillo` | `grillo/screen.py:158`; `grillo/overlay.py:49,1018` | Grillo recognizes its own windows by title | Unchanged | | Product name. |
| 11.8 | COM ProgID `FreedomSci.JawsApi`, its methods `SayString`, `StopSpeech`, `RunFunction`, `RunScript`, `Enable`, `Disable` | `grillo/ricevitori.py:342,357` | applications that talk to JAWS | Unchanged | | Not ours. |
| 11.9 | CLSID `{284CC687-5472-4502-9835-D9F3BB167048}` under `HKCU\Software\Classes` | `grillo/ricevitori.py:345` | Grillo of every version; removed by every uninstaller and at each start | Unchanged | | Old uninstallers remove it by this id. |
| 11.10 | Registry default value `Grillo: messaggi destinati a JAWS` (now `Grillo: messages meant for JAWS`); value `PythonCOM` = `grillo.ricevitori.crea_oggetto_jaws` | `grillo/ricevitori.py:464-468` | rewritten at each reader start, read by pywin32 in the same process | Rename | English display text; the module path follows Task 8 automatically (`__name__`) | Written and read by the same running version. |

## 12. Protocols with external programs and devices

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 12.1 | `grillo_nvdactl.exe` output lines: `pronto`, `testo<TAB>…`, `ssml<TAB>…`, `braille<TAB>…`, `errore <n>` | `nativo/nvdactl/nvdactl.c:66-115`; `grillo/ricevitori.py:277,303-308` | the compiled program in `nativo\`, which only a full install replaces | Unchanged | | New Python code meets an old binary after every update. If the C program is ever changed to English words, Python must accept both. |
| 12.2 | NVDA RPC endpoint `NvdaCtlr.<session>.<desktop>`, interface `nvdaController` | `nativo/nvdactl/nvdactl.c:93`; `nvdaController.idl` | applications using `nvdaControllerClient.dll` | Unchanged | | NVDA's names. |
| 12.3 | Process names `nvda.exe`, `jfw.exe`, `narrator.exe` | `grillo/lettore.py:2135`; `installatore/voce.iss:35` | Windows | Unchanged | | Not ours. |
| 12.4 | Board serial protocol: `hello` with `"fw":"grillo"`, `state` (`idle`, `listening`, `thinking`, `speaking`, `confirm`, `error`), `text` (`role` `user`/`grillo`), `level`, `ping` (with `lang`, `en` or `it`, from firmware 0.4; older ones ignore it), `talk`, `confirm`, `cancel`, `calibrate`, icon names `mic`, `speaker`, `check`, `dots`, `gear`, `question`, `alert`, `cross` | `grillo/device.py:9-39`; `firmware/src/main.cpp:187,614-692` | firmware already flashed on boards | Unchanged | | Already English; boards are not updated with Grillo. |
| 12.5 | BrlAPI: pipe `\\.\pipe\BrlAPI0`, TCP 4101, `brlapi.key` | `grillo/braille_brlapi.py:17,36,234-240` | BRLTTY | Unchanged | | Not ours. |
| 12.6 | Connection name shown by b.note/b.book: `Grillo/NN` | `grillo/braille_produttori/eurobraille.py:441-444` | Eurobraille devices | Unchanged | | Product name. |
| 12.7 | TypeSafe request: question id `scelta` | `grillo/decider.py:100-103` | sent and read back by the same call | Rename | `choice` | Grillo picks the id; the server echoes it. |
| 12.8 | LLM tool names and parameter names (`apri_programma`, `clicca`, `crea_piano`, `passo_fatto`, `numero`, `testo`, …) | `grillo/tools.py`, `grillo/llm.py` | sent to the model service in each request | Rename | per Task 8 | Not persisted (except as hints, 10.4). Update the prompts and `tools/banco_llm` cases together. |

## 13. Channel between Grillo processes

Old and new names **cannot coexist**: the supervisor starts every child from its own `grillo\` folder, and
`avvio.py` swaps folders only when the `Local\Grillo` mutex is gone. The handshake carries `v` (`VERSIONE =
1`, `grillo/canale.py:36`); bumping it on rename is optional.

| # | Current name | Defined at | Read / written by | Decision | New name | Reason |
|---|---|---|---|---|---|---|
| 13.1 | Envelope keys `t`, `a`, `da`, `id`, `chi`, `pid`, `v`, `assente`; process names `nucleo`, `assistente`, `interfaccia`, `supervisore`, `tutti` | `grillo/canale.py:10-12,38,144-222` | the processes of one Grillo | Rename | e.g. `type`, `to`, `from`, `id`, `who`, `pid`, `v`, `absent`; `core`, `assistant`, `interface`, `supervisor`, `all` | Same version only. |
| 13.2 | Message types: `ciao`, `risposta`, `collegato`, `scollegato`, `esci`, `pronto`, `vivo`, `occupato`, `riavvia`, `ferma`, `aggiorna`, `torna_indietro`, `stato?`, `pid`, `impostazioni_cambiate`, `parla`, `parla_audio`, `suono`, `taci_assistente`, `braille_assistente`, `comando`, `conferma`, `conferma_chiusa`, `contesto?`, `parla_col_focus`, `chiudi`, `parla_assistente`, `capire`, `detto`, `ripeti`, `nuova`, `apri`, `avviso`, `livello`, `rotore`, `rotore_via`, `scansati`, `solo`, `stato`, `testo`, `touchpad`; already English: `talk`, `cancel`, `confirm`, `typed`, `thinking` | `grillo/supervisore.py`, `grillo/nucleo.py`, `grillo/assistente.py`, `grillo/interfaccia/__init__.py`, `grillo/lettore.py`, `grillo/__main__.py` | same | Rename | per Task 8 | Same version only. Rename each type in sender and receiver in one commit; tests cover most pairs. |
| 13.3 | macOS: the message `consegnato` (core → supervisor, `v` true when the Mac was handed to VoiceOver with Grillo+F5, false when it came back), the key `guardiano` of `pronto` (the PID of the core's guardian, 0 for none) and the key `riavvio` of `esci` (supervisor → core, true when the core is closed to start again: it does not turn VoiceOver on nor say that Grillo closed) | `grillo/reader.py` `_voiceover_switched`; `grillo/core.py` `ready_flag`; read `grillo/supervisor.py` `_message`; `riavvio`: `grillo/supervisor.py` `_stop`, read `grillo/core.py` `_message` | the processes of one Grillo | Unchanged | | New. Same version only, like the other messages; a supervisor that does not know them ignores them. |
| 13.4 | The hands-free conversation: `ascolta_voce` (assistant → core, `on` true or false: while true the core says when its voice plays) and `voce_nucleo` (core → assistant, `on`: sent by a thread of the core, checked every 50 ms, at the start and at every change) | `grillo/assistant.py` `listen_to_core_voice`, `core_voice_message`; `grillo/core.py` `watch_voice` | the processes of one Grillo | Unchanged | | New. Same version only, like the other messages. Without the core (`--console`, the assistant alone) nothing is sent: the microphone is muted while the assistant itself speaks. |
| 13.5 | «Report a problem»: `segnala` (core → supervisor: `modo` `tasto`, `foto` or `registra`, `doppio`, `hwnd`, `elemento`, the element with its texts already masked; interface → supervisor: only `modo`, `foto` or `registra`; supervisor → core: also `richiesta`, a number that the core sends back with the window, and an answer with another number is thrown away); the process `python -m grillo.report_run`: a line of JSON on stdin (`mode` `photo` or `record`, `hwnd`, `element`, `processes`), the line `stop` or stdin closed to end it, a line of JSON on stdout (`ok`, `where`, `name`, `clipboard`, `texts`, or `error`) | `grillo/reader.py` `_report`; `grillo/ui/__init__.py` `open_`; `grillo/supervisor.py` `_report`, `_start_report`; `grillo/reporting.py`; `grillo/report_run.py` | the processes of one Grillo | Unchanged | | New. Same version only, like the other messages. Since the version after 0.2.22 also on the Mac, where `hwnd` is the process of the app in front: the numbers of the windows there mean something only in the process that gave them. |
| 13.6 | The lines `Texts are written in the logs` and `No texts in the logs, only their length`, in every log (also `braille.log` and `errors-*.log`) at the start of a process, right after the line `Settings: ` of `grillo.settings`, at the top of a log that starts again (the main log of the process then writes it, with the same time, in `braille.log` and `errors-*.log` too) and when `security.log_texts` changes | `grillo/private_log.py` `tell`, `LogFile` | `grillo/report.py` takes only the lines after them, up to the next `Settings: ` | Unchanged | | New. A log without them (0.2.21 and before) says nothing of its texts: its lines stay out of the report. |
| 13.7 | `segnalazioni\da-dire.txt`, beside the reports in Grillo's folder (on Windows `%LOCALAPPDATA%\Grillo\segnalazioni`, on the Mac `segnalazioni` in the data folder): the name of a report saved there while Grillo closed, UTF-8 | `grillo/reporting.py` `TO_SAY` | the supervisor that closes writes it, the next one reads it, removes it and says it | Unchanged | | New. A version that does not know it leaves it there; one whose report is gone says nothing. |
| 13.8 | macOS: `salutato` (core → supervisor): the greeting has been said to its end, or a key silenced it. In the app the supervisor opens the first-run guide then (`apri`) | `grillo/core.py` `greeted`; read `grillo/supervisor.py` `_message` | the processes of one Grillo | Unchanged | | New. Same version only, like the other messages. |

## 14. All-users install and the reader launcher (uiAccess)

New names, fixed **forever from the day they are released**. Where they live: in `Program Files`, in the machine registry,
in the Task Scheduler and in `%PROGRAMDATA%`. A code-only update replaces only `grillo\`, so a new `grillo\` meets what the
installer left (a launcher signed on that PC, a system task, folders), and a rolled-back `grillo\` meets what a newer
one left. Decision: **Unchanged** for every row. Each name was checked in the code (the places are in the third column).
Design: [reports/2026-12-12-uiaccess-design.md](../reports/2026-12-12-uiaccess-design.md).

| # | Name | Defined at | Read / written by | Reason |
|---|---|---|---|---|
| 14.1 | Certificate subject `CN=Grillo (firma locale di questo PC)` (Italian, in every language) | `installatore/firma_locale.ps1` `$Soggetto` | the installer and the uninstaller find and remove every root with this subject, and its copies in `LocalMachine\CA`, also those of an older install | The uninstaller of an old install removes roots by this subject. Changing it would leave roots on the PC. |
| 14.2 | Registry key `HKLM\Software\Grillo` (64-bit view), value `CertificatoLocale` (the fingerprint of the current root) | `installatore/firma_locale.ps1` `$Valore`; `installatore/grillo.iss` (uninstall) | installer, uninstaller | The next install reads it to remove the previous root. The uninstaller deletes the whole key. |
| 14.3 | Scheduled task `\Grillo\Aggiorna` (folder `\Grillo`, name `Aggiorna`), as SYSTEM, no schedule | `installatore/aggiorna_attivita.xml`; `installatore/sistema.ps1` `$Attivita`; `grillo/system_task.py` `TASK` | the installer registers and removes it; every Grillo of the install starts it | A Grillo of any version starts it by this name; an old uninstaller removes it by this name. |
| 14.4 | Command of the task: `python\python.exe -I -m grillo.installa_passi --apply-pending --folder "<install>"` | `installatore/aggiorna_attivita.xml`; `grillo/installa_passi.py` | the task | The task XML is written once, at install, and stays through code-only updates: the new `grillo\` must keep accepting `--apply-pending` and `--folder` and the module `grillo.installa_passi`. |
| 14.5 | `--go-back` (`--folder`): elevated, one step back to `grillo.vecchia` | `grillo/installa_passi.py`; `grillo/system_task.py` `rollback_elevated`; shortcut in `installatore/grillo.iss` | the shortcut «Grillo - previous version» (Start menu, «Run as administrator»), the menu of Grillo | The shortcut is written by the installer and stays. |
| 14.6 | `--copy-voices OLD` (with `--folder`): copies the catalog's Piper voices of the per-user install to the new one | `grillo/installa_passi.py` `copy_voices`; `installatore/grillo.iss` | the all-users installer, against the `grillo\` it has just copied | Name only inside the installer's own package, but a new installer may run it against an older `grillo\`: keep accepting it. |
| 14.7 | `%PROGRAMDATA%\Grillo\stato` (owner SYSTEM or Administrators; users cannot enter), with `esiti\<SID>.<id>.json` (outcomes, readable only by that SID), `lavoro` (the task's copy of a request), `attivita.log`, `scartate.json` (discarded versions) and the other files of the state of the update. **The users can read only two things here:** `scartate.json` and their own outcome file `esiti\<their SID>.<id>.json` (the DACLs give them nothing else) | `grillo/apply_pending.py` (`OUTCOMES = "esiti"`, `WORK = "lavoro"`); `grillo/install_mode.py` `state_dir`; `installatore/sistema.ps1` | the task writes; the users' Grillo read their outcome and `scartate.json`; `avvio.py` reads the state | Rollback and the new `avvio.py` read these; the DACLs are made by the installer and enforced by the task at each run. `%PROGRAMDATA%\Grillo` also holds the machine policies, `policies.json` and `criteri.json` (section 8); the installer remakes the folder and keeps both files. |
| 14.8 | `%LOCALAPPDATA%\Grillo\arrivo\richiesta.json` (with an `id`) and the request's files under fixed names, **in each user's profile** | `grillo/install_mode.py` `inbox_dir`; `grillo/system_task.py` `REQUEST`; read by the task as that user | the user's Grillo writes and cleans; the task reads, never writes | The design first had a common `%PROGRAMDATA%\Grillo\arrivo`: dropped after review (see «Modificato in costruzione» in the design). Keys of the request file (`azione`, `id`, `versione` or `nome`) keep their Italian names, like the manifest keys of section 3. Mutex `Local\GrilloRichiesta`: one request per user session at a time. |
| 14.9 | Request actions `applica`, `torna_indietro` (always refused by the task), `voce`, `impostazioni_protette` (section 15); the eight outcomes of the task: `applicato`, `voce_installata`, `impostazioni_copiate` (section 15), `occupato`, `non_applicato`, `rifiutato`, `errore`, `tempo_scaduto` (checked in `apply_pending.py`; the client also invents `errore` and `tempo_scaduto` when the task does not answer). **Internal contract, not on disk:** the result of `system_task.rollback_elevated` (`ok`, `niente`, `occupato`, `annullato`, `errore`) and the exit codes of `--go-back`: 0 done, 1 no previous version, 2 not the all-users install of this Grillo, 3 not elevated, 4 Grillo open for another user, 5 the ProgramData folders are not safe | `grillo/apply_pending.py`, `grillo/system_task.py` | the task and the users' Grillo | Same reason: an old task XML calls a new `grillo\`, and the other way round. Italian words, like the manifest keys. |
| 14.10 | `python\grillo_lettore.exe` in the install (`nativo\grillo_lettore.exe` in the repo): the signed launcher with `uiAccess="true"`; its twin `nativo\grillo_lettore_prova.exe` (`uiAccess="false"`, unsigned) is for tests and **never goes in the package** | `tools/create_package.py`; `tools/package_check.py` `package_problem` (called by `tools/create_package.py` and `tools/publish_release.py`); `grillo/core_launch.py` `launcher_path` | the supervisor starts it with `ShellExecuteEx`; the installer signs it | A program: only a full install replaces it (`NEEDS_BASE` has `nativo/`). It starts `grillo --core`; its only argument may be the uuid of a start file (14.15), any other is ignored. Exit codes of its own: 120, 121, 122, 123. |
| 14.11 | `all-users.json` in the install folder (the marker of the all-users install) | `grillo/install_mode.py` `MARKER`; `installatore/grillo.iss` | `avvio.py` (stdlib only, reads it by itself), the supervisor, the task | `avvio.py` is replaced only by a full install and decides by it whether to write in the folder. |
| 14.12 | Exit code `EXIT_NO_CHANNEL = 3` of the core (no `GRILLO_CHANNEL` key from the supervisor) | `grillo/core_launch.py`; `grillo/reader.py` `main`; `grillo/supervisor.py` | the supervisor tells «the launcher started but the core did not become ready» from other exits | One side is the core, the other the supervisor, from the same `grillo\`: renaming only needs both at once, but 3 is kept free of other meanings. |
| 14.13 | Message `pronto` with the key `ui_access` (true/false); `GRILLO_CHANNEL`, `GRILLO_RESTARTED` through the launcher (a closed list of `GRILLO_*` in the C program, the same as `START_VARIABLES` in `grillo/core_launch.py`; they reach the core in the start file, 14.15). `GRILLO_OUTCOME` (the `id` of the outcome) is **not** in that list: the updater sets it for the relaunch it starts itself, and `avvio.py` reads it once to say the result | `grillo/core.py`; `grillo/updater.py`; `avvio.py`; `nativo/lettore/grillo_lettore.c` | supervisor and core; `avvio.py` | The closed list is in the C program: a new variable needs a new launcher (a full install). |
| 14.14 | The sentence «I can't read apps started as administrator.» (once, until Grillo is closed, and only when the all-users launcher fell back) and the rejected-command sentence «In apps started as administrator, give this command from the keyboard.»; shortcut name `Grillo - previous version` / `Grillo - versione precedente` | `grillo/supervisor.py`, `grillo/reader.py`, `installatore/grillo.iss` `GoBackShortcut` | users | Text, not an interface. The shortcut name has a hyphen, never a colon (not allowed in a file name, and on NTFS it would make an alternate data stream). |
| 14.15 | The start file `%LOCALAPPDATA%\Grillo\avvio\<uuid4>.json` (the known folder from `SHGetKnownFolderPath`, which reads HKCU `User Shell Folders`, not the token: what holds is the owner check; a JSON object of strings, only the names of 14.13, at most 64 KiB) and the core's option `--start-file <uuid4>` | `grillo/core_launch.py` (`START_FOLDER`, `START_NAME`, `write_start_file`, `read_start_file`); `grillo/__main__.py`; `nativo/lettore/grillo_lettore.c` (`valid_uuid`, `STARTUP`) | the supervisor writes it, only when it is not elevated (`core_launch.elevated`: an elevated Grillo starts its core with `Popen`, no launcher and no start file, and says which way in its log), and passes only the uuid to the launcher; the launcher checks the uuid and gives it to the core; the core reads it by handle (no reparse point, final path under the known folder, so no junction below it; owner the token's user, the real guarantee; one link), deletes it and applies the list; the supervisor deletes the `<uuid4>.json` older than one minute | AppInfo does not pass the caller's environment to a uiAccess program (seen on Windows 10 22H2): the channel key travels in this file, never on the command line. The launcher, replaced only by a full install, builds `--start-file` into the core's command line: a new `grillo\` must keep accepting it, and keep reading this folder and format. |

---

## 15. The Windows permission prompt (secure desktop)

New names, fixed **forever from the day they are released**, like those of section 14: they live in the machine
registry, in `Program Files` and in `%PROGRAMDATA%`, and a code-only update or a rollback of `grillo\` meets what the
installer left. Design: [reports/2026-12-14-desktop-protetto-design.md](../reports/2026-12-14-desktop-protetto-design.md).
What each user sees is in [reader.md](reader.md#windows-prompts-user-account-control).

| # | Name | Defined at | Read / written by | Reason |
|---|---|---|---|---|
| 15.1 | Key `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo` (64-bit view; eight values: `ApplicationName`, `Description`, `Profile`, `SimpleProfile`, `ATExe`, `StartExe`, `StartParams`, `TerminateOnDesktopSwitch`) and the value `grillo` in `HKCU\Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp` (3 on, 2 off) | `installatore/grillo.iss`; `grillo/ease_of_access.py` | the all-users installer writes and removes the key; Windows reads it; the user's Grillo writes the value and presses Win+U; the uninstaller removes the value of the account that uninstalls | Windows looks for the assistive technology by this key name, and an older `grillo\` or a rollback meets the key of a newer install. Only a full install writes it. |
| 15.2 | `python\grillo_protetto.exe` in the install (`nativo\grillo_protetto.exe` in the repo), and its exit codes 130 (not SYSTEM), 131 (the input desktop is not `Winlogon`) and 132 (the code it checks before loading Python, that is `python312.dll`, `python\Lib`, `Lib\site-packages`, `python\DLLs`, `grillo`, `grillo\__main__.py`, and `python3.dll`, `vcruntime140*.dll`, `nativo` when there, or a folder above them up to `Program Files`, is not admin-only, that is owned by SYSTEM, Administrators or TrustedInstaller with no ACE, inherit-only ones on folders included except CREATOR OWNER, that lets anyone else change it; or it is not in `Program Files`; files below those folders are not checked one by one, an accepted risk: changing them needs an administrator), with 120 (`python312.dll` does not load) as in 14.10 | `nativo/protetto/`; `tools/create_package.py`; `tools/package_check.py` | Windows starts it from `StartExe` | A program: only a full install replaces it (`NEEDS_BASE` has `nativo/`). The key in 15.1 names it. Going back (`--go-back` or the automatic rollback) swaps only `grillo\`: the launcher stays, and if Windows starts it (only with a value 3 left behind: an older Grillo never tells Windows) the older code refuses the unknown option `--secure-desktop` (argparse, exit code 2). An older full installer run over the install empties `python\` and leaves the key, which then points to a missing file, harmlessly, until a full install of a version that has the launcher. |
| 15.3 | The option `--secure-desktop` of `python -m grillo` and its exit codes 140 (not SYSTEM), 141 (not the secure desktop), 142 (not the all-users install), 143 (the code or Python is not admin-only: the rule and the paths of 132, `secure_desktop.code_trusted`), 144 (turned off in the settings) | `grillo/__main__.py`; `grillo/secure_desktop.py` | the launcher passes it (`StartParams`) | The launcher and the key are replaced only by a full install and build this option in: a new `grillo\` must keep accepting it. The codes tell the cases apart in tests. |
| 15.4 | `%PROGRAMDATA%\Grillo\stato\protetto` with `<SID>.json` (one JSON object with all and only the keys of `secure_settings.KEYS`, each checked; written only by the system task, read only by SYSTEM and the administrators) and `reader.log` (300 kB at most, never the text read or the keys pressed) | `grillo/secure_settings.py` (`FOLDER`, `KEYS`); `grillo/secure_desktop.py` (`LOG_NAME`); `installatore/sistema.ps1` | the task writes `<SID>.json`; the secure copy reads the file of its session's user (the session's user name, looked up: no user token) and writes the log | The installer and the task make the folder and its DACLs; an older and a newer `grillo\` read the same files. A key added to `KEYS` later must have a default in the reader of an older file. |
| 15.5 | Request action `impostazioni_protette`, request file `protetto.json` (in the user's `arrivo` folder, 14.8) and outcome `impostazioni_copiate` | `grillo/system_task.py`; `grillo/apply_pending.py`; `grillo/secure_settings.py` | the user's Grillo writes the request and reads the outcome; the task reads the request as data and answers | Same reason as 14.9: an old task XML calls a new `grillo\`, and the other way round. Italian words, like the other actions. |
| 15.6 | The setting `reader.secure_desktop` (7.A) | `grillo/settings.py`; `grillo/secure_settings.py` | the user in the settings window; the supervisor and the secure copy | A setting key lives in the user's file for good. |
| 15.7 | Mutex `Local\GrilloProtetto` (owned by SYSTEM, open only to SYSTEM) | `grillo/secure_desktop.py` `MUTEX_NAME` | the secure copy | One copy of the reader at a time on the protected desktop; a program of the user that creates it first cannot silence the prompt. |
| 15.8 | The sentence «Not available on Windows prompts.» / «Non disponibile sulle richieste di Windows.» | `grillo/command_gate.py` `SECURE_REFUSAL` | the secure copy | Text, not an interface. |

---

## 16. The light installer

The package has no models since the light installer: the voices and the assistant's models are downloaded by Grillo
when the person asks (what the person sees is in [installer.md](installer.md#voices-and-models-on-request)). These
names cross from the installer (replaced only by a full install) to `grillo\` (replaced by every update), or stay on
disk between versions. Decision: **Unchanged** for every row. The installer and its defaults are of Windows; the downloads (16.5 and 16.6) are also of the Mac. Design:
[reports/2026-12-15-installatore-leggero-design.md](../reports/2026-12-15-installatore-leggero-design.md).

| # | Name | Defined at | Read / written by | Reason |
|---|---|---|---|---|
| 16.1 | `[Tasks]` names `assistente`, `assistente\piper`, `assistente\kokoro` (only at a first install, `Check: FirstInstall and ForWhoInstalls`; off by default; a voice turns the assistant on, the assistant can be checked alone) | `installatore/grillo.iss` `[Tasks]` | Inno; the IT's silent installs, per user only: `/MERGETASKS="assistente,assistente\kokoro"`; `WizardIsTaskSelected` in `CurStepChanged` and `GetCustomSetupExitCode` | Scripts of the IT name them. `avvio` and `desktop` (4.3) do not change. For all the users there are no boxes: the IT uses the machine policies, and each account confirms the download (16.6). |
| 16.2 | Exit code of the elevated all-users installer: 100 plus 1 (`avvio`), 2 (`desktop`), 4 (`assistente`), 8 (`assistente\piper`), 16 (`assistente\kokoro`), so 100 to 131; Inno asks for it only when the install ended well | `installatore/grillo.iss` `GetCustomSetupExitCode`; the check `(Code >= 100) and (Code <= 131)` in `InitializeSetup` | the copy that is not elevated waits for the elevated one, makes the shortcuts and writes 16.4 as the user | Both copies are the same file, so the two sides change together; the bits stay as they are, so a log of any version reads the same way. 132 and above are free. |
| 16.3 | Installer parameter `/FIRST=yes` | `installatore/grillo.iss` `RelaunchParams`, `DetectFirstInstall` | the copy that is not elevated adds it, at a first install, when it starts the all-users copy; that copy believes it only with `/RELAUNCHED=yes` and when no all-users install is there; a `/FIRST` given by the person is not passed on | The elevated copy reads nothing in the profile: this is how it learns that the boxes and the voice question apply. |
| 16.4 | `%LOCALAPPDATA%\Grillo\scelte-installazione.json` in the profile of whoever installs (also with `/DIR=`): UTF-8, with or without BOM, at most 4096 bytes, one object `{"versione": 1, "assistente": bool, "piper": bool, "kokoro": bool, "motore": "" \| "onecore" \| "sapi5" \| "sapi5_other", "voce": "<name>"}`; `motore` "" is the default voice; a `voce` with a path or control characters is refused and the default voice of `motore` applies | `installatore/scelta_voce.iss` `WriteChoices`; `grillo/first_run.py` (`CHOICES`, `_read`, `apply_choices`) | written only by the copy that is not elevated, after a first install that ended well (silent: only if a box was asked); read by the supervisor at its start (`first_run.prepare`), deleted before its values are used, never applied over a locked policy | The installer and `grillo\` can be of different versions. Another `versione`, a missing or wrong key, or a bigger file: thrown away. A new key needs a new `versione`. The values become `general.start_assistant`, `assistant.voice_engine`, `assistant.voice_piper`, `reader.engine` and its voice (table in [installer.md](installer.md#voices-and-models-on-request)). |
| 16.5 | The remembered request of the downloads, `modelli\richiesta.json` in the user's data folder (`install_mode.data_dir()`: the install folder per user, `%LOCALAPPDATA%\Grillo` for all the users): at most 4096 bytes, `{"versione": 1, "elementi": [...]}`, items `whisper`, `decisore`, `classificatore`, `kokoro` and `piper:<catalog voice>`; written through `richiesta.json.parte`, deleted when complete. The downloaded files wait as `<file>.parte` next to their place | `grillo/model_fetch.py` (`REQUEST`, `requested`, `_save`); `grillo/model_download.py` | the supervisor writes and reads it; the assistant reads it (`requested`) to say that it is getting ready | Kept across starts and updates. On the Mac `mancanti-detti.json`, beside it and written the same way, holds what was already said to be missing (`TOLD`); without it, it is said once more. An unknown item, another `versione` or a broken file count as no request. Not to be confused with the inbox of the system task, `%LOCALAPPDATA%\Grillo\arrivo\richiesta.json` (14.8): its action `voce` with `nome` a catalog Piper voice is still used, and `nome` `kokoro`, asked only by versions up to 0.2.7, is still accepted and checked against the installed `modelli.sha256`. |
| 16.6 | Channel message `scarica_modelli` (interface → supervisor, no other key) | `grillo/ui/__init__.py` `_missing_models`; `grillo/supervisor.py` | the menu item «Download the missing models…» (Windows, and the Mac since the version after 0.2.22), after the person confirmed the megabytes | Same version only, like 13.2. It is the only request besides the installer's boxes, the guided setup and a change made in the settings window: a value set by a machine policy is not one. |
| 16.7 | The setting `general.old_defaults_kept` (`si_no`, false, advanced) | `grillo/settings.py`; `grillo/first_run.py` `keep_old_defaults` | the supervisor, once per account, before the other processes start | The mark that the defaults of before were kept for what is on the disk (Piper voice of the language → `reader.engine` `piper`, Kokoro → `assistant.voice_engine` `kokoro`, Whisper → `general.start_assistant` on), only where the value is still the schema's default. On the Mac, from 0.2.23, only `general.start_assistant` on, for whoever has `general.first_start_done` in the user's file or `logs/assistant.log` in the data folder (`keep_mac_assistant`), and not after a damaged settings file (`settings.json.damaged-*`), unless the guided setup was finished again. On the Mac whoever finds the damaged file starts the new one with this mark. On the Mac «Restore the defaults» leaves the mark. A setting key lives in the user's file for good. |
| 16.8 | The defaults on Windows: `reader.engine` `onecore` (was `piper`), `assistant.voice_engine` `reader` (was `kokoro`), `general.start_assistant` false (was true); on the Mac the voices stay, and `general.start_assistant` is false from 0.2.23 (was true). `secure_settings.DEFAULTS` `reader.engine` `onecore`, and the copy on the UAC prompt speaks with `sapi5` for `onecore` (OneCore as SYSTEM was never measured), also when it has no readable copy of the settings | `grillo/settings.py` `_schema(platform)`; `grillo/secure_settings.py` `DEFAULTS`, `validate` | every process; the policies (`defaults`) can set other values | A value left to the default follows the version that runs: a `grillo\` rolled back to an earlier version reads the same keys with its own defaults. 16.7 writes the old values for whoever has the files. The package's `.env` names no voice engine (`tools/create_package.py` `engine_variables`). |
| 16.9 | `modelli.sha256` in the install folder (outside `grillo\`) and the checks of `grillo/model_files.py` and `grillo/model_urls.py` against it | `tools/create_package.py`; `tests/test_model_files.py`; `grillo/apply_pending.py` | every download is checked with the size and SHA-256 of the code, equal to this file; the system task checks Kokoro with the installed file | It changes only with `BASE` (it is outside `grillo\`): the light installer leaves it as it was, and `BASE` stays 4. |

## 17. Grillo installed as a Mac app

On the Mac Grillo can be installed as an app: `Grillo.app` (a small signed launcher) starts the Python that lives in
the app's root, `~/Library/Application Support/Grillo`, with `-m avvio`, and waits for it. The launcher, `avvio.py`
and the mark are replaced only by the whole Mac package; `grillo/` by every update of the code. So these names cross
versions like the ones above. Decision: **Unchanged** for every row. Nothing here applies to Windows or to Grillo run
from the source code.

| # | Name | Defined at | Read / written by | Reason |
|---|---|---|---|---|
| 17.1 | The mark `mac-app.json` in the app's root: UTF-8, one object `{"base_mac": int, "arch": "arm64" \| "x86_64", "app_mac": int}`. It counts only on macOS, and only if it holds a JSON object; a missing or broken file means "not an app" | `grillo/mac/app_install.py` (`MARKER`, `info`, `is_app`); `avvio.py` (`MAC_APP_MARK`, `mac_app`, read by hand); `grillo/aggiorna.py` `check` | written by the Mac package; read by `avvio.py` (never updated by a code-only update), by every later `grillo/`, and by the install command | Whoever reads it may be older or newer than whoever wrote it. `base_mac` is the `MAC_BASE` of the package's libraries (missing or not a number: 1), `app_mac` the `APP_MAC` of `Grillo.app`. New keys may be added; these three keep name and meaning. |
| 17.2 | Exit code **75** of `python -m avvio`: "start me again". Every other code is the end | `grillo/mac/app_install.py` `RESTART`; `avvio.py` `RESTART`, `_relaunch`; `grillo/supervisor.py` `relaunch` and `run` (through `grillo/__main__.py` `_end`) | written by `avvio.py` and by the supervisor of every later version; read by the launcher inside `Grillo.app`, replaced only by a new app | On a Mac app nothing starts a detached process: Grillo closes, the process exits with 75 and the launcher starts `-m avvio` again, so the new Grillo stays a child of the app and keeps its permissions. A different number would end an installed app instead of restarting it. When a version that does not work could not be taken away by a restart already (`in_prova.json` still marked `fallita`), Grillo closes with 1 and not with 75: nothing else would stop the round of restarts. `tests/test_avvio_mac.py` runs the real `avvio.py` as a process and checks the code. |
| 17.3 | `aggiornamenti/avviso-riavvio.txt` in the app's root: UTF-8, one sentence already in the person's language | `avvio.py` `NOTICE_FILE`, `_relaunch` (writes), `_notice_from_file` (reads and deletes, at the start of `main`) | written and read by `avvio.py`, each time by the installed copy; the folder is the updater's (2.3) | The launcher's restart does not keep the environment, so `GRILLO_NOTICE` (6.1) cannot carry the sentence of a version that went back. The file is read once and deleted, also when it cannot be read; what the new start itself has to say wins over it. Only a Mac app reads or writes it. |
| 17.4 | Manifest key `base_mac` (int) in `grillo-<v>.json`, next to the keys of 3.4 | `tools/publish_release.py` `build` (from `MAC_BASE` in `grillo/version.py`); `grillo/aggiorna.py` `check` | read only by a Mac installed as an app, which does **not** look at `base` (it is of the Windows libraries) nor at `pacchetti_minimi`: a `base_mac` higher than the one of 17.1 means the whole Mac package is needed, otherwise the code is taken. A manifest without the key (up to 0.2.19) counts 1 | Windows and Grillo from the source ignore it, and so does every version already installed, which reads only the keys it knows (`tests/test_aggiorna_mac.py` runs the `aggiorna.py` of 0.2.3 and of 0.2.17 on a manifest that has it). The release tool refuses to publish when `requirements-mac.lock` changed since the last tag and `MAC_BASE` did not, and, once the tag has the Mac app, when `mac/`, `avvio.py` or `APP_MAC` changed without it (`needs_mac_base`). |
| 17.5 | The Mac package in a release: `Grillo-mac-<arch>-<v>.tar.gz` with `install-grillo.sh` at its top, and its manifest `grillo-<v>-mac-<arch>.json` with `.json.sig` (Ed25519, the keys of `KEYS`), keys `versione`, `arch` (`arm64` or `x86_64`), `base_mac`, `pacchetto` (the archive's name), `dimensione`, `sha256`; a trial adds `"trial": true`. Beside the archive `Grillo-mac-<arch>-<v>.tar.gz.sig` (RSA-SHA256, the key of the certificate of 17.9), and in every release `install-grillo.sh` by that name | `tools/sign_mac_package.py`; `grillo/aggiorna.py` `_mac_package`, `extract_mac_package`; `install-grillo.sh` `download` | written at the release; read by every installed Mac app, also old ones, and by every copy of the install script | Installed copies look only for these names. A manifest whose `trial` is anything but `false` or missing is never installed. New keys may be added. |
| 17.6 | `install-grillo.sh --from <folder> --open`, run with `/bin/bash`, stdin from `/dev/null`; exit codes 0 done, 1 error, 2 signature not valid, 3 Grillo does not close; anything but 0 is "failed". It holds the lock (`flock`) of `install.lock` in the app's root while it runs | `install-grillo.sh`; `grillo/supervisor.py` `_open_mac_installer`; `grillo/updater.py` `_watch_install`; `grillo/mac/app_install.py` `installing` | the **installed** `grillo/` runs the script of the **new** package | Options, exit codes and lock name cross from one version to the next in both directions. With `--open` a failure after Grillo was closed opens it again, unless the old files could not be put back; what the script cannot do (open Grillo, close it) it says with `say`, because nobody reads its output. |
| 17.7 | In the app's root: `logs/install.log` (what the script says, appended; not the Windows file of 1.13), `aggiornamenti/mac-install.json` (`{"versione": "<v>"}`, an install started and not yet known to be done) and `aggiornamenti/mac-package/` (the downloaded archive, and `extracted/` while the script runs) | `grillo/supervisor.py`; `grillo/updater.py` `_after_mac_install` | the marker is written by the old version and read by the next start, of the old or the new one | A package whose script does not put the new version there must leave the marker: it is how a failed install is said. |
| 17.8 | The identifiers `it.digitarti.grillo` (`Grillo.app`) and `it.digitarti.grillo.python` (the package's `python/bin/python3.12`), and the app's name `Grillo.app` in `/Applications` or `~/Applications` | `mac/Info.plist.in`; `tools/create_mac_app.py` `IDENTIFIER`; `tools/create_mac_package.py` `PYTHON_IDENTIFIER`; `install-grillo.sh` `IDENTIFIER` | macOS (permissions, keychain); the install script, which knows its own app by the identifier | The permissions are tied to the first, the access to saved keys to the second. Changing either makes people give them again, and the script would no longer recognise the installed app. |
| 17.9 | The certificate that signs the app, the Python and the packages, SHA-1 **`C6A2AB39F28B31366380E4BC04A1AE5402703FC1`**, and its public key | `~/.grillo-firma/mac/` (outside the repository); `install-grillo.sh` `GRILLO_CERT`, `GRILLO_KEY` | macOS; every copy of the install script | **It must not change.** A new one makes everyone give the permissions again, and old copies of the script refuse the new packages ([releasing.md](releasing.md#the-mac-certificate)). |
| 17.10 | `install-grillo.sh` as a command: the release asset of that name, run with `bash`; options `--uninstall`, `--purge` (only with `--uninstall`), `--from <folder>`, `--open`; exit codes of 17.6 | `install-grillo.sh` `main` | people, who keep the command line of [macos.md](macos.md) | Written in guides and notes: the address `releases/latest/download/install-grillo.sh` and the options keep working. |
| 17.11 | What the launcher needs and keeps in the app's root: `python/bin/python3.12`, `avvio.py`, `app.lock` (`flock`, holding the launcher's PID, one Grillo only) and `logs/avvio.log` (Python's stderr; its stdout goes nowhere, because the assistant prints the conversation there. Over 1 MB the newest part goes to `avvio.log.1`, looked at every minute) | `mac/launcher.c`; `install-grillo.sh` `close_grillo` | the launcher of the **installed** app, replaced only by a new app; the scripts of every version | A package must keep these paths as long as older launchers are installed. The script closes Grillo by sending SIGTERM to the PID in `app.lock` or in `grillo.lock` of the settings folder. After opening the app it waits for a live PID in `app.lock`: without one it opens again, then says it could not open Grillo. The launcher starts Python with `-E -s`. |
| 17.12 | `APP_MAC` as `CFBundleVersion` of `Grillo.app`: an integer | `grillo/version.py`; `tools/create_mac_app.py`; `install-grillo.sh` `app_version` | compared by every install script with the installed app's | The app is replaced only if missing, not signed with our certificate, or with a lower number. The release tool refuses a changed `mac/launcher.c`, `mac/Info.plist.in`, `mac/Grillo.icns` or `mac/*.lproj` without a higher `APP_MAC` (`needs_mac_base`). |
| 17.13 | `GRILLO_LAUNCHER_FD`: the number of a pipe on which `avvio.py` writes one byte when, from then on, it says by itself why Grillo does not start | `mac/launcher.c` `open_pipe`; `avvio.py` `_in_charge` | set by the launcher of the installed app; read, and taken out of the environment, by the `avvio.py` of the package | A Python that ends with an error without that byte (a file of its library missing) could not speak: the launcher does. An `avvio.py` that did not write it would have every error said twice. |
| 17.14 | `~/Library/LaunchAgents/it.digitarti.grillo.login.plist`, label `it.digitarti.grillo.login`: opens the app at login (`/usr/bin/open -b it.digitarti.grillo`) | `grillo/mac/login.py` | written and removed for `general.start_with_windows`, and looked at when Grillo starts; removed by `install-grillo.sh --uninstall` | Another name would leave the old file behind, and Grillo would keep starting after it is turned off or uninstalled. |

---

## Needs the user's decision

Decided: the user accepted all eight recommendations below. The rows above follow them.

1. **How user files are migrated (7.1, 9.1, 9.7, 9.9, 9.11).** Recommended: write the new English file and
   **leave the old file untouched**. A rolled-back version then finds the user's settings as they were
   before the update. Cost: changes made in the new version are not seen by a rolled-back version, and
   changes made during a rollback are not carried forward when the new version comes back (the new file
   already exists). The alternative, renaming keys inside the same file, breaks the rollback outright: 0.1.x
   would find no settings it knows.
2. **Credential target names (7.7).** Recommended: keep the 13 existing `Grillo:<old key>` targets forever,
   with a fixed map from the new setting key to the stored target; new secrets added later get English
   targets. Copying to new targets leaves a second copy of each secret that survives when the user clears
   the key in the new version. Moving them loses the keys on rollback.
3. **Policies file (8.1-8.3).** Recommended: read `policies.json` if present, otherwise `criteri.json` (revised
   in Task 9: both are read and merged, `criteri.json` winning, see 8.1);
   accept Italian and English section and setting names in either, forever. Document that a fleet with
   0.1.x PCs must keep `criteri.json` with Italian names. The alternative is to keep `criteri.json` as the
   only name.
4. **Vocabulary of the hand-written braille files (9.4-9.6).** Recommended: English names become the main
   ones, Italian names are accepted forever, and `braille_keys.json` is read before `braille_tasti.json`.
   The alternative is to keep the Italian vocabulary as fixed ids, as the code already does for role and
   state ids today.
5. **Command ids in `tasti.json` and in `comando:` actions (9.2, 9.A).** Recommended: English ids that
   match the new method names, with the old→new map kept forever for reading. The alternative is to keep
   the Italian ids as stable on-disk ids, separate from the method names.
6. **Assistant memory (10.1-10.2).** Recommended: keep the folder name `memoria\` and its JSON keys. They
   are hints that no user sees, shared with a rolled-back version, and losing them only makes the
   assistant re-learn screens. Renaming would need a migration for little gain.
7. **User-visible names in the installer and package (1.19, 4.6, 4.7).** These were `Impostazioni di
   Grillo`, `Disinstalla Grillo`, `Installa Grillo.cmd`, `LEGGIMI.txt`, `CODICE_SORGENTE.txt` and the Inno
   task labels. Recommended: keep them Italian while the installer has only Italian pages. When the
   installer gets English, rename them and add `[InstallDelete]` entries for the old `.lnk` names.
   **Done in Task 11:** the installer has English (default) and Italian pages; the shortcut names and task
   labels follow its language, the package files have English names, and `[InstallDelete]` removes the
   shortcuts of both languages and the old package files.
8. **Workflow file `rilascio.yml` (3.9).** Recommended: keep the name for now. `CODE_SIGNING_POLICY.md`
   links to it, and a SignPath origin-verification rule may pin the workflow path. Rename it only together
   with the policy text, once the SignPath configuration is known.
