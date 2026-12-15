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
3. Solo dopo il punto 6, quando le cartelle sono provate solo degli amministratori: le DLL si cercano anche nella sua
   cartella e in `..\nativo` (`AddDllDirectory`), e `..\nativo` entra nel `PATH` (fino ad allora solo System32).
4. Si costruisce un ambiente chiuso, come in `grillo_lettore`, ma senza nessuna variabile di Grillo. Restano solo
   `COMPUTERNAME`, `NUMBER_OF_PROCESSORS`, `OS` e le `PROCESSOR_*`. `SystemRoot`, `windir`, `SystemDrive`,
   `COMSPEC`, `PATH`, `PATHEXT` e le cartelle protette (`ProgramFiles`, `ProgramData`...) si ricalcolano da
   Windows e da HKLM, come nel lettore. Le cartelle dell'utente le ritrova Python, dalle cartelle note del processo, mai
   dall'ambiente.
5. La cartella corrente diventa quella dell'installazione.
6. Prima di caricare `python312.dll` controlla il codice che girerà come SYSTEM: in `python\` `python312.dll`,
   `Lib`, `Lib\site-packages` e `DLLs`, e `python3.dll`, `vcruntime140.dll` e `vcruntime140_1.dll` se ci sono; nella
   cartella dell'installazione `grillo` e `grillo\__main__.py`, e `nativo` se c'è. Ognuno deve stare in `Program Files`
   (`ProgramFilesDir` di HKLM), raggiunto senza collegamenti né giunzioni (`GetFinalPathNameByHandleW` dà lo stesso
   percorso), e lui e ogni cartella fino a `Program Files` compresa devono poter essere cambiati solo dagli
   amministratori:
   - il proprietario è SYSTEM (`S-1-5-18`), Administrators (`S-1-5-32-544`) o TrustedInstaller
     (`S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464`);
   - c'è una DACL (una DACL nulla non basta);
   - nessuna voce della DACL dà a un altro SID un diritto che cambia: `FILE_WRITE_DATA`, `FILE_APPEND_DATA`,
     `FILE_WRITE_EA`, `FILE_WRITE_ATTRIBUTES`, `DELETE`, `WRITE_DAC`, `WRITE_OWNER`, e per le cartelle
     `FILE_DELETE_CHILD` (i diritti generici si traducono prima). Sulle cartelle contano anche le voci solo da
     ereditare (`INHERIT_ONLY_ACE`): `Users:(CI)(IO)(M)` su `python\` lascerebbe in pace la DLL ma renderebbe
     modificabili `Lib` e `site-packages`. L'unica eccezione è «CREATOR OWNER» solo da ereditare (come su
     `Program Files`): diventa chi crea, e in una cartella degli amministratori crea solo un amministratore. Su un
     file le voci solo da ereditare non valgono per niente. Le altre voci che concedono (oggetto, callback,
     composte) non devono avere nessuno di quei diritti, chiunque nominino; una voce di tipo sconosciuto, o una per
     «CREATOR OWNER» o «OWNER RIGHTS» che vale, basta a rifiutare. Le voci che negano e l'etichetta di integrità non
     contano: si accetta solo ciò che è certamente degli amministratori;
   - qualunque errore nel leggere i permessi vale come rifiuto.

   **Rischio accettato:** i file dentro queste cartelle (i moduli di `Lib`, i `.pyd` di `DLLs`, i pacchetti di
   `site-packages`, i moduli di `grillo`) non si controllano uno per uno. In una cartella solo degli amministratori,
   comprese le voci da ereditare, crearli o cambiarli chiede un amministratore; un amministratore che desse a mano a un
   utente il diritto su un singolo file resta fuori dal controllo.

   Nessun token dell'utente: il token SYSTEM che Windows dà a una tecnologia assistiva non ha `SeTcbPrivilege`,
   quindi `WTSQueryUserToken` lì fallisce (1314). Se il controllo non passa esce con 132, prima di caricare qualsiasi
   DLL dell'installazione. La stessa regola, sugli stessi percorsi, è in Python (`elevation.admin_only`,
   `secure_desktop.code_trusted`, 143), ma arriva troppo tardi per proteggere `python312.dll`, `vcruntime140.dll` e
   la libreria standard: con un'installazione in una cartella che l'utente può scrivere (per esempio `/DIR=C:\Grillo`)
   chi sostituisse la DLL diventerebbe SYSTEM. L'installatore già non registra la chiave `ATs` fuori da
   `Program Files\Grillo`; questo è il secondo lucchetto.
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
sull'installazione indicata dalla variabile `GRILLO_PROVA_INSTALL` (tutti i percorsi del punto 6) o, se manca, sul file o
sulla cartella indicati da `GRILLO_PROVA_FILE`, con `Program Files` preso da HKLM o, se c'è, dalla variabile
`GRILLO_PROVA_ROOT` (una cartella della prova), ed esce con 0 o 132.
Il programma vero ci arriva solo come SYSTEM sul desktop `Winlogon`, che una prova automatica non ha:
`tests/test_secure_launcher_windows.py` compila la versione di prova da sé (in una cartella temporanea) e controlla
che rifiuti una DLL in una cartella dell'utente, fuori da `Program Files` o dietro una giunzione, che accetti un file
di `Program Files` che solo gli amministratori cambiano, e che su un albero di cartelle con permessi scelti dalla prova
dia lo stesso verdetto di `elevation.admin_only` (proprietario non amministratore, un diritto che cambia per Users,
DACL nulla, «CREATOR OWNER» che vale, voci solo da ereditare e voci che negano); che su un'installazione intera di prova
dia lo stesso verdetto di `secure_desktop.code_trusted` (rifiuta se `Lib`, `site-packages`, `DLLs`, `grillo`,
`nativo` o una delle DLL è modificabile, o se manca una parte obbligatoria); e che `Program Files` e le cartelle di
Windows che contiene passino (solo lettura). Non va mai nel pacchetto né nel repo.

Compilato il 2026-12-15 (punto 6 su tutto il codice, voci da ereditare comprese) con i Visual Studio 2022 Build Tools (v143: `cl` 19.44.35230, `link` 14.44.35230.0) su
Windows 10, due volte con lo stesso risultato, provato con `tests/test_secure_launcher_windows.py`. Dipende ancora solo
da `KERNEL32.dll`, `ADVAPI32.dll` e `USER32.dll` (`dumpbin /dependents`):

| File | SHA-256 |
|---|---|
| `grillo_protetto.exe` | `0aca2fe6731822bc555fac0d70f0cd324addd3ddf4ddfa159386e103eabd8b93` |
