# Installatore firmato (progetto)

Stato: realizzato e provato su Windows (installazione e disinstallazione silenziose). **Senza firma** per ora: SignPath non ha accettato la richiesta; le release hanno l'installatore `Grillo-Setup-X.Y.Z-unsigned.exe`, con il suo SHA-256. La prova con un lettore di schermo è del proprietario. Torna al [README](../../README.it.md).

## Perché

Prima dell'installatore chi riceveva Grillo estraeva uno zip da 1,6 GB e apriva «Install Grillo.cmd» («Installa
Grillo.cmd» nella 0.1.x): un file che non si può firmare,
quindi Windows e l'antivirus avvisano, e l'avviso va superato da tastiera. Si voleva un solo file,
`Grillo-Setup-X.Y.Z.exe`, firmato con un certificato riconosciuto, che si installa con le pagine standard di
Windows (collaudate da anni con NVDA e JAWS), costruito in modo ripetibile dal codice pubblico.

## Obiettivi

- Un installatore Inno Setup che sostituisce lo zip con il `.cmd` come modo normale di ricevere Grillo.
- Firma con il certificato della SignPath Foundation (gratuita per i progetti open source), fatta da una
  build in GitHub Actions, che parte quando si pubblica una release.
- Build ripetibile: versioni delle librerie bloccate in un file per Windows, e `THIRD_PARTY.md`
  generato da quel file.
- Compatibile con l'aggiornatore del solo codice ([aggiornamenti.md](aggiornamenti.md)) e con la cartella per utente.

## Non obiettivi

- Nessun certificato commerciale e nessun pagamento. Nessuna garanzia che SmartScreen smetta di avvisare:
  la reputazione si costruisce col tempo, anche con la firma.
- Nessun installatore per tutti gli utenti del PC (servirebbero i permessi di amministratore): si resta
  nella cartella dell'utente.
- Non si firma l'aggiornamento del solo codice: lo protegge la firma Ed25519, e non contiene eseguibili.

## Come funziona

**L'installatore** (`installatore/grillo.iss`, compilato con Inno Setup, pagine in inglese o in italiano):
- non chiede permessi di amministratore (`PrivilegesRequired=lowest`) e installa in `%LOCALAPPDATA%\Grillo`;
- contiene lo stesso albero che produce `tools/create_package.py` (`python\`, `grillo\`, `modelli\`,
  `avvio.py`, licenze), compresso con LZMA2;
- se Grillo è aperto, usa il «chiudi le applicazioni» di Inno, con la finestra standard;
- dopo la copia prepara i `.pyc` di Python come fa `installa.py`, toglie gli avanzi di vecchi aggiornamenti
  (`grillo.vecchia`, `aggiornamenti`) e crea i collegamenti nel menu Start: «Grillo» (che lancia
  `python -m avvio`, con il tasto **Ctrl+Alt+G**), «Impostazioni di Grillo» (`python -m grillo --settings`) e
  «Disinstalla Grillo». I nomi di questi due seguono la lingua scelta dall'installatore: in inglese sono «Grillo
  Settings» e «Uninstall Grillo». Una reinstallazione nell'altra lingua li sostituisce, non ne aggiunge altri due;
- una casella, accesa di base, per l'avvio di Grillo all'accesso a Windows, una, accesa di base, per l'icona sul
  desktop, e una per avviarlo alla fine. Una reinstallazione o un aggiornamento tiene le scelte di prima; l'icona
  sul desktop è accesa di base solo alla prima installazione: in un aggiornamento l'opzione del desktop è spenta, e un
  collegamento già sul desktop resta dov'è. Così aggiornare un'installazione che non la offriva
  (0.1.1-0.1.10) non ne aggiunge una. Il tasto Ctrl+Alt+G sta sul collegamento del menu Start, che c'è sempre:
  Windows legge questi tasti solo dai collegamenti nel menu Start e sul desktop, e funziona anche senza l'icona;
- la disinstallazione (`unins000.exe`) toglie la cartella, e chiede se togliere anche impostazioni, memoria delle
  app e chiavi nella Gestione credenziali. **La risposta predefinita è «No», anche in modalità silenziosa:** chi
  disinstalla per reinstallare, o uno strumento che lo fa in silenzio, non perde le sue chiavi. Per toglierle senza
  domande: `unins000.exe /VERYSILENT /CLEANDATA=yes` (vale anche `/PULISCIDATI=si`, l'unico che conosce il
  disinstallatore di una versione installata prima).

**La voce dell'installatore** (`installatore/voce.iss`, incluso in `grillo.iss`). Chi installa Grillo per la prima
volta spesso non ha ancora un lettore di schermo. L'installatore e il disinstallatore dicono da soli, con una voce
di Windows nella lingua dell'installatore (SAPI, nessun file in più), a che pagina si è e che cosa premere:
- all'apertura la versione e «Invio per andare avanti, Esc per annullare»; poi ogni pagina (cartella, opzioni con
  lo stato della casella dell'avvio automatico, «tutto pronto»), l'avanzamento a quarti durante la copia, la
  preparazione di Python e la fine;
- nella disinstallazione la conferma, la domanda sui dati («la risposta già scelta è No») e «Grillo è stato tolto»;
- **tace se un lettore di schermo è aperto** (NVDA, JAWS, Assistente vocale, o un lettore che si dichiara a Windows,
  Grillo compreso finché non viene fermato) e in modalità silenziosa;
- per provarlo senza ascoltare: `/VOICELOG=file` (o `/VOCELOG=file`, il nome della 0.1.x) scrive ogni frase in quel
  file, a volume zero, anche con `/VERYSILENT`.
- Limiti: non segue ogni Tab dentro una pagina e non dice i messaggi d'errore di Inno; gli avvisi di Windows prima
  dell'installatore (SmartScreen) non dipendono da Grillo.

**La lingua.** Le pagine dell'installatore sono in inglese o in italiano (`Default.isl` e `Italian.isl` di Inno).
Inno sceglie dalla lingua dell'interfaccia di Windows, senza chiedere: italiano per ogni variante dell'italiano,
inglese per tutte le altre lingue. I testi dell'installatore (caselle, pagina informativa, nomi dei collegamenti,
la voce) sono nella sezione `[CustomMessages]` di `grillo.iss`, nelle due lingue. Il disinstallatore parla la lingua
dell'installazione. E
Grillo parte nella lingua di Windows (impostazione `general.language`, `auto` di base: vedi
[configurazione.md](configurazione.md#lingua)).

**La build** ([.github/workflows/rilascio.yml](../../.github/workflows/rilascio.yml)), che `tools/publish_release.py` avvia dopo aver creato la bozza di release:
1. runner Windows di GitHub, Python 3.12, librerie dal file di versioni bloccate;
2. `tools/download_models.py`, `tools/create_package.py` e la compilazione con `iscc`;
3. l'installatore va a SignPath con l'azione ufficiale, che lo firma e lo restituisce;
4. il file firmato si aggiunge alla **bozza** di release, accanto ai tre file dell'aggiornamento firmato con la chiave
   Ed25519, che continua a prepararsi dal computer del proprietario con `tools/publish_release.py`: quella chiave
   non va mai in CI.

**L'ordine di pubblicazione.** Nessuno vede la versione nuova finché il proprietario non preme «Publish release» sulla
bozza: né gli utenti, né l'aggiornatore (che legge solo le release pubblicate). Così un aggiornamento che richiede
il pacchetto completo (`BASE` più alta) non viene annunciato prima che l'installatore ci sia, e se la build o la
firma falliscono non è uscito niente. Lo script crea la bozza con i tre file dell'aggiornamento e avvia la CI con
il commit esatto; la CI aggiunge l'installatore firmato; il proprietario controlla e pubblica.

**La dimensione.** Un asset di una release non supera 2 GiB: l'installatore è di circa 1,5 GiB. `create_installer.py`
si ferma, con un messaggio, se supera 2 GiB meno 64 MiB. Se un modello in più lo facesse sforare, quello più grande
si scarica al primo avvio invece di stare nel pacchetto.

**I modelli bloccati.** `tools/download_models.py` scarica ogni repository di Hugging Face a un commit preciso e
confronta ogni file con il suo SHA-256 in `modelli.sha256`: un file diverso ferma la build. Per aggiornare un
modello si cambia il commit in `REVISIONS` e si rigenera la lista con `--generate-hash`, controllando il diff.

**La CI.** La versione di Inno Setup è fissata (6.7.1, la stessa dell'immagine del runner). Parte solo a mano (`workflow_dispatch`): mai da pull request o da fork, quindi il segreto di SignPath non
è disponibile a codice di altri. Le azioni sono fissate per commit, il token ha permessi di sola lettura tranne
`contents: write` nel solo lavoro che aggiunge il file alla bozza.

**Chi ha già installato dallo zip.** L'installatore va nella stessa cartella e nei collegamenti con gli stessi nomi: li
sostituisce. L'avvio automatico del vecchio installatore (`-m grillo`) si toglie e, con la casella accesa, si rimette
con `-m avvio`. Impostazioni, memoria e log restano. La vecchia disinstallazione dal menu Start è sostituita da
quella di Inno. Da provare su Windows. `requirements-windows.lock` elenca ogni libreria con la versione esatta (generato con
`pip install --dry-run --report` per Windows e Python 3.12). `create_package.py` ne controlla la coerenza.
`tools/generate_third_party.py` rigenera `THIRD_PARTY.md` dal file; la CI controlla che le due cose combacino.

**Chi ha installato la 0.1.x.** I collegamenti della 0.1.x avevano nomi italiani («Impostazioni di Grillo»,
«Disinstalla Grillo») e gli installatori della 0.1.x avevano `-non-firmato` in fondo al nome del file. Un
installatore nuovo toglie i vecchi collegamenti e scrive quelli della sua lingua (in italiano, gli stessi nomi);
impostazioni, chiavi e memoria restano. Anche i file del pacchetto hanno cambiato nome: «Installa Grillo.cmd»,
`LEGGIMI.txt` e `CODICE_SORGENTE.txt` ora sono «Install Grillo.cmd», `README.txt` (in inglese, poi in italiano) e
`SOURCE_CODE.txt`.

**La firma.** Per ottenerla servono: repo pubblico con licenza OSI (c'è), verifica a due fattori per chi firma,
una politica di firma pubblicata (`CODE_SIGNING_POLICY.md`), la riga di ringraziamento nel README e la
richiesta a SignPath. Chi firma risulta «SignPath Foundation». La richiesta e l'attivazione della verifica a due
fattori sono del proprietario del repo, non si fanno da un programma.

## Compatibilità con l'aggiornatore

- La cartella e il collegamento sono quelli che l'aggiornatore già conosce (`grillo\`, `avvio.py`).
- Inno ricorda i file che ha messo: dopo un aggiornamento del solo codice ce ne sono di nuovi o tolti. Per
  questo la disinstallazione cancella l'intera cartella (`[UninstallDelete]`) e non si affida al solo elenco.
- Un nuovo installatore sopra un'installazione già aggiornata riparte da zero e azzera lo stato degli
  aggiornamenti.

## Fasi

1. **Versioni bloccate e `THIRD_PARTY.md` generato** (si può fare e provare qui, su Mac).
2. **Lo script Inno**, il passo di disinstallazione dei dati utente e la prova su Windows. Su Windows serve
   Inno Setup (programma gratuito, `winget install JRSoftware.InnoSetup`): va installato sul PC di prova.
3. **La CI e i documenti** della firma (`CODE_SIGNING_POLICY.md`, README, `docs/`), con la firma ancora
   disattivata finché SignPath non risponde: la build produce un installatore non firmato che si può provare.
4. **Del proprietario:** la verifica a due fattori su GitHub, la richiesta a SignPath, il segreto
   `SIGNPATH_API_TOKEN` nel repo e la prima prova con un lettore di schermo.

## Rischi

- Un installatore da circa 1,6 GB: i runner di GitHub reggono, ma la build è lunga (venti o trenta minuti) e il
  download dei modelli da lì può fallire: lo script ripete e controlla le dimensioni.
- Il disinstallatore `unins000.exe` non sarà firmato (si genera durante la compilazione, prima della firma
  remota): è un limite noto.
- **Da provare con un lettore di schermo:** la domanda della disinstallazione deve essere letta per intero, avere
  «No» come risposta predefinita e non togliere niente se si preme Invio o si chiude la finestra.
- Le pagine di Inno sono collaudate, ma la combinazione con il nostro avvio (collegamenti, aggiornatore,
  disinstallazione dei dati) non è provata finché non la si prova su Windows con un lettore di schermo.
- SignPath può rifiutare o chiedere modifiche alla richiesta; senza firma l'installatore resta utilizzabile
  come file non firmato.

## Per chi mantiene il progetto

- **Installazione per tutti gli utenti fatta da un'IT** (uiAccess, Task 8; il resto del documento si aggiorna con
  il Task 9): `Grillo-Setup-X.Y.Z.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS`, da un processo elevato. Un
  installatore avviato già elevato non tocca il profilo di nessun utente: niente collegamenti sul desktop o all'accesso,
  nessuna installazione per utente tolta, Grillo non si avvia; la pagina di quelle opzioni è nascosta, perché nessuno
  le applicherebbe. Ogni utente trova Grillo nel menu Start comune. La disinstallazione per tutti gli utenti lascia i
  dati di ogni utente nel suo profilo (ognuno li toglie da sé: `python -m grillo.installa_passi --clean-data`); la voce
  lo dice.
- **Provare la build senza pubblicare:** da GitHub, scheda Actions, il workflow dell'installatore
  (`rilascio.yml`), «Run workflow». Produce
  l'installatore non firmato nell'artefatto della build (14 giorni). Il segreto `SIGNPATH_API_TOKEN` non serve.
- **Pubblicare una versione:** `tools/publish_release.py X.Y.Z --key ~/.grillo-firma/uso.key` (`--chiave`,
  l'opzione italiana della 0.2.1 e precedenti, funziona ancora). Crea la bozza e avvia la CI (input `version`,
  `versione` fino alla 0.2.1); quando `gh run list --workflow=rilascio.yml` dice che è finita, apri la bozza e pubblicala.
- **Provarlo in locale su Windows:** `winget install JRSoftware.InnoSetup`, poi `tools\create_package.py`
  e `tools\create_installer.py X.Y.Z`.
- **L'avvio automatico** è acceso di base nell'installatore (scelta del proprietario); chi usa già NVDA o JAWS lo
  toglie nella pagina dell'installatore o nelle impostazioni.
- **Senza firma (oggi):** la CI carica sulla bozza `Grillo-Setup-X.Y.Z-unsigned.exe` e il suo `.sha256`, e scrive l'hash
  nelle note. Il README spiega come superare gli avvisi di Windows. Per costruire la reputazione: pubblicare release, farsi
  conoscere nella comunità, mandare ogni file a Microsoft come falso positivo se l'antivirus lo blocca, e in futuro
  valutare winget. Con una firma commerciale (per esempio Certum Open Source, per le persone fisiche) o con SignPath
  accettato, basta il segreto e la CI firma da sola.
- **Attivare la firma:** (1) verifica a due fattori su GitHub; (2) richiesta a SignPath Foundation (progetto,
  repository, [politica di firma](../../CODE_SIGNING_POLICY.md), in inglese); (3) in SignPath un progetto `grillo` con la politica
  `release-signing` e l'organizzazione collegata a GitHub; (4) nel repo il segreto `SIGNPATH_API_TOKEN` e la
  variabile `SIGNPATH_ORGANIZATION_ID`. Da lì ogni release pubblicata firma e carica l'installatore da sola.
- **Cambiare una libreria:** si rifà la risoluzione di `requirements-windows.lock`, si esegue
  `tools/generate_third_party.py` e si alza `BASE` in `grillo/version.py` se il codice nuovo non gira con le
  librerie vecchie.
