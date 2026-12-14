# Grillo legge le app avviate come amministratore (`uiAccess`): design

Stato: design completo, da approvare (tutte le domande per l’utente hanno risposta). Ricerca e prova: [reports/2026-12-10-uiaccess-app-amministratore.md](2026-12-10-uiaccess-app-amministratore.md).

## Perché

Chi usa Grillo deve poter usare le app avviate come amministratore come le usa chi vede. Il caso da cui è nato è
Gestione attività, con i suoi grafici. Oggi, su un account amministratore, Grillo tace appena una di queste app è
in primo piano: non legge niente e non sente i tasti. È un muro che NVDA e JAWS installati non hanno.

Il pubblico è chiunque installi Grillo, comprese persone poco esperte che non sanno che account hanno e non
devono fare scelte tecniche.

## Obiettivi

- Su un account amministratore con il Controllo account utente acceso, cioè il caso comune su un PC di casa, il
  lettore di Grillo legge le finestre delle app da amministratore e ne riceve i tasti, come in ogni altra app.
- Nessuna domanda tecnica a chi installa. L'installatore fa da solo la cosa giusta e la dice a voce.
- Nessun costo: niente certificati comprati (decisione dell'utente del 2026-12-10). Il disegno però deve
  permettere di passare in futuro a un lanciatore firmato con un certificato comprato, cambiando solo il passo
  della firma.
- Gli aggiornamenti del solo codice continuano ad arrivare senza richieste del Controllo account utente, che
  Grillo non può leggere.

## Non obiettivi

- Account standard. Lì il permesso non porta il lettore al livello delle app da amministratore, quindi nessun
  guadagno: l'installazione resta per l'utente, come oggi. Con un'installazione per tutti gli utenti già presente, il
  supervisore usa il lanciatore solo con il token di un amministratore diviso dal Controllo account utente
  (TokenElevationTypeLimited); un account standard avvia il nucleo con Popen, senza uiAccess.
- Desktop sicuro: la richiesta del Controllo account utente, la schermata di blocco, la schermata di accesso.
  Serve una copia registrata in Accessibilità di Windows, come fa NVDA: è un progetto a parte.
- Firmare l'installatore. Resta senza firma, come oggi.
- Componenti aggiuntivi o codice dell'utente nel nucleo.

## Anti-obiettivi: falliremmo anche se tecnicamente funzionasse

- **Un varco per i programmi dell'utente.** Un programma normale, a livello medio, non deve mai poter far girare
  codice nel nucleo con il permesso, né fargli mandare tasti o clic a una finestra da amministratore.
  Le vie possibili:
  - codice o librerie caricati da cartelle scrivibili dall'utente;
  - variabili d'ambiente;
  - comandi dal canale;
  - un aggiornamento non verificato da un processo protetto;
  - la chiave privata del certificato rimasta sul PC.
- **Nessun lettore.** Se il lanciatore con il permesso non parte, per qualsiasi motivo, Grillo deve parlare
  lo stesso: il nucleo parte come oggi, senza permesso, e lo dice una volta.
- **Un installatore che l'antivirus blocca, o che fa domande incomprensibili.**
- **Una richiesta del Controllo account utente a ogni aggiornamento.**

## Vincoli verificati con la prova (2026-12-12, Windows 10 22H2)

- Un certificato auto-firmato, creato sul PC e messo in `LocalMachine\Root`, basta. Non serve la marca temporale.
  Il permesso dà il livello alto con token non elevato: il lettore legge Gestione attività e il suo hook riceve i
  tasti.
- `CreateProcess` (e quindi `subprocess.Popen`) del lanciatore fallisce con errore 740. `ShellExecuteEx` funziona.
- I figli avviati con `CreateProcess` non ereditano il permesso: girano a livello medio.
- Un processo a livello medio non può chiudere il lettore: «Accesso negato».
- Windows Defender non segnala niente.
- Non verificato:
  - Windows 11 24H2, dove il permesso sparisce se si lancia con il percorso corto `C:\PROGRA~1\…`;
  - gli altri antivirus.

## Approcci considerati

| | Come | Perché sì / no |
|---|---|---|
| A | Modello NVDA, lanciatore firmato con un certificato comprato (Certum Open Source, circa 49 €) | Scartato per ora: l'utente non vuole costi. Resta la strada futura: il disegno sotto la permette |
| **B (scelto)** | Modello NVDA, lanciatore firmato con un certificato generato sul PC all'installazione e chiave distrutta | Gratuito, provato. Rischio: antivirus diversi da Defender |
| C | Aiutante da amministratore avviato da un'attività pianificata | Scartato: dà a Grillo i pieni poteri di amministratore, molto più di `uiAccess`, e serve un secondo lettore |

## Il disegno

### 1. Due modi d'installazione, scelti da soli

Un solo installatore (`installatore/grillo.iss`), che parte come oggi senza permessi:

- **L'utente è amministratore** (membro del gruppo Administrators, anche con token diviso):
  - la voce dell'installatore annuncia la richiesta di Windows e dice cosa premere;
  - l'installatore si rilancia con `/ALLUSERS` tramite `ShellExecute` «runas»;
  - se la persona conferma, l'istanza elevata installa **per tutti gli utenti** in `{autopf}\Grillo` (`Program
    Files`), e questa si chiude;
  - se la persona rifiuta o qualcosa fallisce, si prosegue **per l'utente** come oggi, e la voce dice in una frase
    che le app da amministratore non si leggeranno.
- **L'utente non è amministratore:** si installa per l'utente come oggi, senza chiedere niente. Con una password
  di un altro amministratore si installerebbe nel profilo sbagliato, e comunque senza guadagno.

Nell'installazione per tutti gli utenti, le impostazioni restano per utente in `%APPDATA%\Grillo`, come oggi.
L'avvio all'accesso e il desktop restano per l'utente che installa.

**Chi passa da per utente a per tutti gli utenti.** Chi ha già Grillo in `%LOCALAPPDATA%` e reinstalla da
amministratore passa alla nuova installazione:

- l'installazione per l'utente viene tolta: file, collegamenti, voce di disinstallazione, collegamento di avvio
  all'accesso;
- impostazioni, chiavi e memoria in `%APPDATA%` restano;
- le voci Piper già scaricate si copiano.

Non devono restare due Grillo che si contendono il mutex.

### 2. Il certificato sul PC

Nell'installazione per tutti gli utenti, dopo la copia dei file, l'installatore elevato:

1. crea un certificato auto-firmato **unico per quel PC**: soggetto fisso, per esempio
   `CN=Grillo (firma locale di questo PC)`; uso esteso solo firma del codice; RSA 3072, SHA-256, 20 anni; chiave
   **non esportabile** nell'archivio della macchina;
2. lo mette in `LocalMachine\Root`;
3. firma `grillo_lettore.exe` (Authenticode, SHA-256, senza marca temporale);
4. **cancella la chiave privata** e il certificato da `LocalMachine\My`, poi controlla che non ci siano più;
5. scrive l'impronta in `HKLM\Software\Grillo` (`CertificatoLocale`);
6. toglie la radice della firma precedente, letta da quella chiave, se c'era.

Ogni installazione completa rifà tutto: non serve mai conservare la chiave. La disinstallazione toglie la radice.

Se un passo fallisce, l'installazione si completa lo stesso. Il lanciatore resta senza firma, quindi senza
permesso: Grillo funziona come oggi, e lo dice (sezione 4).

**Per il futuro:** se nel pacchetto `grillo_lettore.exe` è già firmato da un'autorità pubblica valida, i passi
1–6 si saltano.

### 3. Il lanciatore `grillo_lettore.exe`

Un piccolo programma C, compilato con MinGW come `nativo/nvdactl/` e committato già compilato (senza firma) in
`nativo/`.

- **Manifest:** `<requestedExecutionLevel level="asInvoker" uiAccess="true"/>`.
- **Posizione:** nella cartella `python\` dell'installazione, accanto a `python312.dll`, così Python trova la sua
  libreria standard come `python.exe`.
- **Cosa fa:** carica `python312.dll` **per percorso completo** dalla propria cartella e avvia l'interprete
  isolato (`-I`):
  - niente variabili `PYTHON*`;
  - niente pacchetti dell'utente;
  - niente cartella corrente in `sys.path`.

  `sys.path` contiene solo cartelle dell'installazione. Esegue `grillo --core` e nient'altro: qualsiasi argomento
  ricevuto viene ignorato.
- **L'ambiente:** il nucleo ha bisogno di `GRILLO_CHANNEL` e delle variabili di Grillo che il supervisore gli
  passa oggi. Il lanciatore inoltra solo le variabili `GRILLO_*` di un elenco chiuso, e nessuna può indicare
  file con codice. Se `ShellExecuteEx` non passa l'ambiente del chiamante, la chiave del canale si passa
  in un altro modo. **Da verificare nel primo passo.**

  **Modificato in costruzione (2026-12-13, dopo la prova dal vivo del Task 11).** AppInfo non passa l'ambiente del
  chiamante: il nucleo uiAccess riceveva l'ambiente predefinito dell'utente, senza `GRILLO_CHANNEL`, e il supervisore
  ripiegava sempre. Ora il supervisore scrive le variabili dell'elenco chiuso in un file d'avvio dell'utente,
  `%LOCALAPPDATA%\Grillo\avvio\<uuid4>.json` (file nuovo, mai sovrascritto), e passa sulla riga di comando solo
  l'uuid, mai la chiave. Il lanciatore controlla che sia un uuid4 e lo dà al nucleo (`--start-file`). Il nucleo apre
  il file per handle senza seguire reparse point e controlla: percorso finale sotto il `LOCALAPPDATA` di
  `SHGetKnownFolderPath` (niente giunzioni; la cartella nota viene da HKCU, non dal token: la garanzia vera è il
  proprietario), proprietario l'utente del token, un solo collegamento, al massimo
  64 KiB. Poi lo legge e lo cancella dallo stesso handle e applica solo i nomi dell'elenco. Se qualcosa non torna,
  diario e codice 3: il ripiego di sempre. Il supervisore cancella i file d'avvio rimasti da più di un minuto.
  Dettagli in `nativo/lettore/LEGGIMI.md` e in `docs/compat-contracts.md` 14.15.
- Non avvia né assistente, né interfaccia, né supervisore: quelli restano `pythonw.exe` normali.

### 4. Il supervisore (`grillo/supervisor.py`)

- **Come avvia il nucleo.** Se l'installazione è per tutti gli utenti, `grillo_lettore.exe` c'è e il token è quello di
  un amministratore diviso dal Controllo account utente, non elevato, lo avvia con `ShellExecuteEx`. La firma non la
  controlla il supervisore: se manca o non è valida, Windows rifiuta il permesso e `ShellExecuteEx` fallisce (o il
  nucleo dice di non avere uiAccess), e si ripiega come sotto. Usa il **percorso lungo** e la cartella di lavoro dell'installazione, e tiene
  l'handle del processo (`SEE_MASK_NOCLOSEPROCESS`) per sapere quando esce. Altrimenti lo avvia come oggi, con
  `Popen`.
- **Se il lanciatore non parte**, oppure parte ma il nucleo dice di non avere il permesso (sotto), il supervisore
  avvia subito il nucleo normale. La frase «Non posso leggere le app avviate come amministratore» si dice una sola
  volta per sessione, e va anche nel diario e nella diagnostica.
- **Il nucleo bloccato.** Il supervisore non può più chiudere il nucleo con il permesso. Il controllo «nessun
  segno di vita per `STUCK_AFTER` secondi» (oggi `f.process.kill()`) si sposta: lo fa un thread di guardia dentro
  il nucleo, che si chiude da solo con `TerminateProcess` come fa già in chiusura. Il supervisore se ne accorge e
  lo riavvia. Per il nucleo senza permesso può restare anche il controllo di oggi.
- **Le altre chiusure.** Oggi usano `kill()`: aggiornamento, uscita, mutex. Diventano richieste sul canale («esci»),
  con il nucleo che si chiude da sé entro `EXIT_TIME`.

### 5. Il nucleo

- **Sapere in che modo si gira.** Una funzione in stile `hasUiAccess()` di NVDA legge `TokenUIAccess`, cioè la
  classe 26 di `GetTokenInformation`. Il nucleo la manda al supervisore insieme a «pronto».
- **Il canale non può comandare input** (`grillo/core.py`, `grillo/reader.py` `_channel`). Con il permesso, il
  messaggio `comando` esegue solo i comandi di un **elenco chiuso**: quelli che leggono o parlano, e che non
  generano input. Sono esclusi:
  - tasti, clic e movimenti del mouse;
  - lo spostamento del focus di sistema;
  - l'incolla;
  - qualsiasi azione su un'altra app.

  **Quando vale** (decisione dell'utente del 2026-12-12): il limite vale solo se in primo piano c'è una finestra da
  amministratore (elevata). Si controlla subito prima di eseguire il comando, e di nuovo subito prima di ogni
  tasto o clic generato. Altrove i comandi dal canale, compresi quelli detti all'assistente, funzionano come oggi.
  Resta un piccolo margine se il primo piano cambia tra il controllo e l'input, ed è accettato. Quando un comando
  viene rifiutato, il lettore dice una frase breve, una volta per comando: «Nelle app da amministratore questo
  comando si dà dalla tastiera».

  L'elenco va scritto nel codice, con una prova che fallisce se si aggiunge un comando nuovo senza classificarlo.
  Gli altri messaggi (`parla`, `suono`, `conferma`, `impostazioni_cambiate`, `esci`...) restano come sono:
  parlano o cambiano lo stato del lettore, non mandano input.
- **Il contesto per l'assistente.** `contesto?` restituisce anche il testo delle finestre da amministratore, come
  per le altre, perché è la persona stessa a chiedere. Proposta del 2026-12-12, non contestata dall'utente. Dove si parla della
  privacy dell'assistente va scritto che quel testo può arrivare al modello.
- **Cosa il nucleo legge dall'utente.** Impostazioni, `keys.json`, dizionario, etichette, criteri in
  `%PROGRAMDATA%` restano dati. Va controllato che **nessuna** impostazione o criterio indichi:
  - un programma da avviare;
  - una libreria da caricare;
  - un modulo Python;
  - un modello da una cartella dell'utente.

  Dove ce ne sono, con il permesso si ignorano.
- **I figli.** `grillo_nvdactl.exe` gira a livello medio senza permesso, perché i figli non lo ereditano. Va
  verificato che le app parlino ancora a Grillo attraverso il servizio di NVDA. Se non funziona, si sceglie in
  fase di piano tra lanciarlo da un processo medio e accettare il limite.

### 6. `grillo/key_guard.py`

Oggi, con un'app da amministratore in primo piano, il guardiano considera normale che l'hook non riceva tasti.
Con il permesso i tasti arrivano: quell'eccezione vale solo quando il nucleo **non** ha il permesso.

### 7. Aggiornamenti e voci senza richieste di Windows

In `Program Files` il supervisore non può scrivere. Si aggiunge un'**attività pianificata di sistema**, creata
dall'installatore per tutti gli utenti:

- **Identità:** nome fisso `Grillo\Aggiorna`; gira come SYSTEM; nessun orario; chiunque abbia fatto l'accesso al PC
  può avviarla ma non modificarla.
- **Cosa esegue:** `python\python.exe -I -m grillo.installa_passi --apply-pending --folder "<installazione>"`, con
  il codice dell'installazione protetta.
- **Cosa legge:** una sola cartella d'arrivo, `%PROGRAMDATA%\Grillo\arrivo`, dove gli utenti possono scrivere.
  Considera **non fidato** tutto quello che trova. Prima di toccare qualsiasi cosa:
  1. lo copia in una cartella che solo SYSTEM e gli amministratori possono scrivere;
  2. rifà da sé la verifica Ed25519 del manifesto, con le chiavi pubbliche del codice installato;
  3. controlla lo SHA-256 dello zip, la `BASE` e i pacchetti minimi, e che lo zip non contenga binari;
  4. rifiuta una versione più vecchia di quella installata;
  5. applica come oggi (`grillo.nuova` → `grillo`, la vecchia in `grillo.vecchia`).
- **Il ritorno alla versione precedente** che oggi fa `avvio.py` passa da lì: usa solo `grillo.vecchia`, che è
  protetta.
- **Le voci Piper** del catalogo si installano in `modelli\piper` dalla stessa attività. Lo SHA-256 viene dal
  catalogo nel codice installato, non dalla cartella d'arrivo.
- **Il supervisore** scarica e verifica come oggi, mette i file nella cartella d'arrivo, avvia l'attività
  (`schtasks /run` o l'API del Task Scheduler) e aspetta l'esito, che l'attività scrive in un file di stato.
  Dopo, il riavvio di Grillo e i messaggi a voce restano come in `grillo/updater.py`.
- **Nell'installazione per utente** non cambia niente.

Nell'installazione per tutti gli utenti `avvio.py` non deve più scrivere nella cartella dell'installazione:
legge lo stato e avvia. I file `.pyc` sono preparati dall'installatore e dall'attività, perché Python non può
scrivere `__pycache__` in `Program Files`.

**Modificato in costruzione (2026-12-13, dopo la revisione del Task 7).** Non c'è più una cartella d'arrivo
comune in `%PROGRAMDATA%`. In una cartella dove tutti scrivono, un utente può prendere per primo il nome di un altro
(un DoS che nessuna ACL chiude). E se SYSTEM ci cancellasse qualcosa per percorso, con una giunzione scambiata al
momento giusto cancellerebbe quello che sceglie l'utente.

- **Dove scrive ogni utente.** La cartella d'arrivo è per utente, nel suo profilo, dove gli altri non scrivono:
  `%LOCALAPPDATA%\Grillo\arrivo\richiesta.json`, la richiesta con un `id` uuid4, e accanto i file della richiesta
  sotto nomi fissi.
- **Chi pulisce.** SYSTEM non scrive, non rinomina e non cancella mai niente lì: pulisce chi chiede.
- **Come l'attività trova le richieste.** Non ha bisogno di sapere chi l'ha avviata:
  - guarda gli utenti delle sessioni attive (`WTSEnumerateSessions`, `WTSQueryUserToken`), solo SID di account
    utente (`S-1-5-21-…` e `S-1-12-1-…`), ognuno una volta. Chiede aggiornamenti solo chi ha Grillo aperto, quindi
    è collegato;
  - serve al massimo un numero fisso di richieste per esecuzione, e scrive nel diario quante ne restano.
- **Come l'attività legge ogni file: come quell'utente** (terzo giro della revisione). Con il token della sua
  sessione, duplicato per l'impersonazione, il thread di lettura chiama `ImpersonateLoggedOnUser`. La cartella è
  `SHGetKnownFolderPath(FOLDERID_LocalAppData, 0, token)`, quindi funzionano anche le cartelle note spostate. Così
  una giunzione verso `\RPC Control` e un collegamento del gestore oggetti verso una condivisione autenticano come
  l'utente, mai come il computer (niente relay NTLM sui PC in dominio), e nessun file che l'utente non vede si può
  leggere. Apre ogni file per handle, senza seguire reparse point e con sola identificazione. Sull'handle controlla:
  - che sia un file normale con un solo collegamento;
  - che il percorso finale (`GetFinalPathNameByHandle`) sia esattamente quello atteso sotto quella cartella;
  - che il proprietario sia quell'utente o il gruppo Administrators (il suo supervisore elevato);
  - che la dimensione resti sotto un limite.

  Poi `RevertToSelf`, prima di qualsiasi scrittura: la copia per contenuto in `stato\lavoro` la fa SYSTEM, leggendo
  dall'handle aperto come utente. Se qualcosa non torna, si rifiuta solo quella richiesta; una lettura che fallisce
  (un `LockFileEx` dell'utente) è un rifiuto.
- **Tempo massimo.** Apertura e copia dei file di ogni sessione girano in un thread di lavoro, al massimo 30 secondi
  (un oplock senza conferma o una condivisione che non risponde bloccherebbero l'attività per sempre). Allo scadere:
  `CancelSynchronousIo` su quel thread, la richiesta abbandonata (esito `tempo_scaduto` se se ne conosce l'`id`), il
  diario, e si passa alla sessione dopo. Il thread è daemon e l'attività chiude con `os._exit`. Ogni richiesta è
  dentro un `except Exception`: un errore con un utente non ferma gli altri.
- **Ordine ed esiti.** Le richieste si servono una per volta, dalla più vecchia; una richiesta già servita, con lo
  stesso `id`, non si serve di nuovo. L'esito va in un file nuovo, `stato\esiti\<SID>.<id>.json`, mai al posto di
  un file che l'utente può aprire, e il supervisore legge il file con il suo `id`. Gli esiti vecchi di quel SID li
  cancella SYSTEM per handle (`DELETE`, `FILE_FLAG_OPEN_REPARSE_POINT`, errori ignorati): `esiti` è di SYSTEM e gli
  utenti non possono crearci niente. Due richieste della stessa sessione si aspettano (il mutex
  `Local\GrilloRichiesta`): c'è un solo `richiesta.json` per utente.
- **Prima di scrivere.** `%PROGRAMDATA%\Grillo` e `stato` devono essere cartelle vere di SYSTEM o degli
  amministratori; altrimenti l'attività esce senza scrivere nulla. Il proprietario non basta: ereditando l'ACL di
  `ProgramData` gli utenti possono creare cartelle lì dentro (con CREATOR OWNER) e farne un loro mount point. Quindi,
  a ogni esecuzione e prima del diario, l'attività mette lei stessa una DACL protetta, senza ereditarietà, dall'alto
  in basso e per handle (`SetSecurityInfo`):
  - `Grillo`: SYSTEM e Administrators controllo completo, Users lettura ed esecuzione;
  - `stato`, `esiti`, `lavoro` e ogni altra cartella sotto: SYSTEM e Administrators, senza Users. Gli utenti
    arrivano al loro esito per nome (il privilegio «Ignora controllo traversata» ce l'hanno tutti);
  - ogni `esiti\<SID>.<id>.json`: lettura per quel SID, più SYSTEM e Administrators;
  - `stato\scartate.json`: le versioni scartate, l'unico altro file che gli utenti leggono (così il loro Grillo non
    le propone di nuovo). Lo pubblica `--go-back` come file nuovo, con la DACL già messa, e lo sostituisce con un
    tempo massimo (un oplock dell'utente non lo blocca).

  **Quello che un utente ha messo lì non si cancella mai** (quarto giro): per percorso, con un oplock e una
  giunzione, l'utente sceglierebbe cosa cancella SYSTEM. Se in `Grillo`, `stato`, `esiti` o `lavoro` c'è una voce
  estranea (proprietario diverso da SYSTEM o Administrators, un reparse point, un file con più collegamenti),
  l'attività si ferma senza servire niente (codice 3) e il diario dice quale voce va tolta, se il diario stesso non è
  quella voce. Lo stesso fa `--go-back` (codice 5). La pulizia la fa l'installatore (Task 8): rinomina tutta
  `%PROGRAMDATA%\Grillo` in `Grillo.<casuale>` (il rename non segue niente) e la ricrea con la DACL protetta già
  nella `CreateDirectory`. L'attività cancella solo quello che ha creato lei: `lavoro`, gli esiti vecchi.
  L'installatore mette la stessa DACL; l'attività la fa valere. `--go-back` controlla anche che Grillo non sia aperto
  per un altro utente.
- **Dove si estrae l'aggiornamento.** In `grillo.nuova`, accanto a `grillo`, sullo stesso volume e con le ACL di
  `Program Files`.
- **Scambio interrotto.** Se manca `grillo` ed esiste `grillo.vecchia`, l'attività lo ripara.

**Decisione dell'utente (2026-12-13): solo un amministratore torna indietro.** Si toglie la regola dei 7 giorni, che
sarebbe arbitraria e un dato in più da tenere.

- **L'attività di sistema non torna mai indietro.** Rifiuta `torna_indietro`.
- **Il ritorno è un comando da amministratore.** `python -I -m grillo.installa_passi --go-back --folder
  <root>`, elevato: un passo solo, e la versione viene scartata.
- **Dal menu di Grillo.** Per tutti gli utenti, la voce «torna alla versione precedente» avvia quel comando con
  `runas`, dopo aver detto «Serve la conferma di un amministratore: si apre la finestra di Windows.». La finestra
  del Controllo dell'account utente sta sul desktop sicuro e nessun lettore senza servizio la legge. Se viene
  annullata, Grillo dice che serve un amministratore.
- **Se `grillo` non parte.** `avvio.py` non torna indietro e non chiede niente all'attività. Lo scrive nel diario e
  in un messaggio, che dice che un amministratore può tornare indietro dal collegamento «Grillo - versione
  precedente» (non «Grillo: …»: i due punti non sono ammessi in un nome di file) nel menu Start, creato dall'installatore.

### 8. Disinstallazione

Toglie:

- i file;
- l'attività `Grillo\Aggiorna`;
- la radice del certificato, con l'impronta letta da `HKLM\Software\Grillo`;
- `%PROGRAMDATA%\Grillo` e `HKLM\Software\Grillo` (le cartelle d'arrivo stanno nei profili: le toglie
  ogni utente con i suoi dati).

I dati degli utenti si tolgono come oggi, solo su richiesta e solo quelli di chi disinstalla.

### 9. Documenti

- `docs/reader.md` e `docs/it/lettore.md:314`: i limiti diventano «legge le app da amministratore con
  l'installazione per tutti gli utenti, su account amministratore; mai la schermata di blocco né la richiesta del
  Controllo account utente».
- `docs/installer.md` e `docs/it/installatore.md`: togliere il non-obiettivo «nessun installatore per tutti gli
  utenti», e descrivere i due modi e il certificato locale. Dire chiaramente che Grillo aggiunge una radice
  limitata alla firma del codice, perché, e come toglierla.
- `docs/updates.md` e `docs/it/aggiornamenti.md`: l'attività `Grillo\Aggiorna`.
- `docs/compat-contracts.md`: nuovi nomi da non cambiare più, cioè il soggetto del certificato,
  `HKLM\Software\Grillo`, `Grillo\Aggiorna`, la cartella d'arrivo, `grillo_lettore.exe` e `--apply-pending`.
- In tutti i documenti: inglese di base, italiano in `docs/it`.

### 10. Casi particolari (scelte mie, dopo la lettura di un revisore)

- **I dati che oggi stanno nella cartella dell'installazione.** Si tratta di:
  - la memoria dell'assistente (`memory.py`, `ROOT/memoria`);
  - i diari (`ROOT/logs`);
  - `overlay.ini`;
  - lo stato degli aggiornamenti.

  In tutti e due i modi diventano per utente, in `%LOCALAPPDATA%\Grillo`. Nell'installazione per utente è la stessa
  cartella di oggi, quindi lì non cambia niente. Nel passaggio a per tutti gli utenti restano dove sono: la
  disinstallazione dell'installazione per utente non li tocca.
- **I modelli scaricati mentre Grillo gira.**
  - Whisper lo usa solo l'assistente, a livello medio: va in una cartella per utente
    (`%LOCALAPPDATA%\Grillo\modelli\whisper`).
  - Kokoro e Piper li carica il nucleo con il permesso: si installano solo dall'attività `Grillo\Aggiorna`, in
    `modelli\`. Il nucleo non carica mai un modello da una cartella dell'utente.
  - Gli SHA-256 di Kokoro, oggi senza impronta fissa, vanno messi nel codice, come per il catalogo delle voci Piper.
- **Prova e ritorno indietro.** Lo stato della prova (`in_prova`, versioni scartate, esito) sta in
  `%PROGRAMDATA%\Grillo\stato`, che scrive solo l'attività.
  - Il supervisore può chiedere «torna indietro». L'attività lo fa solo verso `grillo.vecchia`, che è già stata
    verificata, e solo un passo. Peggio di così non si può andare: chi lo chiede può al massimo far tornare la
    versione precedente.
  - La regola «mai una versione più vecchia» vale per quello che arriva da fuori, non per `grillo.vecchia`.
  - L'attività applica subito quando le si chiede. Il supervisore la chiama con il suo Grillo ancora aperto (i
    processi di chi chiede non contano, vedi sotto), e riavvia Grillo solo dopo «applicato»: lo scambio tocca le
    cartelle del codice, che i moduli già caricati non tengono aperte.
- **Più utenti sullo stesso PC.**
  - L'attività rifiuta di applicare se un Grillo di quell'installazione gira per un altro utente, in qualsiasi
    sessione. Riprova alla richiesta successiva; SYSTEM vede i processi di tutte le sessioni. I processi di chi
    chiede, in qualsiasi sua sessione, non contano.
  - Valgono `updates.mode` di chi chiede e i criteri della macchina.
  - Il menu Start e Ctrl+Alt+G sono per tutti gli utenti. L'avvio all'accesso e l'icona sul desktop sono solo
    per chi installa.
- **Installazioni silenziose.** Con `/SILENT` o `/VERYSILENT` non si chiede mai l'elevazione: si installa per
  l'utente, a meno che `/ALLUSERS` sia già dato da un contesto elevato, come negli strumenti dei reparti IT. In quel
  caso niente avvio all'accesso né desktop per l'account che installa.
- **Installazioni per utente di altri account.** Si lasciano stare. Il mutex è per sessione, quindi non si
  disturbano. Il documento dell'installatore lo dice.
- **Il lanciatore parte ma il nucleo è senza permesso** (24H2, firma tolta da un antivirus): il supervisore lo
  ricorda finché resta aperto e usa il nucleo normale. Ritenta al prossimo avvio di Grillo e scrive la causa nel
  diario e nella diagnostica.

## Prove

- **Su macOS e in CI**, le prove che non toccano Windows:
  - elenco chiuso dei comandi;
  - scelta del modo di avvio;
  - verifica della cartella d'arrivo con file manomessi, versione più vecchia, zip con binari, firma sbagliata;
  - ritorno alla versione precedente.
- **Su elitedesk via SSH, con le prove `*_windows.py`:**
  - `TokenUIAccess`;
  - avvio con `ShellExecuteEx`;
  - guardia del nucleo bloccato;
  - attività di sistema;
  - installazione e disinstallazione silenziose nei due modi.

  Il certificato di prova e `Program Files` su elitedesk sono modifiche di sicurezza: ogni volta si chiede
  all'utente.
- **Dal vivo su elitedesk:** Grillo intero, con Gestione attività da amministratore. Si verifica che il lettore la
  legga, che i tasti di Grillo funzionino lì, e che un `comando` mandato sul canale da un processo medio non generi
  input.
- **Restano aperti:** Windows 11 24H2 (percorso corto), un antivirus diverso da Defender, un account standard.

## Lasciato a chi costruisce

- Come si fa la firma: PowerShell da Inno, come nella prova, oppure un passo in Python o in C.
- Come si passa al nucleo la chiave del canale, se l'ambiente non passa (deciso: il file d'avvio, sezione 3).
- Come il supervisore avvia e attende l'attività: `schtasks` o API COM.
- Il formato del file di stato dell'attività.
- L'ordine dei passi nel piano, purché ogni passo lasci Grillo funzionante nell'installazione per utente.
