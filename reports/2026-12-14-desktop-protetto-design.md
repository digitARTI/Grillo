# Grillo legge la richiesta del Controllo account utente (desktop protetto): design

Stato: approvato dall'utente il 2026-12-14; fase 0 (prova) fatta lo stesso giorno, risultati sotto. Prima fase del desktop protetto: **solo la richiesta UAC** (decisione dell'utente del
2026-12-14). La schermata di blocco e quella di accesso sono la fase successiva e riusano quello che si costruisce
qui. Strada scelta dall'utente: **come NVDA** (approccio A sotto).

## Perché

La richiesta del Controllo account utente («Vuoi consentire a questa app di apportare modifiche?») compare sul
desktop protetto. Lì un programma normale non arriva, e nemmeno Grillo con `uiAccess`
([installer.md](../docs/installer.md), non obiettivi). Oggi chi usa Grillo sente il silenzio: non sa quale
programma chiede i permessi, né chi lo pubblica, e conferma alla cieca, o chiede aiuto, o apre l'Assistente vocale.
È esattamente il momento in cui serve sapere cosa si conferma. NVDA e JAWS installati lo leggono.

Il pubblico è chi ha l'installazione per tutti gli utenti, quindi un account amministratore: è il caso in cui la
richiesta compare con i pulsanti Sì e No. Nessuna scelta tecnica per la persona.

## Obiettivi

- Quando compare la richiesta UAC, Grillo dice entro pochi secondi il titolo, il programma, l'editore verificato
  (o «sconosciuto») e il pulsante con il focus. Tab, frecce, Invio, Esc, Alt+S/Alt+N si leggono come sempre.
- Funziona anche la barra braille, con gli stessi tasti di tutti i giorni.
- Stessa lingua, voce, velocità e volume che la persona usa di solito, senza che debba fare niente.
- Nessuna richiesta UAC in più per farlo funzionare o per cambiare la voce.
- Quando la richiesta si chiude, il Grillo dell'utente riprende come prima, barra braille compresa.

## Non obiettivi

- Schermata di blocco (Win+L) e schermata di accesso: fase 2, con un suo design. Qui si annota solo cosa serve
  per non doverle rifare (vedi «Verso la fase 2»).
- Installazione per l'utente: il codice girerebbe come SYSTEM da una cartella che l'utente può scrivere. Lì
  Grillo resta muto sulla UAC, come oggi, e la documentazione lo dice.
- Provare a fondo l'account standard che inserisce la password di un amministratore. Il meccanismo è lo stesso e
  la copia parte anche lì (vedi «Richieste con password»), ma le prove dal vivo di questa fase sono su un
  amministratore.
- L'assistente, i modelli che capiscono lo schermo, l'OCR, i ricevitori delle altre app, la rete, gli
  aggiornamenti: sul desktop protetto non ci sono.

## Anti-obiettivi: falliremmo anche se tecnicamente funzionasse

- **Un varco verso SYSTEM.** La copia sul desktop protetto gira come SYSTEM. Un programma dell'utente non deve mai
  poterle far caricare codice, librerie, moduli o modelli suoi, né farle eseguire comandi. Più rigido di
  `uiAccess`, perché SYSTEM può tutto.
- **Una voce che dice il falso o tace.** Se la copia non parte o si blocca, Windows deve restare usabile come
  oggi: nessuna richiesta UAC bloccata, nessun tasto mangiato. Meglio muta che appesa.
- **Il Grillo dell'utente che si rompe**: due Grillo che parlano insieme, la barra braille contesa e persa, i tasti
  del lettore che restano bloccati dopo la richiesta.
- **Una richiesta UAC a ogni cambio di impostazioni.**

## Come funziona in Windows (dal codice di NVDA, da verificare sulla prova)

1. Una tecnologia di accessibilità si registra in `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\<nome>`
   con il programma da avviare e i suoi parametri (NVDA: `nvda_nvda_v1`, parametro `--ease-of-access`).
2. La copia che gira nella sessione dell'utente dice a Windows che è accesa: scrive
   `HKCU\...\AccessibilityTemp\<nome>` e preme da sola Win+U, che fa leggere quel valore a Windows
   (`easeOfAccess.notify` di NVDA). Alla chiusura fa lo stesso con l'altro valore.
3. Quando l'input passa al desktop protetto (UAC), il servizio di Accessibilità di Windows (ATBroker) avvia su quel
   desktop una copia del programma registrato, come SYSTEM, nella sessione dell'utente; la chiude quando il desktop
   protetto se ne va.
4. NVDA, in quella copia, gira in «modalità sicura»: niente componenti aggiuntivi, niente salvataggi, impostazioni
   da `systemConfig` nella cartella di installazione.

Da verificare con la prova (fase 0): i valori esatti della chiave `ATs` e di `AccessibilityTemp`, che Win+U non
apra una finestra visibile su Windows 10 22H2 e 11, l'account e il desktop con cui parte la copia, se la chiude
Windows o deve uscire da sola, quanto tempo passa tra la comparsa della richiesta e la prima parola.

## Approcci considerati

| | Come | Perché sì / no |
|---|---|---|
| **A (scelto)** | Come NVDA: sul desktop protetto parte il nucleo di Grillo in una modalità ridotta | Stessi comandi e stessa barra braille; base per la fase 2. Costo: molto Python come SYSTEM, quindi molti divieti, e l'avvio deve essere veloce |
| B | Un piccolo lettore nativo in C che legge solo la finestra UAC con la voce di Windows | Parte subito e ha poco codice come SYSTEM, ma niente braille, comandi diversi, un secondo lettore da mantenere e inutile per la fase 2 |
| C | Un servizio di sistema che sorveglia i cambi di desktop e avvia Grillo | Scartato: NVDA l'ha usato e tolto per problemi di sicurezza; un servizio sempre acceso come SYSTEM è più esposto della copia avviata da Windows |

## Il disegno

### 1. Registrazione (installatore, solo per tutti gli utenti)

- L'installatore elevato scrive la chiave `ATs\grillo` (nome definitivo dopo la prova) con il programma
  `{app}\python\pythonw.exe` e i parametri `-I -m grillo --secure-desktop`, o un piccolo lanciatore nativo se la
  prova mostra che `ATs` vuole un solo eseguibile senza argomenti liberi. Cartella di lavoro `{app}`.
- `-I` (modalità isolata): nessun `PYTHONPATH`, nessuna cartella dell'utente, nessun `site-packages` dell'utente.
- La disinstallazione toglie la chiave e il valore in `AccessibilityTemp` di chi disinstalla.
- Per l'utente: nessuna registrazione. Se in una macchina c'è solo l'installazione per l'utente, niente cambia.

### 2. Il Grillo dell'utente avvisa Windows

- Nell'installazione per tutti gli utenti, il supervisore all'avvio fa come `easeOfAccess.notify` di NVDA (accesa),
  alla chiusura il contrario. Solo se la chiave `ATs\grillo` esiste e punta alla cartella di questa installazione.
- Se NVDA o JAWS sono aperti nella sessione, Grillo non avvisa Windows: leggono già loro la richiesta, e due voci
  più una barra contesa sono proprio quello che non vogliamo (scelta mia). Si riguarda a ogni avvio di Grillo.
- Un'impostazione `reader.secure_desktop` (sì di default; «Leggere le richieste di Windows (Controllo account
  utente)» nella finestra delle impostazioni): con no, il supervisore non avvisa Windows e la copia non parte.
- Se il Grillo dell'utente è chiuso normalmente, sulla UAC non parte niente: come NVDA. Se invece è caduto senza
  avvisare Windows, la copia parte lo stesso e parla (meglio che il silenzio); per la barra vedi il punto 5
  (scelta mia).

### 3. La copia sul desktop protetto (`python -m grillo --secure-desktop`)

È il lettore (`reader.main`, come `--reader`) con una modalità `secure` decisa all'avvio e mai cambiata:

- **Controlli all'avvio, prima di importare altro:** gira come SYSTEM (`S-1-5-18`); il desktop di input è quello
  protetto (`Winlogon`); la cartella del codice è l'installazione per tutti gli utenti (`all-users.json`) e non è
  scrivibile da utenti normali (`elevation`, come per `uiAccess`). Se uno fallisce: esce subito, codice proprio,
  una riga di registro.
- **Ambiente:** si ignorano tutte le variabili `GRILLO_*`, `APPDATA`, `LOCALAPPDATA`, `PROGRAMDATA` dell'ambiente;
  i percorsi si ricalcolano dalle cartelle note di sistema. Le difese di `elevation.prepare_comtypes` e
  `pywin32_gen_protected` valgono anche qui (comtypes in memoria, cache pywin32 solo dal pacchetto).
- **Cosa non c'è:** supervisore, canale, interfaccia, assistente, ricevitori (servizio di NVDA, JAWS, SAPI),
  `grillo_nvdactl.exe`, OCR e modelli di visione, web, appunti in scrittura, Kokoro, aggiornamenti,
  scaricamenti, apertura di programmi o cartelle, finestra delle impostazioni, guida, menu di Grillo.
- **Comandi:** un elenco chiuso, scritto nel codice accanto a `command_gate`: lettura (focus, titolo, finestra,
  riga, parola, carattere, spelling, oggetti, ripassa), velocità/volume/voce del momento (non salvati), silenzio,
  e i tasti della barra braille. Ogni altro comando dice una frase breve: «Non disponibile sulle richieste di
  Windows». Una prova fallisce se un comando nuovo non è classificato.
- **Voce** (scelta mia): la voce Piper della persona se è in `{app}\modelli\piper` e la sua impronta è quella del
  catalogo (l'attività di sistema ci mette già le voci scaricate, `apply_pending`); altrimenti la voce del catalogo
  della lingua; se Piper non parte entro il tempo, la voce di Windows (SAPI), che si può anche scegliere. Mai
  Kokoro: troppo lento.
- **Richieste con password** (scelta mia, già in questa fase): se la richiesta chiede nome e password (account
  standard, o criterio che chiede le credenziali), il campo password si tratta come oggi in `reader.py` (nessuna
  eco dei caratteri, niente riga sulla barra), e in più la copia non registra mai tasti né testo, e non ripete
  mai il contenuto del campo nemmeno con i comandi di lettura.
- **Registro:** `%PROGRAMDATA%\Grillo\stato\protetto\reader.log` (cartella protetta, solo SYSTEM e
  amministratori), 300 kB al massimo. Mai il testo letto né i tasti premuti: solo avvio, tempi, errori.
- **Fine:** esce quando il desktop di input non è più quello protetto (controllo ogni 200 ms, oltre a quello che
  fa Windows), e comunque mai più di 15 minuti.

### 4. Le impostazioni sul desktop protetto

La copia non legge mai il profilo dell'utente: è un file che ogni programma dell'utente può scrivere, e qui chi
legge è SYSTEM. Le impostazioni arrivano così (scelta mia):

- Il Grillo dell'utente, all'avvio e quando cambiano lingua, voce, velocità, volume, tastiera o barra braille,
  chiede all'attività di sistema `\Grillo\Aggiorna` (già c'è, gira come SYSTEM, ogni utente può avviarla) di
  copiare **un sottoinsieme chiuso** delle sue impostazioni in `%PROGRAMDATA%\Grillo\stato\protetto\<SID>.json`.
- L'attività legge il file dell'utente come dato, prende solo quelle chiavi, controlla ognuna (lingua da elenco,
  voce dal catalogo, numeri entro i limiti, tabella braille da elenco, modello di barra da elenco) e scrive il suo.
  Niente percorsi, niente nomi di programmi, niente dizionari o etichette.
- **Volume e velocità hanno un minimo** (volume almeno 40%, velocità entro un intervallo comprensibile): un
  programma dell'utente che scrive le impostazioni non può rendere muta la copia sulla UAC.
- La copia sceglie il file dal SID dell'utente della sessione: il suo nome (`WTSQuerySessionInformationW`,
  `WTSUserName` e `WTSDomainName`) cercato con `LookupAccountNameW`. Non `WTSQueryUserToken`: vedi i risultati della
  prova dal vivo più sotto.
  Se manca o non è valido: lingua di Windows, voce del catalogo di quella lingua, valori di base.
- Nessuna richiesta UAC per tutto questo.

### 5. La barra braille

- Quando il desktop di input diventa quello protetto, il Grillo dell'utente **lascia la barra** (chiude il
  dispositivo), e la riprende quando torna il desktop normale. Così la copia la può aprire.
- La copia apre la barra solo per i tipi HID e seriale che il Grillo dell'utente già usa, scelti dal file del
  punto 4; niente BRLTTY/BrlAPI (rete locale).
- Se la barra non si libera in tempo (per esempio il Grillo dell'utente è caduto), la copia parla e basta,
  senza ritentare più di un paio di volte. Se il Grillo dell'utente al ritorno non riesce a riprenderla, ritenta
  come quando la barra viene staccata e riattaccata.

### 6. Il Grillo dell'utente durante la richiesta

- Il guardiano dei tasti (`key_guard`) oggi può pensare che l'hook sia morto quando non arrivano tasti: con il
  desktop protetto in primo piano è normale, non deve riavviare niente né avvisare.
- Al ritorno, dice di nuovo il focus, come dopo un cambio di finestra.

### 7. Velocità di avvio

Obiettivo: la prima parola entro 3 secondi dalla comparsa della richiesta, sul PC di prova (elitedesk).
- Entrata snella: `--secure-desktop` importa solo quello che serve al lettore ridotto; niente `settings` completo
  se non serve, niente moduli dell'assistente.
- Si misura nella fase 0 con un lettore finto e poi con quello vero; i `.pyc` sono già preparati dall'installatore.
- Se 3 secondi non bastano, prima della richiesta la copia dice almeno «Richiesta di Windows» con la voce di
  Windows, poi passa a Piper.

### 8. Documenti

- `docs/reader.md` (e `docs/it/lettore.md`): una sezione «Richieste del Controllo account utente», con cosa si
  legge, cosa non c'è, e che serve l'installazione per tutti gli utenti.
- `docs/installer.md` (e italiano): la chiave `ATs`, i file in `stato\protetto`, la disinstallazione.
- `docs/compat-contracts.md`: la chiave, l'opzione `--secure-desktop`, il formato di `<SID>.json`.
- `docs/faq.md`: la risposta su schermata di blocco e UAC cambia.

**Chi ha già l'installazione per tutti gli utenti** riceve tutto rieseguendo il nuovo installatore (scelta mia):
la chiave `ATs` è in `HKLM` e l'aggiornamento del solo codice non la scrive, perché darebbe all'attività di
sistema un potere in più. Finché la chiave non c'è, il Grillo aggiornato non avvisa Windows e tutto resta come oggi.

## Fasi

0. **Prova usa e getta su elitedesk** (da autorizzare: tocca `HKLM`): un programmino registrato in `ATs` che dice
   «ciao» con la voce di Windows e scrive account, desktop e tempi. Conferma il meccanismo e i valori di registro,
   su Windows 10 22H2 (e 11 se c'è). Poi si pulisce.
   - **Passa** se Windows avvia il programmino sulla richiesta UAC come SYSTEM, senza finestre visibili in più, e
     la prima parola arriva entro 3 secondi; un Python finto (`pythonw -I` che importa quanto il lettore) va
     misurato allo stesso modo.
   - Se `ATs` non accetta `pythonw.exe` con gli argomenti: un lanciatore nativo come `grillo_lettore.exe`.
   - Se Python non ci sta nei tempi: la frase di avvio con la voce di Windows (punto 7) e si misura ancora.
   - Se il meccanismo non funziona del tutto (Windows non avvia niente, o Win+U apre una finestra che non si
     può evitare): ci si ferma e si torna dall'utente prima di scrivere codice.
1. Modalità sicura del lettore (avvio, controlli, divieti, elenco dei comandi), provata sul Mac per la parte che non
   tocca Windows e su elitedesk per il resto.
2. Impostazioni per il desktop protetto (attività di sistema, file per SID, limiti).
3. Barra braille ceduta e ripresa; `key_guard`.
4. Installatore e disinstallazione; documenti.
5. Prove dal vivo su elitedesk: richiesta UAC da Esegui come amministratore, Sì, No, Esc; con e senza barra;
   Grillo dell'utente chiuso; impostazione spenta.

## Verso la fase 2 (schermata di blocco e di accesso)

Quello che serve in più, per non sbagliare ora: la chiave `Accessibility\Configuration` in `HKLM` per l'avvio
sullo schermo di accesso; impostazioni della macchina quando non c'è ancora un utente (lingua di Windows, voce del
catalogo); mai registrare né ripetere i caratteri delle password (il campo è protetto: si dice «asterisco» o
niente). La modalità sicura e il file delle impostazioni di questo design sono pensati per essere riusati.

## Risultati della prova (fase 0, 2026-12-14, elitedesk, Windows 10 22H2)

Programmino in C registrato in \`ATs\\grillospike\` (stessi valori di NVDA, \`StartParams\` provati), avvisi come
\`easeOfAccess.notify\` di NVDA (\`AccessibilityTemp\\grillospike\` = 3 e Win+U all'avvio, = 2 alla fine) da
un'attività nella sessione di adminmatto, poi \`Start-Process cmd -Verb RunAs\`. Dopo la prova tutto è stato tolto.

- **Il meccanismo funziona.** Sulla richiesta UAC Windows avvia il programma registrato **come SYSTEM, nella
  sessione dell'utente (1), sul desktop \`Winlogon\`**, 0,6 secondi dopo la richiesta. \`StartParams\` arriva sulla
  riga di comando così com'è.
- **Windows lo avvia anche nella sessione dell'utente**, come l'utente e sul desktop \`Default\`: all'avviso
  «acceso» (valore 3 + Win+U) e di nuovo quando la richiesta UAC si chiude. NVDA non se ne accorge perché la sua
  seconda copia esce subito. Per Grillo: \`--secure-desktop\` fuori da \`Winlogon\` o non come SYSTEM esce subito e
  in silenzio (già nel punto 3, ora è un requisito verificato).
- **Tempi.** Voce di Windows (SAPI) pronta in 20 ms, prima frase finita dopo circa 1 s. Python dell'ambiente di
  prova avviato come SYSTEM: \`elevation.prepare_comtypes\` in 0,13 s, \`import grillo.reader\` in 0,3 s, SAPI pronta
  in 0,35 s (i \`.pyc\` erano già pronti). L'obiettivo di 3 secondi è largo: la frase di riserva del punto 7 non
  serve con SAPI. **Piper non è stato misurato.**
- **UI Automation funziona come SYSTEM sul desktop protetto.** Focus iniziale sul pulsante «No». L'albero della
  richiesta: finestra «Controllo dell'account utente» (\`Credential Dialog Xaml Host\`), testo «Vuoi consentire a
  questa app di apportare modifiche al dispositivo?», nome del programma («Processore dei comandi di Windows»),
  «Autore verificato: Microsoft Windows», collegamento «Mostra altri dettagli», pulsanti «Sì» e «No», «Chiudi».
  L'\`Invoke\` di UI Automation sul pulsante «No» ha chiuso la richiesta.
- **\`SendInput\` dalla copia SYSTEM sul desktop protetto ha restituito 0** (nessuna finestra in primo piano per
  \`GetForegroundWindow\`): i tasti e i clic generati da Grillo lì non vanno. I comandi che agiscono passano dai
  pattern di UI Automation, o restano fuori dall'elenco del punto 3.
- **Win+U:** in una delle due prove, dopo l'avviso «spento», in primo piano c'era la finestra Impostazioni (che però
  era già aperta da ore). Va guardato con lo schermo nella fase 5: Win+U non deve aprire Impostazioni.
- **Non provato:** hook della tastiera sul desktop protetto, barra braille, Piper, Windows 11.
- **Il token SYSTEM della tecnologia assistiva non ha `SeTcbPrivilege`** (misurato il 2026-12-15 con la richiesta UAC
  vera e Grillo installato per tutti gli utenti: `AdjustTokenPrivileges(SeTcbPrivilege)` dà `ERROR_NOT_ALL_ASSIGNED`,
  1300). Quindi `WTSQueryUserToken` fallisce (1314) e non c'è un token dell'utente con cui chiedere ad `AccessCheck`
  se può cambiare il codice. Il controllo del codice (`grillo_protetto.exe`, 132, e `secure_desktop.code_trusted` con
  `elevation.admin_only`, 143) legge invece proprietario e DACL di un elenco chiuso di percorsi (`python312.dll`,
  `python\Lib`, `Lib\site-packages`, `python\DLLs`, `grillo`, `grillo\__main__.py`; `python3.dll`,
  `vcruntime140*.dll` e `nativo` se ci sono) e di ogni cartella sopra di loro fino a `Program Files`, e accetta solo
  ciò che è certamente degli amministratori (SYSTEM, Administrators, TrustedInstaller); sulle cartelle contano anche le
  voci solo da ereditare, tranne «CREATOR OWNER». Rischio accettato: i singoli file dentro quelle cartelle non si
  controllano uno per uno (cambiarli chiede un amministratore). Il SID dell'utente della sessione viene dal suo nome
  (`WTSQuerySessionInformationW` + `LookupAccountNameW`), che non chiede privilegi.

**Conseguenza sul disegno (scelta mia):** si registra un piccolo lanciatore nativo, \`python\\grillo_protetto.exe\`
(come \`grillo_lettore.exe\`, senza \`uiAccess\`), e non \`pythonw.exe\`: \`ATExe\` è un nome di file con cui Windows
riconosce il programma, e \`pythonw.exe\` è il nome di ogni Python. Il lanciatore controlla SYSTEM e \`Winlogon\`
prima di avviare Python (così le avviate nella sessione dell'utente non costano niente) e avvia
\`pythonw.exe -I -m grillo --secure-desktop\` dalla sua cartella.

## Lasciato a chi costruisce

- Il nome della chiave `ATs` e il programma registrato, dopo la prova.
- Come l'attività di sistema riceve la richiesta di copiare le impostazioni (oggi fa gli aggiornamenti).
- Il modo esatto di riconoscere il desktop protetto (`OpenInputDesktop` + nome, o evento di cambio desktop).
