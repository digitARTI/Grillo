# Aggiornamenti dalle release di GitHub (progetto)

Stato: realizzato; da provare su Windows con un lettore di schermo (vedi «Prova su Windows» in fondo). Torna al [README](../../README.it.md).

## Perché

Chi usa Grillo deve poter ricevere le correzioni, comprese quelle di accessibilità, senza riscaricare tutto il
pacchetto. Grillo vede lo schermo e ogni tasto premuto: un aggiornamento manomesso sarebbe grave,
quindi la verifica conta più della comodità.

## Obiettivi

- Controllare le release di `digitARTI/Grillo` e dire a voce che ne è uscita una nuova.
- Scaricare e installare solo il codice (la cartella `grillo\`), su richiesta dell'utente.
- Verificare una firma prima di toccare qualsiasi file.
- Tornare alla versione precedente se la nuova non parte.
- Non interrompere mai un lavoro in corso o una conferma, e non lasciare mai l'utente senza lettore.

## Non obiettivi

- Aggiornare Python, le librerie o i modelli: per quelli serve il pacchetto completo. Eccezione: le voci
  Piper del catalogo (sotto, «Voci nuove»).
- Installare senza chiedere. Nessun aggiornamento in tempi fissi, nessun invio di dati sull'utente.
- Aggiornare le installazioni fatte prima di questa funzione: quelle si reinstallano una volta a mano.

## Come funziona

**Versione.** `grillo/version.py` ha `VERSION` (per esempio `0.2.0`) e `BASE` (un intero). `BASE` sale
quando il codice nuovo non funziona con il resto del pacchetto vecchio (librerie, `nativo\`, modelli): un aggiornamento
del solo codice funziona solo con la stessa `BASE`. Il manifesto elenca anche i `pacchetti_minimi` (nome e versione) che il codice nuovo
richiede: Grillo li confronta con quelli installati (`importlib.metadata`) e, se manca qualcosa, ripiega
sul solo avviso a voce con il rimando al pacchetto completo.

**Le installazioni che già esistono.** Non hanno né l'aggiornatore né la libreria di firma (PyNaCl).
Il primo pacchetto con questa funzione ha `BASE` 2 e si installa a mano, una volta. Se PyNaCl non si
carica, Grillo non scarica mai niente: avvisa soltanto.

**Release.** Il tag è `vX.Y.Z`. Gli asset sono tre:

- `grillo-X.Y.Z.zip`: la cartella `grillo\` intera, senza binari (niente `.exe`, `.dll`, `.pyd`, `.bat`,
  `.cmd`, `.lnk`);
- `grillo-X.Y.Z.json`: il manifesto, con versione, `BASE`, nome del file, dimensione, SHA-256 dello zip e le
  note della versione in poche righe. Le sue chiavi (`versione`, `base`, `note`, `pacchetti_minimi`...) restano
  per sempre con i nomi italiani, perché le leggono tutte le versioni installate;
- `grillo-X.Y.Z.json.sig`: la firma Ed25519 del manifesto.

Le chiavi pubbliche stanno nel codice (`KEYS` in `grillo/aggiorna.py`), in un elenco di due: quella in uso e una di riserva, già
riconosciuta. Le chiavi segrete restano solo sul computer del proprietario, in due posti diversi, con
una copia di sicurezza per ciascuna: mai nel repo né in una release. Lo script `tools/generate_key.py`
le crea, `tools/publish_release.py` costruisce zip, manifesto e firma e li carica con `gh release create`.
Lo script rifiuta di partire se il file della chiave segreta sta dentro la cartella del repo, e prima di
caricare controlla che nessun file della release contenga i byte della chiave.

**Cambiare chiave.** Una release firmata con una delle due chiavi può portare un elenco nuovo di chiavi pubbliche. Se la
chiave in uso si perde o viene rubata, una release firmata con la riserva la toglie dall'elenco: chi aggiorna non la
accetta più. Le versioni vecchie la accettano finché non si aggiornano: non si può revocare da lontano. I passi sono in
[releasing.md](../releasing.md#the-signing-keys), in inglese.

**Controllo.** All'avvio e poi una volta al giorno, in silenzio, nel supervisore: una richiesta anonima a
`api.github.com/repos/digitARTI/Grillo/releases/latest`, con un `User-Agent` generico (`Grillo/versione`).
Errori di rete, proxy e limiti vanno solo nel diario. Se la versione è più nuova della propria, della stessa
`BASE`, con i pacchetti minimi soddisfatti e non scartata, Grillo dice una volta: «È disponibile Grillo X. Tasto Grillo più U per aggiornare.»
Se la `BASE` è più alta serve l'installatore completo (sotto, «Quando serve l'installatore completo»).

**Voci nuove** ([grillo/download_voices.py](../../grillo/download_voices.py)). Il codice conosce le voci Piper del
catalogo (`grillo/model_urls.py`: repository, revisione fissata, SHA-256 e dimensione di ogni file), in italiano e
in inglese. Chi ha
installato Grillo prima che una voce entrasse nel pacchetto (per esempio Serena e Ugo, dalla 0.1.6) non
l'avrebbe mai, perché gli aggiornamenti portano solo il codice. Allora:

- se non c'è codice nuovo e mancano voci del catalogo, Grillo lo dice una volta («È disponibile la voce
  Ugo. Tasto Grillo più U per scaricarla»; in modo «avvisa» senza il tasto). Per saperlo guarda solo la
  cartella `modelli\piper`: nessuna richiesta in più. Su Windows contano solo le voci che le tue impostazioni usano:
  il pacchetto non ha voci, e le altre non si annunciano;
- con tasto Grillo più U, se il codice è già aggiornato, le scarica da Hugging Face (`huggingface.co` e la
  sua rete `*.hf.co`, solo https, anche dopo i reindirizzamenti) e controlla dimensione e SHA-256: un file
  che non combacia si scarta e non resta niente a metà. Gli SHA-256 stanno nel codice firmato;
- nelle impostazioni le voci che mancano compaiono come «Serena (da scaricare)»: scegliendone una, Applica
  chiede se scaricarla, con i megabyte. Con Sì Grillo la scarica in sottofondo e dice quando è pronta; con No resta
  la voce di prima. Lo stesso vale per l'assistente e i suoi modelli
  ([installatore.md](installatore.md#voci-e-modelli-a-richiesta));
- con gli aggiornamenti spenti Grillo non annuncia e Grillo più U non scarica; dalle impostazioni si può
  sempre, perché lo chiede l'utente e c'è la domanda.

Per aggiungere una voce al catalogo: la si mette in `PIPER_VOICES` (italiane) o `ENGLISH_PIPER_VOICES` in
`grillo/model_urls.py`, con revisione, SHA-256 e dimensione (gli stessi di `modelli.sha256`, lo controlla
`tests/test_download_voices.py`). Non serve alzare `BASE`.

**Aggiornamento.** Con tasto Grillo più U (o dal menu di Grillo):

1. scarica in `%LOCALAPPDATA%\Grillo\aggiornamenti\X.Y.Z\`, dicendo l'avanzamento;
2. verifica la firma del manifesto, poi lo SHA-256 e la dimensione dello zip;
3. controlla ogni voce dello zip: sta sotto `grillo/`, niente `..`, percorsi assoluti o collegamenti,
   nessun file eseguibile; la versione non è più vecchia di quella installata;
4. se in quel momento c'è una conferma in attesa o l'assistente sta lavorando, non riavvia: dice «L'aggiornamento
   è pronto. Quando l'assistente ha finito premi di nuovo tasto Grillo più U, oppure si applica al prossimo
   avvio.» Un secondo tasto Grillo più U, a assistente libero, riavvia senza riscaricare; senza
   la seconda pressione l'aggiornamento si applica comunque al prossimo avvio;
5. prima del riavvio dice «Mi riavvio per aggiornarmi, torno tra pochi secondi». Se il riavvio non riesce,
   suona i tre toni di errore e lo dice appena la voce torna.

**Quando serve l'installatore completo** (dalla 0.2.7). La versione nuova ha bisogno di file fuori da `grillo\`. Grillo
chiede prima di scaricare qualsiasi cosa:

1. il primo tasto Grillo più U dice quanto è grande e chiede di premerlo ancora entro due minuti per scaricarlo;
2. il secondo lo scarica in `%TEMP%\Grillo-installatore`, dicendo ogni 25 per cento. Intanto si continua a lavorare;
   Grillo più U dice la percentuale. Se la rete cade o Grillo si chiude, il download dopo riparte da lì;
3. quando è pronto Grillo lo dice e non apre niente da solo: un altro tasto Grillo più U apre l'installatore, che chiude
   Grillo e parla da sé. Gli installatori già usati si cancellano all'avvio successivo.

L'installatore ha un suo manifesto firmato, `grillo-X.Y.Z-installer.json` con il suo `.sig` (`versione`,
`installatore`, `dimensione`, `sha256`): la firma si controlla prima di scaricare, dimensione e SHA-256 dopo e di nuovo
prima di aprire. Grillo indica ancora solo la pagina delle release quando la release non ha quel manifesto, in modo
«avvisa» (nell'avviso giornaliero), quando gira come amministratore (l'installatore non lo riavvierebbe) e per un account
standard di un'installazione per tutti gli utenti (l'installatore ne farebbe una seconda). Le versioni fino alla 0.2.6
non conoscono questa strada. A chi ha installato la 0.2.6 (l'unica con `BASE` 5) Grillo dice che è già aggiornato: deve
installare a mano una versione successiva.

Un Mac con Grillo installato come app è diverso in alcuni punti: [sotto](#il-mac-installato-come-app).

**Applicazione.** Un lanciatore, `avvio.py`, sta nella cartella di installazione, fuori da `grillo\`: un
aggiornamento non lo sostituisce mai. Prima di avviare Grillo carica `grillo\aggiorna.py` dal suo percorso
(solo libreria standard) e rinomina
`grillo\` in `grillo.vecchia\` e la cartella nuova in `grillo\`, poi rifà i `.pyc`. Si fa con Grillo fermo,
così non si mescolano file di due versioni. Chi lo applica non lascia mai l'utente senza voce: se
riesce, la nuova versione dice «Grillo è aggiornato alla versione X» e legge le note.

**Ritorno indietro.** Un file `in_prova.json` conta gli avvii. Dopo due minuti senza che nessun processo
abbia rinunciato, Grillo lo cancella: l'aggiornamento è riuscito. Se invece la nuova versione non si carica
(errore all'avvio, anche di sintassi), o il supervisore rinuncia a riavviare un processo, o i tre avvii
di fila non arrivano a due minuti di funzionamento, `avvio.py` rimette `grillo.vecchia\`, segna la versione
come scartata e al riavvio dice «L'aggiornamento non è partito: ho rimesso la versione precedente.» Il menu di Grillo ha anche «Aggiorna Grillo» e «Torna alla versione precedente» (anche questo al prossimo
riavvio, con Grillo fermo). Un lettore spento nelle impostazioni non è un processo che ha rinunciato, a meno che prima non fosse caduto. Con il disco pieno
il file si scrive al posto del contenuto di prima, oppure dopo aver cancellato il download già estratto e i file `.pyc`, e
così si rinominano le cartelle; se non basta, Grillo lo dice e non si riavvia.

**Impostazione.** `updates.mode`: `ask` (predefinito: avvisa e aspetta il tasto), `notify` (solo
l'avviso) o `off` (valgono anche `chiedi`, `avvisa` e `spento` della 0.1.x). È una impostazione come le altre: l'amministratore può fissarla con i criteri
(`"locked": {"updates.mode": "off"}`), e la procedura guidata del primo avvio la propone con una
casella «Controlla ogni giorno se c'è una versione nuova». Il controllo è la prima richiesta di rete che
Grillo fa senza che l'utente la chieda: il README, sezione Privacy, lo dice chiaramente.

## L'installazione per tutti gli utenti

Nell'installazione per tutti gli utenti ([installatore.md](installatore.md#linstallazione-per-tutti-gli-utenti)) Grillo
sta in `Program Files`, dove un programma normale non può scrivere, e `avvio.py` non scrive più nella cartella
dell'installazione: legge lo stato e avvia. (L'installazione per utente non cambia in niente.) Gli aggiornamenti passano
da un'**attività di sistema**, `\Grillo\Aggiorna`, che crea l'installatore; l'attività è
`python -I -m grillo.installa_passi --apply-pending --folder "<installazione>"`, con il codice della cartella protetta.
Windows non chiede nessuna conferma: la finestra di conferma di Windows sta sul desktop sicuro, che Grillo non può
leggere.

**Cosa fa il Grillo dell'utente.** Controlla, scarica e verifica come sempre (stesse frasi, stesso Grillo+U, stesso
`updates.mode`), in `%LOCALAPPDATA%\Grillo\aggiornamenti`. Poi mette una richiesta nella sua **cartella d'arrivo**,
`%LOCALAPPDATA%\Grillo\arrivo` (nel profilo di ogni utente, dove gli altri non scrivono): `richiesta.json`, con un
`id`, e accanto i file della richiesta con nomi fissi. Avvia l'attività e aspetta l'esito. La cartella d'arrivo la pulisce
chi chiede: il sistema non vi scrive, non rinomina e non cancella mai niente.

**Cosa fa l'attività.** Considera **non fidato** tutto quello che trova:
1. cerca le richieste degli utenti collegati (le sessioni del PC), al massimo un numero fisso per esecuzione, una per
   volta, dalla più vecchia, e mai una già servita;
2. legge ogni file **come quell'utente** (impersonazione), senza seguire collegamenti, e controlla che sia un file normale,
   che stia dove deve, che il proprietario sia quell'utente o il gruppo Administrators (il suo Grillo elevato) e che la dimensione sia sotto il limite; ogni sessione ha al
   massimo 30 secondi, più 1 secondo ogni 10 MB per i file grandi, poi quella richiesta si lascia e si serve la successiva;
3. copia i file in una cartella che possono scrivere solo SYSTEM e gli amministratori (`stato\lavoro`);
4. controlla la firma Ed25519 del manifesto con le chiavi pubbliche del codice **installato**, lo SHA-256 e la
   dimensione dello zip, la `BASE` e i pacchetti minimi, che nello zip non ci siano binari, e che la versione non sia più
   vecchia di quella installata (né già scartata);
5. estrae in `grillo.nuova`, accanto a `grillo` (stesso disco, la protezione di `Program Files`) e scambia: `grillo.nuova`
   → `grillo`, la vecchia in `grillo.vecchia`. Se lo scambio si è interrotto (manca `grillo` ed esiste `grillo.vecchia`)
   lo ripara;
6. scrive l'esito in un **file nuovo**, `%PROGRAMDATA%\Grillo\stato\esiti\<SID>.<id>.json`, che può leggere solo quell'utente,
   mai al posto di un file che l'utente può aprire. Il diario dell'attività è `stato\attivita.log`.

Rifiuta di applicare se un Grillo di quell'installazione gira per **un altro utente**, in qualsiasi sessione (risponde
«occupato» e Grillo riprova alla richiesta successiva). Il Grillo di chi chiede, in qualsiasi sua sessione, non conta:
resta aperto durante lo scambio, e si riavvia dopo. Il Grillo nuovo dice poi «Grillo è aggiornato alla versione X.» come
sempre. La stessa attività installa le voci Piper del catalogo in `modelli\piper`: gli SHA-256 vengono dal codice
installato, mai dalla cartella d'arrivo. Accetta ancora Kokoro (`modelli\kokoro`, controllato con il `modelli.sha256`
installato) dalle versioni precedenti, che glielo chiedevano. I modelli che usa solo l'assistente (Whisper, il
classificatore, il decisore e Kokoro) vanno nel `%LOCALAPPDATA%\Grillo\modelli` di ogni utente. Se le cartelle di
sistema `%PROGRAMDATA%\Grillo` e `stato` non sono quelle che l'attività ha fatto, o c'è una voce strana (un altro
proprietario, un collegamento), l'attività si ferma e nel diario dice quale voce togliere: la toglie a mano un
amministratore (l'attività non cancella mai quello che non ha creato).

**Tornare indietro.** L'attività **non torna mai indietro**: rifiuta la richiesta. Torna indietro solo un amministratore,
con `python -I -m grillo.installa_passi --go-back --folder <installazione>`, elevato, in un passo verso
`grillo.vecchia`, e la versione si scarta (`stato\scartate.json`, che il Grillo degli utenti legge per non
riproporla). Si avvia dalla voce «Torna alla versione precedente» del menu di Grillo (Grillo dice «Serve la conferma di un
amministratore: si apre la finestra di Windows.», perché non può leggere quella finestra; se la persona la annulla dice
che serve un amministratore), oppure dal collegamento del menu Start «Grillo - versione precedente». Rifiuta se Grillo
gira per un altro utente. **Se `grillo` non parte, `avvio.py` non torna indietro da solo e non lo chiede all'attività**:
lo scrive nel diario e in un messaggio che dice a un amministratore di usare quel collegamento.

**Limiti.** Un utente può tenere occupata l'attività e ritardare gli altri per al massimo 15 minuti (il suo tempo
massimo); i file dei pacchetti (Python, librerie, modelli) richiedono comunque l'installatore completo, come sempre, e
l'installatore completo per tutti gli utenti chiede di nuovo un amministratore.

## Il Mac installato come app

È Grillo installato con `install-grillo.sh` ([macos.md](macos.md)), non Grillo avviato dal codice sorgente, che si aggiorna
con `git pull`. Il segno è `mac-app.json` nella cartella di Grillo. Il controllo, l'avviso giornaliero e tasto Grillo più U
funzionano come sopra, e così le voci «Aggiorna Grillo» e «Torna alla versione precedente» del menu.

**Quale aggiornamento.** Il Mac ignora `base` e `pacchetti_minimi`, che riguardano le librerie di Windows. Confronta il
`base_mac` del manifesto (1 se manca) con quello del suo `mac-app.json`: se quello del manifesto è più alto serve il
pacchetto intero per il processore del Mac; altrimenti si prende il codice, dallo stesso zip di Windows.

**Riavvio.** Nessun processo nuovo parte per conto suo. Grillo si chiude ed esce con il codice 75, e il programma di avvio
dentro `Grillo.app` avvia di nuovo `-m avvio`, così il Grillo nuovo tiene i permessi dell'app. Il programma di avvio non
conserva l'ambiente: una frase per l'avvio successivo (per esempio dopo un ritorno indietro) aspetta in
`aggiornamenti/avviso-riavvio.txt`, che si legge una volta e si cancella.

**La prova del codice nuovo** è quella descritta sopra, con il file `in_prova.json`: dopo due minuti di funzionamento la
versione vale come buona. Se la versione precedente non si riesce a rimettere, Grillo lo dice e si chiude senza chiedere un
altro riavvio.

**Il pacchetto intero.** Le frasi e i consensi sono quelli dell'installatore di Windows: il primo tasto Grillo più U dice la
dimensione, il secondo scarica, il terzo installa. La release ha, per ogni processore:

- `Grillo-mac-<arch>-X.Y.Z.tar.gz`, il pacchetto, con dentro `install-grillo.sh`;
- `Grillo-mac-<arch>-X.Y.Z.tar.gz.sig`, una firma RSA fatta con la chiave del nostro certificato, che `install-grillo.sh`
  controlla quando una persona esegue il comando;
- `grillo-X.Y.Z-mac-<arch>.json` e `.json.sig`, il manifesto firmato con la chiave Ed25519 degli aggiornamenti (`versione`,
  `arch`, `base_mac`, `pacchetto`, `dimensione`, `sha256`), che controlla Grillo più U. Un manifesto segnato `trial`, fatto
  per provare un pacchetto, si rifiuta.

Grillo controlla dimensione e SHA-256 dopo lo scaricamento e di nuovo prima di installare, estrae in
`aggiornamenti/mac-package/extracted` (ci entra solo questo utente; percorsi assoluti, `..`, collegamenti che escono e file
di dispositivo fanno rifiutare il pacchetto) ed esegue l'`install-grillo.sh` di quel pacchetto con `--from <cartella>
--open`, in una sessione sua. Lo script chiude Grillo, scambia i file e lo riapre; quello che dice va in
`logs/install.log`. Mentre lavora, l'assistente non comincia niente di nuovo. Un pacchetto con un `base_mac` più basso di
quello che chiede il codice non viene offerto.

**Quando non riesce.** L'installazione di un pacchetto **non ha un periodo di prova né un ritorno automatico**. Se lo script
fallisce, Grillo dice «Non sono riuscito a installare Grillo X»: subito se era ancora aperto, altrimenti al prossimo avvio,
e lo sa da `aggiornamenti/mac-install.json`. Se uno scambio dei file non arriva in fondo, lo script rimette quelli di prima.
Con `--open` la persona non resta senza Grillo in silenzio: lo script lo riapre e, se non ci riesce, o Grillo non si chiude,
o i file di prima non si sono potuti rimettere (allora non apre niente), lo dice con il `say` del Mac. La cartella estratta
si toglie quando lo script finisce o al prossimo avvio; il file scaricato resta per riprovare.

## Sicurezza

- La firma si verifica prima di leggere lo zip. Senza firma valida non si scrive niente fuori da
  `aggiornamenti\`.
- Gli indirizzi sono fissi nel codice (host `api.github.com` e `github.com`, solo `https`). Nessuna
  variabile d'ambiente cambia l'indirizzo o la chiave: nelle prove si passano come argomenti di funzione.
- Niente ritorno a una versione più vecchia dell'installata, salvo il ritorno indietro descritto sopra.
- Chi fa un fork cambia l'indirizzo e la chiave pubblica nel codice.
- La dipendenza nuova è PyNaCl (la sola verifica Ed25519), scelta perché pesa poco nel pacchetto.

## Fasi

1. **Il modulo.** `version.py`, `aggiorna.py` (controllo, scarico, verifica, preparazione, applicazione,
   ritorno indietro, stato), `generate_key.py`, `publish_release.py`. Prove su Mac con una finta release
   servita in locale: firma giusta e sbagliata, hash diverso, zip con `..`, versione vecchia, avvio che cade.
2. **L'integrazione.** Il supervisore controlla e annuncia ([grillo/updater.py](../../grillo/updater.py)), il comando Grillo più U, l'impostazione, la
   voce di menu, la conferma di riuscita dal lettore, il passo di avvio.
3. **Documenti e prova su Windows.** README, accessibilità, e la prova vera su Windows con un lettore di
   schermo, fatta dal proprietario: scambio delle cartelle con Grillo fermo, ritorno indietro, annunci.

## Rischi

- Su Windows la rinomina di `grillo\` fallisce se un processo ha un file aperto: il passo di avvio deve
  riprovare e, se non riesce, rinunciare senza toccare niente e dirlo a voce.
- Prove da scrivere, oltre a quelle della fase 1: nessuna applicazione mentre una conferma è in attesa o
  l'assistente lavora; elenco di chiavi con la prima sbagliata e la seconda giusta; pacchetto minimo non
  soddisfatto; PyNaCl assente; script di pubblicazione che rifiuta una chiave dentro il repo.
- Le fasi 1 e 2 non si possono provare davvero senza Windows. Una prova su Mac non vale come prova
  dello scambio di cartelle.
- Se si perdono tutte e due le chiavi segrete, le installazioni esistenti non possono più accettare nuove versioni: ognuna
  va conservata in un posto suo, con una copia ([releasing.md](../releasing.md#the-signing-keys), in inglese).

## Come si pubblica una release (per chi mantiene il progetto)

I passi, quando alzare `BASE`, le correzioni urgenti e che cosa fare se una chiave si perde o viene rubata sono in
[releasing.md](../releasing.md), in inglese.

## Prova su Windows (da fare)

La logica, la rete (su un server locale) e il lanciatore si provano su qualsiasi PC con `tools/check_updates.py`,
`tools/check_startup.py` e `tools/check_settings.py`. Restano da provare a mano su Windows, con un lettore
di schermo vero:

- tasto Grillo più U con una release di prova: le frasi dette, il riavvio e che Grillo riparta con la versione nuova;
- la rinomina di `grillo\` con Grillo fermo (un antivirus o un file aperto possono impedirla): deve ripetere
  e, se non riesce, dirlo senza lasciare Grillo senza `grillo\`;
- una versione nuova rotta: deve tornare la vecchia, con la frase detta;
- il comportamento con un proxy aziendale o senza rete;
- che il collegamento «Grillo» creato dall'installatore (che ora lancia `-m avvio`) funzioni.
