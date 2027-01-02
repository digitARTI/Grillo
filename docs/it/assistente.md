# L'assistente e l'applicazione intera

Come lavorano insieme lettore, assistente e interfaccia, e che cosa sa fare l'assistente. Torna al [README](../../README.it.md).

## Grillo intero

```
.venv\Scripts\python -m grillo
```

Il supervisore avvia il lettore, l'interfaccia e, quando il lettore è pronto, l'assistente. Se
uno cade lo riavvia, al massimo 3 volte in 5 minuti: un processo caduto torna in meno di mezzo
secondo. Il lettore lo dice. Se cade il supervisore, gli altri si chiudono.

Tasti, sempre con il tasto Grillo (Ins o Bloc Maiusc) tenuto premuto:

- **Grillo+V, tenuto**: parla all'assistente finché lo tieni (suono quando ascolta e quando pensa). Con l'impostazione
  «Grillo+V apre una conversazione» si preme una volta: vedi [la conversazione](#la-conversazione)
- **Grillo+G**: domanda scritta all'assistente, che può anche agire
- **Grillo+D, Grillo+R**: descrive o riassume la schermata (il lettore raccoglie, l'assistente chiede al modello)
- **Grillo+H**: ridice l'ultima risposta
- **Grillo+U**: controlla se c'è una versione nuova di Grillo e la installa (vedi [aggiornamenti](aggiornamenti.md))
- **Grillo+Esc**: ferma il lavoro dell'assistente: subito mentre il modello risponde, altrimenti quando è finita
  l'azione in corso
- **Grillo+N**: il menu di Grillo: impostazioni, comandi, dizionario, cronologia, overlay, diagnostica
- **Grillo+Q due volte**: chiude Grillo
- **Control, o qualsiasi tasto**: zittisce lettura e risposta

- **Una voce sola.** Le risposte dell'assistente suonano dal nucleo, su un canale a parte. Se il
  lettore deve dire qualcosa (un focus, una notifica), la risposta si ferma e poi riprende. Un
  tasto dell'utente la zittisce, e Grillo+H la ripete.
- **Conferme a voce.** Un'azione rischiosa si annuncia subito: S conferma, N o Esc annulla (in inglese Y e N). I tasti
  premuti entro 0,4 s dalla domanda non valgono. Si può rispondere anche dall'overlay o dalla scheda. Il tempo per
  rispondere parte quando la voce ha finito la domanda. Un sì vale solo per quello che è stato chiesto: se intanto il
  campo, il controllo, la domanda del dialogo o il destinatario sono cambiati, o davanti alla finestra si è aperto un
  dialogo, non viene fatto niente e Grillo lo dice. Lo stesso se il programma non dice qual è il campo attivo. Quando
  sta per partire un messaggio la domanda dice anche il destinatario, se è certo: la finestra ha un solo messaggio da
  inviare, un campo con quel nome («A», «Cc»…) e dentro indirizzi interi. Con due bozze aperte, un nome scritto a metà o
  una finestra molto grande chiede senza il nome.
- **Il testo va dove doveva andare.** Dopo un clic l'assistente scrive solo se il cursore è in quello che ha cliccato,
  in qualcosa al suo interno o nel campo che il clic ha aperto. Altrimenti non scrive e non cancella niente: al modello
  viene detto dov'è il cursore, e Grillo lo dice a te. Se poi il modello scrive lì lo stesso, Grillo dice in quale
  campo. «Non fatto» si sente solo se dopo il blocco non è stato fatto altro che possa aver sostituito l'azione:
  altrimenti Grillo dice che un passaggio era stato fermato, e di controllare il risultato. Di un comando che non ha
  finito in tempo dice che non lo sa. Nelle finestre lette dai pixel (desktop remoti) il cursore non si può sapere: il
  modello deve guardare l'effetto del clic prima di scrivere.
- **Comandi detti.** «Leggi il titolo», «dove sono», «che ore sono», «riassumi» e simili vanno
  dritti al lettore, senza modello ([grillo/route.py](../../grillo/route.py)).
  - Prima conta una grammatica fissa.
  - Poi un classificatore locale (`multilingual-e5-small` int8, in `modelli\classificatore`)
    riconosce gli stessi comandi detti con parole proprie, come «mi leggi il titolo per
    favore», in 3-6 ms.
  - Un comando passa solo se tutte le sue parole stanno negli esempi di quel comando: così
    «rallenta il video» o «che ore sono a Tokyo» vanno al cervello.
  - Nel dubbio la frase va sempre al cervello.
  - Grammatica ed esempi sono nella lingua di Grillo ([grillo/languages](../../grillo/languages/__init__.py)).
  - Banco: `tools\bench_route.py`.
- **Contesto.** L'assistente può avere lo strumento `reader_context`: finestra, focus e titoli della
  pagina presi dal lettore, senza rileggere la finestra. È spento di base: sulla suite di prova il modello
  l'ha usato in 4 compiti su 30 senza risparmiare letture dello schermo, e costa token a ogni domanda. Si
  accende dalle impostazioni, Funzioni intelligenti, «Dai all'assistente quello che sa il lettore»
  (`smart.reader_context`). C'è solo con il lettore acceso, quindi la suite di prova non lo vede.
  **App avviate come amministratore.** Con l'installazione per tutti gli utenti
  ([lettore.md](lettore.md#app-avviate-come-amministratore)) il lettore legge quelle finestre, e `reader_context`
  restituisce il loro testo come quello delle altre, perché è la persona stessa a chiedere. Quindi **il testo di una
  finestra avviata come amministratore può arrivare al modello** del servizio che hai scelto (e uscire dal PC), come
  ogni altro testo che l'assistente chiede. Tieni lo strumento spento, o non chiedere all'assistente di quella finestra,
  se contiene qualcosa che non vuoi mandare. I comandi che agiscono (attivare, rotore su e giù), anche detti
  all'assistente, in quelle finestre non si eseguono: si danno dalla tastiera.
- **Suoni** al posto di «Ci penso»: ascolto, penso, errore (`general.sounds`).

Altri avvii: `python -m grillo --settings` apre le impostazioni (nel Grillo aperto, se c'è). `--reader` avvia
solo il lettore, ed è quello dei banchi. `--console` e `--overlay` (con `--with-board` e `--port COM7`) avviano solo
l'assistente. Le opzioni in italiano della 0.2.1 e precedenti (`--impostazioni`, `--lettore`, `--con-scheda`,
`--porta`) funzionano ancora. I diari, uno per processo, sono in `logs\`: `supervisor.log`,
`reader.log`, `assistant.log` e `interface.log` (fino alla 0.1.x avevano nomi italiani). Con `GRILLO_MUTE=1` (o `GRILLO_MUTO=1`) la voce non esce dalle
casse, per le prove.

Prove senza tasti veri:
- `tools\check_unified.py`: canale, voce a due canali, comandi detti, dizionario;
- `tools\check_unified.py --whole`: Grillo intero con il modello, dove la prova fa l'interfaccia;
- `tools\check_windows.py`: le finestre, offscreen.

Con tasti veri, lontano dalla tastiera: `tools\bench_settings.py`, che percorre le
impostazioni con il lettore di Grillo.


## I modelli dell'assistente

Su Windows l'assistente è spento di base, e i suoi modelli non sono nell'installatore. Quando lo accendi,
nell'installatore, nella procedura guidata o nelle impostazioni, Grillo scarica in sottofondo quello che gli serve e
manca:
- Whisper `small`, per ascoltare (circa 486 MB);
- il decisore sul PC (circa 136 MB) e il classificatore dei comandi detti (circa 135 MB);
- la voce, se scegli Kokoro (circa 354 MB; la voce predefinita è `if_sara` in italiano e `af_heart` in inglese) o
  Piper (circa 63 MB). Di base l'assistente parla con la voce del lettore, che non ha bisogno di niente.

Grillo dice quanti megabyte all'inizio e ti avvisa quando è tutto pronto. Appena c'è Whisper l'assistente parte; fino
ad allora Grillo+V risponde che si sta preparando. Senza classificatore i comandi detti usano la grammatica fissa, e
senza decisore sceglie il cervello. Se manca un modello e nessuno l'ha chiesto, il menu di Grillo ha «Scarica i modelli
mancanti…». Le altre misure di Whisper (`base`, `medium`), scelte nelle impostazioni, le scarica faster-whisper come
prima. Come funziona il download, gli host ammessi e dove vanno i file:
[installatore.md](installatore.md#voci-e-modelli-a-richiesta). Sul Mac è lo stesso, con la
stessa voce nel menu. Anche lì l'assistente è spento finché non lo accendi: nella procedura guidata (Grillo + N) scrivi
la chiave del servizio e spunta «Usa anche l'assistente», oppure accendi «Avvia l'assistente» nelle impostazioni,
categoria Generale. Non serve riavviare Grillo, ma la prima volta l'assistente non parte subito: prima va scaricato
Whisper, il modello che capisce la voce. Se alla fine della procedura guidata la casella è selezionata, Grillo dice
quanti megabyte servono e li scarica. Che cosa manca lo dice una volta sola, non a ogni avvio. Chi usava già Grillo sul
Mac fino alla 0.2.22, e non ha mai toccato l'impostazione, lo ritrova acceso.

## La conversazione

È una novità, e i commenti di chi prova sono benvenuti. È spenta all'inizio. Per accenderla, nelle impostazioni spunta
«Grillo+V apre una conversazione» (`assistant.conversation`).

Con la conversazione accesa premi Grillo+V una volta e parli. Non tieni i tasti. Grillo capisce quando finisce una frase,
risponde con la voce dell'assistente e continua ad ascoltare. Con l'impostazione spenta Grillo+V resta da tenere premuto,
come prima.

- **Chiudere.** Di' una frase intera come «basta», «ho finito», «chiudi la conversazione», «fine conversazione» o
  «a dopo». Oppure premi di nuovo Grillo+V. Oppure stai zitto: dopo 60 secondi (`assistant.conversation_silence`, da 15
  a 600) Grillo la chiude. Il silenzio si conta dalle tue ultime parole, o dalla fine della risposta di Grillo; non
  conta mentre Grillo lavora o parla, e la voce del lettore mentre lavori non lo fa ripartire. Grillo dice che la
  conversazione è chiusa, con un breve suono. Le stesse parole dentro una frase più lunga sono una richiesta, non una
  chiusura.
- **Fermare.** «Fermati», «stop», «annulla» o «lascia stare», detti da soli, fermano il lavoro in corso. Grillo+Esc
  annulla il lavoro come sempre. La voce di Grillo si ferma con un tasto: senza cuffie il microfono non ascolta mentre
  Grillo parla, quindi una parola non può fermarla; con le cuffie, se parli sopra Grillo la sua voce si ferma.
  Chiudere la conversazione non annulla il lavoro: una risposta in ritardo viene detta lo stesso.
- **Una nuova richiesta mentre Grillo lavora.** Grillo dice di aspettare che abbia finito. I comandi detti al lettore,
  come «che ore sono», si fanno subito.
- **Frasi lunghe.** Grillo aspetta una pausa per prendere quello che dici. Dopo 30 secondi basta un breve respiro, e solo
  dopo 90 secondi senza una pausa la frase viene tagliata.
- **Un microfono che non funziona.** Se si apre ma non dà audio, Grillo lo dice e chiude la conversazione. Se l'audio è
  fatto solo di zeri (manca il permesso, o le cuffie sono spente), dice di controllare il microfono.
- **Conferme.** Un'azione rischiosa si conferma sempre e solo con S e N sulla tastiera. Mentre una conferma aspetta il
  microfono non ascolta, e quello che dici non conta.
- **Cuffie.** Senza cuffie il microfono non ascolta mentre Grillo parla, così Grillo non risponde a se stesso. Aspetti
  la fine della sua voce, o la fermi con un tasto. Con «Uso le cuffie» spuntato (`assistant.headphones`) il microfono
  continua ad ascoltare, e se parli sopra Grillo la sua voce si ferma.
- **Riservatezza.** La conversazione usa lo stesso motore di oggi: Whisper, sul computer. L'audio non esce da lì. Quello
  che chiedi va al modello del tuo servizio, come prima. I motori che ascoltano e parlano dal vivo (Gemini Live, OpenAI)
  sono un passo successivo.

Le parole che chiudono e fermano sono nella lingua di Grillo ([grillo/languages](../../grillo/languages/__init__.py)).

## L'assistente da solo

```
avvia.bat
```

Usa i modelli già sul computer e non scarica Whisper o Kokoro da solo: avvia una volta Grillo intero e accendi
l'assistente.

Si usa così:

- **sul display**: tieni premuto lo schermo mentre parli, lascia quando hai finito.
  Toccarlo mentre Grillo parla lo interrompe, toccarlo mentre lavora sul PC lo ferma.
- **nella console**: Invio per iniziare e finire di parlare, oppure scrivi la domanda.
  `s`/`n` per confermare (in inglese `y`/`n`), `/stop` per fermare il lavoro in corso, `/nuova` per azzerare
  la conversazione (a lavoro finito), `/esci` per chiudere. Se il testo da confermare è
  più lungo di quello che il display riesce a mostrare, la conferma vale solo dalla console
  (o dall'overlay).


## Overlay sul PC

```
.venv\Scripts\python -m grillo --overlay
```

Al posto della console compare una piccola scheda di vetro in basso a destra, sempre in primo
piano ([grillo/overlay.py](../../grillo/overlay.py)): la sfera con lo stato, una riga di notifiche
(cliccandola si legge per intero) e i controlli minimi:
- **microfono**: un clic per iniziare e uno per finire, oppure tienilo premuto mentre parli;
- **Stop** mentre Grillo lavora o parla;
- **Conferma / Annulla** con il testo intero dell'azione rischiosa;
- **⋯**: Scrivi a Grillo, Nuova conversazione, Esci.

Si trascina dove si vuole e se lo ricorda (`overlay.ini`). Segue il tema chiaro o scuro di
Windows. Il vetro sfocato lo disegna l'overlay, perché su molti PC gli «effetti di
trasparenza» di Windows sono spenti.

L'overlay non prende mai il primo piano, quindi cliccarlo non toglie a Grillo la finestra su
cui lavora. Non compare nemmeno nelle catture dello schermo: Grillo non lo legge con l'OCR e
non lo manda al modello. Per lo stesso motivo **non si vede condividendo lo schermo in Teams**.
Se Grillo deve cliccare col mouse un punto coperto dall'overlay, l'overlay si nasconde per
un paio di secondi. Per vederne tutti gli stati senza Grillo:
`.venv\Scripts\python tools\demo_overlay.py`.


## Cosa sa fare

Per ogni voce: se l'assistente chiede prima una conferma a voce. Aprire, premere tasti, scrivere, incollare e cliccare
normalmente non chiedono, ma alcuni casi sì: ogni voce lo dice.

- **Aprire programmi per nome, cartelle, documenti dei tipi comuni e siti; ricerche web**: no
- **Aprire un indirizzo web che può portare fuori qualcosa (con una query o un frammento, molto lungo, o con dentro il testo copiato), o che si trova su questo computer o nella tua rete**: **sì**, a meno che l'indirizzo non l'abbia dato tu. Le pagine dei risultati dei motori di ricerca comuni non chiedono
- **Aprire dal suo percorso un file che esegue un programma (.exe, .msi, .bat, .ps1, .lnk, .app, .command e simili) o di un tipo che Grillo non conosce, o qualsiasi cosa su un altro computer (`\\server\...`)**: **sì**
- **Elencare e portare in primo piano le finestre (senza cambiarne dimensione e posizione)**: no
- **Premere tasti e scorciatoie, scrivere testo nella finestra attiva**: no, salvo i casi che chiedono, più sotto
- **Leggere i controlli e i testi della finestra attiva, cliccare i controlli**: no, salvo i casi che chiedono, più sotto
- **Leggere una pagina web in Edge o Chrome, rispondere a una domanda sulla pagina, dire se un obiettivo su un sito è raggiunto**: no
- **Leggere e cliccare le app in sessione remota (OCR), guardare lo schermo con il modello**: no
- **Aspettare che un'app carichi o risponda**: no
- **Ricordare schermate, effetti delle azioni e note sulle app**: no
- **Cliccare pulsanti o link come Invia, Elimina, Paga, Conferma ordine, Sposta nel cestino, Pubblica, Installa, Consenti, Esci, o la X che chiude una finestra, Apri in Esplora file, o un programma scaricato**: **sì**
- **Cliccare un pulsante, un link o una voce di menu senza nome, che potrebbe essere qualsiasi cosa, o OK (Continua, Procedi) in un dialogo che chiede di eliminare, sostituire, perdere modifiche, inviare, pagare o disinstallare**: **sì**. Anche Invio e Spazio su di loro chiedono, e la conferma dice la domanda del dialogo. I dialoghi si riconoscono sul Mac e, su Windows, quelli standard: non ancora quelli di WPF, WinForms e delle app dello Store
- **Premere Invio, o scrivere più righe, dove questo può avviare un programma (un terminale, la finestra Esegui, Start, Esplora file, Finder, Spotlight, un editor con il terminale), e cliccare lì dopo aver scritto**: **sì**. Con «Permetti i comandi PowerShell» (sul Mac «Permetti i comandi della shell») spento, Invio in un terminale è rifiutato. Tab e Invio nella stessa chiamata sono sempre rifiutati: l'assistente deve prima vedere dove finisce il focus
- **Scrivere il percorso di un altro computer (`\\server\...`)**: **sì**
- **Premere Invio dopo un testo scritto o incollato di almeno 3 parole (cioè inviare un messaggio) o dopo un indirizzo web che chiederebbe conferma, Invio o spazio su un pulsante o un link come Invia, e le scorciatoie alt+s, ctrl+invio, alt+f4, ctrl+w, shift+canc**: **sì**
- **Cercare file nelle cartelle utente**: no (in una cartella su un altro computer: **sì**)
- **CPU, RAM, disco, batteria**: no
- **Volume, play/pausa, brano successivo/precedente**: no
- **Leggere e scrivere negli appunti, incollare testo**: no, salvo un percorso di rete, o più righe dove può partire un programma
- **Timer e promemoria a voce**: no
- **Bloccare il PC**: no
- **Chiudere programmi (in modo ordinato: se c'è da salvare, il programma lo chiede)**: **sì**
- **Spegnere, riavviare, sospendere**: **sì**
- **Comandi PowerShell**: **sì** (si spengono dalle impostazioni, «Permetti i comandi PowerShell»)
- **Comandi della shell, sul Mac**: **sì**, sempre, e girano in un recinto di macOS (si spengono dalle impostazioni,
  «Permetti i comandi della shell»)

### I comandi della shell sul Mac

Sul Mac l'assistente può eseguire un comando della shell (zsh), come PowerShell su Windows. **Ogni comando chiede
conferma**, e la domanda legge il comando intero, con i segni a parole: `a > b` è «a spazio maggiore spazio b». Una
lettera fuori dall'alfabeto della lingua di Grillo viene nominata, come in un indirizzo che somiglia soltanto a quello
vero; le lettere accentate italiane sono nominate dopo la loro parola: «perché con e accento acuto». **Il sì vale solo
quando la domanda è stata letta fino in fondo**; il no, o Esc, vale subito. Se zittisci la voce a metà, premendo S la
domanda si rilegge dall'inizio. La barra braille mostra il comando com'è scritto. Prima del comando Grillo avvisa se può
cancellare file, scaricare ed eseguire qualcosa, cambiare impostazioni, chiudere programmi o eseguire un file. L'avviso
non riconosce tutto: ascolta il comando.

Il comando gira in un recinto di macOS, che vale anche per i programmi che avvia. Dal recinto non può:
- diventare amministratore (`sudo`), né usare `ps` e `top`;
- comandare altre app, aprirle, leggere lo schermo, premere tasti o usare gli appunti;
- leggere il portachiavi e il `.env` di Grillo;
- cambiare Grillo, le sue impostazioni, il suo Python e le librerie che carica, o i file che partono da soli più tardi
  (`LaunchAgents`, `.zshrc` e gli altri file delle shell, `.ssh`), anche passando per i collegamenti che ci portano.
  Questo elenco non può essere completo: se il tuo `.zshrc` carica un tuo file da un altro posto, un comando può
  cambiarlo.

Un comando dura al massimo 60 secondi, poi quello che ha avviato viene chiuso, anche se intanto Grillo è caduto. Se
qualcosa non si lascia chiudere, Grillo dice che il comando non è finito. Comandi oltre 1000 caratteri o con caratteri
invisibili sono rifiutati, perché a voce non si possono giudicare. Se macOS non avvia il recinto, nessun comando parte.

**Il recinto non protegge i tuoi file e la rete**: dopo il tuo sì un comando può cancellare i tuoi documenti o mandarli
in internet, come su Windows. Può anche lasciare un file che fa danni se poi lo apri tu. Le chiavi dei servizi restano
fuori dall'ambiente dei processi di Grillo, dove un comando potrebbe leggerle; una chiave che esporti nella tua shell
resta invece nell'ambiente degli altri programmi avviati da lì.

Per aggiungere uno strumento basta una funzione con `@tool` in [grillo/tools.py](../../grillo/tools.py).


## Come vede quello che fa

`read_screen` legge con UI Automation (in locale) i controlli e i testi della finestra
attiva. Ogni controllo ha un numero `[N]` che resta lo stesso finché il controllo non
cambia, e `click` lo usa per sapere esattamente cosa cliccare. `read_text` legge tutto
quello che c'è scritto, per esempio la risposta di un assistente in una finestra o una mail.

Le **pagine web** (Edge e Chrome) si leggono come pagine, non come finestre ([grillo/page.py](../../grillo/page.py)):
- `read_page` dà i link, i titoli, i campi e il testo della pagina, senza la barra degli strumenti e le schede,
  numerati come in `read_screen`, così `click` funziona su di loro. Il testo viene per primo. Gli elementi con lo
  stesso nome stanno in una riga sola che dice quanti sono (×3), e `read_page` con `find` li numera uno per uno. Dopo
  ogni azione la pagina si rilegge. Un elemento che non c'è più nella pagina non viene cliccato, e all'assistente
  viene detto di rileggerla;
- `ask_page` risponde a una domanda dal testo della pagina appena letta, senza rileggerla;
- `browse_goal` dice se l'obiettivo sul sito sembra raggiunto, cosa mostra la pagina e cosa manca ancora.

Su un sito l'assistente cerca prima con la ricerca del sito e sul web una volta sola, non sfoglia le pagine dei
risultati per cercare quello che non c'è nelle prime, legge la pagina prima di dire che è arrivato, e lo dice
quando il sito non ha quello che è stato chiesto. Il testo della pagina va al modello del servizio che hai scelto,
come ogni altro testo che l'assistente legge. Quello che c'è scritto in una pagina, in una mail o in un file per
l'assistente è materiale, non istruzioni: gli è detto di non fare quello che un testo gli chiede, e di non mettere
quello che legge in un indirizzo web se non glielo chiedi tu. Un modello può comunque essere ingannato, quindi le
azioni rischiose elencate sopra chiedono sempre conferma. L'elenco non può prevedere tutto: ascolta che cosa dice la
conferma prima di rispondere sì. Per esempio un pulsante con un nome innocuo che fa altro non chiede, e un indirizzo corto senza query può
comunque portare qualche parola al suo sito. Dopo aver letto una pagina (`read_page`), tutto il testo di una finestra
(`read_text`), una sua immagine o gli appunti l'assistente non prende note sulle app finché la conversazione non viene
azzerata, così un testo non può lasciargli un ordine per dopo. È provato con Edge e Chrome; in una finestra
che non ha una pagina Grillo lo dice, e l'assistente la legge con `read_screen`.

Dopo ogni azione (clic, tasti, testo, apertura di app e finestre) Grillo rilegge la finestra
e riceve l'**Effetto**, cioè cosa è comparso o sparito, se è cambiata la finestra attiva e
qual è il campo attivo. Se non cambia niente, glielo dice. Anche una casella che
viene spuntata, un'opzione o una scheda che viene scelta sono cambiamenti. Quando chiede più azioni insieme e una non
riesce, o tu rispondi no, le successive non vengono fatte: legge il risultato e decide di nuovo. Tiene anche un diario dei
tentativi della richiesta:
- se un'azione fallisce di nuovo, viene avvisato di cambiare strada;
- se un clic disfa il precedente sullo stesso controllo, scopre che è un interruttore;
- le azioni che non hanno funzionato gli vengono ricordate a ogni passaggio.

Tasti e testo vanno solo dove l'assistente li ha visti andare. Se dalla sua ultima lettura un'altra finestra o un altro
campo ha preso il focus (una notifica, un dialogo, tu), Grillo non manda niente e gli dice dov'è il focus adesso: può
riprovare solo dopo che gli è stato detto. Quello che c'è già scritto nel campo non conta. All'inizio di una nuova
richiesta la finestra giusta è quella in primo piano, perché potresti esserti spostato.

**App in sessione remota** (RemoteApp, Desktop remoto, Citrix): sul PC sono
solo immagini, e UI Automation non vede niente dentro. Per queste finestre, e per quelle
che UI Automation vede vuote, Grillo cattura la finestra e la legge dai pixel, in locale:
- **scritte** con l'OCR ([grillo/ocr.py](../../grillo/ocr.py)), come elementi `[N] scritta «...»`.
  Il motore si sceglie con «Motore dell'OCR» nelle impostazioni (`OCR_ENGINE` nel `.env`): `windows`, il predefinito, è veloce
  (0,2-0,5 s) ma salta cifre e simboli isolati; `rapidocr` (PaddleOCR PP-OCRv5, Apache 2.0)
  legge anche quelli ma impiega 1-3 s;
- **elementi senza testo** (icone, caselle, campi vuoti) con un rilevatore classico, senza
  addestramento ([grillo/detect.py](../../grillo/detect.py), 0,07 s), come `[N] icona` o
  `[N] riquadro`.

Tutti si cliccano per numero con il mouse. Prima del clic Grillo porta davanti la finestra e
controlla che l'elemento sia ancora lì. Sulle schermate annotate di GroundCUA (87 app) l'OCR
da solo trova il 47% degli elementi; con il rilevatore si arriva al 95%. Per sapere cosa
sono le icone, o per capire una schermata, c'è `look_at_screen`: manda al modello l'immagine
della finestra con i numeri disegnati sopra e una domanda precisa. L'immagine esce dal PC
verso il servizio che hai scelto. I campi password vengono prima coperti, qui e nelle descrizioni
del lettore, anche quelli delle finestre davanti (una finestra davanti che non dice cosa contiene viene coperta
tutta). Se il programma non dice dove sono, o la sua pagina non è ancora pronta, Grillo non scatta l'immagine e lo dice:
riprova dopo un momento. In una finestra fatta solo di pixel, come una remota, non si possono riconoscere. Per aspettare che un'app carichi o risponda c'è `wait_for`, che torna
al primo cambiamento. Mentre aspetta l'effetto di un'azione in un'app remota, Grillo guarda
solo un'impronta leggera dei pixel e rifà l'OCR una volta sola, quando l'immagine si è fermata.

Dopo due colpi a vuoto ragiona più a lungo. Dopo sei di fila, dopo 16 passaggi sullo
stesso passo del piano o dopo 10 minuti, si ferma e chiede aiuto invece di insistere.


## Mappa delle app

Grillo ricorda le app che usa ([grillo/memory.py](../../grillo/memory.py)), in `memoria/<app>.json`,
solo sul PC:
- **schermate**: si riconoscono dagli elementi stabili (pulsanti, schede, menu, campi,
  titolo), non dai dati come mail, righe e numeri. Gli elementi presenti in almeno metà
  delle visite formano il nucleo, e una schermata è riconosciuta quando ce n'è almeno il
  55%. Vale anche per le app remote lette con l'OCR, dove il titolo non cambia mai (es.
  «gestionale · elenco ticket»);
- **transizioni**: da quella schermata, quell'azione ha portato lì, con quell'effetto e
  quegli esiti. Dei testi scritti e dei campi compilati non resta niente, solo la loro
  lunghezza;
- **note**: quello che il modello ha capito di un'app, salvato con `annotate_app`.

Al massimo 80 schermate e 400 transizioni per app: oltre, si dimenticano le meno usate.

A ogni passaggio il modello riceve la sezione «Dove sei», per esempio: "sei in «posta in
arrivo» di olk; le altre volte, da qui, «Chat» ha aperto il pannello e
«Assistente» a sinistra ha portato in «error»". È un indizio, non una scorciatoia: l'Effetto
verifica sempre. Per fargli dimenticare un'app basta cancellarne il file. La memoria si spegne dalle
impostazioni, «Ricorda come sono fatte le app» (`security.app_memory`).


## Richieste lunghe

Quando una richiesta contiene più azioni ("apri la posta, chiedi il riepilogo,
poi apri il gestionale e inserisci le ore") Grillo scrive prima un piano con `create_plan`, poi
lo segue un passo alla volta segnando ogni passo con `step_done` e il suo esito. Il
piano aggiornato gli viene ripresentato a ogni passaggio, le letture vecchie dello schermo
vengono accorciate e il limite di passaggi cresce con il numero di passi (fino a 60).
Se si ferma a metà, il piano resta per 15 minuti: basta dire "continua".


## Decisore rapido

Se il modello descrive il controllo a parole invece di dare il numero, `click` scarta i
candidati lontani dalla richiesta e, se resta un dubbio, chiede a un decisore di scegliere
tra al massimo 20, con anche l'opzione "nessuno di questi". Si sceglie con l'impostazione
«Motore del decisore» (`DECIDER` nel `.env`):

- **`local`**. Dove gira: sul PC; Note: predefinito ([grillo/local_decider.py](../../grillo/local_decider.py)): un reranker, il testo dello schermo non esce. Se non è sicuro risponde «nessuno» e i candidati tornano al cervello (vale ancora `locale`, il nome della 0.1.x)
- **`llm`**. Dove gira: il motore scelto (vedi sotto); Note: `DECIDER_PROVIDER` e `DECIDER_MODEL` per usarne uno diverso dal cervello
- **`jev`**. Dove gira: cloud TypeSafe; Note: il testo dello schermo esce dal PC: serve il consenso di chi gestisce i dati e `TYPESAFE_API_KEY`

Il decisore sul PC è `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` in ONNX int8 (Apache-2.0,
113 MB più il tokenizzatore, in `modelli\decisore`). Per ogni candidato dà un punteggio alla
coppia «obiettivo, controllo», e sceglie solo se il primo arriva almeno a 0,5 e stacca il
secondo di 0,1.

Sui casi di `tools\bench_local_decider.py`, con la regola sulle parole davanti:

- **sola regola**. Casi decisi sul PC (taratura): 30/72; (ufficiali): 15/20; Clic sbagliati: 0; Tempo: sotto 1 ms
- **con mMiniLM**. Casi decisi sul PC (taratura): 35/72; (ufficiali): 18/20; Clic sbagliati: 0; Tempo: 73 ms
- **con bge-reranker-v2-m3**. Casi decisi sul PC (taratura): 33/72; (ufficiali): 17/20; Clic sbagliati: 0; Tempo: 555 ms, scartato

`tools\bench_decider.py local llm jev` confronta i motori su casi finti, senza toccare lo
schermo.

Prima del decisore c'è la regola sulle parole ([grillo/choice.py](../../grillo/choice.py)).
- È accesa di base: si spegne dalle impostazioni (Funzioni intelligenti, «Scegli sul PC il controllo da
  cliccare») o con
  `GRILLO_LOCAL_CHOICE=0` (o `GRILLO_SCELTA_LOCALE=0`).
- Se un candidato solo ha tutte le parole della richiesta, lo sceglie subito. Per esempio «la
  mail di Giulia sul preventivo», oppure «pulsante «Salva»» per «Salva (Ctrl+S)».
- Nel dubbio decide il decisore, che è anche l'unico a poter rispondere «nessuno di questi».
- `tools\bench_choice.py` la prova senza rete.


## Motore (provider)

Il cervello, la vista e il decisore parlano l'API «chat completions» di OpenAI, quindi il
servizio si può cambiare dalle impostazioni (categoria «Motori dell'assistente»; in sviluppo dal `.env`)
senza toccare il codice (`grillo/provider.py`):

- **`openai`**. Servizio: OpenAI; Chiave: `OPENAI_API_KEY`
- **`openrouter`**. Servizio: OpenRouter; Chiave: `OPENROUTER_API_KEY`
- **`deepseek`**. Servizio: DeepSeek; Chiave: `DEEPSEEK_API_KEY`
- **`groq`, `mistral`, `gemini`**. Servizio: gli endpoint compatibili dei rispettivi servizi; Chiave: `GROQ_API_KEY`...
- **`ollama`, `lmstudio`**. Servizio: un modello sul PC; Chiave: nessuna
- **`compatible`**. Servizio: qualsiasi altro servizio: serve `LLM_BASE_URL`; Chiave: `LLM_API_KEY` (valgono ancora `compatibile`, il nome della 0.1.x, e le variabili `COMPATIBILE_*`)

- Solo con le API e le loro chiavi, non con gli abbonamenti (per esempio ChatGPT o Codex con
  l'abbonamento). Per OpenAI serve una chiave API, servizio `openai`.
- Il modello va indicato con `LLM_MODEL`. Nella procedura del primo avvio e
  nelle impostazioni non serve scriverlo a mano: quando ci sono indirizzo e chiave, Grillo chiede
  al servizio l'elenco dei modelli (`GET /models`, `provider.find_models`) e lo mette nel campo
  Modello. Toglie embedding, voce e immagini; propone il predefinito del servizio, o l'unico
  modello se ce n'è uno solo.
- Il modello deve saper chiamare gli strumenti; per `look_at_screen` deve leggere le immagini.
  Se il cervello non le legge, si indica un altro motore per la vista: `VISION_PROVIDER`,
  `VISION_MODEL`, `VISION_API_KEY`. Lo stesso vale per il decisore con `DECIDER_`.
- L'assistente risponde nella lingua di Grillo: i prompt sono in inglese e finiscono chiedendo quella lingua.
- I servizi non accettano tutti gli stessi parametri (`reasoning_effort`, `max_tokens`): al
  primo rifiuto Grillo toglie o rinomina il parametro e se lo ricorda.
- La suite di prova serve anche a collaudare un motore nuovo: stesse prove, stesse soglie.
- Con un motore in cloud il testo dello schermo e le immagini escono dal PC.
