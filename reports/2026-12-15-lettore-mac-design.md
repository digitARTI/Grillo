# Il lettore di Grillo su Mac: disegno

Data: 15 dicembre 2026. Stato: fasi 0-3 in main; restano le fasi 4 e 5.

## Perché

Sul Mac l'unico lettore di schermo vero è VoiceOver: chiuso, e secondo chi lo usa ogni giorno trascurato da anni
(rapporto «Problemi di VoiceOver su Mac»: Safari che «non risponde», fuoco perso, contenuto web saltato, nessuno
script né componente aggiuntivo, braille fragile; pagella AppleVis 2025: 3,1; quota WebAIM in calo, 6,5%).
Grillo vuole portare sul Mac il suo lettore per tre motivi, nell'ordine dato dal proprietario del progetto:

1. **Codice aperto**: chiunque può scaricarlo e costruirsi le proprie funzioni.
2. **La stessa esperienza su più dispositivi**: chi usa Grillo su Windows ritrova sul Mac gli stessi comandi, la
   stessa voce, lo stesso rotore e le stesse frasi. Un terzo degli utenti VoiceOver usa anche un lettore su Windows.
3. **Fare meglio dove VoiceOver è debole**: web, fuoco che non si perde, voce, personalizzazione per app.

## Obiettivi

- Grillo **al posto di VoiceOver** nell'uso di tutti i giorni (decisione del proprietario, 15/12/2026).
- **Lo stesso lettore** su Windows e Mac: un solo `reader.py`, con sotto un motore per ogni sistema (approccio 1,
  scelto dal proprietario).
- Su Windows **non cambia nulla**: ogni passo passa le prove Windows su elitedesk.
- Dove VoiceOver ha i difetti più segnalati, Grillo non deve averli: il lettore non si blocca mai per un'app che non
  risponde, e ritrova da solo il fuoco perso.

## Non obiettivi (per ora)

- Il pacchetto `.app` firmato e notarizzato e gli aggiornamenti: dopo, quando il lettore sarà pronto.
- La schermata di login, il blocco schermo e le finestre di sicurezza di macOS: le legge VoiceOver.
- Il braille sul Mac: fase successiva (vedi «Fasi»), dopo aver verificato se il display si può usare senza VoiceOver.
- Le funzioni Windows che sul Mac non hanno senso: Java Access Bridge, client NVDA/JAWS (`receivers.py`), uiAccess,
  console di Windows, moduli per app solo Windows (Task Manager, ecc.).

## Anti-obiettivi (sarebbe un fallimento anche se funziona)

- **Lasciare l'utente senza voce**: se Grillo si chiude o si blocca, nessuno legge più il Mac. Un guardiano
  deve riaccendere VoiceOver.
- **Due lettori che parlano insieme** o si contendono i tasti.
- **Rompere il lettore Windows** per far posto al Mac.
- **Scrivere nelle finestre sbagliate** durante le prove dal vivo (lezione del 15/12: un pilota con la tastiera
  simulata ha scritto in finestre a caso). Ogni pilota scrive solo dopo aver verificato chi ha il fuoco.

## Vincoli

- Python 3.12 + PyObjC (ApplicationServices, Quartz, Cocoa), come l'assistente su Mac (`grillo/mac/`).
- Permessi di macOS dati a mano dall'utente: **Accessibilità** (leggere le app, mandare tasti) e
  **Monitoraggio input** (sentire i tasti). Grillo li controlla all'avvio, lo dice a voce e apre la pagina giusta.
- Nei campi password macOS attiva l'«input sicuro»: nessun programma sente i tasti. Grillo lo dice («campo
  protetto») invece di restare muto senza motivo.
- I Mac non hanno Ins. Bloc Maiusc non si può «mangiare» come su Windows: il suo stato cambia nell'hardware.
- Le API di accessibilità di Apple rispondono lente o non rispondono quando un'app è bloccata: ogni domanda a
  un'app ha un tempo massimo (come `events._Asker` su Windows).
- CI solo in locale: prove sul Mac e prove Windows su elitedesk.
- Il Mac di sviluppo non usa VoiceOver: le prove dal vivo che spengono VoiceOver, intercettano i tasti e rimappano
  Bloc Maiusc si possono fare in qualsiasi momento (proprietario, 15/12/2026), sempre con il ripristino automatico.

## Approcci considerati

1. **Lo stesso lettore con un motore Mac sotto** (scelto). `reader.py` resta uno; le chiamate dirette a
   Windows passano da uno strato di piattaforma; sul Mac un motore nuovo produce le stesse «schede» degli
   elementi (`{"nome", "tipo", stati...}`) con i tipi di UI Automation come lingua comune. Stessi comandi,
   frasi e rotore senza riscriverli; ogni correzione vale per tutti e due.
2. **Un lettore Mac separato** che riusa voce, rotore e braille: si parte prima, ma i due lettori si allontanano
   a ogni modifica, contro l'obiettivo 2. Scartato.
3. **Riscrivere il lettore su un modello neutro** (ruoli propri al posto dei numeri UIA): il più pulito, ma un
   rifacimento enorme con rischio sul lettore Windows. Scartato per ora.

## Come è fatto oggi (Windows)

- `reader.py` (≈2.900 righe): la logica. Lavora su schede di elementi (`dict`) con `tipo` = numeri di
  UI Automation (50000 pulsante, 50004 campo...), e su codici tasto di Windows (VK) per i comandi.
  Chiamate dirette a Windows: ≈40, quasi tutte `GetForegroundWindow`, più titolo/classe/processo della finestra,
  ultimo input, `keybd_event`, `SetCursorPos`, il mutex d'istanza e il flag «screen reader presente».
- `events.py`: segnali (WinEvent) e annunci (UIA), `focus_now()`, testo al cursore, riga e posizione,
  selezione, testo del documento, barra di stato, ricerca e discendenti di una finestra, attivazione.
- `keys.py` + `key_guard.py`: hook di tastiera; `Keys(on_key(vk, carattere), on_command(ctrl, shift, vk, alt))`,
  tasto Grillo, cattura, tasti rapidi del web, rilascio, Bloc Maiusc.
- `web.py`: la modalità di navigazione delle pagine su UIA.
- `speech.py`: Piper (predefinito, portabile) e come riserva le voci di Windows (SAPI/OneCore).
- Già portabili: `focus.py`, `rotor.py`, `commands.py`, `gestures.py`, `consequences.py`, `spelling.py`,
  `dictionary.py`, `braille.py`, `braille_presentation.py`.

## Il disegno

### 1. Lo strato di piattaforma

- Un modulo `grillo/platform.py` sceglie i moduli del sistema: `events`, `keys`, `window` (finestra in primo
  piano, titolo, processo, ultimo input, mouse). Su Windows sono quelli di oggi, invariati; sul Mac quelli di
  `grillo/mac/`.
- In `reader.py` le chiamate dirette a `user32`/`kernel32` passano da `window` (le stesse funzioni dell'assistente
  in `grillo/desktop.py`, da allargare). Il comportamento su Windows resta identico, le prove Windows lo dimostrano.
- La «finestra» sul Mac è il numero che `grillo/mac/ax.py` già dà alle finestre AX.

### 2. Il motore Mac degli elementi e degli eventi (`grillo/mac/events.py`)

- **Segnali**: un `AXObserver` per ogni app in primo piano (fuoco cambiato, valore cambiato, selezione, finestra
  aperta/chiusa, menu aperti, `AXAnnouncementRequested`, `AXLayoutChanged`), su un thread con il suo run loop.
  Al cambio di app si osserva la nuova (NSWorkspace, con il run loop: lezione dell'assistente).
- **Schede**: gli elementi AX diventano le stesse schede di Windows. I ruoli AX si traducono nei tipi UIA
  (estendendo `ax.ROLES`/`SUBROLES`); gli stati da `AXValue`, `AXSelected`, `AXExpanded`, `AXEnabled`, ecc.
- **Testo**: riga, parola, carattere, selezione e testo del documento dagli attributi di testo AX
  (`AXSelectedTextRange`, `AXLineForIndex`, `AXStringForRange`...), con la stessa interfaccia di `events.py`.
- **Tempo massimo**: ogni domanda a un'app passa da un esecutore con tempo massimo per app
  (`AXUIElementSetMessagingTimeout` + thread), così un'app ferma non ferma il lettore. Se un'app non risponde,
  Grillo lo dice una volta e resta usabile per il resto del Mac.
- **Fuoco perso**: se il fuoco non è leggibile o resta sul Desktop dopo un cambio di finestra, il motore richiede
  il fuoco all'app in primo piano e alla sua finestra principale (come `focus.py` fa già con gli eventi).
- **App Electron/Chromium**: `AXManualAccessibility` (già in `ax.awaken`).

### 3. I tasti (`grillo/mac/keys.py`)

- Un **event tap** di Quartz con la stessa interfaccia di `Keys`. I codici tasto del Mac si traducono nei VK di
  Windows, così la tabella dei comandi resta quella. Cmd è un modificatore in più che passa all'app; Opzione
  vale come Alt.
- **Tasto Grillo: Bloc Maiusc** (deciso dal proprietario, 15/12/2026; se la verifica (b) fallisce si torna da lui
  per la riserva). Finché Grillo è acceso, Bloc Maiusc viene rimappato con `hidutil`
  su un tasto che nessuno usa (F18), e rimesso com'era alla chiusura e dal guardiano. Due pressioni veloci
  cambiano davvero il blocco maiuscole (IOKit), come su Windows. Si può scegliere un altro tasto nelle impostazioni.
- Se macOS stacca l'event tap (succede se risponde lento), un guardiano lo rimette, come `key_guard` su Windows.
- Input sicuro: `IsSecureEventInputEnabled()` acceso → «campo protetto».

### 4. VoiceOver

- All'avvio, se VoiceOver è acceso, Grillo lo dice e propone di spegnerlo (Cmd+F5 o AppleScript).
- **Passaggio a VoiceOver**: un comando Grillo accende VoiceOver e mette Grillo in silenzio (per le finestre di
  sicurezza); lo stesso comando lo rispegne.
- **Guardiano**: un piccolo processo separato controlla che il lettore sia vivo; se muore o non risponde, rimette
  Bloc Maiusc com'era e accende VoiceOver. Così il Mac non resta mai muto.
- Login e blocco schermo: VoiceOver, con la sua impostazione per la finestra di accesso (la guida lo spiega).

### 5. La voce

- Piper resta la voce predefinita (già portabile). La riserva sul Mac sono le voci di Apple (Alice, Federica,
  Luca...) tramite `AVSpeechSynthesizer` che scrive in memoria, nello stesso flusso audio a bassa latenza di
  `speech.py`. Le parti SAPI/OneCore restano solo su Windows.

### 6. Web (fase 2)

- La modalità di navigazione di `web.py` sul Mac: le pagine si leggono dall'`AXWebArea` (Safari, Chrome, Edge,
  Firefox) con le stesse lettere rapide di Windows (H titoli, K link, F campi...). Prima di tutto una verifica:
  se con VoiceOver spento Safari dice chi ha il fuoco (TurnOver segnala l'errore -25238 con VoiceOver acceso).

## Fasi

0. **Due verifiche, da buttare dopo** (spike): (a) tempo dal tasto alla voce con `AXObserver` in Python, per un
   fuoco in Finder, TextEdit e Safari; (b) Bloc Maiusc rimappato come tasto Grillo con l'event tap; (c) Safari
   con VoiceOver spento: fuoco e pagina leggibili. Se una verifica fallisce, il disegno si rivede prima di costruire.
1. **Strato di piattaforma** su Windows, senza cambiare comportamento (prove elitedesk).
2. **Il primo lettore Mac usabile**: permessi, VoiceOver e guardiano, fuoco (nome, ruolo, stati), eco dei
   caratteri e delle parole, testo nei campi (frecce, selezione, Backspace), menu e finestre di dialogo,
   annunci delle app, comandi Grillo di base (titolo, ora, ripeti, silenzio, elenco comandi, esci), voce.
3. **Web**: modalità di navigazione, lettere rapide, moduli, live region.
4. **Il resto del lettore**: navigazione a oggetti, rotore, revisione dello schermo con OCR, l'assistente nello
   stesso Grillo (core e supervisore sul Mac), impostazioni.
5. **Braille** (dopo una verifica: il display senza VoiceOver, via BRLTTY o HID).
6. **Pacchetto e release** (fuori da questo disegno).

## Prove

- Unità sul Mac con alberi AX finti (come `tests/test_mac_assistant.py`); le prove del lettore che oggi usano
  schede finte girano uguali sul Mac.
- Prove Windows su elitedesk a ogni passo che tocca `reader.py` o i moduli comuni.
- Prove dal vivo sul Mac lanciate da Terminale, con un pilota che scrive solo dopo aver verificato il fuoco.

## Scelte fatte da chi ha scritto il disegno (da controllare)

- **Avvio prima del pacchetto**: un LaunchAgent dell'utente avvia Grillo dal sorgente all'accesso, con `KeepAlive`
  (launchd fa da guardiano del processo); il guardiano di Grillo resta per riaccendere VoiceOver e rimettere
  Bloc Maiusc. I permessi vanno all'interprete Python del venv: la guida dice di non spostarlo.
- **Prima la rete di sicurezza**: il ripristino (Bloc Maiusc com'era, VoiceOver acceso) si costruisce prima delle
  verifiche della fase 0, con un tempo limite: se il lettore di prova non si fa sentire entro pochi secondi, si
  ripristina tutto da solo.
- **Tasti**: le lettere dei comandi restano le stesse; i comandi con simboli seguono il carattere scritto dal tasto
  (la guida dei comandi dice la stessa cosa sui due sistemi). Ctrl nei comandi Grillo resta Ctrl. La lettura dopo
  gli spostamenti del cursore segue le regole del Mac (Opzione+freccia parola, Cmd+freccia inizio/fine riga e
  documento), perché è l'app a decidere dove va il cursore.
- **Prove Windows**: conta lo stesso comportamento. Le prove che oggi sostituiscono `reader.user32` possono passare
  allo strato `window`, ma ognuna deve continuare a controllare la stessa cosa; le altre restano intatte.
- **Importazioni**: in `reader.py` i moduli solo Windows (`java`, `receivers`, `touchpad`, `review`, `web` su UIA,
  `braille_hid`...) si caricano solo su Windows; sul Mac le loro funzioni mancano finché una fase non le porta.

## Lasciato a chi costruisce

- I nomi esatti dei moduli e delle funzioni dello strato di piattaforma.
- La traduzione completa ruoli AX → tipi UIA e quali stati mostrare.
- I tempi massimi per le domande alle app (da misurare nella fase 0).

## Esito della fase 0

### (a) Dal tasto alla scheda con `AXObserver` (15/12/2026) — riuscita

Script usa e getta in Python (PyObjC) lanciato da Terminale, con il guardiano acceso: un `AXObserver` per app sul
run loop del thread principale, un event tap in sola lettura per l'ora del tasto, un pilota su un altro thread che
manda tasti solo se l'app attesa ha `AXFrontmost` e la finestra con il fuoco è quella aperta dallo script. Tempo
misurato dal tasto visto dall'event tap alla notifica, e dalla notifica alla scheda pronta (ruolo e nome, letti
dall'elemento). La sintesi vocale non è compresa.

| App (tasti, notifica usata) | Misure | Tasto → notifica | Notifica → scheda | **Tasto → scheda** |
|---|---|---|---|---|
| Finder, lista (Giù/Su/Tab, `AXSelectedRowsChanged`) | 26 | med. 21,2 ms, max 35,8 | med. 2,7, max 3,2 | **med. 23,9 ms, max 38,5** |
| TextEdit, documento di 40 righe (Giù/Su, `AXSelectedTextChanged`, riga letta con `AXLineForIndex`/`AXStringForRange`) | 22 | med. 7,1, max 14,0 | med. 3,2, max 13,5 | **med. 11,1 ms, max 19,5** |
| Safari, it.wikipedia.org/wiki/Mac (Opzione+Tab, `AXFocusedUIElementChanged`) | 24 | med. 9,2, max 20,9 | med. 3,7, max 8,0 | **med. 12,3 ms, max 27,8** |

Nessun tasto senza notifica (0 su 72). Tutte e tre le mediane sono sotto i 50 ms richiesti (il budget della voce su
Windows è 100 ms): il disegno con `AXObserver` in Python regge.

Cose notate:

- **Il fuoco non basta.** In Finder Giù, Su e Tab cambiano la selezione, non il fuoco (Tab passa al file
  successivo in ordine alfabetico): l'unica notifica utile è `AXSelectedRowsChanged` sulla lista (o
  `AXSelectedChildrenChanged` nella vista a icone); in TextEdit le frecce muovono il cursore
  (`AXSelectedTextChanged`). Il motore deve leggere anche queste, come previsto al punto 2.
- **Notifiche spurie.** In Finder arriva prima un `AXSelectedTextChanged` da un'`AXTextArea` nascosta (nome
  vuoto), poi `AXSelectedRowsChanged`, più `AXValueChanged` della barra di stato («1 di 7 selezionati…»). In
  Safari il passaggio al campo di ricerca porta una raffica di `AXSelectedTextChanged` sull'`AXWebArea`. Serve un
  filtro per ruolo e tipo di notifica, altrimenti Grillo parla di cose vuote o ripete.
- Finder è il più lento a mandare la notifica (circa 20 ms contro 7–9), ma la scheda è pronta in 3 ms.
- Safari con VoiceOver spento e Opzione+Tab dà fuoco, ruolo e nome giusti dei link, pulsanti e campi della pagina
  (un primo segnale per la verifica (c)). Senza «Premi Tab per evidenziare ogni elemento», Tab da solo non passa
  sui link.
- Il primo tasto di una serie è più lento (dall'invio all'event tap fino a 45 ms, una volta sola); poi l'event
  tap vede il tasto in circa 1 ms.

### (b) Bloc Maiusc come tasto Grillo (15/12/2026) — riuscita (resta la prova con il tasto vero)

Script usa e getta lanciato da Terminale, con il guardiano acceso e `remap_caps_lock(True)` (tolto in un
`finally`). Un event tap attivo sulla sessione mangia solo F18 (codice 79) e i tasti premuti mentre F18 è giù (e
il loro rilascio); un secondo tap in sola lettura, dopo il primo, registra cosa passa. Le pressioni sono eventi
sintetici, mandati solo con TextEdit davanti (`AXFrontmost`) e la finestra con il fuoco aperta dallo script (un
file «abc»). Il blocco maiuscole si legge e si cambia con `IOHIDGetModifierLockState`/`IOHIDSetModifierLockState`
(IOKit via ctypes, servizio `IOHIDSystem`).

Risultato: 9 controlli su 9.

- Freccia destra da sola: passa (il cursore va da 0 a 1). Il tap non tocca altro.
- Una pressione di F18: mangiata, il blocco non cambia, il documento non cambia.
- Grillo+T: riconosciuta, nessuna «t» nel documento (resta «abc»), niente passa oltre il tap. Grillo+Destra:
  mangiata, il cursore resta fermo.
- Due pressioni entro 0,5 s: il blocco si accende (letto sia da IOKit sia dal flag `AlphaShift` del sistema);
  altre due lo spengono. Il cambio costa 14–27 ms dentro il callback del tap (apre e chiude ogni volta la
  connessione a IOHIDSystem: nel lettore va aperta una volta sola, o fatta fuori dal callback).
- Due pressioni a 0,8 s: nessun cambio. Grillo+T seguita da una pressione dopo 0,1 s: nessun cambio (il
  rilascio di una combinazione non conta come prima metà di un doppio).
- Alla fine: `hidutil property --get UserKeyMapping` vuoto come all'inizio, blocco maiuscole spento, VoiceOver
  spento come prima.

Da controllare a mano: il tasto Bloc Maiusc fisico. Gli eventi sintetici entrano dopo la rimappatura di
`hidutil` (che agisce nel driver HID), quindi non provano che la pressione vera arrivi come F18 senza accendere
la spia, né il ritardo che macOS applica a Bloc Maiusc. Serve una persona che prema il tasto con lo script acceso.

### (c) Safari senza VoiceOver (15/12/2026) — riuscita

VoiceOver spento per tutta la prova. Per ogni pagina una finestra nuova di Safari (menu «Nuova finestra» premuto
via AX, poi `open`), chiusa alla fine. Dopo il caricamento: `AXFocusedUIElement` chiesto all'app, risalita con
`AXParent` fino all'`AXWebArea`, poi `AXUIElementsForSearchPredicate` con `AXHeadingSearchKey` e
`AXLinkSearchKey` (tre volte, tempo di ognuna) e, per confronto, una visita completa dell'albero.

| Pagina | Fuoco | Titoli (tempi: 1ª, 2ª, 3ª) | Link (1ª) | Visita completa |
|---|---|---|---|---|
| example.com | errore 0, `AXWebArea` | 0 (5,7 ms) | 1 (0,2 ms) | 15 elementi, 3 ms |
| it.wikipedia.org/wiki/Mac | errore 0, `AXWebArea` | 13 (18, 4, 0,6 ms) | 132 (1,0 ms) | 620 elementi, 54 ms |
| github.com/python/cpython (app web grande) | errore 0, `AXWebArea` | 33 (57, 8,6, 0,8 ms) | 319 (1,3 ms) | 2068 elementi, 144 ms |
| en.wikipedia.org/wiki/United_States (pagina lunga) | errore 0, `AXWebArea` | 56 (286, 66, 9,5 ms) | 5624 (18,5 ms) | 27 427 elementi, 1426 ms |

Il fuoco si legge sempre (mai -25238, risposta in 0,4–6,5 ms) e l'`AXWebArea` si trova in meno di 1 ms risalendo
dal fuoco; i titoli arrivano in 57 ms sull'app web grande e in 286 ms sulla pagina più lunga, ben sotto 1 s. Non è
servito `AXEnhancedUserInterface`: Safari mostra l'albero intero anche senza VoiceOver.

Cose notate:

- La prima ricerca è la più lenta (WebKit prepara l'albero), le seguenti sono 5–30 volte più rapide.
- Subito dopo il caricamento il fuoco è l'`AXWebArea` stessa, non un elemento della pagina.
- I titoli coincidono con la visita, i link no: la ricerca ne dà meno (319 contro 502 `AXLink` su GitHub, 5624
  contro 5998 su Wikipedia), probabilmente salta link nascosti o annidati. Da capire prima della fase 2.
- La visita completa costa 1,4 s sulla pagina lunga: per i titoli e i link va usata la ricerca, non l'albero.
- Il titolo della finestra di GitHub in Safari non contiene «GitHub» (solo «python/cpython: …»).


## Esito della fase 2

Prova dal vivo del 15/12/2026 sul Mac del proprietario (macOS 26, TextEdit e Finder, VoiceOver spento prima e dopo).
Il lettore è partito con `python -m grillo --reader` da Terminale, con `GRILLO_MUTE=1` (la voce Piper sintetizza ma
non suona) e `GRILLO_ALSO_INJECTED=1` (variabile solo per le prove, letta in `reader.main`: il lettore ascolta anche
i tasti inviati da un programma). Un secondo script, sempre da Terminale, apriva una cartella sua nel Finder e un
documento nuovo di TextEdit (dal menu «File > Nuovo» premuto via AX) e inviava i tasti con `CGEventPost`, ma solo
dopo aver controllato ogni volta che davanti ci fosse l'app attesa (`AXFrontmost`, app col fuoco di sistema) e che
la sua finestra col fuoco fosse proprio quella aperta dallo script. Le frasi e i loro tempi sono presi da
`Speaker.say` del processo del lettore. Sei giri in tutto: i primi hanno trovato gli errori elencati sotto, l'ultimo
è pulito (nessun errore nel log del lettore).

### Cosa funziona (ultimo giro)

| Dove | Tasto | Frase | Dal tasto alla frase |
|---|---|---|---|
| avvio | — | «Lettore di Grillo attivo. Tasto Grillo più 1 per i comandi. Il tasto Grillo è Bloc Maiusc.» | — |
| Finder, vista elenco | Tab, Tab | «alfa.txt», «beta.txt» | 82 ms, 32 ms |
| Finder | Giù, Su | «alfa.txt», «beta.txt» (ordinati per data) | 32 ms, 29 ms |
| Finder | Destra, Sinistra | niente (in vista elenco non cambiano nulla) | — |
| Finder | Grillo+T | «grillo_t7_cartella» | 37 ms |
| TextEdit, nuovo documento | (cambio app) | «Senza nome. documento» | — |
| TextEdit | c, i, a, o | «c», «i», «a», «o» | ≈1 ms |
| TextEdit | Spazio | «ciao» (eco della parola) | 1 ms |
| TextEdit | Sinistra, Sinistra, Destra | «o», «a», «o» | 28, 18, 15 ms |
| TextEdit | Backspace a metà parola | «a» (il carattere cancellato) | 22 ms |
| TextEdit | Grillo+T | «Senza nome» | 36 ms |
| TextEdit | Grillo+F12 | «Sono le 3 e 46, martedì 15 dicembre» | 36 ms |
| TextEdit | Ctrl+F2 | «Apple, sottomenu, 1 di 8» | 76 ms |
| TextEdit, barra dei menu | Destra, Destra | «TextEdit, sottomenu, 2 di 8», «File, sottomenu, 3 di 8» | 16, 21 ms |
| TextEdit, menu File | Giù, Giù | «Nuovo, 1 di 17», «Apri…, 2 di 17» | 75, 27 ms |
| TextEdit | Esc, Esc | «documento» (si torna al testo) | 134 ms |
| TextEdit | Cmd+W | «Senza nome. Salva col nome:, campo di testo, Senza nome» (il foglio «Salva?») | 716 ms |
| Finder | Grillo+Q | «Lettore chiuso»; processo finito da solo 1,3 s dopo | 36 ms |

Il foglio è stato chiuso premendo «Elimina» via AX (nessun Invio). A ogni giro, alla fine: `hidutil property --get
UserKeyMapping` vuoto, VoiceOver spento, nessun processo rimasto, documento chiuso senza salvare, cartella cancellata.
Il guardiano partiva e il battito c'era; l'osservatore AX riceve davvero le notifiche di TextEdit e del Finder (il
dubbio rimasto dal Task 4 è chiuso).

### Errori trovati e corretti (ognuno con la sua prova e il suo commit)

1. **Il guardiano se ne andava subito** (il più grave): il «bye» dell'uscita pulita precedente restava nel file del
   battito, `beat()` per scelta non lo sovrascrive, e il guardiano del nuovo avvio lo leggeva e usciva. In un giro il
   lettore è stato chiuso con `kill` (il Finder non era davanti, quindi niente Grillo+Q) e Bloc Maiusc è rimasto
   rimappato su F18 per circa due minuti, finché non ho tolto a mano la coppia con `hidutil`; VoiceOver non è stato
   toccato. Ora `guardian.start` riscrive il file da capo.
2. **Funzioni di PyObjC caricate da due thread insieme**: `KeyError: 'AXUIElementCreateApplication'` al primo
   sguardo a un'app (il caricamento pigro di PyObjC non è sicuro tra thread). Ogni modulo Mac ora chiede le sue
   funzioni all'import (`mac.load_now`).
3. **Il programma della finestra cercava user32**: `programs.for_window` e `window_class_of` facevano fallire ogni
   fuoco e il misuratore di sistema a ogni giro. Su Mac il programma è l'eseguibile dell'app (psutil) e le finestre
   non hanno classe.
4. **`key_guard.protected` cercava kernel32** a ogni finestra nuova: su Mac non esistono finestre protette, risponde no.
5. **Frecce e Backspace muti in TextEdit**: il modulo predefinito chiedeva il testo al cursore a `grillo.events`
   (UI Automation) invece che al motore della piattaforma; e dopo una voce di menu ogni sguardo cadeva su
   `ctypes.windll` (`menu.opened`). Ora usa `platform.events`, e su Mac un menu è aperto finché un titolo della
   barra è selezionato o il fuoco è in un menu (`mac.events.menu_open`).
6. **La barra dei menu percorsa coi tasti non si sentiva**: con Ctrl+F2 e le frecce il fuoco AX resta sul documento;
   lo dicono solo la barra e il menu aperto con `AXSelectedChildrenChanged`. Ora quella notifica dà la scheda del
   titolo o della voce scelta.
7. **«sottomenu» dopo ogni voce**: macOS risponde `AXExpanded` falso per ogni voce di menu, che diventava
   espandibile; per i titoli della barra si sentiva due volte. Per le voci di menu il sottomenu lo dice solo il
   menu figlio.

Prove: Mac 1522 passate, 749 saltate; Windows su elitedesk 2125 passate, 108 saltate, nessun errore.

### Cose notate, non corrette

- Backspace subito dopo lo spazio è rimasto muto: TextEdit aveva già corretto «ciao» in «Ciao», la riga non era più
  quella di prima meno un carattere e il lettore, per scelta, tace invece di dire un carattere sbagliato.
- Nel foglio «Salva?» si sente il campo del nome, poi di nuovo lo stesso campo e «selezionato Senza nome»; il testo
  della domanda del foglio non viene letto.
- Cmd+W fa lampeggiare il menu File e si sente «Chiudi, non disponibile, 4 di 17» in mezzo al foglio: VoiceOver lì
  tace.
- Dopo «Elimina» si sente due volte «elemento» mentre la finestra si chiude.
- Le scorciatoie delle voci di menu (`AXMenuItemCmdChar`, per esempio Cmd+N su «Nuovo») non sono lette.
- Durante le prove un'altra finestra di Terminale del proprietario veniva in primo piano da sola ogni tanto: i
  controlli prima di ogni tasto l'hanno sempre fermata (lo script riportava davanti la sua finestra via AX e
  ricontrollava), nessun tasto è arrivato altrove.
- I file `reader.heartbeat` e `reader.lock` finiscono nella cartella dei dati, che in sviluppo è la radice del
  repository: non sono in `.gitignore`.

### Da provare a mano

- Il tasto Bloc Maiusc vero (rimappato su F18 da `hidutil`): i tasti inviati entrano dopo la rimappatura, quindi
  non provano la pressione fisica, la spia e il ritardo di Bloc Maiusc.
- La voce udibile (qui `GRILLO_MUTE=1`): volume, ritmo e interruzioni a orecchio.
- Un campo password (input sicuro): il lettore deve dire perché non sente i tasti.
- La chiusura con il lettore ucciso davvero: il guardiano deve rimettere Bloc Maiusc e riaccendere VoiceOver (la
  correzione 1 ha la sua prova automatica, ma non è stata ripetuta dal vivo).
- Altri programmi oltre a TextEdit e Finder (Safari, Mail, le Impostazioni di Sistema) e i menu contestuali.

## Esito delle misure per la fase 3 (15/12/2026)

Script usa e getta lanciati da Terminale, senza tasti simulati: finestre proprie in Safari, Chrome e Firefox, chiuse
alla fine. Pagina di prova locale, GitHub (python/cpython) e Wikipedia («United States»).

- **I link non mancano.** La visita ne contava di più perché le celle stanno sotto `AXRow` e di nuovo sotto `AXColumn`:
  GitHub 511 visitati, 324 distinti, 324 dalla ricerca; Wikipedia 5998 visitati, 5625 distinti per `CFEqual`, 5624
  dalla ricerca. Link nascosti (`display:none`, `aria-hidden`) assenti da tutte e due.
- **Visita completa con 7 attributi:** GitHub 2077 elementi in 161-242 ms; Wikipedia 27.427 in 2,0-2,3 s (Safari) e
  34.723 in 2,9-3,0 s (Chrome). Primi 200 elementi in 16-77 ms. La ricerca di WebKit non serve: basta la visita in due passi.
- **`CFHash` si ripete:** 25.497 elementi distinti per `CFEqual`, solo 4179 numeri. `ax.identity` e `ax.number` vanno corretti.
- **Azioni:** `AXPress` su pulsante e link, `AXFocused` scrivibile, `AXCellForColumnAndRow` funzionano in Safari e Chrome
  (la tabella anche in Firefox).
- **Regioni dinamiche:** `AXLiveRegionChanged` in Safari e Chrome, senza testo; `AXARIALive` vale `polite` o `assertive`.
- **Firefox:** nessuna `AXWebArea` all'inizio, presente circa 1 s dopo `AXEnhancedUserInterface` (errore -25208).

## Esito della fase 3 (15/12/2026)

Ramo `mac-lettore-3`, da 411b84e a ee00eb2, 27 commit. Suite Mac 1956 passate; Windows su elitedesk 2420 passate, prove Windows non modificate.
Dopo l'unione di main (PR 68, 69, 70) il ramo è a b0b3b72: suite rifatte, prova nei tre browser ripetuta. Delle correzioni della PR 68
provati dal vivo: campo protetto, rotore per parole, guardiano ucciso e riavviato, uscita con VoiceOver acceso (Ctrl+C). Non provata: la voce
che torna dopo la perdita dell'uscita audio.

- **Provato dal vivo** (audio muto, tasti simulati) in Safari, Chrome e Firefox: titoli, collegamenti, campi, frecce, modulo, menu a tendina,
  tabella, avviso gentile e urgente, rotore, barra degli indirizzi, barra dei menu, Spotlight, campo password.
- **Tempi:** dal tasto alla frase 0-60 ms; lettere pronte 30-464 ms dopo il caricamento (GitHub, Wikipedia «United States»).
- **Trovato e corretto dal vivo:** «compresso» ovunque, valore vecchio nei menu a tendina, casella muta in Chrome, Firefox appena avviato
  senza pagina, «Sort ascending» al posto dell'intestazione, lettere che finivano nella password.
- **Non provato:** Edge (non installato), voce udibile, Bloc Maiusc fisico, menu contestuale sopra una pagina con il lettore acceso.
- **Limiti noti:** nei campi password macOS toglie i tasti a Grillo (lo dice, si esce con Tab); Grillo+Spazio con un menu a tendina di Safari
  aperto può ridare le frecce alla pagina; dopo uno spostamento in tabella la freccia giù ripete prima il testo della cella.
- **Decisioni prese durante il lavoro:** Invio apre solo i menu a tendina veri, nelle caselle modificabili si scrive; conta lo stato di adesso
  dell'elemento, non quello dell'indice; una regione gentile appena creata tace; di una regione che cresce si dice solo l'aggiunta; una
  lettera rapida non porta il fuoco in un campo password.
