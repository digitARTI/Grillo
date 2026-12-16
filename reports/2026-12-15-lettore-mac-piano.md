# Lettore di Grillo su Mac, fasi 0 e 1: piano di lavoro

> **Per chi esegue:** usare superpowers:subagent-driven-development (consigliato) o superpowers:executing-plans,
> un compito alla volta. I passi hanno le caselle (`- [ ]`) per seguirli.

**Obiettivo:** mettere la rete di sicurezza del Mac, fare le tre verifiche della fase 0 e rendere il lettore
(`grillo/reader.py` e i moduli che usa) caricabile sul Mac senza cambiare nulla su Windows.

**Architettura:** i moduli del lettore caricano le librerie di Windows solo su Windows (`sys.platform == "win32"`);
le chiamate dirette a Windows in `reader.py` passano da poche funzioni che sul Mac usano `grillo/desktop.py`.
Sul Mac la rete di sicurezza (`grillo/mac/safety.py` e `grillo/mac/guardian.py`) rimette Bloc Maiusc e
VoiceOver come prima se il lettore muore. Le verifiche sono script usa e getta: il loro esito va nel disegno.

**Tecnologie:** Python 3.12, PyObjC (ApplicationServices, Quartz, Cocoa), `hidutil`, `osascript`, pytest.

**Disegno:** `reports/2026-12-15-lettore-mac-design.md` (approvato il 15/12/2026). Le fasi 2-5 avranno un piano
loro, scritto dopo l'esito delle verifiche.

## Vincoli generali

- Su Windows il comportamento non cambia: prove Windows su elitedesk (oggi 2108 passate, 17 saltate) a fine compito
  5 e 6; nessuna prova Windows diventa più debole.
- CI solo in locale: niente GitHub Actions. Prove Mac con il venv `macvenv` (`python -m pytest tests -q`).
- Tasto Grillo sul Mac: Bloc Maiusc, rimappato con `hidutil` su F18 finché Grillo è acceso.
- Prove dal vivo sul Mac: lanciate da Terminale (`open -a Terminal file.command`); un pilota scrive solo dopo aver
  verificato che il fuoco sia dove deve; il ripristino automatico è attivo in ogni prova che tocca tastiera o VoiceOver.
- Codice e commenti in inglese, testi per l'utente tradotti con `_()` (cataloghi con `tools/i18n.py`, Babel 2.19).
- Commit firmati con `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; ramo nuovo da `main`.

## Cosa controllare (non coperto dalle prove dei compiti, ma probabile)

1. Il lettore muore senza chiudere (kill -9, crash di Python): Bloc Maiusc deve tornare normale e VoiceOver
   riaccendersi entro pochi secondi → prova in Compito 2 (`test_guardian_restores_when_the_reader_dies`).
2. L'utente ha già sue mappature `hidutil` (Karabiner o a mano): Grillo aggiunge e toglie solo la sua →
   prova in Compito 1 (`test_remap_keeps_the_other_mappings`).
3. Il lettore si blocca ma il processo resta vivo: il guardiano guarda il battito, non solo il processo →
   prova in Compito 2 (`test_guardian_restores_when_the_heartbeat_stops`).
4. Un modulo carica di nuovo una libreria di Windows all'avvio (regressione futura): una prova sul Mac carica
   tutti i moduli del lettore → Compito 5 (`test_reader_modules_load_on_every_system`).
5. Una prova Windows che sostituiva `reader.user32` smette di controllare qualcosa: le prove Windows restano
   uguali, salvo `test_reader_chart.py` che passa alla nuova funzione → Compito 6.

---

### Compito 1: Bloc Maiusc e VoiceOver si accendono e si rimettono (`grillo/mac/safety.py`)

**File:**
- Crea: `grillo/mac/safety.py`
- Prova: `tests/test_mac_safety.py` (solo macOS: `pytestmark = pytest.mark.skipif(sys.platform != "darwin", ...)`)

**Interfacce:**
- Produce:
  - `CAPS_LOCK = 0x700000039`, `F18 = 0x70000006D` (usage HID)
  - `remap_caps_lock(on: bool) -> None`: legge `hidutil property --get UserKeyMapping`, aggiunge o toglie solo la
    coppia Bloc Maiusc → F18, scrive con `hidutil property --set`.
  - `caps_lock_remapped() -> bool`
  - `voiceover_running() -> bool` (processo `VoiceOver`)
  - `voiceover(on: bool) -> None`: acceso con `open -b com.apple.VoiceOver`, spento con
    `osascript -e 'tell application "VoiceOver" to quit'`.
  - `restore() -> None`: `remap_caps_lock(False)` e, se VoiceOver era acceso prima di Grillo o se il lettore è morto,
    `voiceover(True)`. Non solleva mai: registra gli errori.
- Tutti i comandi esterni passano da `_run(args: list[str]) -> str` (una funzione sola, sostituita nelle prove).

- [ ] **Passo 1: le prove che falliscono**

```python
def test_remap_adds_only_grillo_s_pair(runs):
    runs.answer(["hidutil", "property", "--get", "UserKeyMapping"], "(null)")
    safety.remap_caps_lock(True)
    assert runs.last_set() == [{"HIDKeyboardModifierMappingSrc": 0x700000039, "HIDKeyboardModifierMappingDst": 0x70000006D}]

def test_remap_keeps_the_other_mappings(runs):
    other = {"HIDKeyboardModifierMappingSrc": 0x700000064, "HIDKeyboardModifierMappingDst": 0x700000035}
    runs.answer_get([other, GRILLO_PAIR])
    safety.remap_caps_lock(False)
    assert runs.last_set() == [other]

def test_restore_never_raises(runs):
    runs.fail_everything()
    safety.restore()   # nessuna eccezione
```

`runs` è una fixture del file che sostituisce `safety._run`, registra i comandi e restituisce le risposte date.

- [ ] **Passo 2:** `python -m pytest tests/test_mac_safety.py -q` → FAIL (modulo mancante).
- [ ] **Passo 3:** scrivere `grillo/mac/safety.py` con le interfacce sopra. L'output di `hidutil --get` è nel formato
  plist di NSArray: leggerlo con un'espressione per le coppie `Src`/`Dst` (numeri decimali); `(null)` = nessuna.
- [ ] **Passo 4:** stesse prove → PASS. Poi una prova a mano da Terminale: `remap_caps_lock(True)`, premere Bloc
  Maiusc (la spia non si accende), `remap_caps_lock(False)` (torna normale). Annotare l'esito.
- [ ] **Passo 5:** commit `feat(mac): caps lock remap and VoiceOver switch for the reader's safety net`.

### Compito 2: il guardiano (`grillo/mac/guardian.py`)

**File:**
- Crea: `grillo/mac/guardian.py` (eseguibile come `python -m grillo.mac.guardian`)
- Prova: `tests/test_mac_guardian.py` (solo macOS)

**Interfacce:**
- Consuma: `safety.restore()`.
- Produce:
  - `watch(pid: int, heartbeat: Path, timeout: float = 5.0, every: float = 0.5, restore=safety.restore) -> str`:
    gira finché il processo `pid` vive e il file `heartbeat` è stato toccato da meno di `timeout` secondi; se il
    file contiene `bye` il lettore è uscito bene e ritorna `"bye"` senza ripristinare; altrimenti chiama `restore()`
    e ritorna `"dead"` o `"silent"`.
  - `beat(heartbeat: Path) -> None` e `bye(heartbeat: Path) -> None`: per chi è guardato.
  - `start(heartbeat: Path) -> subprocess.Popen`: avvia il guardiano staccato (`start_new_session=True`) per il
    processo corrente.

- [ ] **Passo 1: le prove che falliscono**

```python
def test_guardian_restores_when_the_reader_dies(tmp_path):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
    hb = tmp_path / "hb"; guardian.beat(hb)
    calls = []
    assert guardian.watch(p.pid, hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "dead"
    assert calls == [1]

def test_guardian_restores_when_the_heartbeat_stops(tmp_path):
    hb = tmp_path / "hb"; guardian.beat(hb)
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=0.2, every=0.05, restore=lambda: calls.append(1)) == "silent"
    assert calls == [1]

def test_a_clean_exit_restores_nothing_more(tmp_path):
    hb = tmp_path / "hb"; guardian.bye(hb)
    calls = []
    assert guardian.watch(os.getpid(), hb, timeout=5, every=0.05, restore=lambda: calls.append(1)) == "bye"
    assert calls == []
```

- [ ] **Passo 2:** prove → FAIL. **Passo 3:** scrivere il modulo (con `main()` che legge `--pid`, `--heartbeat`,
  `--timeout`). **Passo 4:** prove → PASS.
- [ ] **Passo 5:** commit `feat(mac): a guardian that puts the keyboard and VoiceOver back if the reader dies`.

### Compito 3: verifica (a), dal tasto alla voce con `AXObserver` (usa e getta)

**File:** solo nello scratchpad (`spike_fuoco.py`, `spike_fuoco.command`); l'esito va nel disegno, sezione nuova
«Esito della fase 0».

- [ ] **Passo 1:** script che, con la rete di sicurezza attiva (`guardian.start` + `beat`), osserva con `AXObserver`
  l'app in primo piano (`kAXFocusedUIElementChangedNotification`, run loop sul thread principale) e misura il
  tempo tra il tasto (event tap in sola lettura) e la notifica, e tra la notifica e la scheda pronta (nome, ruolo).
- [ ] **Passo 2:** lanciarlo da Terminale; muovere il fuoco con Tab e frecce in Finder, TextEdit e Safari con un pilota
  che manda tasti solo se l'app attesa è in primo piano (`AXFrontmost`). 20 misure per app.
- [ ] **Passo 3:** annotare mediana e massimo. **Riuscita:** dal tasto alla scheda sotto 50 ms di mediana nelle tre
  app (il budget della voce su Windows è 100 ms). Se no, fermarsi e riportare al proprietario.

### Compito 4: verifiche (b) e (c), Bloc Maiusc come tasto Grillo e Safari senza VoiceOver (usa e getta)

**File:** solo scratchpad; esito nel disegno.

- [ ] **Passo 1 (b):** con `remap_caps_lock(True)` e il guardiano attivo, un event tap che vede F18 giù/su come tasto
  Grillo, lo «mangia», e riconosce Bloc Maiusc+T; due pressioni entro 0,5 s cambiano il blocco maiuscole con
  `IOHIDSetModifierLockState` (IOKit via PyObjC o ctypes). **Riuscita:** la spia non cambia con una pressione,
  cambia con due; nessun carattere arriva all'app con Bloc Maiusc+T; alla chiusura la tastiera è normale.
- [ ] **Passo 2 (c):** con VoiceOver spento, in Safari su tre pagine (una semplice, Wikipedia, una app web grande),
  chiedere `AXFocusedUIElement` dell'app, trovare l'`AXWebArea`, contare titoli e link con
  `AXUIElementsForSearchPredicate` e misurarne il tempo. **Riuscita:** il fuoco si legge (nessun -25238) e i titoli
  si trovano sotto 1 s sulla pagina grande.
- [ ] **Passo 3:** se (b) fallisce, chiedere al proprietario il tasto di riserva; se (c) fallisce, riportare prima
  della fase 3. Scrivere gli esiti nel disegno.

### Compito 5: i moduli del lettore si caricano sul Mac

**File:**
- Modifica: `grillo/keys.py`, `grillo/key_guard.py`, `grillo/events.py`, `grillo/speech.py`, `grillo/web.py`,
  `grillo/page.py`, `grillo/understand.py`, `grillo/review.py`, `grillo/touchpad.py`, `grillo/labels.py`,
  `grillo/commands.py`, `grillo/app_modules/programs.py`, `grillo/reader.py` (solo le righe di caricamento)
- Prova: `tests/test_reader_loads.py` (gira ovunque)

**Interfacce:**
- Produce: in ogni modulo `WINDOWS = sys.platform == "win32"`; le librerie (`ctypes.WinDLL`, `WINFUNCTYPE`,
  `comtypes`, `win32*`) e le strutture che le usano si creano solo se `WINDOWS` (es.
  `user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None`). Le funzioni restano dove sono:
  su Windows identiche, sul Mac non chiamate finché una fase non le porta. Nessun nome pubblico cambia.

- [ ] **Passo 1: la prova che fallisce**

```python
READER_MODULES = ["keys", "key_guard", "events", "speech", "web", "page", "understand", "review", "touchpad",
                  "labels", "commands", "app_modules.programs", "reader"]

@pytest.mark.parametrize("name", READER_MODULES)
def test_reader_modules_load_on_every_system(name):
    importlib.import_module(f"grillo.{name}")
```

- [ ] **Passo 2:** sul Mac → FAIL per tutti i 13 (oggi: `WinDLL`/`WINFUNCTYPE` mancanti).
- [ ] **Passo 3:** proteggere i caricamenti, modulo per modulo, nell'ordine della lista (le dipendenze prima).
- [ ] **Passo 4:** sul Mac → 13 PASS; tutta la suite Mac passa (oggi 1343) e nessuna prova prima saltata ora
  fallisce. Se qualche file di prova prima saltato ora gira e fallisce perché presuppone Windows, aggiungere al suo
  inizio lo skip per i non-Windows, come gli altri `*_windows.py`.
- [ ] **Passo 5:** prove Windows su elitedesk (`estrai.ps1`, `prove.ps1`) → stesse 2108 passate.
- [ ] **Passo 6:** commit `refactor: the reader's modules load on macOS too`.

### Compito 6: le chiamate dirette a Windows di `reader.py` passano da funzioni di piattaforma

**File:**
- Modifica: `grillo/reader.py` (≈40 righe: `GetForegroundWindow`, `_title`, `_window_pid`, `front_processes`,
  `_idle_ms`, `_primary_button_down`, `keybd_event`, `SetCursorPos`, `reader_present`, mutex in `main`)
- Modifica: `grillo/desktop.py` (aggiungere `idle_ms()`, `primary_button_down()`, `move_mouse(x, y)`)
- Modifica: `tests/test_reader_chart.py` (sostituisce `reader._foreground` invece di `reader.user32`)
- Prova: `tests/test_reader_platform.py` (gira ovunque)

**Interfacce:**
- Consuma: `desktop.foreground()`, `desktop.title()`, `desktop.pid()` (esistono).
- Produce in `reader.py`: `_foreground() -> int` (su Windows `user32.GetForegroundWindow()`, così le prove Windows
  che sostituiscono `reader.user32` restano valide; sul Mac `desktop.foreground()`), `_title(w)`, `_window_pid(w)`,
  `front_processes()`, `_idle_ms()`, `_primary_button_down()` con la stessa regola. `reader_present` e il mutex
  restano solo Windows (sul Mac il processo unico è il file di blocco di `__main__._instance_lock`).
- Produce in `desktop.py`: `idle_ms() -> int` (Mac: `CGEventSourceSecondsSinceLastEventType`),
  `primary_button_down() -> bool` (Mac: `CGEventSourceButtonState`), `move_mouse(x: int, y: int) -> None`.

- [ ] **Passo 1: le prove che falliscono**

```python
def test_the_reader_asks_the_platform_for_the_window_in_front(monkeypatch):
    monkeypatch.setattr(reader, "_foreground", lambda: 42)
    monkeypatch.setattr(reader, "_title", lambda w: f"window {w}")
    voice = FakeVoice()                     # la voce finta già usata dalle prove del lettore
    reader.Reader.for_tests(voice).read_title()
    assert "window 42" in voice.said

@pytest.mark.skipif(sys.platform != "darwin", reason="macOS")
def test_on_the_mac_the_window_comes_from_desktop(monkeypatch):
    monkeypatch.setattr(reader.desktop, "foreground", lambda: 7)
    assert reader._foreground() == 7
```

- [ ] **Passo 2:** → FAIL. **Passo 3:** sostituire le chiamate dirette con le funzioni sopra; su Windows ognuna fa
  esattamente la chiamata di oggi. **Passo 4:** → PASS; suite Mac intera; `test_reader_chart.py` gira sul Mac.
- [ ] **Passo 5:** prove Windows su elitedesk → stesse 2108 passate.
- [ ] **Passo 6:** commit `refactor: the reader asks the platform for windows, mouse and idle time`; PR con le prove
  Mac e Windows nel testo.
