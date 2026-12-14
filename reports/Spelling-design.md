# Spelling in Grillo — design

Data: 10/12/2026. Ricerca e audit del codice: [reports/Spelling.md](Spelling.md).

## Perché

Gli utenti dell'ultima versione chiedono di sentire il testo lettera per lettera. Lo chiedono soprattutto persone con problemi di udito, perché le sintesi vocali si mangiano le lettere durante la pronuncia. Serve **ovunque ci sia testo da leggere**: la parola nel documento, la riga, la selezione, il nome del pulsante, il titolo, un codice appena detto dalla voce.

## Obiettivi

- Compitare la riga, la parola corrente, il carattere corrente, la selezione, il focus, l'elemento raggiunto, il titolo e l'ultima frase detta.
- Seguire la regola che conoscono gli utenti di NVDA, JAWS e VoiceOver: **1 pressione legge, 2 compitano, 3 compitano con l'alfabeto fonetico**.
- La chiarezza conta più di tutto: ogni lettera suona sempre uguale e parte subito, le pause tra le lettere sono nette, la velocità di spelling si può regolare.
- In italiano, un alfabeto fonetico tradizionale come predefinito e tre alfabeti ironici da scegliere: cantanti, calciatori, politici della Prima Repubblica. In inglese solo NATO.

## Non obiettivi

- Il cambio di tono per le maiuscole. Nessun motore di Grillo oggi lo permette per una singola frase (Piper ha solo la velocità, SAPI riceve testo semplice). Si valuterà più avanti.
- Registrazioni di voce umana.
- Lo spelling a gruppi (IBAN a blocchi di 4, codice fiscale a segmenti) e la fonetica ritardata durante il movimento con le frecce. Restano idee per dopo.
- Nomi italiani delle emoji presi da CLDR.

## Cose da evitare (fallimento anche se "funziona")

- Lettere che la voce continua a mangiare o storpiare: lo spelling eredita i difetti della voce che dovrebbe correggere.
- Un tempo della doppia pressione impossibile da cambiare: è la lamentela più documentata per NVDA, a danno di chi ha difficoltà motorie.
- L'accento perso quando si annuncia la maiuscola: "À" letta "maiuscola A" (bug #11948 di NVDA).
- Campi password letti ad alta voce.
- La fonetica italiana che ricade su parole inglesi, come succede in NVDA.

## Vincoli dal codice

- Grillo+lettera non conta le pressioni. `Reader._command` ([reader.py:1393](../grillo/reader.py:1393)) chiama i metodi senza argomenti. Il braille (`_bar_action`, reader.py:812) e il canale dell'assistente (reader.py:1597-1601) eseguono i comandi senza passare da `_command`.
- Ogni tasto chiama `voice.silence()` (reader.py:501): la seconda pressione interrompe già la prima lettura.
- `voice.prepare()` (speech.py:260) **sostituisce** l'elenco delle frasi corte. Le frasi di spelling vanno aggiunte a quelle che il lettore prepara già (reader.py:343-345), non messe al loro posto.
- Le frasi già pronte esistono **solo per Piper**: la cache `_cache` (speech.py:155) usa come chiave (testo, velocità, respiro) e a ogni preparazione tiene solo la velocità corrente (speech.py:440). SAPI5 e OneCore sintetizzano ogni volta in un flusso in memoria e tagliano il silenzio (`_trim`, speech.py:380-381).
- Comandi nuovi: tabella in `commands.py:65-118`, più `_categories()`, `_explanations()` e le due guide (lo impongono i test in tests/test_commands_windows.py).
- Le impostazioni si aggiungono con una riga in `_schema()` (settings.py:227). La finestra delle impostazioni si costruisce da sola.
- Lettere libere col tasto Grillo: C, I, J, K, M, P, W, X, Y, Z, 4-9; sono liberi anche Shift+L, Shift+A e Shift+Tab.

## Approcci considerati

**Come si attiva lo spelling.**
- A: pressioni ripetute sui comandi esistenti, più un tasto per la parola.
- B: un tasto dedicato per ogni oggetto da compitare.
- C: un comando per compitare l'ultima frase detta.

Scelti **A e C insieme**. A è il modello che gli utenti conoscono e consuma pochi tasti. Dell'approccio B si prende l'opzione "compita alla prima pressione", per chi fatica a premere due volte. C entra subito perché copre il caso tipico di chi sente poco: non ha capito quello che la voce ha appena detto.

**Come la voce pronuncia le lettere.**
- 1: una frase per lettera con la voce dell'utente.
- 2: come la 1, ma con gli alfabeti già sintetizzati in memoria.
- 3: lettere registrate da una voce umana.

Scelta **la 2**. Ogni lettera parte subito e suona sempre uguale, e le pause le decide Grillo e non la sintesi. Si appoggia a `voice.prepare`, che esiste già. La 3 è troppo pesante da mantenere per quattro alfabeti e due lingue.

## Il design

### Comandi

| Tasto | 1 pressione | 2 pressioni | 3 pressioni |
|---|---|---|---|
| L / Freccia su (riga) | legge | compita | compita in fonetico |
| K (parola corrente, **nuovo**) | legge la parola | compita | compita in fonetico |
| Shift+K (carattere corrente, **nuovo**) | dice il carattere | lo dice in fonetico | dice il codice Unicode (decimale e esadecimale) |
| Shift+S (selezione) | legge | compita | compita in fonetico |
| Tab (focus) | legge | compita il nome | compita il nome in fonetico |
| Shift+O (elemento raggiunto) | legge | compita il nome | compita il nome in fonetico |
| T (titolo) | legge | compita | compita in fonetico |
| X (ultima frase, **nuovo**) | compita l'ultima frase | la compita in fonetico | — |

- Con l'opzione "fonetica alla seconda pressione" la seconda pressione dà subito la fonetica e la terza non fa nulla di nuovo.
- Con l'opzione "compita alla prima pressione" la prima pressione compita, la seconda fa la fonetica.
- Si contano le pressioni dello **stesso comando** (lo stesso metodo, quindi L e Freccia su si sommano) entro un tempo regolabile. Il conteggio vale per la tastiera e per i tasti del display braille, cioè per le pressioni vere. I comandi lanciati dall'assistente contano sempre come una sola pressione, così l'assistente non compita mai per caso. *(Scelta di chi ha scritto il design.)*
- Non ci sono metodi "compita" separati per ogni comando: lo spelling si ottiene premendo di nuovo, anche dal display braille. I soli comandi nuovi sono quelli della tabella. *(Scelta di chi ha scritto il design.)*
- Ogni pressione interrompe la lettura precedente, come già succede oggi.
- Per Tab e Shift+O si compita il **nome**; se il nome è vuoto si compita il valore.
- Per X, l'"ultima frase" è l'ultimo testo che il lettore ha detto per intero, esclusi l'eco della digitazione e lo spelling stesso. Se non c'è niente, Grillo dice "niente da compitare".
- I comandi si possono assegnare a tasti del display in braille_keys.json (`command:<metodo>`), e premendo di nuovo quel tasto si compita. Non c'è un'assegnazione predefinita.

### Come si compita un testo

- Il testo si divide in grafemi, cioè i caratteri come li vede l'utente: una lettera con l'accento combinante o un'emoji composta contano come uno solo.
- Lettere: il nome della lettera dal profilo della lingua (in italiano "a", "bi", "ci", "acca", "cappa"…; vale `_LETTERS` di languages/it.py:166 ed en.py:165, da completare dove serve).
- Maiuscole: in italiano la parola "maiuscola" dopo la lettera ("bi maiuscola"); in inglese "capital" prima. È un pezzo separato dalla lettera, così l'accento non si perde. Un bip prima della lettera è facoltativo e spento di default. Il bip viene da un suono di Grillo, non dalla sintesi.
- Lettere accentate: un nome proprio ("e accento grave", "e accento acuto", "a accento grave"…), in maiuscolo con la stessa regola delle altre lettere.
- Cifre: una per una, sempre.
- Spazi: "spazio". Gli spazi in fondo al testo si ignorano. Il testo vuoto dice "vuoto".
- Simboli: sempre detti, con la tabella `CHARACTERS` (reader.py:70-77), allargata ai simboli comuni che mancano.
- Emoji e caratteri senza nome: il nome Unicode se c'è, altrimenti "simbolo".
- Fonetica: al posto del nome della lettera si dice la parola dell'alfabeto scelto. Le lettere che nell'alfabeto non hanno una parola usano il nome della lettera, mai una parola inglese.
- Limite: oltre 500 caratteri Grillo avvisa e legge normalmente invece di compitare.
- Campi password: Grillo dice "campo password, non si compita".
- Ogni lettera è una frase a sé, con `raw=True` e `written=True`, quindi non passa dal dizionario di pronuncia. Tra una lettera e l'altra c'è una pausa regolabile.

### Voce: alfabeti già pronti

- Quando la voce è libera, all'avvio e quando cambiano voce, velocità o alfabeto, Grillo sintetizza in anticipo:
  - nomi delle lettere, maiuscole e accentate;
  - cifre e simboli;
  - le parole dell'alfabeto fonetico scelto.
- Lo spelling suona questi pezzi già pronti.
- La cache delle frasi corte va estesa a **tutti i motori**: oggi vale solo per Piper. Con SAPI5 e OneCore il suono è già un array dopo la sintesi in memoria (speech.py:375-381), quindi si può tenere.
- La velocità di spelling è una regolazione **relativa** alla velocità della voce (per esempio da -5 a 0, predefinita -2). La cache deve quindi tenere due velocità, quella normale e quella di spelling, senza scartare l'una per l'altra.
- I testi per lettere singole difficili ("a", "e", "o", "i", "h") si scrivono nella forma che la voce pronuncia bene, e si verificano voce per voce sul PC Windows.

### Alfabeti

I dati stanno nel profilo della lingua (languages/it.py ed en.py). Gli elenchi qui sotto sono bozze: si fissano dopo averli ascoltati con le voci italiane di Grillo. Dove una lettera non ha una parola si usa il nome della lettera (tra parentesi).

| | Tradizionale (predefinito) | Cantanti | Calciatori | Politici della Prima Repubblica |
|---|---|---|---|---|
| A | Ancona | Albano | Albertini | Andreotti |
| B | Bologna | Battisti | Baggio | Berlinguer |
| C | Como | Celentano | Cannavaro | Craxi |
| D | Domodossola | Dalla | Del Piero | De Gasperi |
| E | Empoli | Eros | Eder | Einaudi |
| F | Firenze | Ferro | Facchetti | Fanfani |
| G | Genova | Gaber | Gattuso | Gronchi |
| H | (acca) | (acca) | (acca) | (acca) |
| I | Imola | Iva | Inzaghi | Ingrao |
| J | (i lunga) | Jovanotti | Jorginho | (i lunga) |
| K | (cappa) | (cappa) | Kakà | (cappa) |
| L | Livorno | Ligabue | Locatelli | La Malfa |
| M | Milano | Mina | Maldini | Moro |
| N | Napoli | Nannini | Nesta | Nenni |
| O | Otranto | Oxa | Oriali | Occhetto |
| P | Palermo | Pausini | Pirlo | Pertini |
| Q | Quarto | Quartetto Cetra | Quagliarella | (cu) |
| R | Roma | Ranieri | Rivera | Rumor |
| S | Savona | Silvestri | Scirea | Saragat |
| T | Torino | Tenco | Totti | Togliatti |
| U | Udine | Umberto Tozzi | (u) | (u) |
| V | Venezia | Vasco | Vialli | Vanoni |
| W | (doppia vu) | (doppia vu) | Weah | (doppia vu) |
| X | (ics) | (ics) | (ics) | (ics) |
| Y | (ipsilon) | (ipsilon) | (ipsilon) | (ipsilon) |
| Z | Zara | Zucchero | Zoff | Zaccagnini |

- I politici sono solo figure storiche: un alfabeto con i politici di oggi sembrerebbe schierato e invecchierebbe in fretta.
- In inglese c'è solo NATO (Alfa, Bravo, Charlie… Zulu). La scelta dell'alfabeto si vede solo quando la lingua di Grillo è l'italiano.
- L'alfabeto, i nomi delle lettere e la parola "maiuscola" seguono la **lingua di Grillo** (`general.language`, la stessa di tutte le altre frasi del lettore), non la lingua della voce né quella del testo. Chi usa Grillo in italiano con una voce inglese sente le parole italiane, come già succede per tutti gli altri annunci. Cambiare lingua, voce o alfabeto rifà i pezzi già pronti. *(Scelta di chi ha scritto il design.)*

### Impostazioni (categoria "Tastiera", tranne dove indicato)

| Chiave (proposta) | Tipo | Predefinito | A cosa serve |
|---|---|---|---|
| `keyboard.repeat_time` | intero, ms, 200-5000 | 500 | tempo per la seconda e la terza pressione |
| `keyboard.spell_first_press` | sì/no | no | la prima pressione compita |
| `keyboard.phonetic_second_press` | sì/no | no | la seconda pressione dà subito la fonetica |
| `reader.spelling_alphabet` (Voce del lettore) | scelta: tradizionale, cantanti, calciatori, politici | tradizionale | alfabeto fonetico italiano |
| `reader.spelling_rate` (Voce del lettore) | intero, -5..0 | -2 | velocità di spelling rispetto alla voce |
| `reader.spelling_pause` (Voce del lettore) | intero, ms, 0-1000 | 250 | pausa tra le lettere |
| `reader.capital_beep` (Voce del lettore) | sì/no | no | bip prima delle maiuscole |

Tutte si applicano subito, senza riavviare.

### Guida e lingue

- Nuove voci in docs/reader.md e docs/it/lettore.md per K, Shift+K e X, e righe aggiornate per L, Shift+S, Tab, Shift+O e T.
- Le stringhe nuove passano da `_()` e grillo.po.
- Già che ci siamo, "asterisco" fisso in reader.py:1092 diventa una stringa tradotta.

## Lasciato a chi costruisce

- Dove mettere il contatore delle pressioni: un aiutante comune chiamato da `_command`, `_bar_action` e dal canale. Il metodo del comando legge il conteggio dall'aiutante invece di riceverlo come argomento.
- Come lo `Speaker` ricorda l'ultima frase e come distingue l'eco della digitazione.
- Come dividere il testo in grafemi senza aggiungere dipendenze pesanti.
- I testi esatti per le lettere difficili, dopo le prove sulle voci.
- La forma esatta dei nomi delle lettere accentate e dei simboli aggiunti.

## Ascolto prima della release

- Le parole degli alfabeti, i nomi delle lettere e i testi delle lettere difficili stanno in un **file di dati a parte** per lingua, non sparsi nel codice. Correggerli dopo l'ascolto non tocca la logica.
- Prima della release si registrano sul PC Windows di prova (elitedesk), con le voci italiane di Grillo, i quattro alfabeti italiani (lettere, maiuscole, accentate, parole fonetiche) e il NATO con le voci inglesi. I file audio vanno al proprietario del progetto, che li ascolta e approva o corregge le parole.
- La release aspetta questo ascolto.

## Da provare sul PC Windows (elitedesk)

- Le lettere singole, le parole fonetiche dei quattro alfabeti e la parola "maiuscola" con Piper, SAPI5 e OneCore italiani, e NATO con le voci inglesi.
- Che le pause tra le lettere si sentano davvero e che `_trim` non tagli l'inizio delle lettere con SAPI5 e OneCore.
- La doppia e la tripla pressione con Insert e con BlocMaiusc come tasto Grillo, a 500 ms e con tempi più lunghi.
- La parola corrente (K) e il carattere corrente (Shift+K) in Blocco note, Word, LibreOffice, Chrome ed Edge.
- La selezione lunga e il limite dei 500 caratteri.
- Lo spelling dell'ultima frase dopo un avviso, dopo un messaggio dell'assistente e dopo aver digitato.
