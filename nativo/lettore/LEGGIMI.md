# grillo_lettore

Il programma che avvia il nucleo di Grillo (`grillo --core`) con il permesso uiAccess, quello che serve per
leggere le app avviate come amministratore. Il permesso lo chiede il manifest; Windows lo concede solo a un
programma firmato che sta in una cartella protetta (`Program Files`), cioè nell'installazione per tutti gli
utenti. Lo avvia il supervisore (`grillo/supervisor.py`).

Non avvia nient'altro: assistente, interfaccia e supervisore restano `pythonw.exe` normali.

## Che cosa fa

1. Le DLL si cercano solo in Windows, nella sua cartella e in `..\nativo` (`SetDefaultDllDirectories`,
   `AddDllDirectory`): il `PATH` ereditato non conta per le DLL.
2. Si costruisce un ambiente chiuso. Restano solo un elenco fisso di variabili di Grillo (`GRILLO` nel sorgente:
   `GRILLO_CHANNEL`, `GRILLO_MUTE`, `GRILLO_LANGUAGE`...) e di variabili dell'utente (`KEEP`: `TEMP`,
   `USERPROFILE`, `LOCALAPPDATA`, `APPDATA`, `BRLAPI_AUTH`...). Non passano `GRILLO_SETTINGS` e
   `GRILLO_POLICIES` (né `GRILLO_IMPOSTAZIONI` e `GRILLO_CRITERI`): servono alle prove e aggirerebbero le regole
   del PC. Le altre variabili si ricalcolano e non si ereditano mai:
   - `SystemRoot`, `windir` e `SystemDrive` vengono da Windows, e `COMSPEC` è `cmd.exe` di System32;
   - le cartelle protette si leggono in HKLM: `ProgramFiles`, `ProgramFiles(x86)`, `ProgramW6432`,
     `CommonProgramFiles*` da `...\Windows\CurrentVersion`, `ProgramData`, `ALLUSERSPROFILE` e `PUBLIC` da
     `ProfileList`. Il nucleo ci cerca dei file (le regole in ProgramData, la DLL di accessibilità di
     LibreOffice), e così fanno i server COM. Un valore che manca toglie la variabile;
   - `PATH` diventa `System32;Windows;System32\Wbem;<installazione>\nativo`, quindi anche i programmi avviati
     per nome si cercano solo lì;
   - `PATHEXT` torna quello predefinito di Windows.
   Tutto il resto sparisce. Tra le altre: `__PYVENV_LAUNCHER__` (anche con `-I` Python la prende come proprio
   eseguibile, e con essa un altro `._pth` o un altro `pyvenv.cfg`), `PYTHON*`, `QT_*`, `OPENSSL_*` e
   `JAVA_HOME` (il nucleo cercherebbe lì il ponte di Java).
3. La cartella corrente diventa quella dell'installazione.
4. Carica `python312.dll` con il percorso completo della sua cartella.
5. Avvia Python isolato: `-I -X utf8 -c <avvio>`. L'avvio mette in testa a `sys.path` la cartella
   dell'installazione (la cartella padre di quella di `python312.dll`), imposta
   `sys.argv = ["grillo", "--core"]` ed esegue il pacchetto `grillo` come `__main__`.
6. Accetta un solo argomento: l'uuid del file d'avvio scritto dal supervisore (vedi sotto). Se è un uuid4 scritto
   come lo scrive Python (`8-4-4-4-12` cifre esadecimali minuscole, versione 4), il nucleo riceve
   `--start-file <uuid>` e le variabili `GRILLO` dell'ambiente vanno via (anche quelle di `HKCU\Environment`, che
   AppInfo passa): arrivano solo dal file; qualsiasi altra cosa sulla riga di comando viene ignorata. Restituisce il codice di uscita
   di Python. Codici suoi: 120 se `python312.dll`
   non si carica, 121 se manca `Py_Main`, 122 se un percorso è troppo lungo o la cartella dell'installazione
   non può diventare quella corrente, 123 se non riesce a sistemare l'ambiente.

È un programma «finestra» (`/SUBSYSTEM:WINDOWS`): non apre una console, come `pythonw.exe`.

## Il file d'avvio

Un programma uiAccess si avvia solo con `ShellExecuteEx`, che passa dal servizio AppInfo. AppInfo **non** passa al
nuovo processo l'ambiente di chi lo chiama, ma quello predefinito dell'utente (provato su Windows 10 22H2): le
variabili di Grillo, `GRILLO_CHANNEL` compresa, non arriverebbero. Per questo:

0. il lanciatore lo usa solo un supervisore **non elevato**. Se Grillo gira da amministratore (token elevato, o un
   amministratore che UAC non divide: UAC spento, l'Administrator predefinito; `core_launch.elevated`), il nucleo
   parte con `Popen` e il suo ambiente, senza lanciatore né file d'avvio: un nucleo elevato legge già le app avviate
   come amministratore. Il diario del supervisore dice ogni volta quale strada ha preso («The core starts with the
   uiAccess launcher» oppure «This Grillo is elevated: the core starts without the uiAccess launcher…»), e la
   diagnostica dice «le leggo»;

1. il supervisore scrive `%LOCALAPPDATA%\Grillo\avvio\<uuid4>.json` (la cartella che dà `SHGetKnownFolderPath`, non la
   variabile d'ambiente), un file nuovo che non ne sovrascrive mai un altro, con le sole variabili dell'elenco
   `GRILLO` qui sopra (in Python: `START_VARIABLES` di `grillo/core_launch.py`, una prova li confronta). Lo fa
   senza mai seguire una giunzione, perché in `%LOCALAPPDATA%` scrive anche un programma normale dell'utente (un
   supervisore elevato non scrive mai qui, punto 0; le cautele restano comunque):
   - `Grillo` e `avvio` devono essere cartelle vere, non giunzioni né collegamenti (se mancano le crea);
   - il file si crea per handle (`CREATE_NEW`, senza seguire reparse point), all'inizio con una DACL solo per
     SYSTEM; se il suo percorso finale non è quello atteso, si cancella dallo stesso handle e l'avvio ripiega;
   - solo dopo si scrivono i dati e, sempre sull'handle, proprietario = utente del token e DACL utente + SYSTEM;
   - la pulizia dei file vecchi apre e cancella per handle, e solo se il file è davvero in `avvio`;
2. passa al lanciatore **solo l'uuid**, mai la chiave: la riga di comando di un processo la legge qualunque
   programma;
3. il lanciatore controlla l'uuid e lo passa al nucleo (punto 6 di «Che cosa fa»);
4. il nucleo apre il file per handle, senza seguire i reparse point, e controlla sull'handle che:
   - il percorso finale (`GetFinalPathNameByHandle`) sia esattamente `<LOCALAPPDATA>\Grillo\avvio\<uuid>.json`, con
     `LOCALAPPDATA` quello di `SHGetKnownFolderPath`: niente giunzioni da lì in giù;
   - il proprietario sia l'utente del token.

   La cartella nota **non** viene dal token: `SHGetKnownFolderPath` legge `User Shell Folders` in HKCU, che
   l'utente stesso può cambiare. Il controllo del percorso esclude le giunzioni sotto quella cartella, non che
   l'utente la sposti. La garanzia vera è il proprietario: un file dell'utente del token, che solo lui (e SYSTEM) può
   scrivere. Un programma dello stesso utente può comunque leggere o preparare un file d'avvio, come può già
   leggere l'ambiente del nucleo senza uiAccess (rischio accettato, sotto). Il nucleo controlla anche che il file:
   - abbia un solo collegamento e al massimo 64 KiB;
5. lo legge dallo stesso handle, lo cancella (`FILE_DISPOSITION_INFO` sullo stesso handle) e mette nell'ambiente solo
   i nomi dell'elenco. Se il file manca o un controllo non torna, lo scrive nel diario e si ferma come quando manca
   la chiave del canale (codice 3): il supervisore ripiega sul nucleo senza uiAccess;
6. il supervisore, a ogni avvio, cancella i file d'avvio rimasti da più di un minuto (solo quelli con nome
   `<uuid4>.json`).

Senza il lanciatore (installazione per utente, o il ripiego) il nucleo parte con `Popen` e il suo ambiente, come
sempre: il file d'avvio non c'è.

Rischio accettato: per qualche istante la chiave del canale sta in un file che i programmi dello stesso utente
possono leggere, come succede già con l'ambiente del nucleo senza uiAccess. Il canale limita comunque i comandi che
arrivano mentre in primo piano c'è un'app da amministratore (`grillo/command_gate.py`).

## Rischi che restano

`TEMP`, `TMP` e le cartelle dell'utente vengono da chi lo avvia. Puntano comunque a
cartelle dell'utente, e nessuna fa caricare codice.

## File

| File | Che cos'è | Licenza |
|---|---|---|
| `grillo_lettore.c` | Il programma | GPL-3.0-or-later, di Grillo |
| `uiaccess.manifest` | Il manifest di `grillo_lettore.exe`: `uiAccess="true"` | GPL-3.0-or-later, di Grillo |
| `prova.manifest` | Lo stesso, con `uiAccess="false"`: per `grillo_lettore_prova.exe` | GPL-3.0-or-later, di Grillo |
| `compila.ps1` | Lo script di compilazione | GPL-3.0-or-later, di Grillo |

## Compilare

Serve MSVC per x64: Visual Studio 2022, o i suoi Build Tools, con gli strumenti C++ x64. Lo script trova
`vcvars64.bat` con `vswhere`, o lo si indica con `-VcVars`:

    powershell -ExecutionPolicy Bypass -File nativo\lettore\compila.ps1

I risultati sono `nativo\grillo_lettore.exe` e `nativo\grillo_lettore_prova.exe`, che stanno nel repo già
compilati: per lavorare su Grillo e per fare il pacchetto il compilatore non serve. Si compila con `/MT`, quindi
il programma dipende solo da `KERNEL32.dll`, senza `vcruntime140.dll`.

`tools\create_package.py` mette `grillo_lettore.exe` nella cartella `python\` del pacchetto, accanto a
`python312.dll`. `grillo_lettore_prova.exe` non va nel pacchetto: senza il permesso, si può lanciare da
qualunque cartella e senza firma, e lo usano solo le prove (`tests/test_launcher_windows.py`).

Gli aggiornamenti portano solo il codice e non possono contenere programmi: il lanciatore arriva solo con
l'installatore completo (un cambiamento in `nativo\` chiede una nuova `BASE`, vedi `tools/publish_release.py`).

Si compila con `/Brepro` (compilatore e linker): niente data e ora nel programma, quindi lo stesso sorgente con lo
stesso compilatore dà gli stessi byte. Chi ricompila può confrontare gli SHA-256 qui sotto.

Compilati il 2026-12-13 (rifatti dopo la prova dal vivo: l'uuid del file d'avvio) con i Visual Studio 2022 Build
Tools (v143) su Windows 10, due volte con lo stesso risultato, provati con `tests/test_launcher_windows.py`,
`tests/test_supervisor_windows.py` e `tests/test_start_file_windows.py`:

| File | SHA-256 |
|---|---|
| `grillo_lettore.exe` | `c8df82d23d01a42e3c86b76d05175f30536a7078253698ad21419fc467cba029` |
| `grillo_lettore_prova.exe` | `a31f8b096528012bd040efbdf790531882ca6f55eacf9ccee13d8fe1d2553f64` | La firma e il permesso vero si provano dopo, con l'installazione per tutti gli
utenti.
