# Lettore su Mac, fase 3 (pagine web): piano

> **Per chi esegue:** SOTTO-SKILL RICHIESTA: superpowers:subagent-driven-development (consigliata) o
> superpowers:executing-plans, un compito alla volta. I passi usano le caselle (`- [ ]`).

**Obiettivo:** leggere e navigare le pagine web sul Mac in Safari, Chrome, Edge e Firefox con gli stessi tasti e le
stesse frasi di Windows: lettere rapide, frecce, Invio, moduli, tabelle, rotore, avvisi dinamici.

**Architettura:** `grillo/web.py` resta uno solo. La classe `Page` (cursore, modalità, tasti, frasi) non cambia; le
domande al browser passano da un **motore** con poche funzioni: quello di oggi (UI Automation) su Windows, uno nuovo
(`grillo/mac/web.py`, accessibilità di Apple) sul Mac. Gli avvisi dinamici entrano dalle notifiche già osservate.

**Strumenti:** Python 3.12, PyObjC (ApplicationServices), pytest. Nessuna dipendenza nuova.

**Disegno:** `reports/2026-12-15-lettore-mac-design.md` (punto 6, «Fasi», «Esito delle misure per la fase 3»).

## Cosa hanno detto le misure (15/12/2026, Safari, Chrome, Firefox)

| Domanda aperta | Risposta | Conseguenza |
|---|---|---|
| Perché la ricerca trova meno link? | Non ne mancano. Le celle compaiono sotto `AXRow` e di nuovo sotto `AXColumn` e il gruppo delle intestazioni: GitHub 511 visitati, 324 distinti, 324 dalla ricerca | La visita salta le ripetizioni |
| Serve la ricerca di WebKit? | No: i primi 200 elementi arrivano in 16-77 ms, la pagina intera in 0,2 s (GitHub) e 2-3 s (Wikipedia «United States», 27-35 mila elementi) | Stessi due passi di Windows, con una visita sola. Il disegno diceva «ricerca, non albero»: non serve più |
| `CFHash` identifica un elemento? | **No**: 25.497 elementi distinti, 4179 numeri | `ax.identity` va rifatto prima di tutto (Task 1) |
| Invio, fuoco, tabelle | `AXPress`, `AXFocused` scrivibile, `AXCellForColumnAndRow` funzionano in Safari e Chrome | Nessun tasto simulato serve |
| Avvisi dinamici | `AXLiveRegionChanged` arriva in Safari e Chrome, senza testo; `AXARIALive` dice `polite`/`assertive` | Il testo si legge dalla regione (Task 6) |
| Firefox | All'inizio nessuna `AXWebArea`; compare circa 1 s dopo `AXEnhancedUserInterface` (che risponde errore -25208) | Si chiede e si aspetta (Task 3) |

## Vincoli globali

- Su Windows non cambia nulla: le prove Windows di oggi passano **senza essere modificate** su elitedesk, a ogni
  compito che tocca `web.py`, `reader.py` o un altro modulo comune.
- Nessuna domanda a un'app dal thread del lettore senza tempo massimo (`mac.events._ask`); le letture della pagina
  stanno nel thread `pagina`.
- I tasti rapidi si prendono **solo** con il fuoco dentro la pagina della finestra davanti. Nella barra degli
  indirizzi, in un campo e in un'altra app le lettere vanno all'app.
- Ogni azione nel browser (fuoco, pressione, scorrimento) passa da `command_gate.input_allowed()`.
- Frasi nuove in inglese con `_()`, traduzione italiana, `tools/i18n.py update/compile/check` puliti.
- Righe nuove entro 120 colonne. CI solo in locale, mai GitHub Actions.
- Prove dal vivo: finestre aperte dal pilota, fuoco verificato prima di ogni tasto, e alla fine **chiudere finestre
  del browser e finestre di Terminale** usate.

## Cosa guardare nella revisione

1. **Lettere mangiate fuori dalla pagina**: Cmd+L o Cmd+Tab a metà navigazione; la lettera dopo deve arrivare al
   campo o all'altra app. Prova nel Task 4.
2. **Pagina che cambia senza cambiare titolo** (GitHub, Gmail): l'indice si rilegge e il cursore resta sullo stesso
   elemento, oppure sul più vicino. Prova nel Task 3.
3. **Finestra chiusa o browser bloccato durante la lettura**: nessuna eccezione, il lettore resta vivo. Prova nel Task 3.
4. **Cornici (`iframe`)**: un'`AXWebArea` dentro l'altra è un'unica pagina. Prova nel Task 3.
5. **Regione dinamica che cambia di continuo** (un contatore): non deve riempire la voce. Prova nel Task 6.

---

### Task 1: un numero unico per ogni elemento (`grillo/mac/ax.py`)

**File:** modifica `grillo/mac/ax.py` (`identity`, `number`); prove in `tests/test_mac_ax_identity.py` (nuovo).

**Interfacce:** produce `ax.identity(el) -> int`: uguale per due oggetti Python che indicano lo stesso elemento
(`ax.same`), diverso per elementi diversi anche a parità di `CFHash`. `ax.number(pid, window)` usa la stessa garanzia.

- [ ] **Passo 1: prove che falliscono**, con elementi finti che hanno `__hash__` uguale e `__eq__` diverso:
  - `test_two_elements_with_the_same_hash_have_two_numbers`
  - `test_the_same_element_keeps_its_number`: due oggetti uguali, stesso numero.
  - `test_the_oldest_numbers_are_forgotten`: oltre `IDENTITIES_MAX = 200_000` il registro non cresce.
  - `test_two_windows_with_the_same_hash_are_two_windows` (per `number`).
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** registro `elemento -> numero` con lucchetto. Gli oggetti AX di PyObjC funzionano come chiavi
  (`CFHash` + `CFEqual`, verificato su 27 mila elementi). Un oggetto non usabile come chiave prende `id(el)`.
- [ ] **Passo 4:** prove verdi, suite Mac intera.
- [ ] **Passo 5:** commit `fix(mac): two elements never share an identity`.

### Task 2: il motore della pagina separato da `Page` (`grillo/web.py`), senza cambiare Windows

**File:** modifica `grillo/web.py`; prove in `tests/test_web_engine.py` (nuovo, gira sui due sistemi).

**Interfacce:** `Page(voice, keys, phrase, roles, queue_up, engine=None)`; senza `engine` usa `UiaEngine()`. Un motore ha:
- `browsers: frozenset[str]` (nomi dei programmi come li dà `programs.for_window`)
- `foreground() -> int`, `window_title(hwnd) -> str`
- `build(hwnd) -> Index | None`, `build_start(hwnd, amount, seconds) -> Index | None`
- `card(el) -> dict | None` (scheda aggiornata di campo, casella, opzione)
- `focus(el) -> None`, `scroll_to(el) -> None`, `focused_element()`
- `opens(kind: int) -> bool`: vero se Invio su quel tipo lo attiva invece di passare alla scrittura (Windows: sempre falso)
- `table_size(el) -> tuple[int, int] | None`
- `table_cell(el, motion) -> Cell | str`, con `Cell(rid, text, header, row, column)` a base zero; stringhe
  `"outside"` (non in tabella) e `"edge"` (bordo)

- [ ] **Passo 1: prove** con un motore finto:
  - `test_the_page_asks_only_its_engine`: H, freccia giù, Invio su un link e su un campo, senza `user32` né `uia`.
  - `test_a_kind_that_opens_is_activated`: con `opens` vero, Invio su 50003 rende l'elemento da attivare.
  - `test_table_moves_are_said`: cella, «Table edge», «You are not in a table», intestazione solo al cambio di colonna.
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** spostare in `UiaEngine` il codice di oggi senza riscriverlo. Le funzioni del modulo che le prove
  Windows sostituiscono (`web.window_title`, `web.user32`, `web.build`, `web.build_start`) restano e il motore le
  chiama per nome: le prove di oggi devono passare intatte.
- [ ] **Passo 4:** suite Mac; prove Windows su elitedesk.
- [ ] **Passo 5:** commit `refactor: the web page asks an engine`.

### Task 3: la pagina letta sul Mac (`grillo/mac/web.py`)

**File:** crea `grillo/mac/web.py`; modifica `grillo/mac/ax.py` (`awaken` per Firefox); prove in `tests/test_mac_web.py`.

**Interfacce:** produce `grillo.mac.web.AxEngine` con l'interfaccia del Task 2; consuma `web.Index`, `web.Entry`,
`ax.identity` (Task 1). Il `rid` di una voce è `(ax.identity(el),)`, quello che `web._rid` deve ricavare anche dalla
scheda del fuoco (oggi un numero solo: `_rid` accetta un intero).

**Regole dell'indice** (una sola visita in ordine di pagina, usata dai due passi):
- Pagina: l'`AXWebArea` più esterna risalendo dal fuoco; se il fuoco è altrove, la prima scendendo dalla finestra.
- Un elemento già visto si salta; `AXColumn` e `AXListMarker` mai.
- Dentro `AXLink`, `AXButton`, `AXHeading` e `AXStaticText` si saltano i testi (il nome li contiene già); link e
  immagini dentro un titolo restano. Dentro `AXPopUpButton` non si scende.
- Tipo: `ax.uia_type`, ma `AXTextArea` vale 50004 (nella pagina è un campo). Livello: `AXValue` di `AXHeading`.
- Punti di riferimento dal sottoruolo: `AXLandmarkForm` 80001, `Main` 80002, `Navigation` 80003, `Search` 80004;
  `Banner`, `ContentInfo`, `Complementary`, `Region` → `aria` `banner`, `contentinfo`, `complementary`, `region`
  con `ref` 80000.
- `tab`: vero per link, pulsanti, campi, caselle, opzioni e menu a tendina.

- [ ] **Passo 1: prove che falliscono**, su un albero finto copiato dalla pagina di prova delle misure (intestazione,
  navigazione, due titoli, un titolo con link, modulo, elenco, tabella 2×2, piè di pagina):
  - `test_cells_under_the_columns_are_not_repeated`: «Pane» una volta sola.
  - `test_headings_landmarks_and_fields`: livelli 1 e 2, cinque punti di riferimento, i campi trovati da F ed E,
    l'area di testo compresa.
  - `test_the_text_inside_a_link_is_not_read_twice`: «un link in grassetto» è una voce sola.
  - `test_a_frame_is_part_of_the_page`
  - `test_the_first_step_stops_and_keeps_the_order`: `build_start(amount=5)` rende 5 voci, `complete` falso, uguali alle
    prime 5 di `build`.
  - `test_a_window_closed_while_reading_gives_none`: gli attributi diventano `None` a metà visita.
  - `test_a_page_read_again_keeps_the_cursor`: stesso titolo, un elemento in più prima del cursore.
  - `test_firefox_is_awakened`: `AXEnhancedUserInterface` chiesto una volta per processo, l'errore non conta.
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** scrivere `AxEngine`. `focus` scrive `AXFocused`; `scroll_to` usa `AXScrollToVisible`; `card` è
  `mac.events.describe`; `opens` è vero per 50003 (un menu a tendina sul Mac si apre con `AXPress`). `browsers`:
  Safari, Google Chrome, Microsoft Edge, Firefox (verificare i nomi che dà `programs.for_window`).
- [ ] **Passo 4:** prove verdi; misura dal vivo in sola lettura: primo passo sotto 200 ms su GitHub in Safari e Chrome.
- [ ] **Passo 5:** commit `feat(mac): web pages are read into the reader's index`.

### Task 4: la modalità di navigazione accesa nel lettore

**File:** modifica `grillo/reader.py` (`self.web`), `grillo/platform.py` (docstring, `Off` resta per Java e braille),
`grillo/app_modules/__init__.py` e `grillo/app_modules/web.py` (il modulo web anche sul Mac), `grillo/web.py`
(`_evaluate`: se il fuoco è una voce dell'indice conta il tipo della voce, non quello della scheda); prove in
`tests/test_reader_web_mac.py`.

- [ ] **Passo 1: prove che falliscono** (solo macOS, motore finto):
  - `test_the_mac_reader_has_a_web_page`: `reader.web` è una `Page` e il modulo `web` vale per Safari.
  - `test_letters_are_taken_only_inside_the_page`: fuoco nella pagina → `keys.quick_ones` pieno; fuoco nella barra
    degli indirizzi → `None`.
  - `test_switching_app_gives_the_letters_back`: da Safari a TextEdit → `quick_ones` è `None` al primo fuoco.
  - `test_a_text_area_turns_on_focus_mode`: scheda 50030, voce 50004 → «focus mode»; Esc → «browse mode».
  - `test_enter_on_a_link_presses_it`: `AXPress` sull'elemento, e non si sente «Done».
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** accendere `web.Page(..., engine=AxEngine())` sul Mac.
- [ ] **Passo 4:** suite Mac; prove Windows su elitedesk.
- [ ] **Passo 5:** commit `feat(mac): browse mode in Safari, Chrome, Edge and Firefox`.

### Task 5: tabelle

**File:** modifica `grillo/mac/web.py`; prove in `tests/test_mac_web.py`.

- [ ] **Passo 1: prove che falliscono:** `test_table_size` (`AXRowCount`, o `len(AXRows)` quando manca, come in Chrome);
  `test_ctrl_option_arrows_move_between_cells` («Costo, 2, colonna 2»); `test_the_edge_of_a_table`;
  `test_outside_a_table`; `test_a_cell_across_two_columns` (intervallo `(0, 2)`: a destra si va alla colonna 3).
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** `AXCellForColumnAndRow` con `[colonna, riga]`, posizione da `AXRowIndexRange`/`AXColumnIndexRange`,
  intestazioni da `AXColumnHeaderUIElements`, testo della cella dai suoi figli.
- [ ] **Passo 4:** prove verdi. **Passo 5:** commit `feat(mac): web tables with Ctrl+Option+arrows`.

### Task 6: avvisi dinamici

**File:** modifica `grillo/mac/events.py` (`Announcements`); prove in `tests/test_mac_events.py`.

**Interfacce:** stesso `on_notification(text, pid, "", t, interrupt)` di oggi; `pid` è quello dell'app osservata
(`self._pid`), perché l'elemento può appartenere al processo della pagina.

- [ ] **Passo 1: prove che falliscono:**
  - `test_a_polite_region_is_said_without_interrupting`
  - `test_an_assertive_region_interrupts`
  - `test_a_region_that_keeps_changing_is_said_once_it_settles`: 10 cambi in 0,5 s → solo l'ultimo testo; la stessa
    regione parla al massimo una volta ogni `REGION_EVERY = 1.0` s.
  - `test_an_empty_or_busy_region_is_silent`: testo vuoto o `AXElementBusy` vero.
- [ ] **Passo 2:** eseguirle: falliscono.
- [ ] **Passo 3:** osservare `AXLiveRegionChanged` e `AXLiveRegionCreated`; aspettare `REGION_SETTLE = 0.15` s senza altri
  cambi, poi leggere i testi della regione (al massimo 600 caratteri).
- [ ] **Passo 4:** prove verdi, suite Mac. **Passo 5:** commit `feat(mac): live regions of web pages are said`.

### Task 7: prova dal vivo, guida e chiusura

**File:** modifica `docs/macos.md`, `docs/reader.md`, `docs/it/lettore.md`; esito in `reports/2026-12-15-lettore-mac-design.md`.

- [ ] **Passo 1:** pilota sulla pagina di prova locale, in Safari, Chrome e Firefox: H, K, F, D, T, frecce, Invio su
  link e pulsante, campo (scrittura, Esc), tabella, rotore, avviso gentile e urgente. Poi Cmd+L e una lettera:
  deve finire nella barra degli indirizzi.
- [ ] **Passo 2:** GitHub e Wikipedia «United States» in Safari: tempi dal tasto alla frase. Traguardo: sotto 150 ms
  con l'indice pronto; lettere pronte entro 0,5 s dal caricamento.
- [ ] **Passo 3:** correggere gli errori trovati, ognuno con la sua prova e il suo commit.
- [ ] **Passo 4:** guida: i browser, i tasti, cosa manca. Cataloghi puliti.
- [ ] **Passo 5:** suite Mac e prove Windows su elitedesk; revisione finale dell'intero ramo.

## Fuori da questa fase

- Lettura per carattere e per parola dentro il testo della pagina (marcatori di testo di WebKit).
- Strumenti dell'assistente per le pagine (`read_page`, `ask_page`, `browse_goal`) sul Mac.
- Ricerca nella pagina, navigazione a oggetti, OCR (fase 4) e braille (fase 5).
- App che mostrano pagine senza essere browser (Mail, Teams, Slack).
