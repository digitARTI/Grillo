# Le app di sistema di Windows con Grillo — 14 dicembre 2026

Dove: **elitedesk**, Windows 10 Pro 22H2 in italiano, sessione di adminmatto, utente con UAC (come quasi tutti a casa).
Codice: il giro è stato fatto sul ramo `web-missions` (`52ea06b`, 0.2.2 più le missioni web); le correzioni sono
state poi riportate sul ramo `app-sistema`, partito da main alla 0.2.4 (`04b4c15`), e riprovate lì.
Strumento: `tools/bench_system_apps.py`, nuovo. Il lettore vero (`Reader` con `also_injected=True`), muto, e i tasti
mandati come da tastiera. Il banco gira da Python, dai sorgenti: **senza uiAccess**, come Grillo usato senza
installarlo per tutti gli utenti.

**macOS:** Grillo funziona solo su Windows. Non contiene codice per macOS (né AXUIElement né pyobjc), quindi
sul Mac non c'era niente da provare. Se un giorno servirà un Grillo per Mac, sarà un progetto a parte.

## Come è fatta la prova

Per ogni app il banco fa queste cose:

1. Apre l'app.
2. Chiede il titolo (Grillo+T) e il focus (Grillo+Tab).
3. Si muove con Tab. Usa le frecce solo su elenchi, alberi e documenti: mai su caselle combinate, cursori o
   pulsanti di opzione, dove una freccia cambia un'impostazione.
4. Legge la finestra intera (Grillo+B).
5. Fa quello che fa l'assistente: legge i controlli (`read_screen`) e fa clic su un controllo innocuo, cioè
   una scheda o una voce d'elenco.

Alcune app ricevono anche del testo scritto: Blocco note, WordPad, Esegui, la ricerca, le console. Il banco non
preme mai Invio o Spazio su un controllo, e ogni finestra viene chiusa con WM_CLOSE, che nei dialoghi vale come
Annulla. Per ogni passo il rapporto JSON registra tutto quello che è stato detto e chi aveva il focus.

Le app sono 53: 18 programmi Win32 classici, 8 voci del Pannello di controllo, 6 console MMC, 14 app moderne
(UWP e WinUI) e 7 parti della shell (Start, ricerca, Win+X, centro notifiche, barra delle applicazioni, area di
notifica, Alt+Tab).

## Dopo le correzioni (giro completo delle 16)

Dopo le correzioni descritte nella tabella più sotto il giro completo è stato rifatto su elitedesk. Le app con
dati validi sono 49 (Sveglie, Registratore vocale, Groove e Posta non sono comparse in tempo). Rispetto al giro
del mattino i passi riusciti passano da 392 su 446 a 429 su 485 (alcune app hanno un passo in più,
«apertura»), e **nessun passo che prima riusciva ora fallisce**. Restano muti, come previsto, i passi dentro le
cinque finestre da amministratore, dove ora però Grillo dice all'apertura perché non può leggerle.

Un caso resta aperto: nel giro completo la Tastiera su schermo, aperta subito dopo un'altra finestra protetta
(Registrazione azioni utente), non ha avuto l'avviso. Non prende mai il focus, e il lettore è rimasto sulla
finestra di prima. Aperta da sola l'avviso c'è.

Prove automatiche: sul Mac 698 riuscite (le altre saltate perché servono Windows); su elitedesk 1419 riuscite e
una fallita, `test_page.py::test_a_partial_page_says_it_is_still_being_read`, che fallisce anche sul codice di
partenza (`52ea06b`) e riguarda le missioni web, non queste modifiche.

## Prova con Grillo installato (0.2.4, uiAccess)

Il 14 dicembre alle 16:34 Grillo 0.2.4 (`Grillo-Setup-0.2.4-unsigned.exe`, SHA-256 uguale a quello della release) è
stato installato su elitedesk per tutti gli utenti, in silenzio (`/VERYSILENT /SUPPRESSMSGBOXES /NORESTART
/ALLUSERS`). L'installatore ha creato il certificato locale e firmato `grillo_lettore.exe` (firma valida). Grillo
è stato avviato nella sessione di adminmatto come utente normale, e il nucleo è partito dal lanciatore uiAccess.

Poi un processo da amministratore ha aperto Gestione attività e Proprietà del sistema e ha mandato Tab e frecce:
un processo normale non può mandare tasti a una finestra da amministratore. Il registro del lettore mostra che
Grillo segue il focus dentro le due finestre, con nome e ruolo:

- Gestione attività: «Elenco elementi, griglia», «Nome In ordine crescente, intestazione», «Meno dettagli,
  pulsante», «Controllo scheda, schede», «Processo: Esplora risorse, compresso», «Processo: Flow, compresso»;
- Proprietà del sistema: «Impostazioni..., pulsante», «Variabili d'ambiente..., pulsante», «OK, pulsante»,
  «Protezione sistema, scheda, selezionato».

Non è stato provato che Grillo senta i suoi comandi (Grillo+T, Grillo+Tab) dentro queste finestre: i tasti mandati
da un programma Grillo li ignora, quindi serve una tastiera vera (prova a mano, come già scritto nel piano di
uiAccess). Dopo la prova Grillo è stato fermato e disinstallato, e i resti sono stati tolti: certificato, attività
pianificate, cartelle dei dati di adminmatto e l'`unins000.exe` rimasto in Programmi.

## In sintesi (giro del mattino, prima delle correzioni)

- **Le app di tutti i giorni funzionano bene.** Su 46 app provate con dati validi, in 38 ogni Tab e ogni freccia
  ha detto qualcosa di sensato, con nome e ruolo. Vanno bene:
  - Blocco note (menu compresi, «1 di 13»);
  - Esplora file e le Proprietà di un file;
  - Esegui, Pannello di controllo, Programmi e funzionalità;
  - Audio, Mouse, Data e ora, Area geografica;
  - Servizi, Utilità di pianificazione, Informazioni di sistema, Mappa caratteri, Desktop remoto;
  - Calcolatrice, Impostazioni (tre pagine), Foto, Store, Mappe, Film e TV;
  - Start, ricerca, Win+X, Alt+Tab, barra delle applicazioni.
- **Il problema più grave sono le finestre da amministratore** (senza uiAccess: vedi la prova con Grillo installato). Gestione attività, Monitoraggio risorse,
  Proprietà del sistema, Tastiera su schermo e Registrazione azioni utente girano con privilegi alti (o con
  uiAccess). Quando una di queste è in primo piano, Grillo non riceve **nessun tasto**: né dal gancio della
  tastiera né dal raw input (i contatori restano fermi). Il lettore è sordo e muto, e non dice nemmeno perché.
  Gestione attività si apre da amministratore senza chiedere niente, quindi lo incontra chiunque.
- **Il lettore può bloccarsi su una console MMC.** In un giro il lettore è rimasto fermo per 20 minuti dentro
  `events._col_focus` (`GetFocusedElementBuildCache`), subito dopo la chiusura dell'Utilità di pianificazione
  e l'apertura di Gestione computer. Intanto la coda dei lavori è cresciuta da 23 a 565. Il limite di 5 s di UI
  Automation non è servito. Nel Grillo completo il supervisore se ne accorge dal battito mancante e lo riavvia
  dopo 30 s, quindi per l'utente sono circa mezzo minuto di silenzio e un riavvio. Il caso non si è ripetuto in
  due prove mirate: è intermittente.
- **Console (Prompt dei comandi e PowerShell):** dopo `echo grillo` e Invio, l'uscita **non viene letta**.
  La causa è verificata con una sonda. Su Windows 10 la console classica restituisce un intervallo visibile per
  ogni riga (30), e `ConsoleModule._read_screen` legge solo il primo (`GetVisibleRanges().GetElement(0)`). Vede
  quindi solo «Microsoft Windows [Versione…]» e non trova mai righe nuove. Gli eventi TextChanged invece
  arrivano. Con Grillo+B l'uscita si sente.

## Problemi trovati, in ordine di gravità, e cosa è stato corretto

| # | Dove | Cosa succedeva | Gravità | Stato |
|---|---|---|---|---|
| 1 | Gestione attività, Monitoraggio risorse, Proprietà del sistema (elevate); Tastiera su schermo, Registrazione azioni utente (uiAccess) | Senza uiAccess nessun tasto arriva a Grillo, che quindi non diceva niente. Windows (UIPI) blocca sia il gancio sia il raw input | **alta** | **Risolto da uiAccess, con un avviso per chi non ce l'ha.** Con Grillo 0.2.4 installato per tutti gli utenti (lanciatore `grillo_lettore.exe` con uiAccess, PR #50) Grillo legge queste finestre: vedi «Prova con Grillo installato». Senza uiAccess (Grillo dai sorgenti, installazione per utente, account standard) all'arrivo della finestra Grillo dice una volta per programma «Gestione attività: finestra da amministratore. Qui Grillo non sente i tasti e non può leggerla; Alt+Tab per uscire.» (`key_guard.protected`, che tace se Grillo ha uiAccess o è amministratore) |
| 2 | MMC (Gestione computer dopo la chiusura dell'Utilità di pianificazione) | La chiamata `GetFocusedElementBuildCache` sul thread del lettore non tornava più. Il lettore restava muto finché il supervisore non lo riavviava | **alta**, intermittente | **Corretto.** Le domande sul focus (`focus_now`, `focus_element`, `suggestion`) vanno su un thread a parte con un tetto di 3 s (`events._Asker`). Se l'app non risponde il thread viene abbandonato e la domanda dopo va su un thread nuovo; il lettore continua a sentire i tasti e a parlare |
| 3 | Prompt dei comandi, PowerShell (console classica di Windows 10) | L'uscita di un comando non veniva letta da sola: `_read_screen` leggeva solo il primo dei 30 intervalli visibili | **alta** per chi usa la console | **Corretto** (`console.visible_screen`): unisce un intervallo per riga. Dal vivo: dopo `echo grillo` e Invio si sente «grillo» e poi il prompt |
| 4 | Servizi, Visualizzatore eventi, Microsoft Store | Grillo+B sembrava dire solo il titolo | media | **Era quasi tutto il banco.** Grillo+B legge tutto (141 frasi in Servizi, 44 nel Visualizzatore eventi, 54 nello Store), ma nelle console MMC ci mette 3–5 s, e il banco smetteva di ascoltare dopo il titolo. Ora, se la lettura passa 1,5 s, Grillo dice «Leggo la finestra», così il silenzio non sembra la fine. Il banco aspetta il contenuto |
| 5 | Assistente, `click` su una voce d'elenco | `_click` provava prima Invoke, che su una voce equivale al doppio clic: in Servizi ha aperto le Proprietà | media | **Corretto.** Su voci, righe e schede `_click` prova prima Select, come un clic del mouse. Dal vivo in Servizi la voce viene selezionata e le Proprietà non si aprono |
| 6 | Assistente, `read_screen` su dialoghi piccoli (dxdiag, avviso di Gestione dispositivi, Cattura e annota, Suggerimenti) | Con 6 controlli o meno, `_needs_ocr` passava ai pixel anche se UI Automation aveva letto tutto | media | **Corretto.** Se UI Automation ha dato almeno una frase della finestra (un testo o un pulsante di tre parole o più, esclusa la barra del titolo) non si passa ai pixel. Quando si passa ai pixel il modello non legge più «Remote window», ma che UI Automation mostra poco |
| 7 | Ricerca di Windows (Win+S) | Con le frecce sui risultati il lettore ripeteva il testo della casella | media | **Corretto.** Su Su e Giù in un campo che controlla un elenco (`ControllerFor`) Grillo dice il risultato selezionato: «calcolatrice ip, Sito Web, …, 2 di 5» |
| 8 | Mixer volume | Il pulsante «Disattiva audio» era annunciato come «barra degli strumenti» | media | **Corretto.** In una barra degli strumenti con un solo pulsante il focus è il pulsante. Lo stato sta nel nome, che Windows cambia in «Riattiva audio…» quando l'audio è disattivato. Resta il primo cursore senza nome: Windows non gliene dà uno |
| 9 | Menu Win+X | All'apertura diceva «pannello» | bassa | **Corretto**: dice «Menu Win+X». `read_screen` vede ancora poco, perché le voci stanno in un'altra finestra |
| 10 | Editor del Registro | L'elenco dei valori vuoto diceva solo «elenco» | bassa | **Corretto**: «elenco, vuoto». Vale per elenchi, griglie e alberi senza voci |
| 11 | Pronuncia | «HKEY_CLASSES_ROOT» diventava «acca cappa e ipsilon CLASSES erre o o ti» | bassa | **Corretto in parte.** In un nome tutto in maiuscolo fatto di parole le parole corte non si compitano più: «HKEY CLASSES ROOT». «cmd.exe» detto «ci emme di punto e ics e» è una scelta del modulo dei nomi di file (le estensioni si compitano apposta), e resta così |
| 12 | Proprietà del mouse | Il cursore della velocità si chiama «Max» | bassa, viene da Windows | Non toccato |

Comportamenti di Windows, non di Grillo:

- in Paint e nel Centro notifiche Tab o le frecce non spostano il focus;
- nella scheda «Riproduzione» di Audio le frecce non cambiano scheda (ci vogliono Ctrl+Tab o Sinistra/Destra);
- nel primo avvio di Posta il dialogo del consenso non prende il focus.

Non provate: Sveglie e orologio, Registratore vocale e Groove, perché in tempo non è apparsa nessuna finestra
(al primo avvio sono lente o hanno una procedura guidata).

## Difetti del banco trovati e corretti strada facendo

Li scrivo perché valgono anche per gli altri banchi:

- **`Speaker.spoken` tiene al massimo 500 frasi.** Con più di 500 frasi, contare quelle nuove con
  `len(voice.spoken)` dà sempre zero, e il lettore sembra muto. Per ore questo è sembrato un lettore che si
  ammutoliva dopo 9 minuti. Il nuovo banco usa una coda senza limite. Anche `tools/bench_reader_app.py` conta
  allo stesso modo: oggi le sue prove sono corte, ma con più prove il problema si presenterà anche lì.
- **Frecce, Inizio e Fine vanno mandati come tasti estesi.** Con `keybd_event` senza il flag esteso arrivano
  come tastierino numerico: con Bloc Num acceso, nella ricerca di Start la freccia giù scriveva «2».
- **I programmi che chiedono i privilegi di amministratore non si avviano da Python.** MMC e regedit danno
  l'errore 740: servono `__COMPAT_LAYER=RunAsInvoker` (aprono l'app come la vedrebbe un utente normale) o
  `ShellExecute`.
- **Grillo+B va ascoltato fino in fondo.** Il titolo arriva subito, il contenuto anche 3–5 s dopo (console
  MMC). Il banco smetteva di ascoltare alla prima frase, e Servizi, Visualizzatore eventi e Store sembravano
  letti a metà. Ora aspetta almeno tre frasi.
- **Va registrato anche quello che si dice all'apertura.** Il nuovo passo «apertura» raccoglie quello che il
  lettore dice mentre l'app si apre: è lì che arriva l'avviso delle finestre da amministratore.
- **Una finestra da amministratore o «sempre in primo piano» rimasta aperta rovina tutte le app che vengono
  dopo.** Un programma normale non la può chiudere: queste app vanno in fondo al giro.

## I file

- Banco: `tools/bench_system_apps.py`, che crea il rapporto con `--report FILE`.
- Rapporti grezzi su elitedesk: `C:\Tests\grillo\rapporto-parte1.json` … `parte3.json` e
  `C:\Tests\grillo\app-sistema-out\rapporto.json`.
