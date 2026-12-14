# Grafici navigabili: design

Data: 10 dicembre 2026. Ricerca alla base: `reports/Grafici plot e modelli 3D.md` (con le note in
`research_notes/Grafici plot e modelli 3D/`).

## Perché

Nei feedback sull'ultima versione i grafici sono risultati difficili da leggere, e il problema principale sono
quelli dei programmi di Windows come Gestione attività; poi tutto il resto. L'obiettivo, nelle parole
dell'utente: **chi usa il lettore di schermo deve avere la stessa capacità di analisi di chi vede**. Per
esempio scorrere il grafico della GPU per vedere il consumo, o capire quanta rete si sta usando e da quando.
Non basta il numero di adesso (che Gestione attività scrive già come testo accanto al grafico): serve la
storia, con i punti uno per uno, gli estremi, l'andamento.

Oggi Grillo di un grafico dice al massimo nome e ruolo; l'unica via per i valori è il modello multimodale, che
sui numeri letti dal disegno sbaglia circa una volta su due (ChartMuseum, 50-53%).

## Stato: bozza da approvare, `uiAccess` pronto

Su un account amministratore Gestione attività parte elevato, e Grillo installato per utente lì non riceve i
tasti e non legge UIA (`docs/it/lettore.md:314`, `grillo/key_guard.py:96-113`). L'utente ha scelto di aspettare
il progetto `uiAccess`, che ora è finito: [PR #50](https://github.com/digitARTI/Grillo/pull/50), non ancora
unita a `main`. Nella prova dal vivo su elitedesk il nucleo con `uiAccess` ha letto Gestione attività elevato.
Vale solo per l'installazione per tutti gli utenti; con quella per utente Gestione attività resta muto, e questo
design non lo cambia.

**Base del codice:** si parte da `main` dopo l'unione della #50, perché il comando nuovo va messo nelle liste di
`grillo/command_gate.py` (che esiste solo lì) e le prove dal vivo servono con `uiAccess`.

L'esplorazione «Prima di tutto» è fatta (14 dicembre 2026, elitedesk, Windows 10 22H2, sotto): un processo
elevato vede lo stesso albero UIA che vede il nucleo con `uiAccess`, quindi la struttura è valida.

## Obiettivi

1. Un comando, **Grillo+Maiusc+G** («esplora grafico»), che apre una modalità in cui si scorre un grafico a
   linee o ad area punto per punto, si sentono un riassunto e le statistiche, si passa da una linea all'altra
   e da un grafico all'altro.
2. Per **Gestione attività**, scheda Prestazioni: dati misurati da Grillo stesso (approccio A), quindi esatti e
   con la storia già pronta.
3. Per gli altri grafici a linee e ad area dei programmi di Windows: dati ricavati dai pixel della linea
   (approccio B), sempre detti come approssimati.
4. Un modello di grafico comune e un solo motore di navigazione, che dopo potranno usare anche Highcharts,
   i file .xlsx ed Excel (punti 3 e 4 della raccomandazione del rapporto).

## Non obiettivi (per questo giro)

- Highcharts, Excel (COM e file OOXML), LibreOffice, Plotly: il modello e il motore sono pronti per loro, ma le
  sorgenti vengono dopo.
- La sonificazione, l'analizzatore di file STL, le liste con migliaia di voci.
- Le quattro correzioni economiche del rapporto (descrizione UIA, `_nav` sul web, zone della revisione in
  inglese, valore delle celle di Excel): sono un lavoro a parte, piccolo, che può andare prima o in parallelo.
- Grafici a barre, a torta, a dispersione: solo linee e aree nel tempo, che è la forma dei grafici di sistema.
- Il modello multimodale come fonte di numeri.

## Anti-obiettivi (sarebbe un fallimento anche se funziona)

- **Numeri inventati o detti come esatti quando non lo sono.** Ogni dato letto dai pixel si dice
  approssimato; se la scala non si trova, si dice in percentuale dell'altezza e non si inventa un'unità.
- **Grillo che appesantisce il PC** con le misure in sottofondo: il campionamento deve costare poco e
  fermarsi quando non serve.
- **Tasti rubati a Gestione attività** fuori dalla modalità: si entra solo col comando, si esce con Esc.
- **Una modalità che si sente diversa dalla revisione dello schermo** senza motivo: stessi tasti dove possibile.

## Approcci considerati

- **A. Grillo misura da sé** le grandezze che Gestione attività disegna (CPU, memoria, disco, rete, GPU),
  con `psutil` e i contatori di Windows (PDH, `win32pdh` di pywin32), entrambi già tra le dipendenze.
  Esatto, storia pronta, funziona a finestra coperta; vale solo per grandezze note e può scostarsi di poco dal
  disegno perché Gestione attività può usare contatori diversi.
- **B. Grillo legge i pixel della linea** nel rettangolo del grafico. Generale, vede quello che vede chi guarda;
  fragile (tema, più linee, scala), e la finestra deve essere visibile.
- **Il modello multimodale** per descrivere l'immagine: scartato come fonte di numeri per l'analisi, perché
  inventa con sicurezza e l'utente non può verificare.

**Scelta dell'utente: A più B.** A per Gestione attività, B come ripiego per gli altri grafici; tutti e due
riempiono lo stesso modello e usano lo stesso motore.

## Il design

### 1. Il modello di grafico (`grillo/chart.py`, puro Python, provabile su macOS)

```
Chart:  title, source ("misurato" | "pixel"), approximate: bool, seconds_per_point | None,
        series: list[Series]
Series: name, unit ("%", "KB/s", "MB/s", "GB"... o None se la scala manca), values: list[float],
        maximum (fondo scala, se noto)
```

Il punto 0 è il più vecchio, l'ultimo è «adesso». Lo stesso file ha le funzioni pure:
- statistiche di una serie: minimo e massimo con la loro posizione, media, ultimo valore;
- andamento: in salita, in discesa, stabile, a picchi. Regola proposta (scelta mia, il costruttore può
  tararla sui dati veri): pendenza della retta sull'ultimo terzo dei punti, confrontata col 10% dell'intervallo
  della serie; «a picchi» se più di 3 punti superano la media di due deviazioni standard;
- le frasi (vedi 4), tutte con `_()` e `ngettext`.

### 2. Sorgente A: il campionatore (`grillo/system_meter.py`)

- Un thread misura una volta al secondo e tiene **10 minuti** per grandezza (600 valori: memoria trascurabile).
  Scelta mia: Gestione attività ne mostra 60 secondi, ma qualche minuto in più permette di capire «da quando».
- Grandezze: CPU totale (PDH `Processor Information(_Total)\% Processor Utility`, non `psutil`: vedi
  «Prima di tutto», punto 5); memoria in uso (percentuale e GB); per ogni disco fisico
  il tempo attivo (PDH 100 − `PhysicalDisk(*)\% Idle Time`, tra 0 e 100; corretto dopo la revisione finale:
  Gestione attività disegna 100 − % Idle Time, non `% Disk Time`) e lettura/scrittura; per ogni scheda di
  rete invio e ricezione in byte al secondo (`psutil.net_io_counters(pernic=True)`); per la GPU l'utilizzo per
  tipo di motore (PDH `GPU Engine(*)\Utilization Percentage`, sommato per `engtype_3D`, `Copy`,
  `VideoDecode`, `VideoEncode`...) e la memoria dedicata (`GPU Adapter Memory(*)\Dedicated Usage`).
- **Quando gira** (scelta mia): parte quando `taskmgr.exe` è il programma in primo piano per la prima volta e
  si ferma un minuto dopo che il processo è chiuso. Così chi non vede ha la stessa storia di chi vede, che
  parte anch'essa dall'apertura di Gestione attività, e Grillo non misura nulla per il resto del tempo.
  Un'impostazione «misura sempre in sottofondo» (spenta di base) dà la storia anche prima dell'apertura.
- Il modulo per programma `grillo/app_modules/taskmgr.py` (`programs = {"taskmgr"}`) sa quale pagina è
  aperta (CPU, Memoria, Disco 0, Ethernet, Wi-Fi, GPU 0...) dall'`AutomationId` del pulsante selezionato nella
  barra a sinistra, e consegna al motore i grafici di quella pagina, nell'ordine dei loro elementi `chart`
  (per la GPU i motori come li nomina Gestione attività, poi la memoria condivisa). Se il focus è su un
  grafico o su un pulsante della barra, si parte da quel grafico. Se la pagina non si riconosce si passa a B,
  con il rettangolo dell'elemento `chart` e la scala letta dai suoi testi vicini.
- All'ingresso si dice una volta «valori misurati da Grillo» perché possono scostarsi di poco dal disegno.

### 3. Sorgente B: i pixel (`grillo/chart_pixels.py`, provabile su macOS con immagini sintetiche)

- **Il rettangolo**: quello dell'elemento raggiunto (focus o navigazione per oggetti), se è un'immagine, un
  riquadro o un elemento personalizzato abbastanza grande (scelta mia: almeno 120×60 px); altrimenti il
  riquadro più grande nella finestra che ha la forma di un grafico (bordo rettangolare con griglia, trovato con
  le funzioni di `detect.py`/`review.py`). Se non c'è nulla: «Non trovo un grafico qui».
- **L'area del grafico**: il bordo interno e le righe della griglia, che si riconoscono come linee lunghe e
  sottili di colore uniforme.
- **Le linee**: i colori che non sono sfondo, griglia o testo e che attraversano gran parte della larghezza;
  ogni colore è una serie. Per ogni colonna di pixel si prende il pixel più alto di quel colore (per le aree,
  il bordo superiore del riempimento). Le colonne si raggruppano in 60 punti (scelta mia, come i 60 secondi di
  Gestione attività; il costruttore può usare il numero di colonne se più piccolo). Le colonne senza
  pixel della linea restano vuote e si dicono «nessun dato».
- **La scala**: dai testi vicini al rettangolo, presi da UIA e, se mancano, dall'OCR `rapidocr` del bordo
  (che legge le cifre isolate): «100%», «0», «500 Kbps», «60 secondi». Il valore più alto trovato sul bordo
  sinistro o destro è il fondo scala; l'unità è quella scritta lì. Se manca, i valori si dicono «per cento
  dell'altezza» e il riassunto lo dice.
- Il tempo: se un testo dice «60 secondi», ogni punto vale un secondo; altrimenti i punti si numerano.
- Il nome della serie: dal nome UIA dell'elemento, o dal testo della legenda vicino a un campione del colore;
  altrimenti «linea 1», «linea 2».
- Sempre `approximate = True`: all'ingresso «valori letti dal disegno, approssimati».
- Il colore: si legge com'è, quindi funziona con tema chiaro e scuro; un colore troppo vicino allo sfondo
  fa dire «Non riesco a leggere la linea» invece di dare numeri.

### 4. Il motore: la modalità «esplora grafico» (nel lettore, come la revisione)

Si entra con **Grillo+Maiusc+G** (oggi libero). Il grafico è una **fotografia** presa all'ingresso: mentre si
scorre non si muove sotto le dita. La cattura dei tasti è quella della revisione (`keys.capture`), come
in `_review_key`.

| Tasto | Cosa fa |
|---|---|
| Sinistra / Destra | punto precedente / successivo |
| PagSu / PagGiù | 10 punti indietro / avanti |
| Home / Fine | il punto più vecchio / «adesso» |
| Su / Giù | linea precedente / successiva dello stesso grafico (Invio e Ricezione della rete) |
| Tab / Maiusc+Tab | grafico successivo / precedente della pagina (GPU: 3D, Copia, Codifica video...) |
| S | statistiche della linea: minimo, massimo, media, adesso, andamento |
| R | rifà la fotografia restando sullo stesso istante relativo («meno 12 secondi») |
| M / Maiusc+M | salta al massimo / minimo |
| C | copia i dati come testo (una riga per punto, tabulazioni) negli appunti |
| Esc | esce |

Frasi (in italiano; le chiavi in inglese come nel resto del codice):
- all'ingresso: «Grafico GPU, 3D, ultimi 60 secondi, valori misurati da Grillo. Adesso 34%, minimo 2,
  massimo 87 dodici secondi fa, in calo.» e poi il punto «adesso»;
- un punto: «meno 13 secondi, 85%»; se è un estremo si aggiunge «massimo» o «minimo»; senza secondi per
  punto: «punto 47 di 60, 85%»; con dati approssimati la parola «circa» solo nel riassunto, non a ogni punto
  (troppo rumore: scelta mia);
- cambio di linea o di grafico: il nome si dice solo quando cambia (regola di Zong et al.);
- ai bordi: «Inizio» / «Adesso», come «Inizio» / «Fine» della revisione.

**Unità come Gestione attività** (scelta mia, per la parità con chi vede): la rete in bit al secondo (Kbps,
Mbps, Gbps), il disco in KB/s e MB/s, la memoria in GB con una cifra decimale. Così i numeri detti sono gli
stessi scritti accanto al grafico.

**Lunghezza** (scelta mia): di base 60 punti da un secondo, come il grafico di Gestione attività. Il tasto
**meno** allarga a 10 minuti con 60 punti da 10 secondi (la media di ciascun intervallo, con il massimo
dell'intervallo detto se diverso di molto); il tasto **più** torna ai 60 secondi. Le statistiche e
l'andamento valgono per la finestra che si sta guardando, e il riassunto lo dice («ultimi 10 minuti»).
La frase va anche sulla barra braille come le frasi della revisione.

### 5. Comandi, guida, traduzioni

- `COMMANDS`: `(False, True, VK["g"]): ("explore_chart", ...)`, nella categoria della lettura dello schermo.
  In `grillo/command_gate.py` va tra i comandi che leggono (`READING`): apre una modalità e poi aspetta i tasti
  veri, come `review`. Dentro la modalità nessun tasto agisce sull'app; C scrive negli appunti di Grillo;
  una tabella «Esplora grafico, senza il tasto Grillo» come quella della revisione (`_review_keys`).
- `docs/reader.md` e `docs/it/lettore.md`: una sezione sui grafici, con cosa è esatto e cosa approssimato.
- Tutte le stringhe con `_()`, tradotte in `grillo/locale` (italiano), come chiede `test_no_untranslated`.

### 6. Prove

- macOS: `chart.py` (statistiche, andamento, frasi, unità), `chart_pixels.py` su immagini sintetiche (una
  linea, due linee, area piena, tema scuro, scala in testo, linea con buchi), il motore con un lettore finto
  (`Reader.for_tests`).
- Windows, su elitedesk (`C:\Tests\grillo\grafici`, ambiente comune `C:\Tests\grillo\.venv`): `system_meter` contro `psutil` e PDH veri; dal vivo con Gestione attività aperto
  (CPU, Memoria, Rete, GPU), confrontando i numeri detti con il testo accanto al grafico.

## Prima di tutto: cosa ha mostrato l'esplorazione (14 dicembre 2026)

Gestione attività di Windows 10 22H2 in italiano, scheda Prestazioni, letto con UIA da un processo elevato
nella sessione di adminmatto su elitedesk. Albero, screenshot e dati restano nelle note di questa sessione.

1. **I grafici sono elementi UIA propri**, tipo `Pane`, classe `chart`, con nome, `AutomationId` e rettangolo
   esatto. Non hanno valori né figli: i punti della storia non sono esposti, quindi servono A o B.
   - Barra a sinistra: un pulsante per risorsa (`dashSidebarCpuButton`, `dashSidebarMemoryButton`,
     `disk_entry_N`, `net_entry_N`, `gpu_entry_…`), ciascuno con il suo grafico piccolo e il valore attuale
     come testo (`sidebar_cpu_util` «48%», `sidebar_net_send_0`, `sidebar_net_recv_0` «0 Kbps»...).
   - Pagina a destra: `primaryCpuChart`; per il disco `disk_time_N` e `disk_util_N`; per la rete
     `net_activity_N`; per la GPU un grafico per motore (`mul_eng_…`) con il nome del motore in un pulsante
     accanto («3D», «Copy», «Video Decode», «Video Processing», in inglese anche con Windows in italiano) e
     la memoria condivisa (`shr_mem_…`).
2. **La scala è testo UIA vicino al grafico**: «100%» sopra a destra, «60 secondi» sotto a sinistra, «0» sotto
   a destra. Per rete e velocità del disco il fondo scala cambia da solo (`netChartMax` «100 Kbps»,
   `disk_rate_unit` «100 KB/s»). Quindi per B la scala si legge da UIA, senza OCR.
3. **Il modulo `taskmgr` riconosce la pagina e i grafici dagli `AutomationId`**, non dai nomi tradotti:
   il pulsante selezionato nella barra dà la pagina, i `chart` della pagina danno l'ordine dei grafici.
4. **La storia di Gestione attività parte dall'apertura**: subito dopo l'avvio il grafico è vuoto a sinistra.
   Misurare da quando Gestione attività va in primo piano dà quindi la stessa storia che vede chi guarda.
5. **`psutil.cpu_percent` non dà gli stessi numeri di Gestione attività.** In 30 secondi di confronto la CPU di
   `psutil` era quasi sempre più bassa del valore scritto, fino a 20-30 punti (per esempio 16 contro 50,
   29 contro 57). Gestione attività di Windows 10 usa il contatore che tiene conto della frequenza del
   processore. Per la CPU il campionatore usa quindi il contatore PDH
   `Processor Information(_Total)\% Processor Utility` (limitato a 100), non `psutil`. Il costruttore ripete il
   confronto con quel contatore. Se restano scarti di più di 5 punti, all'ingresso si legge anche il valore
   scritto da Gestione attività (`cpuUsage`) e si usa quello per «adesso».

Restano da vedere dal vivo, con il nucleo `uiAccess` installato: il tema scuro (per B) e la pagina Memoria,
che nel primo giro non è stata letta in dettaglio.

## Cosa resta al costruttore

- I nomi esatti delle classi e delle funzioni, e dove agganciare la modalità nel lettore.
- La taratura delle soglie (andamento, colori, dimensione minima del rettangolo).
- Come trattare i grafici a linea tratteggiata (Invio della rete in Gestione attività, se disegnata così):
  con A non serve; con B si può unire i trattini della stessa colonna.

## Le scelte fatte da me (da controllare)

- Comando Grillo+Maiusc+G; i tasti della tabella al punto 4.
- 10 minuti di storia, misura una volta al secondo, solo mentre Gestione attività è aperto (impostazione per
  misurare sempre, spenta di base).
- Grafico fermo all'ingresso e R per aggiornare, invece di un grafico che scorre da solo.
- «Circa» solo nel riassunto, non a ogni punto.
- 60 punti per i grafici letti dai pixel.
- Rete in bit come Gestione attività; tasti meno e più per passare da 60 secondi a 10 minuti.
- B (pixel) in un secondo rilascio, dopo A; i programmi veri su cui provarlo si scelgono durante
  l'esplorazione su elitedesk, tra quelli che non girano come amministratore.
