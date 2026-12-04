# Parole inglesi: dizionario integrato — piano di lavoro

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Grillo esce con un elenco di parole inglesi frequenti già riscritte perché una voce italiana le dica bene, e il dizionario dell'utente vince sempre.

**Architecture:** L'elenco è un file JSON dentro `grillo/risorse/`, nello stesso formato del dizionario dell'utente. `dizionario.Pronuncia.carica()` lo unisce alle voci dell'utente prima di costruire le espressioni regolari che ha già; tutto il resto (lettore, assistente) passa da `Pronuncia` e non cambia. Un'impostazione lo spegne.

**Tech Stack:** Python, `re`, `json`, pytest. Nessuna libreria nuova.

**Spec:** `docs/superpowers/specs/2026-12-04-parole-inglesi-design.md`

## Global Constraints

- Ramo nuovo `parole-inglesi` da `main` (non da `elenco-voci`).
- Codice, commenti, nomi e messaggi di commit in italiano, nello stile del progetto (`area: che cosa cambia`).
- Ogni file Python nuovo comincia con le due righe `# SPDX-License-Identifier: GPL-3.0-or-later` e `# Copyright (C) 2026 digitARTI`.
- Una voce dell'utente vince sempre su una integrata con la stessa parola.
- Una parola che esiste anche in italiano non entra nell'elenco integrato.
- La sostituzione non deve farsi sentire: la voce di Windows risponde in 6-56 ms a frase.
- Le prove di logica pura girano ovunque: `python -m pytest tests -q`.

## Review Focus

1. **Maiuscole:** «DOWNLOAD» e «Download» si riscrivono come «download» (Task 1, `test_non_guarda_le_maiuscole`).
2. **Parola dentro una più lunga:** «downloads», «updated» restano come sono (Task 1, `test_solo_parole_intere`).
3. **Apostrofo e punteggiatura:** «l'update.», «(browser)» si riscrivono (Task 1, `test_apostrofo_e_punteggiatura`).
4. **File integrato mancante o rotto:** Grillo parla lo stesso con il solo dizionario dell'utente (Task 1, `test_file_integrato_rotto`).
5. **Eco dei caratteri:** nessuna voce integrata è una lettera sola, così scrivere una lettera non dice altro (Task 2, `test_voci_ben_formate`).

---

### Task 1: `Pronuncia` unisce l'elenco integrato a quello dell'utente

**Files:**
- Modify: `grillo/dizionario.py`
- Modify: `grillo/impostazioni.py` (accanto a `lettore.voce_windows`, riga ~212)
- Modify: `grillo/nucleo.py:81`, `grillo/assistente.py:207`
- Create: `grillo/risorse/pronuncia_inglese.json` (per ora solo `[]`)
- Test: `tests/test_dizionario.py`

**Interfaces:**
- Produces:
  - `dizionario.INTEGRATO: Path` = `grillo/risorse/pronuncia_inglese.json`
  - `dizionario.leggi_integrate(f: Path | None = None) -> list[dict]` — stesse regole e stessa forma di `leggi_voci`; file mancante o illeggibile: `[]` e un avviso nel log.
  - `dizionario.unisci(integrate: list[dict], utente: list[dict]) -> list[dict]` — le integrate la cui parola (`scritto.casefold()`) non è tra quelle dell'utente, poi tutte quelle dell'utente.
  - `Pronuncia(voci: list[dict] | None = None, integrate: list[dict] | None = None)` e `carica(voci=None, integrate=None)`.
  - Impostazione `lettore.parole_inglesi` (`si_no`, predefinito `True`).

- [ ] **Step 1: Scrivi le prove che falliscono** in `tests/test_dizionario.py`

```python
from grillo import dizionario as d
from grillo import impostazioni

INT = [{"scritto": "download", "detto": "daunlod", "maiuscole": False},
       {"scritto": "update", "detto": "apdeit", "maiuscole": False},
       {"scritto": "browser", "detto": "brauser", "maiuscole": False}]


def test_integrate_riscrivono():
    assert d.Pronuncia([], INT)("Il download è finito") == "Il daunlod è finito"


def test_utente_vince():
    utente = [{"scritto": "Download", "detto": "scarico", "maiuscole": False}]
    assert d.Pronuncia(utente, INT)("download e update") == "scarico e apdeit"


def test_utente_annulla_con_detto_uguale():
    utente = [{"scritto": "update", "detto": "update", "maiuscole": False}]
    assert d.Pronuncia(utente, INT)("un update") == "un update"


def test_non_guarda_le_maiuscole():
    assert d.Pronuncia([], INT)("DOWNLOAD Download") == "daunlod daunlod"


def test_solo_parole_intere():
    assert d.Pronuncia([], INT)("downloads updated") == "downloads updated"


def test_apostrofo_e_punteggiatura():
    assert d.Pronuncia([], INT)("l'update. (browser)") == "l'apdeit. (brauser)"


def test_voci_date_senza_integrate_non_leggono_il_file():
    # chi passa solo le voci (come tools/prova_unica.py) non riceve l'elenco integrato
    assert d.Pronuncia([])("download") == "download"


def test_file_integrato_rotto(tmp_path):
    f = tmp_path / "rotto.json"
    f.write_text("{non json", encoding="utf-8")
    assert d.leggi_integrate(f) == []
    assert d.leggi_integrate(tmp_path / "manca.json") == []


def test_interruttore_spegne(tmp_path, monkeypatch):
    f = tmp_path / "integrato.json"
    f.write_text('[{"scritto": "download", "detto": "daunlod"}]', encoding="utf-8")
    monkeypatch.setattr(d, "INTEGRATO", f)
    monkeypatch.setattr(d, "file", lambda: tmp_path / "dizionario.json")
    monkeypatch.setattr(impostazioni, "leggi", lambda chiave: True)
    assert d.Pronuncia()("download") == "daunlod"
    monkeypatch.setattr(impostazioni, "leggi", lambda chiave: False)
    assert d.Pronuncia()("download") == "download"


def test_impostazione_dichiarata():
    # dallo schema, non dal file dell'utente: la prova non dipende dal PC su cui gira
    assert impostazioni._schema()["lettore.parole_inglesi"].predefinito is True
```

- [ ] **Step 2: Lanciale e guardale fallire**

Run: `python -m pytest tests/test_dizionario.py -q`
Expected: FAIL (`Pronuncia` non accetta `integrate`, `leggi_integrate` non esiste)

- [ ] **Step 3: Scrivi il codice**

In `grillo/dizionario.py`:
- `INTEGRATO`, `leggi_integrate`, `unisci` come nel blocco Interfaces. `leggi_voci` e `leggi_integrate` condividono la parte che legge e ripulisce un file (niente codice doppio).
- `Pronuncia.carica(voci=None, integrate=None)`:
  - `voci is None`: legge dal disco `leggi_voci()` e, se `impostazioni.leggi("lettore.parole_inglesi")`, `leggi_integrate()`; altrimenti nessuna integrata.
  - `voci` date: usa `integrate or []`, senza toccare il disco.
  - poi costruisce le espressioni regolari che ha già su `unisci(integrate, voci)`.
- Aggiorna il docstring del modulo: due righe sull'elenco integrato e su chi vince.

In `grillo/impostazioni.py`, subito dopo `lettore.voce_windows`:

```python
add("lettore.parole_inglesi", "si_no", True, "Parole inglesi comuni dette bene", "voce_lettore",
    "Grillo conosce le parole inglesi più usate nei programmi, come download e browser, e le fa dire bene "
    "alla voce italiana. Vale anche per la voce dell'assistente. Le parole del tuo dizionario di pronuncia "
    "vincono sempre.", processo="tutti", subito=True)
```

In `grillo/nucleo.py:81` e `grillo/assistente.py:207`: il dizionario si ricarica quando tra le chiavi cambiate c'è `"dizionario"` **oppure** `"lettore.parole_inglesi"`.

Crea `grillo/risorse/pronuncia_inglese.json` con `[]`.

- [ ] **Step 4: Lancia tutte le prove**

Run: `python -m pytest tests -q`
Expected: PASS, comprese quelle che c'erano

- [ ] **Step 5: Commit**

```bash
git add grillo/dizionario.py grillo/impostazioni.py grillo/nucleo.py grillo/assistente.py grillo/risorse/pronuncia_inglese.json tests/test_dizionario.py
git commit -m "dizionario: un elenco integrato di parole, su cui vince quello dell'utente"
```

---

### Task 2: l'elenco delle parole inglesi

**Files:**
- Modify: `grillo/risorse/pronuncia_inglese.json`
- Modify: `docs/lettore.md` (un paragrafo vicino a dove si parla della voce)
- Test: `tests/test_dizionario.py`

**Interfaces:**
- Consumes: `dizionario.leggi_integrate()`, `dizionario.INTEGRATO`, `Pronuncia` del Task 1.

- [ ] **Step 1: Scrivi le prove che falliscono**

```python
import json
import re
import time

# Parole che esistono anche in italiano: non devono mai entrare nell'elenco.
ITALIANE = {"come", "sale", "fine", "more", "pace", "dove", "cane", "mare", "male", "case", "due", "sole",
            "note", "base", "pure", "rate", "ago", "pane", "dare", "fare", "care", "cave", "rose", "lame",
            "nove", "date", "mine", "pile", "code", "tale", "tende", "estate", "camera", "piano", "data",
            "video", "radio", "menu", "audio", "in", "a", "i", "o", "e", "no", "me", "re", "su"}


def test_elenco_abbastanza_ricco():
    assert len(d.leggi_integrate()) >= 500


def test_voci_ben_formate():
    grezze = json.loads(d.INTEGRATO.read_text(encoding="utf-8"))
    scritti = [v["scritto"].casefold() for v in grezze]
    assert len(scritti) == len(set(scritti)), "doppioni"
    for v in grezze:
        assert set(v) <= {"scritto", "detto", "maiuscole"}
        assert len(v["scritto"]) >= 2 and v["scritto"] == v["scritto"].strip().lower()
        assert v["detto"].strip() and v["detto"] != v["scritto"]
        assert re.fullmatch(r"[a-zàèéìòù' -]+", v["detto"]), v


def test_nessuna_parola_italiana():
    assert not {v["scritto"].casefold() for v in d.leggi_integrate()} & ITALIANE


def test_non_si_fa_sentire():
    p = d.Pronuncia([], d.leggi_integrate())
    frase = "Apri il browser, scarica il file dal link e fai il download dell'update. " * 3
    inizio = time.perf_counter()
    for _ in range(100):
        p(frase)
    assert (time.perf_counter() - inizio) / 100 < 0.002  # 2 ms su una frase di 200 caratteri
```

- [ ] **Step 2: Lanciale e guardale fallire**

Run: `python -m pytest tests/test_dizionario.py -q`
Expected: FAIL su `test_elenco_abbastanza_ricco` (l'elenco è vuoto)

- [ ] **Step 3: Scrivi l'elenco** in `grillo/risorse/pronuncia_inglese.json`, una voce per riga, in ordine alfabetico, senza il campo `maiuscole`.

Regole per scegliere e riscrivere:
- Dentro: termini che si incontrano nelle interfacce in italiano e nomi di programmi e servizi molto diffusi, che una voce italiana letta con le regole italiane storpia.
- Fuori: le parole di `ITALIANE`; le parole che lette all'italiana vanno già bene (settings, desktop, podcast, internet, software, zoom, film, sport, web); le sigle.
- La riscrittura usa solo lettere minuscole italiane e si legge con le regole italiane: «c» dura con `c`/`ch`, «sh» con `sc`/`sci`, «w» con `u`, «y» con `i`, «k» con `c`/`ch`. Niente accenti se non sull'ultima lettera.
- Il plurale o il derivato entra solo se si incontra davvero (es. «cookies»), come voce a sé.

Stile e partenza (da completare fino ad almeno 500 voci):

| scritto | detto | scritto | detto |
|---|---|---|---|
| download | daunlod | upload | aplod |
| update | apdeit | browser | brauser |
| share | scer | cloud | claud |
| release | rilis | feedback | fidbec |
| backup | becap | touchpad | tacpad |
| touchscreen | tacscrin | screenshot | scrinsciot |
| shortcut | sciortcat | username | iuserneim |
| workspace | uorcspeis | newsletter | niusletter |
| wireless | uairles | bluetooth | blutut |
| cookie | cuchi | cache | casc |
| driver | draiver | firewall | faieruol |
| homepage | ompeig | layout | leiaut |
| timeout | taimaut | toolbar | tulbar |
| plugin | plaghin | refresh | rifresc |
| standby | stendbai | streaming | striming |
| playlist | pleilist | privacy | praivasi |
| google | gugol | chrome | crom |
| youtube | iutub | whatsapp | uotsap |
| facebook | feisbuc | teams | tims |
| outlook | autluc | github | ghitab |
| iphone | aifon | word | uord |
| excel | ecsel | powerpoint | pauerpoint |
| onedrive | uandraiv | microsoft | maicrosoft |

- [ ] **Step 4: Aggiungi il paragrafo a `docs/lettore.md`**: che cos'è l'elenco, dove sta il file, che il dizionario dell'utente vince, come annullare una riscrittura («detto» uguale a «scritto»), come spegnerlo (`lettore.parole_inglesi`).

- [ ] **Step 5: Lancia tutte le prove**

Run: `python -m pytest tests -q`
Expected: PASS. Se `test_non_si_fa_sentire` fallisce, in `Pronuncia` le voci di una sola parola passano a una ricerca in un dizionario parola per parola e l'espressione regolare resta per quelle di più parole.

- [ ] **Step 6: Commit**

```bash
git add grillo/risorse/pronuncia_inglese.json docs/lettore.md tests/test_dizionario.py
git commit -m "dizionario: le parole inglesi più comuni, già riscritte per la voce italiana"
```

---

### Task 3: strumento per ascoltare l'elenco

**Files:**
- Create: `tools/prova_parole.py`
- Modify: `docs/sviluppo.md` (una riga tra gli strumenti di prova)

**Interfaces:**
- Consumes: `dizionario.leggi_integrate()`, `parlato.Voce`.

- [ ] **Step 1: Scrivi `tools/prova_parole.py`**, sul modello di `tools/bench_voci.py` (intestazione, `sys.path`, import di `grillo.eventi`).

```
.venv\Scripts\python tools\prova_parole.py              tutte le parole, una alla volta
.venv\Scripts\python tools\prova_parole.py --da cloud   riprende da una parola
.venv\Scripts\python tools\prova_parole.py --elenco     le stampa soltanto, senza voce
```

Per ogni voce: stampa `scritto -> detto`, dice la parola com'è scritta, una pausa, poi la riscrittura, con la voce del lettore scelta nelle impostazioni e **senza** dizionario di pronuncia (`voce.pronuncia = None`), poi aspetta un tasto:
- Invio: va bene, avanti;
- `x`: da rivedere; `q`: esce.

Alla fine stampa le parole segnate con `x`, una per riga. La funzione che legge gli argomenti e quella che sceglie da dove partire sono pure e separate dal parlare.

- [ ] **Step 2: Provalo senza voce**

Run: `python tools/prova_parole.py --elenco`
Expected: una riga `scritto -> detto` per voce, nello stesso numero dell'elenco; esce con 0

- [ ] **Step 3: Aggiungi la riga a `docs/sviluppo.md`** e fai il commit

```bash
git add tools/prova_parole.py docs/sviluppo.md
git commit -m "strumenti: prova_parole fa ascoltare le parole inglesi prima e dopo la riscrittura"
```

---

### Task 4: ascolto su Windows (lo fa una persona)

Non è automatizzabile: le riscritture si giudicano a orecchio.

- [ ] Con la voce di Windows, con Piper e con Kokoro (assistente): `tools\prova_parole.py`, segnando le parole che suonavano già bene o che la riscrittura peggiora.
- [ ] Togli o correggi le voci segnate in `grillo/risorse/pronuncia_inglese.json`; `python -m pytest tests -q` resta verde (se l'elenco scende sotto 500, abbassa la soglia della prova al numero vero).
- [ ] Se con Kokoro la maggior parte peggiora: l'elenco integrato si salta per quella voce (punto aperto della spec) e si apre un lavoro a parte.
- [ ] `tools\bench_lettore.py` prima e dopo: i tempi a frase non cambiano in modo apprezzabile.
