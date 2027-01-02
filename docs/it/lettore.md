# Il lettore di schermo

Come funziona il lettore di Grillo e come si usa con la tastiera. Torna al [README](../../README.it.md).

## Avvio e comandi

`python -m grillo --reader` avvia solo il lettore: niente assistente, niente chiavi, niente rete (`--lettore`,
l'opzione italiana della 0.2.1 e precedenti, funziona ancora).
Annuncia l'elemento che prende il focus mentre ci si sposta con Tab, frecce e Alt+Tab, dice cosa
cambia dopo un tasto (una spunta, un valore) e fa l'eco di lettere e parole mentre si scrive.

I comandi si danno tenendo premuto il **tasto Grillo** e seguono quelli di NVDA dove esistono. Il tasto
Grillo è Ins o Bloc Maiusc; dalle impostazioni (categoria Tastiera, «Tasto Grillo») si può tenere uno solo
dei due, oppure scegliere il tasto Applicazioni o Bloc Scorr, che NVDA, JAWS e l'Assistente vocale di Windows non usano. Premuto
due volte di fila fa il suo mestiere normale.

Sono gli stessi della finestra dei comandi (Grillo + 1), divisi per argomento allo stesso modo; lì ogni
comando ha anche una breve spiegazione, e il tasto si può cambiare.

**Lettura**

- **Tab**: l'elemento che ha il focus; premuto due volte compita, tre volte in fonetico
- **T**: il titolo della finestra; premuto due volte compita, tre volte in fonetico
- **B**: tutta la finestra (se il programma non dice niente al lettore, le scritte lette dai pixel)
- **L, oppure freccia su**: la riga dove sta il cursore; premuto due volte compita, tre volte in fonetico
- **A, oppure freccia giù**: tutto il testo da qui in poi; un tasto qualsiasi lo ferma
- **Maiuscolo + S**: il testo selezionato; premuto due volte compita, tre volte in fonetico
- **K**: la parola dove sta il cursore; premuto due volte compita, tre volte in fonetico
- **Maiuscolo + K**: il carattere dove sta il cursore; premuto due volte lo dice con una parola, tre volte con il suo numero
- **X**: compita l'ultima cosa detta; premuto due volte compita in fonetico
- **Fine**: la barra di stato
- **P**: la posizione e la selezione nel programma, dove ce l'ha (un editor audio); due volte di fila, il dettaglio
- **Maiuscolo + P**: segue l'elemento corrente in questo programma: dopo ogni tasto, se è cambiato, Grillo lo dice
- **Canc**: dove sono, cioè il titolo della finestra e l'elemento, insieme
- **F12**: l'ora e la data

**Spostarsi tra gli elementi** (senza spostare il focus)

- **Maiuscolo + freccia destra**: l'elemento successivo
- **Maiuscolo + freccia sinistra**: l'elemento precedente
- **Maiuscolo + freccia su**: il contenitore
- **Maiuscolo + freccia giù**: il primo elemento contenuto
- **Maiuscolo + O**: rilegge l'elemento dove si è arrivati; premuto due volte compita, tre volte in fonetico
- **Invio**: attiva l'elemento dove si è arrivati, come un clic
- **Spazio**: nelle pagine web, passa dalla navigazione alla scrittura nei campi e viceversa

**Cercare**

- **Control + F**: cerca un elemento per nome: si scrive una parte del nome e si preme Invio
- **F3**: il risultato successivo
- **Maiuscolo + F3**: il risultato precedente

**Rotore** (vedi [Rotore](#rotore))

- **Alt + freccia destra**: gira il rotore al modo dopo
- **Alt + freccia sinistra**: gira il rotore al modo prima
- **Alt + freccia su**: nel modo scelto, va al precedente (o alza il valore)
- **Alt + freccia giù**: nel modo scelto, va al successivo (o abbassa il valore)
- **Maiuscolo + T**: il rotore sul touchpad, entra ed esce

**Schermo letto dai pixel ed etichette**

- **Maiuscolo + B**: le scritte della finestra lette dai pixel (OCR di Windows; sul Mac quello di Apple)
- **Maiuscolo + R**: la [revisione dello schermo](#tasti-senza-il-tasto-grillo): scritte e icone dai pixel, da
  scorrere e cliccare
- **Maiuscolo + G**: l'[esplorazione dei grafici](#tasti-senza-il-tasto-grillo): nella scheda Prestazioni di
  Gestione attività, e sul Mac in Monitoraggio Attività, il grafico punto per punto, con i valori che Grillo misura
  da sé
- **E**: dà un nome all'elemento dove si è arrivati, per esempio un'icona senza nome
- **Maiuscolo + E**: come E, ma il nome lo propone il modello guardando l'elemento

**Voce ed eco** (velocità, volume ed eco restano salvati anche alla prossima volta)

- **S**: voce accesa o spenta
- **Control + freccia su**: voce più veloce
- **Control + freccia giù**: voce più lenta
- **Control + freccia destra**: volume più alto
- **Control + freccia sinistra**: volume più basso
- **2**: eco dei caratteri, accesa o spenta
- **3**: eco delle parole, accesa o spenta

**Assistente e modello** (vedi [assistente.md](assistente.md))

- **V, tenuto premuto**: parla all'assistente finché lo tieni
- **G**: una domanda o una richiesta scritta all'assistente, che guarda la schermata
- **H**: ridice l'ultima risposta dell'assistente
- **Esc**: ferma il lavoro dell'assistente
- **D**: descrive la schermata, con il modello
- **Maiuscolo + D**: descrive l'immagine o l'elemento dove si è arrivati, con il modello
- **R**: riassume la pagina o il documento, con il modello

**Grillo**

- **1**: la finestra dei comandi (con il solo lettore, senza interfaccia, li dice a voce)
- **N**: il menu di Grillo: impostazioni, comandi, dizionario, cronologia, overlay, voce in pausa,
  segnalazione o registrazione di un problema, diagnostica, procedura guidata, aggiornamento, ritorno alla versione
  precedente, uscita
- **Maiuscolo + N**: segnala un problema: salva sul Desktop un file da inviare e lo mette negli appunti; premuto due volte
  di seguito, registra finché non lo premi di nuovo (vedi «App che il lettore non legge», in fondo)
- **U**: controlla se c'è una versione nuova di Grillo e la installa (vedi [aggiornamenti.md](aggiornamenti.md))
- **Q**: chiude Grillo; va premuto due volte entro tre secondi, per non chiuderlo per sbaglio (con il
  solo lettore basta una volta)

### Tasti senza il tasto Grillo

Questi tasti non si cambiano. La finestra dei comandi li mostra in fondo, negli stessi gruppi.

**Pagine web, senza tasto Grillo** (in Edge e Chrome, sul Mac in Safari, Chrome, Edge e Firefox, in modalità di
navigazione; con Maiuscolo le lettere vanno all'indietro)

- **H**: il titolo successivo
- **1 … 6**: il titolo di quel livello
- **K**: il collegamento successivo
- **F**: il campo successivo
- **E**: il campo di testo successivo
- **B**: il pulsante successivo
- **X**: la casella di controllo successiva
- **C**: la casella combinata successiva
- **R**: il pulsante di opzione successivo
- **T**: la tabella successiva
- **D**: il punto di riferimento successivo
- **G**: l'immagine successiva
- **L**: l'elenco successivo
- **Freccia su e giù**: un elemento alla volta
- **Freccia sinistra e destra**: la lettera prima e quella dopo, nel testo dell'elemento
- **Control più freccia sinistra e destra**: la parola prima e quella dopo (sul Mac **Opzione più freccia sinistra e
  destra**)
- **Invio, Spazio**: attiva l'elemento
- **Control più Alt più frecce**: nelle tabelle, una cella alla volta
- **Esc**: dalla modalità di scrittura torna alla navigazione

Sul Mac il tasto Alt è Opzione: nelle tabelle si preme Control + Opzione + frecce. La parola è Opzione + frecce perché
sul Mac Control + frecce cambia scrivania. Maiuscolo con le frecce resta al browser, per selezionare il testo. Nelle
pagine di un'app (Mail, Teams, Slack), in modalità scrittura, Esc va all'app: Grillo + Spazio torna alla navigazione.

**Revisione dello schermo, senza tasto Grillo** (dopo Grillo + Maiuscolo + R, finché non si esce)

- **Freccia giù, freccia su**: l'elemento dopo e quello prima (anche Tab e Maiuscolo + Tab)
- **Inizio, Fine**: il primo e l'ultimo elemento
- **Pagina giù, Pagina su**: la riga dopo e quella prima
- **Una lettera**: la prossima scritta che comincia così
- **Spazio**: porta solo il mouse sopra l'elemento, per i suggerimenti che compaiono
- **Invio**: clicca l'elemento
- **Maiuscolo più Invio**: doppio clic
- **Tasto Applicazioni**: clic destro (sul Mac Control + Invio, o Fn + Maiuscolo + F10 su una tastiera Apple)
- **Esc**: esce dalla revisione

**Esplorazione dei grafici, senza tasto Grillo** (dopo Grillo + Maiuscolo + G, finché non si esce)

- **Freccia sinistra, freccia destra**: il punto prima e quello dopo
- **Pagina su, Pagina giù**: 10 punti indietro o avanti
- **Inizio, Fine**: il punto più vecchio e adesso
- **Freccia su, freccia giù**: la serie prima e quella dopo, in un grafico che ne ha più di una
- **Tab, Maiuscolo più Tab**: il grafico dopo e quello prima
- **S**: minimo, massimo, media e andamento
- **M, Maiuscolo più M**: il punto più alto e quello più basso
- **C**: copia i dati del grafico, da incollare in un foglio di calcolo
- **Meno, più**: gli ultimi 10 minuti e gli ultimi 60 secondi
- **R**: rilegge il grafico, con i valori più nuovi
- **Esc**: esce dall'esplorazione

**Rotore sul touchpad, gesti** (dopo Grillo + Maiuscolo + T; dettagli in [Il rotore sul
touchpad](#il-rotore-sul-touchpad))

- **Due dita che ruotano**: girano il rotore, un modo ogni 30 gradi circa: in senso orario in avanti
- **Un dito in su o in giù**: come Grillo + Alt + freccia su o giù
- **Un dito a destra o a sinistra**: l'elemento dopo o prima
- **Doppio tocco**: attiva l'elemento
- **Tocco con due dita**: fa tacere la voce
- **Esc**: esce dalla modalità touchpad

**Sempre, senza tasto Grillo**

- **Control**: fa tacere la voce (anche ogni altro tasto interrompe la frase in corso)
- **Tasto Grillo due volte**: fa il suo mestiere normale, per esempio Bloc Maiusc
- **Control più Alt più G**: avvia Grillo quando è spento, da qualsiasi punto (c'è dopo l'installazione)
- **S, oppure N o Esc**: in una conferma dell'assistente: conferma, oppure annulla
- **Frecce nei campi di testo**: il carattere a destra e sinistra, la riga su e giù, la parola con Control
- **Maiuscolo con le frecce, Inizio, Fine, Pagina su o Pagina giù nei campi di testo**: il pezzo appena selezionato o deselezionato, come in NVDA
- **Control più A nei campi di testo**: quello che ora è selezionato
- **Bloc Maiusc, Bloc Num, Bloc Scorr**: se ora sono attivati o disattivati

- La selezione nei campi e nei documenti: con Maiuscolo e un tasto si sente solo il pezzo che cambia («selezionato a»,
  «deselezionato a»), un pezzo di più di 200 caratteri con la sua lunghezza. Il testo selezionato con il mouse si sente
  quando si lascia il pulsante; un clic che toglie la selezione non dice niente. Sulla barra braille la selezione è
  sui punti 7 e 8.
- La voce (`grillo/speech.py`) è sintetizzata in memoria e suonata a bassa latenza. Il motore si
  sceglie con `reader.engine` nelle impostazioni o con `READER_ENGINE` nel `.env` (i nomi `LETTORE_*` della
  0.1.x valgono ancora):
  - `piper` (predefinito sul Mac): voce neurale in locale, quella di `PIPER_VOICE` o un'altra indicata
    con `READER_PIPER_VOICE`. Primo suono dopo 40-160 ms sulle frasi del lettore, fino a 450 ms su una
    frase lunga senza virgole. Si carica in 5-7 s all'avvio. Se il modello non è in
    `modelli/piper` il lettore usa Windows OneCore.
  - `onecore` (predefinito su Windows): le voci moderne di Windows, le più pronte (circa 50 ms). `READER_VOICE` (un pezzo
    del nome, es. `Elsa`) sceglie quale.
  - `sapi5`: le voci SAPI5 di Microsoft (le «Desktop»); `sapi5_other` (prima `sapi5_altre`, che vale ancora): le SAPI5 personalizzate,
    installate da altri programmi (Eloquence, Vocalizer...). La voce si sceglie nelle impostazioni.
    Un motore senza voci ripiega su OneCore. Il vecchio `windows` vale `onecore`.
  `READER_RATE` (da -10 a 10) e `READER_VOLUME` valgono per tutti i motori. Su Windows la voce si sceglie alla
  prima installazione, tra quelle trovate in Windows, o nella prima pagina della procedura guidata. Chi aveva già
  Grillo con Piper tiene Piper ([installatore.md](installatore.md#voci-e-modelli-a-richiesta)).
  - Un testo lungo viene sintetizzato a pezzi (con Piper al massimo 12 parole, con le altre voci 40, tagliando alla
    punteggiatura quando c'è): così un tasto non aspetta mai la fine di una frase lunga. La lettura continua tiene
    pronti al massimo 12 secondi di audio.
  - Se l'uscita audio sparisce (cuffie spente), dopo circa due secondi la voce riprende dall'uscita che c'è in quel
    momento: quella scelta, se c'è, altrimenti quella predefinita. Non torna da sola su un'uscita che ricompare più
    tardi mentre un'altra sta suonando.
- **Un programma che non risponde**: dopo circa tre secondi senza risposta Grillo dice «... non risponde», una volta
  sola. Quando è Windows stesso a dichiarare il programma bloccato (dopo circa cinque secondi), Grillo non lo aspetta
  più a ogni tasto e dice dove sei appena il programma torna. Negli altri casi, e sul Mac, ogni tasto può aspettare
  fino a tre secondi, e senti dove sei al tasto successivo.
- Nei campi e nei documenti le frecce leggono quello che c'è al cursore: il carattere con destra
  e sinistra, la parola con Ctrl, la riga con su e giù.
- Dice da solo quello che le applicazioni annunciano: le notifiche di Windows, gli avvisi che
  le app mandano ai lettori di schermo (il risultato della Calcolatrice) e le aree di una finestra
  o di una pagina che si aggiornano. Dalle app solo se sono in primo piano, e in coda alla frase
  in corso.
- **Operazioni lunghe**: in una copia o in un'installazione Grillo dice da solo a che punto è la barra, ogni
  10% e al massimo ogni cinque secondi, poi com'è finita e dove si trova ora il focus («Completato. Fine, pulsante»).
  - Una barra senza percentuale: «Operazione in corso», ripetuto ogni 30 secondi. Una che resta ferma per 30 secondi:
    «Fermo al 40 per cento», una volta.
  - Alla fine senti l'esito che la finestra mostra, se ce n'è uno nuovo, altrimenti «Completato». Se un testo
    nuovo c'era già prima della fine, un errore o il nome di un file, senti «Operazione terminata» e il testo. Una barra che
    sparisce prima della fine non viene data per completata: «Barra di avanzamento scomparsa al 69 per cento», oppure
    «Finestra dell'operazione chiusa». Le copie di Windows e molti installatori chiudono la finestra poco prima del
    100%, e finiscono così.
  - Se passi a un'altra finestra le percentuali si fermano, e la fine viene detta con il nome della finestra.
  - Se alla fine nessun elemento ha il focus: «Nessun elemento attivo, premi Tab». Viene detto anche un pulsante che
    cambia nome o si disattiva senza un tasto (Avanti che diventa Fine).
  - Le percentuali non interrompono mai: aspettano che la voce sia libera, e si sente solo la più recente. Compaiono
    anche sulla barra braille.
  - Impostazione «Avanzamento delle operazioni» (`reader.progress`, categoria Generale): `voice`, quella di partenza,
    `end` per la sola fine, `off`.
  - Limiti: non sulle richieste di Windows; non le barre dentro le pagine web e le app fatte con Chrome,
    Edge o Firefox; non quelle che un programma disegna da sé senza dirlo a Windows. Le operazioni sotto i tre secondi
    non vengono annunciate. Un lettore musicale che mostra la posizione del brano con una barra di avanzamento viene
    preso per un'operazione. TeraCopy ha i suoi annunci.
- `tools/bench_reader_app.py` fa la stessa prova su applicazioni vere: Blocco note, Esplora
  file, Calcolatrice, una pagina in Edge e una notifica di Windows.
- Il lettore si fa svegliare dagli eventi classici di Windows, che arrivano pochi millisecondi
  dopo il tasto, e descrive l'elemento con UI Automation (`grillo/events.py`).
- `tools/bench_reader.py` apre una finestra di prova, ci manda tasti veri e misura cosa viene
  detto e dopo quanto. Per una ventina di secondi tiene tastiera e primo piano: non va lanciato
  mentre si lavora (si interrompe da solo se la finestra perde il primo piano). Alla fine divide
  il ritardo in fasi (evento di Windows, coda del lettore, UI Automation, coda della voce, sintesi,
  consegna alla scheda audio, uscita) con mediana, p95, p99 e massimo per ognuna: così si vede
  dove va il tempo. Con una ventina di passi p99 e massimo quasi coincidono: per le code servono
  più giri.
- **Pagine web** (Edge e Chrome, [grillo/web.py](../../grillo/web.py)): in navigazione i tasti a una
  lettera come in NVDA, cioè H titoli, K collegamenti, F campi, B pulsanti, D punti di
  riferimento, con Maiuscolo all'indietro (l'elenco completo è in [Tasti senza il tasto
  Grillo](#tasti-senza-il-tasto-grillo)). Su e giù si muovono un elemento alla volta.
  - Destra e sinistra leggono il testo dell'elemento una lettera alla volta, Control + destra e sinistra una parola
    alla volta (Opzione sul Mac): alla fine del testo si passa all'elemento dopo che ha testo, un'immagine senza nome
    si salta. Su, giù e le lettere ripartono dall'inizio dell'elemento dove arrivano. Maiuscolo con le frecce resta
    al browser, per selezionare.
  - Grillo + K, Grillo + Maiuscolo + K e Grillo + L leggono la parola, il carattere e tutto il testo lì, con le stesse
    ripetizioni che in un campo (due volte compita).
  - La pagina si legge in due tempi. Prima l'inizio, così i tasti funzionano subito: sulla
    pagina di prova da 2002 elementi dopo 137 ms in Edge e 246 ms in Chrome, contro 592 e 934
    con una lettura sola.
  - Poi tutto il resto, in sottofondo.
  - Un tasto che cerca oltre la parte già letta dice «Leggo il resto della pagina» e risponde
    appena c'è.
  - Misure senza tasti: `tools\measure_page.py`.
  - Le parti della pagina che cambiano da sole (live region) si leggono quando cambiano, come sul Mac (sotto):
    solo quello che è nuovo, e quelle urgenti interrompono la voce. Di un testo troppo lungo per
    essere detto intero (circa 600 caratteri) si sentono l'inizio, quanti elementi sono stati saltati («3 elementi
    saltati») e l'ultimo; un paragrafo lungo che non ci sta è detto in parte, poi «Testo interrotto». La prima volta che
    cambia un registro (`role="log"`) si sente solo l'ultima voce: niente dice che cosa c'era già.
  - Con «Cambia voce secondo la lingua della pagina» nelle impostazioni (spenta di partenza), un testo che la pagina
    marca in un'altra lingua (l'attributo `lang`) è letto da una voce di quella lingua, con le frecce, i tasti rapidi
    e «leggi da qui»; il ruolo resta nella lingua di Grillo. Le date e le ore di quel testo restano
    come sono scritte. Con Piper prende una voce Piper di quella lingua (Grillo propone di scaricare quella
    italiana o inglese), altrimenti una voce di sistema di quella lingua. Se non c'è, la voce non cambia. Non ancora con Tab, nelle celle delle tabelle, nei campi e nei documenti.
- **Pagine web sul Mac** (Safari, Chrome e Firefox; Edge non è stato provato,
  [grillo/mac/web.py](../../grillo/mac/web.py)): gli stessi tasti e gli stessi due tempi. Nelle tabelle si
  preme Ctrl + Opzione + frecce al posto di Ctrl + Alt.
  - I primi tasti funzionano dopo circa 0,1 secondi su una pagina di GitHub, mezzo secondo su una pagina di
    Wikipedia da 27.000 elementi.
  - Le parti della pagina che cambiano da sole (live region) si leggono quando cambiano. Si sente solo
    quello che è nuovo, in cima, in mezzo o in fondo, nell'ordine della pagina; se è troppo lungo, anche quanti
    elementi sono stati saltati. Quelle urgenti interrompono la voce.
    - Un messaggio è nuovo se è nuovo il suo elemento: due «ok» di seguito si sentono tutti e due. Se la pagina
      ridisegna tutto, si confrontano i testi.
    - Un testo che cambia si sente, a meno che la pagina non chieda solo le aggiunte (`aria-relevant="additions"`).
      Una parte molto breve si sente intera: «2 a 3», non «3»; in una più lunga un numero si sente con il testo che
      lo precede. Di un testo lungo che cresce, come la risposta di un'IA, si sente solo quello che si è aggiunto,
      anche se finisce con un cursore («testo|»).
    - Se i testi scorrono nelle stesse righe (due righe di sottotitoli, le ultime chiamate), si sente solo quello che
      entra.
    - Quello che sparisce non si dice mai, nemmeno con `aria-relevant="removals"` o `"all"`.
    - Una parte con `aria-atomic="true"` si sente sempre intera.
    - Limiti. Un messaggio ridisegnato con lo stesso testo si sente di nuovo: niente lo distingue da uno nuovo. Se nello
      stesso cambiamento un messaggio va via e ne arriva uno con lo stesso testo, quello nuovo può tacere. Su
      Windows una chat ridisegnata con un messaggio in meno è riletta, come un modulo che ritrova gli stessi errori.
      Con le sole aggiunte, un testo messo al posto di un altro in un paragrafo tutto suo tace, anche se è un messaggio
      nuovo: è quello che chiede la pagina. In una parte di oltre 600 caratteri un avviso messo al posto di uno identico
      tace. La prima volta che una parte cambia si sente tutta, anche se è stato solo tolto qualcosa.
  - F ed E arrivano su un campo password senza metterci il fuoco: lo fa Invio. Lì macOS tiene i tasti per sé, e i
    comandi di Grillo non funzionano finché non si esce dal campo con Tab. Lo si sente in ogni app.
  - Le pagine che mostrano le app (Mail, Teams, Slack, Discord, WhatsApp, Notion) si leggono come in un browser; lì,
    in modalità scrittura, Esc va all'app. I dettagli sono in [macos.md](macos.md#pagine-web-nelle-app).
  - Sul Mac non funzionano tutti i comandi di questa guida: con il solo `--reader` mancano le domande al
    modello. L'elenco completo è in [macos.md](macos.md#non-ancora-nel-lettore-del-mac).
- **Menu classici di Windows** ([grillo/menu.py](../../grillo/menu.py)): le voci dei menu a tendina e del
  tasto destro si leggono dall'evento classico di Windows, perché con il menu aperto UI Automation
  continua a indicare la voce della barra. Si sente il nome, poi «spuntata», «sottomenu», la
  scorciatoia, «non disponibile» e la posizione: «Nuovo, Ctrl+N, 1 di 12».
  - Lo stesso vale per l'elenco di una casella combinata classica: con le frecce si sente ogni voce
    con la posizione («Arial Black, 2 di 146»), a elenco aperto o chiuso.
- **Elenchi classici con colonne** ([grillo/focus.py](../../grillo/focus.py)): in Gestione disco, Servizi,
  Programmi e funzionalità e negli altri elenchi classici di Windows in visualizzazione dettagli, con le
  frecce si sente tutta la riga, una colonna dopo l'altra: «(C:), Semplice, Di base, NTFS, Integro (…),
  237,81 GB, 65,93 GB, 28 %». I nomi delle colonne non si ripetono a ogni riga: li dice Grillo+B. Le colonne
  vuote si saltano. Esplora risorse resta com'era: si sente solo il nome del file.
  - Un elemento che si sposta sullo schermo mentre un menu compare non si ripete, e non si annunciano
    la barra dei menu da sola né la finestra che ospita un menu moderno: subito dopo arriva la voce.
- **Pagine ospitate dentro un'app** (WhatsApp, [grillo/focus.py](../../grillo/focus.py)): in un'app che
  mostra una pagina web dentro una finestra moderna, alla domanda «chi ha il focus?» Windows
  risponde con il pannello che ospita la pagina, senza nome. Lì Grillo usa l'elemento portato
  dall'evento di focus di UI Automation (il pulsante, la chat, il campo).
- **Quando la risposta di Windows non basta** ([grillo/focus.py](../../grillo/focus.py)): la stessa regola,
  «vale l'elemento dell'evento di focus, se ha ancora il focus», copre altri casi trovati provando
  una famiglia di programmi alla volta.
  - Menu ed elenchi aperti di **Qt 5** (VLC), menu di **Chrome**, menu delle intestazioni di colonna:
    Windows risponde con la barra dei menu, la casella o la pagina, e la voce sta solo nell'evento.
  - **LibreOffice**: Windows risponde con la finestra intera. Così si leggono i menu del tasto destro
    e le finestre di dialogo; il testo del documento e le celle no (vedi i limiti più sotto).
  - Elementi **di passaggio**: mentre una finestra si apre o si chiude il focus tocca per un attimo
    la finestra stessa, un pannello o l'elemento della finestra di sotto. Si dicono solo se il focus
    resta lì un quarto di secondo; la scrivania intera, che Windows dà quando non sa rispondere, mai.
  - Un elemento che si sposta sullo schermo (un pannello che si chiude scorrendo) non si ripete.
- **Quello che è stato scelto senza prendere il focus** arriva solo come evento classico «scelta»:
  - i suggerimenti sotto una casella di ricerca (Impostazioni di Windows): con le frecce si sente
    la voce scelta, non la riga del campo;
  - la scheda di una finestra a schede: dopo Ctrl+Tab si sente «scheda Cartelle» prima del controllo.
- **Come si dicono alcuni elementi**: gli interruttori delle finestre moderne sono «interruttore,
  attivato» o «disattivato»; le voci d'albero con la casella «spuntato» o «non spuntato»; una voce di
  menu che ne apre un altro è «sottomenu»; una casella combinata moderna dice la voce scelta.
- **Programmi Java (Swing)** ([grillo/java.py](../../grillo/java.py)): di una finestra Swing Windows vede
  solo la cornice. Il resto Grillo lo chiede a Java attraverso il suo «ponte» (Java Access Bridge),
  la libreria `windowsaccessbridge-64.dll` che sta nella cartella `bin` di ogni Java: la carica da lì
  la prima volta che arriva su una finestra Java.
  - Si leggono campi di testo (con le frecce: carattere, parola, riga), caselle, pulsanti di opzione,
    caselle combinate col loro valore, elenchi e schede con la posizione, menu e sottomenu.
  - Il ponte deve essere acceso per l'utente: Pannello di controllo, Accessibilità, «Attiva Java
    Access Bridge», oppure `jabswitch -enable` dalla cartella `bin` di Java. Se è spento, di un
    programma Java si sente solo il titolo: resta la revisione dello schermo.
  - Limiti: le voci di una tendina aperta non si sentono finché non si sceglie; negli alberi si
    sente il nodo scelto ma non sempre i figli; l'eco di Backspace non dice il carattere cancellato.
- **Aree di testo nelle pagine web**: freccia su e giù leggono la riga del cursore
  ([grillo/lines.py](../../grillo/lines.py)), anche se il browser come «riga» restituisce tutto il campo.
- **Voci Piper**: nel catalogo ci sono Paola (predefinita per l'italiano), Serena e Ugo in italiano, e Linda
  (predefinita per l'inglese). Su Windows il pacchetto non ne ha: si scelgono dalle impostazioni, «Voce Piper», dove
  quelle che mancano compaiono «(da scaricare)». Applica dice quanti megabyte sono e chiede; con Sì Grillo scarica la
  voce in sottofondo e ti avvisa quando è pronta, con No l'impostazione resta com'era. L'elenco ha anche le voci in
  `modelli\piper`: una voce messa lì a mano (file `.onnx` e `.onnx.json`) compare con il nome del file. Vedi
  [aggiornamenti.md](aggiornamenti.md), «Voci nuove».
- **Voci di Windows** ([grillo/voices.py](../../grillo/voices.py)): tre motori, ognuno con il suo elenco di
  voci installate nelle impostazioni (prima quelle della lingua di Grillo): «Windows OneCore» (le voci moderne),
  «Windows SAPI5» (le SAPI5 di Microsoft) e «SAPI5 personalizzate» (le SAPI5 a 64 bit di altri
  programmi, riconosciute dal produttore). Le SAPI5 a 32 bit non compaiono: Grillo è a 64 bit e non
  le può caricare. La voce scelta con le versioni fino alla 0.1.9 (una sola, «Voce di Windows») si
  sposta da sola nel motore giusto. Nelle impostazioni si vedono solo i campi del motore scelto.
- **Backspace** dice il carattere cancellato anche quando non lo si è appena scritto.
  - Il lettore tiene una copia della riga, presa quando arriva sul campo e dopo ogni freccia, e
    la aggiorna a ogni lettera scritta.
  - Dopo il tasto rilegge la riga.
  - Se è sparito esattamente un carattere prima del cursore, lo dice; altrimenti tace.
- **Parole inglesi per una voce italiana** ([grillo/dictionary.py](../../grillo/dictionary.py)): una voce italiana legge
  «download» o «browser» con le regole italiane, e non si capiscono.
  - Grillo ha un elenco integrato di parole inglesi comuni nei programmi, già riscritte perché la
    voce le dica bene («download» diventa «daunlod»). Sta in
    `grillo/risorse/pronuncia_inglese.json` e arriva con gli aggiornamenti. Le parole sono state
    scelte anche tra i prestiti dall'inglese elencati da Wikizionario.
  - Si usa solo quando Grillo parla italiano: una voce inglese queste parole le dice già bene.
  - Il dizionario di pronuncia dell'utente vince sempre: per togliere una riscrittura basta
    aggiungere lì la parola con «detto» uguale a «scritto».
  - Le parole che esistono anche in italiano (come, sale, fine) non sono nell'elenco.
  - Vale per la navigazione: nomi dei controlli, menu, titoli, avvisi, pagine web. Il testo di
    un campo o di un documento si legge com'è scritto: le frecce, l'eco delle parole mentre
    scrivi, la riga, la selezione e «leggi da qui» usano solo il dizionario dell'utente.
  - Si spegne dalle impostazioni, «Parole inglesi comuni dette bene» (`reader.english_words`).
    Vale anche per la voce dell'assistente.
- **Nomi di file** ([grillo/file_names.py](../../grillo/file_names.py)): Piper, a differenza delle voci
  di Windows, non normalizza il testo, e «IMG_20240312_154502.jpg» gli arriva come una parola sola.
  - Si riscrive solo quello che sembra un nome di file: una parola con un'estensione nota o con un
    trattino basso, più le date scritte 2024-03-12.
  - Il nome si spezza su trattini, punti, CamelCase e tra lettere e cifre; le date diventano
    «12 marzo 2024», «v2» diventa «versione 2», i numeri lunghi o con zeri davanti si dicono cifra
    per cifra, le sigle (IMG, CV) e le parole senza vocali lettera per lettera.
  - L'estensione si dice dopo «punto» («punto pi di effe»), anche doppia (.tar.gz, .xml.p7m). Le
    estensioni stanno nel modulo e non nel dizionario perché molte sono anche parole (app, log, c).
  - Le parole per date, «punto» e «versione» seguono la lingua di Grillo
    ([grillo/languages](../../grillo/languages/__init__.py)).
  - Vale per tutte le voci, prima del dizionario, ma come le parole inglesi non per il testo di un
    campo o di un documento.
- **Numeri di versione** ([grillo/versions.py](../../grillo/versions.py)): «0.2.19» si dice «zero punto 2 punto 19»,
  perché alcune voci di Windows prendono «0.2» per una data. A video e in braille resta com'è scritto.
  - Tre o più numeri uniti da punti sono una versione; un indirizzo di rete (192.168.1.1) ha la stessa forma e si dice
    allo stesso modo. Due numeri lo sono solo dopo «versione» o una «v»: altrove 0.2 è un numero decimale.
  - Le date, le ore dopo «alle» e i numeri con le migliaia (1.234.567) non si toccano.
  - Vale per tutte le voci e anche per il testo di un documento. Un testo letto da una voce di un'altra lingua ha le
    parole di quella lingua, se è l'italiano o l'inglese.
- **Etichette imparate** ([grillo/labels.py](../../grillo/labels.py)): per i controlli che non
  hanno un nome, come le icone.
  - Grillo+E dà un nome all'elemento: lo scrivi e premi Invio.
  - Grillo+Maiuscolo+E chiede il nome al modello sul ritaglio dell'elemento: Invio lo salva.
  - Da lì il lettore usa quel nome. Le etichette stanno in `labels.json` accanto alle
    impostazioni (`etichette.json` nella 0.1.x: si copia al primo avvio).
  - Un elemento si riconosce da programma, tipo e AutomationId; se l'AutomationId manca, da
    classe e posizione nella finestra.
- **Grillo+Maiuscolo+D** descrive l'immagine o l'elemento dove sei arrivato, mandando alla vista
  il suo ritaglio.
- **Revisione dello schermo, Grillo+Maiuscolo+R** ([grillo/review.py](../../grillo/review.py)):
  per le finestre che UI Automation non vede dentro, come un'app in sessione remota (per esempio un gestionale), un
  programma Java senza il suo ponte acceso o uno disegnato a mano. Lì il lettore trova solo pixel: Grillo+B ne legge le
  scritte di fila, ma non ci si può fermare su una e cliccarla.
  - Le scritte (OCR di Windows, sul Mac quello di Apple) e gli elementi senza testo (icone, caselle, campi vuoti) diventano
    un elenco nell'ordine di lettura. Tutto sul PC e senza modello: 0,2-1 s a schermata.
  - Il ruolo si dice solo quando lo riconosce una regola fissa ([grillo/roles.py](../../grillo/roles.py)):
    pulsante, campo, casella o opzione con lo stato (selezionata), tendina. Un'icona si nomina
    dalla scritta accanto («icona, prima di Stampa»).
  - Tasti, finché si è in revisione: frecce giù e su (o Tab e Maiuscolo+Tab) l'elemento dopo e
    prima; Inizio e Fine il primo e l'ultimo; Pag giù e Pag su la riga dopo e prima; una lettera
    la prossima scritta che comincia così; Spazio porta solo il mouse sopra (per i suggerimenti);
    Invio clicca, Maiuscolo+Invio fa doppio clic, il tasto menu (sul Mac Control+Invio, o Fn+Maiuscolo+F10)
    clic destro; Esc esce.
  - Dopo un clic si esce dalla revisione, perché la schermata cambia o si scrive nell'app: per
    rivederla si ripremono Grillo+Maiuscolo+R. Si esce anche se cambia la finestra in primo piano.
  - Si legge solo l'interno della finestra, non la barra del titolo. Prova dal vivo:
    `tools\check_review.py` (16 passi, tiene tastiera e mouse per una ventina di secondi).
- **Esplorazione dei grafici, Grillo+Maiuscolo+G** ([grillo/chart_mode.py](../../grillo/chart_mode.py)): per i
  grafici della scheda Prestazioni di Gestione attività (CPU, memoria, dischi, rete, GPU). Gestione attività li
  disegna ma non dice i loro valori a un lettore di schermo. Provato sulla Gestione attività di Windows 10; quella
  di Windows 11 è diversa e non è ancora stata provata.
  - Grillo misura da sé le stesse grandezze, una volta al secondo, mentre Gestione attività è aperta
    ([grillo/system_meter.py](../../grillo/system_meter.py)); smette un minuto dopo che Gestione attività si
    chiude. L'impostazione «Misura sempre i grafici di sistema» (Generale) lo fa misurare sempre, così la
    cronologia c'è già prima di aprire Gestione attività.
  - All'ingresso Grillo dice il grafico (titolo, periodo, adesso, il più alto e il più basso, andamento) e
    l'ultimo valore; dall'elenco dei grafici a sinistra parte da quello dove sei. I tasti sono nell'elenco
    [più sopra](#tasti-senza-il-tasto-grillo).
  - Appena aperto Gestione attività può non esserci ancora nessun valore: Grillo dice «Nessun dato ancora,
    riprova tra un secondo». Un grafico della pagina che Grillo non misura
    si raggiunge comunque con Tab, e dice «Grillo non misura questo grafico». Si esce con Esc, o se cambia la
    finestra in primo piano.
  - Sul Mac vale per Monitoraggio Attività ([grillo/mac/meter.py](../../grillo/mac/meter.py)), con gli stessi tasti:
    il grafico è quello della scheda aperta. CPU: totale, utente e sistema. Memoria: la pressione (la parte di memoria
    che macOS non considera libera) e la memoria utilizzata. Disco e Rete: i dati al secondo e, con Tab, le operazioni
    o i pacchetti al secondo. L'impatto energetico non si può misurare, e Grillo lo dice. Nella finestra
    Cronologia GPU (Comando+4) c'è ogni scheda grafica. Provato con macOS 15.
- **Finestra dei comandi, Grillo+1** (o «Comandi da tastiera» nel menu di Grillo): un albero con i
  comandi divisi per argomento (lettura, spostarsi tra gli elementi, cercare, rotore, schermo dai pixel,
  voce, assistente, Grillo) e, in fondo, i [tasti senza il tasto Grillo](#tasti-senza-il-tasto-grillo):
  pagine web, revisione dello schermo, gesti del touchpad e quelli che valgono sempre. Ogni voce dice
  cosa fa, il tasto e una breve spiegazione; la stessa spiegazione è scritta sotto l'albero.
- **Tasti personalizzabili**: nella finestra dei comandi scegli un comando, «Cambia il tasto» e
  premi il nuovo tasto. I tasti senza il tasto Grillo non si cambiano.
  - Se il tasto è già usato da un altro comando, la finestra lo dice e chiede prima di toglierlo.
  - Le scelte stanno in `keys.json` (`tasti.json` nella 0.1.x: si copia al primo avvio, e gli id italiani dei
    comandi valgono ancora), e il lettore le usa subito.
- Limiti noti: legge le app avviate come amministratore solo con l'installazione per tutti gli utenti, su un account
  amministratore ([sotto](#app-avviate-come-amministratore)); mai la schermata di blocco né quella di accesso. Legge la richiesta
  di permesso di Windows (Controllo account utente) solo con l'installazione per tutti gli utenti
  ([sotto](#richieste-del-controllo-account-utente)).
  - **LibreOffice**: il testo di Writer e di Calc si legge con IAccessible2 (vedi [LibreOffice](#libreoffice)),
    e serve LibreOffice installato normalmente. Senza la sua libreria Grillo fa quello che fa per ogni altra app.
    Si leggono menu e finestre di dialogo; la barra dei menu solo se LibreOffice ha già attivato la sua
    accessibilità. L'eco di quello che si scrive funziona.
  - **Programmi GTK** (Geany, GIMP, Inkscape): su Windows non espongono niente a nessun lettore
    di schermo. Resta la revisione dello schermo (Grillo+Maiuscolo+R).
- **App che il lettore non legge**, e ogni altro problema: vai dove succede e premi Grillo+Maiuscolo+N (su Windows
  dalla versione dopo la 0.2.21, sul Mac da quella dopo la 0.2.22). Grillo salva sul Desktop un file di testo con ciò
  che sa di quel programma e lo mette negli appunti: apri la chat e premi Control+V (sul Mac Comando+V). Se il
  problema si vede solo mentre fai qualcosa, premi lo stesso tasto due volte di seguito: Grillo registra, tu rifai
  quello che non funziona, e un'altra pressione finisce (dopo cinque minuti finisce da sola). Le due voci sono anche
  nel menu di Grillo, e valgono per la finestra usata prima del menu. Nel file ci sono, in inglese semplice, le
  versioni di Grillo, di Windows e del programma, le impostazioni (le chiavi dicono solo se ci sono, un dispositivo
  audio solo se l'hai scelto, un indirizzo solo il sito, e ciò che Grillo non riconosce solo quanto è lungo), le
  ultime righe dei diari e gli elementi della finestra, con il tipo e solo la lunghezza dei testi; in una
  registrazione anche le finestre visitate, gli eventi di Windows e i nomi dei comandi di Grillo usati. Non ci sono
  ciò che è sullo schermo, ciò che Grillo ha detto, i tasti premuti, le password, il tuo nome utente, il nome del PC e
  i nomi dei tuoi file e delle tue cartelle (di un percorso resta solo l'estensione). Due eccezioni. Se hai acceso
  «Scrivi i testi nei diari», Grillo ti avvisa e il file lo scrive in testa; dei diari delle versioni fino alla
  0.2.21, che non dicevano se contengono testi, le righe restano fuori. E un errore nei diari può riportare un pezzo
  dei dati che lo hanno causato: Grillo toglie percorsi, indirizzi, chiavi ed email, ma non può riconoscere ogni
  testo. Niente parte da solo: dai un'occhiata al file prima di inviarlo. Se Grillo è avviato come amministratore e il
  Desktop è un collegamento a un'altra cartella, il file va in Documenti; di un collegamento più in alto, nel percorso
  del Desktop, Grillo non si accorge. Sul Mac il file va sulla Scrivania e dice anche il processore, quali permessi di
  macOS ci sono o mancano e se VoiceOver è acceso; una registrazione contiene le notifiche di accessibilità dell'app
  in primo piano. Restano fuori anche il nome del Mac («MacBook di Anna») e il tuo nome in quelli dei dispositivi. La
  prima volta macOS può chiedere se il programma da cui avvii Grillo può usare la Scrivania: Grillo non aspetta la
  risposta. Dopo tre secondi salva in Documenti e, se non può nemmeno lì, nella cartella `segnalazioni` di Grillo, e
  dice dove. Se chiudi Grillo mentre macOS fa la domanda, il file va nella cartella `segnalazioni`, e Grillo te lo dice
  al prossimo avvio.
  Se Scrivania e Documenti sono in iCloud Drive (Impostazioni di Sistema, il tuo nome, iCloud), macOS carica il file anche
  nel tuo iCloud, come tutto quello che c'è lì.
- **Diagnosi più lunga**: `tools\diagnosi.bat`, nella cartella di Grillo, si lancia con Grillo aperto (c'è con
  l'installatore dalla versione 0.2.12, non con un aggiornamento; prima, solo con il codice sorgente). Per ogni
  finestra su cui ci si sposta scrive che cosa riceve il lettore: processo, elemento col focus, albero degli elementi,
  che cosa troverebbe Grillo+B, e gli eventi di Windows e di UI Automation. I testi dello schermo sono mascherati
  (`--texts` li mostra); la tastiera non viene registrata. I file `tools\diagnosi-*.txt` restano sul PC (sono nel
  `.gitignore`).

## App avviate come amministratore

**Cosa cambia.** Alcune app si avviano «come amministratore» (per esempio Gestione attività, con i suoi grafici, o un
programma d'installazione). Windows le tiene separate dai programmi normali, e un lettore di schermo senza un
permesso speciale non vede niente al loro interno. Grillo ha quel permesso quando è installato **per tutti gli utenti
del PC**:

- **Installazione per tutti gli utenti** (l'installatore chiede una volta la conferma di un amministratore): Grillo
  legge le finestre delle app avviate come amministratore e ne riceve i tasti, come in ogni altra app.
- **Installazione per utente** (l'installatore non chiede niente, oppure hai rifiutato la conferma, oppure il tuo
  account non è amministratore): come prima. Grillo non le legge, e a parte il promemoria qui sotto non dice niente (se rifiuti la
  conferma, lo dice l'installatore, in una frase).
- **Installazione per tutti gli utenti in cui il permesso non ha funzionato** (il lanciatore non è firmato, il
  certificato è stato tolto, un antivirus ha tolto la firma): Grillo avvia il lettore senza il permesso, come
  nell'installazione per utente, e dice «Non posso leggere le app avviate come amministratore.» una sola volta, finché
  resta aperto. Riprova al prossimo avvio, e scrive la causa nel diario.

**Il promemoria all'avvio.** Su Windows, a ogni avvio, Grillo chiude il saluto con «Se hai problemi a leggere un
programma, prova a riavviare Grillo come amministratore.»; un tasto qualsiasi lo ferma, come il resto. Non lo dice se è
già avviato come amministratore, se riparte solo il lettore, né nella copia sul desktop protetto. Per farlo: chiudi
Grillo (Grillo+Q due volte), cerca «Grillo» nel menu Start, premi il tasto Applicazioni (o Maiusc+F10) sulla voce e
scegli «Esegui come amministratore»; Windows chiede il permesso.

**Cosa Grillo non legge mai, in nessuna delle due.** La schermata di blocco e quella di accesso. Sono una parte
protetta di Windows, che raggiunge solo un lettore registrato in Windows. È un progetto successivo. La richiesta di
permesso di Windows si legge solo con l'installazione per tutti gli utenti, come dice la sezione che segue; in
un'installazione per utente Grillo, prima che la richiesta si apra, dice che sta per comparire una finestra di Windows.

**La firma locale.** Windows dà quel permesso solo a un programma **firmato** da qualcuno di cui il PC si fida. Grillo
non compra un certificato (nessun costo per te): lo crea l'installatore, sul tuo PC.
- Durante l'installazione per tutti gli utenti crea un certificato che si chiama «Grillo (firma locale di questo PC)» e
  lo mette tra le **radici attendibili del computer**. Vale solo per firmare programmi.
- Lo usa solo per firmare `grillo_lettore.exe`, il piccolo lanciatore del lettore, e **distrugge la chiave privata
  subito dopo la firma**: nessuno, nemmeno Grillo, potrà firmare altro con quel certificato. Ogni installazione
  completa ne crea uno nuovo e toglie il precedente.
- Perché una radice e non qualcosa di più semplice: Windows controlla che chi firma sia attendibile, e con un
  certificato fatto in casa vuol dire metterlo tra le radici. Nient'altro, in Windows o nelle tue app, lo usa.
- **Si toglie da solo** quando disinstalli Grillo.
- Per controllarlo o toglierlo a mano: premi Windows+R, scrivi `certlm.msc` e Invio; apri «Autorità di certificazione
  radice attendibili», poi «Certificati», e cerca «Grillo (firma locale di questo PC)». Per toglierlo selezionalo e premi
  Canc. Grillo continua a funzionare, ma non legge le app avviate come amministratore, e lo dice. L'impronta è scritta
  anche nel registro, in `HKLM\Software\Grillo` (valore `CertificatoLocale`).

**Gli aggiornamenti nell'installazione per tutti gli utenti.** Grillo sta in `Program Files`, dove un programma normale
non può scrivere. Quindi l'aggiornamento (Grillo+U, come sempre) passa da un'**attività di sistema**, `\Grillo\Aggiorna`,
creata dall'installatore. Windows non chiede nessuna conferma, che Grillo non potrebbe leggere. Grillo scarica e
verifica come sempre, mette i file nella sua cartella nel tuo profilo (`%LOCALAPPDATA%\Grillo\arrivo`) e avvia l'attività;
l'attività controlla tutto di nuovo (firma, somma di controllo, versione, nessun programma dentro) prima di scambiare le
cartelle. La stessa attività installa le voci Piper del catalogo. Vedi
[aggiornamenti.md](aggiornamenti.md#linstallazione-per-tutti-gli-utenti).

**Tornare alla versione precedente.** Nell'installazione per tutti gli utenti torna indietro **solo un amministratore**,
dal menu di Grillo («Torna alla versione precedente») o dal collegamento del menu Start «Grillo - versione
precedente». Compare la finestra di conferma di Windows: Grillo lo dice prima, ma non può leggerla. Se la annulli,
Grillo dice che serve un amministratore. **Grillo non torna indietro da solo**: se un aggiornamento non parte, lo
dice, con il collegamento da usare.

**Comandi dal canale e comandi vocali.** Altri programmi e l'assistente (anche i comandi che gli dici a voce) mandano
comandi al lettore attraverso il suo canale. Con in primo piano un'app che è, o potrebbe essere, avviata come amministratore, in quelle finestre gli altri
programmi e l'assistente non possono premere pulsanti o muovere il rotore al posto tuo (i comandi che **agiscono**:
attivare l'elemento, rotore su e giù); lo fai tu dalla tastiera. Grillo dice «Nelle app da
amministratore questo comando si dà dalla tastiera.». Quelli che solo leggono o parlano funzionano come sempre.
Altrimenti un programma normale potrebbe cliccare in una finestra che Windows gli nasconde. Il testo di quelle finestre
può arrivare all'assistente, se glielo chiedi (vedi [assistente.md](assistente.md)).

**Java e LibreOffice.** Nelle app avviate come amministratore il lettore carica le loro librerie di accessibilità (la
Java Access Bridge, quella di LibreOffice) solo da cartelle protette (`Program Files`, `Windows`). Una copia in una
cartella dove un programma normale può scrivere si ignora, e Grillo lo scrive nel diario.

**Installazione silenziosa da parte di un'IT.** `Grillo-Setup-X.Y.Z.exe /VERYSILENT /ALLUSERS` da un processo
elevato installa per tutti gli utenti e non tocca il profilo di nessuno: niente collegamenti sul desktop o
all'accesso, nessuna installazione per utente tolta, Grillo non si avvia. Ogni utente trova Grillo nel menu Start
comune. Senza `/ALLUSERS` un'installazione silenziosa è per utente. Il resto in [installatore.md](installatore.md).

**Disinstallare l'installazione per tutti gli utenti.** Toglie i file, l'attività di sistema, il certificato,
`%PROGRAMDATA%\Grillo` e `HKLM\Software\Grillo`. **I dati personali di ogni utente restano** (impostazioni, memoria,
chiavi, voci scaricate nel profilo): ognuno li toglie dal suo account (`python -m grillo.installa_passi --clean-data`).

### Rischi che restano (parte tecnica)

Il lanciatore gira con il permesso `uiAccess` al livello delle finestre degli amministratori, quindi ogni via per
mettere codice o comandi nel nucleo da un programma normale è stata chiusa (Python isolato, ambiente chiuso, solo codice
di `Program Files`, nessun input dal canale sulle finestre elevate, nessuna libreria da cartelle scrivibili). Restano,
noti:

- `TEMP` e le cartelle dell'utente vengono da chi avvia il lanciatore: un programma normale può sceglierle. Il nucleo
  da lì legge solo dati, e niente di quello che l'utente scrive può indicare un programma, una libreria, un modulo o un
  modello da caricare.
  Le cache di codice generato che comtypes e pywin32 tengono lì (`%APPDATA%\Python\…\comtypes_cache`,
  `%TEMP%\gen_py`) non si leggono mai: con uiAccess comtypes genera in memoria, e pywin32 usa solo la
  `win32com\gen_py` dell'installazione, che il pacchetto porta con un indice vuoto.
- Le variabili in `HKCU\Environment` raggiungono anche gli script che girano elevati (i «bypass» generici del Controllo
  account utente, che non c'entrano con Grillo): qui non peggiora niente.
- Un utente può tenere occupata l'attività di sistema e ritardare gli aggiornamenti degli altri, per al massimo **15
  minuti** (il tempo massimo dell'attività).
- L'intervallo tra il controllo che il primo piano sia elevato e il momento in cui si genera un input è un piccolo
  margine che si accetta.
- Qualsiasi programma normale dell'utente può avviare da sé `grillo_lettore.exe`, con un file d'avvio e una chiave del
  canale sue, e avere così un nucleo con uiAccess che risponde a lui. Non può farlo agire (i comandi che agiscono si
  rifiutano davanti alle finestre elevate, e non entra codice né libreria sua), ma può **leggere**: con i comandi che
  leggono, e con la domanda sul contesto dello schermo (`contesto?`, quella che usa l'assistente), ha il testo delle
  finestre delle app avviate come amministratore in quella sessione. Si accetta, per scelta del progetto: vale per
  qualsiasi lettore di schermo con uiAccess, e all'assistente serve. Chi non lo vuole tiene l'installazione per
  utente.
- L'installazione e la disinstallazione per tutti gli utenti **rifanno** `%PROGRAMDATA%\Grillo`, la cartella che
  contiene anche i criteri dell'IT (`policies.json`, `criteri.json`): la vecchia cartella si rinomina e, se ci hanno
  scritto solo amministratori, si cancella. Prima i file dei criteri si copiano per contenuto nella nuova cartella (alla
  disinstallazione resta lei, con solo quelli), se sono file normali con un solo nome, di proprietà di SYSTEM o degli
  amministratori, e nessun altro può modificarli o sostituirli; altrimenti il diario dell'installazione dice che non
  sono stati conservati, e vanno rimessi a mano.
- **Non ancora verificati:** Windows 11 24H2 (dove il permesso si perde se il lanciatore parte con il percorso corto
  `C:\PROGRA~1\…`; Grillo usa quello lungo), antivirus diversi da Windows Defender (che non segnala niente), un vero
  account standard. Con un account standard, e con quello di un amministratore che il Controllo account utente non
  divide, il nucleo dell'installazione per tutti gli utenti parte **senza** lanciatore, come nell'installazione per
  utente: il lanciatore lo usa solo un account il cui token è diviso dal Controllo account utente, non elevato (un
  amministratore, o un membro di un altro gruppo che il Controllo account utente filtra, come Backup Operators o Power
  Users). Per
  un account standard uiAccess sarebbe a livello medio, non basta per le app avviate con le credenziali di un
  amministratore, e cosa legga COM a quel livello non è mai stato controllato.

## Richieste del Controllo account utente

La richiesta di permesso di Windows («Vuoi consentire a questa app di apportare modifiche al dispositivo?») compare su
un desktop protetto che nessun programma normale raggiunge. NVDA e JAWS la leggono perché sono registrati in Windows
come tecnologie assistive. Con l'installazione per tutti gli utenti lo è anche Grillo, e la legge.

**Cosa si sente.** Entro pochi secondi dalla richiesta: il titolo, il nome del programma, l'editore verificato (o che è
sconosciuto) e il pulsante che ha il focus. Tab, le frecce, Invio, Esc e Alt+S o Alt+N si leggono come sempre. Funziona
anche la barra braille, con i suoi tasti di tutti i giorni. La lingua, la voce, la velocità e il volume sono quelli che
usi di solito, senza che tu faccia niente.

**Quali comandi funzionano.** Solo quelli che leggono: il focus, il titolo, la finestra, la riga, la parola, il
carattere, lo spelling, gli oggetti (successivo, precedente, genitore, primo figlio, corrente), leggi da qui, la
posizione, dove sono, l'ora, e velocità, volume e voce per quel momento (non si salvano). Ogni altro comando dice «Non
disponibile sulle richieste di Windows.»

**Cosa non c'è.** L'assistente, la revisione dello schermo e l'OCR, i comandi che agiscono (clic, attiva, il rotore), la
rete, gli aggiornamenti e le finestre di Grillo. Windows non lascia che Grillo prema tasti o faccia clic su quel desktop:
per questo sulla barra braille i tasti che premerebbero un tasto di sistema, la scrittura braille e i cursor routing
non fanno niente lì. Se la richiesta chiede nome e password (un account standard), Grillo non legge mai il campo della
password, non fa l'eco di quello che ci scrivi e non lo registra.

**Cosa serve.**
- L'installazione per tutti gli utenti, su un PC in cui Windows ha la chiave che
  [l'installatore](installatore.md#linstallazione-per-tutti-gli-utenti) scrive. Chi ha installato per tutti gli utenti
  prima di questa versione deve **rieseguire l'installatore**: l'aggiornamento del solo codice non scrive quella
  chiave. Finché non c'è, Grillo resta muto sulla richiesta, come prima. Con un'installazione per utente non cambia
  niente.
- Niente da impostare. Il lettore chiede all'attività di sistema di copiare un elenco chiuso delle sue impostazioni
  (lingua, voce, velocità, volume, tasto Grillo, eco e braille) in una cartella che solo il sistema e gli amministratori
  possono scrivere. La richiesta non usa mai la cartella del tuo profilo, e per farlo non chiede nessun permesso. Il
  volume non scende mai sotto il 40%, qualunque cosa dicano le impostazioni. Se la voce Piper che usi non è pronta
  entro due secondi, o nessuna è utilizzabile, parla con la voce di Windows (SAPI). Usa SAPI anche quando le tue
  impostazioni dicono Windows OneCore, il predefinito su Windows (OneCore sulla richiesta non è ancora stato provato), e
  quando non ha una copia leggibile delle tue impostazioni.
- **Per spegnerla**: Impostazioni, Generale, «Leggi le richieste di Windows (Controllo account utente)» (solo
  nell'installazione per tutti gli utenti: in quella per utente la casella non c'è). Spenta, Grillo non dice a Windows
  di essere aperto e sulla richiesta non parte niente; se Windows avvia lo stesso la copia (dopo un arresto improvviso,
  per esempio), la copia legge che è spenta ed esce subito. Lo stesso succede quando Grillo fa solo l'assistente
  («Avvia il lettore di schermo» spento).

**Con NVDA o JAWS aperti.** Grillo non dice a Windows di essere aperto: la richiesta la legge l'altro lettore, ed è
proprio due voci e una barra braille contesa che si vogliono evitare. Lo ricontrolla a ogni avvio di Grillo.

**La barra braille.** Finché la richiesta è aperta, Grillo dà la barra alla copia che la legge, e la riprende quando la
richiesta si chiude. Se la barra non torna, Grillo ritenta come quando la barra viene staccata e riattaccata.

**Se qualcosa non funziona, Windows resta usabile.** La copia che legge la richiesta è solo una voce: se non parte o si
ferma, la richiesta funziona come senza di lei e nessun tasto va perso. Vive al massimo 15 minuti. Il suo diario è
`%PROGRAMDATA%\Grillo\stato\protetto\reader.log`, leggibile solo dagli amministratori, e contiene avvio, tempi ed
errori, mai il testo letto né i tasti premuti.

**Limiti.**
- Una disinstallazione con i permessi da parte di un amministratore diverso da quello che usa Grillo lascia, nel
  profilo dell'utente normale, il valore `grillo` sotto
  `HKCU\Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp`. Non fa niente: la chiave che Windows
  cerca se ne va con la disinstallazione.
- Tornare alla versione precedente (il collegamento «Grillo - versione precedente», o il ritorno automatico dopo un
  aggiornamento non riuscito) rimette solo il codice di Grillo: il lanciatore (`grillo_protetto.exe`) e la
  registrazione restano. Un Grillo più vecchio non dice mai a Windows di essere aperto, e se Windows avvia lo stesso la
  copia, il codice vecchio non conosce il desktop protetto ed esce subito. Eseguire sopra questa l'installatore di una
  versione più vecchia toglie il lanciatore ma non la registrazione, che punta a un file mancante fino a
  un'installazione completa di una versione che lo ha. In tutti e due i casi sulla richiesta non parte niente, e non si
  rompe niente.
- È stata provata su un account amministratore. Un account standard che scrive la password di un amministratore usa lo
  stesso meccanismo, ma non è stato provato dal vivo.
- La schermata di blocco e quella di accesso sono il progetto successivo.

**Per chi mantiene il progetto.** Il lanciatore, i suoi codici d'uscita e l'opzione `--secure-desktop` sono in
[compat-contracts.md](../compat-contracts.md) (15.2 e 15.3). Progetto:
[reports/2026-12-14-desktop-protetto-design.md](../../reports/2026-12-14-desktop-protetto-design.md).

## Rotore

Come quello di VoiceOver: si gira tra alcuni «modi» e poi, con su e giù, si fa quel modo. Si dà
con il tasto Grillo premuto, come gli altri comandi, e con **Alt sinistro**: Alt destro, sulle
tastiere italiane, è AltGr.

- **Grillo + Alt + frecce destra e sinistra**: gira il rotore al modo dopo e prima. Dice il nome del
  modo e, per le impostazioni, il valore («Velocità, 3»). Dopo l'ultimo si torna al primo.
- **Grillo + Alt + frecce su e giù**: fa quello che dice il modo, indietro con su e avanti con giù.
  Per le impostazioni, su alza e giù abbassa.

I modi che ci sono dipendono da dove si è:

- **In una pagina web in navigazione**: titoli, collegamenti, campi, pulsanti, punti di riferimento, caratteri,
  parole. Su e giù vanno al precedente e al successivo, come H, K, F, B e D con e senza Maiuscolo; con caratteri e
  parole si muovono nel testo dell'elemento, come la freccia a sinistra e a destra e il tasto della parola.
- **In un campo di testo** (o in una pagina in modalità scrittura): caratteri, parole, righe. Su e
  giù sono la freccia a sinistra e a destra (caratteri), Ctrl più freccia (parole), freccia su e giù
  (righe), e si sente quello che si leggerebbe con quel tasto.
- **Sempre**: velocità, volume, eco dei caratteri, eco delle parole. Il valore si sente a ogni passo.
  Eco dei caratteri e delle parole si accendono e spengono con su e giù.

Il rotore ricorda il modo scelto in ogni tipo di posto. Se il modo scelto vale anche nel posto dove
si passa (velocità, volume, eco) resta quello; altrimenti si torna all'ultimo scelto lì, e in un
posto dove non si è mai stati si parte dal primo modo.

- Quello che si cambia dal rotore si **salva**, come con le impostazioni: la velocità e il volume
  restano alla prossima volta. Lo stesso vale ora per Grillo + Ctrl + frecce (velocità e volume) e
  per Grillo + 2 e 3 (eco). Se una impostazione è fissata dai criteri dell'IT, Grillo lo dice e il
  valore non cambia.
- Le frecce che il rotore manda all'applicazione arrivano **senza Alt**: Grillo toglie Alt prima di
  mandarle, altrimenti nel browser Alt + freccia sinistra vorrebbe dire «indietro». A ogni comando
  dato con Alt tenuto, Grillo manda subito (mentre Alt è ancora giù) un tasto che non fa niente,
  così quando si lascia Alt Windows **non apre il menu** dell'applicazione.
- **A schermo**: per chi vede, al centro dello schermo che contiene la finestra in primo piano compare un disco con i modi,
  quello scelto in evidenza e il suo valore. Sparisce da solo dopo un secondo e mezzo, non prende il
  primo piano, non si clicca e non compare nelle catture dello schermo
  ([grillo/ui/disc.py](../../grillo/ui/disc.py)). Per vederlo senza Grillo:
  `tools\demo_disc.py`.

Come provarlo, a mano (Grillo aperto):

- Blocco note: Grillo + Alt + freccia destra, poi lascia Alt. La barra dei menu non si attiva (il
  prossimo tasto scrive nel documento, non apre un menu).
- Blocco note con del testo, rotore su «Caratteri»: Grillo + Alt + freccia giù. Il cursore va avanti
  di un carattere, il carattere si sente, e non si apre nessun menu.
- Edge su una pagina con dei titoli, rotore su «Titoli»: Grillo + Alt + freccia giù, poi lascia Alt.
  Si va al titolo dopo e lasciare Alt non torna alla pagina di prima.

### Il rotore sul touchpad

**Grillo + Maiuscolo + T** accende la modalità touchpad, e la spegne. Dice «Rotore sul touchpad,
anche il mouse è fermo. Esc per uscire»; quando esce, «Touchpad normale». Si esce anche con **Esc**.
Con Esc e con Grillo + Maiuscolo + T il mouse si sblocca subito, anche se il lettore è occupato
con un'applicazione che non risponde.

Finché è accesa il touchpad non muove più il puntatore e non clicca: serve solo per i gesti.
Anche il mouse resta fermo. Per chi vede, in un angolo dello schermo resta una piccola etichetta
«Rotore».

Gesti:

- **Due dita che ruotano**: gira il rotore, un passo ogni 30 gradi circa (come Grillo + Alt + freccia
  destra o sinistra: in senso orario in avanti).
- **Un dito che scorre in su o in giù**: come Grillo + Alt + freccia su o giù.
- **Un dito che scorre a destra o a sinistra**: l'elemento successivo o precedente. Dentro una
  pagina in navigazione è la freccia giù o su; altrove, come Grillo + Maiuscolo + freccia destra o
  sinistra (senza spostare il focus).
- **Doppio tocco** con un dito: attiva l'elemento (Invio nella pagina, altrove come Grillo + Invio).
- **Tocco con due dita**: fa tacere la voce, come Ctrl.

Limiti:

- Serve **Windows 11** e un **touchpad di precisione**. Altrimenti Grillo dice «La modalità touchpad
  vuole Windows 11» oppure «Nessun touchpad di precisione: il rotore si usa da tastiera», e il rotore
  resta quello da tastiera.
- **Sul Mac** serve un trackpad (quello del portatile o un Magic Trackpad), e nient'altro: Grillo legge le dita da sé,
  senza cambiare le impostazioni del trackpad. Senza, dice «Nessun trackpad: il rotore si usa da tastiera». I gesti a
  tre e quattro dita restano di macOS. Se Grillo cade mentre è accesa, macOS libera il puntatore da sé. I limiti qui
  sotto sui gesti di Windows e sulle finestre da amministratore valgono solo per Windows. Sul Mac è stata provata
  con le dita vere.
- Mentre è accesa Grillo spegne i gesti del touchpad di Windows (tocco, tocco e trascina, tocco con due
  dita, scorrimento, zoom), per non averli addosso ai suoi, e li rimette com'erano quando esce. Se Grillo cade mentre è accesa,
  li rimette al prossimo avvio.
- I gesti di Windows a **tre e quattro dita** (cambio di desktop, finestre aperte) restano accesi e
  scattano comunque. Grillo li ignora.
- Con l'installazione per utente e in primo piano una finestra avviata **come amministratore**, lì il blocco del mouse ed Esc non
  funzionano, se Grillo non è anche lui amministratore; i tocchi restano spenti, perché i gesti di
  Windows sono spenti per tutte le finestre.
- Il file di ripristino dei gesti di Windows (`%APPDATA%\Grillo\touchpad_ripristino.json`), se è
  rimasto da una caduta, rimette i gesti com'erano allora: se nel frattempo li hai cambiati nelle
  impostazioni di Windows, tornano come prima.
- Nei banchi di prova che fanno reagire Grillo anche ai tasti mandati da un programma
  (`also_injected`), lo spostamento nel testo dal rotore (caratteri, parole, righe) non funziona.
- **Non è ancora stata provata su un touchpad vero**: la logica è provata in automatico, il resto no.
  Per provarla: `tools\check_rotor.py` (Windows 11, Grillo chiuso) accende la modalità, chiede di
  toccare, ruotare e scorrere, e a fine prova scrive sullo schermo quanti quadri di dita sono arrivati, i gesti
  riconosciuti e i clic arrivati a un pulsante (devono essere zero). Dura al massimo 60 secondi, Esc per finire.

## Prompt dei comandi e terminale

Nel Prompt dei comandi e in PowerShell, sia nella console classica di Windows sia in Windows Terminal,
Grillo legge da solo quello che i comandi scrivono: una riga dopo l'altra, in coda a quello che sta
dicendo, compreso il prompt nuovo alla fine. Quello che scrivi si sente con l'eco dei caratteri e delle
parole, come in un campo di testo, e non si ripete come risultato; con le frecce si leggono caratteri,
parole e righe.

- **Output lunghi.** Se un comando scrive più di 50 righe in un colpo, Grillo dice «altre N righe sopra» e
  poi solo le ultime 20. Nella console classica si vede solo lo schermo: quando l'output lo scavalca dice
  «altre righe sopra», senza il numero, e poi le righe dello schermo.
- **Fermare la lettura.** Qualsiasi tasto la ferma, come sempre (anche Control da solo); le righe non
  ancora dette si buttano. Se il comando continua a scrivere, le righe nuove si leggono di nuovo.
- **Freccia su e giù** richiamano i comandi di prima: si sente il comando una volta. **Tab** completa un
  nome: in Windows Terminal si sente il completamento.
- **Le password.** Un tasto si sente solo quando la sua lettera è comparsa sullo schermo, e Backspace solo quando un
  carattere se ne va. Così quello che scrivi a una domanda che non lo mostra (la password di `ssh`, di un programma
  Python) non si sente, neanche come parola intera, non va in braille, e dopo mezzo secondo è dimenticato. Dove
  PowerShell mostra degli asterischi (`Read-Host -AsSecureString`) senti «asterisco» a ogni lettera, come negli altri
  campi password. Quando Grillo non può saperlo, tace: se la lettera impiega più di mezzo secondo (un collegamento
  molto lento), se la console non risponde, se un programma scrive in quel momento, e per i tasti che sono comandi in
  programmi come vim, e per una lettera scritta prima che compaia quello che Tab completa. Resta un caso: se in quel
  mezzo secondo un programma scrive da solo, dove sta il cursore, lo stesso carattere che hai digitato, quel carattere può essere detto. Provato nella console classica di Windows 10; in Windows Terminal e nella console di Windows 11
  è fatto nello stesso modo, e non è ancora provato. Del terminale di Visual Studio Code si parla
  qui sotto; gli altri terminali non sono seguiti: lì quello che scrivi a una domanda nascosta può sentirsi.
- **PuTTY** (Windows) non dà nessun testo: Grillo non può leggere quello che scrive il server, e non può sapere se la
  finestra mostra o nasconde quello che scrivi. Per questo non si sente niente di quello che scrivi, neanche nei comandi
  normali: né lettere, né parole, né Backspace. Per sentire i comandi usa `ssh` nel Prompt dei comandi o in PowerShell.
  Provato con PuTTY 0.85 su Windows 10.
- **Il terminale dentro Visual Studio Code**, su Windows e sul Mac. Anche qui un tasto si sente solo quando la sua
  lettera è comparsa: una password che non viene mostrata non si sente, neanche come parola intera, e non va in braille;
  gli asterischi sono «asterisco». VS Code comunica il suo schermo al massimo una volta al secondo: se scrivi piano
  senti subito la lettera, se scrivi veloce le lettere possono arrivare insieme, fino a un secondo dopo. Una lettera
  scritta entro un secondo da una risposta del programma può non sentirsi. Per questo qui Grillo aspetta una lettera fino
  a 1,6 secondi, invece di mezzo secondo: una lettera che arriva dopo non si sente, e fino ad allora quello che hai
  scritto resta in memoria, mai nei diari. Quindi, se un programma nasconde quello che scrivi ed entro quel tempo scrive
  da solo lo stesso carattere, dove sta il cursore, quel carattere può essere detto. Grillo+A legge la riga del cursore;
  il campo dove vanno i tasti non si legge mai, e non va all'assistente. A Grillo serve il supporto per gli screen
  reader di VS Code. Sul Mac si accende da solo. Su Windows VS Code non riconosce Grillo: nel terminale premi F1, poi
  Maiuscolo+Alt+F1, poi Esc. Basta una volta, l'impostazione resta. Fino ad allora quello che scrivi nel terminale non
  si sente, perché Grillo non può sapere se viene mostrato: te lo dice, una volta a ogni avvio, con i tasti da premere.
  Negli altri programmi i tasti non sono questi, e non vengono detti. Provato con VS Code 1.100 su Windows 10 e 1.92 su
  macOS. Altri programmi con lo stesso terminale (xterm.js) dovrebbero funzionare se ne mostrano le righe, anche in una
  pagina del browser: dove le righe non ci sono, quello che scrivi non si sente. Questi non sono provati.
- **Sul Mac** è lo stesso nel Terminale. Il prompt si sente quando cambia, non dopo ogni comando. Una domanda che
  aspetta sulla sua riga («Password:», «yes/no?») si sente appena il comando si ferma; una percentuale che sale sulla
  sua riga non si ripete. Di un risultato oltre i 20.000 caratteri si sentono «altre righe sopra» e le ultime 20 righe. I programmi che prendono tutta la finestra (less, nano, vim, top)
  non si leggono da soli: lì le frecce leggono la riga del cursore. Le altre app di terminale, come iTerm2, non sono
  seguite.
- **Le password nel Terminale, sul Mac.** Un tasto si sente solo quando la sua lettera è comparsa sullo schermo, e
  Backspace solo quando un carattere se ne va. Così quello che scrivi a una domanda che non lo mostra (la password di
  `ssh`, di `sudo`, di un programma dentro `screen`) non si sente, neanche come parola intera, non va in
  braille, e dopo mezzo secondo è dimenticato. Quando Grillo non può saperlo, tace: se la lettera impiega più di mezzo secondo (un collegamento molto
  lento), se il Terminale non risponde, se un programma scrive in quel momento, e per i tasti che sono comandi in
  programmi come vim, e per una lettera scritta prima che compaia quello che Tab completa. Resta un caso: se in quel mezzo secondo un programma scrive da solo, dove sta il cursore, lo stesso
  carattere che hai digitato, quel carattere può essere detto.

## LibreOffice

In LibreOffice Grillo legge con IAccessible2, l'accessibilità che LibreOffice espone (serve LibreOffice
installato normalmente: le sue interfacce stanno in `program\UAccCOM.dll`).

- **Writer.** Con le frecce destra e sinistra si sente il carattere, con Control più frecce la parola, con
  Inizio, Fine, su e giù la riga (non il paragrafo intero); con Maiuscolo più frecce la selezione;
  Grillo + L dice la riga, Grillo + Maiuscolo + S la selezione. Un paragrafo vuoto si dice «vuoto». La
  barra braille segue il cursore.
- **Calc.** Spostandosi tra le celle si sentono le coordinate e il contenuto: «A1, 42», «A3, vuota». Se il
  contenuto della cella cambia, si sente il valore nuovo.
- **Sul Mac** si sentono le stesse cose, con Opzione più frecce per la parola e Comando più frecce per inizio e fine
  riga. Se Grillo non trova subito il paragrafo con il cursore sta zitto, invece di dirne un altro. La lettura
  continua (Grillo + A) arriva solo fino ai paragrafi che LibreOffice mostra.

## App che parlano solo a NVDA o a JAWS

Alcune applicazioni pensate per chi non vede (Sonarpad, per esempio) non descrivono a Windows quello
che succede: lo dicono direttamente al lettore di schermo che conoscono. Con un altro lettore
resterebbero mute. Grillo si mette al posto di chi riceve, su due canali:

- **NVDA**: il servizio locale a cui parla `nvdaControllerClient.dll`. Lo ospita un piccolo programma
  a parte, `nativo\grillo_nvdactl.exe`, che il lettore avvia e chiude
  ([come è fatto](../../nativo/nvdactl/README.md)).
- **JAWS**: l'oggetto `FreedomSci.JawsApi`, per le app che lo chiamano per nome. Grillo lo registra
  solo per il tuo utente e solo mentre è aperto. **Non nell'installazione per tutti gli utenti quando il lettore ha il
  permesso uiAccess** (vedi [App avviate come amministratore](#app-avviate-come-amministratore)): lì il lettore serve
  COM al livello delle finestre degli amministratori, e un'app avviata normalmente non trova l'oggetto (Windows risponde
  «classe non registrata»), quindi Grillo non lo registra e il diario dice perché. Lì le app che parlano solo a JAWS
  restano mute con Grillo.

Quello che arriva viene detto in coda a ciò che Grillo sta dicendo, senza interromperlo; un tasto lo
ferma come ogni altra lettura. Lo stesso messaggio mandato a tutti e due i canali si dice una volta sola.

**Si spegne** dalle impostazioni, categoria Generale: «Ricevi i messaggi destinati a NVDA» e «Ricevi i
messaggi destinati a JAWS».

**Con NVDA o JAWS veri.** Se NVDA o JAWS sono aperti (o JAWS è installato) Grillo si fa da parte, per
lasciare a loro i messaggi. Questo comportamento è provato solo in automatico, non con NVDA e JAWS veri:
se dopo aver avviato NVDA le app non gli parlano più, spegni «Ricevi i messaggi destinati a NVDA» e
riavvia NVDA.

**Limiti.**

- Qualsiasi programma del PC può parlare a questi due canali, come succede con NVDA. Per questo di ogni
  messaggio si dicono al massimo 5000 caratteri, e se un'app parla più in fretta di quanto si riesca a
  dire (oltre tre minuti circa di voce in attesa) i messaggi in più si perdono. Un tasto ferma la
  voce e svuota l'attesa.
- Un messaggio di un'app aspetta in coda la fine di quello che Grillo sta dicendo, ma viene
  interrotto, come ogni lettura, se subito dopo Grillo ha altro da leggere (per esempio un cambio
  di fuoco). Con NVDA succede lo stesso.
- Per JAWS funzionano le app che lo chiamano per nome; quelle che caricano la sua DLL di solito
  provano anche NVDA.
- Le librerie che riconoscono NVDA o JAWS dalla loro finestra, prima di parlare, non trovano Grillo.
- Le richieste di tacere vengono accettate e ignorate. I messaggi per il braille (`brailleMessage` di NVDA,
  `BrailleString` di JAWS) vanno sulla barra braille come avvisi, senza voce; quelli di NVDA solo con il
  `grillo_nvdactl.exe` della versione 0.1.14 o dopo, che arriva reinstallando.
- Chi ha installato Grillo prima di questa funzione e l'ha solo aggiornato non ha
  `grillo_nvdactl.exe` (un aggiornamento porta solo il codice): il canale di NVDA gli resta spento
  finché non reinstalla. Quello di JAWS funziona.

## Programmi audio

**Audacity.** Quando modifichi, Audacity non parla da sé, quindi Grillo dice che cosa ha fatto il tasto, in una
frase breve, un attimo dopo: «Tagliato 2,0 secondi. Cursore a 0:03,0» dopo Control + X, «Diviso a 0:03,0»,
«Incollato 2,0 secondi a 0:03,0», «Annullato. Cursore a 0:03,0» e «Ripristinato. Cursore a 0:03,0». Canc dice
come il taglia. Inizio e Fine dicono il tempo del cursore; anche le frecce destra e sinistra lo dicono, e
Maiuscolo più le frecce dice la lunghezza della selezione («Selezione 0,02 secondi»). Uno spostamento piccolo
si dice con tanti decimali quanti ne servono per suonare diverso dal precedente: centesimi, o millesimi per i
più piccoli. Grillo prende questi numeri dai campi Inizio e Fine della barra di selezione, che quindi deve
restare visibile. Se un tasto non cambia niente che si senta, Grillo tace. La durata dell'intera traccia non è
disponibile. Sul Mac è lo stesso con Comando al posto di Control, e Comando + Maiuscolo + Z per ripristinare; Grillo
trova i due campi solo se Audacity è in italiano o in inglese.

**Grillo + P** dice dove sei nel programma: «Cursore a 0:03,0, selezione 2,0 secondi». Premuto due volte in
fretta dice inizio, fine e durata della selezione. Funziona nei programmi che hanno un modulo per questo, per
ora Audacity e mp3DirectCut, e nei programmi dove segui un elemento (vedi «Programmi senza un supporto proprio»);
negli altri dice «Nessuna posizione in questo programma».

**mp3DirectCut.** mp3DirectCut disegna il grafico da sé e non dice a Windows dove sei, quindi Grillo legge i suoi
campi di posizione e di selezione dopo ogni tasto. Le frecce, Pagina su e Pagina giù, Inizio, Fine, Su e Giù
(all'inizio e alla fine della selezione) e Control più le frecce destra e sinistra (alla sezione successiva)
dicono la nuova posizione: «0:14,5», e a un estremo della selezione quale: «Inizio selezione 0:02,2»; Su e Giù lo
dicono anche se ci sei già. B e N, anche durante la riproduzione o il preascolto di un taglio (da F4 a F9), e i
tasti da 1 a 4 dicono l'estremo che impostano: «Fine selezione 0:14,5, durata 12,3 secondi». I tasti 5 e 6,
Control + Inizio e Control + Fine, Control + A, Control + K e Control + R dicono la selezione: «Inizio 0:02,2, fine
0:14,5, durata 12,3 secondi», oppure «Nessuna selezione». Canc, C e Control + X dicono che cosa è stato tagliato:
«Tagliato da 0:02,2 a 0:14,5, durata 12,3 secondi. Cursore a 0:02,2». Con il solo inizio della selezione impostato,
Canc e C creano un punto di taglio, e Grillo dice la nuova sezione. Se avevi cambiato la selezione con il mouse, Grillo
può non sapere che cosa è stato tagliato: allora dice solo dove è il cursore. Control + Z dice «Annullato. Cursore a …»,
ma dopo un taglio mp3DirectCut può aprire invece il suo avviso (vedi sotto), e senti quello. Taglia, Incolla, Annulla e
i comandi della selezione dicono lo stesso quando li scegli nel menu Modifica; senti anche la finestra in cui sei
tornato, di solito dopo. Spazio o S, quando fermano l'audio, dicono dove
è arrivato: «Fermo a 0:06,8»; quando parte Grillo tace per non coprirlo, e durante la riproduzione Grillo + P dice a
che punto è. Grillo + P dice posizione e selezione, premuto due volte in fretta anche la durata
del file; «leggi selezione» legge la selezione; il comando della barra di stato legge la riga sul file (formato,
tag ID3, decoder), poi posizione e selezione. Qui le lettere sono comandi, quindi non si ripetono. Al primo avvio
mp3DirectCut mostra un avviso sul grafico audio che Invio ed Esc non chiudono: premi Spazio su «Ok»; poi Esc
chiude la finestra delle informazioni e la scelta della lingua. Lo stesso avviso torna dopo Control + Z, che
ricarica il file: Grillo lo legge, Spazio lo chiude, e il pezzo tagliato è di nuovo al suo posto. Control + P e Control + L portano nei campi di
posizione e di selezione, dove puoi scrivere un tempo; Esc riporta al grafico.

**REAPER.** Usa REAPER con l'estensione OSARA: è OSARA che dice le tracce, le posizioni e quello che fanno i
comandi, e Grillo legge i suoi messaggi. Se tieni premuta una freccia e OSARA manda tanti messaggi di fila,
ogni messaggio nuovo interrompe il vecchio, e senti l'ultima posizione, non una coda. In REAPER Grillo non
ripete le lettere dei comandi a un tasto (S per dividere, M per un marcatore, T e così via): senti solo quello
che OSARA dice. Nei campi di testo, come il nome di una traccia, le lettere che scrivi si ripetono come sempre.

## Programmi senza un supporto proprio

Molti programmi Windows di una volta tengono il focus su un controllo che disegnano da sé, un grafico, una griglia o
un pannello, e scrivono quello che cambia in un campo o in un'etichetta accanto. Windows non lo dice, quindi per
Grillo non era successo niente. Alcune app del Mac fanno lo stesso.

**Da solo.** In un programma che non ha un modulo suo, dopo un tasto Grillo legge i campi di
testo e le etichette brevi della finestra e dice il pezzo che è cambiato: in un programma che scrive «Totale:
0'23.01 Attuale: 0'02.24 (9%)», dopo una freccia senti «Attuale: 0'03.26, (14%)». Lo fa solo quando il focus da
solo non dice nulla (una finestra, un riquadro, un controllo disegnato dal programma) e non sei in un campo dove si
scrive: nei dialoghi, negli elenchi e nei campi senti quello che sentivi prima. I testi che cambiano senza tasti,
come un orologio, un indicatore del volume o il tempo di qualcosa che suona, vengono notati mentre non scrivi e
lasciati fuori finché si muovono: quando la riproduzione si ferma, le frecce tornano a dire la posizione. Tab, Esc e
Alt non lo fanno mai parlare. Impostazione «Dire cosa
cambia nei programmi senza un supporto proprio» (`reader.watch_fields`, categoria Generale), accesa all'inizio.

**Grillo + Maiuscolo + P: seguire un elemento.** Raggiungi un campo con la navigazione a oggetti (Grillo +
Maiuscolo + le frecce), o resta sul focus, e premi Grillo + Maiuscolo + P: Grillo dice «Seguo …» e se lo ricorda
per quel programma. Da lì in poi, dopo ogni tasto, se quell'elemento è cambiato Grillo lo dice, anche dove il focus
parla; e Grillo + P legge gli elementi che segui. Premi di nuovo Grillo + Maiuscolo + P su di esso per smettere.
Su Windows serve che l'elemento abbia un identificativo (un AutomationId): i campi classici di Windows ce l'hanno, gli
altri programmi spesso; senza, Grillo dice «Questo elemento non si può seguire». Sul Mac un elemento senza
identificativo si ritrova dal suo posto nella finestra: se l'app lo sposta, seguilo di nuovo. Nei programmi con un supporto proprio,
come Audacity o mp3DirectCut, Grillo sa già cosa dire, e te lo dice. Gli elementi che segui sono in
`followed.json`, accanto alle impostazioni.

## Barra braille

Grillo mostra sulla barra braille quello che dice: l'elemento che ha il focus, la riga del cursore nei
campi e nei documenti, le pagine web, quello che rispondono i comandi e l'assistente, gli avvisi delle
applicazioni. Si può usare anche con la voce spenta.

**Collegarla.** Di solito non c'è niente da fare: basta attaccarla. Grillo la cerca da solo ogni pochi secondi,
dice «Barra braille collegata» con il nome e il numero di celle, e «Barra braille scollegata» quando si stacca;
se la riattacchi la riprende.

- **Via USB** trova le barre dello **standard HID braille**, che Windows riconosce senza driver del produttore
  (Orbit Reader 20 e 40 impostate come HID, Orbit Slate 340, APH Mantis Q40, Focus 40 recenti, Brailliant in
  modalità OpenBraille), e quelle di quattro famiglie con il **protocollo del produttore**: Help Tech (Handy Tech:
  Active Braille, Activator, Actilino, Basic Braille, Braille Star e le altre), Eurobraille (Esys, Esytime,
  b.note, b.book), Baum e quelle che usano il suo protocollo (VarioUltra, Pronto, Refreshabraille, Orbit Reader in
  modalità Baum), HumanWare Brailliant (anche APH Mantis Q40 e Chameleon 20, BrailleOne, NLS eReader) nel
  protocollo HumanWare.
- **Via Bluetooth** basta abbinarla una volta in Windows (Impostazioni, Bluetooth e dispositivi, Aggiungi
  dispositivo): Grillo la riconosce dal nome con cui si presenta, come NVDA. Sul Mac si
  abbina in Impostazioni di Sistema, Bluetooth ([macos.md](macos.md#le-barre-braille-sul-mac)). Se è spenta o lontana riprova ogni
  mezzo minuto, così si collega da sola quando la accendi.
- **Con BRLTTY.** Se sul PC è installato e acceso [BRLTTY](https://brltty.app), il programma libero che conosce
  quasi tutte le barre, e Grillo non trova la barra da solo, la usa attraverso BRLTTY: così funzionano anche
  quelle che Grillo non sa usare direttamente (Focus vecchie, HIMS, ALVA, Papenmeier, Seika e le altre). I tasti
  sono quelli che BRLTTY ha per quella barra. È sperimentale: provato con un BRLTTY finto, non con quello vero.
- Se colleghi una barra che Grillo riconosce ma non sa ancora usare (una Focus vecchia, un'ALVA), lo dice.
- Se la barra è già aperta da un altro lettore di schermo (NVDA, JAWS, l'Assistente vocale), Grillo lo dice una
  volta e la prende da solo appena l'altro la lascia. Se l'Assistente vocale di Windows la tiene anche da chiuso,
  nelle Impostazioni di Windows, in Accessibilità, Assistente vocale, Braille, scegli un altro driver o spegni il
  braille.
- **Se non la trova**, nelle impostazioni Braille scegli «Tipo di barra» e, per una barra Bluetooth o su cavo
  seriale, «Porta della barra» (la porta COM la mostra Windows in Bluetooth e dispositivi, Altre impostazioni
  Bluetooth, Porte COM). Le Help Tech più vecchie con un cavo USB-seriale FTDI vanno scelte così: quel chip sta in
  tante altre schede (come quella di Grillo), che Grillo non deve disturbare cercando da solo.

**Driver dei produttori: sperimentali.** Sono portati da NVDA, ma **nessuno è ancora stato provato con una barra
vera**. Sono accesi di base e provano solo i dispositivi che riconoscono per marca e modello; si spengono con
«Driver dei produttori (sperimentali)». Se la tua barra è una di queste e qualcosa non va, manda il diario
della barra (qui sotto, «Se la barra non va»).

**Barre a più righe.** Le barre HID con più righe (APH/HumanWare Monarch, Dot Pad e le altre che si presentano
come HID braille) si usano tutte: Grillo dice quante righe e quante celle hanno, e il testo continua da una riga
all'altra senza spezzare le parole: una parola che non ci sta comincia sulla riga dopo. I tasti di instradamento
valgono su tutte le righe. Non c'è ancora una vera disposizione in due dimensioni (tabelle in colonne, una riga di
stato fissa) né la grafica tattile: vanno disegnate con chi usa queste barre.

**Che cosa si vede.**

- Un elemento: il nome per intero, il ruolo e lo stato abbreviati. «Invia pls», «Volume crs 40»; le caselle
  con un disegno a punti, come in NVDA: ⣏⣿⣹ selezionata, ⣏⠀⣹ no, ⣏⠤⣹ in parte. Le abbreviazioni sono
  provvisorie e si cambiano (qui sotto, «Come si presenta un elemento»). Quando cambia uno stato (una spunta,
  un valore) la barra si aggiorna; la navigazione a oggetti va anche sulla barra.
- In un campo o in un documento: la riga del cursore, con il cursore sui punti 7 e 8 della sua cella. La
  barra segue il cursore anche quando lo sposta il mouse o l'applicazione. Delle password si vede solo
  l'elemento, mai il testo.
- Quando si cambia finestra, il suo titolo in fondo all'elemento.
- In una pagina web in navigazione: l'elemento dove si arriva con le frecce, H, K e gli altri tasti; resta finché
  non ci si sposta.
- Quello che risponde un comando (titolo, dove sono, ora, barra di stato, OCR, revisione dello schermo) e le
  descrizioni delle funzioni intelligenti: come avviso, che dura secondo quanto è lungo e si allunga mentre lo
  scorri; quelli lunghi restano da leggere scorrendo.
- La risposta dell'assistente, mentre la voce la dice: si scorre, e quello che arriva dopo non sposta la lettura.
- Un avviso di un'applicazione, anche quelli mandati alla barra di NVDA o di JAWS: resta per il tempo scelto nelle impostazioni (4 secondi), poi torna quello
  che c'era, anche se nel frattempo è cambiato.
- La barra non dipende dalla voce: con la voce zittita continua a mostrare tutto.

**Tasti della barra.** Quelli di base seguono NVDA; si cambiano in `braille_keys.json` (qui sotto).

| Tasto | Che cosa fa |
|---|---|
| Scorri avanti / indietro | La parte dopo o prima della riga. In fondo a una riga di testo passa all'inizio della riga dopo; all'inizio, alla fine della riga prima |
| Tasto di instradamento sopra una cella | Nel testo porta il cursore su quel carattere; su un avviso lo chiude. In modalità studio dice il carattere |
| Joystick, d-pad o bilanciere su e giù; spazio+punto 1, spazio+punto 4 | Freccia su e giù |
| Joystick o d-pad a sinistra e a destra; spazio+punto 3, spazio+punto 6 | Freccia a sinistra e a destra |
| Centro del joystick o del d-pad, bilanciere premuto; punto 8 | Invio |
| Spazio+punti 4-6 / spazio+punti 1-3 | Tab / Maiuscolo+Tab |
| Spazio+punti 1-5 | Esc |
| Spazio+punti 1-3-4 | Alt |
| Spazio+punti 3-4 / spazio+punti 1-4-5 | Windows / Windows+D |
| Spazio+punti 2-3-4-5 | Alt+Tab |
| Spazio+punti 1-2-3-4-5-6 | Leggi da qui (lettura continua) |
| Spazio+punti 1-3-4-5 | Il menu di Grillo |
| Spazio+punti 2-3-4 (s di studio) | Modalità studio sì e no |

**Scrivere dalla barra.** I punti senza spazio scrivono, con la tabella scelta: come dalla tastiera del PC, con
l'eco dei caratteri e delle parole. Spazio da solo è lo spazio, punto 7 da solo cancella l'ultima lettera, punto 8
Invio. A 6 punti un segno (maiuscola, numero) si scrive insieme alla cella dopo. Il braille italiano a 6 punti dà a
«à» e «[» la stessa cella, e anche a «ì» e «/»: dopo una lettera Grillo scrive la lettera accentata («città»,
«lunedì»), all'inizio di una parola il simbolo; per scrivere simboli è meglio la tabella a 8 punti.

**Modalità studio.** Come in JAWS: un tasto di instradamento dice il carattere sotto la cella invece di spostare
il cursore, per imparare o controllare un segno.

**Lettura continua.** Con «leggi da qui» la barra mostra la frase che la voce sta dicendo, e passa alla successiva
quando la voce ci arriva.

**Selezione, formattazione e tabelle.** Nel testo la parte selezionata ha i punti 7 e 8. Con «Formattazione sui
punti 7 e 8» accesa (spenta di base), li hanno anche grassetto, corsivo e sottolineato, come gli attributi di
JAWS. In una cella di tabella (Excel, Word,
pagine web) la barra mostra l'intestazione della colonna quando si cambia colonna.

**Conferme dell'assistente.** Quando l'assistente chiede una conferma la domanda resta sulla barra finché non si
risponde: s o n scritte sulla tastiera braille valgono come S e N.

**Cambiare i tasti.** Nel file `braille_keys.json`, accanto a `braille.json`, una combinazione per riga: i nomi
dei tasti uniti da «+» (`dot1`…`dot8`, `space`, `space_left`, `space_right`, `forward`, `back`, `joystick_up`,
`rocker_up`, `key_home`… e, per le barre dei produttori, i nomi che si leggono nel diario della barra) e l'azione.
Per esempio:

```json
{
  "space+dot1+dot4": "command:read_focus",
  "rocker_up": "display:back",
  "dot8": null
}
```

Le azioni sono `display:forward`, `display:back`, `display:study`, `keys:` con una combinazione (`keys:ctrl+s`,
`keys:alt+f4`, `keys:shift+tab`) e `command:` con il nome di un comando di Grillo (quelli della finestra dei comandi;
il nome è nel diario della barra quando un tasto non ha comando). `null` toglie una combinazione. Il file si rilegge
come `braille.json`.

I nomi della 0.1.x valgono ancora, per sempre: il file `braille_tasti.json` (letto se `braille_keys.json` non c'è;
i due non si fondono), i tasti `punto1`, `spazio`, `avanti`, `bilanciere_su`, `tasto_inizio`…, le azioni
`barra:avanti`, `tasti:maiusc+tab`, `comando:leggi_focus` con gli id italiani dei comandi. Il file non si
copia né si riscrive: è scritto a mano.

**Impostazioni**, categoria Braille: usare o no la barra, i driver dei produttori, il tipo di barra e la porta
(per quelle che non si trovano da sole), la tabella, la durata degli avvisi, il cursore che lampeggia.
Valgono subito. Le tabelle sono: la predefinita della lingua di Grillo (italiano a 6 punti in italiano, inglese
UEB di grado 1 in inglese), italiano a 6 punti, italiano a 8 punti di braille informatico, inglese UEB di grado 1,
inglese americano a 8 punti di braille informatico e la tabella italiana a 8 punti di riserva. Sono quelle di [liblouis](../../nativo/liblouis/README.md), le stesse di
NVDA; senza liblouis (un aggiornamento del solo codice non la porta) Grillo usa la tabella a 8 punti di
riserva.

**Come si presenta un elemento.** Quello che va sulla barra per un elemento, l'ordine e le abbreviazioni si
scelgono nel file `braille.json`, accanto alle impostazioni (nella stessa cartella di `keys.json`). Tutto è
facoltativo; quello che manca resta com'è. Per esempio:

```json
{
  "order": ["name", "role", "state", "position"],
  "roles": {"button": "btn", "link": ""},
  "states": {"not selected": ""},
  "per_role": {"link": {"order": ["role", "name"]}},
  "app": {"excel": {"order": ["name", "state"]}}
}
```

- `order`: i pezzi (`header`, `name`, `role`, `state`, `position`, `context`) e la loro sequenza; uno
  che manca non si mostra. `header` è l'intestazione della colonna in una tabella, `context` il titolo della
  finestra quando si cambia finestra.
- `roles`, `states`: come si scrive un ruolo o uno stato, con il suo id inglese (`button`, `check box`,
  `checked`…, in [grillo/braille_presentation.py](../../grillo/braille_presentation.py)) o con il nome che dice la
  voce; `""` lo toglie.
- `per_role`: un ordine diverso per un ruolo. Per gli elementi di cui la voce non dice il ruolo (una voce di
  elenco) vale il nome che gli dà Windows.
- `app`: le stesse regole, solo per un programma (il nome dell'eseguibile senza `.exe`).

I nomi della 0.1.x valgono ancora, per sempre: `ordine`, `ruoli`, `stati`, `per_ruolo`, i pezzi `nome`,
`ruolo`…, gli id italiani dei ruoli e degli stati (`pulsante`, `non selezionata`…). Se lo stesso file ha il nome
italiano e quello inglese, vince l'inglese.

Il file si rilegge quando cambi un'impostazione del braille o riavvii il lettore (Diagnostica, «Riavvia il
lettore»). Se qualcosa non va, `logs\braille.log` dice che cosa è stato scartato e perché.

**Se la barra non va.** Grillo scrive tutto quello che vede della barra in `logs\braille.log`: la barra
trovata, quante celle ha, i tasti che dichiara, ogni tasto premuto. Nel menu di Grillo, Diagnostica, il
diario «braille» si legge e «Copia il rapporto» lo mette negli appunti insieme agli altri: è quello da mandare
con la segnalazione.
