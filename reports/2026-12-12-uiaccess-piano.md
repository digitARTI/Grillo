# Grillo legge le app da amministratore (`uiAccess`): piano di lavoro

> **Per chi esegue (agenti):** SOTTO-SKILL OBBLIGATORIA: usare superpowers:subagent-driven-development
> (consigliata) o superpowers:executing-plans per eseguire il piano un compito alla volta. I passi usano le
> caselle (`- [ ]`) per segnare l'avanzamento.

**Obiettivo:** nell'installazione per tutti gli utenti, su un account amministratore, il nucleo di Grillo parte con
`uiAccess`: legge le app avviate come amministratore e ne riceve i tasti, senza aprire varchi ai programmi
normali.

**Architettura:**

- Un lanciatore C firmato sul PC (`grillo_lettore.exe`) avvia solo `grillo --core`, con un Python isolato.
- Supervisore, interfaccia e assistente restano processi normali.
- Il nucleo filtra i comandi dal canale quando un'app da amministratore è in primo piano.
- Aggiornamenti e modelli del nucleo passano da un'attività pianificata di sistema che verifica da sé le firme.
- L'installazione per utente resta com'è.

**Tecnologie:** Python 3.12 (ctypes, stdlib), C con MinGW (MSYS2), Inno Setup 6.7.1, PowerShell 5 (firma
locale), Task Scheduler.

**Design:** [reports/2026-12-12-uiaccess-design.md](2026-12-12-uiaccess-design.md), approvato il 2026-12-12.
Ricerca e prova: [reports/2026-12-10-uiaccess-app-amministratore.md](2026-12-10-uiaccess-app-amministratore.md).
Chi esegue legge entrambi.

## Vincoli globali

- **Lingua del codice:** msgid in inglese, italiano in `grillo/locale/it/LC_MESSAGES/grillo.po`; nomi nel codice in
  inglese. Le opzioni nuove da riga di comando sono in inglese (`--apply-pending`); non servono alias italiani,
  perché non esisteva una versione italiana.
- **Nomi fissi per sempre** (da aggiungere a `docs/compat-contracts.md`):
  - il soggetto `CN=Grillo (firma locale di questo PC)`;
  - la chiave `HKLM\Software\Grillo`, valore `CertificatoLocale`;
  - l'attività `\Grillo\Aggiorna`;
  - le cartelle `%PROGRAMDATA%\Grillo\arrivo` e `%PROGRAMDATA%\Grillo\stato`;
  - il file `nativo\grillo_lettore.exe` (nell'installazione: `python\grillo_lettore.exe`);
  - il segno `all-users.json` nella cartella dell'installazione.
- **Aggiornamenti senza binari:** niente `.exe`, `.dll` o `.pyd` (regola di `docs/updates.md`). Il lanciatore
  arriva solo con l'installatore completo, quindi `nativo/` cambia la `BASE` (`tools/publish_release.py`,
  `NEEDS_BASE`).
- **`avvio.py`** importa solo la libreria standard, prima di aver sistemato `grillo\`.
- **L'installazione per utente** (`%LOCALAPPDATA%\Grillo`) deve funzionare dopo ogni compito, senza
  cambiamenti visibili.
- **Prove `*_windows.py`:** si lanciano su **elitedesk** via SSH, in `C:\Tests\grillo\uiaccess` (una sola cartella,
  svuotata a ogni prova), con l'ambiente `C:\Tests\grillo\.venv`. L'archivio si fa con
  `COPYFILE_DISABLE=1 git ls-files | tar -czf … -T -` e il `.tgz` si cancella dopo l'estrazione.
- **Modifiche di sicurezza su elitedesk:** certificati tra le radici, scritture in `Program Files`, attività di
  sistema. Si chiede ogni volta all'utente e si aspetta il suo sì. Alla fine si pulisce.
- **Il primo piano «da amministratore»:** se non si sa (`None`), si tratta come da amministratore. In caso di
  dubbio si chiude.
- **Frase di ripiego**, detta una sola volta per sessione: «I can't read apps started as administrator.»
  (italiano: «Non posso leggere le app avviate come amministratore.»).
- **Frase del comando rifiutato:** «In apps started as administrator, give this command from the keyboard.»
  (italiano: «Nelle app da amministratore questo comando si dà dalla tastiera.»).

## Punti da guardare nella revisione

1. **Programmi normali che si fingono l'assistente.** Un `comando` mandato sul canale con un'app da amministratore
   in primo piano non deve generare nessun tasto o clic. È provato nel Compito 3
   (`test_channel_command_refused_when_elevated_foreground`) e dal vivo nel Compito 11.
2. **Il lanciatore non parte**: firma tolta da un antivirus, Windows 11 24H2, file mancante. La persona deve
   sentire comunque la voce e la frase di ripiego. È provato nel Compito 6
   (`test_falls_back_when_launcher_fails`, `test_falls_back_when_core_lacks_ui_access`).
3. **Una DLL cercata nel `PATH` dell'utente** viene caricata nel processo con il permesso. Il lanciatore deve
   togliere il `PATH` dalla ricerca delle DLL. È provato nel Compito 5 (`test_launcher_ignores_user_path_dll`).
4. **Un file manomesso nella cartella d'arrivo**: firma sbagliata, zip diverso, versione più vecchia, binari dentro,
   collegamenti verso altre cartelle. È provato nel Compito 7 (`test_apply_rejects_*`).
5. **Un aggiornamento mentre un altro utente ha Grillo aperto**: l'attività non deve scambiare le cartelle. È
   provato nel Compito 7 (`test_apply_waits_when_running_elsewhere`).

---

### Task 1 (Compito 1): modo d'installazione, permesso e primo piano

**File:**

- Crea: `grillo/elevation.py`, `grillo/install_mode.py`
- Modifica: `grillo/key_guard.py:72-115`, che usa `elevation`
- Prove: `tests/test_install_mode.py`, `tests/test_elevation_windows.py`

**Interfacce prodotte:**

- `install_mode.MARKER = "all-users.json"`
- `install_mode.all_users(root: Path = ROOT) -> bool`: vero se il segno `root / MARKER` esiste.
- `install_mode.data_dir(root: Path = ROOT) -> Path`: restituisce `root` se non è per tutti gli utenti, altrimenti
  `%LOCALAPPDATA%\Grillo`, creandola se manca.
- `install_mode.state_dir(root: Path = ROOT) -> Path`: restituisce `root / "aggiornamenti"` se non è per tutti gli
  utenti, altrimenti `%PROGRAMDATA%\Grillo\stato`.
- `install_mode.inbox_dir() -> Path`: restituisce `%PROGRAMDATA%\Grillo\arrivo`.
- `elevation.process_elevated(handle) -> bool | None`: è `key_guard._elevated` spostato qui.
- `elevation.has_ui_access() -> bool`: legge `TokenUIAccess` (classe 26) del processo stesso; `False` fuori da
  Windows; il risultato si tiene in memoria.
- `elevation.foreground_elevated() -> bool | None`: dice se la finestra in primo piano è di un processo elevato;
  `None` se non si sa.

**Passi:**

- [ ] **Passo 1.** In `tests/test_install_mode.py` scrivi le prove, con `tmp_path` e `monkeypatch` su
  `LOCALAPPDATA` e `PROGRAMDATA`:
  - `test_per_user_when_no_marker`: senza segno, `all_users` è falso, `data_dir(root) == root` e
    `state_dir(root) == root / "aggiornamenti"`;
  - `test_all_users_with_marker`: con il segno, `data_dir` è `LOCALAPPDATA/Grillo` e `state_dir` è
    `PROGRAMDATA/Grillo/stato`.
- [ ] **Passo 2.** Esegui `.venv/bin/python -m pytest -q tests/test_install_mode.py`. Atteso: FALLISCE, perché il
  modulo non c'è.
- [ ] **Passo 3.** Scrivi `install_mode.py` (solo stdlib e `settings.ROOT`) ed `elevation.py` (ctypes, caricato
  solo su Windows, come `key_guard.py`). `key_guard.normal_foreground()` diventa: vero se il processo è elevato
  **oppure** `elevation.has_ui_access()`; altrimenti `foreground_elevated() is False`.
- [ ] **Passo 4.** In `tests/test_elevation_windows.py` scrivi:
  - `test_has_ui_access_false_for_normal_python`;
  - `test_foreground_elevated_returns_bool_or_none`.
- [ ] **Passo 5.** Esegui le prove su macOS e su elitedesk (`… -m pytest -q tests`). Atteso: tutto PASSA, comprese
  quelle già esistenti di `key_guard`.
- [ ] **Passo 6.** Committa: `feat: install mode and uiAccess detection`.

### Task 2 (Compito 2): i dati per utente fuori dalla cartella dell'installazione

**File:**

- Modifica:
  - `grillo/memory.py:28` (`DIR`);
  - `grillo/__main__.py:514-538` (diari);
  - `grillo/agent.py:94-95` (diario);
  - `grillo/overlay.py:616` (`overlay.ini`);
  - `grillo/config.py:39` (aggiungi `whisper_dir`);
  - `grillo/stt.py:92`.
- Prova: `tests/test_install_mode.py` (aggiunte)

**Interfacce:**

- Usa: `install_mode.data_dir()`.
- Produce: `CONFIG.whisper_dir: Path`, cioè `data_dir() / "modelli" / "whisper"` quando l'installazione è per
  tutti gli utenti, altrimenti `models_dir / "whisper"` come oggi.

**Passi:**

- [ ] **Passo 1.** Scrivi `test_user_paths_follow_data_dir`. Con il segno presente, `memory.DIR`, la cartella dei
  diari (una nuova funzione `grillo.__main__.logs_dir() -> Path`) e `CONFIG.whisper_dir` stanno sotto
  `LOCALAPPDATA/Grillo`. Senza il segno, sotto `root` come oggi. Ricarica i moduli con `importlib.reload` dopo il
  `monkeypatch`.
- [ ] **Passo 2.** Eseguila. Atteso: FALLISCE.
- [ ] **Passo 3.** Sostituisci ogni `ROOT / "logs"`, `ROOT / "memoria"` e `ROOT / "overlay.ini"` con
  `data_dir() / …`. `stt.py` usa `CONFIG.whisper_dir`. Nient'altro si sposta: `modelli\kokoro` e `modelli\piper`
  restano nell'installazione.
- [ ] **Passo 4.** Esegui tutte le prove su macOS e su elitedesk. Atteso: PASSANO.
- [ ] **Passo 5.** Controlla in `grillo/settings.py` (elenco delle impostazioni e criteri), `grillo/config.py` e
  `.env` che nessuna impostazione o variabile `GRILLO_*` indichi un programma, una libreria, un modulo o un modello
  da caricare (design, sezione 5). Per ciascuna trovata aggiungi un ramo «ignorata se `elevation.has_ui_access()`»
  e una prova in `tests/test_settings.py`. Se non ce n'è nessuna, scrivilo nel messaggio del commit.
- [ ] **Passo 6.** Committa: `feat: per-user data outside an all-users install folder`.

### Task 3 (Compito 3): il nucleo filtra i comandi dal canale

**File:**

- Crea: `grillo/command_gate.py`
- Modifica:
  - `grillo/reader.py:1580-1600` (`_channel`);
  - i punti che generano input mentre esegue un comando: `reader.py:875`, `reader.py:1287`, `review.py:312`,
    `screen.py:686`.
- Prove: `tests/test_command_gate.py`, `tests/test_commands_windows.py` (aggiunta)

**Interfacce prodotte:**

- `command_gate.ACTING: frozenset[str]` e `command_gate.READING: frozenset[str]`: insieme coprono tutti gli id di
  `commands.COMMANDS`.
- `command_gate.allowed(name: str, ui_access: bool, foreground_elevated: Callable[[], bool | None]) -> bool`: falso
  solo se `ui_access` è vero, `name` è in `ACTING` e `foreground_elevated()` non è `False`.
- `command_gate.from_channel`: un `contextvars.ContextVar[bool]`, vero mentre si esegue un comando arrivato dal
  canale.
- `command_gate.input_allowed() -> bool`: falso se `from_channel` è vero, il nucleo ha il permesso e il primo piano
  non è `False`.

**La regola per classificare** un comando, da applicare leggendo il suo metodo in `reader.py`: va in `ACTING` se
chiama, anche indirettamente:

- `keybd_event`, `SendInput` o `mouse_event`;
- `SetFocus`, `Invoke`, `DoDefaultAction`, `SetValue` o `Select` di UI Automation;
- un incolla dagli appunti.

Punto di partenza da verificare: `object_activate`, `find`, `find_next`, `find_previous`, `change_mode`,
`rotor_up`, `rotor_down`, `touchpad_mode`. `close` e `talk_to_assistant` restano esclusi come oggi.

**Passi:**

- [ ] **Passo 1.** In `tests/test_command_gate.py` scrivi:
  - `test_every_command_is_classified`: l'unione `ACTING | READING` è uguale all'insieme degli id di
    `COMMANDS.values()`, e l'intersezione è vuota;
  - `test_allowed_matrix`: per `ui_access=False` è sempre vero; per un comando `ACTING` con primo piano elevato è
    falso, con primo piano `None` è falso, con primo piano non elevato è vero; un comando `READING` è sempre
    vero;
  - `test_input_allowed_outside_channel`: fuori dal canale è vero anche con permesso e primo piano elevato.
- [ ] **Passo 2.** Eseguile. Atteso: FALLISCONO.
- [ ] **Passo 3.** Scrivi `command_gate.py`. In `Reader._channel`, prima di `getattr(self, …)()`:
  - se il comando non è permesso, `self.voice.say(...)` dice la frase del comando rifiutato (vincoli globali), una
    sola volta per comando;
  - altrimenti esegui il comando dentro `from_channel.set(True)` / `reset`.

  Ogni punto che genera input esce senza fare niente se `not command_gate.input_allowed()`.
- [ ] **Passo 4.** In `tests/test_commands_windows.py` aggiungi
  `test_channel_command_refused_when_elevated_foreground`. Con un lettore per le prove (`Reader.per_prove`),
  `has_ui_access` forzato a vero e `foreground_elevated` forzato a vero, un messaggio `comando` con
  `object_activate` non chiama `keybd_event` né `mouse_event` (sostituiti con dei finti) e dice la frase. Con
  `read_focus`, invece, parla come sempre.
- [ ] **Passo 5.** Aggiungi le due frasi al `.po` italiano. Esegui tutte le prove su macOS e su elitedesk. Atteso:
  PASSANO, compresi `test_no_untranslated` e `test_string_lookups`.
- [ ] **Passo 6.** Committa: `feat: channel commands cannot drive admin windows`.

### Task 4 (Compito 4): la guardia del nucleo bloccato dentro il nucleo

**File:**

- Modifica: `grillo/core.py` (classe `Core`), `grillo/reader.py:505-515` (dove nasce il «vivo»)
- Prova: `tests/test_reader_crash.py` (aggiunte)

**Interfacce prodotte:**

- `Core.watchdog(stuck_after: float = 30.0, clock: Callable[[], float] = time.monotonic, terminate: Callable[[], None] = _terminate_self, every: float = 1.0) -> threading.Thread`.
- `Reader.last_alive: float`: il `time.monotonic()` dell'ultimo giro del thread del lettore, aggiornato dove oggi
  si manda «vivo».

**Passi:**

- [ ] **Passo 1.** Scrivi:
  - `test_watchdog_terminates_when_reader_stuck`: con un orologio finto, `last_alive` fermo e l'orologio avanti di
    31 s, `terminate` viene chiamata una volta;
  - `test_watchdog_quiet_when_alive`: se `last_alive` avanza, `terminate` non viene mai chiamata.
- [ ] **Passo 2.** Eseguile. Atteso: FALLISCONO.
- [ ] **Passo 3.** Scrivi `watchdog`: prima scrive nel diario, poi chiama `terminate()`, che apre la stessa via di
  `close(from_outside=True)`, cioè `TerminateProcess` su se stesso. `Core.__init__` lo avvia solo se
  `elevation.has_ui_access()`. Per il nucleo senza permesso resta il controllo del supervisore.
- [ ] **Passo 4.** Esegui le prove. Atteso: PASSANO.
- [ ] **Passo 5.** Committa: `feat: the core stops itself when stuck, for uiAccess`.

### Task 5 (Compito 5): il lanciatore `grillo_lettore.exe`

**File:**

- Crea:
  - `nativo/lettore/grillo_lettore.c`;
  - `nativo/lettore/uiaccess.manifest` e `nativo/lettore/prova.manifest`, uguali ma con `uiAccess="false"`;
  - `nativo/lettore/compila.ps1` e `nativo/lettore/LEGGIMI.md`.
- Crea, compilati: `nativo/grillo_lettore.exe` e `nativo/grillo_lettore_prova.exe`. Il secondo è solo per le prove
  e non va nel pacchetto.
- Modifica: `tools/create_package.py:505-510`, che copia `grillo_lettore.exe` in `python\`.
- Prova: `tests/test_launcher_windows.py`

**Cosa fa il programma, nell'ordine:**

1. `SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS)`, poi `AddDllDirectory` per la propria cartella e
   per `..\nativo`. Così il `PATH` non conta più per le DLL.
2. Toglie dall'ambiente del processo tutte le variabili `PYTHON*` e `QT_*`. È una scelta del piano rispetto
   all'«elenco chiuso di `GRILLO_*`» del design: le variabili di sistema (`SystemRoot`, `TEMP`...) servono.
   Quelle che potrebbero far caricare codice sono escluse qui, con la ricerca delle DLL al punto 1 e il controllo
   delle impostazioni del Compito 2.
3. Carica `python312.dll` con il percorso completo della propria cartella.
4. Chiama `Py_Main` con `-I -X utf8 -c "<avvio>"`. `<avvio>` mette in testa a `sys.path` solo la cartella padre
   (quella dell'installazione), imposta `sys.argv = ["grillo", "--core"]` ed esegue `runpy.run_module("grillo", run_name="__main__", alter_sys=True)`.
5. Ignora i propri argomenti e restituisce il codice di uscita di Python.

Si compila con MinGW come `nativo/nvdactl/compila.ps1`, sul PC Windows dove c'è MSYS2. Su elitedesk MSYS2 non c'è:
o si installa (si chiede all'utente), o si compila altrove e si committa il risultato.

**Passi:**

- [ ] **Passo 1.** In `tests/test_launcher_windows.py` scrivi le prove, che usano `grillo_lettore_prova.exe`
  copiato in `tmp_path/python/` accanto a una copia (o a un collegamento) della `python312.dll` del `.venv`:
  - `test_launcher_runs_core_flag`: con `GRILLO_CHANNEL` vuoto il nucleo esce subito; il diario dice che il
    processo è partito come `--core`;
  - `test_launcher_ignores_arguments`: con `--settings` sulla riga di comando, il ruolo resta il nucleo;
  - `test_launcher_ignores_pythonpath`: una cartella con un falso `grillo/__init__.py` messa in `PYTHONPATH` non
    viene caricata;
  - `test_launcher_ignores_user_path_dll`: una DLL finta con il nome di una DLL che il nucleo carica per nome
    (`liblouis.dll`), messa in una cartella in testa al `PATH`, non viene caricata. Lo si vede da un file che la
    sua `DllMain` scriverebbe.
- [ ] **Passo 2.** Eseguile su elitedesk. Atteso: FALLISCONO, perché l'eseguibile non c'è.
- [ ] **Passo 3.** Scrivi il programma, i manifest e `compila.ps1`, e compila.
- [ ] **Passo 4.** Esegui le prove su elitedesk. Atteso: PASSANO.
- [ ] **Passo 5.** Committa: `feat: grillo_lettore.exe, the uiAccess launcher of the core`.

### Task 6 (Compito 6): il supervisore avvia il nucleo con il permesso, o ripiega

**File:**

- Crea: `grillo/core_launch.py`
- Modifica:
  - `grillo/supervisor.py:116-135` (`_command`, `start`);
  - `grillo/supervisor.py:180-240` e `:326` (le `kill()`);
  - `grillo/core.py:36-39` (`ready_flag` manda `ui_access`).
- Prove: `tests/test_core_launch.py`, `tests/test_supervisor_windows.py`

**Interfacce:**

- Usa: `install_mode.all_users`, `elevation.has_ui_access`.
- Produce:
  - `core_launch.launcher_path(root: Path = ROOT) -> Path | None`: restituisce `root / "python" / "grillo_lettore.exe"`
    solo se l'installazione è per tutti gli utenti e il file esiste.
  - `core_launch.shell_start(exe: Path, cwd: Path, env: dict[str, str]) -> ShellProcess`: chiama `ShellExecuteExW`
    con `SEE_MASK_NOCLOSEPROCESS`, il percorso lungo (`GetLongPathNameW`) e `lpParameters` vuoto. Imposta `env` in
    `os.environ` per il tempo della chiamata.
  - `ShellProcess`: ha `pid`, `poll() -> int | None`, `wait(timeout)` e `kill()`. `kill()` è solo un tentativo:
    ignora «accesso negato».
  - Il messaggio `pronto` diventa `{"t": "pronto", "a": "supervisore", "ui_access": bool}`.
  - `Supervisor.ui_access_failed: bool`: resta vero per tutta la vita del supervisore.

**Passi:**

- [ ] **Passo 1.** In `tests/test_core_launch.py` scrivi le prove, con `shell_start` e `Popen` sostituiti da finti:
  - `test_uses_launcher_when_all_users`;
  - `test_per_user_uses_popen`;
  - `test_falls_back_when_launcher_fails`: `shell_start` solleva `OSError`; parte `Popen` e la frase di ripiego
    va una sola volta all'interfaccia e al nucleo;
  - `test_falls_back_when_core_lacks_ui_access`: arriva `pronto` con `ui_access: False` dal nucleo avviato con il
    lanciatore; quel nucleo viene chiuso con «esci», ne parte uno con `Popen`, e ai riavvii successivi della stessa
    sessione si usa sempre `Popen`.
- [ ] **Passo 2.** Eseguile. Atteso: FALLISCONO.
- [ ] **Passo 3.** Scrivi `core_launch.py` e collegalo a `Supervisor.start("nucleo")`. Ogni `f.process.kill()`
  diventa `self._stop(f)`: prima «esci» sul canale, poi `kill()` come tentativo. Il controllo `STUCK_AFTER` del
  supervisore salta i nuclei con il permesso, perché la loro guardia è quella del Compito 4.
- [ ] **Passo 4.** **Verifica da fare con il permesso dell'utente** (certificato di prova e `Program Files` su
  elitedesk): se `ShellExecuteEx` passa al processo l'ambiente del chiamante (`GRILLO_CHANNEL`). Se non lo passa,
  scegli un'altra via per la chiave e registrala in questo compito. Poi `test_supervisor_windows.py::test_core_with_ui_access`:
  il nucleo risponde `ui_access: True` e un `Stop-Process` da livello medio fallisce.
- [ ] **Passo 5.** Esegui tutte le prove. Atteso: PASSANO.
- [ ] **Passo 6.** Committa: `feat: the supervisor starts the core with uiAccess, or falls back`.

### Task 7 (Compito 7): l'attività di sistema per aggiornamenti e modelli

**File:**

- Crea: `grillo/apply_pending.py` (la parte che gira come SYSTEM) e `grillo/system_task.py` (la parte del
  supervisore).
- Modifica:
  - `grillo/aggiorna.py:299` (`_cart` usa `install_mode.state_dir`);
  - `grillo/installa_passi.py` (`--apply-pending`);
  - `grillo/updater.py` (quando l'installazione è per tutti gli utenti, usa `system_task`);
  - `grillo/download_voices.py` (idem);
  - `avvio.py`: con `all-users.json` non applica e non torna indietro, legge solo lo stato e dice il messaggio.
    Il segno lo legge da sé, perché il file usa solo la stdlib.
- Prove: `tests/test_apply_pending.py`, `tests/test_avvio_language.py` (aggiunte)

**Interfacce:**

- Usa:
  - `aggiorna.verify_manifest`, `aggiorna.check_zip`, `aggiorna.prepare`, `aggiorna.applica`, `aggiorna._go_back`;
  - `install_mode.inbox_dir`, `install_mode.state_dir`;
  - il catalogo delle voci e `modelli.sha256` del codice installato.
- Produce:
  - `apply_pending.run(root: Path, inbox: Path, state: Path, keys: tuple[str, ...], running_elsewhere: Callable[[], bool]) -> dict`:
    restituisce l'esito che scrive anche in `state / "esito.json"`.
  - La richiesta sta in `inbox / "richiesta.json"`:
    - `{"azione": "applica", "versione": str}` (accanto: zip, json e sig);
    - `{"azione": "torna_indietro"}`;
    - `{"azione": "voce", "nome": str}` (accanto: i due file).
  - `system_task.request(action: dict, files: list[Path], timeout: float = 120.0) -> dict`: copia i file in
    `inbox`, avvia `\Grillo\Aggiorna` e aspetta `esito.json`.

**Regole di `run`, da provare una a una:**

1. Copia tutto da `inbox` a `state / "lavoro"` senza seguire collegamenti, poi lavora solo sulla copia.
2. Rifiuta se `running_elsewhere()` è vero: `{"esito": "occupato"}`.
3. Per `applica`:
   - verifica Ed25519 con le chiavi del codice installato;
   - controlla SHA-256 e dimensione dello zip, la `BASE`, i pacchetti minimi, e che lo zip non contenga binari;
   - rifiuta una versione minore o uguale a quella installata;
   - poi applica come `aggiorna.applica`.
4. Per `torna_indietro`: solo se esiste `root / "grillo.vecchia"`, un solo passo, e segna la versione come
   scartata.
5. Per `voce`: lo SHA-256 viene dal catalogo installato (Piper) o da `modelli.sha256` (Kokoro), mai dalla cartella
   d'arrivo.
6. Dopo un'applicazione riuscita prepara i `.pyc` (`compileall` su `grillo\`), perché Python non può scrivere
   in `Program Files`.
7. Alla fine svuota `inbox`.

**Passi:**

- [ ] **Passo 1.** In `tests/test_apply_pending.py` scrivi le prove, con cartelle in `tmp_path` e una coppia di
  chiavi di prova come nelle prove esistenti di `aggiorna`:
  - `test_apply_ok`;
  - `test_apply_rejects_bad_signature`;
  - `test_apply_rejects_changed_zip`;
  - `test_apply_rejects_older_version`;
  - `test_apply_rejects_binaries`;
  - `test_apply_rejects_symlink_in_inbox`;
  - `test_apply_waits_when_running_elsewhere`;
  - `test_rollback_one_step_only`;
  - `test_voice_hash_from_catalog_not_inbox`.
- [ ] **Passo 2.** Eseguile. Atteso: FALLISCONO.
- [ ] **Passo 3.** Scrivi `apply_pending.py`, `system_task.py` (con `schtasks /run /tn \Grillo\Aggiorna`) e
  `installa_passi --apply-pending --folder`. `running_elsewhere` nella versione vera elenca i processi di tutte le
  sessioni il cui eseguibile sta sotto `root`.
- [ ] **Passo 4.** Collega `updater.py` e `download_voices.py`: se `all_users()`, invece di scrivere chiamano
  `system_task.request`. I messaggi a voce restano quelli di oggi. Aggiungi a `test_avvio_language.py`
  `test_avvio_does_not_write_when_all_users`.
- [ ] **Passo 5.** Esegui tutte le prove su macOS e su elitedesk. Atteso: PASSANO.
- [ ] **Passo 6.** Committa: `feat: system task applies verified updates for all-users installs`.

### Task 8 (Compito 8): l'installatore per tutti gli utenti

**File:**

- Modifica: `installatore/grillo.iss`, `installatore/voce.iss` (le nuove frasi in inglese e italiano)
- Crea:
  - `installatore/firma_locale.ps1`, dallo script `prepara.ps1` della prova, senza le attività di prova;
  - `installatore/aggiorna_attivita.xml`: l'attività `\Grillo\Aggiorna`, come SYSTEM, senza attivatori, con
    `<SecurityDescriptor>` che permette lettura ed esecuzione a Authenticated Users e tutto a SYSTEM e
    Administrators.
- Prova: `tests/test_installer_windows.py`

**Comportamento, dal design (sezioni 1, 2, 8, 10):**

- `PrivilegesRequired=lowest` resta, con `PrivilegesRequiredOverridesAllowed=commandline`.
- **In `InitializeSetup`:** se non è già per tutti gli utenti, non è silenzioso, non c'è `/CURRENTUSER` e l'utente
  è nel gruppo Administrators (anche con token diviso), allora:
  1. la voce annuncia la richiesta, con una frase nuova in `voce.iss`;
  2. l'installatore si rilancia con `ShellExecute` «runas» e `/ALLUSERS`, più gli stessi parametri;
  3. se il rilancio riesce, questa istanza esce;
  4. se fallisce o viene rifiutato, si prosegue per l'utente e la voce dice la frase di ripiego.
- **Per tutti gli utenti:**
  - `DefaultDirName={autopf}\Grillo`;
  - `{group}` comune;
  - avvio all'accesso e desktop solo per l'utente che installa;
  - si scrive `all-users.json`;
  - dopo la copia, `firma_locale.ps1` fa i passi 1–6 della sezione 2 del design. Se fallisce, si continua lo
    stesso e lo si scrive nel diario dell'installazione;
  - si registra l'attività con `schtasks /create /xml`;
  - si creano `%PROGRAMDATA%\Grillo\arrivo` (scrivibile da Authenticated Users) e `stato` (solo SYSTEM e
    Administrators).
- **Se trova un'installazione per utente dello stesso utente:**
  - copia le voci Piper mancanti;
  - toglie `grillo`, `python`, `modelli`, `nativo`, `avvio.py` e `unins*`;
  - toglie la voce di disinstallazione in HKCU e i collegamenti per utente;
  - **lascia** `memoria`, `logs`, `overlay.ini` e `aggiornamenti`.
- **Disinstallazione per tutti gli utenti:** toglie l'attività, la radice indicata da `CertificatoLocale`,
  `HKLM\Software\Grillo`, `%PROGRAMDATA%\Grillo\arrivo` e `stato`.

**Passi:**

- [ ] **Passo 1.** In `tests/test_installer_windows.py` scrivi le prove, che girano solo con
  `GRILLO_PROVA_INSTALLATORE=1` e su un PC dove l'utente ha dato il permesso:
  - `test_silent_install_all_users`: con `/VERYSILENT /ALLUSERS` controlla i file, il segno, la firma valida di
    `grillo_lettore.exe`, che la chiave privata non ci sia, la radice in `LocalMachine\Root`, l'attività e le ACL
    delle due cartelle;
  - `test_silent_uninstall_all_users_cleans_everything`;
  - `test_silent_install_stays_per_user`: con `/VERYSILENT` senza `/ALLUSERS` niente elevazione, e
    l'installazione resta per utente come oggi.
- [ ] **Passo 2.** Costruisci l'installatore (`tools/create_installer.py`) e, **con il sì dell'utente**, esegui le
  prove su elitedesk. Atteso: FALLISCONO.
- [ ] **Passo 3.** Scrivi le modifiche a `grillo.iss`, `voce.iss`, `firma_locale.ps1` e `aggiorna_attivita.xml`.
- [ ] **Passo 4.** Esegui le prove su elitedesk. Atteso: PASSANO. Poi pulisci: disinstallazione e verifica che non
  resti la radice.
- [ ] **Passo 5.** Committa: `feat: all-users installer with local uiAccess signature`.

### Task 9 (Compito 9): documenti

**File:**

- Modifica:
  - `docs/reader.md` e `docs/it/lettore.md:314`;
  - `docs/installer.md` e `docs/it/installatore.md` (tolto il non-obiettivo «nessun installatore per tutti gli
    utenti»);
  - `docs/updates.md` e `docs/it/aggiornamenti.md`;
  - `docs/compat-contracts.md`, con i nomi fissi dei vincoli globali;
  - `docs/assistant.md` e `docs/it/assistente.md`: il testo delle finestre da amministratore può arrivare al
    modello.

**Passi:**

- [ ] **Passo 1.** Scrivi le modifiche, in inglese e in italiano, con i testi presi dal design: sezioni 9 e 5,
  e «Non obiettivi». Spiega in parole semplici la radice aggiunta al PC, perché serve e come si toglie.
- [ ] **Passo 2.** Esegui `.venv/bin/python -m pytest -q tests/test_readme.py tests/test_check_words.py`. Atteso:
  PASSANO.
- [ ] **Passo 3.** Committa: `docs: reading apps started as administrator`.

### Task 10 (Compito 10): le prove di tutto su Windows

- [ ] **Passo 1.** Su elitedesk, tutte le prove: `C:\Tests\grillo\.venv\Scripts\python -m pytest -q tests`. Atteso:
  nessun fallimento nuovo rispetto a `main`.
- [ ] **Passo 2.** Aggiungi in `tools/publish_release.py` il controllo che il pacchetto contenga
  `python\grillo_lettore.exe` e **non** `grillo_lettore_prova.exe`. La prova va in
  `tests/test_tools_release_and_bench.py`.
- [ ] **Passo 3.** Committa: `build: package carries the launcher, not its test twin`.

### Task 11 (Compito 11): prova dal vivo (con il permesso dell'utente)

- [ ] **Passo 1.** Chiedi all'utente il sì per installare per tutti gli utenti su elitedesk. Serve una sessione
  grafica aperta.
- [ ] **Passo 2.** Installa con `/ALLUSERS`. Seguendo [[prove-lettore-su-reborn]] (tasti iniettati, primo piano),
  apri Gestione attività come amministratore e verifica che:
  - Grillo legga il focus e i nomi della scheda Prestazioni;
  - Grillo+Tab funzioni in Gestione attività;
  - un `comando` `object_activate` mandato sul canale da un processo medio con la chiave del canale venga rifiutato
    con la frase;
  - un aggiornamento finto firmato con la chiave di prova passi dall'attività senza richieste di Windows.
- [ ] **Passo 3.** Disinstalla, verifica la pulizia (nessuna radice, nessuna attività, niente
  `%PROGRAMDATA%\Grillo\arrivo`) e scrivi l'esito nel rapporto.
- [ ] **Passo 4.** Restano aperti, da scrivere nel rapporto e non da fare qui: Windows 11 24H2 (percorso corto),
  un antivirus diverso da Defender, un account standard.
