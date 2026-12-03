# Installatore firmato (progetto)

Stato: fasi 1-3 realizzate (versioni bloccate, script Inno, build in CI); la firma e la prova su Windows sono del proprietario. Torna al [README](../README.md).

## Perché

Oggi chi riceve Grillo estrae uno zip da 1,6 GB e apre `Installa Grillo.cmd`: un file che non si può firmare,
quindi Windows e l'antivirus avvisano, e l'avviso va superato da tastiera. Si vuole un solo file,
`Grillo-Setup-X.Y.Z.exe`, firmato con un certificato riconosciuto, che si installa con le pagine standard di
Windows (collaudate da anni con NVDA e JAWS), costruito in modo ripetibile dal codice pubblico.

## Obiettivi

- Un installatore Inno Setup che sostituisce lo zip con il `.cmd` come modo normale di ricevere Grillo.
- Firma con il certificato della SignPath Foundation (gratuita per i progetti open source), fatta da una
  build in GitHub Actions, che parte quando si pubblica una release.
- Build ripetibile: versioni delle librerie bloccate in un file per Windows, e `THIRD_PARTY.md`
  generato da quel file.
- Compatibile con l'aggiornatore del solo codice (`docs/aggiornamenti.md`) e con la cartella per utente.

## Non obiettivi

- Nessun certificato commerciale e nessun pagamento. Nessuna garanzia che SmartScreen smetta di avvisare:
  la reputazione si costruisce col tempo, anche con la firma.
- Nessun installatore per tutti gli utenti del PC (servirebbero i permessi di amministratore): si resta
  nella cartella dell'utente.
- Non si firma l'aggiornamento del solo codice: lo protegge la firma Ed25519, e non contiene eseguibili.

## Come funziona

**L'installatore** (`installatore/grillo.iss`, compilato con Inno Setup, pagine in italiano):
- non chiede permessi di amministratore (`PrivilegesRequired=lowest`) e installa in `%LOCALAPPDATA%\Grillo`;
- contiene lo stesso albero che oggi produce `tools/crea_pacchetto.py` (`python\`, `grillo\`, `modelli\`,
  `avvio.py`, licenze), compresso con LZMA2;
- se Grillo è aperto, usa il «chiudi le applicazioni» di Inno, con la finestra standard;
- dopo la copia prepara i `.pyc` di Python come fa oggi `installa.py`, toglie gli avanzi di vecchi aggiornamenti
  (`grillo.vecchia`, `aggiornamenti`) e crea i collegamenti nel menu Start: «Grillo» (che lancia
  `python -m avvio`), «Impostazioni di Grillo» e «Disinstalla Grillo»;
- una casella, accesa di base, per l'avvio di Grillo all'accesso a Windows, e una per avviarlo alla fine;
- la disinstallazione (`unins000.exe`) toglie la cartella, e chiede se togliere anche impostazioni, memoria delle
  app e chiavi nella Gestione credenziali, come fa oggi la disinstallazione di Grillo.

**La build** (`.github/workflows/rilascio.yml`), quando si pubblica una release su GitHub:
1. runner Windows di GitHub, Python 3.12, librerie dal file di versioni bloccate;
2. `tools/scarica_modelli.py`, `tools/crea_pacchetto.py` e la compilazione con `iscc`;
3. l'installatore va a SignPath con l'azione ufficiale, che lo firma e lo restituisce;
4. il file firmato si aggiunge alla release (`gh release upload`), accanto agli asset dell'aggiornamento
   firmato con la chiave Ed25519, che continua a pubblicarsi dal computer del proprietario con
   `tools/pubblica_release.py`: quella chiave non va mai in CI.

**Le versioni bloccate.** `requirements-windows.lock` elenca ogni libreria con la versione esatta (generato con
`pip install --dry-run --report` per Windows e Python 3.12). `crea_pacchetto.py` ne controlla la coerenza.
`tools/genera_terze_parti.py` rigenera `THIRD_PARTY.md` dal file; la CI controlla che le due cose combacino.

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
- Le pagine di Inno sono collaudate, ma la combinazione con il nostro avvio (collegamenti, aggiornatore,
  disinstallazione dei dati) non è provata finché non la si prova su Windows con un lettore di schermo.
- SignPath può rifiutare o chiedere modifiche alla richiesta; senza firma l'installatore resta utilizzabile
  come file non firmato.

## Per chi mantiene il progetto

- **Provare la build senza pubblicare:** da GitHub, scheda Actions, «Installatore», «Run workflow». Produce
  l'installatore non firmato nell'artefatto della build (14 giorni). Il segreto `SIGNPATH_API_TOKEN` non serve.
- **Provarlo in locale su Windows:** `winget install JRSoftware.InnoSetup`, poi `tools\crea_pacchetto.py`
  e `tools\crea_installatore.py X.Y.Z`.
- **Attivare la firma:** (1) verifica a due fattori su GitHub; (2) richiesta a SignPath Foundation (progetto,
  repository, [politica di firma](../CODE_SIGNING_POLICY.md)); (3) in SignPath un progetto `grillo` con la politica
  `release-signing` e l'organizzazione collegata a GitHub; (4) nel repo il segreto `SIGNPATH_API_TOKEN` e la
  variabile `SIGNPATH_ORGANIZATION_ID`. Da lì ogni release pubblicata firma e carica l'installatore da sola.
- **Cambiare una libreria:** si rifà la risoluzione di `requirements-windows.lock`, si esegue
  `tools/genera_terze_parti.py` e si alza `BASE` in `grillo/versione.py` se il codice nuovo non gira con le
  librerie vecchie.
