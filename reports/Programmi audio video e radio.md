# Grillo nei programmi audio, video e radio: prima ascoltare, poi osservare

Data: 10 dicembre 2026. Base: le note di ricerca (in inglese, fuori dal repo, nella cartella `research_notes/Programmi audio video e radio/` del branch di lavoro) e il codice al commit `775de57` (Version 0.2.2). Nel testo, **[verificato]** vuol dire letto nel codice o in una fonte citata; **[dedotto]** vuol dire ricavato dal codice o dalle fonti, ma non provato dal vivo.

## 1. Sintesi

Grillo oggi è un lettore guidato dal focus e dai tasti. Legge bene l'elemento che ha il focus subito dopo un tasto e legge a richiesta (barra di stato, finestra, OCR, modello). Non osserva niente nel tempo: valori, titoli, contatori e meter che cambiano senza un tasto restano muti. La scoperta più utile è che **REAPER con OSARA parla già attraverso Grillo**: OSARA manda le sue frasi come notifiche UI Automation e Grillo le riceve. Ma tre comportamenti di Grillo le rovinano: le notifiche vanno in coda invece di interrompere, le frasi uguali entro 2 secondi vengono scartate, e l'eco dei caratteri dice la lettera della scorciatoia prima del risultato. Questo è dedotto dal codice e non è stato provato dal vivo. Gli altri lettori rendono usabili questi programmi con tre idee: annunciare la conseguenza di ogni tasto, dare letture a richiesta con un tasto solo (doppia pressione per i dettagli), e far scegliere quanto parlare durante la riproduzione. Le persone cieche chiedono soprattutto: dove sono e cosa è selezionato, cosa è cambiato dopo un comando, i livelli senza guardare i meter, e una voce che non finisca nella registrazione. **Raccomandazione:** prima fare di Grillo un buon "ospite" per i programmi che parlano già (OSARA, SARA, Ableton Live 12, Audacity 3.x); poi aggiungere un livello generico di conseguenze e osservatori; poi pochi moduli per i programmi dove il supporto nativo è più debole (StationPlaylist, Audacity, GoldWave); le integrazioni via API dei programmi vengono dopo, solo su richiesta e una per volta.

Nota sull'utente: alla domanda su quali programmi usino gli utenti, ha scelto tutte e quattro le famiglie (REAPER/Audacity; Pro Tools/Cubase/Studio One; DaVinci/Premiere; programmi radio), senza dire cosa non funziona in particolare. Quindi le priorità qui sotto vengono dalla ricerca, non da segnalazioni.

## 2. Lo stato di oggi in Grillo

### Prove dal vivo non fatte

Nessuna frase di questa sezione è stata ascoltata dal vivo. Il 10 dicembre 2026 il PC di prova Windows "Reborn" era alla schermata di accesso (solo LogonUI nella sessione 2, nessun explorer), e su Reborn non c'è installato nessun programma audio o radio. Tutto quello che segue è letto nel codice.

### OSARA parla già a Grillo, ma Grillo lo degrada

OSARA, l'estensione di REAPER, crea una finestra nascosta 1x1 di classe `REAPEROSARANotificationWND` e parla chiamando `UiaRaiseNotificationEvent`. Usa `NotificationProcessing_MostRecent` quando la frase deve interrompere (per esempio gli spostamenti del cursore) e `NotificationProcessing_All` negli altri casi (`src/uia.cpp:340-347` nel sorgente di OSARA). In modalità automatica OSARA spegne le notifiche UIA solo se trova JAWS (jhook.dll) o Dolphin (`uia.cpp:314-338`); c'è un'impostazione `uiaNotificationEvents` (0 spento, 1 automatico, 2 forzato). Con Grillo, quindi, le notifiche restano accese **[verificato nel sorgente OSARA, riportato in verifiche_coordinatore.md]** ([OSARA](https://github.com/jcsteh/osara)).

Grillo si iscrive alle notifiche UIA su tutto il desktop (`grillo/events.py:686-700`) e le passa a `_notification` (`grillo/reader.py:584-594`). Se REAPER è in primo piano, la frase di OSARA arriva a `_announcement` e viene detta **[verificato nel codice]**. Tre comportamenti la peggiorano **[dedotto dal codice, non provato]**:

1. **MostRecent viene ignorato.** `HandleNotificationEvent` riceve l'argomento `processing` ma non lo usa (`grillo/events.py:689-697`). Ogni annuncio è detto con `interrupt=False`, cioè in coda dopo quello che si sta dicendo (`grillo/reader.py:579`). Se l'utente tiene premuta una freccia per spostare il cursore di modifica, Grillo legge una fila di posizioni vecchie invece dell'ultima. NVDA invece interrompe quando l'app chiede MostRecent.
2. **Doppioni scartati per 2 secondi.** La stessa frase entro `REPEATED = 2.0` secondi viene buttata (`grillo/reader.py:94`, `573-576`). In REAPER questo può zittire risultati veri: andare avanti e indietro tra due tracce, premere due volte un tasto di lettura, rimettere uno stato com'era.
3. **Eco della lettera.** L'eco dei caratteri, quando è attiva, parla su ogni tasto stampabile in qualunque programma, non solo nei campi di testo (`grillo/reader.py:1090-1102`: l'eco non guarda la variabile `writes`). REAPER con OSARA, Audacity e StationPlaylist usano scorciatoie di una lettera, quindi l'utente sente la lettera prima del risultato di OSARA. In più ogni tasto zittisce la voce (`grillo/reader.py:498-503`).

Lo stesso meccanismo vale probabilmente per ogni programma che parla con notifiche UIA. Per Audacity 3.x non è verificato.

### Cosa legge Grillo e cosa no

| Area | Oggi in Grillo | Riferimento |
|---|---|---|
| Cambi di valore, nome, stato | Ascoltati solo entro 0,5 s da un tasto (`AFTER_CHANGE`), e solo per l'elemento con il focus. Si dice solo la parte nuova, per esempio "42". | `grillo/reader.py:93`, `474-485`, `1151-1205` |
| Eventi UIA di proprietà | Nessun `AddPropertyChangedEventHandler`, nessun evento di struttura. | `grillo/events.py:629-749` |
| Cursori e fader | Solo il numero di `RangeValue`. Niente minimo, massimo, percentuale, unità. La stringa del pattern Value (per esempio un valore già formattato dall'app in dB) è detta solo per campi e combo. | `grillo/reader.py:222-232` |
| Valore mosso con mouse, riproduzione, controller MIDI, automazione | Muto. | `grillo/reader.py:484` |
| Liste con colonne (playlist) | Solo il nome della riga, di solito la prima colonna. Intestazioni di colonna solo in braille. Navigazione per colonne solo nelle pagine web. | `grillo/reader.py:930-940`; `grillo/web.py:614-664` |
| Barra di stato | Solo a richiesta (Grillo+Fine), e solo la prima `StatusBar` UIA. Niente annuncio automatico. | `grillo/events.py:494-504` |
| Titolo della finestra | Detto solo quando cambia la finestra in primo piano. I cambi del titolo non vengono annunciati. | `grillo/reader.py:1040-1046` |
| Annunci da app in secondo piano | Scartati, tranne le notifiche di Windows. I canali NVDA/JAWS invece passano anche dal secondo piano. | `grillo/reader.py:567-572`, `589-591`, `609-630` |
| OCR | Finestra intera a richiesta (Grillo+Shift+B). Nessun comando per una regione, nessun osservatore di regione. | `grillo/reader.py:1439-1452`; `grillo/ocr.py:74` |
| Esplorazione dello schermo | Ruoli riconosciuti: pulsante, campo, casella, opzione, tendina, scheda, elemento, testo. Niente cursore, manopola, meter, forma d'onda, timeline, clip. | `grillo/roles.py:23` |
| Descrizione col modello | Grillo+D descrive la schermata, Grillo+Shift+D l'elemento. | `grillo/reader.py:1481-1485`, `1810-1826` |
| Voce e audio | Si può scegliere un dispositivo di uscita separato per la voce. Mono su tutti i canali, niente panning, niente ducking, nessun suono di avanzamento o conto alla rovescia. | `grillo/settings.py:464-477`; `grillo/speech.py:692`, `721-728` |

### I moduli per programma sono troppo stretti

La classe `Module` (`grillo/app_modules/__init__.py:16-122`) ha agganci utili: `focus_now` può riscrivere nome e valore, `notice` può prendersi le notifiche dell'app, `key` viene chiamato a ogni tasto. Il modulo console è l'esempio di "osserva qualcosa e parla": ha un suo thread, si iscrive a TextChanged e manda un lavoro alla coda del lettore (`grillo/app_modules/console.py:190-218`, `268-289`). Mancano però cose necessarie per un programma audio **[verificato nel codice]**: comandi propri del modulo (i comandi sono globali, `grillo/commands.py:65-118`), intercettazione di tasti, un aggancio "dopo il tasto, quando l'app ha reagito", agganci per cambio di proprietà o di titolo, un timer, un lavoro generico "di' questo" (il più vicino è `annuncio`, con filtro primo piano e doppioni a 2 s), una ricerca per AutomationId, impostazioni per programma. L'elenco dei moduli è scritto a mano (`grillo/app_modules/__init__.py:150-168`).

Una cosa invece c'è già: Grillo riceve i messaggi del controller client di NVDA e dell'API di JAWS (`grillo/receivers.py`; `grillo/reader.py:609-630`), anche da app in secondo piano. Programmi come SARA, che parlano con il controller di NVDA, dovrebbero quindi già parlare con Grillo **[dedotto]**.

## 3. Cosa fanno gli altri

### DAW ed editor audio

**REAPER con OSARA** è il modello di riferimento. OSARA è un'estensione dentro REAPER, non un componente del lettore, e funziona con NVDA, JAWS e VoiceOver. L'ultima versione è la 2026.11.15.2381, del 15 novembre 2026 ([OSARA snapshots](https://osara.reaperaccessibility.com/snapshots/)). Annuncia da sola le conseguenze: informazioni sulla traccia quando ci si sposta, cambi di mute, solo, arm, monitor, fase e volume, informazioni sull'item, posizione del cursore dopo ogni spostamento, marker raggiunti, "automated" dopo il valore di un parametro automatizzato ([OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)). Spostando il cursore di un beat dice "bar 1 beat 2 0%"; con "report full time" spento dice solo la parte cambiata, "beat 2" ([OSARA](https://osara.reaperaccessibility.com/)). Poi ha tasti di lettura a richiesta: Ctrl+Shift+J per posizione, stato del trasporto e marker vicini (una pressione in misure.beat, due in minuti:secondi); Ctrl+Shift+Space per la selezione (due pressioni aprono un dialogo con il testo); J e K per il picco della traccia; liste delle tracce mute, in solo, armate. Il Peak Watcher avvisa quando un livello supera una soglia, con tenuta regolabile. Il dialogo Ctrl+F12 decide cosa dire durante la riproduzione, lo scrub, la registrazione ([OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)).

**Audacity 3.x** funziona bene su Windows con JAWS, NVDA e Narrator con la sua accessibilità nativa: il lettore legge la traccia o il campo della barra con il focus. Restano inaccessibili l'inviluppo d'ampiezza, le Time Track e gli Smart clip ([manuale Audacity](https://manual.audacityteam.org/man/accessibility.html)). **Audacity 4**, su un nuovo framework, è solo in parte accessibile secondo la dichiarazione del 27 agosto 2026 ([Audacity Accessibility Statement](https://www.audacityteam.org/legal/accessibility/)). È un rischio di regressione: molti utenti probabilmente restano sulla 3.x.

**GoldWave** ha script JAWS mantenuti da Doug Lee (revisione 80, luglio 2025). Leggono a richiesta: tempo trascorso (Alt+Shift+E), ultima azione (Alt+Shift+A), formato (Alt+Shift+I), avanzamento di un'elaborazione (Alt+Shift+P). L'avanzamento viene detto ogni 2 secondi o a ogni passo del 5%; i cursori di volume, bilanciamento e velocità parlano al focus e quando cambiano ([dlee.org GoldWave](https://dlee.org/goldwave/)). Esiste anche un add-on NVDA, ma nome e pagina non sono confermati ([AppleVis](https://applevis.com/comment/198427)).

**Pro Tools** si usa su Mac con VoiceOver e **Flo Tools**, macro gratuite per Keyboard Maestro (2026.8.2, settembre 2026). Un "Inspector" a lettere singole dice mute, solo, record, insert, send e routing della traccia; rapporti sull'intera sessione dicono quante tracce sono mute o in solo e quali; suoni distinti segnalano un'attesa. Flo Tools legge i nomi degli elementi dell'interfaccia: quando Avid li rinomina, le macro si rompono ([Production Expert](https://www.production-expert.com/production-expert-1/flo-tools-2026-pro-tools-accessibility-macros-ten-years-on)).

**Logic Pro** è considerato il DAW più accessibile, tutto con VoiceOver nativo ([KVR Audio](https://www.kvraudio.com/news/-66843)). **Ableton Live 12** supporta i lettori di schermo su macOS e Windows ed è provato con NVDA, Narrator e JAWS. Ha un menu Accessibilità con "Speak Menu Commands", "Speak Minimum and Maximum Slider Values" e "Speak Time in Seconds", e dà un riscontro per ogni modifica di un punto di automazione ([manuale Ableton](https://www.ableton.com/en/live-manual/12/accessibility-and-keyboard-navigation)). È un modello "albero di accessibilità": focus, nome, ruolo, valore. **Cubase** su Mac, secondo un utente nell'ottobre 2026, è in gran parte illeggibile per VoiceOver ([forum Steinberg](https://forums.steinberg.net/t/important-accessibility-request-for-cubase/1042862)). Per Studio One, Bitwig, FL Studio e Samplitude non è stato trovato supporto. **Adobe Audition** è di fatto inaccessibile secondo il rapporto di conformità di Adobe ([Adobe ACR](https://www.adobe.com/accessibility/compliance/adobe-audition-2025-acr-windows-acr.html)).

Per i plugin con interfaccia grafica, NVDA ha **SIBIAC**: OCR Tesseract più definizioni per singolo plugin, con clic del mouse ([REAPER Accessibility Wiki](https://reaperaccessibility.com/wiki/SIBIAC_add_on_for_NVDA)). Native Instruments fa parlare le sue tastiere e Maschine con l'Accessibility Helper ([Native Instruments](https://www.native-instruments.com/en/specials/ni-accessibility-helper/)).

### Montaggio video

Nessun programma di montaggio professionale si usa da cima a fondo con un lettore di schermo. Adobe scrive che Premiere Pro "does not have support for a screen reader" ([Adobe ACR Premiere Pro](https://www.adobe.com/accessibility/compliance/adobe-premiere-pro-win-2024-acr)). Vegas Pro idem ([MAGIX VPAT](https://www.magix.com/ca/support/technical-support/voluntary-product-accessibility-templates/vegas-pro)). DaVinci Resolve nel 2021 non riceveva il focus nella maggior parte dell'interfaccia ([Columbia DFI](https://www.tc.columbia.edu/digitalfuturesinstitute/learning--technology/individual-tool-pages/davinci-resolve)); non c'è una prova recente. Il punto debole è sempre la timeline disegnata: non espone le clip, quindi nessun lettore può dire quale clip c'è sotto la testina o dove sono i punti di entrata e uscita. Non è stata trovata nessuna prova di un programma che lo dica.

Le strade che funzionano evitano la timeline. Shotcut suggerisce di lavorare nel player sorgente con I, O e la playlist ([forum Shotcut](https://forum.shotcut.org/t/a-guide-for-blind-users/13213)). **REAPER con OSARA** monta il video come l'audio: taglio, spostamento, dissolvenze, tutto detto da OSARA; il Video Processor per titoli e zoom è "not 100% accessible" ([REAPER Accessibility Wiki](https://reaperaccessibility.com/wiki/Ideas_for_video_editing)). Nuovi editor fatti da persone cieche mostrano la timeline come una lista: Ultra Creative Suite usa un ListView Win32 nativo, con nome, tipo, durata, posizione e una descrizione AI di ogni clip, e annuncia ogni azione con live region ([dev.to](https://dev.to/demirajvazi10max/im-blind-i-built-a-professional-video-editor-heres-why-3681)). Per capire cosa c'è nell'immagine si usano descrizioni AI, come Vision Assistant Pro per NVDA, che genera audiodescrizioni in SRT e MP3 ([AppleVis](https://www.applevis.com/comment/200348)).

### Radio

**StationPlaylist (SPL)** domina tra i conduttori ciechi. L'add-on NVDA (versione 27.01) usa quattro meccanismi ([readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)). Primo, **annunci automatici**: ascolta i cambi di nome nella barra di stato Delphi `TStatusBar` e tratta come interruttore ogni voce che finisce in "On" o "Off" (automazione, microfono, line in, registrazione), detta a voce o con un suono; allarmi di intro e di fine brano con toni a 440 Hz e circa 512 Hz, regolabili fino a 9 e 59 secondi; allarme del microfono rimasto aperto; "cart stopped" quando un jingle finisce. Secondo, **letture dirette**: tempo rimanente Ctrl+Alt+T, tempo trascorso Alt+Shift+T, tempo all'inizio dell'ora. Terzo, il livello **SPL Assistant**: si entra con un tasto (un beep conferma) e poi una lettera legge uno stato, per esempio A automazione, M microfono, N prossimo brano, D durata rimanente della playlist, I ascoltatori. Quarto, **SPL Controller**, un livello globale che comanda Studio da qualunque programma. In più c'è l'esplorazione delle colonne: Ctrl+NVDA+1…0 leggono le colonne 1–10 della riga, doppia pressione per vederle in una finestra, Ctrl+Alt+frecce per muoversi tra colonne. L'add-on ha tolto nel tempo frasi inutili ("blank" per le colonne vuote, "no track playing"): la verbosità in diretta è un problema vero ([changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)).

Gli **script JAWS di Hartgen** per SPL (30 sterline l'anno) danno avvisi di fine intro e fine brano che funzionano "even when focus is outside StationPlaylist", tempo rimanente per tutti i player, conti alla rovescia in braille e suoni per il microfono ([Hartgen Consultancy](https://hartgenconsultancy.com/studio)). SPL è scritto in Delphi 7 e non espone interfacce di accessibilità: molte etichette sono testo statico accanto ai campi, che NVDA non lega al campo e JAWS sì ([NVDA issue #14850](https://github.com/nvaccess/nvda/issues/14850)).

Gli altri programmi sono messi peggio. **RadioBOSS** ha una modalità per lettori di schermo parziale (Ctrl+Shift+A), con Ctrl+F9 per il brano corrente e Shift+F9 per il tempo rimanente; la cartwall si raggiunge solo con la navigazione a oggetti ([forum DJSoft](https://www.djsoft.net/community/threads/accessibility-radioboss-screen-reader-accessibility.4088/)). **PlayIt Live** dichiara di non supportare i lettori ([PlayIt](https://www.playitsoftware.com/Support/FeatureRequests/133/Support-for-screen-readers--accessibility-)). Per mAirList, RadioDJ, ZaraRadio, SAM e Jazler non c'è supporto documentato. **SARA**, un nuovo playout open source per NVDA, parla con il controller di NVDA ma è ancora in fase iniziale ([GitHub SARA](https://github.com/michaldziwisz/sara)).

## 4. I bisogni delle persone cieche

L'ordine viene dalla frequenza con cui ogni bisogno compare nelle fonti. Non è un conteggio di discussioni nelle mailing list, che non è stato possibile leggere.

1. **Dove sono e cosa è selezionato**: posizione del cursore, selezione, item, marker, nel formato di tempo scelto. Domina le richieste a OSARA (minuti:secondi, separatori locali, più contesto sulla selezione) ([issue OSARA](https://github.com/jcsteh/osara/issues?q=is%3Aissue+label%3Aenhancement)).
2. **Cosa è cambiato dopo un comando**: confermare il cambio, dire il nuovo valore, spiegare un errore (issue #1384, perché non riesco a dividere l'item). Felix Garcia apprezza Pro Tools perché "Pro Tools tells you what you're doing" ([Transom](https://transom.org/2026/why-and-how-to-hire-a-blind-producer/)).
3. **Livelli e loudness senza meter**: picchi, LUFS, clipping.
4. **Plugin e interfacce grafiche**: valori detti male o per niente (una forma d'onda letta come cursore 0–1).
5. **La voce che si mescola all'audio**: Audacity registra anche la voce di NVDA se va sulla stessa scheda; la soluzione comune è un dispositivo separato ([forum Audacity](https://forum.audacityteam.org/t/record-audio-but-not-the-voice-of-screen-reader-nvda/64439)). Inserire un dispositivo USB può spostare la voce e lasciare muti ([audacity4blind](https://ipv6.freelists.org/post/audacity4blind/losing-speech,7)).
6. **In radio, il tempo**: tempo rimanente, conto alla rovescia dell'intro, inizio dell'ora, anche quando si lavora in un'altra finestra.
7. **Liste lunghe con colonne** (playlist, librerie) e stato di microfono, automazione, encoder.
8. **Nel video**: sapere cosa c'è sotto la testina e cosa si vede nell'immagine.

### Gli schemi di descrizione che funzionano

| Schema | Esempio nelle fonti |
|---|---|
| Annuncio della conseguenza, solo per l'effetto diretto del tasto | OSARA dice mute, solo, arm, posizione dopo ogni spostamento |
| Lettura a richiesta con un tasto | OSARA Ctrl+Shift+J; GoldWave Alt+Shift+E; SPL Ctrl+Alt+T |
| Doppia pressione per i dettagli | OSARA: misure.beat poi minuti:secondi; selezione poi dialogo di testo; SPL: colonna poi finestra |
| Livello a una lettera | SPL Assistant; Inspector di Flo Tools |
| Verbosità per contesto, anche durante la riproduzione | dialogo Ctrl+F12 di OSARA, ogni voce con un'azione da assegnare a un tasto |
| Dire solo cosa è cambiato | "beat 2" invece di "bar 1 beat 2 0%" |
| Osservatore di soglia con tenuta | Peak Watcher di OSARA |
| Beep e suoni invece di parole | toni di intro e outro di SPL; suoni d'attesa di Flo Tools; interruttori di SPL a scelta voce o suono |
| Voce su un dispositivo separato | pratica comune; NVDA Sound Split manda la voce su un canale ([NV Access](https://www.nvaccess.org/?p=30731)) |
| Togliere le frasi inutili | SPL ha rimosso "blank", "no track playing", "Not selected" |

## 5. Cosa manca in Grillo

| Bisogno | Cosa manca | Dove intervenire |
|---|---|---|
| Conseguenze (2), soprattutto con OSARA | Rispettare MostRecent; doppioni più intelligenti; niente eco delle lettere fuori dai campi | `grillo/events.py:689-697`; `grillo/reader.py:573-579`, `1090-1102` |
| Conseguenze su elementi senza focus (2) | Un aggancio "dopo il tasto, quando l'app ha reagito" per i moduli; osservare barra di stato, titolo, una regione | `Module.key`; `grillo/reader.py:1074-1127` |
| Valori di cursori e fader (2, 4) | Leggere la stringa del pattern Value per cursori e controlli personalizzati; minimo e massimo; cambi di valore senza tasto (con limite di frequenza) | `grillo/reader.py:222-232`; `grillo/events.py:51-62` |
| Dove sono (1) | Cambi del titolo e della barra di stato non annunciati; nessuna lettura di un campo preciso per AutomationId | `grillo/reader.py:1040-1046`; `grillo/events.py:494-504` |
| Liste con colonne (7) | Leggere la colonna N della riga, intestazioni a voce, muoversi tra colonne fuori dal web | accanto a `column_header`, `grillo/events.py:357-373` |
| Tempo in radio (6) | Osservatori di testo e conti alla rovescia; annunci da un'app in secondo piano | `grillo/reader.py:567-572` |
| Livelli (3) | Nessun osservatore di soglia; nessun suono per avanzamento o clipping | `grillo/speech.py:721-728` |
| Voce separata (5) | C'è il dispositivo separato. Mancano: scelta di un solo orecchio (panning), avviso se il dispositivo scompare | `grillo/speech.py:692` |
| Verbosità per contesto | Nessuna impostazione per programma; nessuna modalità "in riproduzione" | `grillo/settings.py` |
| Comandi del programma | Nessun comando o tasto per modulo, nessun livello a una lettera, registro scritto a mano | `grillo/commands.py:65-118`; `grillo/app_modules/__init__.py:150-168` |
| Plugin e video (4, 8) | Esplorazione senza ruoli audio (cursore, manopola, meter, timeline); nessun OCR di una regione | `grillo/roles.py:23`; `grillo/ocr.py:74` |
| Programmi con privilegi elevati | Non leggibili; alcuni playout girano elevati | docs/reader.md:306 |

## 6. Approcci possibili

### A. Moduli per singolo programma

Un file per programma in `grillo/app_modules/` con nome dell'eseguibile, comandi propri e letture fatte su misura. Esempi: un modulo REAPER che collabora con OSARA (si prende le notifiche con `notice`, toglie l'eco delle lettere, interrompe su MostRecent); un modulo StationPlaylist con letture di tempo, colonne e interruttori della barra di stato; un modulo Audacity per i campi della barra di selezione; un modulo GoldWave per tempo trascorso e avanzamento.

**Pro:** risultato migliore per chi usa quel programma; è il modello che ha funzionato per SPL e GoldWave. **Contro:** si rompe quando il programma cambia (come Flo Tools con Pro Tools); serve qualcuno che usi il programma per provarlo; senza estendere `Module` ogni modulo deve reinventare thread e timer come fa il modulo console. **Costo:** medio-alto per ogni programma, e continuo nel tempo. L'add-on SPL ha avuto molte versioni nel solo 2026.

### B. Un livello generico di conseguenze e osservatori

Funzioni valide per tutti i programmi: dopo un tasto, dire cosa è cambiato nell'elemento con il focus, nella barra di stato, nel titolo o in una regione osservata (con eventi UIA di proprietà o, se non c'è altro, OCR); dire i cambi di valore dei cursori con il testo dell'app ("-6.0 dB" invece di un numero nudo, se l'app lo espone); leggere le colonne di una lista; una modalità "in riproduzione" che parla meno. Su questo livello i moduli A diventano piccoli: dichiarano quale campo osservare e con quale regola.

**Pro:** aiuta anche programmi che nessuno ha studiato, compresi quelli scelti dall'utente senza dettagli (Cubase, Studio One, DaVinci); riusa pezzi che ci sono già (`screen._signature` in `grillo/screen.py:389-397`, `ocr.read(rect)`, il modello del modulo console). **Contro:** il rischio di parlare troppo è alto; ci vogliono limiti di frequenza e buone regole su cosa ignorare; sui controlli disegnati a mano UIA non dà niente e l'OCR a intervalli costa CPU. **Costo:** medio, una volta sola, più la messa a punto.

### C. Usare le API dei programmi

Parlare direttamente con il programma. **REAPER**: OSC e ReaScript sono le API più complete ([REAPER OSC](https://www.reaper.fm/sdk/osc/osc.php)); ma OSARA esiste già ed è lo standard di fatto, quindi Grillo deve collaborare con OSARA, non rifarlo. **Pro Tools**: PTSL (gRPC) legge sessione, trasporto, selezione e marker, ma non meter, fader o mute/solo ([py-ptsl](https://py-ptsl.readthedocs.io/en/latest/implementation.html)). **Cubase**: MIDI Remote API, script JavaScript dentro Cubase che leggono i valori solo tramite eventi di cambio ([MIDI Remote API](https://steinbergmedia.github.io/midiremote_api_doc)). **Audacity**: mod-script-pipe, spento di default e fragile ([manuale Audacity](https://manual.audacityteam.org/man/scripting.html)). **mAirList**: REST sulla porta 9300, ma i comandi documentati sono azioni, non letture di stato ([mAirList REST](https://wiki.mairlist.com/config:remotecontrol:rest)). **DaVinci Resolve**: API Python e Lua con `GetCurrentTimecode()` per la testina e gli item della timeline ([forum Blackmagic](https://forum.blackmagicdesign.com/viewtopic.php?p=1033146)); è l'unica strada vista per dire "clip sotto la testina" in un montatore professionale, ma nessuno l'ha costruita per persone cieche.

**Pro:** dati esatti, indipendenti da come è disegnata l'interfaccia. **Contro:** ogni API è diversa, alcune vanno attivate dall'utente, alcune richiedono licenze o versioni a pagamento (per Resolve non è verificato se la versione gratuita accetta script esterni); aprono porte o pipe locali, quindi c'è un tema di sicurezza. **Costo:** alto per ogni programma.

### Complemento: descrizione col modello

Grillo ha già Grillo+D (descrivi la schermata) e Grillo+Shift+D (descrivi l'elemento). Per le interfacce dei plugin e per l'immagine di un video, dove UIA non dà niente, è il complemento naturale: non sostituisce le letture veloci, ma risponde a "cosa c'è qui?". Gli strumenti simili nel mondo NVDA (AI Content Describer, Vision Assistant Pro) mostrano che gli utenti lo usano già così ([GitHub AI-content-describer](https://github.com/cartertemm/AI-content-describer)). Uno studio dell'Università del Maryland avverte che le descrizioni lunghe nascondono la risposta utile ([Digital Trends](https://digitaltrends.com/cool-tech/ai-apps-blind-users-umd-study)): conviene chiedere al modello risposte brevi e mirate.

## 7. Raccomandazione

**Fase 1: essere un buon ospite per i programmi che parlano già.** È il lavoro più piccolo con l'effetto più grande. Rispettare `NotificationProcessing_MostRecent` (e ImportantMostRecent) interrompendo la voce; per le notifiche dell'app in primo piano togliere il filtro dei doppioni a 2 secondi, o renderlo più furbo (per esempio scartare solo il doppione che arriva per due strade nello stesso istante); non fare l'eco delle lettere fuori dai campi di testo, almeno quando l'app ha appena mandato una notifica o quando c'è un modulo che lo chiede. La compatibilità con il controller client di NVDA c'è già e copre programmi come SARA. Perché per prima: REAPER con OSARA è il percorso più maturo sia per l'audio sia per il video, e oggi Grillo lo riceve ma lo rovina. Correggere tre comportamenti sblocca tutto il lavoro di OSARA senza scrivere un modulo REAPER.

**Fase 2: il livello generico B.** Nell'ordine: leggere la stringa del pattern Value per cursori e controlli personalizzati, con minimo e massimo; dire i cambi di valore dell'elemento con il focus anche senza tasto, con un limite di frequenza; osservatori di barra di stato e titolo, attivabili per programma; lettura delle colonne di una riga (un tasto per la colonna N, doppia pressione per tutte); un aggancio per i moduli "dopo il tasto, quando l'app ha reagito"; una modalità "in riproduzione" che parla meno. Perché: copre i bisogni 1, 2 e 7 per molti programmi insieme, e prepara gli attrezzi per la fase 3. Le famiglie scelte dall'utente (Cubase, Studio One, DaVinci, Premiere) hanno poco supporto nativo: lì B dà almeno le letture a richiesta, A non avrebbe niente da leggere.

**Fase 3: pochi moduli dove il supporto nativo è più debole.** StationPlaylist (tempo rimanente e trascorso, interruttori della barra di stato, colonne, allarme di fine brano con un suono), Audacity 3.x (campi della barra di selezione, stato delle tracce), GoldWave (tempo trascorso, avanzamento). Perché questi: sono su Windows, sono usati davvero da persone cieche secondo le fonti, e i loro script per JAWS e NVDA mostrano già cosa serve. Per StationPlaylist l'avviso di fine brano deve funzionare anche fuori dal programma, quindi serve un'eccezione al filtro "solo primo piano" per questo modulo.

**Fase 4, più avanti: integrazioni via API (C), una per programma e solo se l'utente le attiva.** Per REAPER non serve: c'è OSARA. Resolve è il candidato più interessante per il video, mAirList e PTSL vengono dopo. Perché tardi: costano molto, cambiano con le versioni e aprono porte locali. Meglio farle quando ci sarà un utente reale che le chiede.

## 8. Lacune e cose da verificare

Niente di quanto sopra è stato provato dal vivo. Da fare su Reborn, dopo aver scelto il disegno: installare Audacity 3.x e REAPER (versione di prova) con OSARA; fare il dump dell'albero UIA con `tools/diagnose_app.py`; registrare cosa dice Grillo tenendo premuta una freccia in REAPER, premendo due volte un tasto di lettura OSARA, alternando due tracce, e usando le scorciatoie a una lettera con l'eco attiva. Verificare anche se Audacity 3.x manda notifiche UIA o solo eventi di focus.

Restano aperti, secondo le note: le frasi esatte di OSARA per volume, pan e mute (non confermate nelle fonti); le frasi esatte degli allarmi SPL e degli script Hartgen; come Audacity 3.x pronuncia le tracce; se Studio One, Bitwig, FL Studio e Kdenlive hanno un supporto qualsiasi; se DaVinci Resolve 19/20 è migliorato dal 2021; se la versione gratuita di Resolve accetta script esterni; i messaggi OSC esatti di REAPER e la loro frequenza. Le mailing list (RWP, audacity4blind, utenti StationPlaylist) e AppleVis non erano leggibili, quindi l'ordine dei bisogni è una stima. L'articolo di Saha e Piper (ASSETS 2020) sui produttori audio ciechi non è stato letto ([PDF](https://www.ics.uci.edu/~ampiper/papers/assets20-saha.pdf)). Non è verificato se il ducking di NVDA funzioni su Windows recenti. Infine non sappiamo quali programmi usino davvero gli utenti di Grillo: conviene chiederlo con un esempio concreto di cosa non funziona.

## 9. Fonti

DAW ed editor audio
- OSARA, sito: https://osara.reaperaccessibility.com/
- OSARA, snapshots: https://osara.reaperaccessibility.com/snapshots/
- OSARA, readme: https://github.com/jcsteh/osara/blob/master/readme.md
- OSARA, sorgente: https://github.com/jcsteh/osara
- OSARA, richieste di funzioni: https://github.com/jcsteh/osara/issues?q=is%3Aissue+label%3Aenhancement
- Audacity, manuale accessibilità: https://manual.audacityteam.org/man/accessibility.html
- Audacity, dichiarazione di accessibilità: https://www.audacityteam.org/legal/accessibility/
- Audacity, VPAT: https://www.audacityteam.org/vpat/
- Audacity, scripting: https://manual.audacityteam.org/man/scripting.html
- Audacity, forum (voce registrata): https://forum.audacityteam.org/t/record-audio-but-not-the-voice-of-screen-reader-nvda/64439
- audacity4blind, voce persa: https://ipv6.freelists.org/post/audacity4blind/losing-speech,7
- Script JAWS per GoldWave: https://dlee.org/goldwave/
- AppleVis, GoldWave e REAPER: https://applevis.com/comment/198427
- Adobe Audition ACR: https://www.adobe.com/accessibility/compliance/adobe-audition-2025-acr-windows-acr.html
- Flo Tools 2026: https://www.production-expert.com/production-expert-1/flo-tools-2026-pro-tools-accessibility-macros-ten-years-on
- Flo Tools GitHub: https://github.com/flotools/flotools
- KVR Audio 2026: https://www.kvraudio.com/news/-66843
- Ableton Live 12, manuale: https://www.ableton.com/en/live-manual/12/accessibility-and-keyboard-navigation
- Ableton FAQ: https://help.ableton.com/hc/en-us/articles/11762577169948
- Forum Steinberg (Cubase): https://forums.steinberg.net/t/important-accessibility-request-for-cubase/1042862
- Native Instruments Accessibility Helper: https://www.native-instruments.com/en/specials/ni-accessibility-helper/
- SIBIAC: https://reaperaccessibility.com/wiki/SIBIAC_add_on_for_NVDA
- Transom 2026: https://transom.org/2026/why-and-how-to-hire-a-blind-producer/
- Saha e Piper, ASSETS 2020: https://www.ics.uci.edu/~ampiper/papers/assets20-saha.pdf

API
- REAPER OSC: https://www.reaper.fm/sdk/osc/osc.php
- py-ptsl: https://py-ptsl.readthedocs.io/en/latest/implementation.html
- Steinberg MIDI Remote API: https://steinbergmedia.github.io/midiremote_api_doc
- mAirList REST: https://wiki.mairlist.com/config:remotecontrol:rest
- mAirList comandi: https://wiki.mairlist.com/reference:remote_control_commands
- DaVinci Resolve API (forum): https://forum.blackmagicdesign.com/viewtopic.php?p=1033146

Video
- Adobe Premiere Pro ACR 2024: https://www.adobe.com/accessibility/compliance/adobe-premiere-pro-win-2024-acr
- MAGIX VPAT Vegas Pro: https://www.magix.com/ca/support/technical-support/voluntary-product-accessibility-templates/vegas-pro
- Columbia DFI, DaVinci Resolve: https://www.tc.columbia.edu/digitalfuturesinstitute/learning--technology/individual-tool-pages/davinci-resolve
- Shotcut, guida per utenti ciechi: https://forum.shotcut.org/t/a-guide-for-blind-users/13213
- REAPER Accessibility Wiki, video: https://reaperaccessibility.com/wiki/Ideas_for_video_editing
- Ultra Creative Suite: https://dev.to/demirajvazi10max/im-blind-i-built-a-professional-video-editor-heres-why-3681
- Vision Assistant Pro: https://www.applevis.com/comment/200348
- AI Content Describer: https://github.com/cartertemm/AI-content-describer
- Studio UMD su Be My AI: https://digitaltrends.com/cool-tech/ai-apps-blind-users-umd-study

Radio
- Add-on NVDA StationPlaylist, readme: https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md
- Add-on SPL, changes: https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md
- Add-on SPL, internals: https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md
- NVDA issue #14850: https://github.com/nvaccess/nvda/issues/14850
- Hartgen Consultancy, script JAWS per SPL: https://hartgenconsultancy.com/studio
- RadioBOSS, forum accessibilità: https://www.djsoft.net/community/threads/accessibility-radioboss-screen-reader-accessibility.4088/
- PlayIt Live: https://www.playitsoftware.com/Support/FeatureRequests/133/Support-for-screen-readers--accessibility-
- SARA: https://github.com/michaldziwisz/sara
- NVDA Sound Split: https://www.nvaccess.org/?p=30731
