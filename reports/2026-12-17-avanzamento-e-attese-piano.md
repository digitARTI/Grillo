# Avanzamento, fine delle attese e focus: piano di implementazione

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** durante un'operazione lunga Grillo dice a voce ogni 10%, poi la fine e dove si trova il focus.

**Architecture:** la logica è pura (`grillo/progress.py`): riceve fotografie delle barre e dice che cosa annunciare.
Un thread a parte (`grillo/progress_probe.py`) interroga i programmi con un limite di tempo. Una parte del lettore
(`grillo/reader_progress.py`, come `reader_chart.py`) decide quando guardare e porta il risultato a voce e braille.

**Tech Stack:** Python 3.12, comtypes (UI Automation), user32 via ctypes, pytest. Nessuna dipendenza nuova.

**Spec:** `reports/2026-12-17-avanzamento-e-attese-design.md`

## Global Constraints

- Solo Windows: con `platform.MAC` o `self.secure` la funzione non parte.
- Mai una domanda a un programma dal thread del lettore o dal callback di Windows.
- Mai spostare il focus. Mai "Completato" se la barra non è arrivata al massimo.
- Gli annunci di avanzamento usano `interrupt=False`.
- Soglie: decina 10, intervallo 5 s, durata minima 3 s, ripetizione senza percentuale 30 s, fermo 30 s, massimo stabile
  1 s, focus assente 1 s, operazioni seguite al massimo 4. Tutte costanti con nome in `grillo/progress.py`.
- Testi in inglese dentro `_()`, italiano in `grillo/locale`; nei log i testi dello schermo passano da `said()`.
- Ogni `except Exception` attorno a una domanda a un programma chiama `unexpected.note()` o scrive nel log.
- Codice, commenti e commit in inglese. Niente file fuori da `grillo\`: `BASE` non cambia.
- Le prove `*_windows.py` e quelle dal vivo si lanciano su elitedesk in `C:\Tests\grillo\avanzamento`, con un solo
  lettore acceso e senza chiudere programmi di altre sessioni.

## Frasi

| Inglese, in `_()` | Italiano |
|---|---|
| `{percent} percent` (già presente) | quella già presente |
| `Operation in progress` | Operazione in corso |
| `Stalled at {percent}` | Fermo al {percent} |
| `Completed` | Completato |
| `Progress bar gone at {percent}` | Barra di avanzamento scomparsa al {percent} |
| `The window of the operation closed` | Finestra dell'operazione chiusa |
| `Wait over` | Attesa terminata |
| `No active element, press Tab` | Nessun elemento attivo, premi Tab |

`{percent}` è il testo già composto ("40 per cento").

## Precisazioni al progetto

- **Lettura periodica.** Una barra senza percentuale non manda cambi di valore: oltre agli eventi serve cercare le
  barre nella finestra davanti ogni 5 secondi. Se la ricerca dura più di 200 ms, ogni 30.
- **Nome che cambia.** Fuori da un'attesa si riguarda solo un pulsante, al massimo ogni 5 secondi, ignorando i cambi
  di sole cifre. Altrimenti un pulsante con un cronometro parlerebbe di continuo.

## Review Focus

1. **Testo con un contatore** ("Tempo rimasto: 4 s"): alla fine non è un testo nuovo, cambiano solo le cifre. Task 2.
2. **Installatore con più fasi**, la barra torna a zero prima di 1 secondo al massimo: nessun "Completato" intermedio. Task 2.
3. **Programma bloccato a metà:** un giro senza risposta non è una barra scomparsa e non annuncia la fine. Task 2.
4. **Barra con minimo e massimo uguali o valore non numerico:** vale come senza percentuale, senza errori. Task 3.
5. **Tasto premuto mentre arriva l'esito:** l'avanzamento in attesa si scarta, l'esito si sente una volta sola. Task 4.

---

### Task 1: Riprodurre il problema dal vivo

**Files:**
- Create: `tools/bench_progress.py`
- Create: `reports/2026-12-17-avanzamento-prova-dal-vivo.md`

**Interfaces:**
- Produces: `python tools/bench_progress.py [--report FILE] [--play] [scenario ...]`. Scenari: `percent`, `marquee`,
  `vanish`, `phases`, `closed`, `focus-disabled`, `focus-renamed`, `background`. Il rapporto JSON ha per ogni scenario
  `name`, `said` (elenco di `[secondi, testo]`), `winevents` (conteggio per tipo) e `uia` (valore letto).

- [ ] **Step 1: scrivere il banco.** Sul modello di `bench_reader.py` (lettore vero, muto, `outcome.py`). La finestra
  è in un processo figlio, con una barra `msctls_progress32` creata da `win32gui`: le barre di tkinter non sono
  esposte. `marquee` usa `PBS_MARQUEE`; `focus-renamed` cambia "Avanti" in "Fine" senza spostare il focus;
  `focus-disabled` disattiva il pulsante attivo. Ogni operazione dura 12 secondi.
- [ ] **Step 2: lanciarlo su elitedesk.** Atteso: `said` senza percentuali né fine in tutti gli scenari.
- [ ] **Step 3: osservare programmi veri** con lo stesso ascolto: una copia in Esplora file (almeno 4 GB creati
  apposta) e un installatore Inno Setup o NSIS. Annotare classe della finestra, tipo 50012 presente o no,
  valore/minimo/massimo, eventi ricevuti e durata della ricerca.
- [ ] **Step 4: scrivere il rapporto** con i risultati. **Fermarsi e avvisare il proprietario** se il problema non si
  riproduce, o se né gli eventi né la ricerca vedono la barra di Esplora file: il progetto andrebbe rivisto.
- [ ] **Step 5: commit** `test(reader): live bench for progress bars and long waits`.

### Task 2: La logica degli annunci

**Files:**
- Create: `grillo/progress.py`
- Test: `tests/test_progress.py`

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class Bar:
    key: tuple            # RuntimeId, or (hwnd,) without one
    name: str
    percent: float | None # None: no percentage
    area: int

@dataclass(frozen=True)
class Look:
    window: int
    title: str
    front: bool
    alive: bool           # the window still exists
    answered: bool        # False: the program did not answer, nothing is concluded
    bars: tuple[Bar, ...] = ()
    texts: tuple[str, ...] = ()

@dataclass(frozen=True)
class Said:
    kind: str             # "progress" | "end"
    window: int
    text: str

class ProgressWatch:
    def look(self, looks: list[Look], now: float) -> list[Said]: ...
    def tracked(self) -> set[int]: ...   # windows to look at again
    def waiting(self) -> bool: ...       # a wait is under way

def new_texts(before: tuple[str, ...], after: tuple[str, ...]) -> list[str]: ...
```

- [ ] **Step 1: scrivere le prove**, con `i18n.set_language("en")` come in `test_teracopy.py` e questo aiuto:

```python
def run(watch, *steps, **common):
    """steps: (seconds, percent or None, changes to the Look); all that is said, as (seconds, kind, text)."""
```

| Prova | Letture (secondi: valore) | Atteso |
|---|---|---|
| `test_every_ten_percent_is_said` | 0:0, 1:2, 6:12, 12:23 | `10 percent` a 6, `20 percent` a 12 |
| `test_skipped_tens_say_only_the_last` | 0:0, 1:5, 6:47 | solo `40 percent` |
| `test_five_seconds_between_two` | 0:0, 1:5, 3:11, 4:21, 8:31 | `10 percent` a 3, `30 percent` a 8 |
| `test_a_still_bar_is_not_a_wait` | 0:60, 40:60, poi sparita | niente |
| `test_one_change_is_not_a_wait` | 0:60, 5:70, poi sparita | niente |
| `test_a_short_operation_is_silent` | 0:0, 1:50, 2:100, 3.5:100 | niente |
| `test_stalled_is_said_once` | 0:0, 2:20, 4:41, 35:41, 70:41 | `40 percent` a 4, `Stalled at 41 percent` a 35, poi niente |
| `test_without_percentage` | None a 0, 3, 20, 33 | `Operation in progress` a 3 e 33 |
| `test_completed_after_one_second` | 0:0, 4:50, 8:100, 9:100, 10:100 | `Completed` a 9, una volta |
| `test_a_new_phase_is_not_the_end` | 0:0, 4:50, 8:100, 8.5:0, 14:12 | nessun `end`; `10 percent` a 14 |
| `test_gone_before_the_end` | 0:0, 4:40, 8:70, poi sparita | `Progress bar gone at 70 percent` |
| `test_window_closed` | 0:0, 4:40, 8:70, poi `alive=False` | `The window of the operation closed` |
| `test_closed_at_the_maximum_is_completed` | 0:0, 4:50, 8:100, poi `alive=False` | `Completed` |
| `test_wait_over_without_percentage` | None a 0, 5, poi sparita | `Wait over` |
| `test_new_texts_take_the_place_of_the_outcome` | a 100 per 1 s, testi da `("Copying",)` a `("Disk full",)` | `Disk full`, non `Completed` |
| `test_a_counter_is_not_a_new_text` | testi da `("4 s left",)` a `("0 s left",)` | `Completed` |
| `test_no_answer_concludes_nothing` | 0:0, 4:40, 8:`answered=False`, 9:45 | nessun `end` |
| `test_background_says_only_the_end` | avviata davanti, poi `front=False` fino a 100, titolo `Setup` | solo `Setup: Completed` |
| `test_never_in_front_is_ignored` | sempre `front=False` | niente |
| `test_at_most_four` | cinque finestre davanti in momenti diversi | `len(tracked()) == 4`, esce la più vecchia |
| `test_the_named_bar_wins_then_the_largest` | due barre insieme | segue quella con il nome; senza nomi, la più grande |

  Dove l'atteso è una fine, la prova guarda solo i `Said` di tipo `end`. Al massimo non si dice mai `100 percent`.

- [ ] **Step 2: lanciare** `pytest -q tests/test_progress.py`. Atteso: FAIL, modulo mancante.
- [ ] **Step 3: scrivere `grillo/progress.py`.** I testi "prima" sono quelli dell'ultima lettura che li aveva, con la
  barra presente. La durata minima di 3 secondi si misura fino al massimo, non fino alla conferma. `new_texts` confronta dopo aver tolto le cifre, ignora testi vuoti, ne dà al massimo 3 e 300
  caratteri in tutto. Un valore che scende azzera decine, massimo e fermo, non la durata né
  il conto delle crescite.
- [ ] **Step 4: rilanciare.** Atteso: PASS su Mac.
- [ ] **Step 5: commit** `feat(reader): what to say of a progress bar over time`.

### Task 3: Leggere le barre senza fermare il lettore

**Files:**
- Create: `grillo/progress_probe.py`
- Modify: `grillo/events.py` (`_Asker` accanto a `_background`, `Signals.__init__` e `_one`, nuove letture dopo `descendants`)
- Test: `tests/test_progress_probe.py`, `tests/test_progress_windows.py`

**Interfaces:**
- Consumes: `Bar`, `Look` del Task 2.
- Produces:
  - `events.progress_bars(hwnd: int) -> list[Bar] | None`: None se il programma non risponde entro 1 secondo.
  - `events.window_texts(hwnd: int) -> tuple[str, ...]`: i nomi di testi ed etichette visibili, al massimo 60.
  - `events.percent(value, low, high) -> float | None`: pura.
  - `events.Signals(..., on_change: Callable[[int, int], None] | None = None)`: `on_change(kind, hwnd)` per valore
    (0x800E), stato (0x800A) e nome (0x800C), dal thread che legge la coda.
  - `progress_probe.Probe(done: Callable[[list[Look], dict | None, float], None])` con
    `ask(windows: list[int], front: int, texts: bool, focus: bool) -> bool`: False, senza accodare, se la lettura
    precedente non è finita. `done` riceve fotografie, elemento attivo (solo se chiesto) e durata in secondi.

- [ ] **Step 1: scrivere le prove pure.**

```python
def test_percent():
    assert percent(5, 0, 10) == 50.0
    assert percent(150, 100, 200) == 50.0
    assert percent(12, 0, 10) == 100.0
    assert percent(5, 5, 5) is None
    assert percent("x", 0, 10) is None
    assert percent(float("nan"), 0, 10) is None

def test_a_second_question_is_refused_while_the_first_is_stuck(): ...
    # progress_bars blocked on an Event: ask() is True, then False at once (under 50 ms); True again once released

def test_no_answer_is_marked(): ...          # progress_bars -> None: Look.answered is False, alive is True
def test_a_closed_window_is_marked(): ...    # IsWindow -> False: alive is False, the program is not asked
def test_teracopy_and_browsers_are_skipped(): ...
    # classes TeraCopy3, Chrome_WidgetWin_1, MozillaWindowClass: no question, no Look
```

- [ ] **Step 2: scrivere le prove Windows** in `test_progress_windows.py`, con una `msctls_progress32` vera: 30 su 0-100
  dà `percent == 30.0`; `PBS_MARQUEE` dà `None`; `PBM_SETPOS` fa arrivare `on_change(0x800E, hwnd)`.
- [ ] **Step 3: lanciare.** Atteso: FAIL per nomi mancanti.
- [ ] **Step 4: implementare.** La ricerca usa `FindAllBuildCache` sui discendenti con tipo 50012 visibili. Il
  proprio `_Asker("grillo-progress")` evita di trattenere le domande del focus. Per ogni finestra si controlla prima
  `IsHungAppWindow` sulla finestra stessa: `hung()` guarda solo quella davanti. Una barra marquee che espone
  comunque un intervallo si riconosce dallo stile della finestra classica.
- [ ] **Step 5: rilanciare** sul Mac e su elitedesk. Atteso: PASS.
- [ ] **Step 6: commit** `feat(reader): read progress bars on a thread of their own`.

### Task 4: Avanzamento e fine, a voce e in braille

**Files:**
- Create: `grillo/reader_progress.py`
- Modify: `grillo/reader.py` (`_JOBS`, basi di `Reader`, `__init__`, `_state`, `_watch_turn`, `_key`, `_without_focus`)
- Modify: `grillo/settings.py` (dopo `reader.chart_meter_always`)
- Modify: `grillo/locale/grillo.pot`, `grillo/locale/it/LC_MESSAGES/grillo.po` e `.mo`
- Test: `tests/test_reader_progress.py`

**Interfaces:**
- Consumes: `ProgressWatch`, `Said`, `Probe`, `Signals.on_change`.
- Produces: `class ProgressFollow` con `_progress_turn(now: float) -> None`, `_progress_changed(kind: int, hwnd: int) -> None`,
  `_progress_read(looks: list[Look], focused: dict | None, took: float, t: float) -> None` (lavoro `"avanzamento"` della coda).
  Impostazione `reader.progress`, scelte `("voice", "end", "off")`, predefinita `"voice"`, sezione `generale`,
  `process="lettore"`, `immediately=True`; nome "Progress of operations", scelte "Voice every 10%", "Only the end", "Off".

- [ ] **Step 1: scrivere le prove** con `fake_reader`, una `Probe` finta e orari dati:
  - `test_progress_does_not_interrupt`: `10 percent` detto con `interrupt=False` e passato a `braille.message`.
  - `test_while_speaking_only_the_newest_waits`: con `voice.speak()` vero arrivano 10 e 20; quando tace si dice solo `20 percent`.
  - `test_a_key_drops_the_waiting_progress`: 10 in attesa, un tasto, la voce tace: niente.
  - `test_the_outcome_comes_before_the_focus`: esito `Completed`, focus da "Avanti" a "Fine": una sola frase,
    `Completed. Fine, pulsante` (ruolo nella lingua della prova), e l'esito anche in braille.
  - `test_the_outcome_alone_if_the_focus_stays`: stesso focus: `Completed`, e il focus non ripetuto.
  - `test_the_outcome_in_the_background_does_not_look_at_the_focus`: si dice `Setup: Completed`, `_verify` resta 0.
  - `test_only_the_end`, `test_off`: con "end" solo l'esito; con "off" `Probe.ask` non riceve finestre per le barre.
  - `test_never_on_mac_nor_secure`: nessuna `Probe` creata.
  - `test_a_burst_of_values_asks_once`: 500 `_progress_changed` in un secondo, una sola `ask`.
  - `test_the_search_slows_down_when_it_is_slow`: `took=0.3`, la ricerca dopo avviene a 30 s e non a 5.
- [ ] **Step 2: lanciare.** Atteso: FAIL.
- [ ] **Step 3: implementare.** `_progress_turn` parte da `_watch_turn`. Le finestre seguite si leggono ogni secondo,
  quella davanti quando cambia, a un evento di valore e ogni 5 secondi. I testi si chiedono alla prima lettura e
  quando la barra è al massimo o manca. L'esito in primo piano riusa `_speak_with_focus`, che lo unisce al focus
  successivo, e mette `_verify` a ora. La barra braille riceve l'esito con `braille.message`.
- [ ] **Step 4: traduzioni:** `tools/i18n.py update`, tradurre come in "Frasi", `compile`, `check`. Babel è in
  `requirements-dev.txt`.
- [ ] **Step 5: lanciare** `pytest -q tests` e `ruff check`. Atteso: PASS.
- [ ] **Step 6: commit** `feat(reader): say the progress and the end of long operations`.

### Task 5: Il focus dopo l'attesa

**Files:**
- Modify: `grillo/reader_progress.py`, `grillo/reader.py` (`_state`)
- Test: `tests/test_reader_progress.py`

**Interfaces:**
- Consumes: `_progress_changed(kind, hwnd)`, `Probe.ask(..., focus=True)`, `focus.empty`, `focus.root`.
- Produces: `_focus_probed(d: dict | None, t: float) -> None`.

- [ ] **Step 1: scrivere le prove:**
  - `test_a_button_renamed_without_a_key`: "Avanti" diventa "Fine" senza tasti: `Fine, pulsante`, anche con `reader.progress` "off".
  - `test_a_button_disabled_without_a_key`: si dice lo stato non disponibile, una volta.
  - `test_the_same_focus_is_not_said_again`.
  - `test_a_counter_in_the_name_is_quiet`: "Chiamata 00:12", poi "Chiamata 00:13": niente.
  - `test_renames_at_most_every_five_seconds`: tre nomi in 3 secondi, una frase.
  - `test_no_active_element_after_the_end`: vuoto per 1 s: `No active element, press Tab`, una volta.
  - `test_an_element_that_arrives_within_a_second`: si dice solo l'elemento.
  - `test_no_active_element_without_a_wait_is_quiet`.
  - `test_a_key_in_the_meantime_wins`: tasto dopo la domanda: il risultato si scarta.
- [ ] **Step 2: lanciare.** Atteso: FAIL.
- [ ] **Step 3: implementare.** L'elemento attivo si chiede alla `Probe` ogni secondo durante un'attesa e per 5 secondi
  dopo la fine. Altrimenti solo a un cambio di stato o nome della finestra dell'ultimo focus. Il risultato diverso
  mette `("guarda", t)` in coda, così parla il percorso che già esiste.
- [ ] **Step 4: lanciare** `pytest -q tests`. Atteso: PASS.
- [ ] **Step 5: commit** `feat(reader): say where the focus is when a wait ends`.

### Task 6: Prova dal vivo, tempi e documenti

**Files:**
- Modify: `docs/reader.md`, `docs/it/lettore.md`, `docs/configuration.md`, `docs/it/configurazione.md`, `CHANGELOG.md`
- Modify: `reports/2026-12-17-avanzamento-prova-dal-vivo.md`
- Delete, prima dell'unione: questo piano (in `main` i piani non restano)

- [ ] **Step 1: tutte le prove su elitedesk**, comprese le `*_windows.py`. Atteso: nessun fallimento nuovo rispetto a `main`.
- [ ] **Step 2: `bench_progress.py`** su tutti gli scenari. Atteso: le frasi della specifica, una volta ciascuna.
- [ ] **Step 3: programmi veri** del Task 1, e quelli indicati dagli utenti se sono arrivati.
- [ ] **Step 4: caccia ai falsi annunci:** 10 minuti con un lettore multimediale, Questo PC, Impostazioni e mixer del
  volume. Atteso: nessun avanzamento. Se un brano viene annunciato, aggiungere una prova al Task 2 e correggere.
- [ ] **Step 5: tempi dei tasti** con `bench_reader.py`, tre giri prima e tre dopo, con una barra in movimento.
  Atteso: mediana e p95 entro 5 ms da prima.
- [ ] **Step 6: correggere le soglie** se l'ascolto lo chiede, aggiornando specifica e prove insieme.
- [ ] **Step 7: documenti** in inglese e italiano: che cosa si sente, l'impostazione, i limiti (Mac, pagine web, barre
  disegnate dal programma).
- [ ] **Step 8: commit** `docs: progress of long operations`.
