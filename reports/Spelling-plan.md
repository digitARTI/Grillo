# Spelling — piano di implementazione

> **Per chi esegue:** SOTTO-SKILL RICHIESTA: superpowers:subagent-driven-development (consigliata) o superpowers:executing-plans, un task alla volta. I passi usano le caselle (`- [ ]`).

**Obiettivo:** Grillo compita la riga, la parola, il carattere, la selezione, il focus, l'elemento raggiunto, il titolo e l'ultima frase detta, premendo due o tre volte, con alfabeti fonetici italiani (tradizionale, cantanti, calciatori, politici) e NATO in inglese.

**Architettura:** un modulo puro `grillo/spelling.py` trasforma un testo in pezzi da dire e conta le pressioni; i dati degli alfabeti stanno in file JSON per lingua. Lo `Speaker` impara a dire un pezzo più lento e con una pausa dopo, a ricordare l'ultima frase e a tenere pronti i pezzi corti con tutti i motori. Il `Reader` conta le pressioni e smista tra lettura, spelling e fonetica.

**Tecnologie:** Python 3.12, pytest; Windows UI Automation, Piper, SAPI5, OneCore (già presenti). Nessuna dipendenza nuova.

**Design:** [reports/Spelling-design.md](Spelling-design.md). Ricerca: [reports/Spelling.md](Spelling.md).

## Vincoli globali

- Regola delle pressioni: 1 legge, 2 compitano, 3 compitano in fonetico. Opzione "compita alla prima pressione": 1 compita, 2 fonetica. Opzione "fonetica alla seconda pressione": 2 fonetica, 3 non aggiunge niente.
- Il conteggio è per **metodo** (L e Freccia su si sommano), vale per la tastiera e i tasti braille; il canale dell'assistente conta sempre 1.
- Impostazioni esatte: `keyboard.repeat_time` intero ms 200-5000, predefinito 500; `keyboard.spell_first_press` sì/no, no; `keyboard.phonetic_second_press` sì/no, no; `reader.spelling_alphabet` scelta `traditional|singers|footballers|politicians`, `traditional`; `reader.spelling_rate` intero -5..0, -2; `reader.spelling_pause` intero ms 0-1000, 250; `reader.capital_beep` sì/no, no. Le prime tre in "tastiera", le altre in "voce_lettore", tutte `process="lettore", immediately=True`.
- Maiuscole: italiano "{lettera} maiuscola" (dopo), inglese "capital {letter}" (prima), come pezzo **separato** dal nome della lettera.
- Limite: oltre 500 caratteri si avvisa e si legge normalmente.
- Campi password: mai compitati ("campo password, non si compita").
- Fonetica: le lettere senza parola nell'alfabeto usano il nome della lettera, **mai** una parola inglese. L'alfabeto segue `general.language`.
- Ogni pezzo di spelling si dice con `raw=True, written=True`.
- Stringhe nuove con `_()` / `N_()` e traduzione in `grillo/locale/it/LC_MESSAGES/grillo.po` (poi `python tools/i18n.py compile`).
- Le prove `*_windows.py` si lanciano su elitedesk (`ssh elitedesk`, cartella `C:\Tests\grillo\spelling`, ambiente `C:\Tests\grillo\.venv`), le altre anche su macOS.

## Da rivedere con attenzione

1. **Grafemi composti:** "é" scritta come e + accento combinante, emoji con ZWJ (👨‍👩‍👧), bandiere (🇮🇹), carnagione (👍🏽). Ognuno è **un** pezzo. Prova in Task 1.
2. **Spazi in mezzo e in fondo:** "a b " → "a", "spazio", "bi" (lo spazio finale cade). Prova in Task 1.
3. **Terza pressione dopo una pausa lunga:** due pressioni veloci e una terza dopo 1 s ricominciano da 1. Prova in Task 1 (`PressCounter`).
4. **Comando dall'assistente due volte di fila:** non compita mai. Prova in Task 3.
5. **Testo vuoto o nessun elemento:** K senza campo di testo, X subito dopo l'avvio, Tab senza focus: si dice il messaggio di sempre, niente eccezioni. Prove in Task 3 e Task 4.

---

### Task 1: Dati degli alfabeti e modulo `spelling`

**File:**
- Crea: `grillo/risorse/spelling/it.json`, `grillo/risorse/spelling/en.json`
- Crea: `grillo/spelling.py`
- Prova: `tests/test_spelling.py` (gira anche su macOS)

**Interfacce prodotte:**
- File JSON per lingua: `{"letters": {"a": "a", "b": "bi", …}, "accented": {"à": "a accento grave", …}, "capital": "{letter} maiuscola", "alphabets": {"traditional": {"a": "Ancona", …}, …}, "default": "traditional"}`. In `en.json`: `"capital": "capital {letter}"`, un solo alfabeto `"nato"` (Alfa, Bravo, Charlie, Delta, Echo, Foxtrot, Golf, Hotel, India, Juliett, Kilo, Lima, Mike, November, Oscar, Papa, Quebec, Romeo, Sierra, Tango, Uniform, Victor, Whiskey, X-ray, Yankee, Zulu). Gli alfabeti italiani sono **esattamente** la tabella del design; le lettere tra parentesi lì sono **assenti** dal JSON (si ricade su `letters`). I nomi delle lettere italiane partono da `_LETTERS` di `grillo/languages/it.py:166`, completati per a-z.
- `ALPHABETS: tuple[str, ...] = ("traditional", "singers", "footballers", "politicians")`
- `MAX_LENGTH = 500`
- `def graphemes(text: str) -> list[str]` — senza dipendenze: un carattere base più i seguenti combinanti (`unicodedata.combining`), selettori di variante (U+FE00-FE0F), modificatori di carnagione (U+1F3FB-1F3FF), sequenze unite da ZWJ (U+200D), coppie di indicatori regionali.
- `def pieces(text: str, language: str, phonetic: bool, alphabet: str, symbols: Mapping[str, str]) -> list[str]` — un elenco di frasi da dire, una o due per grafema. Maiuscola: due pezzi (nome, poi la parola "maiuscola" in italiano; in inglese prima "capital"); cifre come cifra; spazio → `symbols[" "]`; spazi finali tolti; testo vuoto → `[_("empty")]`; simboli da `symbols`; altri caratteri → nome Unicode in minuscolo (`unicodedata.name`) o `_("symbol")`.
- `def pieces_marked(text, language, phonetic, alphabet, symbols) -> list[tuple[str, bool]]` — come `pieces`, con True sul pezzo del nome di una lettera maiuscola (serve al bip del Task 3). `pieces` restituisce solo i testi di `pieces_marked`.
- `def all_pieces(language: str, alphabet: str, symbols: Mapping[str, str]) -> list[str]` — tutti i pezzi possibili (nomi, accentate, parola delle maiuscole, cifre, simboli, parole dell'alfabeto), per la pre-sintesi.
- `def character_code(c: str) -> str` — `_("{decimal}, hexadecimal {hex}")` con hex maiuscolo senza "0x".
- `def mode(presses: int, spell_first: bool, phonetic_second: bool) -> str` → `"read" | "spell" | "phonetic"`.
- `def character_mode(presses: int) -> str` → `"read" | "phonetic" | "code"` (le due opzioni non si applicano al carattere: è già "compitato").
- `class PressCounter: def press(self, method: str, t: float, window_s: float) -> int` — 1 se il metodo è diverso dal precedente o se `t - ultimo > window_s`, altrimenti precedente + 1.
- `def alphabet_name(key: str) -> str` per le etichette delle scelte.

- [ ] **Passo 1: prove che falliscono** in `tests/test_spelling.py`:

```python
def test_graphemes_keep_composed_characters_together():
    assert graphemes("e\u0301a") == ["e\u0301", "a"]
    assert graphemes("👨\u200d👩\u200d👧x") == ["👨\u200d👩\u200d👧", "x"]
    assert graphemes("🇮🇹👍🏽") == ["🇮🇹", "👍🏽"]

def test_italian_pieces(italian):
    sym = {" ": "spazio", "@": "chiocciola"}
    assert pieces("Bè 1@ ", "it", False, "traditional", sym) == ["bi", "maiuscola", "e accento grave", "spazio", "1", "chiocciola"]
    assert pieces("ab", "it", True, "traditional", sym) == ["Ancona", "Bologna"]
    assert pieces("hk", "it", True, "singers", sym) == ["acca", "cappa"]       # assenti: nome della lettera
    assert pieces("", "it", False, "traditional", sym) == [_("empty")]

def test_english_is_nato_and_capital_first(english):
    assert pieces("Ab", "en", True, "traditional", {}) == ["capital", "Alfa", "Bravo"]

def test_alphabet_words_start_with_their_letter():
    for name in ALPHABETS:
        for letter, word in load("it")["alphabets"][name].items():
            assert word[0].lower() == letter

def test_modes():
    assert [mode(n, False, False) for n in (1, 2, 3, 4)] == ["read", "spell", "phonetic", "phonetic"]
    assert [mode(n, True, False) for n in (1, 2, 3)] == ["spell", "phonetic", "phonetic"]
    assert [mode(n, False, True) for n in (1, 2, 3)] == ["read", "phonetic", "phonetic"]
    assert [character_mode(n) for n in (1, 2, 3, 4)] == ["read", "phonetic", "code", "code"]

def test_press_counter():
    c = PressCounter()
    assert [c.press("read_line", t, 0.5) for t in (0.0, 0.3, 0.6)] == [1, 2, 3]
    assert c.press("read_line", 1.7, 0.5) == 1
    assert c.press("read_title", 1.8, 0.5) == 1

def test_character_code():
    assert character_code("é") == _("{decimal}, hexadecimal {hex}").format(decimal=233, hex="E9")
```

(Le fixture `italian`/`english` sono quelle già usate in tests/test_languages.py; `load(code)` legge il JSON.)

- [ ] **Passo 2:** `python -m pytest tests/test_spelling.py -q` → FALLISCE (modulo assente).
- [ ] **Passo 3:** scrivere i due JSON e `grillo/spelling.py` con le interfacce sopra.
- [ ] **Passo 4:** `python -m pytest tests/test_spelling.py tests/test_no_untranslated.py -q` → PASSA (aggiungere le stringhe nuove a grillo.po e compilare).
- [ ] **Passo 5:** commit `feat: spelling data and pure spelling module`.

### Task 2: La voce dice pezzi di spelling e ricorda l'ultima frase

**File:**
- Modifica: `grillo/speech.py` (`Speaker.say` :165, `say_assistant` :205, `prepare` :260, ciclo della voce :384-424, `windows()` :375, `_prepare_one` :434, `_synthesize_piper` :490)
- Prova: `tests/test_speech_windows.py`

**Interfacce prodotte:**
- `Speaker.say(..., speed_offset: int = 0, pause_ms: int = 0, remember: bool = True, beep: str | None = None)` — i valori viaggiano nel dict `stages` come `"_velocita"`, `"_pausa"` e `"_bip"`, tolti dal ciclo come già `"al_via"`. `beep` è il nome di un suono di `_SOUNDS` (speech.py:721) messo **davanti** all'audio della frase nel ciclo della voce: `Speaker.sound()` non va bene, perché scrive subito nell'audio e suonerebbe prima delle lettere ancora in coda. Si aggiunge `"maiuscola": ((1500, 40),)` a `_SOUNDS`. Velocità effettiva: `max(SPEED[0], self.speed + speed_offset)`, per Piper e per `voice.Rate`. Dopo l'ultimo pezzo della frase si accodano `pause_ms` di silenzio (zeri int16 alla frequenza dello stream).
- `Speaker.last_text: str` — ultimo testo di `say` con `remember=True` e di `say_assistant`.
- `Speaker.prepare(phrases: list[str], spelling: list[str] = (), spelling_offset: int = 0)` — sostituisce l'elenco come oggi, ma tiene due serie: `phrases` alla velocità della voce, `spelling` alla velocità `speed + spelling_offset`. `_to_prepare` diventa una lista di coppie (testo, velocità).
- Cache per **tutti i motori**: `windows()` usa la stessa `_cache`/`_recent` con chiave `(testo, velocità, True)` per i testi di al massimo `_SHORT_CHUNK` caratteri; `_prepare_one` funziona anche senza Piper (il timeout della coda vale per tutti). La pulizia tiene **entrambe** le velocità (normale e di spelling).
- `change_speed()` rifà entrambe le serie.

- [ ] **Passo 1: prove che falliscono** (stile di tests/test_speech_windows.py, voce reale in muto con `GRILLO_MUTE=1`):
  - `test_spelling_piece_is_slower_and_followed_by_silence`: con lo stesso testo "bi", `speed_offset=-2, pause_ms=250` produce più campioni di quello normale, e gli ultimi 250 ms dell'audio accodato sono zeri.
  - `test_last_text_skips_unremembered`: `say("ciao")`, `say("x", remember=False)` → `last_text == "ciao"`; `say_assistant("risposta", 1)` → `last_text == "risposta"`.
  - `test_prepare_keeps_both_speeds`: dopo `prepare(["a"], ["bi"], -2)` e preparazione completata, in `_cache` ci sono `("a", speed, True)` e `("bi", speed - 2, True)`.
  - `test_beep_goes_before_its_sentence_in_order`: `say("a")`, poi `say("bi", interrupt=False, beep="maiuscola")` → nell'audio accodato il bip (1500 Hz) sta dopo i campioni di "a" e prima di quelli di "bi".
  - `test_windows_engine_uses_cache`: con il motore OneCore, la seconda `say("bi")` non chiama la sintesi (contatore su `voice.Speak` finto).
- [ ] **Passo 2:** lanciare su elitedesk `python -m pytest tests/test_speech_windows.py -q` → le quattro FALLISCONO.
- [ ] **Passo 3:** implementare come sopra.
- [ ] **Passo 4:** su elitedesk tutta la suite `python -m pytest -q tests` → PASSA.
- [ ] **Passo 5:** commit `feat(speech): spelling pieces, last text, cache for every engine`.

### Task 3: Pressioni contate, impostazioni e spelling sui comandi esistenti

**File:**
- Modifica: `grillo/settings.py` (`_schema()` :227, sezioni tastiera :332 e voce lettore :300)
- Modifica: `grillo/reader.py` (`_state` :401, `_command` :1393, `_bar_action` :812, canale :1597-1601, `read_focus` :1400, `read_title` :1405, `read_selection` :1648, `read_line` :1652, `object_current` :1711, pre-sintesi :343, `_settings_changed` :2055, eco password :1092, job `_assistant_answer`)
- Modifica: `grillo/commands.py` (`_explanations()` :154 per L, Shift+S, Tab, Shift+O, T)
- Modifica: `docs/reader.md`, `docs/it/lettore.md` (righe di quei cinque comandi), `grillo/locale/it/LC_MESSAGES/grillo.po`
- Prova: `tests/test_spelling_windows.py` (crea), `tests/test_settings.py`, `tests/conftest.py` (`_FakeVoice` :80: accetta i nuovi argomenti di `say`, tiene `last_text` come lo `Speaker` e ha `prepare(phrases, spelling=(), spelling_offset=0)` e `sound(name)` che non fanno niente)

**Interfacce:**
- Consuma: Task 1 (`pieces`, `mode`, `PressCounter`, `MAX_LENGTH`), Task 2 (`say(speed_offset, pause_ms, remember)`, `prepare(..., spelling, spelling_offset)`, `last_text`).
- Produce:
  - `Reader._presses: int` — pressioni del comando in corso (1 di default).
  - `Reader._run_command(method: str, t: float, counted: bool) -> None` — unico punto da cui passano `_command`, `_bar_action` (kind "command") e il canale; `counted=False` solo per il canale. Imposta `_presses` con `PressCounter.press(method, t, read("keyboard.repeat_time") / 1000)` e poi chiama il metodo dentro `_with_echo`.
  - `Reader._read_or_spell(text: str | None, empty: str, prefix: str = "") -> None` — `mode(self._presses, …)`: "read" dice `prefix + text` come oggi; "spell"/"phonetic" chiama `_spell(text, phonetic)`.
  - `Reader._spell(text: str, phonetic: bool) -> None` — campo password del `_last_element` → `_("password field, it is not spelled")`; oltre `MAX_LENGTH` → `_("Too long to spell")` e lettura normale; altrimenti un `say` per pezzo: il primo con `interrupt=True`, gli altri `interrupt=False`, tutti con `raw=True, written=True, remember=False, speed_offset=read("reader.spelling_rate"), pause_ms=read("reader.spelling_pause")` e la stessa `generation`. Con `reader.capital_beep` il pezzo della lettera maiuscola si dice con `beep="maiuscola"` (Task 2). Per questo `pieces` va chiamato in una forma che sappia quale pezzo è una maiuscola: `pieces_marked(...) -> list[tuple[str, bool]]` in `spelling.py` (stessa logica di `pieces`, il bool vale True sul nome di una lettera maiuscola); `pieces` ne prende solo i testi. In braille va **una sola** volta il testo originale.
  - Per Tab e Shift+O si compita `LABELS.name(d) or d["nome"]`, e se è vuoto `d["valore"]`.
  - L'eco della digitazione (reader.py:1092-1115) passa `remember=False`; "asterisco" diventa `_("star")`.
  - Il job `_assistant_answer` imposta anche `self.voice.last_text` al testo ricevuto (risposte Kokoro).
  - La pre-sintesi (reader.py:343) aggiunge `spelling=all_pieces(lingua, alfabeto scelto, CHARACTERS)` e `spelling_offset=read("reader.spelling_rate")`; `_settings_changed` la rifà per `reader.spelling_alphabet`, `reader.spelling_rate`, `general.language`.

- [ ] **Passo 1: prove che falliscono** in `tests/test_spelling_windows.py` (fixture `fake_reader`, modulo testo finto come in tests/test_modules_windows.py:285-316, che dà "Ciao" come riga; le pressioni si simulano con `fake_reader._run_command("read_line", t, True)`). Una prova per riga:
  - L ×1 → ultimo detto `"Ciao"`; L ×2 → ultimi detti `["ci", "maiuscola", "i", "a", "o"]`; L ×3 (alfabeto tradizionale) → `["Como", "maiuscola", "Imola", "Ancona", "Otranto"]`.
  - Freccia su e L si sommano (stesso metodo `read_line`).
  - Seconda pressione dopo `repeat_time` + 0,1 s → lettura normale.
  - `keyboard.spell_first_press=True`: L ×1 compita.
  - Canale: due messaggi `{"t": "comando", "nome": "read_line"}` di fila → due letture, nessuno spelling.
  - `_run_command("read_line", …)` da braille (`_bar_action("command:read_line")` due volte) → compita.
  - Campo password: Shift+S ×2 → `_("password field, it is not spelled")`.
  - Testo di 501 caratteri ×2 → `_("Too long to spell")` seguito dalla lettura.
  - Tab ×2 su un pulsante "OK" → `["o", "maiuscola", "cappa", "maiuscola"]`.
  - Tab ×2 senza focus → `_("No element has focus")`.
  - In `tests/test_settings.py`: le sette chiavi esistono con tipo, predefinito e limiti dei Vincoli globali.
- [ ] **Passo 2:** su elitedesk `python -m pytest tests/test_spelling_windows.py tests/test_settings.py -q` → FALLISCONO.
- [ ] **Passo 3:** implementare le interfacce sopra; aggiornare spiegazioni e guide dei cinque comandi ("premuto due volte compita, tre volte in fonetico").
- [ ] **Passo 4:** su elitedesk tutta la suite → PASSA (anche test_commands_windows, test_no_untranslated, test_string_lookups).
- [ ] **Passo 5:** commit `feat(reader): repeated presses spell line, selection, focus, object and title`.

### Task 4: Comandi nuovi K, Shift+K e X

**File:**
- Modifica: `grillo/commands.py` (`_commands()` :65, `_categories()` :132 categoria "Reading", `_explanations()` :154)
- Modifica: `grillo/reader.py` (tre metodi nuovi vicino a `read_line`)
- Modifica: `docs/reader.md`, `docs/it/lettore.md`, `grillo.po`
- Prova: `tests/test_spelling_windows.py`

**Interfacce:**
- Consuma: Task 3 (`_read_or_spell`, `_spell`, `_presses`), Task 1 (`character_mode`, `character_code`, `pieces`), Task 2 (`last_text`).
- Produce, in `_commands()`:
  - `(False, False, VK["k"]): ("read_word", "K", _("the word with the cursor"))` — `module.text_at_cursor(d, events.WORD)`, strip; `None` → `_("There is no text to read here")`.
  - `(False, True, VK["k"]): ("read_character", _("Shift plus K"), _("the character with the cursor"))` — `events.CHARACTER`; "read" → `character(c)`; "phonetic" → `pieces(c, …, phonetic=True)`; "code" → `character_code(c)`.
  - `(False, False, VK["x"]): ("spell_last", "X", _("spells the last thing said"))` — 1 pressione compita `voice.last_text`, 2 in fonetico (con `spell_first_press` irrilevante); vuoto → `_("Nothing to spell")`.

- [ ] **Passo 1: prove che falliscono:** K ×1 su "Ciao mondo" con cursore in "mondo" → `"mondo"`; K ×2 → `["emme", "o", "enne", "di", "o"]`; Shift+K ×1/×2/×3 su "é" → `character("é")`, `["e accento acuto"]`, `character_code("é")`; X dopo `say("codice 4B")` → pezzi di "codice 4B"; X dopo un'eco di digitazione → compita la frase precedente all'eco; X all'avvio → `_("Nothing to spell")`; K senza campo di testo → `_("There is no text to read here")`.
- [ ] **Passo 2:** su elitedesk → FALLISCONO.
- [ ] **Passo 3:** implementare; guide e spiegazioni per K, Shift+K, X.
- [ ] **Passo 4:** su elitedesk tutta la suite → PASSA.
- [ ] **Passo 5:** commit `feat(reader): word, character and last-sentence spelling commands`.

### Task 5: Prova dal vivo e registrazioni per l'ascolto

**File:**
- Crea: `tools/record_alphabets.py` — per una lingua e un motore, sintetizza ogni pezzo di ogni alfabeto con la voce del lettore e scrive un WAV per alfabeto (`<lingua>-<motore>-<alfabeto>.wav`, pezzi separati dalla pausa di spelling) in una cartella data. Si prova lanciandolo (Passo 3), senza prove pytest.

- [ ] **Passo 1:** su elitedesk, prova dal vivo (procedura della memoria [[prove-lettore-su-reborn]], adattata a elitedesk) (tasti iniettati, Blocco note in primo piano): L ×1/×2/×3, K, Shift+K, Shift+S, Tab, X, con Insert e con BlocMaiusc, a 500 ms e a 1500 ms. Atteso: le sequenze delle prove del Task 3 e 4 si sentono nei log della voce (`Speaker.spoken`).
- [ ] **Passo 2:** controllare con Piper, SAPI5 e OneCore che `_trim` non tagli l'inizio di "a", "e", "o", "i", "acca" (durata del pezzo > 120 ms) e che la pausa si senta.
- [ ] **Passo 3:** `python tools/record_alphabets.py --language it --out C:\Tests\grillo\spelling\alfabeti` per i tre motori, e `--language en` per NATO; copiare i WAV sul Mac e mandarli all'utente con SendUserFile.
- [ ] **Passo 4:** **fermarsi**: la release aspetta l'ascolto dell'utente. Le correzioni toccano solo i JSON del Task 1.
- [ ] **Passo 5:** commit `tools: record spelling alphabets for listening`.
