# Grillo compita premendo due volte

## Sintesi

Grillo dovrebbe adottare la regola che gli utenti di NVDA, JAWS e VoiceOver per Mac conoscono già: **una pressione legge, due pressioni compitano, tre pressioni compitano con l'alfabeto fonetico**. Va applicata ai comandi di lettura che esistono già (riga, selezione, focus, oggetto, titolo). In più serve un comando nuovo per la parola corrente, da mettere su una lettera libera (Grillo+K, come nello schema portatile di JAWS e nel Narratore). Oggi Grillo non compita niente. Ha una sola funzione per i caratteri singoli, `character(c)` (reader.py:279-282), e nessun comando che legga la parola o il carattere sotto il cursore. Non conta le pressioni ripetute di Grillo+lettera, non ha un alfabeto fonetico e annuncia le maiuscole solo a parole. Il punto più delicato è proprio il tono delle maiuscole: NVDA usa di default un **tono più alto del 30%**, ma **nessun motore di Grillo permette di cambiare il tono per una singola frase** (Piper ha solo la velocità, SAPI riceve testo semplice con SSML disattivato). La raccomandazione quindi è partire con la parola "maiuscola" detta *dopo* la lettera, come nell'uso parlato italiano, più un bip facoltativo. Il tono si può aggiungere più avanti, con lavoro sui motori. Per l'italiano conviene un alfabeto telefonico tradizionale (Ancona, Bologna, Como, Domodossola…) piuttosto che copiare quello di NVDA, che usa Catania, koala, Verona e York. Le parti che restano incerte sono la resa delle lettere singole con Piper e SAPI in italiano e le lettere fonetiche di JAWS e del Narratore in italiano. Vanno verificate sul PC Windows prima di fissare i dettagli.

## Cosa fa oggi Grillo (audit)

### I comandi passano tutti da un unico smistatore, che non ricorda le pressioni precedenti

L'hook della tastiera è in `grillo/keys.py:187` (`Keys._hook`, thread "tasti"). `Keys._key` (keys.py:200) gestisce il tasto Grillo, cioè Insert o BlocMaiusc, inghiotte gli altri tasti e chiama `on_command(ctrl, shift, vk, alt)` (keys.py:249). La ripetizione automatica viene scartata (keys.py:227, 241). `Reader._on_command` (reader.py:489) mette il comando in coda. Il thread "lettore" (`_run`, reader.py:507) lo smista con la tabella `_JOBS` (reader.py:111-148), e `Reader._command` (reader.py:1393) chiama il metodo con lo stesso nome, **senza argomenti**, dentro `_with_echo`. La tabella dei comandi sta in `grillo/commands.py:65-118`. Ogni comando nuovo va anche in `_categories()` (132-147) e in `_explanations()` (154-227). I test impongono che il tasto compaia in docs/reader.md e docs/it/lettore.md (tests/test_commands_windows.py:75-90, 98-111). L'utente può rimappare i tasti in keys.json (`active_ones()`, commands.py:322).

La doppia pressione esiste solo per il tasto Grillo da solo: `Keys._stroke` (keys.py:265-275) usa `DOUBLE = 0.5` s (keys.py:97). Esiste anche per i gesti del touchpad (`DOUBLE_TAP_S`, gestures.py:26), e Grillo+Q chiede una conferma entro 3 s (reader.py:2169-2178). **Grillo+lettera non conta le pressioni.** C'è però una cosa che aiuta: ogni tasto chiama `voice.silence()` (reader.py:501), quindi una seconda pressione interrompe già da sola la prima lettura, come succede in NVDA.

### Si legge la riga, ma non la parola né il carattere

I comandi di lettura attuali sono:

- Tab `read_focus` (reader.py:1400)
- T `read_title` (1405)
- B `read_window` (1413)
- L o Su `read_line` (1652)
- A o Giù `read_from_here` (1656)
- Shift+S `read_selection` (1648)
- Shift+O `object_current` (1711)
- Canc `where_am_i` (1408)
- 2 e 3, eco dei caratteri e delle parole (2138, 2142)

La parola e il carattere si sentono solo spostandosi con le frecce (`_MOVES` reader.py:105-109, `_cursor` 645-687) o col rotore. Il testo da compitare però è già raggiungibile. Riga, parola e carattere si ottengono con `self.module.text_at_cursor(d, events.LINE|WORD|CHARACTER)` (events.py:239, 254-270, che usa TextPattern più ExpandToEnclosingUnit). Ci sono varianti per LibreOffice (app_modules/libreoffice.py:130,152), Java (app_modules/java.py:43) e IA2 (ia2.py:119,151). La selezione arriva da `self.module.selection(d)` (reader.py:1649), con un limite di 2000 caratteri per intervallo (events.py:224-236). L'elemento raggiunto arriva da `self._object()` (reader.py:1683) attraverso `events.describe(el)` (events.py:118), e `parts(d)` (reader.py:249) restituisce le coppie (campo, testo). Due casi non seguono questo schema. Le pagine web hanno un cursore proprio (`web.Page`, reader.py:1640-1642). Gli elementi dell'OCR (`review.Element`) non sono dizionari UIA. Per i campi password c'è `d.get("password")`. Lo spelling deve rifiutarli, perché oggi l'eco della digitazione dice "asterisco" fisso e per di più non tradotto (reader.py:1092).

### La voce sa dire un carattere, ma non sa compitare

`character(c)` (reader.py:279-282) consulta la tabella `CHARACTERS`, che contiene circa 30 simboli tradotti (reader.py:70-77). Per le maiuscole dice "maiuscola X" (in inglese "capital X"). Per tutto il resto passa il carattere così com'è: le cifre vengono dette come cifra, mentre lettere accentate ed emoji vanno al sintetizzatore senza alcuna tabella. Non esiste un livello di punteggiatura, non esiste un alfabeto fonetico e le maiuscole non hanno né tono né bip. Esiste già `_LETTERS` con i nomi italiani e inglesi delle lettere ("acca", "cappa"…) in languages/en.py:165 e languages/it.py:166, ma lo usa solo file_names.py:46 per le sigle.

I motori sono descritti in speech.py:1-31. Piper è il predefinito (`_synthesize_piper` speech.py:490) e regola **solo la velocità** tramite length_scale. SAPI5 viene chiamato con `voice.Speak(text, _NON_XML)` (speech.py:52, 380), quindi **SSML è disattivato**. C'è poi OneCore. Nessuno dei tre offre il tono per frase, l'SSML o una modalità "spell". La coda passa per `Speaker.say(text, interrupt, …, raw, written, …)` (speech.py:165), dove `written=True` salta la riscrittura delle parole inglesi. `voice.prepare([...])` (speech.py:260) pre-sintetizza i frammenti: il lettore prepara già a-z, 0-9 e i simboli (reader.py:343-345), e c'è una cache per i pezzi corti (`_SHORT_CHUNK = 40`, speech.py:62). Piper spezza il testo su `,;:.!?` (speech.py:64). Il dizionario di pronuncia (`dictionary.Pronunciation`, dictionary.py:106) sostituisce parole intere e potrebbe riscrivere una lettera isolata, quindi lo spelling deve passare `raw=True`. Le impostazioni della tastiera sono solo `keyboard.echo_characters` e `keyboard.echo_words` (settings.py:332-336). Aggiungere un'opzione costa poco: una riga in `_schema()` (settings.py:227), la finestra si costruisce da sola (ui/settings_window.py:141-144) e l'applicazione dal vivo passa da `apply_setting` (reader.py:2042) e `_settings_changed` (2055-2059).

### Il braille è già predisposto

I tasti del display arrivano a `Reader._bar_keys` (reader.py:741-781). `_bar_action` (reader.py:783, 812-813) esegue qualunque comando del lettore tramite `command:<metodo>` (braille_keys.py:10-15, 88-110). Un comando di spelling nuovo è quindi **subito mappabile** in braille_keys.json. La modalità studio (reader.py:837-840) dice già il carattere sotto il tasto di routing con `character(ch)`. C'è però una conseguenza da tenere presente: il braille (reader.py:812) e il canale dell'assistente (reader.py:1597-1601) **scavalcano `_command`**. Un contatore di pressioni messo solo lì non li vedrebbe.

### Lettere libere con il tasto Grillo

Le lettere libere sono **C, I, J, K, M, P, W, X, Y, Z** e le cifre **4-9**. Sono liberi anche **Shift+L, Shift+A e Shift+Tab**.

## Cosa fanno gli altri lettori

### Tre lettori su cinque usano la stessa regola delle pressioni ripetute

NVDA ha la regola più completa. Per riga, parola, selezione, focus e appunti, **1 pressione legge, 2 compitano, 3 compitano con le descrizioni fonetiche** ([globalCommands.py](https://github.com/nvaccess/nvda/blob/master/source/globalCommands.py), [User Guide](https://download.nvaccess.org/documentation/userGuide.html)). Ci sono delle eccezioni. Sul carattere in revisione la seconda pressione dà la descrizione fonetica e la terza il codice decimale ed esadecimale. Per titolo, barra di stato e oggetto la terza pressione copia negli appunti. La tripla pressione sulla riga c'è dal 2017.2. Selezione, focus e appunti compitano dal 2024.1 (#15449) ([changes.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)). JAWS segue lo stesso modello per carattere, parola e riga, sia sulla tastiera desktop sia su quella portatile con BlocMaiusc. La guida ufficiale però non documenta la doppia pressione per titolo, prompt e selezione ([FS Keystrokes PDF](https://www.freedomscientific.com/Content/Documents/Manuals/JAWS/Keystrokes.pdf)). Su Mac, VoiceOver fa lo stesso: VO-W legge, VO-W-W compita e VO-W-W-W compita in fonetico, mentre VO-C-C legge il carattere in fonetico ([Apple](https://support.apple.com/guide/voiceover/cpvokys06/mac)). Il Narratore arriva solo alla **doppia** pressione e non documenta la tripla ([Microsoft, Appendice B](https://support.microsoft.com/en-us/windows/appendix-b-narrator-keyboard-commands-and-touch-gestures-8bdab3f4-b3e9-4554-7f28-8b15bd37410a)). VoiceOver su iOS e TalkBack non hanno un comando per compitare: si passa da carattere a carattere col rotore o coi controlli di lettura. TalkBack ha in più, nella mappa tasti "Enhanced", la sequenza tasto TalkBack+R e poi C, che legge in fonetico le lettere dell'elemento col focus ([Google](https://support.google.com/accessibility/android/answer/6110948?hl=en)).

| | NVDA | JAWS | Narratore | VoiceOver Mac | VoiceOver iOS / TalkBack |
|---|---|---|---|---|---|
| Riga | NVDA+Su / portatile NVDA+L: 2× compita, 3× fonetico | Ins+Su / BlocMaiusc+I: 2× compita | Narratore+I (doppia pressione non confermata) | VO-L | rotore Righe |
| Parola | Num5 / NVDA+Ctrl+.: 2× compita, 3× fonetico | Ins+Num5 / BlocMaiusc+K: 2× compita | Narratore+K: 2× compita | VO-W: 2× compita, 3× fonetico | rotore Parole |
| Carattere | Num2 / NVDA+.: 2× fonetico, 3× codice | Num5 / BlocMaiusc+Virgola: 2× fonetico (3× codice solo da fonte secondaria) | Narratore+Virgola: 2× fonetico | VO-C: 2× fonetico | rotore Caratteri; TalkBack R poi C |
| Selezione | NVDA+Shift+Su / NVDA+Shift+S: 2× compita, 3× fonetico, 4× finestra | Ins+Shift+Giù (nessuna doppia pressione documentata) | Narratore+Shift+Giù: 2× compita | — | — |
| Focus / elemento | NVDA+Tab: 2× compita il nome, 3× fonetico | Ins+Tab (non confermato) | Narratore+Tab: 2× compita | — | — |
| Titolo | NVDA+T: 2× compita, 3× copia | Ins+T (non confermato) | — | — | — |
| Maiuscole | tono +30% (predefinito), "cap", bip, combinabili | tono +20%, parola o suono | nessun annuncio (predefinito), tono più alto, "cap" | tono, suono, "cap", niente | da verificare |
| Tempo per la ripetizione | 500 ms, configurabile da 100 a 20000 | non documentato | non documentato | non documentato | — |

### Fonetica: l'Italia non ha uno standard, e NVDA ha scelto parole poco comuni

In inglese tutti usano l'alfabeto NATO (Alfa, Bravo, Charlie…). Il file italiano di NVDA usa un alfabeto per città con alcune scelte poco comuni: **a Ancona, b Bologna, c Catania, d Domodossola, … h Hotel, j Jolly, k koala, v Verona, w Washington, x Xilofono, y York, z Zara**. Per le lettere accentate usa formule come "A con accento grave" e "E con accento acuto" ([it characterDescriptions.dic](https://github.com/nvaccess/nvda/blob/master/source/locale/it/characterDescriptions.dic)). Se un carattere manca dal file italiano, NVDA **ripiega sull'inglese**. Inoltre la lingua dell'alfabeto segue di default la lingua della voce e non quella dell'interfaccia: un utente italiano con una voce inglese sente "Alfa Bravo" ([characterProcessing.py](https://github.com/nvaccess/nvda/blob/master/source/characterProcessing.py)). L'alfabeto telefonico italiano non è mai stato standardizzato. La forma più diffusa è **Ancona, Bari/Bologna, Como, Domodossola, Empoli, Firenze, Genova, acca/Hotel, Imola, i lunga, cappa, Livorno, Milano, Napoli, Otranto, Palermo, Quarto, Roma, Savona, Torino, Udine, Venezia, doppia vu, ics, ipsilon, Zara**. Per J, K, W, X e Y si dice spesso direttamente il nome della lettera ([Wikipedia IT](https://it.wikipedia.org/wiki/Alfabeto_telefonico)). JAWS ha un'opzione per la fonetica automatica sul movimento a caratteri ([Perkins](https://www.perkins.org/technology/blog/jaws-topics-phonetic-announcement)), ma le sue parole fonetiche in italiano non risultano da nessuna fonte. NVDA ha le "descrizioni ritardate": dice subito il carattere e la parola fonetica 1 secondo dopo, un intervallo fisso nel codice. È nato apposta per chi scorre in fretta: sente solo la lettera, mentre chi si ferma ottiene la parola di aiuto ([NV Access](https://www.nvaccess.org/post/in-process-11th-august-2022)).

### Maiuscole, simboli, cifre, accenti ed emoji

In NVDA l'ordine degli annunci per ogni lettera è fisso: cambio di tono, bip a 2000 Hz per 50 ms, la parola "cap", la lettera, il ritorno al tono normale. Dopo ogni lettera NVDA chiude la frase, ed è questo a creare la pausa tra una lettera e l'altra ([speech.py](https://github.com/nvaccess/nvda/blob/master/source/speech/speech.py)). Il tono si applica solo se la sintesi dichiara di supportarlo, altrimenti viene azzerato (2024.1, #15433). È esattamente la situazione di Grillo, e NVDA suggerisce in quel caso di usare "cap" o il bip. In NVDA il messaggio "cap %s" si può tradurre e spostare: la PR #11977 ha separato la parola "cap" dalla lettera perché "cap À" veniva letto "cap A" e perdeva l'accento. La stessa PR nota che in alcune lingue, come il francese, la parola va dopo la lettera ([PR #11977](https://github.com/nvaccess/nvda/pull/11977)). Mentre compita, **NVDA pronuncia ogni simbolo a qualunque livello di punteggiatura** ([characterProcessing.py](https://github.com/nvaccess/nvda/blob/master/source/characterProcessing.py)). Elimina gli spazi finali e dice "vuoto" per il testo vuoto. Con la normalizzazione Unicode attiva divide il testo in grafemi, così "e + accento combinante" e le sequenze di emoji unite restano un solo elemento. Le emoji vengono lette con il loro nome preso dai dati CLDR, ma non si possono compitare parola per parola: la richiesta #9286 è stata chiusa ([#9286](https://github.com/nvaccess/nvda/issues/9286)). Per il Narratore non esiste documentazione su come legge le emoji. Le voci OneCore supportano la "modalità carattere", che fa dire "a" come lettera e non come parola, **solo da NVDA 2027.1**, ancora non uscito ([#15301](https://github.com/nvaccess/nvda/issues/15301)). È un'avvertenza utile anche per Grillo.

### In braille si compita leggendo le celle

Nessun lettore documenta un comando braille che compiti con la doppia pressione. JAWS ha la Braille Study Mode, in cui il tasto di routing più un selettore "pronuncia e compita la parola corrente" ([FS lesson 8.7](https://support.freedomscientific.com/teachers/lessons/8.7_BrailleStudyMode.htm)). Sia JAWS sia NVDA mostrano la parola sotto il cursore in braille computer non contratto. NVDA può anche pronunciare il carattere quando si usa il routing ([NVDA User Guide](https://download.nvaccess.org/documentation/userGuide.html)). VoiceOver e TalkBack offrono il passaggio tra braille contratto e non contratto e la navigazione per carattere ([Apple 118665](https://support.apple.com/en-asia/118665), [Google](https://support.google.com/accessibility/android/answer/3535886?hl=en-GB)).

## Cosa chiedono gli utenti

### Il tempo per la doppia pressione è un problema di accessibilità motoria

La lamentela meglio documentata riguarda il tempo. In NVDA la doppia o tripla pressione doveva avvenire entro 0,5 s fissi. L'issue #11929 la definiva difficile o impossibile per chi ha disabilità motorie o usa i tasti permanenti. Ci sono voluti tre anni e mezzo, dal 2021 al 2024, per rendere il tempo configurabile: da 100 a 20000 ms, con 500 come predefinito ([PR #12049](https://github.com/nvaccess/nvda/pull/12049)). Il manuale avverte anche dell'errore opposto: con un tempo troppo corto due pressioni ripetono il carattere invece di dare la fonetica. Grillo oggi usa 0,5 s fissi per il tasto Grillo (keys.py:97), quindi deve imparare da questa storia fin dall'inizio.

### Gli errori capitano dove la lettera incontra qualcos'altro

I difetti segnalati riguardano tutti il punto in cui la lettera incontra un'altra informazione. C'è la maiuscola che si mangia l'accento (#11948). C'è l'accento acuto che sparisce con SAPI5 ([nvda-users](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/Rjcem48QogA)). Ci sono le descrizioni fonetiche nella lingua sbagliata, il trattino letto in modo incoerente ("dash", "minus", "hyphen") e gli spazi persi quando si compita una selezione (#16332) o una riga di Word (#7439) ([#16332](https://github.com/nvaccess/nvda/issues/16332)). Il tono delle maiuscole è giudicato troppo forte con alcune voci Nuance su Mac ([AppleVis](https://applevis.com/bugs/mac/pitch-changes-nuance-voices-are-extreme)) e poco percepibile con alcune voci del Narratore ([Winaero](https://winaero.com/change-how-narrator-reads-capitalized-text-in-windows-10)). Durante la lettura continua le maiuscole non si sentono: per scoprirle bisogna tornare sul carattere ([nvda-users](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/Rk5L1TPadfc)).

### Password, codici e indirizzi sono il motivo concreto per compitare

Uno studio del 2025 con 33 partecipanti ciechi o ipovedenti ha raccolto queste difficoltà con le password:

- scorrerle carattere per carattere è faticoso, e controllare a orecchio una password generata è difficile;
- i simboli rari sono lenti da trovare;
- il trattino viene letto in modo incoerente;
- gli errori di battitura possono bloccare l'account.

([Ponticello et al., arXiv 2510.13538](https://arxiv.org/html/2510.13538v1)). I codici OTP vengono letti come un numero intero invece che cifra per cifra, e quindi sono difficili da ricordare ([Access-ability](https://buttondown.com/access-ability/archive/locked-out-why-otp-and-2fa-often-fail-users-with)). Per far compitare un codice, utenti e sviluppatori arrivano a inserire spazi tra le lettere ([AppleVis](https://www.applevis.com/comment/90673)). Manca infine un comando che compiti "l'ultima cosa detta". In NVDA si ottiene con l'add-on Speech History: si copia l'ultima frase negli appunti e poi si preme NVDA+C due volte ([Speech History](https://addons.nvda-project.org/addons/speech_history.it.html)). Le ricerche non hanno trovato studi che confrontino tono, parola o bip per le maiuscole, né discussioni italiane di prima mano su IBAN o codice fiscale. Le proposte di compitare a gruppi (IBAN a blocchi di 4, codice fiscale per segmenti) sono quindi idee nostre, non richieste documentate.

## Cosa manca in Grillo

Mettendo l'audit accanto a ciò che fanno gli altri, mancano sette cose, in ordine di importanza:

1. **Un contatore delle pressioni per Grillo+lettera.** Deve valere anche per il braille e per il canale dell'assistente, che oggi scavalcano `_command`.
2. **Un comando per la parola corrente e uno per il carattere corrente.**
3. **Una funzione di spelling.** Deve dividere il testo in grafemi, dire "spazio" invece di perderlo, leggere le cifre una per una, dire sempre i simboli e mettere una pausa tra le lettere senza passare dal dizionario di pronuncia.
4. **Un alfabeto fonetico italiano e uno inglese,** da aggiungere ai `LanguageProfile` (languages/__init__.py:22) accanto a `_LETTERS`.
5. **Un annuncio delle maiuscole configurabile,** con una via diversa dal tono finché i motori non lo supportano.
6. **Nomi per le lettere accentate e per i simboli più comuni,** perché oggi passano grezzi al sintetizzatore.
7. **Il rifiuto dei campi password, un limite di lunghezza e un'impostazione per il tempo della ripetizione.**

Restano due problemi minori. "Asterisco" non è tradotto (reader.py:1092). Le emoji non hanno nomi: i nomi Unicode inclusi in Python sono in inglese, quindi per i nomi italiani servirebbero dati esterni come CLDR.

## Approcci possibili

### A. Pressioni ripetute sui comandi esistenti più Grillo+K (modello NVDA/JAWS)

La regola 1×/2×/3× si applica a riga (L), selezione (Shift+S), focus (Tab), oggetto (Shift+O) e titolo (T). Grillo+K diventa la parola corrente, con 1× parola, 2× compitata e 3× fonetica. Il carattere corrente va su un'altra lettera libera, con 1× carattere, 2× fonetico e 3× codice. Il contatore conta per **metodo** e non per tasto, come NVDA, così L e Freccia su si sommano. Va messo in un aiutante comune, chiamato da `_command` (reader.py:1393), da `_bar_action` (reader.py:812) e dal canale (reader.py:1601), usando `perf_counter` e un tempo letto dalle impostazioni. Siccome `_command` chiama i metodi senza argomenti, il metodo può leggere il conteggio dall'aiutante: non serve cambiare la firma di decine di comandi.

Il vantaggio principale è che chi arriva da NVDA o JAWS non deve imparare nulla. Usa una sola lettera libera, e la seconda pressione interrompe già da sola la prima grazie a `voice.silence()`. Gli svantaggi sono quattro. Ogni pressione aspetta e poi parla, quindi la terza pressione fa sentire un pezzo della prima e della seconda: è lo stesso comportamento di NVDA, accettato dagli utenti. È scomoda per chi ha difficoltà motorie, quindi il tempo deve essere configurabile da subito. Chi rimappa i tasti in keys.json deve sapere che il conteggio segue il metodo. Infine i test di guida e di categoria vanno aggiornati: i comandi esistenti hanno una spiegazione nuova in `_explanations()` (154-227) e nei due file docs.

I punti di codice toccati sono `commands.py:65-118`, `_categories()`, `_explanations()`, `Reader._command` (reader.py:1393), `_bar_action` (reader.py:812), il canale (reader.py:1601), i metodi `read_line`, `read_selection`, `read_focus`, `object_current` e `read_title`, un modulo di spelling nuovo, i profili in languages/{en,it}.py, una riga in `_schema()` (settings.py:227), il catalogo grillo.po e i test in tests/test_commands_windows.py.

### B. Comandi di spelling dedicati, senza pressioni ripetute

Ogni oggetto da compitare ha il suo tasto: per esempio Grillo+Shift+L compita la riga, Grillo+K la parola, Grillo+Shift+A la selezione, Grillo+Shift+Tab l'elemento. La fonetica si attiva con un'opzione o con un interruttore su un altro tasto libero. È lo schema "legacy" del Narratore, che usa Narratore+S per l'elemento compitato.

Il vantaggio è che è **la soluzione più accessibile per chi ha difficoltà motorie**: non c'è nessun tempo da rispettare. È anche la più semplice da realizzare, perché non serve un contatore e ogni comando ha una sola funzione, facile da spiegare e da mappare in braille. Gli svantaggi sono tre. Consuma le scorciatoie libere: Shift+L, Shift+A e Shift+Tab si esaurirebbero subito. Si allontana dall'abitudine "premi di nuovo" che Grillo dichiara di prendere da NVDA. E la fonetica diventa un'impostazione globale oppure richiede altri tasti ancora.

I punti di codice toccati sono gli stessi di A, ma senza contatore. Servono più righe in `commands.py:65-118` e più voci di guida.

### C. Un "compitatore" centrale con spelling dell'ultima frase e fonetica ritardata

Il nucleo è quello di A o B. In più lo `Speaker` ricorda l'ultima frase pronunciata e un tasto libero, per esempio Grillo+X, la compita, con 2× in fonetico. A questo si aggiunge un'opzione "fonetica ritardata" sul movimento a caratteri: il carattere subito e la parola fonetica dopo un intervallo regolabile, cancellata da qualunque altro parlato.

Questa variante copre l'unico bisogno che nessun lettore principale soddisfa senza add-on, cioè compitare ciò che si è appena sentito: un messaggio dell'assistente, un codice letto in un avviso. Migliora anche NVDA, che ha l'intervallo fisso a 1 s. Ha però tre costi. Bisogna decidere che cos'è "l'ultima frase", perché eco dei tasti e annunci brevi la sovrascriverebbero. La fonetica ritardata richiede un timer annullabile nel thread del lettore. Ed è più lavoro: è un'aggiunta, non un'alternativa al nucleo.

I punti di codice toccati sono `Speaker.say` (speech.py:165) per memorizzare l'ultima frase, `_cursor` (reader.py:645-687) per la fonetica ritardata, `apply_setting` (reader.py:2042) e due righe in `_schema()`.

| | A. Pressioni ripetute | B. Tasti dedicati | C. Compitatore + ultima frase |
|---|---|---|---|
| Familiarità per utenti NVDA/JAWS | alta | bassa | dipende dal nucleo |
| Accessibilità motoria | buona solo con tempo configurabile | ottima | come il nucleo |
| Tasti liberi consumati | 1-2 | 4 o più | 1 in più |
| Complessità | media (contatore comune) | bassa | alta |

## Raccomandazione

La strada consigliata è **A come nucleo**, con le parti di B che servono all'accessibilità motoria. Lo **spelling dell'ultima frase (C)** viene in una seconda fase.

Per i tasti, Grillo+K diventa la parola corrente, come BlocMaiusc+K in JAWS e Narratore+K. La doppia e tripla pressione si aggiungono a L/Su, Shift+S, Tab, Shift+O e T. Per il carattere corrente va scelta una lettera libera (vedi le domande aperte). Il tempo della ripetizione parte da 500 ms ed è regolabile nella categoria "tastiera". In più va previsto un interruttore "compita alla prima pressione", che di fatto realizza l'approccio B senza consumare tasti. Lo spelling va esposto anche come `command:` in braille_keys.json. Non serve un'assegnazione predefinita sul display, perché in braille si compita leggendo le celle.

Per la voce, ogni lettera è un frammento separato con `raw=True` e `written=True`, così non passa dal dizionario di pronuncia e sfrutta la cache dei pezzi corti e la pre-sintesi già fatta per a-z e 0-9 (reader.py:343-345). Il testo viene diviso in grafemi. Gli spazi si dicono "spazio", le cifre una per una, i simboli sempre, indipendentemente da qualunque futuro livello di punteggiatura. Le lettere accentate hanno un nome proprio ("e accento grave", "e accento acuto"), perché in italiano è ed é cambiano il significato. Le emoji si leggono col nome se disponibile, altrimenti come "emoji". C'è un limite di lunghezza, per esempio 512 caratteri come la selezione in NVDA, oltre il quale si legge normalmente. I campi password vengono rifiutati.

Per le maiuscole, il predefinito è la parola **dopo** la lettera ("A maiuscola"), perché è l'uso parlato italiano e il caso già previsto da NVDA per il francese. Resta separata dalla lettera, così non si ripete il bug #11948. Il bip è un'opzione e si suona come effetto audio, quindi non dipende dal motore. Il tono va lasciato fuori dalla prima versione. Più avanti si può ottenere in tre modi, nessuno immediato: attivando l'XML di SAPI al posto di `_NON_XML`, usando SSML con OneCore, oppure con un'elaborazione dell'audio di Piper. Ognuna è una modifica ai motori da provare voce per voce.

Per la fonetica, va usata la **lingua della voce di Grillo**, in modo esplicito. In italiano conviene l'alfabeto tradizionale: Ancona, Bologna, Como, Domodossola, Empoli, Firenze, Genova, Hotel, Imola, i lunga, cappa, Livorno, Milano, Napoli, Otranto, Palermo, Quarto, Roma, Savona, Torino, Udine, Venezia, doppia vu, ics, ipsilon, Zara. In inglese si usa NATO. Le lettere senza voce fonetica ripiegano sul nome della lettera in `_LETTERS`, mai sull'inglese.

L'ordine di lavoro suggerito è questo: prima il modulo di spelling e i dati per lingua; poi il contatore comune e Grillo+K; poi la ripetizione sui comandi esistenti; infine le opzioni per maiuscole e tempo. Lo spelling dell'ultima frase e la fonetica ritardata vengono in una seconda fase.

## Domande aperte e cose da verificare

**Cose che la ricerca non ha potuto confermare:**

- Le parole fonetiche italiane di JAWS: le pagine di Freedom Scientific erano bloccate e la guida dei tasti è del 2018. Non sono confermate nemmeno la tripla pressione del carattere (codice ASCII o esadecimale) e la doppia pressione su titolo, prompt e selezione.
- Come il Narratore compita le emoji e quale alfabeto fonetico usa in italiano. Non è confermato neanche che Narratore+I premuto due volte compiti la riga.
- Le opzioni attuali di iOS 26 per fonetica e maiuscole, e se TalkBack abbia un annuncio delle maiuscole.
- Se "Hotel" e "York" siano davvero diffusi nell'uso italiano: Wikipedia riporta "acca" e "ipsilon".
- La stringa italiana esatta che NVDA usa per "cap": il file .po riporta ancora "cap %s" invariato.

**Domande di progetto:**

- Quale lettera libera dare al carattere corrente, scegliendo tra I, J, M, P, W, X, Y, Z (C converrebbe tenerla per una futura lettura degli appunti, come NVDA+C)?
- Il conteggio deve seguire il metodo anche quando l'utente lo rimappa su due tasti diversi?
- Va offerta un'opzione per scegliere tra l'alfabeto tradizionale e quello di NVDA?
- Che cosa conta come "ultima frase" per l'approccio C?
- Le emoji vanno lette in inglese (nomi Unicode) o servono dati CLDR in italiano?

**Da provare sul PC Windows (Reborn), con i tasti veri e il lettore in primo piano:**

- Come Piper, SAPI5 e OneCore italiani pronunciano le lettere singole. "a", "e", "o" e "i" rischiano di essere lette come parole o congiunzioni; vanno controllate anche "h", "è"/"é" e le città sdrucciole (Udine, Otranto, Imola, Empoli, Napoli).
- Se la pausa tra un frammento e l'altro è sufficiente e se la cache dei pezzi corti regge una riga lunga.
- Se 500 ms bastano con Insert e con BlocMaiusc come tasto Grillo, e come si comporta il filtro della ripetizione automatica (keys.py:227, 241) durante le pressioni rapide.
- Se `text_at_cursor` con WORD restituisce la parola giusta in Blocco note, Word, LibreOffice, Chrome ed Edge, e quanto ritarda il bip rispetto alla voce.
- Se la selezione oltre il limite di 2000 caratteri per intervallo viene tagliata in modo leggibile.
- Come si comportano `web.Page` e gli elementi OCR, che non passano da UIA.

## Fonti

- NVDA, codice sorgente: [globalCommands.py](https://github.com/nvaccess/nvda/blob/master/source/globalCommands.py), [speech.py](https://github.com/nvaccess/nvda/blob/master/source/speech/speech.py), [scriptHandler.py](https://github.com/nvaccess/nvda/blob/master/source/scriptHandler.py), [configSpec.py](https://github.com/nvaccess/nvda/blob/master/source/config/configSpec.py), [characterProcessing.py](https://github.com/nvaccess/nvda/blob/master/source/characterProcessing.py), [it characterDescriptions.dic](https://github.com/nvaccess/nvda/blob/master/source/locale/it/characterDescriptions.dic), [it symbols.dic](https://github.com/nvaccess/nvda/blob/master/source/locale/it/symbols.dic), [changes.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/changes.md)
- NVDA, documentazione e community: [User Guide 2026.3.2](https://download.nvaccess.org/documentation/userGuide.html), [NV Access In-Process 11/08/2022](https://www.nvaccess.org/post/in-process-11th-august-2022), [nvda-users: accento acuto](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/Rjcem48QogA), [nvda-users: maiuscole](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/Rk5L1TPadfc), [Speech History](https://addons.nvda-project.org/addons/speech_history.it.html), [charInfo](https://addons.nvda-project.org/addons/charInfo.it.html)
- NVDA, issue e PR: [PR #12049](https://github.com/nvaccess/nvda/pull/12049), [PR #11977](https://github.com/nvaccess/nvda/pull/11977), [PR #20831](https://github.com/nvaccess/nvda/pull/20831), [#9286](https://github.com/nvaccess/nvda/issues/9286), [#15301](https://github.com/nvaccess/nvda/issues/15301), [#16332](https://github.com/nvaccess/nvda/issues/16332), [#7439](https://github.com/nvaccess/nvda/issues/7439), [#13967](https://github.com/nvaccess/nvda/issues/13967), [#6811](https://github.com/nvaccess/nvda/issues/6811), [#10940](https://github.com/nvaccess/nvda/issues/10940)
- JAWS: [FS Keystrokes PDF](https://www.freedomscientific.com/Content/Documents/Manuals/JAWS/Keystrokes.pdf), [FS lesson 8.7 Braille Study Mode](https://support.freedomscientific.com/teachers/lessons/8.7_BrailleStudyMode.htm), [SAST: maiuscole a parole o suono](https://sastltd.zohodesk.eu/portal/en/kb/articles/configure-jaws-to-play-sound-or-speak-a-word-to-indicate-uppercase-characters), [SAST: tono delle maiuscole](https://sastltd.zohodesk.eu/portal/en/kb/articles/jaws-change-or-increase-uppercase-pitch-announcement), [Perkins: Phonetic Announcement](https://www.perkins.org/technology/blog/jaws-topics-phonetic-announcement), [Speechify IT](https://speechify.com/it/blog/how-to-use-jaws/)
- Narratore: [Microsoft, Appendice B](https://support.microsoft.com/en-us/windows/appendix-b-narrator-keyboard-commands-and-touch-gestures-8bdab3f4-b3e9-4554-7f28-8b15bd37410a), [Microsoft, Capitolo 4](https://support.microsoft.com/en-us/help/22799), [GeekRewind](https://geekrewind.com/enable-or-disable-the-narrators-phonetic-reading-when-reading-by-character-in-windows-11/), [Winaero](https://winaero.com/change-how-narrator-reads-capitalized-text-in-windows-10)
- VoiceOver: [Apple, comandi testo Mac](https://support.apple.com/guide/voiceover/cpvokys06/mac), [Apple, Verbosità Testo](https://support.apple.com/guide/voiceover/cpvouverbtext/mac), [Apple, tastiera iOS 14](https://support.apple.com/en-md/guide/iphone/use-the-onscreen-keyboard-iph3e2e3d1d/14.0/ios), [Apple 118665 braille](https://support.apple.com/en-asia/118665), [AppleVis: tono voci Nuance](https://applevis.com/bugs/mac/pitch-changes-nuance-voices-are-extreme), [AppleVis: fonetica sul web](https://applevis.com/bugs/mac/phonetics-are-not-used-when-reviewing-text-webpages)
- TalkBack: [Google, scorciatoie da tastiera](https://support.google.com/accessibility/android/answer/6110948?hl=en), [Google, menu e controlli di lettura](https://support.google.com/accessibility/android/answer/6007066?hl=en), [Google, braille](https://support.google.com/accessibility/android/answer/3535886?hl=en-GB)
- Alfabeto e utenti: [Wikipedia IT, Alfabeto telefonico](https://it.wikipedia.org/wiki/Alfabeto_telefonico), [ICAO aviation abc](https://applications.icao.int/postalhistory/aviation_abc.pdf), [Ponticello et al., arXiv 2510.13538](https://arxiv.org/html/2510.13538v1), [Access-ability, OTP](https://buttondown.com/access-ability/archive/locked-out-why-otp-and-2fa-often-fail-users-with), [AppleVis, spazi tra lettere](https://www.applevis.com/comment/90673)
- Grillo: audit del codice (riferimenti file:riga nel testo), ramo `claude/ricerca-spelling-72d555`
