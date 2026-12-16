# Lettore di Grillo su Mac, fase 2: piano di lavoro

> **Per chi esegue:** usare superpowers:subagent-driven-development, un compito alla volta (`- [ ]` per seguire i passi).

**Obiettivo:** il primo lettore Mac usabile: `python -m grillo --reader` su macOS parla il fuoco, l'eco dei tasti,
il testo nei campi, i menu, i dialoghi e gli annunci delle app, con i comandi Grillo di base, al posto di VoiceOver.

**Architettura:** `reader.py` resta uno solo. Sotto, sul Mac, un motore nuovo: `grillo/mac/events.py` (schede degli
elementi, testo, segnali con `AXObserver`, annunci) e `grillo/mac/keys.py` (event tap con la stessa interfaccia di
`keys.Keys`). `grillo/platform.py` sceglie il motore. La voce (`speech.py`) parla sul Mac con Piper e, come
riserva, con le voci di Apple.

**Tecnologie:** Python 3.12, PyObjC (ApplicationServices, Quartz, AppKit, AVFoundation), sounddevice (CoreAudio),
Piper.

**Disegno:** `reports/2026-12-15-lettore-mac-design.md` (approvato; sezioni «Il disegno» 2-5 e «Esito della fase 0»).

## Vincoli globali

- Su Windows il comportamento non cambia: ogni compito che tocca `reader.py`, `speech.py` o moduli comuni passa
  le prove Windows su elitedesk (base attuale: 2122 passate, 46 saltate) senza indebolirne nessuna.
- Le schede degli elementi sul Mac hanno le stesse chiavi di `events.describe` su Windows (`nome`, `tipo`,
  `tipo_locale`, `rect`, `abilitato`, `password`, `aiuto`, `classe`, `hwnd`, `pid`, `ha_valore`, `valore`,
  `sola_lettura`, `ha_spunta`, `spunta`, `ha_espansione`, `espansione`, `ha_selezione`, `selezionato`,
  `ha_intervallo`, `intervallo`, `posizione`, `quanti`, `rid`, `id_auto`), con i valori nella stessa forma
  (`tipo` = numero di UI Automation, `spunta` 0/1/2, `espansione` 0/1/2/3, `rect` = (x, y, larghezza, altezza)).
- I comandi arrivano al lettore con i codici tasto di Windows (`keys.VK`); le lettere e i simboli seguono il
  carattere stampato sul tasto nella tastiera attiva, i tasti speciali (frecce, Tab, Invio, Esc, F1-F12, Canc,
  Inizio, Fine, Pag su/giù) la loro posizione. Cmd conta come il tasto Windows (passa all'app, mai un comando).
  Opzione conta come Alt.
- Tasto Grillo sul Mac: Bloc Maiusc rimappato su F18 (codice tasto 79) con `grillo.mac.safety.remap_caps_lock`.
  Due pressioni entro `keys.DOUBLE` (0,5 s) cambiano davvero il blocco maiuscole con IOKit (connessione aperta una
  volta sola, non nel callback per ogni pressione).
- Ogni domanda a un'app ha un tempo massimo (`AXUIElementSetMessagingTimeout` sull'elemento di sistema e su ogni
  app, più l'esecutore con attesa massima come `events._Asker`): un'app ferma non ferma il lettore.
- Il guardiano (`grillo.mac.guardian`) è sempre acceso mentre il lettore gira; alla chiusura normale il thread
  del battito si ferma **prima** di `guardian.bye`.
- Prove dal vivo: un pilota manda tasti solo dopo aver verificato con `AXFrontmost` che l'app attesa sia davanti
  e che la finestra con il fuoco sia una che ha aperto lui; mai testo o Invio altrove. Ripristino automatico acceso.
- Codice e commenti in inglese, testi per l'utente con `_()` e traduzione italiana in
  `grillo/locale/it/LC_MESSAGES/grillo.po` (`tools/i18n.py update/compile/check`).
- Prove sul Mac: `macvenv/bin/python -m pytest tests -q -p no:cacheprovider` (base attuale: 1414 passate).

## Da tenere d'occhio in revisione

1. **Un'app che non risponde** (il fuoco chiesto a un'app bloccata): il lettore deve continuare a sentire i tasti e
   a parlare; la domanda viene abbandonata dopo il tempo massimo. Prova nel Task 3.
2. **Notifiche spurie** (Finder: `AXSelectedTextChanged` da un'`AXTextArea` nascosta senza nome; Safari: raffica
   sull'`AXWebArea`): il lettore non deve dire cose vuote né ripetere. Prova nel Task 4.
3. **Cambio di app** (Cmd+Tab, clic sul Dock): l'osservatore passa alla nuova app e il fuoco nuovo viene detto. Prova
   nel Task 4.
4. **Campo password** (input sicuro acceso): niente eco dei caratteri, e Grillo dice «campo protetto» una volta. Prova
   nel Task 2.
5. **Chiusura e morte del lettore**: chiusura normale → Bloc Maiusc com'era, nessun ripristino del guardiano;
   lettore ucciso → il guardiano rimette tutto. Prova nel Task 6.

---

### Task 1: la voce sul Mac (`grillo/speech.py`)

**File:**
- Modifica: `grillo/speech.py` (avvio della voce, uscita audio, `error_signal`)
- Crea: `grillo/mac/apple_voice.py`
- Prove: `tests/test_speech_mac.py`

**Interfacce:**
- Produce: `Speaker` funziona sul Mac con la stessa interfaccia (`say`, `silence`, `speak`, `spoken`, `engine`).
  `speaker.engine` vale `"piper"` o `"apple"`.
- Produce: `apple_voice.synthesize(text: str, rate: int, hz: int) -> np.ndarray` (int16 mono a `hz`) e
  `apple_voice.voice_name() -> str`.

- [ ] **Passo 1: prove che falliscono** in `tests/test_speech_mac.py` (solo macOS):
  - `test_the_mac_voice_starts_without_windows`: con `reader.engine = "piper"` e Piper sostituito da un finto che
    rende 0,1 s di silenzio, `Speaker(mute=True)` diventa pronto, `engine == "piper"`, e `say("ciao")` finisce in
    `spoken` entro 2 s.
  - `test_without_piper_the_apple_voice_speaks`: Piper che non si carica → `engine == "apple"` e
    `apple_voice.synthesize` (finto) viene chiamata con il testo.
  - `test_apple_voice_gives_int16_audio`: `apple_voice.synthesize("prova", 0, 22050)` vera (salta se
    AVFoundation manca) rende un array `int16` non vuoto.
- [ ] **Passo 2:** eseguirle: falliscono (SAPI/`win32com` sul Mac).
- [ ] **Passo 3:** in `speech.py` la parte SAPI/OneCore (scelta delle voci, `win32com`, `SpMemoryStream`) gira solo
  su Windows; sul Mac l'uscita è lo stream predefinito di CoreAudio a 48 kHz (o 22050 se fallisce) con
  `latency="low"`, la voce è Piper, la riserva è `apple_voice` (AVSpeechSynthesizer
  `writeUtterance:toBufferCallback:`, voce della lingua di Grillo, convertita a `hz`). `error_signal` sul Mac
  suona `NSBeep`. La velocità segue `_speed` come per le voci di Windows.
- [ ] **Passo 4:** prove verdi; suite Mac intera; prove Windows su elitedesk.
- [ ] **Passo 5:** commit `feat(mac): the reader's voice speaks on macOS (Piper, Apple voices as backup)`.

### Task 2: i tasti sul Mac (`grillo/mac/keys.py`)

**File:**
- Crea: `grillo/mac/keys.py`, `grillo/mac/keymap.py`
- Prove: `tests/test_mac_keys.py`

**Interfacce:**
- Consuma: `keys.VK`, `keys.CTRL/SHIFT/ALT/WIN`, `keys.DOUBLE`, `keys.GRILLO_KEYS`.
- Produce: `grillo.mac.keys.Keys` con la stessa interfaccia pubblica di `grillo.keys.Keys`: costruttore
  `(on_key, on_command, also_injected=False, on_quick=None)`, attributi `on_toggle`, `on_release`, `on_restored`,
  `on_esc`, `capture`, `quick_ones`, `grillo_name`, `ok`, `ready_flag`, metodi `close()`, `restore()`,
  `change_key(which_one)`. In più `on_secure: Callable[[], None] | None` (input sicuro rilevato).
- Produce: `keymap.vk(keycode: int, character: str) -> int | None` e `keymap.character(event) -> str`.

- [ ] **Passo 1: prove che falliscono** (solo macOS), con eventi `CGEvent` costruiti ma senza event tap vero
  (la logica sta in un metodo `_key(down, keycode, flags, character) -> bool` provabile da solo):
  - `test_letters_follow_the_printed_character`: keycode della «Q» con carattere «a» (tastiera francese) → VK della A.
  - `test_special_keys_follow_their_position`: freccia giù (125) → `VK["giu"]`, Tab (48) → `VK["tab"]`,
    F12 (111) → `VK["f12"]`, Canc avanti (117) → `VK["canc"]`.
  - `test_grillo_plus_t_is_a_command_and_is_swallowed`: F18 giù, T giù → `on_command(False, False, VK["t"], False)`
    e `_key` rende True per tutti e due; T su e F18 su mangiati, nessun `on_key`.
  - `test_a_single_grillo_press_does_nothing_two_toggle_caps_lock`: una pressione → nessun cambio del blocco; due
    entro 0,5 s → la funzione che cambia il blocco (sostituita) chiamata una volta e `on_toggle(0x14, ...)`.
  - `test_cmd_keys_pass_and_are_not_characters`: Cmd+C → `on_key(VK["c"], "")`, `_key` rende False.
  - `test_option_is_alt_for_commands`: F18 + Opzione + freccia destra → `on_command(False, False, VK["destra"], True)`.
  - `test_a_disabled_tap_is_enabled_again`: l'evento `kCGEventTapDisabledByTimeout` riattiva il tap e chiama
    `on_restored`.
  - `test_secure_input_is_said_once`: con `IsSecureEventInputEnabled` vero, `on_secure` una volta finché resta vero.
- [ ] **Passo 2:** eseguirle: falliscono (modulo assente).
- [ ] **Passo 3:** event tap attivo (`kCGSessionEventTap`, `kCGHeadInsertEventTap`) su key down/up e flags changed,
  sul suo thread con run loop; `_key` con le stesse regole di `grillo.keys.Keys._key` (cattura, Esc, tasti rapidi,
  rilascio dei mangiati, eventi iniettati ignorati se non `also_injected`). Carattere da
  `CGEventKeyboardGetUnicodeString`; per il VK delle lettere e dei simboli il carattere della tastiera attiva senza
  modificatori (`UCKeyTranslate` sul layout corrente). Doppia pressione di Grillo → `IOHIDSetModifierLockState`.
- [ ] **Passo 4:** prove verdi, suite Mac intera.
- [ ] **Passo 5:** commit `feat(mac): the reader hears the keys on macOS with an event tap`.

### Task 3: elementi e testo sul Mac (`grillo/mac/events.py`, prima parte)

**File:**
- Crea: `grillo/mac/events.py`
- Modifica: `grillo/mac/ax.py` (tabella ruoli AX → tipi UIA, se serve allargarla)
- Prove: `tests/test_mac_events.py`

**Interfacce:**
- Produce in `grillo.mac.events` le funzioni con lo stesso nome, gli stessi argomenti e lo stesso significato di
  `grillo.events`: `describe(el) -> dict`, `focus_now() -> dict | None`, `focus_element()`, `selection() -> str`,
  `text_at_cursor(unit) -> str | None` con `CHARACTER, WORD, LINE = 0, 2, 3`, `line_and_position()`,
  `line_with_selection()`, `line_formatting(maximum=200) -> list` (sul Mac `[]`), `column_header() -> str` (`""`),
  `text_from_here(limit)`, `more_lines(limit)`, `document_text(limit)`, `suggestion()` (None), `walk(el, toward)`,
  `activate(el) -> bool`, `aggiorna(el)`, `find(window, text, limit)`, `descendants(window, limit)`,
  `status_bar(window) -> str`, `mark_focus(element, window=None)`, e le costanti usate da `reader.py`.
- `hwnd` nelle schede = numero della finestra di `grillo.mac.ax`; `pid` = processo dell'app.

- [ ] **Passo 1: prove che falliscono** (solo macOS) con un albero AX finto (come `tests/test_mac_assistant.py`):
  - `test_a_checkbox_card`: `AXCheckBox` «Ricordami» con `AXValue` 1 → `tipo` 50002, `ha_spunta` True, `spunta` 1.
  - `test_roles_map_to_uia_types`: pulsante 50000, campo di testo 50004, campo password (`AXSecureTextField`) 50004
    con `password` True, voce di menu 50011, elemento di elenco/riga 50007, scheda 50019, collegamento 50005,
    finestra di dialogo 50032, area di testo 50030 (documento).
  - `test_disclosure_and_selection_states`: `AXExpanded` → `espansione` 1/0; `AXSelected` → `selezionato`.
  - `test_line_and_position_from_ax_text`: valore «uno\ndue\ntre», `AXSelectedTextRange` (5, 0) → `("due", 1)`.
  - `test_word_and_character_at_cursor`.
  - `test_a_hung_app_does_not_hold_the_reader`: l'app finta non risponde per 10 s → `focus_now()` rende None entro
    `FOCUS_WAIT` + 0,5 s.
  - `test_focus_lost_on_desktop_asks_the_main_window`: fuoco sull'app Finder senza elemento → si usa
    `AXFocusedUIElement` della finestra principale.
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** implementare; fuoco chiesto all'app davanti (`AXFrontmost`/`AXFocusedApplication`) e non all'elemento
  di sistema (lezione dell'assistente: con Qt non funziona); `AXManualAccessibility` per le app Electron
  (`ax.awaken`); testo da `AXValue`, `AXSelectedTextRange`, `AXLineForIndex`, `AXRangeForLine`, `AXStringForRange`.
- [ ] **Passo 4:** prove verdi, suite Mac intera.
- [ ] **Passo 5:** commit `feat(mac): element cards and text for the reader on macOS`.

### Task 4: segnali e annunci sul Mac (`grillo/mac/events.py`, seconda parte)

**File:**
- Modifica: `grillo/mac/events.py`
- Prove: `tests/test_mac_events.py`

**Interfacce:**
- Produce: `Signals(on_signal, on_menu=None, on_choice=None, wants_choice=None)` e
  `Announcements(on_announcement, on_focus=None, on_notification=None)` con il significato di `grillo.events`:
  `on_signal("focus" | "cursore" | "cambio", istante)`, `on_menu(scheda, istante)`, `on_announcement(testo, pid, istante)`,
  `ready_flag`.

- [ ] **Passo 1: prove che falliscono** (solo macOS), chiamando direttamente il metodo che riceve le notifiche:
  - `test_focus_notifications_become_focus_signals`: `AXFocusedUIElementChanged`, `AXFocusedWindowChanged`,
    `AXMainWindowChanged` → `on_signal("focus", t)`.
  - `test_selection_rows_and_text_become_signals`: `AXSelectedRowsChanged`/`AXSelectedChildrenChanged` → "focus";
    `AXSelectedTextChanged` su un campo con fuoco → "cursore"; `AXValueChanged` → "cambio".
  - `test_spurious_notifications_are_dropped`: `AXSelectedTextChanged` da un'`AXTextArea` senza nome che non ha il
    fuoco, e da un'`AXWebArea`, non producono segnali.
  - `test_menu_items_go_to_on_menu`: `AXMenuItemSelected`/`AXFocusedUIElementChanged` su un `AXMenuItem` →
    `on_menu(scheda della voce)`.
  - `test_switching_app_observes_the_new_one`: la notifica di NSWorkspace di app attivata → osservatore tolto dalla
    vecchia app, messo sulla nuova, e un "focus".
  - `test_announcements_are_said`: `AXAnnouncementRequested` con `AXAnnouncementKey` «Copiato» →
    `on_announcement("Copiato", pid, t)`.
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** un `AXObserver` per l'app davanti, su un thread con il suo run loop (callback con
  `@objc.callbackFor`, solo accodare); il cambio di app con `NSWorkspaceDidActivateApplicationNotification`;
  lettura delle code su un altro thread, come `grillo.events.Signals`.
- [ ] **Passo 4:** prove verdi, suite Mac intera.
- [ ] **Passo 5:** commit `feat(mac): the reader follows focus, cursor and announcements on macOS`.

### Task 5: il lettore usa il motore del sistema (`grillo/platform.py`)

**File:**
- Crea: `grillo/platform.py`
- Modifica: `grillo/reader.py` (importazioni e `Reader.__init__`)
- Prove: `tests/test_reader_platform.py`

**Interfacce:**
- Consuma: Task 2 (`grillo.mac.keys.Keys`), Task 3-4 (`grillo.mac.events`).
- Produce: `platform.events` (modulo), `platform.Keys` (classe). Su Windows `grillo.events` e `grillo.keys.Keys`.
- In `reader.py` ogni uso di `events.` e di `Keys` passa da `platform`; sul Mac `java`, `receivers`, `web.Page`,
  le barre braille (`braille_hid.Finder`) e il touchpad restano spenti (oggetti vuoti che non fanno nulla, così il
  resto del lettore non cambia).

- [ ] **Passo 1: prove che falliscono:**
  - `test_the_platform_picks_the_mac_engine` (solo macOS): `platform.events is grillo.mac.events`,
    `platform.Keys is grillo.mac.keys.Keys`.
  - `test_the_platform_picks_the_windows_engine` (solo Windows): `platform.events is grillo.events`.
  - `test_the_reader_starts_on_the_mac_with_fakes` (solo macOS): `Reader(voice=FakeVoice, with_receivers=False)` con
    `platform.Keys` e `platform.events.Signals/Announcements` finti parte, e un segnale "focus" con
    `focus_now` finto («OK», pulsante) fa dire «OK, pulsante».
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** implementare senza cambiare nulla su Windows (le prove che sostituiscono `reader.events` o
  `reader.Keys` continuano a funzionare: se serve, `reader.events` resta il nome del modulo scelto).
- [ ] **Passo 4:** prove verdi; suite Mac intera; prove Windows su elitedesk.
- [ ] **Passo 5:** commit `refactor: the reader takes events and keys from the platform`.

### Task 6: avvio e chiusura sul Mac (`reader.main`), VoiceOver e guardiano

**File:**
- Modifica: `grillo/reader.py` (`main`, comando nuovo), `grillo/commands.py` (comando solo Mac),
  `grillo/mac/permissions.py` (Monitoraggio input)
- Crea: `grillo/mac/startup.py`
- Prove: `tests/test_mac_startup.py`

**Interfacce:**
- Consuma: `grillo.mac.safety` (`remap_caps_lock`, `voiceover_running`, `voiceover`), `grillo.mac.guardian`
  (`start`, `beat`, `bye`).
- Produce: `startup.begin(say) -> Session` e `Session.end()`: permessi, VoiceOver, Bloc Maiusc, guardiano, battito.
  `permissions.input_monitoring(ask=False) -> bool` (`CGPreflightListenEventAccess`/`CGRequestListenEventAccess`).
- Comando nuovo solo sul Mac: Grillo+F5 `hand_to_voiceover` («passa a VoiceOver»): accende VoiceOver e mette Grillo
  in silenzio (tasti e voce, tranne Grillo+F5); premuto di nuovo spegne VoiceOver e Grillo torna a parlare.
  `keys.VK` ottiene `"f5": 0x74`.

- [ ] **Passo 1: prove che falliscono** (solo macOS, con `safety`, `guardian` e permessi sostituiti):
  - `test_missing_permissions_are_said_and_the_pane_opens`: Accessibilità mancante → frase con `_()` detta e
    `permissions.open_pane("accessibility")`.
  - `test_voiceover_on_is_turned_off_and_said`: `voiceover_running()` vero → `voiceover(False)` e una frase detta.
  - `test_begin_remaps_and_starts_the_guardian`: `remap_caps_lock(True)`, `guardian.start(heartbeat)`, e il battito
    scrive almeno due volte in 2,5 s.
  - `test_end_stops_the_beat_before_bye`: dopo `end()` nessun `beat` dopo `bye`, e `remap_caps_lock(False)`.
  - `test_hand_to_voiceover_and_back`: primo Grillo+F5 → `voiceover(True)` e il lettore muto; secondo →
    `voiceover(False)` e il lettore parla.
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** in `reader.main` sul Mac `startup.begin` prima di `Reader()` e `Session.end()` nel `finally`;
  avviso degli altri lettori: VoiceOver al posto di NVDA/JAWS. Il saluto dice il tasto Grillo («Bloc Maiusc»).
- [ ] **Passo 4:** prove verdi; suite Mac intera; prove Windows su elitedesk.
- [ ] **Passo 5:** commit `feat(mac): the reader starts on macOS in place of VoiceOver, with its guardian`.

### Task 7: prova dal vivo del primo lettore Mac (usa e getta)

**File:** solo script nello scratchpad; esito nel disegno, sezione nuova «## Esito della fase 2».

- [ ] **Passo 1:** script pilota che avvia `python -m grillo --reader` da Terminale con `GRILLO_MUTE=1` (la voce
  consuma l'audio senza suonare, `Speaker.spoken` va nel log) e con il guardiano acceso; apre TextEdit con un
  documento nuovo e Finder su una cartella creata dallo script.
- [ ] **Passo 2:** solo con l'app attesa davanti (`AXFrontmost`) e la finestra aperta dallo script: Tab, frecce, scrittura
  di «ciao» in TextEdit (eco dei caratteri e della parola), Backspace, Grillo+T (titolo), Grillo+F12 (ora),
  apertura di un menu con Ctrl+F2 e frecce, dialogo «Salva?» alla chiusura. I tasti sono iniettati: il lettore va
  avviato con `also_injected` (variabile d'ambiente da aggiungere solo per le prove, se non c'è).
- [ ] **Passo 3:** controllare nel log che ogni passo abbia la frase attesa e i tempi dal tasto alla frase; alla fine
  Bloc Maiusc com'era, VoiceOver come prima, nessun processo rimasto.
- [ ] **Passo 4:** scrivere l'esito nel disegno, con l'elenco delle prove che restano da fare a mano (Bloc Maiusc
  vero, voce udibile, password).
