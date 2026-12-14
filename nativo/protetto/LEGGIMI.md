# grillo_protetto

Il programma che Windows avvia per la tecnologia assistiva registrata come `grillo`
(`HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo`): avvia la copia sicura di Grillo
(`grillo --secure-desktop`, `grillo/secure_desktop.py`), quella che legge le richieste di Windows (UAC) sul desktop
protetto. Sta nella cartella `python\` dell'installazione per tutti gli utenti, accanto a `python312.dll`.

Il manifest dice `asInvoker` e `uiAccess="false"`: non chiede permessi. Windows lo avvia come SYSTEM sul desktop
`Winlogon` quando si apre una richiesta, ma anche nella sessione dell'utente, come l'utente, sul desktop `Default`
(all'avviso «acceso» e quando la richiesta si chiude). Quelle copie devono uscire subito e in silenzio.

## Che cosa fa

1. Le DLL si cercano solo in Windows (`SetDefaultDllDirectories`).
2. **Prima di tutto il resto** controlla che il processo sia SYSTEM (`GetTokenInformation(TokenUser)` +
   `IsWellKnownSid(WinLocalSystemSid)`) e che il desktop di input si chiami `Winlogon` (`OpenInputDesktop` +
   `GetUserObjectInformationW(UOI_NAME)`). Se no esce, con 130 o 131: nessun file scritto, nessuna finestra,
   nessun suono, Python non si carica. È la strada di ogni avvio nella sessione dell'utente.
3. Le DLL si cercano anche nella sua cartella e in `..\nativo` (`AddDllDirectory`).
4. Si costruisce un ambiente chiuso, come in `grillo_lettore`, ma senza nessuna variabile di Grillo. Restano solo
   `COMPUTERNAME`, `NUMBER_OF_PROCESSORS`, `OS` e le `PROCESSOR_*`. `SystemRoot`, `windir`, `SystemDrive`,
   `COMSPEC`, `PATH`, `PATHEXT` e le cartelle protette (`ProgramFiles`, `ProgramData`...) si ricalcolano da
   Windows e da HKLM, come nel lettore. Le cartelle dell'utente le ritrova Python, dal token della sessione, mai
   dall'ambiente.
5. La cartella corrente diventa quella dell'installazione.
6. Controlla `python312.dll` prima di caricarla: deve stare in `Program Files` (`ProgramFilesDir` di HKLM),
   raggiunta senza collegamenti né giunzioni (`GetFinalPathNameByHandleW` dà lo stesso percorso), e né lei né le
   cartelle fino a `Program Files` compresa devono essere modificabili da un programma normale dell'utente della
   sessione. Il token è quello di `WTSQueryUserToken` (`wtsapi32.dll` caricata per nome da System32), con
   Administrators solo in negazione e livello medio, e `AccessCheck` come `elevation.trusted_file`. Se no esce
   con 132. Il controllo di Python (143, `code_trusted`) arriva troppo tardi per proteggere `python312.dll`,
   `vcruntime140.dll` e la libreria standard: con un'installazione in una cartella che l'utente può scrivere (per
   esempio `/DIR=C:\Grillo`) chi sostituisse la DLL diventerebbe SYSTEM. L'installatore già non registra la chiave
   `ATs` fuori da `Program Files\Grillo`; questo è il secondo lucchetto.
7. Carica `python312.dll` con il percorso completo della sua cartella.
8. Avvia Python isolato: `-I -X utf8 -c <avvio>`. L'avvio mette in testa a `sys.path` la cartella
   dell'installazione (la cartella padre di quella di `python312.dll`), imposta
   `sys.argv = ["grillo", "--secure-desktop"]` ed esegue il pacchetto `grillo` come `__main__`.

Ignora i suoi argomenti, `StartParams` compreso. È un programma «finestra» (`/SUBSYSTEM:WINDOWS`): non apre una
console.

## Codici d'uscita

| Codice | Significato |
|---|---|
| 130 | Il processo non è SYSTEM |
| 131 | Il desktop di input non è `Winlogon` |
| 132 | `python312.dll` o una delle sue cartelle può essere cambiata dall'utente della sessione, o non è in `Program Files` |
| 120 | `python312.dll` non si carica |
| 121 | Manca `Py_Main` |
| 122 | Un percorso è troppo lungo, o la cartella dell'installazione non può diventare quella corrente |
| 123 | Non riesce a sistemare l'ambiente |
| altri | Quelli di Python: 140–144 sono i controlli di `grillo --secure-desktop` |

## File

| File | Che cos'è | Licenza |
|---|---|---|
| `grillo_protetto.c` | Il programma | GPL-3.0-or-later, di Grillo |
| `protetto.manifest` | Il suo manifest: `asInvoker`, `uiAccess="false"` | GPL-3.0-or-later, di Grillo |
| `compila.ps1` | Lo script di compilazione | GPL-3.0-or-later, di Grillo |

## Compilare

Serve MSVC per x64: Visual Studio 2022, o i suoi Build Tools, con gli strumenti C++ x64. Lo script trova
`vcvars64.bat` con `vswhere`, o lo si indica con `-VcVars`:

    powershell -ExecutionPolicy Bypass -File nativo\protetto\compila.ps1

Il risultato è `nativo\grillo_protetto.exe`, che sta nel repo già compilato. Si compila con `/MT`: dipende solo da
`KERNEL32.dll`, `ADVAPI32.dll` e `USER32.dll`. Non ha un gemello di prova: senza `uiAccess` si lancia da qualunque
cartella. `tools\create_package.py` lo mette nella cartella `python\` del pacchetto, e `tools/package_check.py`
rifiuta un pacchetto che non lo ha. Arriva solo con l'installatore completo (un cambiamento in `nativo\` chiede una
nuova `BASE`, vedi `tools/publish_release.py`).

Si compila con `/Brepro` (compilatore e linker): lo stesso sorgente con lo stesso compilatore dà gli stessi byte.

### La versione di prova

`compila.ps1 -Prova [-Uscita <file>]` compila con `/DGRILLO_PROVA` un programma che fa solo il controllo del punto 6,
sul file indicato dalla variabile `GRILLO_PROVA_FILE` e con il token del suo stesso processo, ed esce con 0 o 132.
Il programma vero ci arriva solo come SYSTEM sul desktop `Winlogon`, che una prova automatica non ha:
`tests/test_secure_launcher_windows.py` compila la versione di prova da sé (in una cartella temporanea) e controlla
che rifiuti una DLL in una cartella dell'utente, fuori da `Program Files` o dietro una giunzione, e che accetti un file
di `Program Files` che solo gli amministratori cambiano. Non va mai nel pacchetto né nel repo.

Compilato il 2026-12-15 con i Visual Studio 2022 Build Tools (v143: `cl` 19.44.35230, `link` 14.44.35230.0) su
Windows 10, due volte con lo stesso risultato, provato con `tests/test_secure_launcher_windows.py`. Dipende ancora solo
da `KERNEL32.dll`, `ADVAPI32.dll` e `USER32.dll` (`dumpbin /dependents`):

| File | SHA-256 |
|---|---|
| `grillo_protetto.exe` | `0a6f6e6c969c2f41e0f07e367bd37ccad4135d2a7539dd7f8898523ffb1adbdc` |
