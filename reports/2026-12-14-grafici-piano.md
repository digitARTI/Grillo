# Grafici navigabili, primo rilascio (Gestione attività): piano di implementazione

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** con Grillo+Maiusc+G chi usa Grillo scorre punto per punto i grafici della scheda Prestazioni di Gestione
attività (CPU, memoria, disco, rete, GPU), con riassunto, statistiche e storia fino a 10 minuti, misurati da Grillo.

**Architecture:** un modello di grafico puro (`grillo/chart.py`), un campionatore che misura con PDH e `psutil`
(`grillo/system_meter.py`), un modulo per programma che riconosce pagina e grafici di Gestione attività dagli
`AutomationId` (`grillo/app_modules/taskmgr.py`), e una modalità di esplorazione pura (`grillo/chart_mode.py`)
che il lettore collega ai tasti catturati come fa la revisione dello schermo.

**Tech Stack:** Python 3.12, comtypes (UIA), pywin32 (`win32pdh`), psutil, pytest. Prove macOS per le parti pure,
elitedesk per PDH, UIA e la prova dal vivo.

**Spec:** `reports/Grafici navigabili design.md` (approvato dall'utente il 14 dicembre 2026). Ricerca:
`reports/Grafici plot e modelli 3D.md`.

**Fuori da questo piano:** la sorgente B (pixel, `grillo/chart_pixels.py`). Il design la mette in un secondo
rilascio e avrà un piano suo. Qui il modello e la modalità restano già pronti per lei: `Chart.approximate`,
`Chart.source == "pixel"`.

## Global Constraints

- Base: `main` **dopo l'unione della PR #50** (uiAccess). Serve `grillo/command_gate.py`. Se all'inizio la #50 non
  è unita, fermarsi e chiedere.
- Tutte le stringhe dette o mostrate con `_()` / `ngettext` / `N_()`, tradotte in `grillo/locale/it/LC_MESSAGES/grillo.po`
  (lo chiede `test_no_untranslated`); poi ricompilare `grillo.mo` come fanno gli altri compiti del progetto.
- Identificatori, commenti e docstring in inglese come il resto del codice; documenti utente in `docs/reader.md`
  e `docs/it/lettore.md`.
- Nessuna dipendenza nuova: `psutil`, `pywin32`, `comtypes` ci sono già.
- Comando: `(False, True, VK["g"])` → `"explore_chart"`, cioè Grillo+Maiusc+G. In `command_gate.READING`.
- Campionamento: una volta al secondo, 600 valori per grandezza (10 minuti). Parte quando `taskmgr.exe` va in
  primo piano, si ferma 60 secondi dopo che il processo `taskmgr.exe` non c'è più. Impostazione
  `reader.chart_meter_always` (sì/no, spenta di base, `process="lettore"`): misura sempre.
- CPU: PDH `\Processor Information(_Total)\% Processor Utility`, limitato a 100. **Non** `psutil.cpu_percent`
  (scarti di 20-30 punti rispetto a Gestione attività, misurati il 14 dicembre).
- Altre grandezze: memoria in uso con `psutil.virtual_memory()` (GB e %); disco `\PhysicalDisk(N *)\% Disk Time`
  (limitato a 100), `Disk Read Bytes/sec`, `Disk Write Bytes/sec`; rete `psutil.net_io_counters(pernic=True)`
  (differenza al secondo); GPU `\GPU Engine(*)\Utilization Percentage` sommato per motore, `\GPU Adapter
  Memory(*)\Shared Usage`.
- Unità come Gestione attività: percentuali intere; rete in bit al secondo (bps, Kbps, Mbps, Gbps, base 1000);
  disco in KB/s e MB/s (base 1024); memoria in GB con una cifra decimale. Separatore decimale della lingua.
- Lunghezza: di base 60 punti da 1 secondo; il tasto meno passa a 10 minuti (60 punti da 10 secondi: media,
  e massimo dell'intervallo); il tasto più torna ai 60 secondi.
- La fotografia del grafico si prende all'ingresso e con R; mentre si scorre non cambia.
- Frasi della modalità anche sulla barra braille, come la revisione.

## Review Focus

1. **Gestione attività aperto da poco:** meno di 60 valori, o uno solo, o nessuno. Ci si aspetta: si scorrono
   solo i punti che ci sono, e con zero punti «Nessun dato ancora, riprova tra un secondo» senza entrare.
2. **Serie piatta** (rete ferma, tutto zero): minimo = massimo, nessuna divisione per zero, andamento «stabile».
3. **Contatore che manca** (GPU senza `GPU Engine` in una macchina virtuale, disco rimovibile appena tolto):
   quel grafico dice «Grillo non misura questo grafico» e gli altri funzionano.
4. **Finestra che cambia mentre si esplora** (Alt+Tab, Gestione attività chiuso): al tasto dopo si esce con
   «La finestra è cambiata: esplorazione chiusa», come la revisione.
5. **Più dischi, più schede di rete, più GPU:** gli indici negli `AutomationId` (`disk_entry_1`, `net_entry_2`,
   `gpu_entry_1_…`) scelgono la grandezza giusta, non sempre la prima.

Ogni punto ha la sua prova nel compito che possiede il codice (segnata «Review Focus N»).

---

### Task 1: Il modello di grafico e le frasi (`grillo/chart.py`)

**Files:**
- Create: `grillo/chart.py`
- Test: `tests/test_chart.py`

**Interfaces:**
- Produces:
  - `@dataclass Series: name: str; unit: str | None; values: list[float | None]; maximum: float | None = None`
    (`unit` è uno di `"%"`, `"bps"`, `"B/s"`, `"GB"` o None; i valori sono nell'unità base: bit/s, byte/s, GB, %).
  - `@dataclass Chart: title: str; source: str; approximate: bool; seconds_per_point: float | None;
    series: list[Series]` (`source` è `"misurato"` o `"pixel"`; punto 0 il più vecchio, l'ultimo «adesso»).
  - `@dataclass Stats: minimum: float; minimum_at: int; maximum: float; maximum_at: int; mean: float;
    last: float; trend: str` (`trend` in `"rising"`, `"falling"`, `"stable"`, `"spiky"`).
  - `stats(values: list[float | None]) -> Stats | None` (None se non c'è nessun valore).
  - `trend(values: list[float]) -> str`.
  - `format_value(value: float | None, unit: str | None) -> str`.
  - `when(index: int, count: int, seconds_per_point: float | None) -> str`.
  - `point_phrase(chart: Chart, series: int, index: int) -> str`.
  - `summary_phrase(chart: Chart, series: int) -> str`.
  - `stats_phrase(chart: Chart, series: int) -> str`.
  - `resample(values: list[float | None], factor: int) -> tuple[list[float | None], list[float | None]]`
    (medie e massimi di gruppi di `factor` valori, partendo dalla fine così l'ultimo gruppo finisce «adesso»).
  - `as_text(chart: Chart) -> str` (una riga per punto, tabulazioni, intestazione con i nomi delle serie).

- [ ] **Step 1: Write the failing tests** in `tests/test_chart.py`:

```python
def test_stats_positions_and_mean():
    s = chart.stats([1, 5, None, 3])
    assert (s.minimum, s.minimum_at, s.maximum, s.maximum_at, s.last) == (1, 0, 5, 1, 3)
    assert s.mean == 3

def test_stats_empty_is_none():
    assert chart.stats([]) is None and chart.stats([None, None]) is None

def test_flat_series_is_stable():          # Review Focus 2
    s = chart.stats([0.0] * 60)
    assert s.trend == "stable" and s.minimum == s.maximum == 0

def test_trend():
    assert chart.trend(list(range(60))) == "rising"
    assert chart.trend(list(range(60, 0, -1))) == "falling"
    assert chart.trend([10] * 57 + [90, 10, 95]) == "spiky"

def test_units_like_task_manager():
    assert chart.format_value(48.4, "%") == "48%"
    assert chart.format_value(850_000, "bps") == "850 Kbps"
    assert chart.format_value(12_500_000, "bps") == "12,5 Mbps"    # con la lingua italiana
    assert chart.format_value(0, "bps") == "0 Kbps"
    assert chart.format_value(33_280, "B/s") == "32,5 KB/s"
    assert chart.format_value(1_572_864, "B/s") == "1,5 MB/s"
    assert chart.format_value(4.31, "GB") == "4,3 GB"
    assert chart.format_value(None, "%") == "nessun dato"

def test_when():
    assert chart.when(59, 60, 1) == "adesso"
    assert chart.when(46, 60, 1) == "meno 13 secondi"
    assert chart.when(0, 60, 10) == "meno 9 minuti e 50 secondi"
    assert chart.when(46, 60, None) == "punto 47 di 60"

def test_point_phrase_marks_extremes():
    c = Chart("CPU", "misurato", False, 1, [Series("Utilizzo", "%", [10, 85, 20])])
    assert chart.point_phrase(c, 0, 1) == "meno 1 secondo, 85%, massimo"

def test_summary_phrase():
    c = Chart("GPU, 3D", "misurato", False, 1, [Series("3D", "%", [2] * 47 + [87] + [40] * 11 + [34])])
    p = chart.summary_phrase(c, 0)
    assert p.startswith("Grafico GPU, 3D, ultimi 60 secondi, valori misurati da Grillo. Adesso 34%")
    assert "massimo 87%, 12 secondi fa" in p

def test_summary_approximate_says_circa():
    c = Chart("Rete", "pixel", True, None, [Series("linea 1", None, [10, 20])])
    assert "valori letti dal disegno, approssimati" in chart.summary_phrase(c, 0)
    assert "per cento dell'altezza" in chart.summary_phrase(c, 0)

def test_resample_from_the_end():
    # i gruppi partono dalla fine; il primo gruppo, incompleto, si scarta; i None non contano nella media
    assert chart.resample(list(range(25)), 10) == ([9.5, 19.5], [14, 24])
    assert chart.resample([None] * 10, 10) == ([None], [None])

def test_as_text():
    c = Chart("Rete", "misurato", False, 1, [Series("Invio", "bps", [0, 8000]), Series("Ricezione", "bps", [0, 0])])
    assert chart.as_text(c).splitlines() == ["\tInvio\tRicezione", "meno 1 secondo\t0 Kbps\t0 Kbps",
                                             "adesso\t8 Kbps\t0 Kbps"]
```

Le prove con le frasi impostano l'italiano come fanno le altre prove del progetto che controllano
testi tradotti.

- [ ] **Step 2: Run** `pytest tests/test_chart.py -v`. Expected: FAIL, `ModuleNotFoundError: grillo.chart`.

- [ ] **Step 3: Implement `grillo/chart.py`** con le interfacce sopra. Regole fissate dal design:
  - andamento: pendenza della retta dei minimi quadrati sull'ultimo terzo dei punti, moltiplicata per il numero di
    quei punti, confrontata con il 10% dell'intervallo (massimo − minimo) della serie: sopra è `"rising"`, sotto il
    negativo è `"falling"`, altrimenti `"stable"`; ma `"spiky"` vince se più di 3 punti superano la media di due
    deviazioni standard. Con intervallo zero è sempre `"stable"`.
  - rete: soglie 1000 (bps → Kbps → Mbps → Gbps), sotto 1 Kbps si dice «0 Kbps» come Gestione attività;
    disco: base 1024, KB/s sotto 1 MB/s; una cifra decimale quando il numero è sotto 100 e non intero.
  - `summary_phrase`: titolo, «ultimi 60 secondi» o «ultimi 10 minuti» (da `seconds_per_point` × numero di punti),
    «valori misurati da Grillo» o «valori letti dal disegno, approssimati», poi «Adesso X, minimo Y, massimo Z, N
    secondi fa, in salita/in calo/stabile/a picchi». Con `unit is None`: i valori in «per cento dell'altezza».
  - `point_phrase`: `when(...)`, il valore, e «massimo»/«minimo» se il punto è un estremo della serie.
  - numeri con il separatore decimale della lingua corrente (`grillo.i18n.current_language()`): virgola per `it`.

- [ ] **Step 4: Run** `pytest tests/test_chart.py -v`. Expected: PASS.

- [ ] **Step 5: Commit** `git add grillo/chart.py tests/test_chart.py && git commit -m "feat: chart model, statistics and phrases"`

### Task 2: La modalità di esplorazione (`grillo/chart_mode.py`)

**Files:**
- Create: `grillo/chart_mode.py`
- Test: `tests/test_chart_mode.py`

**Interfaces:**
- Consumes: `Chart`, `Series`, `point_phrase`, `summary_phrase`, `stats_phrase`, `resample`, `as_text` (Task 1).
- Produces:
  - `class Explorer:`
    - `__init__(self, charts: list[Chart], start: int = 0, long_charts: list[Chart] | None = None)`:
      `charts` sono i grafici della pagina nell'ordine disegnato (60 secondi); `long_charts` gli stessi a 10
      minuti (None se la sorgente non ha storia lunga).
    - `opening(self) -> list[str]`: le frasi all'ingresso (riassunto, poi il punto «adesso»).
    - `key(self, vk: int, shift: bool) -> Reply` dove
      `@dataclass Reply: phrases: list[str]; leave: bool = False; copy: str | None = None; refresh: bool = False`.
    - `replace(self, charts: list[Chart], long_charts: list[Chart] | None) -> list[str]`: nuova fotografia (R),
      resta sullo stesso istante relativo e sulla stessa serie.

- [ ] **Step 1: Write the failing tests** in `tests/test_chart_mode.py`, con grafici finti di 60 punti:

```python
def test_arrows_move_one_point():           e = Explorer([cpu]); e.key(VK["sinistra"], False) -> "meno 1 secondo, …"
def test_edges_say_start_and_now():          Home → frase del punto 0; altra Sinistra → ["Inizio"]; Destra alla fine → ["Adesso"]
def test_page_keys_move_ten():               PagSu da 59 → punto 49
def test_up_down_change_series_name_once():  Giù su Rete → "Ricezione, …"; un'altra Giù → ["Ultima linea"]
def test_tab_changes_chart():                Tab → summary del grafico 2; Maiusc+Tab torna al grafico 1
def test_m_jumps_to_max_and_shift_m_min():   M → indice del massimo; Maiusc+M → indice del minimo
def test_s_says_stats():                     S → [stats_phrase(...)]
def test_c_copies_text():                    C → Reply.copy == as_text(chart), phrases == ["Dati copiati"]
def test_minus_goes_to_ten_minutes():        meno con long_charts → riassunto «ultimi 10 minuti»; senza long_charts → ["Solo 60 secondi per questo grafico"]
def test_r_asks_refresh_and_replace_keeps_relative_time():  R → Reply.refresh; replace() resta a «meno 12 secondi»
def test_escape_leaves():                    Esc → Reply(leave=True, phrases=["Esplorazione del grafico chiusa"])
def test_few_points():                       # Review Focus 1: 3 punti → Home/Fine/frecce restano dentro 0..2
def test_chart_without_data_says_so():       # Review Focus 3: Series con values=[] → "Grillo non misura questo grafico"; Tab passa oltre
```

  Ogni prova scritta per intero con le asserzioni sulle frasi esatte di Task 1. Le frasi nuove di questo compito:
  «Inizio», «Adesso», «Prima linea», «Ultima linea», «Primo grafico», «Ultimo grafico», «Dati copiati»,
  «Solo 60 secondi per questo grafico», «Grillo non misura questo grafico», «Esplorazione del grafico chiusa».
  I tasti: `VK` da `grillo.keys` (`sinistra`, `destra`, `su`, `giu`, `pagsu`, `paggiu`, `inizio`, `fine`, `tab`,
  lettere `s`, `r`, `m`, `c`, `0x1B`, e meno/più: `VK_OEM_MINUS` 0xBD, `VK_SUBTRACT` 0x6D, `VK_OEM_PLUS` 0xBB,
  `VK_ADD` 0x6B).

- [ ] **Step 2: Run** `pytest tests/test_chart_mode.py -v`. Expected: FAIL (modulo mancante).
- [ ] **Step 3: Implement `Explorer`** in `grillo/chart_mode.py`. Stato: grafico, serie, indice, lunghezza (60 s o
  10 min). Il nome della serie o del grafico entra nella frase solo quando cambia. Nessun import di Windows:
  le prove girano su macOS.
- [ ] **Step 4: Run** `pytest tests/test_chart_mode.py tests/test_chart.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: chart explorer mode, pure`.

### Task 3: Il campionatore (`grillo/system_meter.py`)

**Files:**
- Create: `grillo/system_meter.py`
- Test: `tests/test_system_meter.py` (macOS, sorgenti finte), `tests/test_system_meter_windows.py` (PDH vero)

**Interfaces:**
- Produces:
  - `HISTORY = 600`.
  - Chiavi delle grandezze (stringhe stabili, usate da Task 4):
    `"cpu"`, `"memory_percent"`, `"memory_gb"`, `"disk_time:N"`, `"disk_read:N"`, `"disk_write:N"`,
    `"net_send:NAME"`, `"net_recv:NAME"` (NAME il nome della scheda come in `psutil`, che è quello che
    Gestione attività scrive in `sidebar_net_adapter_name_N`), `"gpu:LUID:ENGINE"` (ENGINE come in Gestione
    attività: `3D`, `Copy`, `Video Decode`, `Video Processing`, `Video Encode`...), `"gpu_shared:LUID"`.
  - `class Meter:`
    - `__init__(self, sources: list[Callable[[], dict[str, float]]] | None = None, clock=time.monotonic)`;
      senza `sources` usa quelle vere (`pdh_source()`, `psutil_source()`).
    - `sample(self) -> None`: una misura; ogni sorgente dà `{chiave: valore}`; un'eccezione di una sorgente
      si scrive nel diario una volta e non ferma le altre.
    - `history(self, key: str) -> list[float | None]` (al più 600, l'ultimo è il più recente; `[]` se la
      chiave non c'è).
    - `keys(self) -> set[str]`.
    - `start(self) -> None` / `stop(self) -> None` / `running: bool` (thread `misura-grafici`, daemon, una
      `sample()` al secondo).
  - `class MeterControl:` decide quando gira, senza thread propri: `tick(self, foreground_program: str,
    taskmgr_alive: bool, always: bool, now: float) -> None`, chiamato dal lettore a ogni cambio di primo piano
    e da un timer di 10 secondi. Avvia il `Meter` quando il programma in primo piano è `taskmgr` o `always`;
    lo ferma quando `taskmgr_alive` è falso da 60 secondi e `always` è falso.

- [ ] **Step 1: Write the failing tests** (macOS):

```python
def test_history_keeps_600():               600 + 5 sample() → len(history("cpu")) == 600, l'ultimo il più recente
def test_missing_key_is_empty():            history("gpu:x:3D") == []                       # Review Focus 3
def test_a_failing_source_does_not_stop_others():  sorgente che solleva + sorgente buona → la buona c'è
def test_key_appearing_late_starts_there(): chiave che compare al terzo sample() di 5 → len(history(k)) == 3
def test_control_starts_on_taskmgr_and_stops_60s_after_close()
def test_control_always_never_stops()
```

  (Regola fissata: una chiave che compare tardi ha una storia che comincia da quando è comparsa, senza None.)

- [ ] **Step 2: Run** `pytest tests/test_system_meter.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** `pdh_source()` apre una query `win32pdh` una volta (`OpenQuery`, `AddEnglishCounter`
  con i percorsi in inglese dei Global Constraints, così vale con Windows in ogni lingua), e a ogni chiamata
  `CollectQueryData` + `GetFormattedCounterArray(..., PDH_FMT_DOUBLE)`. Le istanze di `GPU Engine` hanno la forma
  `pid_…_luid_0x…_0x…_phys_0_eng_N_engtype_3D`: si sommano per `luid` ed `engtype`, limitando a 100. Le istanze di
  `PhysicalDisk` hanno la forma `0 C:`: N è il numero davanti. `psutil_source()` dà memoria e rete (differenza dei
  byte dal campione precedente, × 8 per i bit). Il primo campione di ogni contatore a rate si scarta (PDH vuole
  due letture).
- [ ] **Step 4: Run** `pytest tests/test_system_meter.py -v` su macOS. Expected: PASS.
- [ ] **Step 5: Windows test** `tests/test_system_meter_windows.py` (si salta fuori da Windows):
  `test_real_sources_give_cpu_memory_and_net` (dopo due `sample()` a un secondo: `"cpu"` tra 0 e 100,
  `"memory_gb"` > 0, almeno una chiave `net_send:`) e `test_cpu_close_to_processor_utility` (5 campioni,
  ognuno confrontato con una lettura indipendente dello stesso contatore: scarto ≤ 5).
  Run su elitedesk come da memoria del progetto (`C:\Tests\grillo\grafici`, venv comune). Expected: PASS.
- [ ] **Step 6: Commit** `feat: system meter for the Task Manager charts`.

### Task 4: Il modulo di Gestione attività (`grillo/app_modules/taskmgr.py`)

**Files:**
- Create: `grillo/app_modules/taskmgr.py`
- Modify: `grillo/app_modules/__init__.py` (`Registry.stock`: aggiungere `TaskManagerModule(reader)` alla lista)
- Test: `tests/test_taskmgr_module.py` (albero finto), `tests/test_taskmgr_module_windows.py` (dal vivo, Task 6)

**Interfaces:**
- Consumes: `Chart`, `Series` (Task 1); `Meter.history`, chiavi (Task 3).
- Produces:
  - `@dataclass ChartRef: aid: str; title: str; keys: list[tuple[str, str, str]]` (per ogni serie: chiave del
    meter, nome della serie, unità), `rect: tuple[int, int, int, int]`.
  - `page_charts(root: Node) -> tuple[list[ChartRef], int]`: i grafici della pagina aperta e l'indice da cui
    partire (quello che contiene il focus, se c'è; altrimenti 0). `Node` è un piccolo protocollo con
    `aid`, `name`, `cls`, `rect`, `children`, `selected` (`grillo/app_modules/taskmgr.py` lo definisce e ha
    l'adattatore da elemento UIA; le prove usano nodi finti).
  - `build_charts(refs: list[ChartRef], meter: Meter, points: int = 60, factor: int = 1) -> list[Chart]`
    (con `factor=10` usa `resample` di Task 1 sulla storia intera).
  - `class TaskManagerModule(Module): programs = frozenset({"taskmgr"})` con
    `charts_here(self, d: dict, window: int) -> tuple[list[Chart], list[Chart], int] | None` (60 secondi,
    10 minuti, indice di partenza; None se la scheda Prestazioni non è aperta).
  - Nella classe base `Module` (in `grillo/app_modules/__init__.py`): `charts_here(...) -> None` di base.

  La tabella degli `AutomationId` (dall'esplorazione del 14 dicembre, `reports/Grafici navigabili design.md`,
  «Prima di tutto»):

  | pulsante selezionato | grafici (in ordine) | chiavi |
  |---|---|---|
  | `dashSidebarCpuButton` | `primaryCpuChart` | `cpu` |
  | `dashSidebarMemoryButton` | il primo `chart` della pagina | `memory_gb` (e `memory_percent` nel riassunto) |
  | `disk_entry_N` | `disk_time_N`, `disk_util_N` | `disk_time:N`; `disk_read:N` + `disk_write:N` |
  | `net_entry_N` | `net_activity_N` | `net_send:NAME` + `net_recv:NAME`, NAME da `sidebar_net_adapter_name_N` |
  | `gpu_entry_…` | `mul_eng_…_K` in ordine, poi `shr_mem_…` | `gpu:LUID:ENGINE` con ENGINE dal pulsante `sel_eng_…_K`; `gpu_shared:LUID` |

  Il pulsante selezionato è quello con lo stato «selezionato» nella barra `performancetab_graphs`; se nessuno lo
  è, quello il cui nome è uguale al `resourceTitle` della pagina. La LUID della GPU: l'implementatore la ricava
  confrontando il nome dell'adattatore (`resourceName`) con le istanze PDH; con una sola GPU è l'unica LUID.

- [ ] **Step 1: Write the failing tests** con alberi finti costruiti dai file dell'esplorazione:
  `test_cpu_page`, `test_disk_page_has_two_charts`, `test_network_page_two_series_named_by_adapter`,
  `test_gpu_page_engines_in_order_then_shared_memory`, `test_second_disk_and_second_nic_use_their_index`
  (Review Focus 5), `test_focus_on_a_chart_starts_there`, `test_other_tab_gives_none`,
  `test_build_charts_with_missing_key_gives_empty_series` (Review Focus 3).
- [ ] **Step 2: Run** `pytest tests/test_taskmgr_module.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** il modulo e l'aggancio in `Registry.stock`.
- [ ] **Step 4: Run** `pytest tests/test_taskmgr_module.py tests/test_chart*.py -v`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: Task Manager module finds the charts of the Performance tab`.

### Task 5: Il comando nel lettore, impostazione, guida e traduzioni

**Files:**
- Modify: `grillo/commands.py` (COMMANDS, CATEGORIES «Reading the screen as an image, and labels», EXPLANATIONS,
  `_chart_keys()` e una voce in `_without_grillo()` come quella della revisione)
- Modify: `grillo/command_gate.py` (`"explore_chart"` in `READING`)
- Modify: `grillo/reader.py` (metodo `explore_chart`, `_typing_for == "grafico"` in `_capture`, `MeterControl`
  chiamato al cambio di primo piano e ogni 10 secondi, braille)
- Modify: `grillo/settings.py` (`add("reader.chart_meter_always", "si_no", False, N_("Measure the system charts
  always"), "generale", N_("Grillo measures CPU, memory, disk, network and GPU only while Task Manager is open. "
  "On: it measures always, so the history is there before you open it."), process="lettore")`)
- Modify: `docs/reader.md`, `docs/it/lettore.md`, `grillo/locale/grillo.pot`, `grillo/locale/it/LC_MESSAGES/grillo.po`
- Test: `tests/test_reader_chart.py` (lettore finto, `Reader.for_tests`)

**Interfaces:**
- Consumes: `Explorer`, `Reply` (Task 2); `MeterControl`, `Meter` (Task 3); `Module.charts_here` (Task 4).
- Produces: `Reader.explore_chart(self) -> None`.

  Comportamento fissato:
  - `explore_chart`: chiede al modulo del primo piano `charts_here(self._last_element or {}, window)`. None →
    «Non trovo un grafico qui». Tutti i grafici vuoti → «Nessun dato ancora, riprova tra un secondo» (Review Focus 1).
    Altrimenti crea l'`Explorer`, mette `self._typing_for = "grafico"`, la cattura dei tasti come la revisione, e
    dice `opening()`.
  - In `_capture` con `"grafico"`: se la finestra in primo piano non è più quella dell'ingresso → esce con
    «La finestra è cambiata: esplorazione chiusa» (Review Focus 4); altrimenti `Explorer.key`. `Reply.copy` va
    negli appunti con lo stesso aiuto che usa già il lettore per copiare testo; `Reply.refresh` rifà
    `charts_here` e chiama `replace`; `Reply.leave` toglie la cattura.
  - Le frasi vanno anche sulla barra braille come in `_go_review`.

- [ ] **Step 1: Write the failing tests** in `tests/test_reader_chart.py` con un modulo finto che dà due grafici:
  `test_no_chart_here`, `test_no_data_yet`, `test_enter_says_summary_and_now`, `test_keys_go_to_explorer`,
  `test_window_change_closes`, `test_escape_releases_capture`, `test_copy_goes_to_clipboard`.
  Più, in `tests/test_commands*.py` esistenti, nulla da aggiungere: `test_every_command_is_classified` (Windows)
  copre già `command_gate`.
- [ ] **Step 2: Run** `pytest tests/test_reader_chart.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** le modifiche dei file sopra; traduzioni italiane di tutte le stringhe nuove dei
  Task 1, 2, 5; ricompilare `grillo.mo`.
- [ ] **Step 4: Run** la suite intera su macOS `pytest -q`. Expected: tutto PASS (o saltato fuori da Windows).
- [ ] **Step 5: Run** la suite intera su elitedesk. Expected: PASS, compreso `test_every_command_is_classified`.
- [ ] **Step 6: Commit** `feat: Grillo+Shift+G explores the Task Manager charts`.

### Task 6: Prova dal vivo su elitedesk

**Files:**
- Create: `tests/test_taskmgr_module_windows.py` (si salta se `taskmgr` non è aperto o non si legge: è una prova
  per la sessione grafica, non per la suite di ogni giorno; marcata come le altre prove dal vivo del progetto)
- Note: `reports/2026-12-14-grafici-prova-dal-vivo.md`

- [ ] **Step 1:** Controllare che nella sessione di adminmatto non girino NVDA, Arnia o un altro Grillo.
- [ ] **Step 2:** Installare il pacchetto con l'installazione per tutti gli utenti, come ha fatto la PR #50, solo
  con il permesso dell'utente per le modifiche di sicurezza (certificato, Program Files, attività). Se l'utente non
  lo dà: prova con un lettore elevato (`also_injected=True`, `Reader` avviato da un'attività pianificata con livello
  massimo nella sessione di adminmatto), che vede lo stesso albero.
- [ ] **Step 3:** Con Gestione attività su CPU, Memoria, Disco 0, Ethernet e GPU 0, per ciascuna pagina:
  Grillo+Maiusc+G, frecce, Tab, S, meno, più, C, Esc. Scrivere ogni frase con l'ora (diario di `Speaker.say`).
  Confrontare «adesso» con il testo scritto da Gestione attività (`cpuUsage`, `netSend`, `netReceive`,
  `disk_time`, `gpuUsage`): scarto atteso ≤ 5 punti per le percentuali.
- [ ] **Step 4:** Ripetere con il tema scuro di Windows (impostazione dell'utente: chiedere prima di cambiarla, e
  rimetterla com'era).
- [ ] **Step 5:** Pulire elitedesk (disinstallare, togliere attività, svuotare `C:\Tests\grillo\grafici`) e
  scrivere il resoconto in `reports/2026-12-14-grafici-prova-dal-vivo.md`.
- [ ] **Step 6: Commit** `test: live check of the chart explorer in Task Manager`.
