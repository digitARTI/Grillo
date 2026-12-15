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
   Windows e da HKLM, come nel lettore. Le cartelle dell'utente le ritrova Python, dalle cartelle note del processo, mai
   dall'ambiente.
5. La cartella corrente diventa quella dell'installazione.
6. Controlla `python312.dll` prima di caricarla: deve stare in `Program Files` (`ProgramFilesDir` di HKLM),
   raggiunta senza collegamenti né giunzioni (`GetFinalPathNameByHandleW` dà lo stesso percorso), e lei e ogni
   cartella fino a `Program Files` compresa devono poter essere cambiate solo dagli amministratori:
   - il proprietario è SYSTEM (`S-1-5-18`), Administrators (`S-1-5-32-544`) o TrustedInstaller
     (`S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464`);
   - c'è una DACL (una DACL nulla non basta);
   - nessuna voce della DACL che vale per l'oggetto (non `INHERIT_ONLY_ACE`) dà a un altro SID un diritto che
     cambia: `FILE_WRITE_DATA`, `FILE_APPEND_DATA`, `FILE_WRITE_EA`, `FILE_WRITE_ATTRIBUTES`, `DELETE`,
     `WRITE_DAC`, `WRITE_OWNER`, e per le cartelle `FILE_DELETE_CHILD` (i diritti generici si traducono prima).
     Le altre voci che concedono (oggetto, callback, composte) non devono avere nessuno di quei diritti, chiunque
     nominino; una voce di tipo sconosciuto, o una per «CREATOR OWNER» o «OWNER RIGHTS» che vale per l'oggetto, basta a
     rifiutare. Le voci che negano e l'etichetta di integrità non contano: si accetta solo ciò che è certamente
     degli amministratori;
   - qualunque errore nel leggere i permessi vale come rifiuto.

   Nessun token dell'utente: il token SYSTEM che Windows dà a una tecnologia assistiva non ha `SeTcbPrivilege`,
   quindi `WTSQueryUserToken` lì fallisce (1314). La stessa regola è in `elevation.admin_only`, che usa il
   controllo di Python (143). Se no esce con 132. Il controllo di Python (143, `code_trusted`) arriva troppo tardi per proteggere `python312.dll`,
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
| 132 | `python312.dll` o una delle sue cartelle non è solo degli amministratori (proprietario e DACL, punto 6), o non è in `Program Files` |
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
sul file indicato dalla variabile `GRILLO_PROVA_FILE`, con `Program Files` preso da HKLM o, se c'è, dalla variabile
`GRILLO_PROVA_ROOT` (una cartella della prova), ed esce con 0 o 132.
Il programma vero ci arriva solo come SYSTEM sul desktop `Winlogon`, che una prova automatica non ha:
`tests/test_secure_launcher_windows.py` compila la versione di prova da sé (in una cartella temporanea) e controlla
che rifiuti una DLL in una cartella dell'utente, fuori da `Program Files` o dietro una giunzione, che accetti un file
di `Program Files` che solo gli amministratori cambiano, e che su un albero di cartelle con permessi scelti dalla prova
dia lo stesso verdetto di `elevation.admin_only` (proprietario non amministratore, un diritto che cambia per Users,
DACL nulla, «CREATOR OWNER» che vale, voci solo da ereditare e voci che negano). Non va mai nel pacchetto né nel repo.

Compilato il 2026-12-15 (controllo del punto 6 senza token) con i Visual Studio 2022 Build Tools (v143: `cl` 19.44.35230, `link` 14.44.35230.0) su
Windows 10, due volte con lo stesso risultato, provato con `tests/test_secure_launcher_windows.py`. Dipende ancora solo
da `KERNEL32.dll`, `ADVAPI32.dll` e `USER32.dll` (`dumpbin /dependents`):

| File | SHA-256 |
|---|---|
| `grillo_protetto.exe` | `64ef11919b1e3ccdc57deea88f47077fa96551b1457a664838fb86f1cede422d` |
