# Leggere le app avviate come amministratore (`uiAccess`)

Rapporto di ricerca e design, 2026-12-10. Nessun codice di prodotto: serve a scegliere la strada.
Fonti verificate il 2026-12-10 (elenco in fondo). Quello che non ho potuto verificare è segnato **da provare**.

## Decisioni dell'utente (2026-12-10)

- **Per chi:** chi installa Grillo in generale, anche persone poco esperte con un account qualsiasi. Su un PC di
  casa il primo account di Windows di solito è amministratore, quindi la funzione serve ai più.
- **Nessuna scelta tecnica per la persona.** L'installatore chiede la conferma di Windows una volta sola,
  annunciata prima dalla sua voce, e installa in `Program Files` con `uiAccess`. Se la conferma non è possibile,
  installa per l'utente come oggi e dice in una frase che le app da amministratore non si leggeranno. È una
  proposta mia, non contestata.
- **Firma: per ora la strada gratuita**, cioè l'approccio B. Il certificato è generato sul PC, valido solo per firmare
  codice, e la chiave privata è distrutta subito dopo la firma del lanciatore. Il disegno resta intercambiabile:
  un lanciatore già firmato con un certificato comprato salterebbe solo quel passo.
- **Aggiornamenti senza conferme che Grillo non legge:** un piccolo servizio, installato una volta, applica gli
  aggiornamenti del solo codice dopo aver verificato da sé la firma Ed25519, come i servizi di Firefox e Chrome.
  Gli aggiornamenti restano senza programmi (`.exe`, `.dll`). Anche questa è una proposta mia, non contestata.
- **Prova fatta (2026-12-12, elitedesk):** l'approccio B funziona. I risultati sono in «Risultati della prova» qui
  sotto. Il prossimo passo è il documento di design.

## In breve

Grillo oggi è un programma normale dell'utente, con livello di integrità «medio». Windows non lascia che un
programma medio legga le finestre di un programma avviato come amministratore (livello «alto»), né che ne riceva
i tasti: è l'isolamento UIPI. Per questo, su un account amministratore, Grillo tace quando Gestione attività
è in primo piano.

NVDA, JAWS e l'Assistente vocale superano quel muro con `uiAccess`. Windows dà questo permesso solo a un
eseguibile che ha tre cose:

1. un manifest che lo chiede;
2. una firma Authenticode con un certificato di cui **la macchina** si fida;
3. una posizione protetta: `Program Files` o `Windows\System32`.

Il permesso è potente: chi lo ha può pilotare le finestre da amministratore. Per questo il codice che gira con
quel permesso non deve poter essere cambiato da un programma normale. Per Grillo significa toccare tre scelte di
fondo:

- l'installazione per utente in `%LOCALAPPDATA%`;
- l'aggiornamento del solo codice senza permessi;
- il canale da cui assistente e interfaccia comandano il nucleo.

Due limiti che nessun approccio supera:

- **Account standard.** Il permesso porta il lettore solo a «medio+16». Le app da amministratore girano sotto un
  altro account, a livello alto, e restano mute. Lo dice Microsoft: il guadagno c'è solo sugli account
  amministratore, che è il caso dell'utente.
- **Desktop sicuro.** La richiesta del Controllo account utente e la schermata di blocco girano al livello di
  sistema, e `uiAccess` non vale lì. NVDA le legge con una seconda copia registrata in Accessibilità di Windows:
  è un progetto a parte.

**Raccomandazione:** approccio A, il modello NVDA, come seconda modalità d'installazione «per tutti gli utenti».
L'installazione per utente resta com'è e continua a non leggere le app da amministratore, come la copia portatile
di NVDA. Solo un piccolo lanciatore va firmato, con un certificato Certum Open Source da circa 49 € l'anno.
Lo stesso certificato firmerebbe anche l'installatore, che oggi esce senza firma. Se l'utente non vuole spendere o
mettere il proprio nome sul certificato c'è l'approccio B: stessa architettura, certificato generato sul PC.

## Come funziona `uiAccess` (verificato)

**Il manifest.** `<requestedExecutionLevel level="asInvoker" uiAccess="true"/>`. Non c'è nessuna richiesta di
conferma: il permesso lo assegna il servizio AppInfo, che gira come SYSTEM.

**La firma.** La catena deve arrivare a un certificato radice nell'archivio della macchina (LocalMachine\Root).
Non servono un'autorità pubblica, un uso esteso (EKU) particolare o una firma incrociata di Microsoft. Funziona
anche un certificato auto-firmato messo tra le radici della macchina: AutoHotkey v2 fa proprio così. Sulla marca
temporale nessuna fonte dice niente (**da provare**). Senza marca temporale una firma vale finché vale il
certificato.

**La posizione.** I percorsi ammessi sono `%ProgramFiles%`, `%ProgramFiles(x86)%` con le sottocartelle, e
`System32`. Il criterio che lo impone è `EnableSecureUIAPaths`, acceso di base (su Reborn vale 1). Windows
esclude alcune sottocartelle scrivibili da tutti. Su Windows 11 24H2 c'è un difetto: se il programma si lancia
con il percorso corto `C:\PROGRA~1\…`, il permesso sparisce in silenzio (dimostrazione pubblicata da Freedom
Scientific). Il lanciatore va quindi avviato sempre con il percorso lungo.

**Il livello che si ottiene.**

| Account | Livello del lettore con `uiAccess` | Legge le app da amministratore? |
|---|---|---|
| Amministratore con Controllo account utente acceso (token diviso) | alto | sì |
| Utente standard | medio + 16 | no: le app da amministratore girano a livello alto, sotto un altro account |
| Controllo account utente spento (come Reborn oggi) | tutto è già alto | il problema non esiste |

**Come si avvia.** `CreateProcess`, cioè il `subprocess.Popen` di Python, fallisce con l'errore 740 «serve
l'elevazione». Va usato `ShellExecuteEx`, che passa per AppInfo. Quindi il supervisore deve avviare il nucleo in
modo diverso da oggi.

**I processi figli.** Secondo NVDA il permesso non passa ai figli: nel suo codice un commento dice che non si
eredita, e NVDA usa `CreateProcessAsUser` con il proprio token apposta per passarlo. Secondo Forshaw un token
duplicato tiene il permesso. Le due cose stanno insieme: un `Popen` normale non lo passa, un token duplicato
apposta sì. **Da provare su Reborn.** Per Grillo conta poco: il nucleo lancia un solo figlio,
`grillo_nvdactl.exe`, che non ha bisogno del permesso.

**La sicurezza.** Un processo con `uiAccess` a livello alto può mandare tasti a un prompt dei comandi da
amministratore. Se un programma medio riesce a pilotarlo, ha aggirato il Controllo account utente in silenzio.
È la tecnica di Forshaw del 2019: Microsoft non considera il Controllo account utente un confine di sicurezza,
ma un lettore di schermo che apre questo varco su ogni PC dove è installato è un problema serio. In più gli
antivirus guardano proprio questi comportamenti.

Sui tasti: un hook di tastiera a livello alto riceve anche i tasti dati alle finestre da amministratore.
Ci sono conferme indirette, ma nessuna fonte di Microsoft (**da provare**).

## Come lo fa NVDA (sorgenti, commit 161905d)

- **Due eseguibili.** La build produce `nvda_noUIAccess.exe` sempre, e `nvda_uiAccess.exe` solo se c'è un
  certificato.
- **Installazione per tutti gli utenti.** L'installatore, che chiede l'elevazione, copia `nvda_uiAccess.exe` come
  `nvda.exe` in `Program Files`.
- **Copia portatile.** Usa `nvda_noUIAccess.exe`. La guida dice chiaramente che non interagisce con le app da
  amministratore e non legge le schermate del Controllo account utente.
- **`nvda_slave.exe`.** Fa i lavori in un processo a parte: installare, registrare, avviare NVDA, aprire la
  cartella della configurazione, installare i componenti aggiuntivi. Le azioni da amministratore passano da
  `systemUtils.execElevated`, cioè `ShellExecuteEx` con «runas»: la persona vede la richiesta di conferma.
- **Aggiornamenti.** Si fanno con una nuova installazione, quindi con la richiesta di conferma.
  `systemUtils.hasUiAccess()` legge `TokenUIAccess`, la classe 26 di `GetTokenInformation`.
- **Firma.** Fatta in CI con SignPath, su modulo hardware.
- **Il punto debole che non va copiato.** Configurazione e componenti aggiuntivi stanno in `%APPDATA%\nvda` e
  vengono caricati nel processo con `uiAccess`. Chiunque scriva lì ottiene codice a livello alto. NV Access lo
  tratta come «conseguenza di una funzione voluta» (avviso GHSA-727q-h8j2-6p45) e rimanda alla modalità sicura.
  Grillo non ha componenti aggiuntivi: se mai li avrà, non devono entrare nel nucleo con `uiAccess`.

Cosa riprendere: le due modalità (installata con `uiAccess`, per utente senza), il lancio con `ShellExecuteEx`,
`hasUiAccess()` per sapere in che modalità si è, e gli aggiornamenti che passano per l'elevazione.

JAWS si installa in `Program Files\Freedom Scientific\JAWS\<versione>\jfw.exe`. Che il suo manifest abbia
`uiAccess` è probabile ma non verificato: la dimostrazione del difetto 24H2 l'ha pubblicata Freedom Scientific.
L'Assistente vocale sta in `System32`, firmato da Microsoft.

## Cosa cambia in Grillo (dal codice)

**Il lanciatore.** `python.exe` non ha il manifest giusto, e firmarlo non basta: chiunque gli passi argomenti
diversi farebbe girare codice a piacere con il permesso. Serve un piccolo eseguibile C, compilato con MinGW come
`nativo/nvdactl/`, per esempio `nativo/grillo_lettore.exe`:

- ha il manifest con `uiAccess="true"` ed è l'unico file da firmare;
- carica `python\python312.dll` dalla propria cartella e avvia Python isolato: ignora le variabili d'ambiente
  (`PYTHONPATH`, `PYTHONHOME`) e i pacchetti dell'utente, e ha `sys.path` fisso dentro la cartella di installazione;
- avvia solo `grillo --core` e rifiuta qualsiasi altro argomento;
- lascia fuori l'assistente (che ha `run_powershell`), l'interfaccia e il supervisore, che restano processi
  normali.

Cambia raramente: in `nativo/` va committato già firmato, come `grillo_nvdactl.exe`.

**Tutto il codice che il nucleo carica deve stare nella cartella protetta.** Windows controlla solo il lanciatore.
Se poi il lanciatore caricasse Python o `grillo\` da `%LOCALAPPDATA%`, funzionerebbe lo stesso, ma qualsiasi
programma dell'utente potrebbe cambiare quel codice e ottenere il livello alto. Quindi in `Program Files` vanno
`python\`, `grillo\`, `nativo\` e `modelli\`.

I dati dell'utente (`%APPDATA%\Grillo\settings.json`, `keys.json`, il dizionario, le etichette imparate) restano
dove sono. Il nucleo li legge come dati: non caricano codice. Le voci Piper scaricate (`modelli\piper`) sono file
ONNX: rischio basso, ma con l'approccio A finirebbero in `Program Files` anche loro, oppure in una cartella
dell'utente.

**Il canale (`grillo/channel.py`, `grillo/core.py:41`).** La chiave del canale sta nell'ambiente di processi
medi, e qualsiasi programma dell'utente la può leggere. Va quindi dato per scontato che un estraneo possa
parlare al nucleo. Oggi il nucleo accetta:

- `comando`, che esegue qualsiasi comando del lettore tranne la chiusura, compresi i clic della revisione e i
  tasti che il lettore manda (`grillo/reader.py:1597`);
- `contesto?`, che restituisce il testo della finestra in primo piano.

Con `uiAccess`, se la finestra in primo piano è da amministratore, `comando` diventa un varco per pilotarla.
Proposta: nella modalità con `uiAccess` il nucleo esegue da canale solo i comandi che leggono o parlano, mai
quelli che cliccano o mandano tasti. Va scritta una lista chiusa e provata. `contesto?` porterebbe all'assistente,
e quindi al modello, il testo delle finestre da amministratore: è una scelta da fare consapevolmente.

**Il supervisore (`grillo/supervisor.py:124`).**

- Deve avviare il nucleo con `ShellExecuteEx` e con il percorso lungo, non con `Popen`.
- Probabilmente non può più fermarlo: un processo medio non ottiene il diritto di chiudere un processo di livello
  più alto (**da provare**). Il controllo «nucleo bloccato» (`STUCK_AFTER`, `f.process.kill()`) va spostato dentro
  il nucleo, che si chiude da solo (lo fa già, con `TerminateProcess`, quando esce). Il supervisore chiede soltanto.

**`grillo/key_guard.py`.** Oggi, se in primo piano c'è un'app da amministratore, il guardiano non rimette l'hook,
perché lì Windows non manda i tasti. Con `uiAccess` su account amministratore i tasti arrivano: il guardiano deve
sapere in che modalità gira, con `TokenUIAccess` come `hasUiAccess()` di NVDA, altrimenti scambierebbe un hook
staccato per normale.

**L'aggiornatore del solo codice (`grillo/aggiorna.py`, `grillo/updater.py`, `avvio.py`).** In `Program Files`
il supervisore non può scrivere. Proposta:

- il supervisore scarica e verifica come oggi, in una cartella dell'utente;
- poi lancia con «runas» un passo da amministratore (`installa_passi`), che **rifà da sé** la verifica Ed25519.
  Il passo copia prima lo zip in una cartella protetta, così nessuno lo cambia tra la verifica e la copia, e poi
  scambia le cartelle.

A ogni aggiornamento compare quindi la richiesta del Controllo account utente: sul desktop sicuro, dove oggi
Grillo non legge. L'installatore la dice già a voce, e si può fare lo stesso. Un utente standard ha bisogno della
password di un amministratore. Anche il ritorno alla versione precedente fatto da `avvio.py` all'avvio scrive nella
cartella: va spostato nel passo elevato.

**L'installatore (`installatore/grillo.iss`).** Serve una seconda modalità: `PrivilegesRequired=admin`, cartella
`{autopf}\Grillo`, collegamenti per tutti gli utenti, e il lanciatore firmato. Inno offre
`PrivilegesRequiredOverridesAllowed=dialog` per scegliere, ma la finestra in più va detta dalla voce
dell'installatore. Va deciso come convivono le due modalità sullo stesso PC, che oggi hanno lo stesso `AppId`.

L'installazione per utente resta identica. Va corretto anche il non-obiettivo scritto in
`docs/it/installatore.md`: «Nessun installatore per tutti gli utenti».

**Documenti.** `docs/it/lettore.md:314` diventa: legge le app da amministratore solo con l'installazione per tutti
gli utenti, e su un account amministratore; mai la schermata di blocco né la richiesta del Controllo account utente.
Va aggiornata anche la versione inglese.

## La firma

| Strada | Costo | A chi è intestata | Va bene per `uiAccess`? | Note |
|---|---|---|---|---|
| SignPath Foundation | gratis | SignPath Foundation | sì | ha già rifiutato Grillo |
| Azure Artifact Signing | circa 10 $/mese (prezzo **da verificare**) | — | — | i singoli possono usarla solo negli Stati Uniti e in Canada: **esclusa** |
| **Certum Open Source Code Signing (SimplySign, nel cloud)** | **49 € + IVA**, rinnovo ogni ≤ 459 giorni | il nome della persona, «Open Source Developer …» | sì: radice pubblica, già sulla macchina | chiave nel cloud, senza lettore di schede; firma dal PC del proprietario, difficile in CI |
| OV commerciale (Certum Standard e simili) | circa 170 €+/anno | persona o ditta | sì | chiave su hardware obbligatoria dal 2023 |
| Certificato generato sul PC all'installazione | gratis | nessuno | sì | vedi approccio B |

Con un certificato pubblico si firma una volta il lanciatore e lo si committa firmato. Lo stesso certificato
risolverebbe anche l'installatore senza firma, con meno avvisi di SmartScreen col tempo. Va però contro un
non-obiettivo già scritto in `docs/it/installatore.md`: «Nessun certificato commerciale e nessun pagamento».
È una scelta del proprietario.

## Gli approcci

### A. Modello NVDA con certificato riconosciuto (raccomandato)

Una seconda modalità d'installazione, «per tutti gli utenti», in `Program Files\Grillo`:

- il nucleo parte dal lanciatore firmato con Certum;
- supervisore, interfaccia e assistente restano processi normali;
- il canale limita quello che si può chiedere al nucleo;
- l'aggiornatore passa per un passo elevato.

L'installazione per utente resta com'è, senza `uiAccess`.

- **Pro:** è la strada che Windows prevede e che NVDA e JAWS usano. Nessuna radice in più sul PC, nessun
  comportamento che gli antivirus guardano con sospetto. Il certificato serve anche all'installatore.
- **Contro:** 49 € a ogni rinnovo, e il nome del proprietario sul certificato. Ogni aggiornamento chiede
  l'elevazione. È il lavoro più lungo: lanciatore, installatore, aggiornatore, supervisore, canale, key_guard,
  documenti, prove dal vivo.

### B. Come A, ma con un certificato generato sul PC

L'installatore da amministratore crea sul PC un certificato radice unico, limitato alla firma del codice, e lo
mette tra le radici della macchina. Poi firma il lanciatore e **distrugge la chiave privata**. AutoHotkey invece la
tiene, ed è il suo punto debole. Se il lanciatore cambia, la nuova installazione completa, che è già elevata, rifà
tutto.

- **Pro:** gratis, nessun nome su un certificato, niente servizi esterni.
- **Contro:**
  - Aggiungere radici attendibili è il comportamento che MITRE (T1553.004) consiglia di segnalare. Precedenti:
    eDellRoot (Dell, 2015) e Superfish. Qualche antivirus potrebbe bloccare l'installatore, e chi conosce la
    sicurezza diffida di un programma che lo fa.
  - Se la chiave restasse sul PC sarebbe gravissimo: chiunque potrebbe firmare qualsiasi cosa per quella
    macchina.
  - Non risolve l'installatore senza firma.
  - Non è verificato che Windows applichi la limitazione d'uso della radice anche ai controlli TLS (**da provare**).

### C. Un aiutante elevato avviato da un'attività pianificata

All'installazione, con un'elevazione sola, si crea un'attività «esegui con i privilegi più elevati» all'accesso.
L'attività avvia un piccolo processo a livello alto, che legge le finestre da amministratore e riceve i tasti
quando sono in primo piano, e passa tutto al nucleo normale. Nessun certificato.

- **Pro:** gratis, nessuna firma.
- **Contro:**
  - Funziona solo sugli account amministratore, come A e B.
  - Soprattutto, è un amministratore completo, molto più di `uiAccess`. Ogni difetto nel leggere i dati di altre
    app, o ogni messaggio da un processo medio, può diventare una presa completa del PC. NVDA ha trattato
    «NVDA che gira elevato» come una falla (GHSA-cq78-fjp7-3rp5).
  - Serve un secondo lettore ridotto e un protocollo tra i due: più codice di A.
  - Il codice deve comunque stare in una cartella protetta. Sconsigliato.

### Scartati

- **Firmare `python.exe`**, o lasciare il codice in `%LOCALAPPDATA%` con il solo lanciatore in `Program Files`:
  funziona, ma apre il varco descritto sopra per qualsiasi programma sul PC.
- **Spegnere il Controllo account utente**, come su Reborn: toglie una protezione a tutto il PC.

## Risultati della prova (2026-12-12, elitedesk)

La prova si è fatta su elitedesk, non su Reborn: dal 2026-12-12 Reborn non si usa più, e lì il Controllo account
utente era spento.

**Ambiente:** Windows 10 Pro 22H2 (19045), Controllo account utente acceso, sessione grafica di adminmatto, un
amministratore con token diviso.

**Come:**

- due sonde in C, identiche tranne che per il manifest: una con `uiAccess="true"`, l'altra con `"false"`;
- un certificato auto-firmato creato sul PC, con la chiave non esportabile e cancellata subito dopo la firma;
- le sonde in `C:\Program Files\GrilloProvaUiAccess`, avviate a livello medio da un'attività nella sessione
  dell'utente, come farebbe il supervisore di Grillo;
- Gestione attività avviata da amministratore e tre frecce giù mandate da un processo a livello alto.

Programmi e script: `uiaccess-prova` nelle note condivise della sessione.

| Domanda | Risultato |
|---|---|
| Il certificato generato sul PC basta? | **Sì.** Firma valida, chiave privata assente dopo la firma, `TokenUIAccess=1`, livello **alto** (0x3000), token non elevato |
| Legge Gestione attività (UI Automation)? | **Sì.** Con il permesso il focus è «Elenco elementi»; senza, «(nessuno)» o solo il titolo della finestra |
| L'hook di tastiera riceve i tasti in Gestione attività? | **Sì.** Con il permesso tutte e tre le frecce, con `primo_piano_elevato=1`; senza, nessuna |
| `CreateProcess`/`Popen` del lanciatore | **Errore 740**, come previsto. Con `ShellExecute` (`Start-Process`) parte |
| Un figlio avviato con `CreateProcess` eredita il permesso? | **No.** Livello medio, `uiaccess=0` |
| Il livello medio può chiudere il lettore? | **No.** `Stop-Process` dà «Accesso negato» |
| Percorso corto (`C:\PROGRA~1\…`) | Su Windows 10 il permesso resta. Il difetto è segnalato solo per 24H2, da riprovare su Windows 11 |
| Marca temporale | Non serve: la firma senza marca temporale ha funzionato |
| Windows Defender | Nessuna segnalazione per la radice aggiunta né per l'eseguibile firmato |

**Cosa ne segue per il design:**

- L'approccio B, gratuito, funziona tecnicamente.
- Il supervisore deve avviare il nucleo con `ShellExecuteEx`.
- Il controllo «nucleo bloccato» deve stare dentro il nucleo, perché il supervisore non lo può chiudere.
- `grillo_nvdactl.exe`, figlio del nucleo, gira a livello medio senza permesso. Va bene così, ma va controllato
  che il servizio RPC di NVDA funzioni ancora tra livelli diversi.

**Da provare più avanti:**

- Windows 11 24H2 (percorso corto);
- antivirus diversi da Defender;
- un account standard, dove ci si aspetta che non legga le app da amministratore;
- la lettura completa dei grafici di Gestione attività con il lettore vero.

**Pulizia:** certificato radice, cartella in `Program Files`, attività e processi tolti, verificato dopo. Su
elitedesk il Controllo account utente era già acceso e non è stato toccato.

## Fonti

- Microsoft, sicurezza di UI Automation: https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-securityoverview
- Microsoft, impostazioni del Controllo account utente: https://learn.microsoft.com/en-us/windows/security/application-security/application-control/user-account-control/settings-and-configuration
- Errore 740 e `ShellExecute`: https://learn.microsoft.com/en-us/archive/blogs/winsdk/why-am-i-receiving-the-error-code-740-the-requested-operation-requires-elevation-when-launchingstarting-an-application
- J. Forshaw, 2019: https://www.tiraniddo.dev/2019/02/accessing-access-tokens-for-uiaccess.html
- Project Zero, febbraio 2026: https://projectzero.google/2026/02/windows-administrator-protection.html
- Freedom Scientific, difetto del percorso corto in 24H2: https://github.com/FreedomScientific/uiaccess-demo
- NVDA, sorgenti: https://github.com/nvaccess/nvda/tree/master/source (`setup.py`, `installer.py`, `nvda_slave.pyw`, `systemUtils.py`, `NVDAHelper/__init__.py`)
- NVDA, guida utente: https://download.nvaccess.org/documentation/userGuide.html
- NVDA, avvisi di sicurezza GHSA-727q-h8j2-6p45 e GHSA-cq78-fjp7-3rp5: https://github.com/nvaccess/nvda/security/advisories
- AutoHotkey, UIA ed `EnableUIAccess.ahk`: https://www.autohotkey.com/docs/v2/Program.htm, https://github.com/AutoHotkey/AutoHotkeyUX/blob/main/inc/EnableUIAccess.ahk
- Azure Artifact Signing: https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart
- Certum Open Source: https://shop.certum.eu/open-source-code-signing-on-simplysign.html
- Chiavi su hardware dal 2023: https://www.ssl.com/article/code-signing-key-storage-requirements-will-change-on-june-1-2023/
- MITRE T1553.004: https://attack.mitre.org/techniques/T1553/004/
