# Audit del codice: cosa fa Grillo oggi con grafici, plot, modelli 3D ed elementi con molte voci

Audit di sola lettura, fatto sul worktree `ricerca-grafici-be6402` (dopo la 0.2.2, commit 775de57).
Tutti i percorsi sono relativi alla radice del repo. "Tasto Grillo" = Ins o Bloc Maiusc (docs/reader.md:12-13).

## In breve

- **Il codice non ha niente di specifico per i grafici.** Le uniche menzioni sono due prompt: `understand._IMAGE`
  ("a photo, a chart, an icon or a control", grillo/understand.py:46-47) e la descrizione dello strumento
  `look_at_screen` dell'assistente ("tables, charts", grillo/screen.py:1021-1023). Non c'è un modulo per Excel, e il
  modulo LibreOffice gestisce solo celle e paragrafi. Nel web non c'è niente per SVG, canvas, figure o longdesc.
- **Niente per il 3D**: nessun lettore di .stl/.obj/.3mf (grep su `stl|obj|3mf|mesh|trimesh` vuoto, salvo falsi
  positivi). Restano OCR, revisione e modello di visione, come per qualsiasi finestra.
- Di un grafico Grillo dice sempre e solo **nome UIA + ruolo** ("Vendite 2025, immagine"). La descrizione UIA
  (FullDescription 30159, cioè aria-describedby, `<desc>`, la descrizione di Excel e LibreOffice) **non viene mai letta**.
  HelpText (30013) viene letto nella cache (`"aiuto"`, grillo/events.py:53) ma **non è mai pronunciato** (nessun uso in
  `parts()`, grillo/reader.py:249-266).
- Per i grafici le strade reali sono quattro: Grillo+Maiusc+D (ritaglio dell'elemento al modello, risposta di 60
  parole al massimo), Grillo+D (tutta la finestra), Grillo+G (domanda) e Grillo+Maiusc+B/R (OCR/revisione). Nessuna è
  pensata per leggere valori numerici. L'OCR di Windows, per sua stessa documentazione, "salta cifre e simboli
  isolati" (grillo/ocr.py:82, docs/assistant.md:155-156), cioè proprio le etichette degli assi.
- Liste e tabelle enormi: la posizione "3 di 5000" si dice solo se l'app espone PositionInSet/SizeOfSet; non si
  usano i pattern Grid/Table fuori dal web, né ItemContainer o VirtualizedItem. Ci sono dei tetti fissi: 400 elementi
  per Grillo+B, 2000 per la ricerca, 500 per la lettura continua sul web, 80 per contare le voci di un menu.

---

## Le fondamenta comuni (valgono per tutti i casi)

### Cosa legge Grillo di un elemento UIA
`events.PROPERTIES` (grillo/events.py:51-62): Name 30005, ControlType 30003, LocalizedControlType 30004,
BoundingRectangle 30001, IsEnabled, IsPassword, HelpText 30013, ClassName, NativeWindowHandle, ProcessId, IsValuePatternAvailable
30043 + Value 30045 + IsReadOnly, Toggle, ExpandCollapse, SelectionItem (30036/30079), IsRangeValuePatternAvailable 30033 +
RangeValue.Value 30047, **PositionInSet 30152 / SizeOfSet 30153**, RuntimeId, AutomationId.
Non legge: FullDescription 30159, ItemStatus 30026, AriaProperties 30102, Level 30154, LabeledBy, DescribedBy,
le proprietà di Grid/Table (salvo nel web, vedi sotto).

### Come lo dice
`parts()`/`phrase()` (grillo/reader.py:249-271): nome (o etichetta imparata con Grillo+E) + ruolo + stati +
posizione.
- Il ruolo viene da `ROLES` (reader.py:41-49): 50006 → "image"/"immagine", 50026 → "group"/"gruppo", 50036 → "table",
  50028 → "grid". **50033 Pane e 50025 Custom non hanno ruolo**: se l'elemento ha un nome si sente solo il nome; se
  non ce l'ha si sente il `LocalizedControlType` (es. "riquadro") o "element" (reader.py:257-260).
- La posizione arriva solo da PositionInSet/SizeOfSet: `"{position} of {total}"` → "3 di 5000" (reader.py:261-265).
- Gli stati (reader.py:194-238): il valore si dice solo per campo e casella combinata (troncato a 200 caratteri),
  per la cella di LibreOffice (`d["cella"]`) e per RangeValue (slider, barra di avanzamento). **La cella di Excel
  (DataItem 50029) non dice Value**: si sente solo il Name.

### Quando lo dice
- Gli eventi WinEvent di focus, selezione, stato, nome e valore svegliano il lettore (events.py:509-520, 588-606);
  dopo ogni tasto c'è comunque un controllo di sicurezza a 0,12 s (`AFTER_KEY`, reader.py:92 e 1127).
- `_look_again` (reader.py:1151-1206): se l'elemento col focus è un altro (`same()`, cioè tipo, nome, rettangolo,
  hwnd e pid) lo annuncia con `_focus`. Se è lo stesso, dice solo gli stati cambiati. **Un elemento che cambia
  solo il Name (es. il punto del grafico in Excel) conta come elemento nuovo**, quindi viene annunciato.
- `_focus` (reader.py:1012-1057) dice il titolo della finestra se è cambiata, poi `phrase(d)`. **Non dice mai i
  contenitori** (entrando in una lista non si sente "elenco, 5000 voci").

### Comandi esistenti utili (tasto Grillo +)
| Tasto | Metodo | Dove | Note per i grafici |
|---|---|---|---|
| Tab | read_focus | reader.py:1400 | nome+ruolo |
| B | read_window | reader.py:1413, `_window_phrases` 2195 | elementi con nome, al massimo 400 (events.py:481-491); OCR se meno di 3 elementi |
| Maiusc+B | read_ocr | reader.py:1439-1452 | OCR di **tutta la finestra in primo piano**, non dell'elemento |
| Maiusc+R | review | reader.py:1830-1945 | revisione dei pixel di tutta l'area client |
| D | describe_screen | reader.py:1481 | modello di visione su tutta la finestra |
| Maiusc+D | describe_image | reader.py:1810-1826 | modello di visione sul ritaglio dell'elemento raggiunto |
| Maiusc+E | vision_label | reader.py:1774 | nome proposto dalla visione |
| E | label | reader.py:1761 | nome scritto a mano |
| R | summarize | reader.py:1487 | riassunto del testo (non dell'immagine) |
| G | ask | reader.py:1508, `_capture` 1983-1992 | domanda (vedi caso 3) |
| H | repeat_answer | commands.py:108 | ripete la risposta dell'assistente |
| Maiusc+frecce, Maiusc+O, Invio | object_* | reader.py:1683-1732 | navigazione per oggetti |
| Ctrl+F, F3, Maiusc+F3 | find/find_next | reader.py:1947, 2024-2037 | cerca per nome tra gli elementi visibili |
| Alt+frecce | rotor | reader.py:1237-1280, rotor.py | sul web solo titoli, collegamenti, campi, pulsanti, punti di riferimento |
Tabella dei comandi: grillo/commands.py:65-118.

---

## Caso 1: grafico in Excel e in LibreOffice Calc

### Excel
- **Nessun modulo per Excel.** `Registry.stock` registra solo Java, Console, LibreOffice e Web
  (grillo/app_modules/__init__.py:178-187). Excel passa dal `Module` predefinito.
- Le celle: vengono dette come DataItem 50029 con il loro Name. Value non si dice (reader.py:222-228 copre solo campo,
  casella combinata e `cella` di LibreOffice). L'intestazione di colonna (`events.column_header`, events.py:360-373,
  TableItem 10013) va **solo sulla barra braille** (reader.py:934-935), mai a voce. Non si dicono né riga né colonna,
  a parte quello che Excel mette nel Name.
- Grafico incorporato (selezionato con Ctrl+Alt+5/Tab, o col mouse): Grillo dice quello che UIA dà per l'elemento
  col focus, cioè nome + (ruolo se 50006 o 50026, altrimenti nulla, o `LocalizedControlType` se il nome manca).
  Tipicamente Excel dà un nome come "Grafico 1" e il titolo o il testo alternativo stanno nella descrizione o nel
  testo alternativo. Grillo **non legge la descrizione**: si perde il testo alternativo che l'utente ha scritto.
- Navigazione con le frecce tra gli elementi del grafico selezionato (Area del grafico, Serie, Punto "Gen" Valore 10):
  se Excel la espone come cambio di focus UIA o di Name, `_look_again` la annuncia (elemento "diverso" per `same()`).
  Non c'è codice apposta, quindi è un'ipotesi (vedi "Da provare").
- Foglio grafico (scheda Chart1): la finestra cambia contenuto. Grillo+B legge gli elementi con nome (i contenitori
  50033/50026/50036/50028 sono esclusi, reader.py:68 e 2200); se ne trova meno di 3 passa all'OCR (reader.py:1434-1437).
- Cosa resta: Grillo+Maiusc+D sul grafico (se il focus o la navigazione per oggetti ci arriva e c'è un rettangolo),
  Grillo+D, Grillo+G, OCR e revisione. L'assistente (`read_screen`) **non vede le immagini né i grafici**: `capture()`
  prende solo i tipi in `_TYPES` più il Text 50020 (grillo/screen.py:56-58, 245-265). Image 50006, Pane e Custom non ci
  sono.

### LibreOffice Calc
- `LibreOfficeModule.focus_now` (grillo/app_modules/libreoffice.py:82-95) arricchisce solo **due ruoli IA2**: CELL 29
  (aggiunge accValue → "A1, 42") e PARAGRAPH 1054 (paragrafo vuoto). Di un grafico o di un oggetto OLE (ruoli
  embedded object, shape, graphic) non fa niente: resta quello che UIA dice tramite il proxy MSAA (nome + ruolo o
  tipo locale).
- `focus.inside_window` (grillo/focus.py:49-56) e `events._col_focus` (events.py:168-171) fanno valere l'elemento
  dell'evento quando Windows risponde con la finestra intera. Vale anche per un oggetto selezionato, purché non sia
  WINDOW o PANE.
- `ia2.py` sa solo testo, cursore, selezione e attributi (grillo/ia2.py:32-160). Non sa né relazioni, né
  accDescription, né i figli del grafico.
- La modalità di modifica del grafico (doppio clic o Invio sull'oggetto) apre una sotto-finestra con l'accessibilità
  di chart2. Grillo non ha regole per lei (vedi "Da provare").
- Java (`java.py`): il ruolo "canvas" diventa 50033 Pane (java.py:41), quindi solo nome, senza ruolo. La "description"
  Java finisce in `"aiuto"` (java.py:59) e non viene detta.

---

## Caso 2: grafico SVG o canvas in una pagina web (Edge e Chrome)

### Il percorso
- `app_modules/web.py` → `Page.on_focus` (grillo/web.py:404-416) → l'indice della pagina (`build_start` 187-234
  e `build` 167-184) in un thread.
- **Proprietà nell'indice** (`_PROPERTIES`, web.py:53-54): RuntimeId, Name, ControlType, HeadingLevel 30173,
  LandmarkType 30157, AriaRole 30101 e IsKeyboardFocusable 30009. **Mancano** FullDescription, HelpText, Value,
  PositionInSet e SizeOfSet, BoundingRectangle.
- L'albero viene letto con `FindAllBuildCache(TreeScope_Descendants, TrueCondition)` con la cache di default, che usa
  il filtro della Control View. Il primo passo legge 200 elementi o 0,2 s (web.py:46-47), il secondo tutta la pagina,
  **senza tetto di quantità** (circa 0,5 ms per elemento, docstring web.py:11-20). L'indice si rilegge se ha più di
  `web.reread_after` = 5 s (settings.py:339).
- **Cosa si ferma con le frecce** (`_readable`, web.py:250-262): tutto quello che ha un nome, più i punti di
  riferimento. Gli elementi **senza nome vengono saltati** (es. `<canvas>` o `<svg>` senza aria-label). Le righe
  di tabella con aria "row" vengono saltate. Un Text 50020 viene saltato se l'elemento prima o dopo ha lo stesso nome
  e non è testo, per evitare doppioni (etichetta e campo, didascalia e tabella).
- **G / Maiusc+G** (web.py:87): qualsiasi elemento ControlType Image 50006, **anche senza nome**. Si sente
  `_announcement` (web.py:420-443) = "nome, immagine", o solo "immagine" se il nome manca ("unnamed item"/"elemento
  senza nome" solo se mancano tutti e due). Quando non ce ne sono più: "Non ci sono altre immagini sotto/sopra"
  (web.py:557-558; "more images" → "altre immagini").
- Arrivando su un'immagine (`_arrive`, web.py:445-462): se è focalizzabile le dà il focus, altrimenti
  `ScrollIntoView` (pattern ScrollItem 10017). **Il "cursore" della pagina non è il `_nav` del lettore.**

### Come vengono trattati i vari markup (deduzione dal codice più la mappatura di Chromium, da verificare)
- `<img alt>` (anche il PNG di matplotlib): Image col nome = alt → "alt, immagine". `alt=""` → Chromium lo toglie
  dall'albero: non si sente.
- `role="img"` con `aria-label` su `<svg>` o `<div>` (Highcharts, Datawrapper): Image col nome. In Chromium i figli di
  role=img sono presentazionali, quindi non esistono per UIA: niente navigazione dentro.
- `aria-describedby`, `<desc>` di SVG, `longdesc`: diventano FullDescription (o niente, nel caso di longdesc). **Grillo
  non li legge da nessuna parte** (né in web.py, né in events.py). Persi.
- `<title>` di SVG: diventa il Name dell'elemento SVG (se non c'è aria-label), quindi si sente.
- `<figure>`/`<figcaption>`: figure → Group 50026 con nome dalla didascalia → "didascalia, gruppo" (si sente "gruppo",
  non "figura": Grillo usa `ROLES`, non il LocalizedControlType). Il testo della figcaption si sente di nuovo se nell'ordine
  dell'indice non è adiacente al gruppo (la regola di `_readable` guarda solo i vicini i-1 e i+1).
- SVG senza ARIA (Plotly, D3, matplotlib esportato in SVG): i `<text>` (etichette degli assi, tick, legenda) sono Text
  50020 col nome e **si sentono uno per uno con le frecce**, nell'ordine del DOM. Rettangoli e percorsi senza nome
  vengono saltati. Non si sa a che asse o serie appartenga un numero.
- Highcharts col modulo accessibility: crea una sezione nascosta per i lettori ("Grafico a linee con 3 serie…"), i
  punti come elementi role=img con aria-label ("1. Gen, 29,9. Serie 1") e spesso un pulsante "Visualizza tabella dati".
  Con il codice di oggi: la sezione si legge con le frecce, i punti con G uno per uno, il pulsante con B (se è un
  button), la tabella con T.
- `<canvas>` senza contenuto alternativo: un elemento senza nome. Le frecce lo saltano, G forse lo trova come
  "immagine" (dipende dal ControlType che Chromium gli dà).

### La tabella di dati vicino al grafico
- **T** (web.py:85) → `_announcement` per 50036: "nome, tabella, N righe, M colonne" (Grid RowCount 30062 e ColumnCount
  30063, web.py:431-442; it: "{name}, tabella, {n} righe, {columns} colonne").
- **Ctrl+Alt+frecce** (`_table`, web.py:616-664): GridPattern 10006 e GridItemPattern 10007, cercando la cella tra al massimo 6
  antenati. Dice l'intestazione di colonna solo se la riga 0 ha AriaRole "columnheader" e la colonna cambia (web.py:650-653),
  poi la cella (al massimo 20 figli, `_text` 667-673) e "colonna N" o "riga N". Ai bordi: "Bordo della tabella". Se
  qualcosa va storto: "Non riesco a leggere la tabella". **Non ci sono** Ctrl+Alt+Home/Fine, intestazioni di riga né
  coordinate quando ci si arriva con le frecce semplici.

### Limiti
- **Grillo+Maiusc+D dopo G non guarda l'immagine raggiunta.** `describe_image` usa `_element_here()` →
  `self._nav` oppure il focus (reader.py:1756-1759, 1683-1686). Il cursore web aggiorna `_nav` solo per Invio e Spazio
  (reader.py:1220-1223), e `_arrive` dà il focus solo agli elementi focalizzabili (web.py:452-454). Per
  un'immagine non focalizzabile quindi si ritaglia l'elemento col focus vero (spesso il documento intero o l'ultimo
  link). La scorciatoia è passare da Grillo+Ctrl+F (cerca per nome) e poi Maiusc+D, perché `_result` imposta `_nav`
  (reader.py:2029). Con un grafico senza nome non si può.
- Anche la navigazione per oggetti (Maiusc+frecce) parte dal focus e non dal cursore web.
- Il rotore sul web ha solo titoli, collegamenti, campi, pulsanti e punti di riferimento (rotor.py:38-51,
  reader.py:156-157). Immagini, tabelle ed elenchi solo con le lettere.
- `Page.text` (web.py:584-590), usato da riassunto e domanda, è vuoto finché l'indice non è completo. Le immagini vi
  compaiono solo come "nome, immagine".
- Non ci sono test sulle immagini né sulle tabelle web: `tests/test_web_windows.py` prova titoli, attesa e rotore
  (righe 53-124).

---

## Caso 3: immagine di un plot (OCR, revisione, modello)

### OCR (Grillo+Maiusc+B)
- `reader.read_ocr` → `_ocr` → `understand.ocr_text(hwnd)` (understand.py:91-107) → `ocr.read(_rectangle(hwnd))`.
  **Sempre tutta la finestra in primo piano** (il rettangolo UIA della finestra), non l'elemento.
- Motore (grillo/ocr.py:79-91, `smart.ocr` in config.py:28): `windows` è quello predefinito, ingrandisce di 2x
  (ocr.py:31, 137-140) e **"skips isolated digits and symbols"**, cioè perde proprio i numeri dei tick. `rapidocr`
  (PP-OCRv5 Latin, soglia 0,6, ocr.py:113-133) legge anche le cifre ma ci mette 1-3 s.
- Il risultato viene ordinato per righe (`_reading_order`, ocr.py:94-110): una riga per altezza. Le parole di una
  riga vengono unite dentro `ocr_text`. **Il testo ruotato** (l'asse Y) e la legenda colorata non hanno un
  trattamento particolare. Le etichette verticali dell'asse Y escono come righe separate, mescolate con il resto.
- Messaggi: "Leggo dallo schermo"; "Sullo schermo non leggo scritte."; "Non riesco a leggere lo schermo."

### Revisione dello schermo (Grillo+Maiusc+R)
- `review.read(area(window), with_roles=True)` (review.py:186-297; `area` 317-325 = area client di tutta la finestra).
- Gli elementi sono: le scritte OCR (gap 0,6), i rettangoli disegnati (30-900 × 16-80 px, review.py:32) e i blob di
  `detect.propose` (grillo/detect.py:41-…). **Il rilevatore toglie le linee dritte più lunghe di 40 px** (detect.py:17,
  51-55), cioè assi e griglia. Scarta i blob più grandi di 400×120 px (detect.py:21-23), quindi le barre alte
  spariscono. Le barre piccole o i marcatori diventano "icona" (≤64 px) o "riquadro".
- Un'icona senza testo si annuncia col testo vicino ("icona, prima di 2020") o con la zona (review.py:1868-1887 in
  reader.py). **`review.zone()` restituisce stringhe italiane fisse** ("in alto a sinistra", review.py:60-66): in
  inglese restano in italiano (piccolo bug, a parte).
- Tasti (reader.py:1903-1945): frecce, Tab, Inizio/Fine, PagGiù/PagSu (riga), una lettera (testo che inizia con…),
  Spazio (sposta solo il mouse, per i tooltip), Invio, Maiusc+Invio, tasto Applicazioni, Esc. Lo Spazio è
  l'unico modo per far uscire il tooltip di un punto, ma il tooltip poi **non viene letto da solo** (serve un'altra
  revisione o un'altra lettura).
- `roles.rules` (grillo/roles.py:194-…) riconosce solo controlli (pulsante, campo, casella, opzione, tendina, scheda,
  voce, testo). Niente assi, serie o legende.

### Modello di visione
- **Grillo+Maiusc+D** → `describe_image` (reader.py:1810-1826) → `understand.region_image(rect)` (understand.py:138-157):
  ritaglio con 4 px di margine, ingrandito se più stretto di 160 px, ridotto a 1280 px di larghezza → `describe_image_from`
  (understand.py:160-161) con il prompt `_IMAGE` (understand.py:46-47): *"The image is the crop of an element of the
  window: a photo, a chart, an icon or a control. Describe what it shows, with the writing it contains. At most 60
  words."* più `_BASE` (understand.py:32-35): risposta breve e senza elenchi, *"Say only what is really there: if
  something cannot be seen or read, say so"*, e il contenuto dello schermo trattato come materiale e non come
  istruzioni. Token 1500, raddoppiati una volta se il ragionamento li esaurisce (understand.py:187-201). Timeout 90 s.
  Con l'assistente acceso la domanda passa dal canale ("capire", tipo "immagine", assistant.py:190-200) ma fa la
  **stessa** chiamata.
- **Grillo+D** → `describe` o `describe_from` (understand.py:213-228): tutta la finestra a 1280 px con `_DESCRIBE`
  (120 parole, "what it is, how it is laid out…").
- **Grillo+G** senza assistente → `understand.reply` (understand.py:236-243). **Se la finestra ha testo UIA**
  (pagina web letta, documento di più di 200 caratteri o almeno 3 elementi con nome), la domanda va al "cervello" **solo
  col testo, senza immagine**. Quindi su una pagina o in Excel la domanda "qual è il valore di marzo nel grafico?"
  non vede il grafico e può solo rispondere "non c'è sullo schermo", oppure inventare dai testi. L'immagine (tutta la
  finestra) si manda solo se il testo è vuoto o viene dall'OCR.
- **Grillo+G con l'assistente** (reader.py:1985-1989) → messaggio "typed" all'assistente (llm.py). L'assistente ha la
  **cronologia** (`MAX_HISTORY = 30`, llm.py:63; `_history`), quindi **si possono fare domande di seguito**. Può chiamare
  `look_at_screen(question)` (screen.py:1020-1045): tutta la finestra a 1600 px **con sopra le caselle rosse
  numerate** dei controlli (`vision_image`, screen.py:1001-1017; fino a 250 marcatori), che possono coprire parti del
  grafico. Il prompt `_VISION_SYSTEM` (screen.py:751-757) chiede *"Report the texts exactly as you see them and do not
  make up what cannot be read"*. Non c'è un modo per ritagliare il solo grafico o ingrandirlo.
- Senza assistente non si possono fare domande di seguito: ogni Grillo+G, D o Maiusc+D è una sola chiamata, senza
  memoria.
- **Allucinazioni**: c'è solo il prompt (le frasi di `_BASE` e `_VISION_SYSTEM`). Nessun confronto con l'OCR o con
  i dati UIA, nessun livello di confidenza, nessuna temperatura impostata (`provider.arguments`, provider.py:123-129).
  Il prompt `_IMAGE` **non chiede numeri**: chiede di "descrivere con le scritte"; il limite di 60 parole spinge a
  riassumere. `_NAME` toglie apposta la via d'uscita "se non sai" (understand.py:48-53).
- La risposta va a voce, divisa per frasi, e sulla barra braille intera (`_answer`, reader.py:1472-1479).
  Grillo+H ripete l'ultima risposta dell'assistente.
- Prove: `tests/test_assistant_language.py:115` prova solo `name_from`. Non ci sono test su describe_image,
  sull'OCR dei grafici o sulla revisione dei grafici.

---

## Caso 4: modello STL in un visualizzatore 3D

- **Niente di specifico.** Nessun modulo per Visualizzatore 3D, PrusaSlicer, Cura o Blender; nessun lettore di file
  .stl/.obj/.3mf. In `languages/it.py` ci sono solo pronunce di estensioni (svg, ecc.) e mancano stl, obj e 3mf.
- Cosa succede nei vari programmi (ipotesi dal codice generico):
  - **Visualizzatore 3D** (UWP o WinUI): la vista 3D è un elemento senza nome, Pane o Custom. Si sentono il nome del file
    nel titolo e i pulsanti della barra.
  - **PrusaSlicer** (wxWidgets): pannelli Win32 nativi, quindi i campi delle impostazioni si leggono. La vista 3D è
    OpenGL, solo pixel. Le informazioni utili (dimensioni, volume, tempo di stampa) sono spesso nel pannello "Info"
    come testo, quindi Grillo+B o la revisione.
  - **Cura** (Qt/QML): l'accessibilità di Qt passa da UIA; la vista è OpenGL. Da provare.
  - **Blender**: interfaccia disegnata da sé in OpenGL, senza accessibilità. Restano OCR, revisione e Grillo+D.
- Cosa resta: Grillo+D e Grillo+G (con l'assistente: `look_at_screen` più cronologia per le domande di seguito),
  Grillo+Maiusc+B (OCR dei pannelli), Grillo+Maiusc+R (revisione e clic sui pulsanti disegnati). L'assistente ha
  `run_powershell` (tools.py:545, se `security.powershell` è acceso e con conferma), che in teoria potrebbe leggere
  un file STL, ma niente lo guida a farlo. Non c'è un tool per leggere i file.

---

## Caso 5: liste, alberi, tabelle con migliaia di voci

### Applicazioni desktop (UIA)
- **Entrando**: si dice solo la voce col focus (nome, stati, "N di M" se c'è PositionInSet/SizeOfSet, reader.py:261-265).
  Il contenitore ("elenco, 5000 voci") e il numero di righe e colonne di una griglia non si dicono mai. Il **livello**
  dell'albero (Level 30154) non viene letto. Espanso e compresso sì (reader.py:217-220).
- **Movimento**: Home/Fine, PagSu/PagGiù, lettere e ricerca incrementale sono **dell'app**. Grillo non li intercetta e
  annuncia il nuovo focus. La voce che perde la selezione per una freccia non viene detta (`changes`, reader.py:241-246).
- **Pattern usati**: Selection 10001 solo per la voce scelta nelle caselle combinate moderne (events.py:191-221),
  TableItem 10013 solo per l'intestazione sulla barra braille (events.py:357-373), Value/RangeValue come proprietà.
  **Non si usano mai** Grid 10006 o GridItem 10007 fuori dal web, Table 10012, ItemContainer 10019 né VirtualizedItem
  10020 (grep vuoto). Non c'è un comando "vai alla riga N" né la navigazione per cella in Excel o in Esplora file.
- **Tetti**:
  - Grillo+B: `events.descendants(hwnd, limit=400)` (events.py:481-491), solo gli elementi visibili (IsOffscreen
    false) della Content View; i contenitori sono esclusi (reader.py:68, 2200).
  - Ctrl+F: `events.find(..., limit=2000)` (events.py:463-478), solo gli elementi **visibili**. In una lista
    virtualizzata trova solo le voci a schermo. Il risultato dice "{item}, {number} di {total}" (reader.py:2030).
  - Riassunto e domanda: 600 elementi con nome, 12000 caratteri (understand.py:28, 85).
  - Lettura continua (Grillo+A) di un documento: 30000 caratteri (events.py:376).
  - Menu classici: la posizione si conta solo se il menu ha al massimo 80 voci (`_MAX_COUNT`, menu.py:28, 155-163).
    Le caselle combinate classiche danno sempre "posizione di totale" (menu.py:157-158).
  - L'assistente legge al massimo 600 controlli e 800 testi, e ne mostra 150 (screen.py:78-81).
  - Gli eventi in coda sono al massimo 500, poi vengono persi (events.py:524).
- **Java**: per list, tree, table e tab dice la voce scelta, con "indexInParent+1 di childrenCount" (java.py:45, 72-76,
  297-304). In una **tabella** Java i figli sono tutte le celle, quindi la posizione è l'indice lineare della cella
  ("153 di 5000"), non la riga. Probabile stranezza, da provare.

### Web
- **L**: "nome, elenco", senza numero di voci (web.py:88, 443). Con le frecce le voci di elenco (50007) si sentono col
  solo nome: l'indice non legge PositionInSet, e 50007 non ha ruolo in `ROLES`.
- **T**: righe × colonne (vedi caso 2); Ctrl+Alt+frecce per cella. Una griglia virtualizzata (aria-rowcount più grande
  delle righe nel DOM) può dare `GetItem` None, quindi un'eccezione e "Non riesco a leggere la tabella".
- Pagine enormi: l'indice legge **tutto** (nessun tetto). Il primo passo fa 200 elementi o 0,2 s; un tasto oltre la
  parte letta dice "Leggo il resto della pagina" e aspetta fino a 30 s (web.py:50, 560-566). Grillo+A legge al massimo
  500 voci (web.py:597). La ricerca Ctrl+F sul web usa `events.find` sulla finestra, cioè solo le cose visibili e non
  l'indice.
- Niente viene troncato nell'indice. Si butta via: le voci senza nome (con le frecce), le righe aria "row" e i testi
  ripetuti accanto all'elemento.

---

## Caso 6: navigazione per oggetti e revisione dentro un grafico

- **Maiusc+frecce** (reader.py:1683-1718) → `events.walk` (events.py:417-425) con **ControlViewWalker**: genitore,
  primo figlio, fratello successivo e precedente. Ogni passo dice `phrase(describe(el))` e lo manda sulla barra.
  - Sopra un'Image o un Pane senza figli: Maiusc+Giù → **"Non contiene altro"** ("Nothing inside"). Maiusc+destra o
    sinistra → l'elemento accanto al grafico.
  - Un SVG con figli (Plotly e D3 senza ARIA): ci si entra. I gruppi senza nome si sentono come "gruppo", i Text
    col loro valore; molto rumore e nessun contesto di serie o asse.
  - Highcharts: i punti role=img sono fratelli dentro un gruppo, quindi Maiusc+destra li scorre uno per uno.
  - Excel e LibreOffice: dipende da quanti figli UIA espone il grafico (vedi "Da provare").
  - Parte sempre dal **focus vero** (o dall'ultimo risultato di Ctrl+F), non dal cursore web né dalla revisione. La
    navigazione per oggetti torna al focus quando il focus si muove (reader.py:1017).
- **Grillo+Maiusc+O** rilegge l'oggetto raggiunto; **Grillo+Invio** lo attiva (Invoke, Toggle, Select, Expand o
  SetFocus, events.py:428-452).
- Dall'oggetto raggiunto partono **Maiusc+D** (ritaglio di quel rettangolo al modello), **Maiusc+E** ed **E**: è la
  strada giusta per descrivere un grafico non focalizzabile su un'app desktop.
- La **revisione** (Maiusc+R) non è legata all'oggetto: guarda sempre tutta l'area client. Non si può limitarla al
  grafico.

---

## Stringhe pronunciate pertinenti (msgid → it)
- "image" → "immagine"; "group" → "gruppo"; "unnamed item" → "elemento senza nome"; "{position} of {total}" → "{position} di {total}"
- "There are no {things} {where}" + "more images" → "Non ci sono altre immagini sotto"
- "{name}, table, {n} rows, {columns} columns" → "{name}, tabella, {n} righe, {columns} colonne"; "column {number}" →
  "colonna {number}"; "empty cell" → "vuota"; "Table edge" → "Bordo della tabella"; "You are not in a table" → "Non sei in
  una tabella"; "I can't read the table" → "Non riesco a leggere la tabella"
- "Reading the rest of the page" → "Leggo il resto della pagina"
- "Nothing inside" → "Non contiene altro"; "No next element" → "Nessun elemento successivo"
- "Looking at the image" → "Guardo l'immagine"; "Looking at the screen" → "Guardo la schermata"; "Looking for the answer"
  → "Cerco la risposta"; "No element to look at" → "Nessun elemento da guardare"
- "The model thought too long and did not answer. Try again." → "Il modello ci ha pensato troppo e non ha risposto. Riprova."
- "I can't see any text on the screen." → "Sullo schermo non leggo scritte."
- "Screen review, {n} elements. Arrow keys to move, Enter to click, Esc to leave." → "Revisione, {n} elementi. …"
- "{kind}, before {text}" → "{kind}, prima di {text}"; "{item}, {number} of {total}" → "{item}, {number} di {total}"

## Cosa promette la guida (docs/reader.md, docs/it/lettore.md, docs/assistant.md)
- reader.md:56-58, 80-81: "Shift + B … read from the pixels", "D describes the screen", "Shift + D describes the image or
  element you have reached". La guida **non dice** che dopo G sul web Maiusc+D non guarda l'immagine raggiunta.
- reader.md:109-115: T la tabella, G l'immagine, L l'elenco, Ctrl+Alt+frecce nelle tabelle.
- reader.md:186-190: posizione "1 di 12" nei menu, "2 di 146" nelle caselle combinate classiche.
- reader.md:278-293: Maiusc+D sul ritaglio; revisione per le finestre fatte di pixel.
- reader.md:428-429: Calc "A1, 42". Non si parla di grafici.
- reader.md:510-511: "There is no real two-dimensional layout yet … nor tactile graphics".
- assistant.md:151-166: OCR, `windows` che salta cifre isolate, `look_at_screen` con l'immagine numerata.
- **Nessuna pagina della guida parla di grafici, plot o 3D.**

## Cosa è provato (tests/)
- Posizione "N di M" e stati: tests/test_reader_windows.py:25-119; menu: tests/test_menu*.py; Java "2 di 3":
  tests/test_java.py:37; scelta del focus: tests/test_focus.py.
- Web: solo titoli, attesa del resto della pagina e rotore (tests/test_web_windows.py:53-124); rotore: tests/test_rotor.py.
- Visione: solo `name_from` (tests/test_assistant_language.py:115); lingua dell'OCR (tests/test_languages.py:259-278).
- **Nessun test** per: immagini sul web (G), tabelle web (T, Ctrl+Alt), describe_image/describe/reply, OCR o
  revisione di un grafico, HelpText o descrizione, elementi con migliaia di voci.

## Piccole scoperte collaterali (non grafici, ma emerse)
1. `HelpText` letto in ogni cache e mai detto (events.py:53; java.py:59 ci mette la description Java). È la via più
   economica per dire anche la descrizione.
2. Il cursore web non aggiorna `_nav`, quindi Maiusc+D, Maiusc+E, E e Maiusc+frecce dopo una lettera rapida lavorano
   sul focus e non sull'elemento raggiunto (reader.py:1220-1223, 1683-1686; web.py:445-462).
3. Grillo+G senza assistente non manda l'immagine quando c'è testo UIA (understand.py:239-243).
4. `look_at_screen` disegna i numeri rossi sopra l'immagine mandata al modello (screen.py:1033), e possono coprire i
   dati del grafico.
5. `review.zone()` ha "in alto", "a sinistra" e "al centro" in italiano fisso (review.py:60-66), anche con Grillo in
   inglese.
6. Le tabelle Java danno la posizione lineare della cella (java.py:72-76 + 297-304).

---

## Da provare su Windows (non si deduce dal codice)

Da lanciare su Reborn via SSH, come per le altre prove. Per ogni voce: programma → cosa guardare. Conviene accendere
il log del lettore e guardare `Focus: …` e `Command: …`.

1. **Excel 365, grafico incorporato**: selezionarlo con Ctrl+Alt+5 (poi Tab tra gli oggetti) → cosa dice Grillo, cioè
   Name, ControlType e LocalizedControlType (probabilmente Custom o Pane, "grafico"). Con Inspect.exe controllare se
   il testo alternativo sta in FullDescription o in HelpText. Poi le **frecce dentro il grafico selezionato** (serie,
   punti): Excel cambia Name o focus UIA, e Grillo annuncia ogni punto ("Serie "Vendite" Punto "Mar" Valore: 42")?
2. **Excel, foglio grafico**: Grillo+B (quanti elementi, se scatta l'OCR), Grillo+Maiusc+D sul focus.
3. **Excel, celle**: il Name UIA di una cella contiene il valore o solo "A1"? Grillo dice il valore? (Value non viene
   detto per 50029.)
4. **LibreOffice Calc, grafico**: selezionare l'oggetto (Navigatore F5, o Ctrl+F6 e Tab) → cosa arriva come focus
   (UIA dal proxy MSAA e ruolo IA2: embedded object o shape?). Poi la modalità di modifica (Invio o doppio clic): si
   sentono gli elementi del grafico ("Diagramma", "Serie di dati", "Punto dati")? `focus.inside_window` scatta?
5. **Edge e Chrome, pagina di prova** con: `<img alt>` matplotlib; SVG role=img con aria-label e aria-describedby;
   SVG con `<title>` e `<desc>`; `<figure><figcaption>`; `<img longdesc>`; `<canvas>` senza fallback e con fallback;
   Plotly; Highcharts col modulo accessibility; una tabella di dati vicina. Per ognuno: cosa dicono frecce, G e T;
   quale ControlType Chromium dà a svg root e canvas; se la figcaption si sente due volte; se `<desc>` e
   aria-describedby si perdono davvero (Inspect: FullDescription pieno, Grillo muto).
6. **Web, G su un grafico e poi Grillo+Maiusc+D**: confermare che ritaglia il focus e non l'immagine (log: rettangolo
   o finestra mandata). Poi Ctrl+F (nome del grafico), Invio e Maiusc+D come strada alternativa.
7. **OCR su un plot** (matplotlib PNG a schermo intero e un grafico Excel): Grillo+Maiusc+B con `smart.ocr` = windows e
   poi rapidocr. Si leggono i tick numerici? Le etichette ruotate dell'asse Y? La legenda? Tempo impiegato.
8. **Revisione su un plot**: quanti elementi, se barre e marcatori diventano "icona" o "riquadro", se gli assi
   spariscono; con Grillo in inglese, se la zona si sente in italiano.
9. **Visione**: Grillo+Maiusc+D su un grafico a barre con valori noti → la risposta riporta i numeri? Li inventa? 60
   parole bastano? Lo stesso con Grillo+G "quanto vale marzo?" su una pagina web (testo UIA presente, quindi niente
   immagine) e con l'assistente (look_at_screen: i numeri rossi coprono le barre?). Domanda di seguito con l'assistente.
10. **Visualizzatore 3D di Windows, PrusaSlicer, Cura, Blender** con un .stl aperto: cosa dicono focus, Grillo+B, Grillo+D
    e Grillo+Maiusc+R; in PrusaSlicer se il pannello Info (dimensioni, volume) si legge con UIA.
11. **Liste enormi**: Esplora file con 5000 file (vista Dettagli ed Elenco), il ListView classico (regedit), il
    TreeView di regedit, un ListView WinUI (Impostazioni), una griglia DataGridView (.NET) e una tabella Java (Swing
    con 5000 righe). Guardare: si sente "3 di 5000"? Cosa succede con Home, Fine e le lettere? Ctrl+F trova le voci fuori
    schermo? Grillo+B si ferma a 400? La posizione nella tabella Java è lineare?
12. **Web, tabella e lista enormi**: una tabella da 10000 righe (tempo dell'indice, memoria, "Leggo il resto della
    pagina"), una griglia ARIA virtualizzata (Ctrl+Alt+frecce: va o dà "Non riesco a leggere la tabella"?), un `<ul>`
    da 5000 voci (L e frecce: niente posizione?).
