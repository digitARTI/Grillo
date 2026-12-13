# grillo_lettore

Il programma che avvia il nucleo di Grillo (`grillo --core`) con il permesso uiAccess, quello che serve per
leggere le app avviate come amministratore. Il permesso lo chiede il manifest; Windows lo concede solo a un
programma firmato che sta in una cartella protetta (`Program Files`), cioè nell'installazione per tutti gli
utenti. Lo avvia il supervisore (`grillo/supervisor.py`).

Non avvia nient'altro: assistente, interfaccia e supervisore restano `pythonw.exe` normali.

## Che cosa fa

1. Le DLL si cercano solo in Windows, nella sua cartella e in `..\nativo` (`SetDefaultDllDirectories`,
   `AddDllDirectory`): il `PATH` ereditato non conta per le DLL.
2. Si costruisce un ambiente chiuso. Restano solo le variabili `GRILLO_*` e un elenco fisso di variabili di
   sistema (`KEEP` nel sorgente: `TEMP`, `USERPROFILE`, `LOCALAPPDATA`, `APPDATA`, `PROGRAMDATA`,
   `ProgramFiles`...). `SystemRoot`, `windir` e `COMSPEC` si ricalcolano da Windows; `PATH` diventa
   `System32;Windows;System32\Wbem;<installazione>\nativo`, e quindi anche i programmi avviati per nome si
   cercano solo lì; `PATHEXT` torna quello predefinito di Windows. Tutto il resto sparisce: tra le altre
   `__PYVENV_LAUNCHER__` (anche con `-I` Python la prende come proprio eseguibile, e con essa un altro `._pth`
   o un altro `pyvenv.cfg`), `PYTHON*`, `QT_*`, `OPENSSL_*` e `JAVA_HOME` (il nucleo cercherebbe lì il ponte
   di Java).
3. La cartella corrente diventa quella dell'installazione.
4. Carica `python312.dll` con il percorso completo della sua cartella.
5. Avvia Python isolato: `-I -X utf8 -c <avvio>`. L'avvio mette in testa a `sys.path` la cartella
   dell'installazione (la cartella padre di quella di `python312.dll`), imposta
   `sys.argv = ["grillo", "--core"]` ed esegue il pacchetto `grillo` come `__main__`.
6. Ignora i propri argomenti e restituisce il codice di uscita di Python. Codici suoi: 120 se `python312.dll`
   non si carica, 121 se manca `Py_Main`, 122 se un percorso è troppo lungo o la cartella dell'installazione
   non può diventare quella corrente, 123 se non riesce a sistemare l'ambiente.

Rischio che resta: `TEMP`, `TMP` e le cartelle dell'utente vengono da chi lo avvia. Puntano comunque a
cartelle dell'utente, e nessuna fa caricare codice.

È un programma «finestra» (`/SUBSYSTEM:WINDOWS`): non apre una console, come `pythonw.exe`.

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

Compilati il 2026-12-13 (rifatti dopo la revisione, ambiente chiuso) con i Visual Studio 2022 Build Tools (v143) su Windows 10, provati con
`tests/test_launcher_windows.py`. La firma e il permesso vero si provano dopo, con l'installazione per tutti gli
utenti.
