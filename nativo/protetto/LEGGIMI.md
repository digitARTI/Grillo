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
6. Carica `python312.dll` con il percorso completo della sua cartella.
7. Avvia Python isolato: `-I -X utf8 -c <avvio>`. L'avvio mette in testa a `sys.path` la cartella
   dell'installazione (la cartella padre di quella di `python312.dll`), imposta
   `sys.argv = ["grillo", "--secure-desktop"]` ed esegue il pacchetto `grillo` come `__main__`.

Ignora i suoi argomenti, `StartParams` compreso. È un programma «finestra» (`/SUBSYSTEM:WINDOWS`): non apre una
console.

## Codici d'uscita

| Codice | Significato |
|---|---|
| 130 | Il processo non è SYSTEM |
| 131 | Il desktop di input non è `Winlogon` |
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

Compilato il 2026-12-15 con i Visual Studio 2022 Build Tools (v143: `cl` 19.44.35230, `link` 14.44.35230.0) su
Windows 10, due volte con lo stesso risultato, provato con `tests/test_secure_launcher_windows.py`:

| File | SHA-256 |
|---|---|
| `grillo_protetto.exe` | `108afb840f8b14879218d22c2da2b5753c1cab1928cb680f6489f254124f0ac4` |
