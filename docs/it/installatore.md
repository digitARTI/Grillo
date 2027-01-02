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
- Account standard: il permesso `uiAccess` non porterebbe il lettore al livello delle app avviate come amministratore,
  quindi nessun guadagno: per loro l'installazione resta per utente. Se un amministratore ha già installato per tutti
  gli utenti, un account standard usa quell'installazione, ma il suo lettore parte senza il lanciatore con uiAccess,
  come nell'installazione per utente.
- La schermata di blocco e quella di accesso: chiedono più della richiesta di permesso (impostazioni della macchina
  quando non c'è un utente, nessuna password mai letta). Un progetto successivo, che riusa quello che costruisce la
  richiesta.
- Non si firma l'aggiornamento del solo codice: lo protegge la firma Ed25519, e non contiene eseguibili.

## Come funziona

**L'installatore** (`installatore/grillo.iss`, compilato con Inno Setup, pagine in inglese o in italiano):
- parte senza permessi di amministratore (`PrivilegesRequired=lowest`) e di base installa per l'utente in
  `%LOCALAPPDATA%\Grillo`; su un account amministratore chiede da sé, una volta, di installare per tutti gli utenti
  (vedi [L'installazione per tutti gli utenti](#linstallazione-per-tutti-gli-utenti));
- contiene lo stesso albero che produce `tools/create_package.py` (`python\`, `grillo\`, `avvio.py`, licenze,
  `modelli.sha256`), compresso con LZMA2. Non ha voci né modelli: Grillo li scarica solo quando la persona li chiede
  (vedi [Voci e modelli a richiesta](#voci-e-modelli-a-richiesta));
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
- solo alla prima installazione, una prima finestra che chiede con quale voce parla Grillo, e tre caselle, spente di
  base, per l'assistente e le sue voci (vedi [Voci e modelli a richiesta](#voci-e-modelli-a-richiesta));
- la disinstallazione (`unins000.exe`) toglie la cartella, e chiede se togliere anche impostazioni, memoria delle
  app e chiavi nella Gestione credenziali. **La risposta predefinita è «No», anche in modalità silenziosa:** chi
  disinstalla per reinstallare, o uno strumento che lo fa in silenzio, non perde le sue chiavi. Per toglierle senza
  domande: `unins000.exe /VERYSILENT /CLEANDATA=yes` (vale anche `/PULISCIDATI=si`, l'unico che conosce il
  disinstallatore di una versione installata prima).

**La voce dell'installatore** (`installatore/voce.iss`, incluso in `grillo.iss`). Chi installa Grillo per la prima
volta spesso non ha ancora un lettore di schermo. L'installatore e il disinstallatore dicono da soli, con una voce
di Windows nella lingua dell'installatore (SAPI, nessun file in più), a che pagina si è e che cosa premere:
- all'apertura la versione, con i punti a parole («zero punto 2 punto 19»: una voce può prendere 0.2 per una data), e «Invio per andare avanti, Esc per annullare»; poi ogni pagina (cartella, opzioni,
  «tutto pronto»), l'avanzamento a quarti durante la copia, la preparazione di Python e la fine, con il promemoria di
  provare Grillo come amministratore se un programma non si legge bene (c'è anche nella pagina di informazioni). La pagina delle
  opzioni dice quante caselle ha e ognuna con il suo stato; poi le frecce dicono ogni casella a cui arrivano, e Spazio
  dice il nuovo stato;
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

**I workflow su GitHub sono spenti** (dicembre 2026): ogni controllo e ogni build si fanno in locale.
`tools/publish_release.py` crea la bozza senza avviare la CI; l'installatore si costruisce su un PC Windows con gli
stessi passi del workflow qui sotto (`tools\create_package.py --commit SHA`, `tools\create_installer.py X.Y.Z`)
e si aggiunge a mano alla bozza, con il suo `.sha256`. Il workflow resta nel repo per quando la firma con SignPath sarà possibile:
`gh workflow enable Installer` lo riaccende e `publish_release.py --ci` lo avvia.

**La build** ([.github/workflows/rilascio.yml](../../.github/workflows/rilascio.yml)), per ora spenta, che `tools/publish_release.py --ci` avvia dopo aver creato la bozza di release:
1. runner Windows di GitHub, Python 3.12, librerie dal file di versioni bloccate;
2. `tools/create_package.py` e la compilazione con `iscc`;
3. l'installatore va a SignPath con l'azione ufficiale, che lo firma e lo restituisce;
4. il file firmato si aggiunge alla **bozza** di release, accanto ai tre file dell'aggiornamento firmato con la chiave
   Ed25519, che continua a prepararsi dal computer del proprietario con `tools/publish_release.py`: quella chiave
   non va mai in CI.

**L'ordine di pubblicazione.** Nessuno vede la versione nuova finché il proprietario non preme «Publish release» sulla
bozza: né gli utenti, né l'aggiornatore (che legge solo le release pubblicate). Così un aggiornamento che richiede
il pacchetto completo (`BASE` più alta) non viene annunciato prima che l'installatore ci sia, e se la build o la
firma falliscono non è uscito niente. Lo script crea la bozza con i tre file dell'aggiornamento; il
proprietario costruisce l'installatore dal commit esatto, lo aggiunge, controlla e pubblica
([releasing.md](../releasing.md), in inglese).

**La dimensione.** L'installatore è di circa 195 MB: ha Python e le librerie, e nessun modello. Un asset di una release
non supera 2 GiB; `create_installer.py` si ferma, con un messaggio, se supera 2 GiB meno 64 MiB.

**I modelli bloccati.** Ogni modello che Grillo può scaricare ha una revisione fissata, una dimensione e uno SHA-256
nel codice (`grillo/model_files.py`, e `grillo/model_urls.py` per le voci Piper), e devono essere uguali a
`modelli.sha256` (lo controlla `tests/test_model_files.py`). `modelli.sha256` va nel pacchetto.
`tools/download_models.py` resta per lo sviluppo: scarica ogni repository a un commit preciso e confronta ogni file con
`modelli.sha256`. Per aggiornare un modello si cambia il commit in `REVISIONS` e si rigenera la lista con
`--generate-hash`, controllando il diff; un `modelli.sha256` nuovo vuole una `BASE` più alta.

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

## L'installazione per tutti gli utenti

Perché: un'app avviata come amministratore è invisibile a un lettore di schermo senza il permesso `uiAccess`, e Windows
dà quel permesso solo a un programma firmato che sta in una cartella protetta come `Program Files`. Cosa significa per
chi usa Grillo è in [lettore.md](lettore.md#app-avviate-come-amministratore). Qui c'è come lo fa l'installatore.

**Due modi, scelti dall'installatore da solo**, senza domande tecniche:
- **L'account è amministratore** (membro del gruppo Administrators, anche con il token diviso): la voce
  dell'installatore dice che Windows sta per chiedere il permesso in una finestra che non può leggere, e quali tasti
  premere. L'installatore si rilancia con `/ALLUSERS` (`ShellExecute` «runas»). Se la persona conferma, la copia
  elevata installa **per tutti gli utenti** in `Program Files\Grillo`; la prima copia, che non è elevata, fa poi il
  lavoro nel profilo dell'utente e avvia Grillo. Se la persona rifiuta la finestra di Windows (o Windows non riesce ad
  avviare la copia elevata), si prosegue **per l'utente** come prima, e la voce dice in una frase che le app avviate
  come amministratore non si leggeranno. Se la copia elevata parte ma fallisce, o la sua finestra si annulla,
  l'installatore finisce senza installare altro: il Grillo per utente, se era aperto, riparte.
- **L'account non è amministratore:** si installa per l'utente come prima, senza chiedere niente: con la password di un
  altro amministratore si installerebbe nel profilo sbagliato, e senza guadagno.

Nell'installazione per tutti gli utenti le impostazioni restano per utente (`%APPDATA%\Grillo`), e così la memoria
dell'assistente, i diari e i modelli scaricati, in `%LOCALAPPDATA%\Grillo`. La cartella dell'installazione
(`Program Files\Grillo`) è l'unica accettata: con `/DIR=` altrove il permesso non funzionerebbe, e l'attività di sistema
eseguirebbe codice che gli utenti possono scrivere. Il segno di questa installazione è il file `all-users.json` nella sua
cartella.

**Chi passa da per utente a per tutti gli utenti.** Reinstallando da amministratore si passa alla nuova installazione:
i file per utente, i collegamenti, la voce di disinstallazione e il collegamento di avvio all'accesso si tolgono (li
toglie la copia non elevata, nel profilo dell'utente); impostazioni, chiavi e memoria in `%APPDATA%` restano; le voci
Piper già scaricate si copiano (`installa_passi --copy-voices`). I modelli dell'assistente (`modelli\whisper`,
`classificatore`, `decisore`, `kokoro`) restano dove sono, in `%LOCALAPPDATA%\Grillo\modelli`: l'installazione per
tutti li cerca lì. Non restano mai due Grillo che si contendono il mutex.
Le installazioni per utente di altri account si lasciano stare: il mutex è per sessione.

**Il certificato locale.** Dopo la copia dei file l'installatore elevato (`installatore/firma_locale.ps1`):
1. crea un certificato auto-firmato **unico per quel PC**, con il soggetto fisso `CN=Grillo (firma locale di questo
   PC)`, solo l'uso firma del codice, RSA 3072, SHA-256, 20 anni, chiave **non esportabile**, nell'archivio della macchina;
2. mette il certificato (senza la chiave) in `LocalMachine\Root`;
3. firma `python\grillo_lettore.exe` (Authenticode, SHA-256, senza marca temporale);
4. **cancella la chiave privata** e il certificato da `LocalMachine\My`, e controlla che non ci siano più;
5. scrive l'impronta in `HKLM\Software\Grillo`, valore `CertificatoLocale`;
6. toglie la radice della firma precedente, e le copie del certificato che Windows lascia in `LocalMachine\CA` (le
   autorità intermedie) quando ne crea uno.

Ogni installazione completa rifà tutto: la chiave non si conserva mai. **Perché una radice:** Windows controlla che chi
ha firmato sia attendibile, e non c'è un modo più economico di essere attendibili che stare tra le radici del PC. Grillo
ne aggiunge una limitata alla firma del codice e senza più la chiave privata, quindi non può firmare altro. **Come
vederla o toglierla:** `certlm.msc`, «Autorità di certificazione radice attendibili», «Certificati». La
disinstallazione toglie da sola ogni radice con quel soggetto, e le copie tra le autorità intermedie (anche quelle
lasciate dalle versioni fino alla 0.2.7). Se un passo fallisce l'installazione si completa lo
stesso: il lanciatore resta senza firma, quindi senza permesso, e Grillo funziona come nell'installazione per utente e
lo dice. Se il pacchetto contiene già un lanciatore firmato da un'autorità pubblica valida, i sei passi si saltano (la
strada futura con un certificato comprato: cambia solo questo passo).

**L'attività di sistema e le cartelle.** `installatore/sistema.ps1` rifà `%PROGRAMDATA%\Grillo` (con dentro `stato`,
`stato\esiti` e `stato\lavoro`, protette: scrivono solo SYSTEM e gli amministratori; gli utenti possono leggere
`Grillo` stessa e, ciascuno, il proprio file d'esito) e registra l'attività `\Grillo\Aggiorna` con l'API del
Pianificatore: gira come SYSTEM, non ha orari, chiunque abbia fatto l'accesso può avviarla ma non modificarla, al
massimo 15 minuti, un'istanza alla volta. Cosa fa è in [aggiornamenti.md](aggiornamenti.md#linstallazione-per-tutti-gli-utenti).
I criteri della macchina della vecchia cartella si copiano nella nuova (vedi i rischi più sotto). L'attività non ha
una cartella d'arrivo comune: quella di ogni utente sta nel suo profilo
(`%LOCALAPPDATA%\Grillo\arrivo`).

**Collegamenti.** Il menu Start è quello comune. L'icona sul desktop e l'avvio con Windows sono solo per l'account che
installa, e mai in un'installazione silenziosa. **Ctrl+Alt+G** vale per tutti gli utenti. Un collegamento «Grillo -
versione precedente» (`python -I -m grillo.installa_passi --go-back`) è segnato «Esegui come amministratore» e c'è solo
qui; il nome ha un trattino e non i due punti, perché i due punti non sono ammessi in un nome di file. La casella
«Avvia Grillo» alla fine non c'è: Grillo partirebbe elevato. Lo avvia la copia non elevata quando la finestra si
chiude.

**La richiesta di permesso di Windows (desktop sicuro).** Solo l'installazione per tutti gli utenti registra Grillo
come tecnologia assistiva, come fa NVDA, così Windows lo avvia sulla richiesta (cosa legge è in
[lettore.md](lettore.md#richieste-del-controllo-account-utente)):
- la chiave `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo` (la vista a 64 bit), con otto
  valori: `ApplicationName`, `Description`, `Profile`, `SimpleProfile`, `ATExe` (`grillo_protetto.exe`), `StartExe`
  (`{app}\python\grillo_protetto.exe`), `StartParams` (`--secure-desktop`) e `TerminateOnDesktopSwitch` (0).
  L'installazione per utente non scrive niente, e ogni riga della chiave si scrive solo se la cartella è
  `Programmi\Grillo` (`AllUsersInProgramFiles`, la stessa regola che rifiuta `/DIR=` altrove): Windows avvia quel
  programma come SYSTEM;
- `python\grillo_protetto.exe`, un lanciatore nativo senza `uiAccess` (`nativo\grillo_protetto.exe` nel repository).
  Windows lo avvia come SYSTEM sulla richiesta, e anche come l'utente sul desktop normale; esce subito se non è SYSTEM
  sul desktop sicuro, e prima di caricare `python312.dll` controlla che la DLL e le sue cartelle fino a `Programmi`
  possano essere cambiate solo da SYSTEM, dagli amministratori e da TrustedInstaller (proprietario e permessi; se no
  esce con 132). Lo porta solo l'installatore completo (`nativo/` è in `NEEDS_BASE`), e il controllo del pacchetto
  rifiuta un pacchetto che non lo ha;
- la cartella `%PROGRAMDATA%\Grillo\stato\protetto`, fatta dall'installatore con i permessi dell'attività di sistema.
  Contiene un `<SID>.json` per utente (la copia delle impostazioni di quell'utente, scritta solo dall'attività, leggibile
  da SYSTEM e dagli amministratori) e `reader.log`;
- il Grillo dell'utente scrive `HKCU\Software\Microsoft\Windows NT\CurrentVersion\AccessibilityTemp\grillo` (3 quando
  parte, 2 quando finisce) e preme Win+U, che fa leggere il valore a Windows. Lo fa solo se la chiave `ATs` punta a
  questa installazione e né NVDA né JAWS sono aperti.

**Chi ha già l'installazione per tutti gli utenti deve rieseguire il nuovo installatore.** La chiave `ATs` è in `HKLM` e
l'aggiornamento del solo codice non la scrive: darebbe all'attività di sistema un potere in più. Finché la chiave non
c'è, il Grillo aggiornato non dice niente a Windows e tutto resta come oggi.

**Installazione silenziosa da parte di un'IT.** `Grillo-Setup-X.Y.Z.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
/ALLUSERS`, da un processo elevato: non chiede mai l'elevazione da sé (senza `/ALLUSERS` un'installazione silenziosa è
per utente), e un installatore già elevato non tocca il profilo di nessun utente: niente collegamenti per utente,
nessuna pulizia in un profilo, Grillo non si avvia. Nemmeno la pulizia dell'installazione per utente dell'account che
installa. **Un'installazione silenziosa non porta più l'assistente** (prima il pacchetto aveva tutti i suoi modelli):
vedi [Installazioni silenziose](#installazioni-silenziose).

**Disinstallare per tutti gli utenti.** Toglie i file, l'attività `\Grillo\Aggiorna` e la sua cartella, la chiave `ATs\grillo`, il valore `grillo` in `AccessibilityTemp`
di chi disinstalla, la radice del
certificato (per soggetto, e per impronta letta dal registro), `%PROGRAMDATA%\Grillo` (tranne i criteri della macchina,
che ci restano da soli) e `HKLM\Software\Grillo`. **Lascia
i dati personali di ogni utente** (la domanda sui dati si salta e `--clean-data` non gira): ognuno toglie i suoi dal
proprio account, con `python -m grillo.installa_passi --clean-data`: impostazioni, memoria, chiavi, e i modelli che
quell'account ha scaricato in `%LOCALAPPDATA%\Grillo\modelli` con la loro richiesta (`richiesta.json`); solo i nomi
che Grillo scarica, mai attraverso un collegamento. Le cartelle d'arrivo stanno nei profili e vanno con i dati di
ciascuno.

**Rischi che restano** (l'elenco tecnico è in [lettore.md](lettore.md#rischi-che-restano-parte-tecnica)): da verificare su
Windows 11 24H2, con antivirus diversi da Defender e con un account standard. I criteri della macchina
(`policies.json`, `criteri.json`) in `%PROGRAMDATA%\Grillo` si conservano quando quella cartella viene rifatta,
all'installazione e alla disinstallazione, solo se li ha messi un amministratore: un file normale, con un solo nome, di
proprietà di SYSTEM o degli amministratori, che nessun altro può modificare. Altrimenti non si copiano e il diario
dell'installazione lo dice: in quel caso rimettili. Il Grillo avviato con uiAccess, che lavora sulle finestre elevate,
legge due file del profilo dell'utente che qualsiasi programma normale di quell'utente può modificare: le impostazioni
(`%APPDATA%\Grillo\settings.json`) e l'ultima copia dei criteri della macchina
(`%LOCALAPPDATA%\Grillo\criteri-macchina.json`, usata solo quando il file dell'IT è tenuto da un altro programma).
Nessuno dei due può nominare un programma o una libreria da caricare; con la copia, un programma dell'utente può
allentare i criteri del Grillo di quell'utente, non quelli degli altri.

**Limite noto: due installazioni.** Un account può trovarsi con un'installazione per utente accanto a quella per tutti
gli utenti: un amministratore che rifiuta la finestra di Windows quando l'installazione per tutti c'è già, o un account
standard che avvia l'installatore. Allora ci sono due collegamenti di Grillo con la stessa **Ctrl+Alt+G** (il menu
Start comune e quello dell'utente), e quale avvii Windows non è definito. In una sessione gira un solo Grillo alla
volta (il mutex), ma quello per utente non legge le app avviate come amministratore. Per tenere solo quella per tutti,
togli il «Grillo» di quell'account da Impostazioni, App (la voce per utente), oppure installa di nuovo da
amministratore e conferma la finestra.

## Voci e modelli a richiesta

Progetto: [reports/2026-12-15-installatore-leggero-design.md](../../reports/2026-12-15-installatore-leggero-design.md).
L'installatore e i predefiniti descritti qui sono di Windows. Il download è lo stesso sul Mac: la voce del menu, la
conferma nelle impostazioni, gli host, i controlli; lì i file vanno in `modelli`, accanto al codice di Grillo.

Il pacchetto non ha voci né modelli. Grillo parla con una voce di Windows dal primo avvio, anche senza internet. Le
altre voci e i modelli dell'assistente li scarica Grillo, mai l'installatore, e solo quando la persona li chiede.

**La prima domanda: la voce.** Alla prima installazione non silenziosa, prima della richiesta di permesso di Windows,
una finestra chiede «Con quale voce deve parlare Grillo?» (`installatore/scelta_voce.iss`):
- l'elenco ha le voci che Grillo può usare: le voci OneCore di Windows, le voci SAPI5 di Microsoft e le voci SAPI5 a 64
  bit di altri programmi. Prima quelle nella lingua dell'installatore, poi le altre, con la loro lingua. La prima è già
  scelta: basta Invio;
- spostandosi con le frecce, ogni voce dice il suo nome e una frase. Con un altro lettore di schermo aperto le voci
  parlano solo con «Prova la voce», per non sovrapporsi;
- le voci fatte solo per programmi a 32 bit sono nominate in una nota: Grillo non le può usare. Se nessuna voce è
  nella lingua dell'installatore, la nota lo dice, e si può andare avanti con un'altra;
- Esc chiede se annullare l'installazione.

L'installatore è un programma a 32 bit, Grillo a 64: un aiutante, `installatore/voci.ps1`, avviato con il PowerShell a
64 bit, elenca le voci e le fa parlare. Se non parte, o l'elenco non è pronto entro 5 secondi, la finestra non compare,
l'installazione va avanti e Grillo usa la sua voce predefinita. La finestra non compare in un aggiornamento, in
un'installazione silenziosa o in un installatore avviato già elevato. Chi non l'ha vista (un'installazione dallo zip,
gli altri account del PC, un installatore avviato come amministratore) trova la stessa domanda come prima pagina della
procedura guidata.

**Le caselle.** Nella pagina delle opzioni, solo alla prima installazione, e solo per l'account che installa (come i
collegamenti), tre caselle, tutte spente:
- «Aggiungi l'assistente vocale (scarica circa 760 MB al primo avvio)», task `assistente`: Whisper, il classificatore
  dei comandi detti e il decisore;
- «Voce Piper per l'assistente (circa 63 MB)», task `assistente\piper`;
- «Voce Kokoro per l'assistente (circa 354 MB)», task `assistente\kokoro`.

L'assistente si può spuntare da solo. Spuntare una voce spunta anche l'assistente; togliere l'assistente toglie le voci.
I megabyte sono quelli di `grillo/model_files.py` e della voce Piper della lingua (li controlla
`tests/test_installer.py`). Al primo avvio diventano impostazioni dell'account che ha installato:
- solo l'assistente: `general.start_assistant` acceso, e `assistant.voice_engine` `reader`, la voce scelta per il
  lettore;
- con Piper: `assistant.voice_engine` `piper`; con Kokoro: `kokoro`;
- con tutte e due le voci: Kokoro, e la voce Piper della lingua di Grillo di riserva (`assistant.voice_piper`);
- nessuna casella: `general.start_assistant` spento.

La voce scelta nella prima finestra diventa `reader.engine` con la sua voce. Questi valori vincono sulle impostazioni
rimaste da un'installazione precedente, e mai su un'impostazione bloccata dall'IT. Così una reinstallazione dopo una
disinstallazione che ha tenuto i dati chiede di nuovo, e valgono le risposte nuove.

**Come arrivano le scelte a Grillo.** L'installatore non elevato le scrive nel profilo di chi installa,
`%LOCALAPPDATA%\Grillo\scelte-installazione.json`, dopo una prima installazione andata bene (anche con `/DIR=`). La
copia elevata dell'installazione per tutti non legge niente nel profilo: la prima copia le dice che è una prima
installazione con `/FIRST=yes`, e lei restituisce le caselle nel suo codice d'uscita, 100 più 1 (avvio all'accesso), 2
(desktop), 4 (assistente), 8 (Piper) e 16 (Kokoro). Al primo avvio Grillo legge il file come dati, con un elenco chiuso
di valori (`grillo/first_run.py`), lo cancella e lo applica. I formati esatti sono in
[compat-contracts.md](../compat-contracts.md#16-the-light-installer) (in inglese).

**Il download** ([grillo/model_fetch.py](../../grillo/model_fetch.py), [grillo/model_download.py](../../grillo/model_download.py)).
Grillo scarica in sottofondo quello che è stato chiesto: prima Whisper, poi il decisore, il classificatore e la voce.
- Dice i megabyte quando comincia e avvisa quando è tutto pronto; mai percentuali, e un solo errore per sessione.
  Appena c'è Whisper l'assistente parte; fino ad allora Grillo più V risponde che l'assistente si sta preparando. Senza
  classificatore i comandi detti usano la grammatica fissa, e senza decisore sceglie il cervello, come prima.
- Senza rete riprova dopo 1, 5 e 15 minuti, poi ogni ora, e al prossimo avvio. Senza spazio sul disco riprova al
  prossimo avvio. La richiesta si ricorda in `modelli\richiesta.json` dei dati dell'utente finché non c'è tutto.
- Ogni file viene da una revisione fissata e va al suo posto solo quando dimensione e SHA-256 sono uguali a
  `modelli.sha256`. Un download interrotto riprende da dove si era fermato. Prima si controlla lo spazio sul disco.
- Solo questi host, in https, anche dopo un reindirizzamento: `huggingface.co`, `*.huggingface.co` e `*.hf.co`; per
  Kokoro anche `github.com` e `*.githubusercontent.com`, dove sono pubblicati i suoi file. Fuori da questo download, le
  librerie di due scelte prendono da sé i propri modelli: faster-whisper (Whisper base e medium, Hugging Face) e
  RapidOCR (`www.modelscope.cn`).

**Che cosa vale come richiesta:** le caselle dell'installatore; la procedura guidata, la cui casella dell'assistente
dice i megabyte; un cambio nelle impostazioni, che prima chiede con i megabyte (la risposta già scelta è No, e No lascia
l'impostazione com'era); la voce «Scarica i modelli mancanti…» del menu di Grillo, che dice i megabyte e chiede. Gli
aggiornamenti spenti non lo fermano: la persona l'ha chiesto. Se manca qualcosa che le impostazioni usano e nessuno
l'ha chiesto, Grillo lo dice una volta all'avvio e rimanda a quella voce del menu. **Un cambio fatto da un criterio
della macchina non è una richiesta**: ogni account conferma con quella voce del menu. Spegnere l'assistente ferma il
suo download.

**Dove vanno i file.** Le voci Piper vanno in `{app}\modelli\piper`, dove le carica il lettore con `uiAccess`;
nell'installazione per tutti le mette lì l'attività di sistema, come prima. Whisper, il classificatore, il decisore e
Kokoro li carica solo l'assistente: vanno nella cartella dei dati dell'utente, `modelli\` (nell'installazione per
utente la cartella dell'installazione, per tutti `%LOCALAPPDATA%\Grillo\modelli`). Si cercano prima in
`{app}\modelli`, dove li ha chi aggiorna da un pacchetto precedente. Con più account, ognuno scarica i suoi.

**Chi ha già Grillo.** L'installatore non cancella più `{app}\modelli`, e nemmeno `installa.py`. Al primo avvio di
questa versione, una volta per account, prima di avviare il lettore, Grillo tiene i predefiniti di prima per quello che
c'è davvero sul disco, dove nessuno ha scelto un valore e nessun criterio lo fissa: la voce Piper della lingua di
Grillo → `reader.engine` `piper`; Kokoro → `assistant.voice_engine` `kokoro`; Whisper → `general.start_assistant`
acceso. L'impostazione `general.old_defaults_kept` ricorda che è stato fatto. Così un aggiornamento, normale o
silenzioso, tiene le stesse voci e l'assistente, e non scarica niente. `BASE` non cambia: basta l'aggiornamento del solo
codice.

**La richiesta di permesso di Windows.** La copia di Grillo sulla richiesta parla con SAPI5 quando le impostazioni
dicono OneCore, il nuovo predefinito (OneCore come SYSTEM non è mai stato misurato), e anche quando non ha una copia
leggibile delle impostazioni.

### Installazioni silenziose

Un'installazione silenziosa non porta più l'assistente, come faceva il pacchetto di prima: le caselle sono spente.
- **Per utente:** `/MERGETASKS="assistente"` accende l'assistente, `/MERGETASKS="assistente,assistente\kokoro"` anche
  Kokoro, `assistente\piper` Piper. Valgono solo alla prima installazione; un aggiornamento tiene le scelte già fatte.
  Un'installazione silenziosa senza questi non scrive niente per Grillo: le impostazioni restano ai predefiniti.
- **Per tutti gli utenti** (`/ALLUSERS`, da un processo elevato): né caselle né domanda sulla voce. L'IT fissa
  `general.start_assistant` (e i motori delle voci, se vuole) nei criteri della macchina, e ogni account conferma il
  download con «Scarica i modelli mancanti» nel menu di Grillo: Grillo gli dice all'avvio che cosa manca.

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

- Le voci di Windows suonano meno naturali di Piper, e sono la prima voce che sente chi installa. La pagina della voce
  nella procedura guidata dice che altre voci sono nelle impostazioni.
- Una rete aziendale può bloccare Hugging Face o GitHub: lì l'assistente non parte, e il lettore funziona.
- Il disinstallatore `unins000.exe` non sarà firmato (si genera durante la compilazione, prima della firma
  remota): è un limite noto.
- **Da provare con un lettore di schermo:** la domanda della disinstallazione deve essere letta per intero, avere
  «No» come risposta predefinita e non togliere niente se si preme Invio o si chiude la finestra.
- Le pagine di Inno sono collaudate, ma la combinazione con il nostro avvio (collegamenti, aggiornatore,
  disinstallazione dei dati) non è provata finché non la si prova su Windows con un lettore di schermo.
- SignPath può rifiutare o chiedere modifiche alla richiesta; senza firma l'installatore resta utilizzabile
  come file non firmato.

## Per chi mantiene il progetto

- **Installazione per tutti gli utenti fatta da un'IT** (vedi [L'installazione per tutti gli utenti](#linstallazione-per-tutti-gli-utenti)): `Grillo-Setup-X.Y.Z.exe /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /ALLUSERS`, da un processo elevato. Un
  installatore avviato già elevato non tocca il profilo di nessun utente: niente collegamenti sul desktop o all'accesso,
  nessuna installazione per utente tolta, Grillo non si avvia; la pagina di quelle opzioni è nascosta, perché nessuno
  le applicherebbe. Ogni utente trova Grillo nel menu Start comune.
  L'assistente è spento di base: vedi [Installazioni silenziose](#installazioni-silenziose).
  La disinstallazione per tutti gli utenti lascia i dati di ogni utente nel suo profilo (ognuno li toglie da sé: `python -m grillo.installa_passi --clean-data`); la voce
  lo dice. I criteri della macchina in `%PROGRAMDATA%\Grillo` restano, all'installazione e alla disinstallazione, se
  li ha messi un amministratore (vedi i rischi); il diario dell'installazione dice `kept:` o `not kept:` per ciascuno, e
  quelli non conservati vanno in una cartella `Grillo.<casuale>` che il diario nomina. Grillo stesso li legge solo se
  il file e la cartella sono di SYSTEM o degli Administrators e nessun altro può modificarli; altrimenti li ignora e
  dice perché nella finestra delle impostazioni. Se un altro programma tiene aperto il file in modo che nessuno possa
  leggerlo, dopo 3 secondi Grillo usa l'ultima copia letta, tenuta nel profilo dell'utente
  (`%LOCALAPPDATA%\Grillo\criteri-macchina.json`); un file dei criteri tolto sparisce subito.
  I criteri proteggono le impostazioni dagli altri utenti del PC, non dall'utente stesso: chi può impostare
  `GRILLO_POLICIES`, `GRILLO_CRITERI` o `PROGRAMDATA` nel proprio ambiente (o scrivere quella copia) può scegliere
  altri criteri per il proprio Grillo.
- **Pubblicare una versione:** i passi sono in [releasing.md](../releasing.md), in inglese.
- **Costruirlo senza pubblicare,** su Windows: `winget install JRSoftware.InnoSetup`, poi `tools\create_package.py`
  e `tools\create_installer.py X.Y.Z`.
- **L'avvio automatico** è acceso di base nell'installatore (scelta del proprietario); chi usa già NVDA o JAWS lo
  toglie nella pagina dell'installatore o nelle impostazioni.
- **Senza firma (oggi):** sulla bozza vanno `Grillo-Setup-X.Y.Z-unsigned.exe` e il suo `.sha256`, con l'hash nelle
  note. Il README spiega come superare gli avvisi di Windows. Per costruire la reputazione: pubblicare release, farsi
  conoscere nella comunità, mandare ogni file a Microsoft come falso positivo se l'antivirus lo blocca, e in futuro
  valutare winget. Con una firma commerciale (per esempio Certum Open Source, per le persone fisiche) o con SignPath
  accettato, si riaccende il workflow che, con il segreto, firma da solo.
- **Attivare la firma:** (1) verifica a due fattori su GitHub; (2) richiesta a SignPath Foundation (progetto,
  repository, [politica di firma](../../CODE_SIGNING_POLICY.md), in inglese); (3) in SignPath un progetto `grillo` con la politica
  `release-signing` e l'organizzazione collegata a GitHub; (4) nel repo il segreto `SIGNPATH_API_TOKEN` e la
  variabile `SIGNPATH_ORGANIZATION_ID`; (5) `gh workflow enable Installer`. Da lì `publish_release.py --ci` costruisce,
  firma e carica l'installatore.
- **Cambiare una libreria:** si rifà la risoluzione di `requirements-windows.lock`, si esegue
  `tools/generate_third_party.py` e si alza `BASE` in `grillo/version.py` se il codice nuovo non gira con le
  librerie vecchie.
