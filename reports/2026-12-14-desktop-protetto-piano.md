# Grillo legge la richiesta del Controllo account utente (desktop protetto): piano di lavoro

> **Per chi esegue (agenti):** SOTTO-SKILL OBBLIGATORIA: usare superpowers:subagent-driven-development
> (consigliata) o superpowers:executing-plans per eseguire il piano un compito alla volta. I passi usano le
> caselle (`- [ ]`) per segnare l'avanzamento.

**Obiettivo:** nell'installazione per tutti gli utenti, quando compare la richiesta UAC, una copia ridotta del
lettore di Grillo parte sul desktop protetto come SYSTEM e legge titolo, programma, editore e pulsanti, con la voce
e la barra braille di tutti i giorni; il Grillo dell'utente cede la barra e poi riprende come prima.

**Architettura:**

- L'installatore registra `ATs\grillo` in HKLM con il lanciatore nativo `python\grillo_protetto.exe`.
- Il lanciatore esce subito se non è SYSTEM sul desktop `Winlogon`; altrimenti, come `grillo_lettore.exe`,
  carica `python312.dll` dalla sua cartella e chiama `Py_Main` con `-I` ed `sys.argv = ["grillo", "--secure-desktop"]`:
  è `pythonw.exe -I -m grillo --secure-desktop` in un solo processo, con il nome che Windows riconosce
  (`ATExe`).
- `grillo/__main__.py` passa `--secure-desktop` a `grillo/secure_desktop.py` prima di importare qualsiasi altro
  modulo di Grillo: controlli, ambiente rifatto, modalità sicura (`grillo/secure_mode.py`), registro senza testo,
  poi `reader.main_secure()`.
- Le impostazioni arrivano da `%PROGRAMDATA%\Grillo\stato\protetto\<SID>.json`, scritto dall'attività
  `\Grillo\Aggiorna` con una nuova azione `impostazioni_protette` e un elenco chiuso di chiavi
  (`grillo/secure_settings.py`).
- Il supervisore dell'utente avvisa Windows (`grillo/ease_of_access.py`). Il nucleo dell'utente guarda il desktop di
  input (`grillo/desktop.py`), cede e riprende la barra.

**Tecnologie:** Python 3.12 (ctypes, pywin32, stdlib), C con MSVC (Visual Studio 2022 Build Tools, come
`nativo/lettore/compila.ps1`), Inno Setup 6.7.1, PowerShell 5, UI Automation.

**Design:** [reports/2026-12-14-desktop-protetto-design.md](2026-12-14-desktop-protetto-design.md), approvato il
2026-12-14, con i «Risultati della prova» (fase 0), che valgono sopra le parti precedenti. Chi esegue lo legge tutto.

## Fatti della prova che servono a chi costruisce

- Windows avvia il programma registrato **come SYSTEM, nella sessione dell'utente, sul desktop `Winlogon`**, 0,6 s
  dopo la richiesta. `StartParams` arriva sulla riga di comando così com'è.
- Windows lo avvia **anche nella sessione dell'utente, come l'utente, sul desktop `Default`**: all'avviso «acceso»
  (valore 3 + Win+U) e di nuovo quando la richiesta si chiude. Lì deve uscire subito e in silenzio: niente voce,
  niente registro, niente Python.
- L'albero UI Automation della richiesta (Windows 10 22H2, italiano): finestra «Controllo dell'account utente»
  (classe `Credential Dialog Xaml Host`), testo «Vuoi consentire a questa app di apportare modifiche al
  dispositivo?», nome del programma, «Autore verificato: …» (o l'autore sconosciuto), collegamento «Mostra altri
  dettagli», pulsanti «Sì», «No», «Chiudi». Il focus iniziale è su «No». `Invoke` di UI Automation funziona.
- `SendInput` dalla copia SYSTEM sul desktop protetto restituisce 0 e `GetForegroundWindow` è 0: i tasti e i clic
  generati da Grillo lì non vanno. Per questo l'elenco dei comandi (Compito 2) non contiene comandi che agiscono, e
  sulla barra braille non vanno i tasti di sistema, la scrittura braille e i cursor routing (Compito 3).
- SAPI è pronta in 20 ms; `import grillo.reader` come SYSTEM in 0,3 s. Piper non è stato misurato.
- Win+U: in una prova, dopo l'avviso «spento», in primo piano c'era Impostazioni (già aperta da ore). Si guarda
  con lo schermo nel Compito 11.

## Vincoli globali

- **Lingua del codice:** msgid in inglese, italiano in `grillo/locale/it/LC_MESSAGES/grillo.po`, poi
  `python tools/i18n.py compile` (si committano `.po` e `.mo` insieme). Nomi nel codice e opzioni in inglese
  (`--secure-desktop`). Le chiavi e i valori su disco seguono quelli esistenti dell'attività: parole italiane
  (`azione`, `impostazioni_protette`, `impostazioni_copiate`, la cartella `protetto`).
- **Nomi fissi per sempre** (da aggiungere a `docs/compat-contracts.md`, sezione 15, nel Compito 9):
  - la chiave `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo` e il valore
    `grillo` in `HKCU\Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp`;
  - il file `nativo\grillo_protetto.exe` (nell'installazione: `python\grillo_protetto.exe`) e i suoi codici d'uscita;
  - l'opzione `--secure-desktop` e i codici d'uscita 140–144;
  - la cartella `%PROGRAMDATA%\Grillo\stato\protetto`, i file `<SID>.json` e `reader.log`;
  - l'azione `impostazioni_protette`, il file della richiesta `protetto.json`, l'esito `impostazioni_copiate`;
  - l'impostazione `reader.secure_desktop`; il mutex `Local\GrilloProtetto`.
- **Niente scorciatoie verso SYSTEM.** Nella modalità sicura nessun valore che viene dall'utente (ambiente,
  profilo, file in `%APPDATA%`, riga di comando) sceglie un percorso, un modulo, una libreria o un modello. Le
  difese di `elevation` pensate per `uiAccess` valgono anche qui (`elevation.protected_process()`, Compito 1).
- **Meglio muta che appesa:** ogni errore della copia sicura finisce con l'uscita del processo, mai con un'attesa
  senza limite. Non si mangiano tasti: la copia non installa niente che blocchi i tasti di Windows.
- **Frase del comando rifiutato** sul desktop protetto: «Not available on Windows prompts.» (italiano: «Non
  disponibile sulle richieste di Windows.»).
- **Aggiornamenti senza binari:** il lanciatore arriva solo con l'installatore completo; `nativo/` cambia la
  `BASE` (`tools/publish_release.py`, `NEEDS_BASE`). Chi ha già l'installazione per tutti gli utenti riceve la
  chiave `ATs` solo rieseguendo l'installatore; finché la chiave non c'è, il Grillo aggiornato non avvisa Windows.
- **L'installazione per utente** (`%LOCALAPPDATA%\Grillo`) deve funzionare dopo ogni compito, senza cambiamenti
  visibili: nessun avviso a Windows, nessuna barra ceduta, nessuna richiesta all'attività.
- **Prove `*_windows.py`:** si lanciano su **elitedesk** via SSH, in `C:\Tests\grillo\desktop-protetto` (una sola
  cartella, svuotata a ogni prova), con l'ambiente `C:\Tests\grillo\.venv`. L'archivio si fa con
  `git ls-files | COPYFILE_DISABLE=1 tar -czf … -T -` e il `.tgz` si cancella dopo l'estrazione. Le altre prove girano
  anche sul Mac: `python -m pytest tests/<file>.py -v`.
- **Modifiche di sicurezza su elitedesk** (chiavi in HKLM, `Program Files`, attività come SYSTEM, installazione per
  tutti gli utenti): si chiede ogni volta all'utente e si aspetta il suo sì. Alla fine si pulisce e lo si verifica.
- **Commit:** messaggio in inglese, stile convenzionale, che finisce con la riga
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Mappa dei file

| File | Nuovo? | Che cosa fa |
|---|---|---|
| `grillo/desktop.py` | nuovo | il nome del desktop di input, «il desktop protetto è davanti», l'osservatore ogni 200 ms |
| `grillo/secure_mode.py` | nuovo | solo stdlib: la bandiera della modalità sicura e i valori delle impostazioni della copia |
| `grillo/secure_desktop.py` | nuovo | l'entrata di `--secure-desktop`: controlli, ambiente, registro, avvio del lettore ridotto, fine |
| `grillo/secure_settings.py` | nuovo | l'elenco chiuso delle chiavi, la validazione, il file `<SID>.json`, la richiesta dell'utente |
| `grillo/ease_of_access.py` | nuovo | la chiave `ATs`, l'avviso a Windows (`AccessibilityTemp` + Win+U), NVDA e JAWS aperti |
| `grillo/__main__.py` | modifica | il ramo di `--secure-desktop` in testa e l'opzione nascosta |
| `grillo/elevation.py` | modifica | `is_system()`, `protected_process()`, `trusted_file(..., user_token)` |
| `grillo/settings.py` | modifica | `Settings(fixed=...)`, la modalità sicura in `_open()`, `reader.secure_desktop` |
| `grillo/command_gate.py` | modifica | `SECURE_DESKTOP`, `SECURE_REFUSED`, `secure_allowed()` |
| `grillo/reader.py` | modifica | il lettore ridotto, `main_secure()`, la barra ceduta e ripresa nel lettore dell'utente |
| `grillo/speech.py` | modifica | il tempo massimo di Piper nella modalità sicura |
| `grillo/braille_hid.py` | modifica | `Finder(attempts=...)` |
| `grillo/key_guard.py` | modifica | nessun allarme col desktop protetto davanti |
| `grillo/apply_pending.py` | modifica | l'azione `impostazioni_protette`; `grillo_protetto.exe` tra i nomi di Grillo |
| `grillo/supervisor.py`, `grillo/channel.py` | modifica | avviso a Windows, richiesta della copia quando le impostazioni cambiano |
| `nativo/protetto/` | nuovo | `grillo_protetto.c`, `protetto.manifest`, `compila.ps1`, `LEGGIMI.md`; il risultato in `nativo/grillo_protetto.exe` |
| `tools/create_package.py`, `tools/package_check.py` | modifica | il lanciatore nel pacchetto, e il controllo |
| `installatore/grillo.iss`, `installatore/sistema.ps1` | modifica | la chiave `ATs`, la cartella `stato\protetto`, la disinstallazione |

## Punti da guardare nella revisione

1. **La copia avviata nella sessione dell'utente** (desktop `Default`, come l'utente: la prova l'ha vista a ogni
   avviso) parla, scrive un registro o tiene un mutex. Deve uscire subito e muta. È provato nel Compito 1
   (`test_off_system_exits_silently_and_lean`) e nel Compito 7 (`test_launcher_exits_outside_system`).
2. **Un programma dell'utente che scrive le sue impostazioni** per far caricare qualcosa alla copia SYSTEM o per
   renderla muta (volume 10, velocità -10, un percorso al posto del nome della voce, una tabella inventata). È
   provato nel Compito 4 (`test_validate_drops_paths_and_unknown_keys`, `test_validate_enforces_minimums`) e nel
   Compito 3 (`test_secure_settings_ignore_the_user_profile`).
3. **La copia che non esce**, e lascia un processo SYSTEM appeso dopo la richiesta. È provato nel Compito 3
   (`test_until_done_stops_when_desktop_returns`, `test_until_done_stops_after_fifteen_minutes`).
4. **Testo nel registro**: il contenuto di un campo password, il nome di un programma, i tasti. È provato nel
   Compito 2 (`test_log_keeps_no_text`) e nel Compito 3 (`test_password_field_never_read`).
5. **Il Grillo dell'utente che non riprende la barra o la tastiera** dopo la richiesta. È provato nel Compito 6
   (`test_bar_released_and_taken_back`, `test_guard_quiet_on_secure_desktop`) e dal vivo nel Compito 11.

---

### Task 1 (Compito 1): riconoscere il desktop protetto e uscire subito

**File:**

- Crea: `grillo/desktop.py`, `grillo/secure_mode.py`, `grillo/secure_desktop.py`
- Modifica: `grillo/__main__.py` (in testa, prima di `import argparse`; `build_parser`), `grillo/elevation.py`
  (`_medium_token`, `trusted_file`, e i quattro usi di `has_ui_access()` in `prepare_comtypes`,
  `comtypes_in_memory`, `pywin32_gen_protected`, `library_path`), `grillo/settings.py:1345` (`_has_ui_access`)
- Prove: `tests/test_secure_desktop.py`, `tests/test_desktop_windows.py`, `tests/test_cli_flags.py` (aggiunta)

**Interfacce prodotte:**

- `desktop.WINLOGON = "Winlogon"`
- `desktop.input_desktop_name() -> str | None`: `OpenInputDesktop(0, False, DESKTOP_READOBJECTS)` +
  `GetUserObjectInformationW(UOI_NAME)`; `None` se fallisce o fuori da Windows.
- `desktop.secure_in_front() -> bool`: vero se il nome è `Winlogon` oppure se `OpenInputDesktop` fallisce con
  `ERROR_ACCESS_DENIED` (5), che è quello che vede un processo dell'utente; falso fuori da Windows.
- `desktop.DesktopWatch(on_change: Callable[[bool], None], every: float = 0.2, probe: Callable[[], bool] = secure_in_front)`:
  `step() -> None` fa un controllo e chiama `on_change(nuovo)` solo quando il valore cambia rispetto al
  precedente (il primo valore è quello di `probe()` al momento della costruzione); `start()` avvia un thread
  demone che chiama `step()` ogni `every` secondi; `stop()`.
- `elevation.is_system() -> bool`: l'utente del token del processo è `S-1-5-18`; falso fuori da Windows.
- `elevation.protected_process() -> bool`: `has_ui_access() or secure_mode.ACTIVE`.
- `elevation.trusted_file(path: str, user_token=None) -> bool` e `_medium_token(base=None)`: con `user_token`
  (il token primario di un utente) il token di confronto nasce da quello invece che dal processo. Senza, come oggi.
- `secure_mode.ACTIVE: bool` (falso), `secure_mode.activate(values: dict[str, object]) -> None`,
  `secure_mode.values() -> dict[str, object]` (una copia), `secure_mode.EVERY = 0.2`, `secure_mode.MAX_LIFE = 900.0`.
- `secure_desktop.EXIT_NOT_SYSTEM = 140`, `EXIT_NOT_WINLOGON = 141`, `EXIT_NOT_ALL_USERS = 142`,
  `EXIT_CODE_WRITABLE = 143`, `EXIT_DISABLED = 144` (quest'ultimo si usa dal Compito 4).
- `secure_desktop.check(root: Path, is_system: Callable[[], bool], desktop_name: Callable[[], str | None], all_users: Callable[[Path], bool], code_trusted: Callable[[Path], bool]) -> int | None`:
  i controlli in quest'ordine, il primo che fallisce dà il suo codice; `None` se passano tutti.
- `secure_desktop.code_trusted(root: Path) -> bool`: `elevation.trusted_file` di `root/"grillo"/"__main__.py"` e di
  `root/"python"/"python312.dll"`, con il token dell'utente della sessione (`WTSQueryUserToken` della sessione
  del processo). Falso se il token non si ottiene.
- `secure_desktop.clean_environment(environ: MutableMapping[str, str], folder: Callable[[str], Path | None]) -> None`:
  toglie ogni variabile che comincia con `GRILLO_`, `PYTHON` o `QT_`; imposta `APPDATA` (`FOLDERID_RoamingAppData`
  `3EB685DB-65F9-4CF6-A03A-E3EF65729F3D`), `LOCALAPPDATA`, `PROGRAMDATA`, `USERPROFILE` (`FOLDERID_Profile`
  `5E6C858F-0E22-4760-9AFE-EA3317B67173`) dalle cartelle note del processo, e `TEMP` = `TMP` = `LOCALAPPDATA\Temp`.
  Una cartella che non si trova toglie la variabile. `folder` è `install_mode.known_folder` nella versione vera.
- `secure_desktop.run() -> NoReturn`: in questo compito fa `check` e, se fallisce, esce con
  `SystemExit(codice)`. Una riga di registro solo se `is_system()` è vero (Compito 2: `stato\protetto\reader.log`);
  per 140 niente di niente. Il resto lo aggiungono i Compiti 2–4.
- In `grillo/__main__.py`, subito dopo il docstring:

  ```python
  import sys

  if __name__ == "__main__" and "--secure-desktop" in sys.argv[1:]:
      from grillo.secure_desktop import run as _secure_run  # before any other module of Grillo (design, section 3)
      _secure_run()
  ```

  e in `build_parser` l'opzione `--secure-desktop` (`store_true`, `help=argparse.SUPPRESS`, `dest="secure_desktop"`),
  che non si raggiunge mai ma che il parser deve conoscere.

`secure_desktop` importa solo stdlib, `secure_mode`, `desktop`, `elevation` e `install_mode` a livello di
modulo; tutto il resto dentro `run()`, dopo i controlli.

**Passi:**

- [ ] **Passo 1.** In `tests/test_secure_desktop.py` scrivi:
  - `test_check_order`: con funzioni finte, `check` dà 140 se `is_system` è falso (e non chiama le altre: una
    finta che solleva `AssertionError`), 141 se `desktop_name()` è `"Default"` o `None`, 142 se `all_users` è
    falso, 143 se `code_trusted` è falso, `None` con tutto vero e `"Winlogon"`;
  - `test_clean_environment`: da `{"GRILLO_SETTINGS": "x", "GRILLO_LANGUAGE": "it", "PYTHONPATH": "x", "QT_PLUGIN_PATH": "x", "APPDATA": "C:\\evil", "PATH": "p"}`
    e cartelle finte (`tmp_path/"roaming"`, `tmp_path/"local"`, `tmp_path/"pd"`, `tmp_path/"prof"`): restano solo
    `PATH` e le sei variabili, `APPDATA == str(tmp_path/"roaming")`, `TEMP == TMP == str(tmp_path/"local"/"Temp")`;
    con `folder` che dà `None` per la cartella roaming, `"APPDATA" not in environ`;
  - `test_off_system_exits_silently_and_lean`: con `subprocess.run([sys.executable, "-I", "-c", SCRIPT], cwd=ROOT, capture_output=True, timeout=30)`,
    dove `SCRIPT` imposta `sys.argv = ["grillo", "--secure-desktop"]`, esegue
    `runpy.run_module("grillo", run_name="__main__", alter_sys=True)` e, su `SystemExit`, stampa il codice e
    l'elenco ordinato dei moduli `grillo*` caricati. Atteso: codice 140; i moduli sono un sottoinsieme di
    `{"grillo", "grillo.__main__", "grillo.secure_desktop", "grillo.secure_mode", "grillo.desktop", "grillo.elevation", "grillo.install_mode"}`
    (in particolare niente `grillo.settings`, `grillo.config`, `grillo.i18n`); nessun'altra riga in uscita;
  - `test_desktop_watch_calls_only_on_change`: con una `probe` che restituisce `True, True, False, False, True`
    (la prima alla costruzione), quattro `step()` chiamano `on_change` con `[False, True]`.
- [ ] **Passo 2.** In `tests/test_cli_flags.py` aggiungi `test_secure_desktop_is_hidden_and_parsed`: `build_parser().parse_args(["--secure-desktop"]).secure_desktop is True`
  e `--secure-desktop` non compare nell'aiuto.
- [ ] **Passo 3.** Esegui `python -m pytest tests/test_secure_desktop.py tests/test_cli_flags.py -v`. Atteso: FALLISCONO,
  perché i moduli non ci sono.
- [ ] **Passo 4.** Scrivi `desktop.py`, `secure_mode.py`, `secure_desktop.py` (solo `check`, `code_trusted`,
  `clean_environment`, `run` con i controlli), le modifiche a `elevation.py` e `settings._has_ui_access` (che
  diventa `elevation.protected_process()`), il ramo in testa a `__main__.py` e l'opzione.
- [ ] **Passo 5.** In `tests/test_desktop_windows.py` scrivi `test_input_desktop_name_is_text_or_none`,
  `test_secure_in_front_is_false_for_this_process` (la prova non gira su un desktop protetto) e
  `test_is_system_false_over_ssh`.
- [ ] **Passo 6.** Esegui tutte le prove sul Mac e su elitedesk (`C:\Tests\grillo\.venv\Scripts\python -m pytest -q tests`).
  Atteso: PASSANO, comprese `tests/test_elevation_windows.py`, `tests/test_comtypes_cache_windows.py` e
  `tests/test_pywin32_cache_windows.py`.
- [ ] **Passo 7.** Committa (`git add grillo/desktop.py grillo/secure_mode.py grillo/secure_desktop.py grillo/__main__.py grillo/elevation.py grillo/settings.py tests/test_secure_desktop.py tests/test_desktop_windows.py tests/test_cli_flags.py`):
  `feat: --secure-desktop checks SYSTEM and Winlogon before loading anything`.

### Task 2 (Compito 2): l'elenco chiuso dei comandi, la frase di rifiuto e il registro senza testo

**File:**

- Modifica: `grillo/command_gate.py`, `grillo/secure_desktop.py`, `grillo/locale/it/LC_MESSAGES/grillo.po` (e `.mo`)
- Prove: `tests/test_command_gate.py` (aggiunte), `tests/test_secure_desktop.py` (aggiunte)

**Interfacce prodotte:**

- `command_gate.SECURE_DESKTOP: frozenset[str]`, esattamente:
  `read_focus`, `read_title`, `read_window`, `read_selection`, `read_line`, `read_word`, `read_character`,
  `spell_last`, `read_from_here`, `read_position`, `where_am_i`, `read_time`, `object_next`,
  `object_previous`, `object_parent`, `object_first_child`, `object_current`, `faster`, `slower`,
  `louder`, `quieter`, `change_voice`.
- `command_gate.SECURE_REFUSED: frozenset[str]`: tutti gli altri id, scritti uno a uno (non calcolati), come
  `READING`. Fra questi `review` (legge dai pixel: OCR), `object_activate` e i rotor (agiscono), `cancel`,
  `help`, `menu`, `close`, gli echi (si salverebbero).
- `command_gate.secure_allowed(name: str) -> bool`: `name in SECURE_DESKTOP`.
- `secure_desktop.LOG_NAME = "reader.log"`, `LOG_BYTES = 150_000` con `backupCount=1` (300 kB al massimo in tutto).
- `secure_desktop.NoText(logging.Filter)`: lascia passare tutti i record del logger `grillo.secure_desktop`
  (solo testi fissi scritti in quel modulo: avvio, tempi, codici, esito); degli altri logger solo quelli da
  `ERROR` in su, riscritti come `f"{record.name} {record.levelname}"` più il nome della classe dell'eccezione
  (`record.args = ()`, `record.exc_info = None`, `record.exc_text = None`): nessun messaggio, nessun argomento,
  nessuna traccia.
- `secure_desktop.log_to(folder: Path) -> None`: un `RotatingFileHandler` su `folder / LOG_NAME` con `NoText`,
  sul logger radice al livello `INFO`, solo se `apply_pending.protected_folder(folder)` è vero; altrimenti
  niente registro. `folder` è `install_mode.state_dir(root) / "protetto"`.

**Passi:**

- [ ] **Passo 1.** Scrivi:
  - in `tests/test_command_gate.py`, `test_every_command_is_classified_for_the_secure_desktop` (gira anche sul Mac):
    `SECURE_DESKTOP | SECURE_REFUSED == ACTING | READING` e `not SECURE_DESKTOP & SECURE_REFUSED`; insieme alla
    prova esistente `test_every_command_is_classified` (su Windows) fa fallire un comando nuovo non classificato;
  - `test_secure_desktop_never_acts`: `not SECURE_DESKTOP & ACTING` e `"review" not in SECURE_DESKTOP`;
  - in `tests/test_secure_desktop.py`, `test_log_keeps_no_text`: con `log_to(tmp_path)` (e `protected_folder`
    sostituita da una finta vera), `logging.getLogger("grillo.reader").info("Page: %s", "segreto")`,
    `.error("Focus %s", "segreto")`, un `log.exception` dentro un `except ValueError("segreto")` e
    `logging.getLogger("grillo.secure_desktop").info("Started in %.2f s", 0.5)`: il file non contiene
    `segreto` né `Page`, contiene `grillo.reader ERROR`, `ValueError` e `Started in 0.50 s`;
  - `test_no_log_in_a_folder_that_is_not_protected`: con `protected_folder` falsa non nasce nessun file.
- [ ] **Passo 2.** Esegui `python -m pytest tests/test_command_gate.py tests/test_secure_desktop.py -v`. Atteso:
  FALLISCONO.
- [ ] **Passo 3.** Scrivi le liste, `secure_allowed`, `NoText` e `log_to`. `run()` chiama `log_to` appena il
  controllo SYSTEM passa, così una riga dice anche i codici 141, 142 e 143 (per 140 niente, Compito 1). Aggiungi al `.po` la frase del comando
  rifiutato (vincoli globali) e compila.
- [ ] **Passo 4.** Esegui le prove sul Mac. Atteso: PASSANO, compresi `tests/test_no_untranslated.py` e
  `tests/test_string_lookups.py`.
- [ ] **Passo 5.** Committa: `feat: closed command list and text-free log for the secure desktop`.

### Task 3 (Compito 3): il lettore ridotto

**File:**

- Modifica:
  - `grillo/secure_desktop.py` (`run`: ambiente, impostazioni, protezioni, avvio, fine);
  - `grillo/settings.py` (`Settings.__init__`, `_read_user`, `_open`);
  - `grillo/reader.py` (`Reader.__init__`, `_state`, `_run_command`, `_bar_keys`, `_ocr`, `volume_of`,
    il nuovo `main_secure`);
  - `grillo/speech.py` (`_work_lock`, `_load_piper`), `grillo/braille_hid.py` (`Finder`);
  - `grillo/install_mode.py` (`data_dir`).
- Crea: `grillo/secure_settings.py`, per ora con la sola `MIN_VOLUME = 40` (il Compito 4 lo riempie)
- Prove: `tests/test_secure_desktop.py`, `tests/test_settings.py`, `tests/test_install_mode.py` (aggiunte),
  `tests/test_secure_reader_windows.py`

**Interfacce:**

- Usa: `secure_mode`, `command_gate.secure_allowed`, `desktop.DesktopWatch`, `secure_desktop.log_to`.
- Produce:
  - `settings.Settings(..., fixed: Mapping[str, Any] | None = None)`: con `fixed` il file dell'utente è `None` e
    `_read_user()` restituisce `(dict(fixed), {})`; `set()` fallisce con `RuntimeError` come oggi senza file.
  - `settings._open()`: se `secure_mode.ACTIVE`, `Settings(None, policies_files(ROOT) + <i file delle regole della macchina come oggi>, environment={}, fixed=secure_mode.values())`:
    niente `GRILLO_SETTINGS`, niente `.env`, niente migrazioni.
  - `install_mode.data_dir()`: se `secure_mode.ACTIVE`, `state_dir(root) / "protetto"`, senza crearla.
  - `Reader.__init__(..., secure: bool = False)`. Con `secure`: ricevitori spenti (come `with_receivers=False`);
    `braille_hid.Finder(..., brltty=False, attempts=3)`; `commands.active_ones({})` in `_state` (i tasti di base:
    `tasti.json` sta nel profilo dell'utente); `_ocr` non fa niente.
  - `braille_hid.Finder(..., attempts: int | None = None)`: dopo `attempts` giri di `_find` senza barra si ferma
    (`stop()`); `None` come oggi.
  - `Reader._run_command`: se `secure_mode.ACTIVE` e `not command_gate.secure_allowed(method)`, dice la frase del
    comando rifiutato e non esegue. `Reader._bar_keys`: nella modalità sicura le azioni `keys:`, la scrittura a
    punti e il cursor routing dicono la stessa frase; scorrere la barra e i comandi permessi vanno.
  - `Reader.volume_of`: nella modalità sicura il minimo è `secure_settings.MIN_VOLUME` (40).
  - `speech.SECURE_PIPER_WAIT = 2.0`: nella modalità sicura, se Piper non è pronto entro questo tempo, per tutta la
    sessione si usa la voce di Windows. Fuori dalla modalità sicura niente cambia.
  - `reader.main_secure() -> int`: mutex `Local\GrilloProtetto` (non `Local\GrilloLettore`: la copia è nella
    stessa sessione del Grillo dell'utente, che lo tiene); `Reader(secure=True)`; niente `reader_present`,
    `receivers.remove_registration`, `touchpad.reset_if_needed`, avviso degli altri lettori, saluto. Appena pronto
    mette in coda il lavoro nuovo `"protetto_inizio": "_secure_start"`, che legge la finestra come `read_window`
    (titolo, testo, programma, editore, pulsanti) e poi il focus. Restituisce il codice d'uscita.
  - `secure_desktop.until_done(closed: threading.Event, still_secure: Callable[[], bool], close: Callable[[], None], clock: Callable[[], float] = time.monotonic, every: float = secure_mode.EVERY, max_life: float = secure_mode.MAX_LIFE) -> str`:
    ogni `every` secondi; restituisce `"chiuso"` se `closed` è già impostato, `"desktop"` (dopo `close()`) se
    `still_secure()` è falso, `"tempo"` (dopo `close()`) passati `max_life` secondi da quando è stato chiamato.
    `main_secure` lo usa con `desktop.input_desktop_name() == desktop.WINLOGON`.
  - `secure_desktop.run()`, dopo i controlli: `clean_environment(os.environ, install_mode.known_folder)`;
    `secure_mode.activate(valori)` (in questo compito i valori sono `{}`: il Compito 4 li legge dal file);
    `os.environ["GRILLO_LANGUAGE"]` dalla lingua dei valori quando c'è; `sys.coinit_flags = 0`,
    `elevation.prepare_comtypes()`, `elevation.pywin32_gen_protected()` (come `__main__.prepare_core`, che
    con `protected_process()` ora protegge anche qui); poi `from grillo import reader`, `reader.main_secure()` e
    l'uscita come `__main__._end(code, at_once=True)` (`logging.shutdown()` e `TerminateProcess`), scritta in
    `secure_desktop` senza importare `grillo.__main__`. Nel registro: avvio, secondi fino al primo «pronto», motivo
    della fine.

**Passi:**

- [ ] **Passo 1.** Scrivi:
  - in `tests/test_secure_desktop.py`, con un orologio finto:
    - `test_until_done_stops_when_desktop_returns`: `still_secure` vera due volte poi falsa → `"desktop"`, `close`
      chiamata una volta;
    - `test_until_done_stops_after_fifteen_minutes`: `still_secure` sempre vera, l'orologio avanza di 60 s a ogni
      giro → `"tempo"` al giro in cui supera 900 s, `close` una volta;
    - `test_until_done_when_closed`: `closed` impostato → `"chiuso"`, `close` mai chiamata;
  - in `tests/test_settings.py`, `test_secure_settings_ignore_the_user_profile`: con `GRILLO_SETTINGS` che indica un
    file con `reader.rate` 9, `READER_RATE=8` nell'ambiente e `secure_mode` attivo con `{"reader.rate": 2}`
    (con `monkeypatch` su `secure_mode.ACTIVE` e sui valori): `settings._open()` ha `user_file is None`,
    `value("reader.rate") == 2`, `value("reader.volume") == 100` e `set("reader.rate", 5)` solleva `RuntimeError`;
  - in `tests/test_install_mode.py`, `test_secure_data_dir_is_the_protected_folder`: con il segno e la modalità
    sicura, `data_dir(root) == PROGRAMDATA/Grillo/stato/protetto` e la cartella non viene creata.
- [ ] **Passo 2.** Eseguile sul Mac. Atteso: FALLISCONO.
- [ ] **Passo 3.** In `tests/test_secure_reader_windows.py` scrivi, con `Reader.for_tests` e una voce finta che segna
  quello che dice, e `secure_mode` attivo con `monkeypatch`:
  - `test_refused_commands_say_the_phrase`: `_run_command("object_activate", 0.0, False)` dice solo la frase e non
    chiama `events.activate` (sostituita da una finta che fallisce); lo stesso per `describe_screen`, `menu`,
    `close`; `read_time` parla;
  - `test_password_field_never_read`: con `_last_element = {"password": True, "valore": "segreto", "nome": "Password", "tipo": 50004}`
    e `_line = ("segreto", 7)`, `read_line`, `read_word`, `read_character`, `read_selection` e `spell_last`
    (premuto due volte) non dicono mai una frase che contiene `segreto`, e niente va sulla barra finta;
  - `test_bar_typing_refused`: un gesto di soli punti e un'azione `keys:tab` non chiamano
    `braille_keys.write` né `braille_keys.press` e dicono la frase;
  - `test_secure_imports_stay_lean`: in un sottoprocesso `python -I` che attiva `secure_mode` e importa
    `grillo.reader`, nessuno di `grillo.tts`, `grillo.llm`, `grillo.provider`, `grillo.assistant`, `grillo.stt`,
    `grillo.ocr`, `grillo.updater`, `grillo.download_voices`, `grillo.ui`, `grillo.agent` è in `sys.modules`;
  - `test_piper_too_slow_uses_windows`: con `_load_piper` sostituita da una che dorme 3 s, nella modalità
    sicura `Speaker().engine` è una famiglia di Windows entro 4 s.
- [ ] **Passo 4.** Esegui su elitedesk. Atteso: FALLISCONO.
- [ ] **Passo 5.** Scrivi le modifiche. Un import pesante che `test_secure_imports_stay_lean` trova nel lettore si
  sposta dentro la funzione che lo usa; non si aggiungono rami `secure` per moduli che il lettore non carica.
- [ ] **Passo 6.** Esegui tutte le prove sul Mac e su elitedesk. Atteso: PASSANO, comprese quelle già esistenti del
  lettore e di `tests/test_settings.py`.
- [ ] **Passo 7.** Committa: `feat: reduced reader for the secure desktop`.

### Task 4 (Compito 4): la copia delle impostazioni per la macchina e la voce

**File:**

- Modifica: `grillo/secure_settings.py` (nato nel Compito 3)
- Modifica anche:
  - `grillo/apply_pending.py` (`parse_request`, `_expected_files`, `_serve`, il docstring);
  - `grillo/system_task.py` (docstring: l'esito nuovo);
  - `grillo/secure_desktop.py` (`run`: legge il file per SID).
- Prove: `tests/test_secure_settings.py`, `tests/test_apply_pending.py` (aggiunte)

**Interfacce prodotte:**

- `secure_settings.KEYS: tuple[str, ...]`, esattamente: `general.language`, `reader.engine`, `reader.voice_piper`,
  `reader.voice_onecore`, `reader.voice_sapi5`, `reader.rate`, `reader.volume`, `keyboard.grillo_key`,
  `keyboard.echo_characters`, `keyboard.echo_words`, `braille.enabled`, `braille.manufacturer_drivers`,
  `braille.driver`, `braille.port`, `braille.table`, `braille.message_timeout`, `braille.cursor_blink`,
  `reader.secure_desktop`.
- `secure_settings.MIN_VOLUME = 40`, `RATE_RANGE = (-5, 7)`, `FOLDER = "protetto"`,
  `REQUEST_FILE = "protetto.json"`, `MAX_FILE = 16384`, `ACTION = "impostazioni_protette"`,
  `OUTCOME = "impostazioni_copiate"`.
- `secure_settings.validate(data: object, root: Path, language: str, piper_ok: Callable[[Path, str], bool]) -> dict[str, object]`:
  sempre un dizionario con tutte e sole le `KEYS`; non solleva mai per il contenuto. Regole:
  - `general.language` in `("en", "it")`, altrimenti `language`;
  - `reader.engine` in `("piper", "onecore", "sapi5")`; `sapi5_other` diventa `sapi5` (voci di altri
    programmi: non si caricano come SYSTEM); altro → `piper`;
  - `reader.voice_piper`: un nome di `model_urls.ALL_PIPER_VOICES` con `piper_ok(root, nome)`; altrimenti
    `languages.profile(lingua).piper_voice` se `piper_ok`; altrimenti `""` e `reader.engine` diventa `sapi5`.
    Mai Kokoro: non è tra le chiavi;
  - `reader.voice_onecore`, `reader.voice_sapi5`: testo di al massimo 100 caratteri senza `\ / : * ? " < > |`
    né caratteri di controllo, altrimenti `""` (Speaker cerca il nome tra le voci installate: non apre file);
  - `reader.rate`: intero (non `bool`) portato dentro `RATE_RANGE`; `reader.volume`: intero portato dentro
    `[MIN_VOLUME, 100]`; `braille.message_timeout`: numero dentro `[1, 30]`; altrimenti il valore dello schema;
  - le chiavi a scelta (`keyboard.grillo_key`, `braille.table`, `braille.driver` senza `brltty`) solo tra i
    `choices` di `settings.SCHEMA` letti come dati (il compito di sistema non apre impostazioni: si leggono
    dall'elenco scritto in `secure_settings`, e una prova lo confronta con lo schema); `braille.port` `auto` o
    `COM\d{1,3}`; i sì/no solo `bool`.
- `secure_settings.piper_matches_catalog(root: Path, name: str) -> bool`: i due file in `root/modelli/piper` hanno
  la dimensione e lo SHA-256 del catalogo. `secure_settings.piper_present(root: Path, name: str) -> bool`: i due file
  ci sono (per la copia sicura, che rilegge un file scritto da SYSTEM in una cartella che solo gli amministratori
  cambiano: non rifà l'impronta a ogni richiesta).
- `secure_settings.snapshot(read: Callable[[str], object], language: str) -> dict[str, object]`: i valori delle `KEYS`
  come li vede il Grillo dell'utente; `general.language` è la lingua decisa (`i18n.current_language()`), mai
  `auto`: SYSTEM vedrebbe la lingua di Windows del sistema, non quella della persona.
- `secure_settings.copy_path(state: Path, sid: str) -> Path`: `state / FOLDER / f"{sid}.json"`.
- `secure_settings.load(state: Path, sid: str | None, root: Path, language: str) -> dict[str, object]`: se `sid`
  corrisponde a `apply_pending.SID_RE` (importato dentro la funzione: `apply_pending` importa già `secure_settings`) e il file c'è, non è un collegamento e non supera `MAX_FILE`,
  `validate(json, root, language, piper_present)`; altrimenti `validate({}, root, language, piper_present)`.
- `secure_settings.request_copy(read: Callable[[str], object], language: str) -> dict`: scrive `snapshot` in un file
  temporaneo `protetto.json` e chiama `system_task.request({"azione": ACTION}, [file], timeout=60.0)`
  (import di `system_task` dentro la funzione).
- `apply_pending.parse_request`: l'azione `impostazioni_protette` con le chiavi `{"azione", "id"}`;
  `_expected_files`: `{REQUEST_FILE: MAX_FILE}`; `_serve`: per questa azione
  `_secure_copy(root: Path, work: Path, sid: str) -> dict`, che legge `work / REQUEST_FILE` come dato,
  `validate(..., "en", piper_matches_catalog)`, crea se manca `work.parent / FOLDER` con `set_dacl(_folder_aces(users=False))`,
  scrive un file nuovo accanto e lo mette al posto di `<SID>.json` con `os.replace`, con la DACL solo SYSTEM e
  amministratori; esito `{"esito": "impostazioni_copiate"}`. `running_elsewhere` non conta per questa azione.
- `secure_desktop.run()`: `sid = session_user_sid()` (`ProcessIdToSessionId` del processo, `WTSQueryUserToken`,
  `TokenUser`), `valori = secure_settings.load(install_mode.state_dir(ROOT), sid, ROOT, i18n.windows_language())`;
  se `valori["reader.secure_desktop"]` è falso esce con `EXIT_DISABLED` (una riga di registro); altrimenti
  `secure_mode.activate(valori)`.

**Passi:**

- [ ] **Passo 1.** In `tests/test_secure_settings.py` scrivi (con `piper_ok` finte):
  - `test_validate_drops_paths_and_unknown_keys`: con `{"reader.voice_piper": "..\\..\\evil", "reader.voice_sapi5": "C:\\x.dll", "dictionary": "x", "braille.brltty": True, "braille.table": "evil", "assistant.voice_kokoro": "af_heart"}`
    il risultato ha esattamente le `KEYS`, `reader.voice_piper` è la voce di base della lingua, `reader.voice_sapi5 == ""`,
    `braille.table == ""`;
  - `test_validate_enforces_minimums`: `reader.volume` 10 → 40, `reader.rate` -10 → -5 e 10 → 7, `True` come
    volume → 100 (il valore dello schema), `braille.message_timeout` 0 → 1;
  - `test_engine_never_other_programs`: `sapi5_other` → `sapi5`, `kokoro` → `piper`;
  - `test_no_piper_voice_falls_back_to_windows`: con `piper_ok` sempre falsa, `reader.engine == "sapi5"` e
    `reader.voice_piper == ""`;
  - `test_language_is_never_auto`: `auto` → la lingua passata; `snapshot` con `general.language` `auto` e
    lingua `"it"` scrive `"it"`;
  - `test_choices_match_the_schema`: le scelte scritte in `secure_settings` per `keyboard.grillo_key`,
    `braille.table` e `braille.driver` sono quelle di `settings.SCHEMA` (meno `brltty` per il driver);
  - `test_load_without_file_gives_defaults` e `test_load_refuses_bad_sid_and_big_file` (SID `S-1-5-18`, file di
    16385 byte: valori di base).
- [ ] **Passo 2.** In `tests/test_apply_pending.py` aggiungi, con il fixture `env`:
  - `test_secure_copy_written_for_its_user_only`: `_ask(env, _new("impostazioni_protette"), {"protetto.json": ...})` →
    esito `impostazioni_copiate`; `env.state/"protetto"/f"{SID}.json"` ha le `KEYS` e il volume 40 se ne era
    stato chiesto 10; nessun file per `OTHER`;
  - `test_secure_copy_request_is_validated_strictly`: una chiave in più nella richiesta (`"nome"`) → `rifiutato`;
    un `protetto.json` di 16385 byte → `rifiutato`; un JSON non valido → copia con i valori di base.
- [ ] **Passo 3.** Esegui `python -m pytest tests/test_secure_settings.py tests/test_apply_pending.py -v`. Atteso:
  FALLISCONO.
- [ ] **Passo 4.** Scrivi `secure_settings.py` (solo stdlib, `model_urls`, `languages`; niente `settings`), le
  modifiche ad `apply_pending.py` e il ramo in `secure_desktop.run`.
- [ ] **Passo 5.** Esegui tutte le prove sul Mac e su elitedesk. Atteso: PASSANO.
- [ ] **Passo 6.** Committa: `feat: machine copy of the reader settings for the secure desktop`.

### Task 5 (Compito 5): il Grillo dell'utente avvisa Windows e chiede la copia

**File:**

- Crea: `grillo/ease_of_access.py`
- Modifica:
  - `grillo/settings.py` (`_schema`: `reader.secure_desktop`);
  - `grillo/supervisor.py` (`run`, `close`, `_message`);
  - `grillo/channel.py` (`Hub._forward`), `grillo/reader.py` (`change_setting`);
  - `grillo/locale/it/LC_MESSAGES/grillo.po` (e `.mo`).
- Prove: `tests/test_ease_of_access.py`, `tests/test_ease_of_access_windows.py`

**Interfacce prodotte:**

- L'impostazione `reader.secure_desktop`: `si_no`, `True`, etichetta «Read Windows prompts (User Account
  Control)» (italiano: «Leggere le richieste di Windows (Controllo account utente)»), categoria `generale`,
  `process="supervisore"`, `immediately=True`, aiuto: «Only with Grillo installed for all the users. When a
  Windows prompt asks for permission, a reduced Grillo reads it with your voice and your braille display.»
  (italiano: «Solo con Grillo installato per tutti gli utenti. Quando una richiesta di Windows chiede il permesso,
  un Grillo ridotto la legge con la tua voce e la tua barra braille.»).
- `ease_of_access.AT_NAME = "grillo"`,
  `ATS_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"`,
  `TEMP_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp"`, `ON = 3`, `OFF = 2`,
  `LAUNCHER = "grillo_protetto.exe"`.
- `ease_of_access.registered(root: Path, read_start_exe: Callable[[], str | None] = _start_exe) -> bool`: il valore
  `StartExe` della chiave (vista a 64 bit) è `root/"python"/LAUNCHER` (confronto con `os.path.normcase`).
- `ease_of_access.other_reader(names: Callable[[], set[str]] = _process_names) -> str | None`: `"NVDA"` se c'è
  `nvda.exe`, `"JAWS"` se c'è `jfw.exe` (nomi in minuscolo), altrimenti `None`. L'Assistente vocale non conta.
- `ease_of_access.wanted(root: Path, enabled: bool, registered=registered, other_reader=other_reader, all_users=install_mode.all_users) -> bool`:
  `all_users(root) and enabled and registered(root) and other_reader() is None`, in quest'ordine (fuori
  dall'installazione per tutti gli utenti non si legge nemmeno il registro).
- `ease_of_access.notify(on: bool, write: Callable[[int], None] = _write_temp, press: Callable[[], None] = _press_win_u) -> None`:
  scrive `ON` o `OFF` (DWORD, valore `AT_NAME` in `HKCU\TEMP_KEY`), poi preme Win+U con `SendInput` (giù
  Win, giù U, su U, su Win), come `easeOfAccess.notify` di NVDA. Un errore si scrive nel diario e basta.
- Supervisore:
  - `Supervisor.secure_notified: bool`;
  - in `run`, dopo l'avvio dei processi, un thread `"desktop-protetto"`: se
    `ease_of_access.wanted(aggiorna._root(), read("reader.secure_desktop"))`, `notify(True)`,
    `secure_notified = True` e `secure_settings.request_copy(read, i18n.current_language())`; un esito diverso da
    `impostazioni_copiate` va nel diario, non a voce;
  - in `close`: se `secure_notified`, `notify(False)` prima di mandare «esci»;
  - in `_message`, `t == "impostazioni_cambiate"`: se `"reader.secure_desktop"` è tra le chiavi, rilegge le
    impostazioni e avvisa acceso o spento; se una delle chiavi è in `secure_settings.KEYS` e `secure_notified`, chiede
    la copia dopo `COPY_DELAY = 5.0` secondi senza altri cambi (un solo thread; ogni cambio rimanda).
- `channel.Hub._forward`: un messaggio `"a": "tutti"` con `t == "impostazioni_cambiate"` va anche a
  `on_message` (il supervisore); gli altri `tutti` restano come sono.
- `Reader.change_setting`: dopo il messaggio all'interfaccia, lo stesso
  `{"t": "impostazioni_cambiate", "a": "supervisore", "chiavi": [key]}` (la velocità e il volume dai tasti).

**Passi:**

- [ ] **Passo 1.** In `tests/test_ease_of_access.py` scrivi:
  - `test_wanted_matrix`: vero solo con tutto vero; con `all_users` falso, `registered` (una finta che
    solleva) non viene chiamata; `other_reader` che dà `"NVDA"` o `"JAWS"` → falso;
  - `test_registered_only_for_this_install`: `StartExe` di un'altra cartella → falso; `None` → falso; lo stesso
    percorso con maiuscole diverse → vero;
  - `test_notify_writes_then_presses`: `notify(True)` chiama `write(3)` poi `press()`; `notify(False)`
    `write(2)` poi `press()`;
  - `test_supervisor_notifies_on_start_and_off_at_close`: con un `Supervisor([])` e `ease_of_access` e
    `request_copy` finti, il thread dell'avvio chiama `notify(True)` e `request_copy` una volta; `close()`
    chiama `notify(False)`; con `wanted` falso nessuna delle due;
  - `test_copy_asked_once_after_a_burst_of_changes`: tre `impostazioni_cambiate` con `reader.rate` a 1 s l'una
    dall'altra (orologio finto) → una sola `request_copy`, 5 s dopo l'ultima; un cambio di `web.reread_after` →
    nessuna.
- [ ] **Passo 2.** Esegui `python -m pytest tests/test_ease_of_access.py -v`. Atteso: FALLISCONO. (Se `supervisor`
  non si importa sul Mac, le due prove del supervisore vanno in `tests/test_ease_of_access_windows.py`.)
- [ ] **Passo 3.** Scrivi `ease_of_access.py`, l'impostazione, i collegamenti nel supervisore, nel canale e nel
  lettore; le frasi nel `.po`.
- [ ] **Passo 4.** In `tests/test_ease_of_access_windows.py` scrivi `test_write_temp_value_round_trip`: scrive 2 in
  `AccessibilityTemp` sotto un nome di prova (`grillo_prova`, passato a `_write_temp`), lo rilegge e lo toglie.
  Non si preme Win+U nelle prove automatiche (lo si guarda nel Compito 11).
- [ ] **Passo 5.** Esegui tutte le prove sul Mac e su elitedesk. Atteso: PASSANO, compresi
  `tests/test_settings_window_windows.py` e `tests/test_no_untranslated.py`.
- [ ] **Passo 6.** Committa: `feat: the user's Grillo tells Windows it reads the secure desktop`.

### Task 6 (Compito 6): il Grillo dell'utente durante la richiesta

**File:**

- Modifica: `grillo/reader.py` (`_JOBS`, `main`, il nuovo `_secure_desktop`), `grillo/key_guard.py`
  (`Guard.check`)
- Prove: `tests/test_secure_handover_windows.py`, `tests/test_secure_desktop.py` (aggiunta)

**Interfacce prodotte:**

- Il lavoro `"desktop_protetto": "_secure_desktop"` in `_JOBS`.
- `Reader._secure_desktop(on: bool) -> None`:
  - con `on` vero: se c'è `self.bars`, `self.bars.stop()`, `self.bars = None`, `self.braille.connect(None)` e
    `self._bar_released = True`; nessuna frase;
  - con `on` falso: se `_bar_released` e `read("braille.enabled")`, un nuovo `braille_hid.Finder` con gli
    stessi argomenti di `__init__` (che ritenta da sé, come per una barra staccata e riattaccata); poi
    `self._window = 0`, `self._last_element = None` e `self._look_again()`: il focus si dice come dopo un cambio
    di finestra.
- In `reader.main` (il lettore dell'utente, non quello sicuro): se `install_mode.all_users()`,
  `read("reader.secure_desktop")` ed `ease_of_access.registered(settings.ROOT)`,
  `desktop.DesktopWatch(lambda on: reader._q.put(("desktop_protetto", on))).start()`. Con NVDA o JAWS aperti non si
  avvisa Windows (Compito 5) e la barra si cede lo stesso: è il caso raro, e la copia non partirà.
- `key_guard.Guard.check`: se `desktop.secure_in_front()`, `self._counts.clear()` e `return False` prima di
  ogni confronto: la finestra di tre controlli non scavalca mai il desktop protetto. Vale per ogni installazione
  (fuori dal desktop protetto non cambia niente).

**Passi:**

- [ ] **Passo 1.** In `tests/test_secure_handover_windows.py` scrivi, con `Reader.for_tests`, una barra finta e un
  `Finder` finto (sostituito in `braille_hid`):
  - `test_bar_released_and_taken_back`: `_secure_desktop(True)` chiama `stop()` sul cercatore e
    `connect(None)`; `_secure_desktop(False)` crea un cercatore nuovo una volta; con `braille.enabled` falso non ne
    crea;
  - `test_return_from_secure_desktop_announces_focus`: con `_focus_now` che dà un pulsante «OK» uguale all'ultimo
    detto, dopo `_secure_desktop(False)` la voce finta dice «OK»;
  - `test_guard_quiet_on_secure_desktop`: un `Guard` costruito con `__new__` e tasti finti con
    `detached()` sempre vero; con `desktop.secure_in_front` vero, quattro `check()` non chiamano
    `keys.restore()` e lasciano `_counts` vuoto; con `secure_in_front` falso e il primo piano normale,
    `restore()` si chiama come oggi.
- [ ] **Passo 2.** Esegui su elitedesk. Atteso: FALLISCONO.
- [ ] **Passo 3.** Scrivi le modifiche.
- [ ] **Passo 4.** Esegui tutte le prove su elitedesk e sul Mac. Atteso: PASSANO, comprese
  `tests/test_braille_bar_windows.py` e `tests/test_robustness_windows.py`.
- [ ] **Passo 5.** Committa: `feat: hand the braille display over during Windows prompts`.

### Task 7 (Compito 7): il lanciatore `grillo_protetto.exe`

**File:**

- Crea: `nativo/protetto/grillo_protetto.c`, `nativo/protetto/protetto.manifest` (`asInvoker`,
  `uiAccess="false"`), `nativo/protetto/compila.ps1`, `nativo/protetto/LEGGIMI.md`
- Crea, compilato: `nativo/grillo_protetto.exe` (uno solo: senza `uiAccess` non serve il gemello di prova)
- Modifica: `tools/create_package.py:566` (lo copia in `python\`), `tools/package_check.py`
  (`SECURE_LAUNCHER = "grillo_protetto.exe"`, `package_problem`), `grillo/apply_pending.py:98`
  (`GRILLO_NAMES` con `grillo_protetto.exe`: un aggiornamento non scambia le cartelle sotto una copia che legge
  una richiesta)
- Prove: `tests/test_secure_launcher_windows.py`, `tests/test_tools_release_and_bench.py` (aggiunte)

**Cosa fa il programma, nell'ordine** (il modello è `nativo/lettore/grillo_lettore.c`; si riusa il codice dei
punti uguali):

1. `SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS)` e `AddDllDirectory` per la sua cartella e
   `..\nativo`, come il lettore.
2. **Prima di tutto il resto:** il token del processo è SYSTEM (`GetTokenInformation(TokenUser)` +
   `IsWellKnownSid(WinLocalSystemSid)`), altrimenti esce con **130**; il desktop di input si chiama `Winlogon`
   (`OpenInputDesktop(0, FALSE, DESKTOP_READOBJECTS)` + `GetUserObjectInformationW(UOI_NAME)`, confronto
   `_wcsicmp`), altrimenti esce con **131**. Nessun file scritto, nessuna finestra, nessun suono: è la strada di
   ogni avvio nella sessione dell'utente.
3. Ambiente chiuso come `close_environment` del lettore, ma con `GRILLO` vuoto e `KEEP` ridotto a
   `COMPUTERNAME`, `NUMBER_OF_PROCESSORS`, `OS`, `PROCESSOR_ARCHITECTURE`, `PROCESSOR_IDENTIFIER`,
   `PROCESSOR_LEVEL`, `PROCESSOR_REVISION`; `SystemRoot`, `windir`, `SystemDrive`, `COMSPEC`, `PATH`,
   `PATHEXT` e le cartelle protette ricalcolate come nel lettore (le cartelle dell'utente le rifà Python,
   Compito 1).
4. La cartella corrente diventa quella dell'installazione; `python312.dll` si carica con il percorso completo.
5. `Py_Main` con `-I -X utf8 -c STARTUP`, dove `STARTUP` mette in testa a `sys.path` la cartella
   dell'installazione, imposta `sys.argv = ['grillo', '--secure-desktop']` ed esegue
   `runpy.run_module('grillo', run_name='__main__', alter_sys=True)`.
6. Ignora i propri argomenti (`StartParams` compreso). Codici suoi: 130, 131, e 120–123 con lo stesso significato
   del lettore; altrimenti quello di Python.

Si compila con MSVC (Visual Studio 2022 Build Tools) come `nativo/lettore/compila.ps1`: `/MT /Brepro`,
`/SUBSYSTEM:WINDOWS`, `/MANIFESTUAC:NO`, `/MANIFESTINPUT` del suo manifest, più `advapi32.lib` e `user32.lib`.
Su elitedesk i Build Tools ci sono se il lettore è stato compilato lì il 2026-12-13; altrimenti si chiede all'utente
prima di installarli. Il `LEGGIMI.md` dice cosa fa, i codici, come si compila e lo SHA-256 del risultato.

**Passi:**

- [ ] **Passo 1.** In `tests/test_tools_release_and_bench.py` aggiungi `test_package_without_the_secure_launcher_is_refused`
  (la cartella finta delle prove esistenti senza `python\grillo_protetto.exe` → `package_problem` lo nomina) e
  aggiorna l'aiutante delle prove esistenti perché metta anche questo file.
- [ ] **Passo 2.** In `tests/test_secure_launcher_windows.py` scrivi, con `grillo_protetto.exe` copiato in
  `tmp_path/"python"` accanto alla `python312.dll` del `.venv` (come fa `tests/test_launcher_windows.py`) e un `grillo/` finto il cui `__main__.py`
  scrive un file:
  - `test_launcher_exits_outside_system`: lanciato dalla prova (non SYSTEM) esce con 130 entro 1 s e il file del
    finto `grillo` non nasce;
  - `test_launcher_as_system_off_winlogon`, solo con `GRILLO_PROVA_SYSTEM=1` (serve il sì dell'utente: crea e
    toglie un'attività una tantum come SYSTEM): esce con 131 e il file non nasce;
  - `test_launcher_has_no_ui_access_and_no_elevation_request`: il manifest incorporato dice `asInvoker` e
    `uiAccess="false"`.
- [ ] **Passo 3.** Esegui su elitedesk. Atteso: FALLISCONO.
- [ ] **Passo 4.** Scrivi il programma, il manifest, `compila.ps1` e `LEGGIMI.md`; compila due volte e controlla che
  lo SHA-256 sia lo stesso; aggiorna `create_package.py`, `package_check.py` e `GRILLO_NAMES`.
- [ ] **Passo 5.** Esegui le prove su elitedesk (con `GRILLO_PROVA_SYSTEM=1` solo dopo il sì, poi controlla che
  l'attività di prova non ci sia più) e sul Mac. Atteso: PASSANO.
- [ ] **Passo 6.** Committa (`git add nativo/protetto nativo/grillo_protetto.exe tools/create_package.py tools/package_check.py grillo/apply_pending.py tests/test_secure_launcher_windows.py tests/test_tools_release_and_bench.py`):
  `feat: grillo_protetto.exe, the secure desktop launcher`.

### Task 8 (Compito 8): l'installatore

**File:**

- Modifica: `installatore/grillo.iss` (`[Registry]` nuova, `CurUninstallStepChanged`), `installatore/sistema.ps1`
  (`$Sotto` e il commento in testa)
- Prove: `tests/test_installer.py` (aggiunte), `tests/test_installer_windows.py` (aggiunte)

**Comportamento:**

- Solo per tutti gli utenti (`Check: IsAdminInstallMode`), `Root: HKLM64`,
  `Subkey: "SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo"`, `Flags: uninsdeletekey`
  sulla prima riga, con i valori:

  | Valore | Tipo | Dato |
  |---|---|---|
  | `ApplicationName` | string | `Grillo` |
  | `Description` | string | `Grillo screen reader` |
  | `Profile` | string | `<HCIModel><Accommodation type="severe vision" /></HCIModel>` (come NVDA) |
  | `SimpleProfile` | string | `screenreader` |
  | `ATExe` | string | `grillo_protetto.exe` |
  | `StartExe` | string | `{app}\python\grillo_protetto.exe` |
  | `StartParams` | string | `--secure-desktop` (il lanciatore lo ignora; serve a chi legge il registro) |
  | `TerminateOnDesktopSwitch` | dword | `0` (esce da sé, Compito 3) |

- `sistema.ps1`: `$Sotto = @('stato', 'stato\esiti', 'stato\lavoro', 'stato\protetto')`, con le stesse DACL
  (solo SYSTEM e amministratori). Niente altro cambia nello script.
- Disinstallazione per tutti gli utenti: la chiave va via con `uninsdeletekey`; in `CurUninstallStepChanged`
  (`usUninstall`) si toglie anche il valore `grillo` di `HKCU\Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp`
  di chi disinstalla (`RegDeleteValue`). `stato\protetto` va via con `stato` (`sistema.ps1 -Azione Togli`).
- Per l'utente: nessuna riga nuova.

**Passi:**

- [ ] **Passo 1.** In `tests/test_installer.py` scrivi:
  - `test_the_at_key_only_for_all_users`: ogni riga di `[Registry]` con `ATs\grillo` ha `Root: HKLM64` e
    `Check: IsAdminInstallMode`, e insieme danno esattamente gli otto valori della tabella, con `uninsdeletekey`;
  - `test_the_at_starts_the_secure_launcher_of_its_folder`: `StartExe` è `{app}\python\grillo_protetto.exe` e
    `ATExe` il suo nome;
  - `test_the_protected_folder_has_the_task_dacls`: `stato\protetto` è in `$Sotto`;
  - `test_the_uninstall_removes_the_temp_value`: il codice di disinstallazione chiama `RegDeleteValue` su HKCU con
    `AccessibilityTemp` e `grillo`.
- [ ] **Passo 2.** In `tests/test_installer_windows.py` (solo con `GRILLO_PROVA_INSTALLATORE=1`) estendi l'installazione
  silenziosa per tutti gli utenti: la chiave `ATs\grillo` c'è con gli otto valori, `stato\protetto` ha le DACL
  dell'attività; dopo la disinstallazione la chiave e `stato` non ci sono più.
- [ ] **Passo 3.** Esegui `python -m pytest tests/test_installer.py -v`. Atteso: FALLISCONO.
- [ ] **Passo 4.** Scrivi le modifiche.
- [ ] **Passo 5.** Esegui le prove sul Mac. Costruisci l'installatore (`tools/create_installer.py`) e, **con il sì
  dell'utente**, esegui `tests/test_installer_windows.py` su elitedesk; poi disinstalla e verifica che non restino la
  chiave, `%PROGRAMDATA%\Grillo\stato` e il valore in `AccessibilityTemp`. Atteso: PASSANO.
- [ ] **Passo 6.** Committa: `feat: the all-users installer registers Grillo for the secure desktop`.

### Task 9 (Compito 9): documenti

**File:**

- Modifica:
  - `docs/reader.md` e `docs/it/lettore.md`: sezione «Windows prompts (User Account Control)» / «Richieste del
    Controllo account utente»: cosa si legge, i comandi che ci sono (l'elenco `SECURE_DESKTOP` in parole), cosa non
    c'è (assistente, OCR, comandi che agiscono, i tasti di sistema e la scrittura dalla barra), che serve l'installazione
    per tutti gli utenti, che le impostazioni arrivano da sole, l'impostazione per spegnerla, che con NVDA o JAWS aperti
    legge l'altro lettore;
  - `docs/installer.md` e `docs/it/installatore.md`: la chiave `ATs\grillo`, `grillo_protetto.exe`,
    `stato\protetto`, la disinstallazione, che chi ha già l'installazione per tutti gli utenti deve rieseguire
    l'installatore; tolto il non-obiettivo sul desktop protetto, lasciando la schermata di blocco e di accesso;
  - `docs/faq.md`: la risposta su schermata di blocco e UAC;
  - `docs/compat-contracts.md`: sezione 15 con i nomi fissi dei vincoli globali (stessa forma della 14: nome,
    dove è definito, chi lo legge e lo scrive, perché), la riga di `reader.secure_desktop` in 7.A, l'azione e l'esito
    nuovi in 14.9 (rimando alla 15), il formato di `<SID>.json` (un oggetto JSON con tutte e sole le chiavi di
    `secure_settings.KEYS`, scritto e letto solo da SYSTEM).
- Prova: `tests/test_readme.py`, `tests/test_check_words.py`, `tests/test_readme_links.py`

**Passi:**

- [ ] **Passo 1.** Scrivi le modifiche, in inglese e in italiano, con i testi presi dal design (Obiettivi, Non obiettivi,
  sezioni 2–5, «Chi ha già l'installazione») e dai risultati della prova. Parole semplici, niente nomi di funzioni nei
  documenti per le persone.
- [ ] **Passo 2.** Esegui `python -m pytest tests/test_readme.py tests/test_check_words.py tests/test_readme_links.py -v`.
  Atteso: PASSANO.
- [ ] **Passo 3.** Committa: `docs: reading Windows prompts on the secure desktop`.

### Task 10 (Compito 10): le prove di tutto su Windows

- [ ] **Passo 1.** Su elitedesk, tutte le prove: `C:\Tests\grillo\.venv\Scripts\python -m pytest -q tests` in
  `C:\Tests\grillo\desktop-protetto`. Atteso: nessun fallimento nuovo rispetto a `main`.
- [ ] **Passo 2.** Sul Mac, `python tools/publish_release.py` in prova (senza pubblicare) o la sua prova in
  `tests/test_tools_release_and_bench.py`: con `nativo/grillo_protetto.exe` nuovo la `BASE` deve salire; alza
  `BASE` in `grillo/version.py` se il controllo lo chiede.
- [ ] **Passo 3.** Committa, se è cambiato qualcosa: `build: raise BASE for the secure desktop launcher`.

### Task 11 (Compito 11): prova dal vivo con una richiesta UAC vera (con il permesso dell'utente)

- [ ] **Passo 1.** Chiedi all'utente il sì per installare per tutti gli utenti su elitedesk. Serve una sessione grafica
  aperta di un amministratore. Segui [[prove-windows-su-elitedesk]] e [[prove-lettore-su-reborn]] (tasti iniettati,
  primo piano). Sul desktop protetto i tasti iniettati non arrivano: le prove di tastiera lì le fa una persona allo
  schermo, o si usa `Invoke` di UI Automation solo per chiudere la richiesta.
- [ ] **Passo 2.** Installa con `/ALLUSERS`, avvia Grillo, apri una richiesta con
  `Start-Process cmd -Verb RunAs` dalla sessione dell'utente e controlla, dal registro
  `stato\protetto\reader.log` e dall'ascolto:
  - la prima parola entro 3 secondi; titolo, programma, editore e «No, pulsante»;
  - Tab, frecce, Alt+S/Alt+N, Invio ed Esc: **Sì**, **No** ed **Esc** in tre richieste diverse; dopo ognuna la copia
    non c'è più (`Get-Process grillo_protetto` vuoto entro 1 s) e il Grillo dell'utente ridice il focus;
  - nessun avvio visibile nella sessione dell'utente sul desktop `Default` (la copia esce con 130/131);
  - **Win+U non apre Impostazioni**: con lo schermo guardato (screenshot dalla sessione) all'avvio di Grillo e alla sua
    chiusura. Se si apre, ci si ferma e si torna dall'utente (domanda aperta della prova);
  - nel registro non c'è nessuna parola della richiesta.
- [ ] **Passo 3.** Gli altri casi:
  - Grillo dell'utente chiuso normalmente → sulla richiesta non parte niente;
  - `reader.secure_desktop` spento → non parte niente; riacceso → parte;
  - velocità cambiata con Grillo+Ctrl+freccia → la richiesta successiva usa la nuova velocità senza richieste UAC;
  - barra braille: **su elitedesk non c'è una barra**, quindi si prova solo che la cessione e la ripresa non
    rompono niente (diario: barra cercata di nuovo dopo la richiesta); la prova con una barra vera resta aperta e va
    scritta nel rapporto.
- [ ] **Passo 4.** Disinstalla e verifica la pulizia: nessuna chiave `ATs\grillo`, nessun valore in
  `AccessibilityTemp`, niente `%PROGRAMDATA%\Grillo\stato`. Scrivi l'esito in un rapporto in `reports/`.
- [ ] **Passo 5.** Restano aperti, da scrivere nel rapporto e non da fare qui: una barra braille vera, Windows 11,
  l'account standard con la password di un amministratore, il tempo di Piper su un PC lento.
