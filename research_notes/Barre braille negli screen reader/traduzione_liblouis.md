# Traduzione braille (testo -> celle e ritorno) per Grillo: liblouis e italiano

Stato al 5 dicembre 2026. Ultima release liblouis: v3.40.0 (pubblicata 2026-12-01, NEWS datata 2026-11-30). NVDA master usa come submodule il commit liblouis `de59b546...` = tag v3.40.0. Fonti primarie lette: sorgenti GitHub di liblouis (tables/, doc/liblouis.texi, liblouis.h.in, python/louis/__init__.py.in, NEWS, README) e di NVDA (louisHelper.py, brailleTables/__tables.py, braille/regions/base.py, braille/regions/textInfo.py, braille/input/inputHandler.py).

## 1. API liblouis, binding Python, uso in NVDA, licenza, packaging, thread safety, latenza

### Takeaway
liblouis offre tutto ciò che serve a uno screen reader: `lou_translate` restituisce le mappe posizione input->output e output->input più la posizione del cursore, le modalità `compbrlAtCursor`/`dotsIO`/`ucBrl`/`partialTrans`, e un modulo Python ctypes ufficiale (`louis`). È LGPL-2.1+ (compatibile con GPL-3.0), distribuito con zip win32/win64 precompilati, ma **non è thread-safe**: va chiamato da un solo thread o dietro un lock.

### Cited Findings
**Firme e parametri**
- `lou_translateString(tableList, inbuf, *inlen, outbuf, *outlen, typeform, spacing, mode)`; `lou_translate` aggiunge `outputPos`, `inputPos`, `cursorPos`. `outputPos` ha almeno `inlen` elementi e contiene, per ogni posizione di input, la posizione in `outbuf`; `inputPos` (almeno `outlen` elementi) contiene per ogni cella la posizione nell'input; `cursorPos` in ingresso è la posizione del cursore nel testo, in uscita quella nelle celle. Ogni parametro dopo `outlen` può essere NULL. — [liblouis.texi, sez. lou_translate](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- `tableList` è una lista di file separati da virgola (es. `unicode.dis,en-us-g2.ctb`) compilati in un'unica tabella interna; la tabella viene compilata al primo uso e messa in cache; `lou_free` va chiamato solo alla fine dell'applicazione, "Do NOT call lou_free after each translation" (altrimenti ricompila ogni volta). — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- Il parametro `spacing` è deprecato e deve essere NULL (deprecazione annunciata in 3.39.0, 2026-08-31). — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi); [NEWS 3.39.0](https://github.com/liblouis/liblouis/blob/master/NEWS)
- `typeform` è un array di `formtype`, uno per carattere di input; i valori si sommano. In uscita (forward) viene sovrascritto con '8'/'0' per cella secondo la presenza dei punti 7/8, quindi deve avere spazio per max(inlen, outlen) elementi. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- Enum typeforms in `liblouis.h`: `plain_text=0`, `emph_1..emph_10` (0x0001..0x0200), `computer_braille=0x0400`, `no_translate=0x0800`, `no_contract=0x1000`; alias `italic=emph_1`, `underline=emph_2`, `bold=emph_3`. — [liblouis.h.in](https://github.com/liblouis/liblouis/blob/master/liblouis/liblouis.h.in)
- Flag di modo: `noContractions=1`, `compbrlAtCursor=2`, `dotsIO=4`, `compbrlLeftCursor=32`, `ucBrl=64`, `noUndefined=128` (alias `noUndefinedDots`), `partialTrans=256`. — [liblouis.h.in](https://github.com/liblouis/liblouis/blob/master/liblouis/liblouis.h.in)
- Semantica: `compbrlAtCursor` traduce in braille computer la parola delimitata da spazi che contiene il cursore; `compbrlLeftCursor` solo i caratteri a sinistra del cursore (ha precedenza); `dotsIO` produce/accetta pattern di punti (influenzati da eventuali regole `display`); `ucBrl` fa uscire Unicode Braille invece della rappresentazione interna (efficace solo con `dotsIO`); `lou_backTranslate` riconosce Unicode braille automaticamente; `partialTrans` tratta l'input di back-translation come parola incompleta (non applica regole di fine parola), pensato per l'input da tastiera braille; `noUndefined` sopprime `\xhhhh` (forward) e `\ddd/` (backward) per caratteri/pattern non definiti. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- Se `outbuf` è troppo piccolo, `lou_translateString` restituisce una traduzione parziale e comunque 1 (successo). — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- Per default `widechar` è `unsigned short` (16 bit, UTF-16); compilabile a 32 bit; a runtime `lou_charSize()`. Il binding Python legge `wideCharBytes = lou_charSize()` e codifica in `utf_16_le`/`utf_32_le` di conseguenza. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi); [python/louis/__init__.py.in](https://github.com/liblouis/liblouis/blob/master/python/louis/__init__.py.in)
- Bug aperti (dic. 2026) rilevanti per l'uso con cursore: #2131 "Out-of-bounds read in for_updatePositions() for a cursor placed at the end of the input", #2127 heap overflow in `_lou_translate()` quando l'input è più lungo di `*outlen`. — [liblouis issues](https://github.com/liblouis/liblouis/issues/2131); [#2127](https://github.com/liblouis/liblouis/issues/2127)

**Binding Python**
- Il modulo `louis` è un wrapper ctypes nel repo liblouis (`python/louis/__init__.py.in`); su Windows carica la DLL via `windll`/`WINFUNCTYPE`. Espone `translate`, `translateString`, `backTranslate`, `backTranslateString`, `hyphenate`, `checkTable`, `compileString`, `getTypeformForEmphClass`, `dotsToChar`, `charToDots`, `registerLogCallback`, `charSize`, `version`. Autori includono M. Curran e J. Teh (NV Access), L. de Ruijter (Babbage). — [python/louis/__init__.py.in](https://github.com/liblouis/liblouis/blob/master/python/louis/__init__.py.in)
- Non esiste un pacchetto pip ufficiale: issue #1114 "Is it possible to make pip package for python?" ancora aperta; su PyPI esistono pacchetti di terzi (`louis-python`, `louis`) di provenienza non verificata. — [issue #1114](https://github.com/liblouis/liblouis/issues/1114)

**Packaging Windows e percorsi tabelle**
- La release v3.40.0 pubblica `liblouis-3.40.0-win32.zip` e `liblouis-3.40.0-win64.zip`. — [Release v3.40.0](https://github.com/liblouis/liblouis/releases/tag/v3.40.0)
- In 3.39.0 "building with clang and MSVC on Windows works again". — [NEWS](https://github.com/liblouis/liblouis/blob/master/NEWS)
- Ricerca tabelle: `LOUIS_TABLEPATH`, poi `lou_setDataPath` (deprecato), poi su Windows `..\share\liblouis\tables` relativo alla DLL. Avvertenza: una `liblouis.dll` compilata con MinGW usa `msvcrt` mentre Python usa la UCRT, quindi `os.environ["LOUIS_TABLEPATH"]` impostato da Python **non ha effetto**; usare percorsi assoluti o un table resolver custom (`lou_registerTableResolver`). La risoluzione avviene alla prima compilazione e poi è in cache per nome. — [liblouis.texi, "How tables are found"](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- NVDA include liblouis come submodule git (`include/liblouis`), lo compila da sé, e registra un proprio resolver `_resolveTable` (con il trucco del ritorno `c_void_p` perché ctypes non accetta `POINTER(c_char_p)` come tipo di ritorno di callback). — [NVDA .gitmodules](https://github.com/nvaccess/nvda/blob/master/.gitmodules); [louisHelper.py](https://github.com/nvaccess/nvda/blob/master/source/louisHelper.py)

**Licenza**
- Libreria: GNU LGPLv2.1+ (COPYING.LESSER); strumenti a riga di comando: GPLv3+. Le tabelle italiane hanno intestazione LGPL 2.1+. — [README liblouis](https://github.com/liblouis/liblouis/blob/master/README); [it-it-comp6.utb](https://github.com/liblouis/liblouis/blob/master/tables/it-it-comp6.utb)
- Nota: il manuale (liblouis.texi) è sotto LGPL v3+; l'issue #26 "Change the license of the library from LGPLv3 to LGPLv2.1" risulta ancora aperta, ma README e header dicono 2.1+. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi); [issue #26](https://github.com/liblouis/liblouis/issues/26)

**Thread safety**
- Issue #543 "Make Liblouis thread safe" aperta dal 2018: la libreria ha variabili globali; il manutentore (Bert Frees) scrive che nei binding Java si assicura che liblouis non sia mai chiamato da più thread contemporaneamente. — [issue #543](https://github.com/liblouis/liblouis/issues/543)
- `louisHelper.py` di NVDA non contiene codice o commenti sulla thread safety (NVDA chiama dalla main thread). — [louisHelper.py](https://github.com/nvaccess/nvda/blob/master/source/louisHelper.py)

**Come NVDA usa liblouis (versione corrente, NVDA 2026.x)**
- `louisHelper.translate(tableList, inbuf, typeform=None, cursorPos=None, mode=TranslationMode.NONE)` restituisce `(celle, brailleToRawPos, rawToBraillePos, brailleCursorPos)`; aggiunge sempre `louis.dotsIO` al modo; `backTranslate` aggiunge `dotsIO | noUndefinedDots`. `TranslationMode` è un IntFlag con `NONE`, `COMPBRL_AT_CURSOR`, `PARTIAL_TRANS`. Il typeform viene convertito in tupla perché "liblouis mutates typeform if it is a list". `cursorPos=None` viene passato come 0 e il risultato rimesso a None. `initialize()` registra log callback e resolver; `terminate()` chiama `lou_free()`. — [louisHelper.py](https://github.com/nvaccess/nvda/blob/master/source/louisHelper.py)
- `Region.update()`: se l'opzione `expandAtCursor` è attiva e c'è un cursore, usa `COMPBRL_AT_CURSOR` (è "espandi in braille computer la parola sotto il cursore"); traduce con `[tabella, "braille-patterns.cti"]` (così i caratteri Unicode braille U+2800 passano invariati); applica prima convertitori di offset opzionali (segmentazione parole cinese, normalizzazione Unicode) e poi riporta le mappe `brailleToRawPos`/`rawToBraillePos` al testo originale attraverso i convertitori in ordine inverso; da `rawToBraillePos` deriva selezione e cursore. — [braille/regions/base.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/base.py)
- Le tabelle vanno registrate con `addTable(fileName, displayName, contracted=False, output=True, input=True, source, inputForLangs, outputForLangs)`. — [brailleTables/__init__.py](https://github.com/nvaccess/nvda/blob/master/source/brailleTables/__init__.py)
- Nel 2026.3 il codice di input braille è stato spostato da `brailleInput.py` (deprecato) al pacchetto `braille.input`. — [brailleInput.py](https://github.com/nvaccess/nvda/blob/master/source/brailleInput.py)

### Inferences
- Per Grillo il modulo `louis` ufficiale + DLL win64 precompilata (o compilata da sé come NVDA) è la strada più semplice; conviene impostare le tabelle via percorso assoluto o resolver, non via `os.environ`.
- Serializzare tutte le chiamate liblouis su un unico thread (worker dedicato o lock globale), dato #543.
- Riprodurre lo schema NVDA: sempre `dotsIO` (+ `ucBrl` se si vogliono direttamente caratteri U+28xx), aggiungere `braille-patterns.cti` alla lista tabelle, convertire typeform in tupla/array nuovo ad ogni chiamata, gestire il cursore a fine testo con attenzione (#2131).
- GPL-3.0 (Grillo) + LGPL-2.1+ (liblouis) sono compatibili; distribuire sorgente/possibilità di sostituire la DLL.

### Gaps
- Nessuna misura pubblica trovata della latenza per chiamata (es. µs per riga da 40-80 celle). Non ho potuto misurarla (liblouis non installato in locale). Va benchmarkato: attesa ragionevole sotto il millisecondo per righe brevi su tabella già compilata, ma è un'inferenza non verificata; la prima chiamata paga la compilazione della tabella.
- Non verificato se NVDA compili liblouis a 16 o 32 bit (la sua build interna; il codice converte offset per la segmentazione ma non ho trovato flag `ucs4` esplicito).

## 2. Tabelle italiane in liblouis, cosa usano gli utenti italiani, standard e manutentori

### Takeaway
In liblouis restano **solo due tabelle italiane**: `it-it-comp6.utb` (6 punti, letterario, non contratto, basato sul codice della Biblioteca di Monza; riscritto nel 2026) e `it-it-comp8.utb` (8 punti "computer"). `it.tbl` è stato rimosso in 3.37.0. Non esiste una tabella italiana contratta/abbreviata. NVDA usa `it-it-comp6.utb` come default per la lingua italiana.

### Cited Findings
- Elenco `tables/` liblouis: le sole tabelle con prefisso `it` sono `it-it-comp6.utb` e `it-it-comp8.utb`. — [liblouis tables/](https://github.com/liblouis/liblouis/tree/master/tables)
- 3.37.0 (2026-03-02): "Removed: it.tbl — use it-it-comp6.utb instead". — [NEWS](https://github.com/liblouis/liblouis/blob/master/NEWS)
- Storia: in una release molto vecchia `it-it-g1.utb` fu rinominata `it-it-comp6.utb` e `it-it-g1.utb2` in `it-it-comp8.utb` (non esiste quindi un "it-it-g1" attuale). — [NEWS](https://github.com/liblouis/liblouis/blob/master/NEWS)
- `it-it-comp6.utb` metadati: `language: it`, `type: literary`, `contraction: no`, `dots: 6`, `direction: both`, `system: monza`; dichiara di seguire il codice pubblicato dalla Biblioteca di Monza (Codice_Braille.pdf, 2022). Copyright: ViewPlus, JJB Software, Mesar Hameed (2012), Vision Dept SRL (2026), Christian Comaschi (2026). — [it-it-comp6.utb](https://github.com/liblouis/liblouis/blob/master/tables/it-it-comp6.utb); [Codice Braille, Biblioteca Italiana per i Ciechi](https://www.bibliotecaciechi.it/wp-content/uploads/2022/03/Codice_Braille.pdf)
- 3.37.0: "Vastly improved Italian 6-dot braille table thanks to Tommaso Nonis of Vision Dept S.r.l." — tabella riprogettata, corretti simboli matematici, maiuscole e punteggiatura; risolto il bug per cui digitando a-j si ottenevano numeri; parentesi, virgolette, quadre e graffe corrette; introdotti segni di enfasi per grassetto, corsivo, sottolineato. — [NEWS 3.37.0](https://github.com/liblouis/liblouis/blob/master/NEWS)
- 3.39.0 (2026-08-31): correzioni alla back-translation delle tabelle italiane 6 e 8 punti (Christian Comaschi); il riassunto della release dice che le tabelle italiane "back-translate considerably better than before". Commit 2026-06-18: "Add a simple math context for ambiguous symbols, remove some non-standard prefixes". — [NEWS](https://github.com/liblouis/liblouis/blob/master/NEWS); [commit history it-it-comp6.utb](https://github.com/liblouis/liblouis/commits/master/tables/it-it-comp6.utb)
- 3.40.0 (2026-11-30): il carattere DEL è forward-only in `it-it-comp6.utb` (Quin Gillespie). — [NEWS](https://github.com/liblouis/liblouis/blob/master/NEWS)
- `it-it-comp6.utb` contiene regole di contesto per simboli ambigui nella back-translation: un "math context" che inizia con `{`, `[`, `(`, `#` o `_` (nonumsign 456); in contesto matematico 2356 vale "=", 35 vale ")", 23456 vale "]"; lo spazio chiude il contesto. Numeri: `numsign 3456`, `nonumsign 456`; maiuscole `capsletter 46`, `begcapsword 46-46`. — [it-it-comp6.utb](https://github.com/liblouis/liblouis/blob/master/tables/it-it-comp6.utb)
- `it-it-comp8.utb`: `type: computer`, `dots: 8`, `direction: both`, ma con i TODO standard "Please correct the metadata..." e "Please add a reference to official documentation about the implemented braille code" (quindi nessuno standard ufficiale citato). Autori: Caterina Avoledo (2011), Simone Dal Maso (2012, 2016, 2021), Christian Comaschi (2026). Ri-licenziata nel 2021. Usa `latinLetterDef8Dots.uti`, `digits6DotsPlusDot6.uti` (cifre = a-j con punto 6), include greco `gr-pl-comp8.uti`, e mappa i caratteri di controllo con punti 7-8. — [it-it-comp8.utb](https://github.com/liblouis/liblouis/blob/master/tables/it-it-comp8.utb); [commit history](https://github.com/liblouis/liblouis/commits/master/tables/it-it-comp8.utb)
- Issue #1783 (maggio 2025, chiusa ago. 2026) segnalata da utente NVDA: con comp6 la tastiera braille scriveva numeri 1-0 al posto di a-j; con comp8 la lettera dopo "h" veniva persa ("hello" -> "hllo"; il manutentore ottiene invece "ἑllo", cioè la cella di h veniva presa come prefisso greco). Bert Frees: comp6 "has not been touched for a very long time and does not seem to have had any contributions from Italians"; la parte 6 punti è stata risolta con PR #1908. — [issue #1783](https://github.com/liblouis/liblouis/issues/1783)
- NVDA: `addTable("it-it-comp6.utb", _("Italian 6 dot"), inputForLangs={"it"}, outputForLangs={"it"})` e `addTable("it-it-comp8.utb", _("Italian 8 dot computer braille"))` (senza default di lingua). — [NVDA brailleTables/__tables.py](https://github.com/nvaccess/nvda/blob/master/source/brailleTables/__tables.py)
- BRLTTY ha una propria text table `it.ttb` (LGPL-2.1+), che include `ltr-latin.tti`, `ctl-latin.tti` e `num-dot6.tti` (cifre 1-9 = a-i con punto 6, 0 = 346). — [BRLTTY Tables/Text/it.ttb](https://github.com/brltty/brltty/blob/master/Tables/Text/it.ttb)
- Fonte svizzera in italiano (Unitas/Biblioteca braille): il braille a 8 punti aggiunge punto 7 sotto il 3 e punto 8 sotto il 6 per 256 combinazioni, necessarie per i segni della tastiera. Standard internazionale di riferimento: ISO/TR 11548-1/-2:2001 (numerazione punti e mappatura 8 punti per set a 8 bit latini). — [Abc Braille italiano (Unitas)](https://www.unitas.ch/biblioteca-braille/wp-content/uploads/sites/5/2022/02/Abc-Braille-italiano.pdf); [ISO/TR 11548-2](https://standards.iteh.ai/catalog/standards/iso/ec8c5edb-5ff1-43ad-aac6-6c255c608d23/iso-tr-11548-2-2001)
- I manuali italiani dei display HumanWare (Brailliant, Mantis Q40) offrono una tabella "Italia 8 punti Braille Computer" distinta da quelle US/UK. — [Brailliant IT UG v2.4](https://humanware.com/wp-content/uploads/2025/01/Brailliant-IT-UG-V2.4.docx); [Mantis Q40 IT UG 2.4](https://www.humanware.com/wp-content/uploads/2025/01/Mantis-Q40-IT-UG-2.4.docx)

### Inferences
- Default consigliato per Grillo: `it-it-comp6.utb` per output letterario e input; offrire `it-it-comp8.utb` come "braille informatico 8 punti", che per molti utenti italiani esperti di PC è probabilmente la scelta abituale (ipotesi da verificare con utenti: diversi produttori e la tabella NVDA lo prevedono, ma non ho trovato dati di diffusione).
- Le tabelle italiane sono cambiate molto nel 2026 (3.37 -> 3.40): fissare una versione minima di liblouis (>= 3.39, meglio 3.40) e scrivere test di regressione propri (yaml liblouis) per lettere a-j, h, parentesi, accentate, maiuscole.
- La comunità che manutiene le tabelle italiane è ora attiva (Vision Dept / T. Nonis, C. Comaschi, in passato S. Dal Maso); Grillo può contribuire upstream invece di mantenere tabelle proprie.

### Gaps
- Non ho potuto estrarre il testo del PDF "Codice Braille" della Biblioteca di Monza (PDF compresso, strumenti di estrazione non disponibili): non verificati edizione, regole per accentate, enfasi e matematica, né se definisca un 8 punti.
- Nessuna fonte trovata su uno standard nazionale italiano di braille informatico a 8 punti (BIC o simili) pubblicato da Biblioteca di Monza, UICI o Istituti dei Ciechi; il file comp8 stesso dichiara di non avere riferimento ufficiale.
- Nessun dato quantitativo su quanti utenti italiani usino 6 vs 8 punti.
- Esiste un braille italiano abbreviato/stenografico storico, ma non ho trovato fonti verificate né una tabella liblouis; da trattare come non supportato.

## 3. Unicode Braille (U+2800) e numeri di punti come formato di scambio

### Takeaway
Il blocco U+2800-U+28FF codifica gli 8 punti come bit (punto 1 = bit 0 ... punto 8 = bit 7); liblouis lo produce con `dotsIO|ucBrl`, lo riconosce automaticamente in back-translation, e NVDA lo usa internamente per l'input.

### Cited Findings
- `liblouis.h` definisce `LOU_ROW_BRAILLE = 0x2800` e `LOU_DOT_1 = 0x01 ... LOU_DOT_6 = 0x20` (e così via per 7, 8). — [liblouis.h.in](https://github.com/liblouis/liblouis/blob/master/liblouis/liblouis.h.in)
- `ucBrl` produce Unicode braille (con `dotsIO`); `lou_dotsToChar` e `lou_backTranslate` riconoscono Unicode braille automaticamente. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- NVDA traduce le celle come interi di punti (dotsIO) e per mostrare l'input non ancora tradotto genera `chr(UNICODE_BRAILLE_START + dots)`; aggiunge `braille-patterns.cti` così il testo che contiene già caratteri braille Unicode resta invariato. — [braille/input/inputHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/input/inputHandler.py); [braille/regions/base.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/base.py)
- Nel back-translate, i pattern indefiniti appaiono come `\ddd/` (notazione per numeri di punti) salvo `noUndefined`. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)

### Inferences
- Usare internamente in Grillo un intero a 8 bit per cella (o il carattere U+2800+n) come formato canonico tra traduttore, driver di display e visualizzatore braille; i numeri di punti ("1-2-5") solo per log/annuncio vocale.

### Gaps
- Nessuno rilevante.

## 4. Back-translation per input contratto e da tastiera braille

### Takeaway
Il problema principale è l'ambiguità: in braille contratto (e anche in italiano 6 punti per simboli come parentesi/uguale) la stessa cella ha significati diversi secondo il contesto, quindi la traduzione va fatta a parola completa. NVDA traduce carattere per carattere per tabelle non contratte e a fine parola per quelle contratte, con `partialTrans` per un'anteprima.

### Cited Findings
- `partialTrans` serve a dare "a rough idea" dei caratteri digitati prima che la parola sia completa; `noUndefined` evita che indicatori isolati (es. UEB 456) producano `\456/`. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- NVDA `BrailleInputHandler`: mantiene `bufferBraille`, `bufferText`, `untranslatedStart`, `untranslatedCursorPos`; `useContractedForCurrentFocus` è vero solo se la tabella è contratta, il focus è un oggetto di testo e non ci sono modificatori attivi; "For contracted braille, translate the buffer only when a word is ended (i.e. a space is typed)"; per le tabelle contratte "an entire word is sent at once"; dopo la fine parola il buffer viene svuotato ("We only need to buffer one word"); con modificatori (Ctrl/Alt) o fuori dai campi di testo si ricade sul non contratto. La cancellazione dell'ultima cella decide se emulare un vero Backspace. — [braille/input/inputHandler.py](https://github.com/nvaccess/nvda/blob/master/source/braille/input/inputHandler.py)
- Per la back-translation NVDA usa `louisHelper.backTranslate` con `dotsIO | noUndefinedDots`. — [louisHelper.py](https://github.com/nvaccess/nvda/blob/master/source/louisHelper.py)
- Esempi italiani dei problemi: comp6 che produceva cifre al posto di a-j (indicatore numerico rimasto attivo) e comp8 che "mangiava" la lettera dopo h (cella interpretata come prefisso greco). — [issue #1783](https://github.com/liblouis/liblouis/issues/1783)
- La tabella comp6 2026 risolve l'ambiguità di 2356 ("(" o "="), 35, 23456 con un contesto matematico basato su variabili di stato. — [it-it-comp6.utb](https://github.com/liblouis/liblouis/blob/master/tables/it-it-comp6.utb)
- Anche in altre lingue le multi-cella matematiche sono rese forward-only "to preserve reliable literary back-translation" (russo, 3.39). — [NEWS](https://github.com/liblouis/liblouis/blob/master/NEWS)

### Inferences
- Per l'italiano (non contratto) Grillo può tradurre cella per cella come NVDA, ma deve ritradurre la parola intera quando arrivano celle di contesto (numsign, maiuscole, parentesi) e preferire tabella comp8 per l'inserimento di simboli "da tastiera".
- Implementare il buffer per parola, il riconoscimento di modificatori e un Backspace che rimuove celle non tradotte prima di emulare il tasto.

### Gaps
- Non ho raccolto la lista delle issue NVDA aperte sull'input contratto (non pertinente per l'italiano, privo di tabella contratta).

## 5. Alternative e complementi: BRLTTY, liblouisutdml, braille matematico

### Takeaway
Le text table BRLTTY sono mappature 1:1 carattere->cella (utili per un 8 punti "puro"), liblouis copre traduzioni con contesto. Per la matematica, MathCAT (usato da NVDA) **non ha un codice braille italiano**; in Italia si usa il progetto LAMBDA, il cui add-on NVDA è fermo dal 2023.

### Cited Findings
- liblouis nasce dalle routine di traduzione di BRLTTY ma "has gone far beyond these routines". — [README liblouis](https://github.com/liblouis/liblouis/blob/master/README)
- BRLTTY include `it.ttb` (testo italiano) basato su include comuni (`ltr-latin`, `ctl-latin`, `num-dot6`). — [it.ttb](https://github.com/brltty/brltty/blob/master/Tables/Text/it.ttb)
- Le regole braille di MathCAT (`Rules/Braille`) coprono: ASCIIMath, CMU, French, LaTeX, Nemeth, Russian, Swedish, UEB, Vietnam. Nessun italiano. — [MathCAT Rules/Braille](https://github.com/NSoiffer/MathCAT/tree/main/Rules/Braille)
- NVDA include `nvda-mathcat` in `include/`. — [NVDA include/](https://github.com/nvaccess/nvda/tree/master/include)
- Add-on NVDA per LAMBDA (albzan/lambda-nvda): "NVDA Add-On for LAMBDA Software", GPL-2.0, ultimo push 2023-02-18. — [lambda-nvda](https://github.com/albzan/lambda-nvda/)
- `it-it-comp6.utb` 2026 contiene simboli matematici di base e un contesto matematico. — [NEWS 3.37.0](https://github.com/liblouis/liblouis/blob/master/NEWS)

### Inferences
- Per Grillo: liblouis per testo; matematica in braille italiano non ha oggi una soluzione open pronta (MathCAT non supporta l'italiano); eventuale fallback su LaTeX/ASCIIMath braille di MathCAT o lettura lineare.

### Gaps
- Non ho verificato lo stato di liblouisutdml (progetto per documenti/embossing, non pertinente per uno screen reader).
- Non ho trovato una specifica pubblica del "braille matematico italiano" usata da LAMBDA.

## 6. Typeform/enfasi e attributi di formattazione in braille

### Takeaway
liblouis supporta fino a 10 classi di enfasi via `typeform`; la tabella italiana 6 punti (dal 2026) definisce segni per grassetto, corsivo, sottolineato; NVDA passa grassetto/corsivo/sottolineato per carattere dai campi di formato.

### Cited Findings
- `emphclass` definisce le classi (es. `italic`, `underline`, `bold`, `transnote`); `lou_getTypeformForEmphClass` restituisce il bit per una classe. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)
- `it-it-comp6.utb`: `emphclass italic/underline/bold`; `begemph bold 2356-456`, `endemph bold 456-2356`, `begemph italic 25-456`, `endemph italic 456-25`, `begemph underline 36-456`, `endemph underline 456-36`. `it-it-comp8.utb` non definisce enfasi. — [it-it-comp6.utb](https://github.com/liblouis/liblouis/blob/master/tables/it-it-comp6.utb); [it-it-comp8.utb](https://github.com/liblouis/liblouis/blob/master/tables/it-it-comp8.utb)
- NVDA: `Typeform` IntFlag (PLAIN_TEXT, ITALIC, UNDERLINE, BOLD); `TextInfoRegion._getTypeformFromFormatField` imposta BOLD/ITALIC/UNDERLINE dal format field e dalla config; il testo senza formati riceve PLAIN_TEXT per ogni carattere. — [louisHelper.py](https://github.com/nvaccess/nvda/blob/master/source/louisHelper.py); [braille/regions/textInfo.py](https://github.com/nvaccess/nvda/blob/master/source/braille/regions/textInfo.py)
- In back-translation `typeform` restituisce l'enfasi trovata per ogni carattere di output. — [liblouis.texi](https://github.com/liblouis/liblouis/blob/master/doc/liblouis.texi)

### Inferences
- Con comp6 l'enfasi aggiunge celle (2 per inizio e 2 per fine) e sposta le mappe di posizione, ma `lou_translate` le gestisce; con comp8 l'enfasi non viene resa: per evidenziare formati in 8 punti serve altro (es. punti 7-8 sovrapposti come fa NVDA per selezione/cursore, o annunci a parte).

### Gaps
- Non ho verificato come NVDA visualizzi altri attributi (link, colore, ortografia) in braille oltre ai tre typeform.
