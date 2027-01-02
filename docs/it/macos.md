# Grillo su macOS (anteprima)

Torna al [README](../../README.it.md). La versione inglese è [macos.md](../macos.md).

Grillo è un programma per Windows. Sul Mac c'è un'anteprima di **Grillo intero**: il lettore di schermo, l'assistente
vocale e l'icona nella barra dei menu, con il menu di Grillo, le impostazioni e la procedura guidata del primo avvio. Si
può installare come app con un solo comando, ed è la prima cosa che questa pagina spiega. Chi sviluppa può anche
[avviarlo dal codice sorgente](#dal-codice-sorgente-per-chi-sviluppa).

L'app **non è firmata da Apple**: è firmata con un certificato nostro. Non c'è un'immagine disco da scaricare e aprire.
Finita la procedura guidata del primo avvio, Grillo parte quando accedi al Mac, e
[puoi spegnere l'avvio automatico](#grillo-prosegue-da-solo). I passi di questa pagina non sono ancora stati provati con
VoiceOver da una persona nuova.

## Installare Grillo come app

Il comando funziona con le release successive alla 0.2.22, le prime che portano i file per il Mac.

Serve un Mac con chip Apple o con processore Intel e una connessione a Internet. Non servono git, Python né la password di
amministratore.

Grillo è stato installato, aperto, chiuso e disinstallato su un Mac vero con macOS 26 (chip Apple) e con macOS 15.8
(processore Intel). macOS 13 e 14 non sono stati provati. Il comando di installazione rifiuta le versioni più vecchie di
macOS 13.

### Eseguire il comando

Se Grillo è già acceso, il comando lo chiude. VoiceOver torna da solo soltanto se era acceso quando Grillo è partito:
Comando più F5 lo accende.

1. Apri Terminale: premi Comando più Spazio, scrivi «Terminale» e premi Invio.
2. Copia tutta questa riga: selezionala qui e premi Comando più C.

   ```bash
   curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash
   ```

3. Torna alla finestra di Terminale, premi Comando più V per incollare la riga, poi Invio.
4. Aspetta, senza chiudere la finestra. VoiceOver legge le righe nuove man mano che compaiono; se non lo fa, scorri il
   testo della finestra per leggerle.

### Che cosa dice lo script

Lo script parla la lingua del Mac, italiano o inglese. Scrive una frase per ogni passo, in quest'ordine:

- «Scarico Grillo, circa N megabyte.» Lo scaricamento è grosso: può durare diversi minuti.
- «Apro il pacchetto.»
- «Chiudo Grillo.», solo se Grillo era acceso.
- «Installo.»
- «Grillo X è installato.»
- «Apri Grillo dalla cartella Applicazioni.», oppure «dalla cartella Applicazioni che sta nella tua cartella Inizio».
- Un promemoria sui permessi: Grillo li chiede uno alla volta e prosegue da solo.

Prima di installare qualsiasi cosa lo script controlla la firma del pacchetto. Se il controllo non riesce, non installa
niente e lo dice.

### Dove finiscono le cose

- **Grillo.app** va nella cartella Applicazioni. Se non puoi scriverci, va nella cartella Applicazioni dentro la tua
  cartella Inizio.
- Tutto il resto va nella tua cartella Inizio, in Libreria, Application Support, Grillo: Python e le sue librerie, il
  codice di Grillo, le impostazioni, i diari, le voci e i modelli. Voci e modelli non sono nel pacchetto: Grillo li
  scarica [quando li chiedi](#dal-codice-sorgente-per-chi-sviluppa).

## Il primo avvio

### Aprire Grillo

Premi Comando più Spazio, scrivi «Grillo» e premi Invio. Puoi aprirlo anche dalla cartella Applicazioni. Grillo non ha
un'icona nel Dock: ha un'icona nella barra dei menu. Aprirlo di nuovo mentre è acceso non fa niente.

### I permessi

macOS chiede quattro permessi per Grillo. Sono elenchi nelle Impostazioni di Sistema, sotto Privacy e sicurezza:

- **Accessibilità**: per leggere le finestre e premere tasti.
- **Monitoraggio input**: per il lettore di schermo, per sentire i tasti.
- **Registrazione schermo** (le versioni recenti di macOS la chiamano «Registrazione schermo e audio di sistema»): per il
  testo letto dai pixel, la revisione dello schermo e le descrizioni dello schermo.
- **Microfono**: per sentirti quando parli all'assistente.

**Il microfono è l'unico che macOS chiede con un pulsante «Consenti»**, la prima volta che Grillo ascolta: premi Consenti.

**Gli altri tre li attivi a mano.** Grillo dice quale manca e apre la sua pagina; quando l'hai attivato, dice il
successivo e apre quella pagina. macOS può anche mostrare delle sue finestre: non hanno un pulsante «Consenti», e puoi
chiuderle o farti portare da loro nelle Impostazioni di Sistema. Finché Grillo non ha Accessibilità e Monitoraggio
input, VoiceOver resta acceso, quindi questi passi si fanno con VoiceOver.

1. Se non si è aperta nessuna pagina, apri le Impostazioni di Sistema dal menu Apple, poi «Privacy e sicurezza».
2. Scegli «Accessibilità».
3. Con VoiceOver vai nell'elenco, trova «Grillo» e il suo interruttore, e premi Control più Opzione più Spazio per
   attivarlo. Se macOS chiede la password o Touch ID, dalli.
4. Torna a «Privacy e sicurezza», scegli «Monitoraggio input» e attiva Grillo allo stesso modo.
5. Torna indietro ancora, scegli «Registrazione schermo» e attiva Grillo allo stesso modo.
6. Se macOS propone di chiudere e riaprire Grillo, va bene qualunque risposta: Grillo prosegue da solo.

Se Grillo non è in un elenco, questi elenchi hanno un pulsante per aggiungere un'app: scegli Grillo nella cartella
Applicazioni. Se una finestra dice che Grillo non ha potuto usare il microfono e non hai premuto Consenti, attiva Grillo
nell'elenco «Microfono».

### Grillo prosegue da solo

Non devi chiudere Grillo. Quando Accessibilità e Monitoraggio input sono attivi, Grillo chiede la Registrazione schermo;
quando è attiva anche quella, o dopo un minuto senza, il lettore di schermo riparte da solo e da lì funziona. La
Registrazione schermo data più tardi conta dalla prossima volta che apri Grillo, o entro un minuto dal suo avvio.

Se VoiceOver era acceso, Grillo lo spegne, lo dice, e lo riaccende quando si chiude. Grillo più F5 passa il Mac a
VoiceOver, e viceversa. La prima volta la procedura guidata si apre quando il lettore di schermo funziona e ha finito
il saluto: la voce, la velocità, il servizio e la chiave dell'assistente, il microfono.

**Avvio automatico.** Da quel momento Grillo parte quando accedi al Mac, come su Windows. Lo scegli nella procedura
guidata, pagina «Avvio con il Mac», o nelle impostazioni, pagina Generale, «Avvia Grillo quando accedi al Mac». macOS può
avvisare che Grillo è stato aggiunto agli elementi che si aprono all'accesso. Quello che spegni in Impostazioni di Sistema,
Generali, Elementi login, lì resta spento finché non lo riaccendi, qualunque cosa dica l'impostazione di Grillo. Grillo
avviato dal codice sorgente non ha questa impostazione.

I permessi sono di Grillo e dovrebbero restare dopo un aggiornamento, perché ogni versione è firmata con lo stesso
certificato.

**Un limite noto.** Python e il codice di Grillo stanno in una cartella tua, dove può scrivere ogni programma che esegui.
Un programma che li cambia, o che avvia Grillo.app con una cartella sua, può usare i permessi che hai dato a Grillo:
leggere le finestre, premere tasti, vedere lo schermo. macOS non lo impedisce. Dai i permessi a Grillo solo su un Mac in
cui ti fidi dei programmi che esegui.

## Chiudere Grillo

Premi due volte Grillo più Q. Il tasto Grillo è Blocco maiuscole. Puoi anche aprire il menu di Grillo con Grillo più N, o
dall'icona nella barra dei menu, e scegliere «Esci da Grillo». Blocco maiuscole torna com'era, e così VoiceOver
([con due eccezioni](#dal-codice-sorgente-per-chi-sviluppa)).

## Aggiornare: Grillo più U

Grillo controlla una volta al giorno se c'è una versione nuova e te lo dice. Per averla premi tasto Grillo più U, oppure
scegli «Aggiorna Grillo» nel menu di Grillo (Grillo più N, o l'icona nella barra dei menu). Lo stesso menu ha «Torna alla
versione precedente», per la versione prima dell'ultimo aggiornamento del codice; dopo un aggiornamento del pacchetto
intero non ce n'è una.

**Un aggiornamento del codice** è piccolo. Grillo dice «Scarico Grillo X.», poi «Aggiornamento pronto.» con le note,
poi «Mi riavvio per aggiornarmi, torno tra pochi secondi». Dopo il riavvio dice che è aggiornato. Se la versione nuova
non parte, Grillo torna da solo a quella precedente e lo dice. Se dice che non ci è riuscito, il disco può essere
pieno: libera spazio e riapri Grillo, che riprova. C'è un caso in cui serve il tuo aiuto: se la versione nuova si ferma
di colpo, con la finestra «Grillo si è fermato per un errore», apri di nuovo Grillo dalla cartella Applicazioni. Dopo
due avvii non riusciti, il terzo rimette la versione precedente.

**Un aggiornamento del pacchetto intero** serve quando cambiano le librerie. È grosso, e niente si scarica senza il tuo
sì. Grillo chiama il pacchetto «l'installatore».

1. Il primo tasto Grillo più U dice quanti megabyte sono.
2. Premi di nuovo tasto Grillo più U entro due minuti per scaricarlo. Puoi continuare a lavorare: Grillo dice ogni 25 per
   cento, e poi che è pronto.
3. Premi tasto Grillo più U una terza volta per installarlo. Grillo dice «Preparo l'installazione.» e «Installo Grillo X:
   Grillo si chiude e si riapre da solo.»

Mentre installa, l'assistente non accetta richieste nuove: dice «Grillo sta installando un aggiornamento: riprova quando si
è riaperto.» Se l'installazione non riesce, Grillo dice «Non sono riuscito a installare Grillo X.»: premi tasto Grillo più
U per riprovare, oppure esegui di nuovo il comando di installazione.

**Un aggiornamento del pacchetto intero non ha un ritorno automatico.** Se la versione nuova si installa ma non funziona,
esegui di nuovo il comando di installazione, con VoiceOver acceso.

Se Grillo dice che la versione nuova ha bisogno del pacchetto completo e di scaricarlo dalla pagina delle release, esegui
invece di nuovo il comando di installazione.

## Disinstallare

Apri Terminale ed esegui:

```bash
curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash -s -- --uninstall
```

Chiude Grillo e toglie l'app, Python, il codice di Grillo e l'avvio all'accesso. Le impostazioni, i diari, le voci e i
modelli scaricati restano nella cartella di Grillo, e macOS tiene i permessi.

Per togliere anche quelli, aggiungi `--purge`:

```bash
curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash -s -- --uninstall --purge
```

Cancella tutta la cartella di Grillo e fa dimenticare i permessi a macOS. Non si può annullare. Le chiavi che hai salvato
restano nel Portachiavi.

## Se usavi Grillo dal codice sorgente

- L'app ritrova le tue **impostazioni e le chiavi**: sono già nella cartella di Grillo e nel Portachiavi. macOS può
  chiedere una volta se Grillo può usare una chiave salvata.
- **Modelli, diari, memoria dell'assistente e `.env`** restano nella tua copia del codice sorgente. Non vengono spostati:
  l'app riscarica i modelli quando li chiedi.
- **L'app e il codice sorgente non possono girare insieme**, perché usano le stesse impostazioni. Se uno è acceso, l'altro
  non parte. Da Terminale leggi «Grillo è già aperto.»; l'app lo dice a voce, con la voce del Mac.
- Il comando di installazione chiude anche un Grillo avviato dal codice sorgente.
- `--purge` cancella anche le impostazioni che usa il codice sorgente.

## Quando qualcosa va storto

**Grillo non parte e dice perché**, a voce e in una finestra con il pulsante OK:

- «Grillo non è installato completamente. Esegui di nuovo il comando di installazione.»
- «Grillo non può partire: non riesce a usare la sua cartella, Libreria, Application Support, Grillo.» Controlla lo spazio
  libero sul disco e i permessi di quella cartella.
- «Grillo si è fermato per un errore. Attiva VoiceOver con Comando F5, poi apri di nuovo Grillo dalla cartella
  Applicazioni. Se si ferma ancora, esegui di nuovo il comando di installazione.»

**Grillo non parte e lo dice** solo con la voce del Mac, senza finestra: «Grillo non parte. Attiva VoiceOver con Comando
F5, apri Terminale ed esegui di nuovo il comando di installazione.» Se un aggiornamento era in prova, Grillo torna invece
alla versione precedente e te lo dice; se si era fermato per un errore, solo
[al terzo avvio](#aggiornare-grillo-più-u).

**Il comando di installazione si ferma e dice perché.** Le frasi più comuni:

- «Lo scaricamento non è riuscito.» Controlla la connessione e lo spazio libero, poi riprova il comando.
- «La firma del pacchetto non è valida, quindi non ho installato niente.» Non andare avanti: riprova più tardi, e segnalalo
  se succede ancora.
- «Grillo non si chiude, quindi non ho cambiato niente.» Chiudi Grillo dal suo menu ed esegui di nuovo il comando.
- «C'è un'altra installazione di Grillo in corso. Aspetta che finisca.»
- «Nella cartella Applicazioni c'è un altro programma che si chiama Grillo. Spostalo ed esegui di nuovo il comando.»

**Eseguire di nuovo il comando di installazione** è sicuro e ripara un'installazione rotta. Le impostazioni restano. Un
Grillo più nuovo già installato viene tenuto.

**Se forzi l'uscita di Grillo.app**, Grillo può restare acceso senza di lei. In quello stato, quando deve riavviarsi si
chiude soltanto: aprilo di nuovo.

**I diari** stanno nella cartella di Grillo, sotto `logs`. Nel Finder premi Comando più Maiuscolo più G e scrivi
`~/Library/Application Support/Grillo/logs`. In `avvio.log` c'è quello che ha impedito a Grillo di partire, in
`install.log` quello che ha detto l'installazione durante un aggiornamento con Grillo più U; `supervisor.log`, `reader.log`
e `assistant.log` sono i diari di Grillo. Quello che dici all'assistente e quello che risponde non ci finiscono, a meno che
tu non attivi «Scrivi i testi nei diari» nelle impostazioni; però il messaggio di un altro programma o del servizio
dell'assistente può citare qualche parola. Una versione di prova dell'app precedente al 23 dicembre 2026 li
scriveva in `avvio.log`: se ne hai usata una, non mandare quel file.

## Che cosa fa l'assistente

- Parlare e scrivere all'assistente, la voce (Kokoro, Piper) e la trascrizione sul Mac.
- Leggere la finestra davanti (`read_screen`, `read_text`) e cliccare i suoi controlli (`click`), attraverso
  l'accessibilità di macOS; `look_at_screen` e l'OCR di Apple (RapidOCR se manca Vision) per quello che l'accessibilità non
  mostra.
- Aprire e chiudere le app (nomi italiani e inglesi: «calcolatrice», «blocco note» apre TextEdit), elencare le finestre e
  portarne una davanti, premere tasti e scrivere testo, cercare file con Spotlight, il volume, i tasti multimediali,
  bloccare il Mac, stop, riavvio e spegnimento (chiedono prima), gli appunti, aprire siti web, i timer.
- Le scorciatoie sono quelle del Mac: `cmd+c`, `cmd+v`, `cmd+f`. Quelle che chiudono, escono, inviano o spostano nel
  Cestino (`cmd+w`, `cmd+q`, `cmd+enter`, `cmd+backspace`) chiedono conferma.

- Le pagine web come su Windows: `read_page` legge la pagina davanti con collegamenti, campi e titoli numerati, e `click`
  usa quei numeri (un campo prende il fuoco, un collegamento si segue, a un elemento appena fuori dalla vista si arriva
  prima con lo scorrimento e non si clicca mai nella barra degli strumenti); `ask_page` risponde a una domanda dal testo
  della pagina, `browse_goal` dice se una missione su un sito è arrivata. Leggono la pagina con il motore della
  navigazione, quindi dovrebbero funzionare anche nelle pagine che mostrano le app, ma sono stati provati solo in Safari:
  su Wikipedia con `gpt-oss-120b` una pagina si è letta in circa 0,2 secondi, un passo del modello è durato 1-4 secondi,
  `ask_page` circa 6 secondi, `browse_goal` circa 10. Un campo di testo cliccato con `click` prende il fuoco, anche quando
  è stato letto con `read_screen`: anche questo è stato controllato solo in Safari.

### Accendere l'assistente

Come su Windows, all'inizio l'assistente è spento: Grillo è solo un lettore di schermo, senza il microfono e senza un
servizio di intelligenza artificiale. Per accenderlo:

- nella procedura guidata del primo avvio, o più tardi con Grillo + N, «Procedura guidata»: nella pagina «L'assistente»
  scrivi la chiave del tuo servizio e seleziona «Usa anche l'assistente»;
- oppure nelle impostazioni (Grillo + N, «Impostazioni»): «Avvia l'assistente» in Generale, e la chiave in Motori
  dell'assistente.

Non serve riavviare Grillo. La prima volta l'assistente non parte subito: prima va scaricato Whisper, il modello che
capisce la voce. Chi usava già Grillo su questo Mac fino alla versione 0.2.22, e non ha mai toccato questa impostazione,
ritrova l'assistente acceso.

### I comandi della shell

Al posto di PowerShell, sul Mac c'è la shell (zsh): ogni comando chiede prima, e gira in un recinto di macOS. Che cosa il
recinto ferma, e che cosa no, è in [assistente.md](assistente.md#i-comandi-della-shell-sul-mac).

## Che cosa fa il lettore

Dice l'elemento che ha il fuoco, che cosa cambia dopo un tasto, il testo al cursore, i menu e gli avvisi delle app, con la
maggior parte dei comandi della [guida del lettore](lettore.md); quelli che non funzionano sono
[elencati sotto](#non-ancora-nel-lettore-del-mac). Il tasto Grillo è Blocco maiuscole. Mentre il lettore gira VoiceOver è
spento: Grillo lo spegne all'avvio e lo riaccende quando si chiude, se era acceso. Grillo + F5 passa il Mac a VoiceOver, e
viceversa.

**Le finestre che mostrano solo pixel** (un desktop remoto, una macchina virtuale, un programma disegnato a mano) si
leggono con l'OCR di Apple (Vision), sul Mac e senza modello: Grillo + Maiuscolo + B ne legge il testo, Grillo +
Maiuscolo + R trasforma la finestra in un elenco di testi, icone e caselle da percorrere con le frecce e cliccare con
Invio (Maiuscolo + Invio doppio clic, Control + Invio clic destro, come Control + clic sul Mac; anche Maiuscolo + F10, che
su una tastiera Apple vuole Fn, perché F10 da solo toglie l'audio al Mac), e Grillo + B va da solo ai pixel quando una
finestra non espone quasi testo. Serve il permesso di Registrazione schermo: senza, Grillo dice dove darlo. Misurato su un
Mac con chip Apple: il primo testo dopo circa 0,5-0,8 secondi, la revisione pronta in circa mezzo secondo.

**Le pagine web** si leggono in Safari, Chrome e Firefox. Edge è trattato come Chrome, ma non è stato provato.

- In modalità di navigazione i tasti sono [quelli di Windows](lettore.md): H il titolo seguente, K il collegamento
  seguente, F il campo seguente, T la tabella seguente, con Maiuscolo all'indietro; le frecce su e giù si spostano di un
  elemento; Invio o Spazio attivano. Il rotore ha titoli, collegamenti, campi, pulsanti, punti di riferimento, caratteri e
  parole.
- Le frecce destra e sinistra leggono il testo dell'elemento un carattere alla volta, **Opzione** + destra e sinistra una
  parola alla volta (Control + frecce sul Mac cambia scrivania). Alla fine del testo si passa all'elemento seguente che ha
  testo. Grillo + K, Grillo + Maiuscolo + K e Grillo + L leggono lì la parola, il carattere e il testo. Maiuscolo con le
  frecce, e Maiuscolo + Opzione, restano al browser, per selezionare.
- In un campo di testo le lettere vanno al campo. Esc torna alla navigazione, Grillo + Spazio cambia modalità a mano.
- In un campo password macOS tiene i tasti per sé, in ogni app: Grillo lo dice, e i suoi comandi non funzionano finché non
  lasci il campo con Tab. In una pagina F ed E ti portano solo al campo, così le lettere non vi vengono mai scritte: Invio
  ci mette il fuoco.
- Nelle tabelle **Control + Opzione + frecce** si spostano di una cella. Quando cambia la colonna senti prima la sua
  intestazione.
- Le parti di una pagina che cambiano da sole (regioni dal vivo: un avviso, un messaggio nuovo in una chat) si leggono
  quando cambiano: solo quello che è nuovo, dovunque sia. Quelle urgenti interrompono quello che si sta dicendo.
- Le lettere sono di Grillo solo con il fuoco nella pagina: nella barra degli indirizzi, in un menu e in un'altra app fanno
  quello che fanno sempre.
- L'inizio della pagina si legge per primo, quindi i tasti funzionano prima che il resto ci sia: dopo circa 0,1 secondi su
  una pagina di GitHub, mezzo secondo su una pagina di Wikipedia di 27.000 elementi.

### Pagine web nelle app

Molte app del Mac mostrano una pagina web nella loro finestra: un messaggio in Mail, le chat di Teams, Slack, Discord e
WhatsApp, le pagine di Notion, le anteprime di VS Code. Quando il fuoco è in una pagina così, la navigazione funziona come
in un browser, con gli stessi tasti.

- Nei campi scrivi: le lettere vanno all'app.
- Le parti che funzionano con i loro tasti restano all'app: elenchi, alberi, schede, menu, griglie e barre degli
  strumenti, e tutto quello che la pagina dichiara «applicazione». Lì lettere e frecce fanno quello che vuole l'app, come
  in NVDA. Fuori dalla pagina (la barra laterale di Mail, l'elenco dei messaggi) il lettore è quello di sempre.
- In modalità di scrittura **Esc va all'app**: chiude una discussione, un menu, il selettore delle emoji. Grillo + Spazio
  torna alla navigazione. Nei browser Esc resta di Grillo.
- **Grillo + Spazio** nella pagina di un'app la mette in modalità di scrittura, e Grillo se lo ricorda per quell'app finché
  è acceso, fino a un altro Grillo + Spazio: in un'app dove la navigazione dà fastidio la spegni una volta.
- **Thunderbird** disegna tutta la sua finestra come una pagina, ma per Grillo è una pagina solo il testo di un
  messaggio: nelle cartelle, nell'elenco e dove scrivi i tasti sono di Thunderbird. Lo sono anche in un documento che
  Grillo non riconosce.
- Le app Electron (Teams, Slack, Discord, VS Code) mostrano la loro accessibilità solo se richiesta: Grillo la chiede.

### Altri comandi del lettore del Mac

- **Terminale**: Grillo legge da solo quello che i comandi scrivono, come nella
  [console di Windows](lettore.md#prompt-dei-comandi-e-terminale).
- **La barra di stato** (Grillo + Fine): le app del Mac non hanno una barra di stato loro, quindi Grillo legge i testi in
  fondo alla finestra, da sinistra a destra, come li mostra il Finder con Vista › Mostra barra di stato. Se non ce ne sono,
  «Nessuna barra di stato».
- **I grafici di Monitoraggio Attività** (Grillo + Maiuscolo + G): punto per punto, come quelli di Gestione attività su
  Windows; vedi [l'esplorazione dei grafici](lettore.md#tasti-senza-il-tasto-grillo).
- **Dare un nome a un elemento** (Grillo + E, Grillo + Maiuscolo + E) funziona anche quando l'app non gli dà un
  identificatore: Grillo lo riconosce dall'app, dal tipo e dal posto nella finestra. `labels.json` è lo stesso di Windows.
- **Segnalare un problema** (Grillo + Maiuscolo + N, due volte di seguito per registrare; anche nel menu di Grillo), come
  su Windows: vedi [la guida del lettore](lettore.md), «App che il lettore non legge». Il file va sulla Scrivania e negli
  appunti, e Comando + V lo allega a una chat. Lo prepara un processo a parte, che ha i permessi dell'app Grillo, o del
  programma da cui avvii il codice sorgente: senza Accessibilità il file lo dice, e la finestra non viene letta.
- **I suggerimenti sotto un campo**: nella barra degli indirizzi di Safari e nei campi di ricerca delle pagine, le frecce
  su e giù dicono il suggerimento scelto mentre il fuoco resta nel campo. Dove le frecce portano il fuoco fuori dal
  campo, come in Impostazioni di Sistema, senti dove è andato. Gli elenchi che una pagina fa con `<datalist>` in Safari
  non dicono niente: Safari non fa sapere quale è scelto.
- **Le operazioni lunghe**: le percentuali di una copia o di un'installazione, com'è finita e dov'è il fuoco, con le
  frasi e l'impostazione della [guida del lettore](lettore.md). In una finestra con troppi elementi da percorrere, una
  barra che il programma rifà durante l'operazione può essere detta scomparsa mentre l'operazione continua.
- **I programmi senza un supporto loro** (Grillo + Maiuscolo + P, Grillo + P, e quello che Grillo dice da sé dopo un
  tasto): come nella [guida del lettore](lettore.md). Da sé Grillo osserva i testi brevi e i campi fuori da elenchi,
  tabelle, pagine e barre degli strumenti.
- **Il rotore sul trackpad** (Grillo + Maiuscolo + T): i gesti della [guida del lettore](lettore.md#rotore), con il
  trackpad integrato o un Magic Trackpad. Grillo legge le dita da sé: non serve né si cambia nessuna impostazione del
  trackpad. Mentre è acceso il puntatore sta fermo e non clicca; Esc o Grillo + Maiuscolo + T lo liberano subito, e se
  Grillo cade lo libera macOS. I gesti con tre e quattro dita restano a macOS.
- **Programmi Java (Swing)** ([grillo/mac/java.py](../../grillo/mac/java.py)): Java parla al Mac da sé, non c'è niente da
  accendere. Si leggono campi, caselle, pulsanti di opzione, caselle combinate (anche aperte), schede ed elenchi con la
  posizione, alberi (espanso o compresso), il messaggio dei dialoghi e i menu dentro la finestra.
  - In una tabella su e giù leggono la riga; destra e sinistra la cella, con il titolo della colonna.
  - Di un messaggio molto lungo in un dialogo si leggono l'inizio e l'ultima riga, la domanda.
  - Che cosa Java non dice: se un campo è bloccato (lì Grillo non dice «sola lettura»), la spunta di una voce di menu, la
    posizione di una voce in un albero. Un pulsante che resta premuto è detto casella di controllo.
  - Un elenco con migliaia di voci è lento già in Java: tenendo premuta la freccia la voce può restare indietro di
    qualche secondo.
  - Provato con Java 25 su macOS 15 con una finestra di prova. Non provati: le versioni di Java più vecchie, IntelliJ e
    altri programmi grandi, JavaFX e SWT (Eclipse), che disegnano le finestre in un altro modo.

### Le barre braille sul Mac

Funzionano come nella [guida del lettore](lettore.md#barra-braille): gli stessi tasti, le stesse tabelle e le stesse
impostazioni, e niente da configurare per una barra dello standard HID. **Nessuna barra vera è stata ancora provata su un
Mac**: le prove sono automatiche, con barre finte. Che cosa cambia rispetto a Windows:

- **Con il Bluetooth** abbina la barra una volta in Impostazioni di Sistema › Bluetooth. Una barra con il protocollo del
  produttore si riconosce dal nome della sua porta, che macOS ricava dal nome della barra. Se Grillo non la trova, scegli
  «Tipo di barra» e scrivi la porta in «Porta della barra»: comincia con `/dev/cu.`, per esempio `/dev/cu.OrbitReader20`.
- **VoiceOver** prende la barra per sé. Grillo + F5 la lascia a VoiceOver insieme alla voce, e la riprende quando torni. Se
  VoiceOver la tiene in un altro momento, Grillo dice che la barra è usata da un altro programma e la prende appena è
  libera.
- **Una barra con una tastiera** per macOS è un dispositivo solo. Grillo scrive e legge soltanto la parte braille: quello
  che si scrive sulla sua tastiera va alle app, e mai nei diari di Grillo.
- **Se macOS non lascia aprire la barra a Grillo**, Grillo lo dice una volta, con il posto del permesso: Impostazioni di
  Sistema › Privacy e sicurezza › Monitoraggio input.
- **BRLTTY**: Grillo cerca il suo socket locale (`BrlAPI`) nelle cartelle di una compilazione a mano, di MacPorts e di
  Homebrew, poi sulla porta 4101. BRLTTY non ha un installatore per il Mac, e Grillo non è stato provato con uno vero.
- **Grassetto, corsivo e sottolineato** sui punti 7 e 8 («Formattazione sui punti 7 e 8») sono stati letti da TextEdit e
  Safari; un'app che non li dichiara mostra testo semplice.
- La libreria liblouis è in `nativo/liblouis/liblouis.dylib`, per chip Apple e Intel, ed è nel pacchetto dell'app con le
  tabelle; la metà per chip Apple non è ancora stata eseguita.

### Non ancora nel lettore del Mac

- Con il solo `--reader` (non Grillo intero): i tasti che hanno bisogno dell'assistente o dell'icona (Grillo + V, H, Esc,
  N, Maiuscolo + N, D, Maiuscolo + D, R, G), e Grillo + 1 dice i comandi a voce invece di aprire la finestra.
- Gli avvisi che un programma manda alla barra di NVDA o JAWS: quei lettori ci sono solo su Windows.

Quello che il lettore fa per singoli programmi di Windows sul Mac non c'è, per scelta: quei programmi, o il modo in cui
parlano a un lettore di schermo, sono solo di Windows.
I programmi Java si leggono anche qui, senza ponte: vedi sopra. Audacity (3.7.9) ha il suo supporto anche qui: che cosa
ha fatto un taglio, un incolla o uno spostamento, e la posizione con Grillo + P.

LibreOffice si legge anche sul Mac, attraverso l'accessibilità di macOS: quello che si sente in Writer e Calc è nella
[guida del lettore](lettore.md#libreoffice).

In Grillo intero i tasti che interrogano il modello dell'assistente sono stati provati su un Mac (macOS 15) con un
servizio compatibile con OpenAI: il riassunto (Grillo + R) e la risposta a una domanda scritta (Grillo + G) con
`gpt-oss-120b`, il riassunto in circa 4 secondi. Descrivere lo schermo (Grillo + D) e un'immagine (Grillo + Maiuscolo + D)
richiede il permesso di Registrazione schermo: senza, Grillo dice dove darlo e non manda niente al modello. Il modello che
vede le immagini è stato `gemini-3.1-flash-lite` (una risposta in circa 6 secondi; `gemini-2.5-flash-lite` non è più
offerto); la descrizione di una finestra vera non è ancora stata provata, perché il Mac della prova non aveva il permesso
di Registrazione schermo.

La conversazione a mani libere (l'impostazione «Grillo+V apre una conversazione», spenta di partenza) è nuova e non ancora
provata sul Mac dai tester; vedi [la conversazione](assistente.md#la-conversazione).

Parlare all'assistente (Grillo + V) funziona: è stato provato su un Mac con chip Apple con `gemini-3.5-flash-lite`
(`gpt-oss-120b` aveva raggiunto il limite giornaliero), e la conversazione tiene il contesto da una domanda all'altra.
Whisper `small` gira sul processore: circa 1-2,3 secondi per 2-3 secondi di parlato. Ha capito male le frasi brevi, 2 su 4.

## Dal codice sorgente (per chi sviluppa)

Dal codice sorgente Grillo si aggiorna con `git pull`: Grillo più U lo dice.

### Avviarlo

Python 3.12 e le librerie di `requirements-mac.txt`, poi Grillo da Terminale:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements-mac.txt
.venv/bin/python -m grillo
```

È l'avvio normale: il lettore di schermo parla entro un paio di secondi, poi compare l'icona nella barra dei menu (Grillo
non ha un'icona nel Dock). L'assistente è spento finché non lo [accendi](#accendere-lassistente). Gira un solo Grillo alla volta. Control C in Terminale, oppure Grillo + Q,
oppure «Esci da Grillo» nel menu, chiudono tutto: Blocco maiuscole torna com'era, e così VoiceOver, con due eccezioni. Se
il Mac è stato passato a VoiceOver con Grillo + F5, o se Grillo ha rinunciato a riavviare un lettore che continuava a
chiudersi, VoiceOver resta acceso dopo la chiusura di Grillo, anche se era spento quando Grillo è partito: spegnerlo
lascerebbe il Mac muto.

- La prima volta si apre da sola la **procedura guidata**: la voce, la velocità, il servizio e la chiave dell'assistente,
  il microfono. Grillo + N, «Procedura guidata», la riapre. Se vuoi solo il lettore di schermo, lascia deselezionata
  «Usa anche l'assistente».
- **La voce**: Piper, se la sua voce è sul disco, oppure una delle **voci Apple** della lingua di Grillo (Alice, Federica,
  Luca…). Si sceglie nella procedura guidata o nelle impostazioni, Voce del lettore.
- **Voci e modelli**: Grillo scarica quello che serve alle tue impostazioni solo quando lo chiedi, come su Windows: alla
  fine della prima procedura guidata se la casella dell'assistente è selezionata, dopo un cambio nelle impostazioni che ne
  ha bisogno (prima dice quanti megabyte), o con «Scarica i modelli mancanti…» nel menu di Grillo. Lavora in sottofondo e
  dice quando è pronto. Se manca qualcosa e non l'hai chiesto, Grillo lo dice una volta sola. I particolari sono in
  [assistente.md](assistente.md#i-modelli-dellassistente).
- `python -m grillo --settings` apre le impostazioni: nel Grillo che gira, o da sole se Grillo è chiuso.
- Grillo + N apre il menu di Grillo, Grillo + 1 la finestra dei comandi, Grillo + U dice che sul Mac Grillo si aggiorna dal
  codice sorgente.
- Se il lettore di schermo si chiude per errore, VoiceOver parla subito e Grillo riavvia il lettore (dopo qualche secondo
  spegne VoiceOver). Se continua a chiudersi, la voce di sistema lo dice e VoiceOver resta acceso: Grillo lo accende se non
  gira, anche se era spento quando Grillo è partito. Se il Mac era stato passato a VoiceOver con Grillo + F5, resta così.
- Un difetto noto: dopo il riavvio del lettore di schermo il primo Grillo + F5 può andare perso. Se non succede niente,
  premilo di nuovo.

Per lo sviluppo, `--console` e `--overlay` avviano solo l'assistente, con la console o la scheda di vetro, e `--reader`
solo il lettore di schermo, che non ha bisogno di chiave API. La chiave API e i modelli si impostano come su Windows (nelle
impostazioni, o in `.env`, vedi [configurazione.md](configurazione.md)).

### Permessi da Terminale

macOS dà i permessi al programma da cui avvii Grillo (Terminale), non a Python. La prima volta, in **Impostazioni di
Sistema › Privacy e sicurezza**:

- **Accessibilità**: per leggere le finestre e premere tasti. Senza, l'assistente parla ma non agisce, e il lettore non può
  leggere.
- **Monitoraggio input**: per il lettore, per sentire i tasti.
- **Registrazione schermo**: per `look_at_screen`, il testo letto dai pixel (Grillo + Maiuscolo + B), la revisione dello
  schermo (Grillo + Maiuscolo + R) e le descrizioni del modello (Grillo + D, Grillo + Maiuscolo + D).
- **Microfono**: lo chiede macOS la prima volta che Grillo ascolta.

All'avvio Grillo dice quale manca e apre la sua pagina. Dopo averlo attivato, riavvia Grillo.

## Come è fatto

`grillo/desktop.py` dà agli strumenti le stesse chiamate per le finestre sui due sistemi. In `grillo/mac/` c'è quello che è
solo del Mac: `ax.py` (finestre e controlli con AXUIElement, gli stessi tipi di controllo di UI Automation), `keyboard.py`
(tasti, testo e clic con gli eventi Quartz), `system.py` (app, volume, blocco, spegnimento, Spotlight) e `permissions.py`.
Per il lettore: `events.py` (il fuoco, il testo e le notifiche dell'app davanti), `keys.py` (il tasto Grillo e i tasti
sentiti), `diagnosis.py` e `report.py` (la parte Mac di «Segnala un problema»), `web.py` (le pagine web) e `vision_ocr.py` (l'OCR di Apple, che legge l'immagine a piena risoluzione Retina e
risponde in punti). Su Windows non cambia niente: strumenti e lettore chiamano sempre le stesse funzioni di Windows.

Grillo intero è fatto degli stessi quattro processi di Windows (`supervisor.py`, il nucleo, l'interfaccia, l'assistente),
collegati dallo stesso canale (`channel.py`): sul Mac un socket Unix in una cartella che può aprire solo l'utente, con la
stessa chiave casuale. L'istanza unica è un blocco su `grillo.lock` nella cartella dei dati. Il supervisore tiene a mente
se VoiceOver era acceso quando Grillo è partito e lo dà a ogni nucleo che avvia (`GRILLO_VOICEOVER_AT_START`,
`GRILLO_HANDED_OVER`); dopo una caduta avvia il nucleo nuovo solo quando il guardiano di quello vecchio ha rimesso a posto
Blocco maiuscole e VoiceOver, anche quando il vecchio è caduto prima di essere pronto (il guardiano si trova dalla sua riga
di comando). Un nucleo chiuso per ripartire (un'impostazione del lettore, Fine nella procedura guidata) non riaccende
VoiceOver: quello nuovo lo spegnerebbe di nuovo, e intanto parlerebbero due voci.

L'app è `Grillo.app` (`mac/launcher.c`), un piccolo programma che avvia il Python nella cartella di Grillo e resta acceso
quanto lui, così macOS dà i permessi all'app. È descritta negli [aggiornamenti](aggiornamenti.md#il-mac-installato-come-app),
nella [pubblicazione di una release](../releasing.md#the-mac-files) e nei
[contratti di compatibilità](../compat-contracts.md#17-grillo-installed-as-a-mac-app), questi due in inglese.

Le prove che richiedono macOS (`tests/test_mac_*.py` e alcune altre) su Windows si saltano.
