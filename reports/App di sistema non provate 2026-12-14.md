# I programmi di sistema di Windows non ancora provati con Grillo — 14 dicembre 2026

Domanda: quali programmi di sistema di Windows non sono mai stati provati con Grillo, come era Gestione disco
fino a oggi.

## Come è fatto l'elenco

- **Cosa è stato provato.** Le 53 app di `tools/bench_system_apps.py` (rapporto «App di sistema 2026-12-14»).
  Poi Blocco note, Esplora file, Calcolatrice, Edge e Chrome di `tools/bench_reader_app.py`, i grafici di
  Gestione attività e Gestione disco (prova di oggi, PR #56). Infine i programmi non di sistema provati a parte:
  TeraCopy, Audacity e REAPER.
- **Cosa c'è su elitedesk** (Windows 10 Pro 22H2, build 19045, in italiano), letto dalla macchina e non a
  memoria. Ci sono le console `*.msc` e gli applet `*.cpl` di `System32`, i collegamenti del menu Start
  (per tutti e per adminmatto) e le voci del Pannello di controllo. Ci sono anche i pacchetti Appx di Microsoft.
- **Windows 11.** Non c'è una macchina di prova con Windows 11: Reborn non si usa più ed elitedesk ha Windows 10.
  Le app che esistono solo in Windows 11 vengono dalle pagine di Microsoft sulle funzioni tolte
  ([removed features](https://learn.microsoft.com/windows/whats-new/removed-features)) e dalla stampa tecnica.
  Sono segnate a parte.

Non sono contati i programmi di terzi installati su elitedesk (HP, Logitech, Visual Studio, Windows Kits, NVDA),
le estensioni dei codec e i pacchetti di sistema senza finestra (per esempio `AsyncTextService`, `Win32WebViewHost`
e `ContentDeliveryManager`).

## Una cosa da sapere prima: «provato» vuol dire poco

Il banco delle app di sistema fa un giro generico in ogni app: titolo, focus, sei Tab, tre frecce, Grillo+B e
la lettura dell'assistente. Basta per vedere se Grillo è muto o dice «sconosciuto». Non basta per vedere se si
può davvero lavorare. Gestione disco lo dimostra: il giro generico avrebbe dato «riuscito», perché ogni freccia
diceva il nome del volume. Solo la prova di oggi ha mostrato che mancavano tutte le altre colonne e che la mappa
dei dischi è muta.

Quindi anche le app «provate» possono nascondere problemi simili, soprattutto quelle con elenchi, griglie o parti
disegnate. Per esempio la scheda Dettagli di Gestione attività, Visualizzatore eventi (il riquadro dei dettagli),
Gestione dispositivi (le proprietà dei driver) e Programmi e funzionalità (ora legge le colonne).

## Priorità alta: momenti in cui una persona cieca resta bloccata

| Cosa | Perché conta | Come si apre |
|---|---|---|
| **Richiesta di Controllo account utente (UAC)** | Compare sul desktop protetto: lì un programma normale non arriva, e con uiAccess nemmeno. NVDA ne avvia una copia apposta. Senza, chi installa un programma non sa cosa conferma | qualsiasi programma «come amministratore» |
| **Schermata di blocco e di accesso** (LockApp, LogonUI) | Grillo parte dopo l'accesso: per scrivere la password oggi serve l'Assistente vocale | Win+L |
| **Sicurezza di Windows** (SecHealthUI) | Avvisi di virus, firewall, protezione dalle minacce: app WinUI mai provata | `windowsdefender:` |
| **Windows Update** e le altre pagine di Impostazioni | Delle Impostazioni sono state provate solo la home, «Informazioni» e «Audio». Mancano Windows Update, Bluetooth e dispositivi, Rete, App predefinite, Account, Accessibilità, Privacy, Schermo e Archiviazione | `ms-settings:windowsupdate`, `ms-settings:bluetooth`… |
| **Assistenza rapida** (quickassist) | È lo strumento con cui un familiare aiuta da lontano: va letto il codice di 6 cifre | `quickassist.exe` |
| **Assistente vocale e Lente di ingrandimento** | La Lente serve a chi vede poco e va usata insieme a Grillo. L'Assistente vocale non deve parlare sopra Grillo, né rubargli i tasti | `magnify.exe`, `narrator.exe` |
| **Finestre di dialogo comuni** | Stampa (la nuova, `Windows.PrintDialog`), credenziali di rete (`CredDialogHost`), «Apri con», «Sostituisci o ignora file», le domande di Esplora file. È stata provata solo la finestra «Apri» del Blocco note | da Blocco note, da Esplora file |
| **Riquadri dell'area di notifica** | Volume, rete Wi-Fi, batteria, «Rimozione sicura dell'hardware». È stato provato solo Win+B, non i riquadri che si aprono | Win+B poi Invio |
| **Scorciatoie della shell** | Cronologia degli appunti (Win+V), emoji (Win+.), dettatura (Win+H), Proietta (Win+P), Connetti (Win+K), desktop virtuali (Win+Ctrl+D, Win+Tab), avvisi a comparsa | tasti |
| **Pulizia disco, Deframmenta e ottimizza** | Manutenzione di tutti i giorni; elenchi con caselle e colonne, come Gestione disco | `cleanmgr.exe`, `dfrgui.exe` |

## Priorità media: strumenti di sistema usati spesso

**Pannello di controllo** (provati: home, Programmi e funzionalità, Audio, Mouse, Data e ora, Connessioni di
rete, Opzioni risparmio energia, Area geografica). Non provati:

- Account utente e Gestione credenziali
- Dispositivi e stampanti, Bluetooth (`bthprops.cpl`), Aggiungi hardware (`hdwwiz.cpl`)
- Centro connessioni di rete e condivisione, Windows Defender Firewall (`Firewall.cpl`), Opzioni Internet (`inetcpl.cpl`)
- Tastiera, Centro accessibilità, Riconoscimento vocale
- Opzioni Esplora file, Opzioni di indicizzazione, Programmi predefiniti, AutoPlay
- Caratteri, Gestione colori
- Sistema, Sicurezza e manutenzione (`wscui.cpl`), Risoluzione dei problemi, Ripristino
- Cronologia file, Backup e ripristino (Windows 7), Spazi di archiviazione
- Strumenti di amministrazione (la cartella)

**Altri strumenti di sistema:**

- Configurazione di sistema (`msconfig`)
- Ripristino configurazione di sistema (`rstrui`)
- Monitoraggio affidabilità (`perfmon /rel`)
- Windows PowerShell ISE
- Windows Media Player (classico)
- Fax e scanner di Windows (`WFS.exe`)
- Riconoscimento vocale (`sapisvr.exe`)

**App moderne non provate:**

- Fotocamera e Sticky Notes
- Ottieni assistenza (GetHelp) e Hub di Feedback
- Il tuo telefono (Collegamento al telefono)
- Xbox Game Bar (Win+G)
- OneNote, Outlook nuovo, Persone, Meteo, Microsoft 365 (Office Hub), Solitaire
- Programma di installazione app (la finestra che si apre con un file `.msix`)
- WSL e le sue impostazioni

## Priorità bassa: console per tecnici

Console MMC mai aperte:

- Certificati (`certmgr.msc`, `certlm.msc`), Servizi componenti (`comexp.msc`)
- Cartelle condivise (`fsmgmt.msc`), Utenti e gruppi locali (`lusrmgr.msc`)
- Editor Criteri di gruppo locali (`gpedit.msc`), Criteri di sicurezza locali (`secpol.msc`), Gruppo risultante (`rsop.msc`)
- Performance Monitor (`perfmon.msc`), Gestione stampa (`printmanagement.msc`)
- Firewall con sicurezza avanzata (`WF.msc`), TPM (`tpm.msc`), Controllo WMI (`WmiMgmt.msc`), Gestione autorizzazioni (`azman.msc`)

Le console MMC hanno tutte la stessa struttura: albero a sinistra, elenco al centro, azioni a destra. Gestione
computer, Servizi, Visualizzatore eventi, Utilità di pianificazione, Gestione dispositivi e Gestione disco vanno
bene, quindi qui ci si aspettano pochi problemi nuovi. Fa eccezione `gpedit.msc`: le finestre dei criteri
hanno un testo di spiegazione lungo e caselle di opzione.

Altri strumenti per tecnici: Iniziatore iSCSI, Origini dati ODBC, Pannello per input matematico e Visualizzatore
3D. Ci sono anche gli applet `joy.cpl`, `TabletPC.cpl`, `telephon.cpl`, Connessione RemoteApp e desktop,
Centro sincronizzazione e Cartelle di lavoro.

**Da aprire soltanto, mai da usare in un banco automatico:** Strumento di diagnostica memoria (`MdSched`, che
riavvia il PC), Unità di ripristino (`RecoveryDrive`, che cancella la chiavetta), Ripristino configurazione di
sistema e Pulizia disco oltre la prima finestra.

## Solo Windows 11: serve una macchina con Windows 11

Elitedesk non le ha. Sono quelle che un utente nuovo trova di sicuro:

- **Terminale di Windows**: in Windows 11 è la console predefinita, quindi anche `cmd` e PowerShell si aprono
  lì e non nella console classica provata finora (`app_modules/console.py`). È la più importante di tutte.
- **Blocco note nuovo** (con le schede e il salvataggio automatico delle schede) e **Paint nuovo**.
- **Strumento di cattura nuovo**, che sostituisce anche Registrazione azioni utente, tolta in 24H2.
- **Esplora file con le schede** e la nuova barra dei comandi.
- **Menu Start**, **Impostazioni rapide** (Win+A) e **Widget** (Win+W), tutti diversi da Windows 10.
- **Impostazioni** ridisegnate, **Collegamento al telefono**, **Clipchamp**, **Lettore multimediale** nuovo, **Outlook** nuovo,
  **Copilot**.

Già tolte in Windows 11 24H2, quindi da non provare più lì: WordPad, Registrazione azioni utente, Cortana,
Portale realtà mista e Suggerimenti (sostituito da «Introduzione»).

## Proposta

1. Aggiungere al banco le app di priorità alta che si possono automatizzare: Sicurezza di Windows, le pagine
   di Impostazioni, Assistenza rapida (solo l'apertura), Pulizia disco, Deframmenta, i riquadri dell'area di
   notifica e le scorciatoie Win+V, Win+. e Win+Tab.
2. Per ogni app, oltre al giro generico, almeno un compito vero, come oggi in Gestione disco. Per esempio:
   «quanto spazio libero c'è», «c'è un aggiornamento», «il firewall è acceso».
3. UAC e schermata di accesso: Grillo oggi non li legge affatto. Prima del banco serve un progetto: una copia di
   Grillo sul desktop protetto, come fa NVDA.
4. Una macchina con Windows 11 per il Terminale e le app nuove.


## Risultati della prova (14 dicembre, sera)

Ho aggiunto al banco `tools/bench_system_apps.py` 22 voci di priorità alta: Sicurezza di Windows, 9 pagine di
Impostazioni, Assistenza rapida, la finestra Stampa, Pulizia disco, Ottimizza unità, Win+V, Win+., Win+Tab, Win+P,
Win+K, i riquadri del volume e della rete e la Lente di ingrandimento. Le ho provate su elitedesk come utente
normale, senza uiAccess. Le altre sessioni usavano la stessa sessione grafica: le finestre del «Banco WinForms»,
di TeraCopy e del prompt dei comandi hanno preso il primo piano in alcuni passi, e quei passi non contano.

**Vanno bene** (ogni Tab e ogni freccia dice nome, ruolo, stato e posizione):

- **Impostazioni**:
  - Windows Update: «Verifica disponibilità aggiornamenti, pulsante» e l'avviso di fine supporto.
  - Bluetooth: «Bluetooth, interruttore, attivato» e i dispositivi con il loro tipo.
  - Rete, Account, Privacy, Archiviazione e la pagina dell'Assistente vocale.
  - Schermo: le caselle combinate con il valore, per esempio «Risoluzione dello schermo, casella combinata,
    compresso, 1920 x 1080».
  - App e funzionalità: «Audacity 3.7.9 91,0 MB 12/12/2026, 1 di 58».
- **Finestra Stampa** (dal Blocco note): stampanti, «Stampa su file, casella di controllo», «Numero di copie:,
  campo di testo, 1». Grillo+B legge tutto.
- **Pulizia disco**: «Pulizia disco per (C:)», l'elenco «File da eliminare» e, con Grillo+B, ogni voce con
  «spuntato» e la dimensione.
- **Ottimizza unità**: la riga dell'unità con tutte le colonne, «(C:), Unità SSD (Solid State Drive), 11/12/2026
  19:27, OK (3 giorni dall'ultima riottimizzazione)». Funziona grazie alla PR #56.
- **Win+P** («Proietta. Solo schermo PC, 1 di 4»), **Win+K** (i dispositivi trovati), **Win+Tab** (le finestre,
  «Nuovo desktop, pulsante») e il **riquadro della rete** («Rete 2 Connessa, pulsante», «Modalità aereo, pulsante,
  non premuto»).

**Problemi trovati:**

1. **Sicurezza di Windows, Grillo+T.** Nel primo giro Grillo+T e Grillo+Tab sono rimasti muti. Nel secondo
   Grillo+T ha detto «Chiudi menu di navigazione, pulsante» invece del titolo. Probabilmente l'app sposta il focus
   mentre finisce di aprirsi, ma va controllato a mano. Inoltre l'app dà alle voci nomi incollati: «Protezione da
   virus e minacceAzione consigliata.». Il difetto è dell'app, ma la sintesi legge «minacceAzione» come una
   parola sola.
2. **Date con segni invisibili** in App e funzionalità (e nelle colonne di Programmi e funzionalità). **Corretto:**
   `focus.plain` toglie i segni di direzione del testo da tutti i nomi. Provato con le prove automatiche; la
   verifica dal vivo è stata disturbata da un'altra sessione.
3. **Riquadro del volume**: il cursore non ha nome, e si sente solo «cursore, 6». Windows non gli dà un nome;
   Grillo potrebbe dire «Volume».
4. **Win+Tab**: un pulsante senza nome tra le finestre e «Nuovo desktop».
5. **Assistenza rapida e Lente di ingrandimento** sono app con uiAccess: senza Grillo installato per tutti gli
   utenti non si leggono. Grillo all'apertura avvisa «finestra da amministratore», ma per queste app la parola è
   imprecisa. Vanno riprovate con Grillo installato.
6. **Win+V e Win+.** con i tasti simulati non aprono il pannello, nemmeno dal Blocco note. Vanno provati con una
   tastiera vera.

**Problemi del banco, corretti:** Ottimizza unità non si chiude né con WM_CLOSE né con Esc. Ora il banco termina
il processo di una finestra che ha aperto lui, se resta aperta. Win+V e Win+. ora partono dal Blocco note. Pulizia
disco aspetta la finestra vera, dopo quella di scansione. La finestra Stampa non lascia più aperto il Blocco note.
Assistenza rapida e la Lente si avviano con ShellExecute, perché con CreateProcess danno l'errore 740.

Prove automatiche su elitedesk: 2077 riuscite, 16 saltate.

## Analisi e correzioni (14 dicembre, notte)

Due sonde dal vivo su elitedesk, con la macchina libera, e poi un nuovo giro delle quattro app.

1. **Sicurezza di Windows, Grillo+T**: funziona. Premuto cinque volte, da 1 a 9 secondi dopo l'apertura, dice
   sempre «Sicurezza di Windows». Il silenzio del primo giro veniva dalle finestre dell'altra sessione.
   **Nomi incollati, corretto**: il nome della voce comincia con il titolo, che è anche un elemento dentro la
   voce. Grillo mette una virgola dopo il titolo, se è seguito subito da una maiuscola: «Protezione da virus e
   minacce, Azione consigliata., 1 di 7» (`focus.split_heading`). La lettura per l'assistente (read_screen)
   usa ancora il nome dell'app.
2. **Riquadro del volume**: era il banco. `sndvol -f` apre il vecchio riquadro di Windows 7. Quello vero si apre
   dall'icona dell'altoparlante e dice «Controllo volume. Volume, cursore, 6». Il banco ora preme l'icona.
3. **Win+Tab, corretto**: il pulsante senza nome è la ricerca della Sequenza temporale (`SeparateQueryButton`),
   dentro un gruppo «Cerca» grande come lui. Un elemento senza nome che riempie un gruppo con nome ne prende il
   nome: «Cerca, pulsante» (`focus.container_name`).
4. **Assistenza rapida e Lente, corretto**: l'avviso distingue le app con uiAccess. Ora dice «Assistenza rapida:
   app protetta da Windows. Grillo la legge solo se è installato per tutti gli utenti e usato da un account
   amministratore; Alt+Tab per uscire.» (`key_guard.protection`). Resta da provare la lettura con Grillo
   installato.
5. **Win+V e Win+.**: con i tasti simulati non si aprono nemmeno senza Grillo. Windows ignora queste scorciatoie
   quando arrivano da un programma. Vanno provate con una tastiera vera. Su elitedesk la cronologia degli appunti
   è disattivata.

La chiusura forzata del banco ora è verificata: Assistenza rapida non si chiudeva e il banco ne ha terminato il
processo. Prove automatiche su elitedesk: 2083 riuscite, 16 saltate.
