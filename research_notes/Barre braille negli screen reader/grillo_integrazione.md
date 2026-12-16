# Grillo: where and how braille output and input could be integrated

Scope: read-only study of the Grillo repository (branch `claude/voce-di-riserva`, HEAD 9bc17c9). All sources are files in the repo, cited as `path:line`. Nothing was run (the code is Windows-only; this study was done on macOS).

## 1. Process model and threads: where should a braille subsystem live?

### Takeaway
Grillo runs as four processes: `supervisore`, `nucleo` (the screen reader), `interfaccia` (Qt) and `assistente`. All screen-reader logic and the only voice live in `nucleo`, on one worker thread (`lettore`) fed by a queue. Braille output must be fed from that same thread, so the braille *presentation* logic belongs in `nucleo`. Talking to the display hardware (the driver) should sit behind a small interface. That driver can start as a thread inside `nucleo`, or run as a child helper process (the same pattern as `grillo_nvdactl.exe`) if crash isolation matters.

### Cited Findings
- The supervisor starts `nucleo` (screen reader, must speak immediately), `interfaccia` (tray icon, settings, overlay) and `assistente` (the heaviest). It keeps them connected through the channel and restarts any of them up to 3 times in 300 s. It is a separate process so that someone can restart the nucleo — [grillo/supervisore.py:3-10](grillo/supervisore.py), [grillo/supervisore.py:27-30](grillo/supervisore.py)
- Which processes start depends on settings: `nucleo` if `generale.avvia_lettore`, `interfaccia` always, `assistente` if `generale.avvia_assistente` — [grillo/supervisore.py:83-92](grillo/supervisore.py)
- Children are started as `python -m grillo --nucleo|--assistente|--interfaccia` — [grillo/supervisore.py:95-101](grillo/supervisore.py), [grillo/__main__.py:462-475](grillo/__main__.py)
- `nucleo` = `lettore.py` plus the channel. It is "the only voice of Grillo": assistant replies arrive as audio or text and play after the reading. Rule: "No Qt here: a window in the process that reads the screen blocks UI Automation" — [grillo/nucleo.py:3-14](grillo/nucleo.py)
- The nucleo handles channel messages `parla`, `parla_audio`, `taci_assistente`, `suono`, `conferma`, `contesto?`, `comando`, `pid`, `impostazioni_cambiate`, `esci`. Anything that touches keys or the screen is re-queued onto the reader thread — [grillo/nucleo.py:40-65](grillo/nucleo.py)
- Channel: a named pipe with mutual authentication (multiprocessing.connection). Messages are JSON dicts with `t` (type) and `a` (recipient) plus optional bytes. `invia()` never blocks and can be called from the keyboard hook thread. Messages are received one at a time on a separate thread. Confirmations of risky actions come only from "whoever heard the user (the nucleo's keys, the overlay, the display)" — [grillo/canale.py:3-19](grillo/canale.py), [grillo/canale.py:38-41](grillo/canale.py)
- Threads inside the nucleo process:
  - `lettore` worker, a queue loop that dispatches `("name", *args)` to `self._name` — [grillo/lettore.py:294](grillo/lettore.py), [grillo/lettore.py:328-363](grillo/lettore.py)
  - `tasti` keyboard hook thread (WH_KEYBOARD_LL; it must return within a few ms or Windows unhooks it) — [grillo/tasti.py:10-11](grillo/tasti.py), [grillo/tasti.py:94](grillo/tasti.py), [grillo/tasti.py:120-126](grillo/tasti.py)
  - `eventi-windows` (WinEvent hook plus message loop) — [grillo/eventi.py:432-470](grillo/eventi.py)
  - `annunci-uia` (UIA notification / live-region events) — [grillo/eventi.py:493](grillo/eventi.py)
  - `voce-lettore` and `voce-detti` (speech) — [grillo/parlato.py:155-156](grillo/parlato.py)
  - `canale-leggi` and `canale-lavora` — [grillo/canale.py:200-201](grillo/canale.py)
  - Java bridge, receivers (`ricevitore-nvda`), touchpad, and short-lived worker threads (`capire`, `revisione`) — [grillo/lettore.py:276](grillo/lettore.py), [grillo/ricevitori.py:265](grillo/ricevitori.py), [grillo/lettore.py:898-910](grillo/lettore.py), [grillo/lettore.py:1257](grillo/lettore.py)
- COM is set to multithreaded for the whole reader process (`sys.coinit_flags = 0`) before comtypes or pythoncom load. Otherwise UIA events never arrive on threads that wait on queues — [grillo/eventi.py:23-28](grillo/eventi.py)
- Precedent for an external helper: `grillo_nvdactl.exe` is a child process of the reader that hosts the NVDA RPC service. It talks over stdin/stdout lines, exits when stdin closes, and is a separate process because Windows keeps the service name tied to the owning process — [nativo/nvdactl/nvdactl.c:1-17](nativo/nvdactl/nvdactl.c), [grillo/ricevitori.py:223-299](grillo/ricevitori.py)
- Precedent for raw HID device input inside the nucleo: touchpad mode reads the touchpad through Raw Input and hid.dll (`_Dispositivo`). Finger frames go into the reader queue as `("dita", d, t)` — [grillo/touchpad.py:304-330](grillo/touchpad.py), [grillo/lettore.py:780-781](grillo/lettore.py)
- Precedent for a serial device: the ESP32 "display di Grillo" is driven by `device.py` (pyserial, JSON lines at 115200 baud). It lives in the **assistant** process (`Grillo.__init__` creates `Device`), not in the nucleo — [grillo/device.py:3-21](grillo/device.py), [grillo/__main__.py:45-50](grillo/__main__.py), [grillo/__main__.py:71](grillo/__main__.py)

### Inferences
- **Braille presentation (what to show) must live in the nucleo, on the `lettore` thread.** That is where every focus, caret, review and web-browse decision is made, and where `self._ultimo` (the last element dict) and the text-caret state are kept. Putting it in another process would mean sending every focus and caret event over the pipe and duplicating the state.
- **Braille I/O (the display driver) has two reasonable placements:**
  1. *In nucleo, on its own thread* (like touchpad and Java). Lowest latency, simplest to build. The risk is that a buggy native driver DLL (for example a vendor SDK or BRLTTY's brlapi client) crashes the screen reader. The supervisor would restart it, but only 3 times in 300 s ([grillo/supervisore.py:27-28](grillo/supervisore.py)).
  2. *As a child helper process of the nucleo* (the `grillo_nvdactl.exe` pattern): stdin/stdout lines for cells out and keys in. This gives crash isolation and keeps native code (and any LGPL or third-party DLL) out of the Python process. The cost is a little IPC latency (a local pipe takes well under 1 ms, which is negligible next to the 10 ms a UIA query takes).
  A third option, a new supervisor-managed process (`--braille`) talking through `canale.py`, adds a pipe hop through the supervisor (it routes all messages: [grillo/canale.py:170-183](grillo/canale.py)). It would also need restart logic, so it seems less attractive than option 2.
- Pure-Python drivers (HID via hid.dll/ctypes, or serial via pyserial, which is already in requirements) can safely start inside the nucleo as option 1. Native or vendor drivers should go behind option 2.
- The braille module must not import Qt (rule in [grillo/nucleo.py:13](grillo/nucleo.py)). It must not block the hook thread, and any UIA calls should happen on the `lettore` thread or another MTA thread.

### Gaps
- There are no latency measurements for any braille path. Speech latency targets ("under 100 ms") are documented in [grillo/parlato.py:24-25](grillo/parlato.py) and measured by `tools/bench_lettore.py`, but nothing like that exists for braille.

## 2. Output path: how the reader composes what it says, and where a braille presentation could be produced

### Takeaway
There *is* a structured intermediate form: the element dict `d` built by `eventi.descrivi()` (name, role code, states, value, position, rect, hwnd...). But it is turned into a single comma-joined Italian string right away by `lettore.frase(d)` / `stati(d)`, and from there on the code works with strings only. There are about 103 `self.voce.di(...)` call sites in lettore.py and 18 in web.py. A clean integration needs a thin "output" layer (for example `self.uscita.focus(d, testo)`, `self.uscita.testo(riga, pos)`, `self.uscita.messaggio(testo)`) next to, or wrapping, `voce.di`, so that braille gets the structure and not only the spoken string.

### Cited Findings
- **Element dict (structured)**: `eventi.descrivi(el)` reads the cached UIA properties into a plain dict with these keys: `nome, tipo, tipo_locale, rect, abilitato, password, aiuto, classe, hwnd, pid, ha_valore, valore, sola_lettura, ha_spunta, spunta, ha_espansione, espansione, ha_selezione, selezionato, ha_intervallo, intervallo, posizione, quanti, rid, id_auto` — [grillo/eventi.py:44-55](grillo/eventi.py), [grillo/eventi.py:104-119](grillo/eventi.py)
- Role names (Italian, spoken) come from the UIA ControlType map `RUOLI`. Spoken state words are listed in `STATI_DETTI` — [grillo/lettore.py:37-49](grillo/lettore.py)
- `stati(d)` turns states into a list of words (checked or unchecked, expanded or collapsed, "password", value, range value, read-only, menu extras, "non disponibile") — [grillo/lettore.py:124-164](grillo/lettore.py)
- `frase(d)` joins name (or a learned label), role, `stati(d)` and "N di M" into one comma-separated string. This is the single place where an element becomes an utterance — [grillo/lettore.py:175-190](grillo/lettore.py)
- **Focus change**: `_focus(d, t)` dedups, then prefixes the window title when the foreground window changes, plus "scheda X." after Ctrl+Tab and Grillo wizard text. It calls `self.voce.di(testo)` and then snapshots the caret line `self._riga = eventi.riga_e_posizione()` for editable elements — [grillo/lettore.py:483-520](grillo/lettore.py)
- **State change without focus change** (`_riguarda`): it computes new state words and speaks only the diff, `", ".join(nuovi)` — [grillo/lettore.py:599-650](grillo/lettore.py)
- **Classic menus**: `_menu(d, t)` → `frase(d)` — [grillo/lettore.py:522-534](grillo/lettore.py). Java elements go through `_focus` as well — [grillo/lettore.py:595-597](grillo/lettore.py)
- **Typed-character / word echo**: `_tasto()` speaks `carattere(ch)` or the finished word. It also keeps a local copy of the caret line `self._riga = (line, pos)` updated on every typed character and Backspace, without querying the app — [grillo/lettore.py:536-581](grillo/lettore.py)
- **Caret movement**: `_cursore()` speaks the char, word or line at the caret, or the selection, or the deleted char after Backspace, then refreshes `self._riga` — [grillo/lettore.py:427-467](grillo/lettore.py)
- **Object navigation** (NVDA-like, Grillo+Shift+arrows): `_vai()` / `oggetto_corrente()` → `frase(eventi.descrivi(nuovo))` — [grillo/lettore.py:1101-1129](grillo/lettore.py)
- **"Revisione"** is *not* an NVDA-style review cursor. It is an OCR- and detection-based list of on-screen items (`revisione.leggi`) navigated with arrows. `_frase_rev(i)` builds strings from `e.testo, e.ruolo, e.stato` (a structured `Elemento` dataclass) — [grillo/revisione.py:3-12](grillo/revisione.py), [grillo/lettore.py:1242-1352](grillo/lettore.py)
- **Web browse mode**: `web.Pagina` keeps an `Indice` of `Voce_` items (`el, rid, nome, tipo, livello, rif, aria, tab`) with a `cursore` index. `_annuncio(v)` / `_detto(v)` build strings ("X, titolo di livello 2"; landmarks; tables with row and column counts; stateful controls through `frase(eventi.descrivi(...))`), and `_arriva(pos)` speaks and moves focus — [grillo/web.py:94-108](grillo/web.py), [grillo/web.py:439-476](grillo/web.py), [grillo/web.py:591-595](grillo/web.py)
- `Pagina` receives `voce`, `frase` and `RUOLI` by injection from the Lettore constructor — [grillo/lettore.py:289](grillo/lettore.py), [grillo/web.py:285](grillo/web.py)
- **App announcements** (UIA notifications, live regions, Windows toasts) → `_annuncio()` → `voce.di(..., interrompi=False)`. Text from NVDA/JAWS clients → `_detto_da_app()` — [grillo/lettore.py:375-418](grillo/lettore.py)
- **Speech API**: `Voce.di(testo, interrompi, da, forza, generazione, grezzo, scritto)`. `scritto=True` marks document or field text (used for line, word and selection reads). Before synthesis, `voce.di` applies the pronunciation dictionary to the string, so the spoken string is *not* the on-screen text — [grillo/parlato.py:160-186](grillo/parlato.py)
- Speech can be muted with Grillo+S (`voce.attiva`); `forza=True` speaks anyway — [grillo/lettore.py:1502-1508](grillo/lettore.py)
- The `contesto()` method already shows the reader serving structured context (window, focus phrase, page headings, position) to another consumer, the assistant — [grillo/lettore.py:1064-1075](grillo/lettore.py)

### Inferences
- **Recommended refactor (small, incremental):** add a `Braille` / `Uscita` object owned by `Lettore` (like `self.web`, `self.rotore`) with calls at the few *semantic* sites rather than at all ~120 `voce.di` calls:
  1. `_focus` / `_menu` / `leggi_focus` / object navigation → `braille.elemento(d, contesto=titolo/scheda)`, which builds braille from the dict (name + abbreviated role + states + "N/M"), not from the spoken string;
  2. `_riguarda` → `braille.elemento(d)` again (state change refreshes the line);
  3. `_cursore`, `_tasto` (typed chars), `_focus` on editable → `braille.testo(riga, posizione)`, the line of text plus a caret offset;
  4. `web._arriva` → `braille.elemento(...)` built from the `Voce_` fields (or `descrivi` for stateful items);
  5. `_annuncio`, `_detto_da_app`, error and status messages → `braille.messaggio(testo)` (a timed "flash" message, like NVDA's message timeout).
- A fallback for everything else: wrap `voce.di` so that any utterance not explicitly routed is shown as a flash message. That gives coverage on day one, and the dedicated paths refine it.
- Braille must be built from the raw text (before `voce.pronuncia`), because the pronunciation dictionary rewrites words for speech ([grillo/parlato.py:173-175](grillo/parlato.py)).
- `frase()` already concentrates the role and state logic. Splitting it into `parti(d) -> list[(campo, testo)]` (name, role, states, position) would let speech and braille share it, with braille using short role abbreviations (as NVDA does, e.g. "btn", "chk"). This is a pure, testable change: `frase` is already unit-tested in [tests/test_lettore_windows.py:21-25](tests/test_lettore_windows.py).
- Braille should keep working while speech is muted (`voce.attiva == False`), so it must not be gated on `voce.attiva`.
- Dedup and timing logic (`stesso`, `MENTRE_COMPARE`, `DI_PASSAGGIO`) is applied before speaking. Braille calls placed at the same points inherit it.

### Gaps
- No "braille focus context" (ancestor chain, as NVDA's focus context presentation) exists. Only the window title and tab name are prefixed to the focus.
- Grillo has no NVDA-style flat review cursor (screen or document review independent of the caret). Braille panning in arbitrary windows would have to be built on object navigation (`eventi.cammina`) or on the OCR revision list.

## 3. Caret and text: can Grillo provide a line plus cursor offset?

### Takeaway
Yes. `eventi.riga_e_posizione()` already returns `(line_text, chars_before_caret)` via UIA TextPattern. That is exactly the braille line plus cursor position. But caret events are currently processed only right after an arrow or edit key, so braille would need caret tracking on every caret event (typing, mouse clicks, programmatic moves).

### Cited Findings
- `_testo_del_focus()` gets the focused element's TextPattern and the first selection range, i.e. the caret — [grillo/eventi.py:228-237](grillo/eventi.py)
- `testo_al_cursore(unita)` expands to char (0), word (2) or line (3). It handles Chrome/Edge textareas that return the whole field as "line" with `righe.riga_al` — [grillo/eventi.py:225](grillo/eventi.py), [grillo/eventi.py:240-256](grillo/eventi.py), [grillo/righe.py:13-23](grillo/righe.py)
- **`riga_e_posizione()` returns the caret line (up to 4000 chars) and the number of chars before the caret** (currently used for Backspace echo) — [grillo/eventi.py:259-271](grillo/eventi.py)
- `selezione()` returns the selected text — [grillo/eventi.py:210-222](grillo/eventi.py). `testo_da_qui()` and `testo_documento()` return text from the caret to the end, and the whole document — [grillo/eventi.py:274-305](grillo/eventi.py)
- Caret events come from WinEvents: `EVENT_OBJECT_LOCATIONCHANGE` on `OBJID_CARET` (-8) or `EVENT_OBJECT_TEXTSELECTIONCHANGED` (0x8014) → `su_segnale("cursore")` — [grillo/eventi.py:410-411](grillo/eventi.py), [grillo/eventi.py:455-456](grillo/eventi.py)
- But the reader only queues caret events if `self._leggi` is set, i.e. after an arrow or edit key — [grillo/lettore.py:300-306](grillo/lettore.py), [grillo/lettore.py:539-541](grillo/lettore.py). With no event, a timer reads it anyway after 60 ms (`DOPO_IL_CURSORE`) — [grillo/lettore.py:74](grillo/lettore.py), [grillo/lettore.py:342-343](grillo/lettore.py)
- While typing, the reader keeps a local copy of the line instead of querying the app, so no keystroke waits on the app: `self._riga = (r[:p] + ch + r[p:], p + 1)` — [grillo/lettore.py:559-563](grillo/lettore.py), [grillo/lettore.py:565-575](grillo/lettore.py)
- Java (Swing) text comes through the Java Access Bridge: `self.java.testo_al_cursore(unita)` — [grillo/lettore.py:456-459](grillo/lettore.py)
- LibreOffice paragraphs are treated as writable (`d.get("paragrafo")`), and a changed paragraph is not re-read — [grillo/lettore.py:544-545](grillo/lettore.py), [grillo/lettore.py:620-622](grillo/lettore.py)
- Editable roles: `_SCRIVIBILI = {50004 Edit, 50030 Document}`; password fields are echoed as "asterisco" — [grillo/lettore.py:50-53](grillo/lettore.py), [grillo/lettore.py:547-548](grillo/lettore.py)

### Inferences
- A braille text region can be fed from `riga_e_posizione()` on focus into an editable element, on `_cursore`, and (cheaply) from the locally maintained `self._riga` while typing. The latter avoids a cross-process UIA query per keystroke.
- For braille, `_su_segnale` must forward `"cursore"` whenever braille is active and the focus is editable, not only when `self._leggi` is set. Otherwise mouse clicks, Home/End inside apps, or app-driven caret moves leave the display stale. A throttle (one refresh per burst, like `_guarda`) is advisable.
- Long lines (more than 40 or 80 cells) need panning windows computed from `(riga, pos)`. `riga_e_posizione` caps at 4000 chars, which is fine.
- **Cursor routing** (pressing a routing key over a character) would need a new `eventi` function: move the caret to offset *k* within the line via `TextRange.Move/MoveEndpointByUnit` plus `Select()` on the line range. Nothing like that exists today. The reader only *reads* text ranges; moves are done by injecting arrow keys ([grillo/lettore.py:731-749](grillo/lettore.py)).
- Selection could be shown with dots 7-8 using `selezione()`, or by comparing selection range endpoints with the line range (a new helper).
- Password fields must show masked cells, consistent with speech.

### Gaps
- There is no API today to get the caret offset of a multi-line field in terms of "line number". Only the current line is returned.
- Behaviour of `riga_e_posizione()` in Chrome or Edge textareas (where "line" returns the whole field) is not adjusted. `testo_al_cursore` uses `righe.riga_al` but `riga_e_posizione` does not, so the braille offset would be relative to the whole field there — [grillo/eventi.py:248-253](grillo/eventi.py) vs [grillo/eventi.py:259-271](grillo/eventi.py). This needs verification on Windows.

## 4. Input path: keyboard commands, gestures, and how braille keys could become a gesture source

### Takeaway
Commands are plain method names on `Lettore`, looked up from a `(ctrl, maiusc, vk[, alt])` key tuple (`comandi.COMANDI`, with user overrides in `tasti.json`). The touchpad gesture mode is a ready template: a device thread pushes raw input into the reader queue, a pure-logic module (`gesti.py`) turns it into gesture names, and `_gesto()` maps names to the same methods or to injected keys. Braille display keys and routing keys fit this pattern exactly.

### Cited Findings
- The keyboard hook decides only whether a key belongs to Grillo (the Grillo key is Ins and/or Caps Lock, or Applications or Scroll Lock as alternatives). `su_tasto(vk, ch)` and `su_comando(ctrl, maiusc, vk, alt)` are called from the hook thread "and must only enqueue" — [grillo/tasti.py:1-11](grillo/tasti.py), [grillo/tasti.py:45-50](grillo/tasti.py), [grillo/tasti.py:68-72](grillo/tasti.py)
- `Lettore._su_comando` enqueues `("comando", ...)`. `_comando()` looks up `self.comandi[chiave]` and calls `getattr(self, metodo)()` — [grillo/lettore.py:310-317](grillo/lettore.py), [grillo/lettore.py:843-848](grillo/lettore.py)
- `COMANDI` maps key tuples to `(method, spoken key name, description)`, "where it exists, the NVDA key". `CATEGORIE` groups them for the "Comandi da tastiera" window, and `SPIEGAZIONI` gives a help text per command — [grillo/comandi.py:30-103](grillo/comandi.py), [grillo/comandi.py:106-117](grillo/comandi.py)
- User rebinding: `tasti.json` `{metodo: [ctrl, maiusc, vk(, alt)]}` or `null`. `attivi()` merges the defaults with the user's choices — [grillo/comandi.py:7-11](grillo/comandi.py), [grillo/comandi.py:204-262](grillo/comandi.py). The nucleo reloads them when the setting key `"tasti"` changes — [grillo/nucleo.py:80-83](grillo/nucleo.py)
- The channel can trigger any reader command by name: `{"t": "comando", "nome": ...}` is checked against `COMANDI` methods (except `chiudi` and `parla_assistente`) — [grillo/lettore.py:1034-1038](grillo/lettore.py)
- **Touchpad gesture template**: `modalita_touchpad()` creates `touchpad.Touchpad(lambda d, t: self._q.put(("dita", d, t)), ...)` and `Gesti(self._gesto)`. `_dita` feeds frames to the pure recogniser, and `_gesto(nome)` dispatches to rotor methods, web keys (`self._rapido(...)` with a fake vk), or object navigation methods — [grillo/lettore.py:770-842](grillo/lettore.py), [grillo/lettore.py:99-102](grillo/lettore.py), [grillo/gesti.py:1-13](grillo/gesti.py)
- `gesti.py` is "pure logic: no Windows, no clock read by itself", so it can be tested anywhere — [grillo/gesti.py:3-6](grillo/gesti.py), [tests/test_gesti.py](tests/test_gesti.py)
- Key emulation precedent: `_rotore_freccia()` injects arrows with `keybd_event` and updates reader state first, because injected keys are ignored by the hook — [grillo/lettore.py:715-749](grillo/lettore.py). The hook ignores `LLKHF_INJECTED` keys unless `anche_finti` is set — [grillo/tasti.py:44](grillo/tasti.py), [grillo/tasti.py:130-136](grillo/tasti.py)
- Key capture modes (search, OCR revision, confirmation) use `self.tasti.cattura`, which diverts keys from the hook to the reader — [grillo/tasti.py:84](grillo/tasti.py), [grillo/tasti.py:157-161](grillo/tasti.py), [grillo/lettore.py:1040-1062](grillo/lettore.py)
- Rotor: `rotore.py` with context-dependent modes; `rotore_su/giu/destra/sinistra` methods — [grillo/rotore.py:17-76](grillo/rotore.py), [grillo/lettore.py:688-713](grillo/lettore.py)
- Confirmations of risky assistant actions: only from "whoever heard the user (the nucleo keys, the overlay, the display)" — [grillo/canale.py:17-18](grillo/canale.py); the nucleo answers `{"t":"confirm","v":ok,"src":"nucleo"}` — [grillo/lettore.py:1062](grillo/lettore.py)

### Inferences
- **Proposed design:**
  1. A driver thread or helper process pushes `("braille_tasto", nome, t)` (for example `"pan_avanti"`, `"pan_indietro"`, `"riga_su"`, `"routing", 12`) into `self._q`.
  2. A pure module (for example `grillo/braille_tasti.py`) maps model-specific raw key IDs to generic gesture names. The table can be overridden in a `braille_tasti.json`, mirroring `tasti.json`.
  3. `Lettore._braille_tasto` dispatches: panning and routing to the braille module; other gestures to existing `Lettore` methods (`oggetto_successivo`, `leggi_focus`, `cambia_modalita`, `rotore_*`...) exactly like `_gesto`; or to injected keys (Tab, arrows, Enter) via the `_rotore_freccia` approach.
- Braille *keyboard* input (Perkins chords to characters, needing back-translation) would have to inject Unicode characters with `SendInput(KEYEVENTF_UNICODE)`. Because injected keys are ignored by the hook, `_tasto` echo and `_parola` / `_riga` bookkeeping would not happen automatically. The braille input path must update that state itself, as `_rotore_muovi` does ([grillo/lettore.py:721-728](grillo/lettore.py)).
- Routing keys in browse mode can map to `web` item activation (`oggetto_attiva` on `_nav`). Routing in edit fields needs the new caret-move helper (section 3). In menus and lists, routing can activate via `eventi.attiva(el)` ([grillo/eventi.py:326](grillo/eventi.py)).
- A braille key could also answer assistant confirmations (yes/no), in line with the channel rule that a confirmation must come from a device that heard the user.
- The "Comandi da tastiera" window (in `interfaccia`) reads `COMANDI` / `CATEGORIE`. A braille-keys help page would need an equivalent table that the interface can import without loading the reader (the same reason `comandi.py` exists separately: [grillo/comandi.py:4-6](grillo/comandi.py)).

### Gaps
- The settings UI for rebinding keys only handles keyboard tuples. A gesture-to-command binding UI for braille keys does not exist.

## 5. ricevitori.py: braille messages from the NVDA controller client and the JAWS API

### Takeaway
Both emulated APIs already receive braille requests but drop them. NVDA's `brailleMessage(message)` is a no-op in the C helper. JAWS `RunFunction('BrailleString("...")')` returns True without parsing. Routing them to a display needs a new stdout line type in nvdactl.c (which requires recompiling the exe and a full reinstall), a parser in `OggettoJaws.RunFunction`, and a new queue item such as `("braille_da_app", testo, canale, t)`.

### Cited Findings
- C helper: `nvdaController_brailleMessage(const wchar_t *message) { (void)message; return ERROR_SUCCESS; }` — [nativo/nvdactl/nvdactl.c:67](nativo/nvdactl/nvdactl.c). Its stdout protocol currently has `pronto`, `errore <codice>`, `testo\t...`, `ssml\t...` — [nativo/nvdactl/nvdactl.c:12-17](nativo/nvdactl/nvdactl.c). The interface definition "Shows a given message on the braille display" is in [nativo/nvdactl/nvdaController.idl:104-107](nativo/nvdactl/nvdaController.idl)
- The LEGGIMI table documents `cancelSpeech, brailleMessage` → "0, without doing anything" — [nativo/nvdactl/LEGGIMI.md:44](nativo/nvdactl/LEGGIMI.md)
- The Python reader of the helper only handles `testo` and `ssml` lines — [grillo/ricevitori.py:267-291](grillo/ricevitori.py)
- JAWS COM object: `RunFunction(self, nome=None)  # di qui passa il braille: BrailleString("...")` returns `_ingresso_jaws is not None` and ignores the content — [grillo/ricevitori.py:329-359](grillo/ricevitori.py). A Windows test calls `RunFunction('BrailleString("x")')` — [tests/test_ricevitori_windows.py:33](tests/test_ricevitori_windows.py)
- User docs: "Requests to be silent and messages for braille are accepted and ignored" — [docs/lettore.md:331](docs/lettore.md)
- Security posture: any program can talk to these channels. Limits are 5000 chars per message, a maximum of 20 queued, cleanup of control chars and surrogates, and dedup across channels within 0.5 s — [grillo/ricevitori.py:28-41](grillo/ricevitori.py), [grillo/ricevitori.py:46-48](grillo/ricevitori.py), [grillo/ricevitori.py:135-157](grillo/ricevitori.py)
- `Ingresso.testo()` enqueues `("detto_da_app", testo, canale, t)` with backpressure — [grillo/ricevitori.py:184-199](grillo/ricevitori.py)
- An update ships only code and cannot contain `.exe`/`.dll`/`.pyd`, so users who only updated lack a new `grillo_nvdactl.exe` until they reinstall — [grillo/aggiorna.py:44](grillo/aggiorna.py), [grillo/ricevitori.py:216-219](grillo/ricevitori.py), [docs/lettore.md:332-334](docs/lettore.md)

### Inferences
- NVDA path: add `riga("braille", message)` in `nvdaController_brailleMessage`, and a `elif tipo == "braille": self.ingresso.braille(testo, "nvda")` branch in `RicevitoreNvda._leggi`. Old Python code already ignores unknown line types (only `testo` and `ssml` are matched), so a new exe stays compatible with older Python. The reverse is not true: new Python with an old exe simply never sees braille lines.
- JAWS path: parse `BrailleString("...")` in `RunFunction`, ideally with a strict regex and the same `pulisci` / length limits, since this is untrusted input. Then call `ingresso.braille(...)`.
- In the reader, an app braille message should be shown as a timed flash message (as NVDA does with `braille.handler.message`). It should not be spoken, since apps send speech separately.
- The same untrusted-input limits (`LUNGO`, `IN_CODA`, `Doppioni`) should apply to braille messages.

### Gaps
- It is unknown which real apps (Sonarpad etc.) actually send `brailleMessage` or `BrailleString`. The docs don't say.

## 6. Settings and UI: how settings are defined and how a braille section would be added

### Takeaway
Settings are fully schema-driven (`impostazioni.SCHEMA`). Adding a `"braille"` category to `CATEGORIE` and `add("braille.…", ...)` entries is enough for the settings window to grow a "Braille" page automatically. Live-applicable settings (`subito=True`, `processo="lettore"`) reach the nucleo through `impostazioni_cambiate` → `Nucleo._impostazioni`, which needs a new branch.

### Cited Findings
- Value precedence: locked IT policies > environment > user file `%APPDATA%\Grillo\impostazioni.json` > default policies > schema default — [grillo/impostazioni.py:10-20](grillo/impostazioni.py)
- `Impostazione` fields: `chiave, tipo (testo|intero|decimale|si_no|segreto), predefinito, etichetta, categoria, aiuto, processo, subito, env, scelte, nomi_scelte, alias, minimo, massimo, formato, normalizza, avanzata` — [grillo/impostazioni.py:99-116](grillo/impostazioni.py)
- `CATEGORIE` dict (generale, voce_lettore, voce_assistente, audio, tastiera, presentazione, web, motori, ..., scheda, avanzate) — [grillo/impostazioni.py:69-86](grillo/impostazioni.py)
- Example entries: reader settings with `processo="lettore", subito=True`, e.g. `tastiera.eco_caratteri` — [grillo/impostazioni.py:253-265](grillo/impostazioni.py); choice settings with `scelte` / `nomi_scelte` — [grillo/impostazioni.py:253-256](grillo/impostazioni.py); the ESP32 port `scheda.porta` "auto|COMx|off" — [grillo/impostazioni.py:368](grillo/impostazioni.py), [grillo/config.py:30](grillo/config.py)
- The settings window builds one page per category from the schema (`_pagina(cat, voci)` with QFormLayout, checkboxes for `si_no`, accessible names via `nomina`). It has per-category extra buttons, e.g. "Ascolta la voce" for `voce_lettore` — [grillo/interfaccia/finestra_impostazioni.py:100-175](grillo/interfaccia/finestra_impostazioni.py)
- Live application in the nucleo: `Nucleo._impostazioni(chiavi)` reloads and applies specific keys — [grillo/nucleo.py:67-87](grillo/nucleo.py). `Lettore.applica_impostazione` / `cambia_impostazione` (save, apply, notify the interface) are used by hotkeys and the rotor — [grillo/lettore.py:1432-1459](grillo/lettore.py)
- The rotor can expose settings as modes (`_ROTORE_IMPOSTAZIONI`) — [grillo/lettore.py:97-98](grillo/lettore.py)
- `config.py` is only the assistant's frozen config, derived from `impostazioni.leggi` — [grillo/config.py:1-41](grillo/config.py)
- The test fixture `impostazioni_tmp` gives real settings on temporary files — [tests/conftest.py:14-27](tests/conftest.py)

### Inferences
- Proposed keys (category `"braille": "Braille"`, `processo="lettore"`):
  - `braille.attivo` (si_no)
  - `braille.display` (choices: `nessuno`, `auto`, specific drivers)
  - `braille.porta` (auto/COMx/USB/Bluetooth, like `scheda.porta`)
  - `braille.tabella` (output table, e.g. Italian computer 8-dot vs. Italian grade 1)
  - `braille.tabella_ingresso`
  - `braille.cursore_forma` (dots 7-8 / all dots)
  - `braille.cursore_lampeggia` (si_no)
  - `braille.tempo_messaggi` (decimale, seconds)
  - `braille.segui` (focus vs. review)
  - `braille.parola_intera` (word wrap)
  
  `subito=True` where the driver can be switched live, otherwise leave a restart. Add a "Prova il display" button in `_pagina` for `cat == "braille"` (pattern: "Ascolta la voce").
- `Nucleo._impostazioni` needs a `if chiavi & {"braille.…"}: l.braille.applica(...)` branch.
- A toggle like Grillo+Ctrl+T (NVDA uses NVDA+Ctrl+T for braille tethering) would be a new entry in `COMANDI` plus a method on `Lettore`.

### Gaps
- `finestra_impostazioni.py` was not read in full: lines 1-100 and 175-end, including how `DIPENDE` hides dependent fields, were not reviewed.

## 7. Packaging and licensing constraints

### Takeaway
Grillo is GPL-3.0-or-later. LGPL DLLs are allowed if they stay separate and replaceable (precedent: Qt, and the LGPL NVDA IDL files). Native binaries can ship only with the full installer or package, never through the self-updater (which bans `.exe`/`.dll`/`.pyd`). liblouis (LGPL-2.1+) or BRLTTY/brlapi (LGPL-2.1+) would therefore have to be installer-delivered, listed in THIRD_PARTY.md with a source URL, and the feature must degrade gracefully when the DLL is missing (as the NVDA receiver does).

### Cited Findings
- License GPL-3.0-or-later. The package contains `LICENSE`, `THIRD_PARTY.md`, `CODICE_SORGENTE.txt` — [THIRD_PARTY.md:3-16](THIRD_PARTY.md)
- "LGPL components: Qt (PySide6 and shiboken6) and the FFmpeg inside OpenCV. They are separate and replaceable DLL files in the package; they must not be mixed into Grillo's code" — [THIRD_PARTY.md:20-21](THIRD_PARTY.md)
- NVDA interfaces (LGPL-2.1) copied unmodified. `grillo_nvdactl.exe` is compiled with MinGW-w64, and NVDA's GPL-2.0 service code was *not* copied. Rebuild instructions are in LEGGIMI — [THIRD_PARTY.md:23-29](THIRD_PARTY.md)
- GPL components already shipped: piper-tts, phonemizer, espeak-ng, FFmpeg in PyAV. Their sources must stay reachable, and URLs are listed — [THIRD_PARTY.md:17-19](THIRD_PARTY.md), [THIRD_PARTY.md:140-150](THIRD_PARTY.md)
- `tools/crea_pacchetto.py` copies the .venv Python and libraries, `grillo\`, `modelli\`, and explicitly copies `nativo/grillo_nvdactl.exe` — [tools/crea_pacchetto.py:1-25](tools/crea_pacchetto.py), [tools/crea_pacchetto.py:387-388](tools/crea_pacchetto.py). It trims Qt to Core, Gui and Widgets (`QT_KEEP`) — [tools/crea_pacchetto.py:48-52](tools/crea_pacchetto.py)
- The updater rejects `.exe .dll .pyd .bat .cmd .lnk .msi .scr .ps1 .vbs .com` and caps update zips at 50 MB — [grillo/aggiorna.py:42-44](grillo/aggiorna.py)
- `requirements.txt` already includes `pyserial`, `comtypes`, `pywin32`, `psutil`, and no braille library — [requirements.txt](requirements.txt). A pinned lock exists for Windows: `requirements-windows.lock` (not read).
- Binaries signed via an installer: docs/sviluppo.md section "L'installatore firmato" — [docs/sviluppo.md:78](docs/sviluppo.md); CODE_SIGNING_POLICY.md exists (not read)

### Inferences
- **liblouis**: LGPL-2.1+ upstream, so it is compatible as a separate `liblouis.dll` loaded with ctypes, plus its tables (also LGPL). It must go in a folder outside `grillo\` (like `nativo\`), be added to `crea_pacchetto.py`, be listed in THIRD_PARTY.md with its source URL, and stay out of code-only updates. *(The liblouis license is general knowledge, not verified in this repo; confirm upstream.)*
- **Pure-Python alternative**: a small built-in Italian 8-dot computer-braille table (Unicode braille patterns U+2800–U+28FF) avoids any native dependency and can ship via code-only updates. Contracted braille would still need liblouis.
- **Display drivers**: pure-Python HID (ctypes on hid.dll / setupapi, as touchpad.py already does with Raw Input) or serial (pyserial) drivers ship as code. BRLTTY's Windows brlapi or vendor SDK DLLs would follow the `nativo\` + installer route, ideally behind a helper process (section 1).
- A helper `.exe` built from Grillo's own C code would follow the nvdactl precedent (MinGW, committed prebuilt, LEGGIMI with build steps, signed installer).

### Gaps
- `requirements-windows.lock`, `CODE_SIGNING_POLICY.md` and the installer build (`installatore/`) were not inspected for further constraints, such as architecture (x64 only?) or signing every DLL.

## 8. Testing conventions relevant to a braille module

### Takeaway
Tests use pytest under `tests/`. Platform-independent pure logic goes in `test_<modulo>.py` and runs everywhere. Windows-dependent tests are `test_<modulo>_windows.py`, skipped elsewhere with `pytestmark = skipif(sys.platform != "win32")`. CI runs `tests\` on Windows on every change. Braille translation, cell layout, panning and key mapping should be pure modules (no Windows imports at top level) so they can be tested on macOS too.

### Cited Findings
- `python -m pytest tests -q`; `test_ricevitori.py` runs everywhere, `test_ricevitori_windows.py` only on Windows. GitHub runs `tests\` on Windows on each change (`.github/workflows/prove.yml`) — [docs/sviluppo.md:53-70](docs/sviluppo.md)
- Windows tests skip with `pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")` and `pytest.importorskip("grillo.lettore")` — [tests/test_lettore_windows.py:1-20](tests/test_lettore_windows.py)
- Pure-logic modules split out for testability: `righe.py` ("Logica pura: si prova ovunque") with `tests/test_righe.py`; `gesti.py` with `tests/test_gesti.py`; `ricevitori.py` keeps only stdlib at the top so logic is testable on Mac — [grillo/righe.py:8-10](grillo/righe.py), [tests/test_righe.py](tests/test_righe.py), [grillo/gesti.py:3-6](grillo/gesti.py), [grillo/ricevitori.py:12-13](grillo/ricevitori.py)
- `conftest.py` provides `impostazioni_tmp` and a fake Lettore and Voce (`_VoceFinta`, which "says into a list") — [tests/conftest.py:1-40](tests/conftest.py)
- CONTRIBUTING lists `pyflakes grillo tools`, `tools\prova_impostazioni.py`, `tools\prova_finestre.py`, `tools\prova_unica.py`. Bench tools (`tools\bench_*.py`) take over the keyboard and must not run while working — [CONTRIBUTING.md:20-30](CONTRIBUTING.md)
- Memory note on testing the reader: injected keys, foreground window and Notepad can give false results (user memory index, not repo).

### Inferences
- Suggested split:
  - `grillo/braille.py`: pure presentation, i.e. regions (element / text / message), panning, cursor cell, routing-index mapping, flash-message timeout logic driven by passed-in time (like `gesti.py`)
  - `grillo/braille_tabelle.py`: pure Unicode-dots table
  - `grillo/braille_driver_*.py`: Windows I/O
  - tests: `tests/test_braille.py` (everywhere) and `tests/test_braille_windows.py`
- A fake display driver that records cells (analogous to `_VoceFinta`) would let lettore-level Windows tests assert what was shown after `_focus`, `_cursore`, etc.
- A `tools/bench_braille.py` could measure event → cells-sent latency, mirroring `bench_lettore.py`.

### Gaps
- `.github/workflows/prove.yml` was not opened, so the Python version and the exact test command in CI are unconfirmed.

## 9. Project rules a braille feature must respect

### Takeaway
Everything must work by keyboard alone and announce itself by voice. Code, comments, user-facing messages and docs are in Italian. Commands follow NVDA's keys where they exist. Errors are explained in plain Italian with what to do, and never as exception names. Risky actions need spoken confirmation. The nucleo must stay light (no Qt) and fast.

### Cited Findings
- Rule one: "everything must work with the keyboard alone and must say with the voice what happens". Every window needs a name, initial focus and logical Tab order; every control needs an accessible name; state changes are announced by voice, never only by colour; errors in plain Italian with remedies, details only in the log; risky actions need spoken confirmation — [CONTRIBUTING.md:1-17](CONTRIBUTING.md)
- "Code and comments are in Italian"; contributions are GPL-3.0-or-later — [CONTRIBUTING.md:36-37](CONTRIBUTING.md)
- Commands follow NVDA's where possible "so whoever comes from there doesn't have to relearn" — [grillo/lettore.py:8-10](grillo/lettore.py), [grillo/comandi.py:30](grillo/comandi.py)
- File headers: `# SPDX-License-Identifier: GPL-3.0-or-later` / `# Copyright (C) 2026 digitARTI`, then an Italian module docstring explaining *why* (seen in every module, e.g. [grillo/righe.py:1-10](grillo/righe.py))
- Identifiers are Italian (e.g. `voce.di`, `frase`, `stati`, `_q`, `chiudi`); measured latencies are documented in docstrings (e.g. [grillo/parlato.py:9-25](grillo/parlato.py), [grillo/web.py:10-24](grillo/web.py))
- Settings help texts are in Italian with the matching hotkey mentioned ("Si cambia anche con Grillo+2") — [grillo/impostazioni.py:257-260](grillo/impostazioni.py)
- The supervisor must stay up and load nothing heavy — [grillo/supervisore.py:7-8](grillo/supervisore.py). The reader must start fast; assistant libraries load only in their process — [grillo/__main__.py:40-42](grillo/__main__.py)
- Open accessibility to-dos include coexistence with other screen readers (no mode yet that hands voice or keys to NVDA, JAWS or Narrator) — [docs/accessibilita.md:46-50](docs/accessibilita.md). That is relevant if a braille display is shared with NVDA or BRLTTY.
- Reader docs live in `docs/lettore.md` (sections: start and commands, rotor, touchpad rotor, apps that talk to NVDA or JAWS) — [docs/lettore.md](docs/lettore.md). A new "Braille" section would belong there, plus an update of the line at [docs/lettore.md:331](docs/lettore.md).

### Inferences
- Braille connection and disconnection, driver errors, and "display not found" must be *spoken* (e.g. "Barra braille collegata: Focus 40", "Non trovo la barra braille") in plain Italian.
- Braille command keys should mirror NVDA where it has equivalents (NVDA+Ctrl+T braille tethering; display-specific key maps). Any new Grillo+key command must be added to `COMANDI`, `CATEGORIE` and `SPIEGAZIONI` so the help window and Grillo+1 list it.
- Role abbreviations and status texts on the display should be Italian (e.g. "pls" for pulsante, "cdc" for casella di controllo). These would be new constants next to `RUOLI`.
- Because the user may run with speech muted (Grillo+S) and rely on braille, messages that currently use `forza=True` (confirmations) must always also go to braille.

### Gaps
- There is no existing Italian braille role-abbreviation convention in the repo. Choosing one is a design decision with no source here.
