# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Italiano. I dati sono quelli di prima, spostati qui così come erano: la grammatica e gli esempi dei
comandi detti e le parole neutre da grillo/route.py, le parole della scelta locale da grillo/choice.py,
il sì e il no da grillo/settings.py, voci e tabella braille dalle predefinite delle impostazioni.
Le misure (tools/bench_route.py) valgono per questi dati: cambiandoli si rifà il banco."""

from . import FileNameWords, LanguageProfile

# frase intera (dopo la pulizia) -> metodo del lettore (lettore.COMANDI)
_PHRASES = {
    "leggi il titolo|che finestra e|in che finestra sono|titolo della finestra": "leggi_titolo",
    "dove sono|dove mi trovo": "dove_sono",
    "che ore sono|che ora e|dimmi l ora|che giorno e oggi|che giorno e": "leggi_ora",
    "leggi la finestra|leggi tutta la finestra|leggi tutto": "leggi_finestra",
    "leggi da qui|continua a leggere|leggi da qui in poi": "leggi_da_qui",
    "leggi la selezione|cosa ho selezionato|che cosa ho selezionato": "leggi_selezione",
    "leggi la barra di stato|barra di stato": "leggi_stato",
    "leggi la riga|che riga e": "leggi_riga",
    "descrivi la schermata|descrivi lo schermo|cosa c e sullo schermo|che cosa c e sullo schermo": "descrivi_schermata",
    "riassumi|riassumi la pagina|riassumi la schermata|fammi un riassunto": "riassumi",
    "parla piu veloce|piu veloce|voce piu veloce": "piu_veloce",
    "parla piu lento|parla piu piano|piu lento|voce piu lenta": "piu_lento",
    # Non «alza il volume»: di solito si intende quello del PC, che è un compito dell'assistente.
    "parla piu forte|voce piu forte|alza la voce": "piu_forte",
    "voce piu bassa|abbassa la voce": "piu_piano",
    "ripeti|ripeti la risposta|cosa hai detto": "ripeti_risposta",
}

# Parole che non dicono di che cosa si parla: articoli, domande, cortesia, «leggi» e «dimmi».
NEUTRAL = frozenset("""il lo la i gli le l un uno una di a da in con su per tra fra del dello della dei degli delle al
allo alla ai agli alle dal dalla dai nel nello nella nei sul sullo sulla e o ma che chi cosa come dove quale quali
qual quanto quanta mi ti ci si me te ne sono sei ho hai ha c po pure adesso ora ancora gia bene poco favore grazie
puoi potresti sai saresti riesci dirmi dimmi dici vorrei voglio fammi fai questo questa questi queste quello quella
qui qua ehm allora ok okay grillo scusa senti ehi non piu molto tanto troppo tutto tutta leggi leggimi rileggi
leggere scritto dice dicono cos com""".split())
# Verbi che chiedono di fare qualcosa: una frase che li contiene è per l'assistente, a meno che il
# comando li usi nei suoi esempi («vai avanti a leggere»).
ACTIONS = frozenset("""seleziona copia incolla apri chiudi scrivi manda invia cerca clicca premi salva stampa elimina
cancella crea metti imposta registra traduci compila cambia vai torna aggiorna installa spegni accendi attiva
disattiva blocca condividi inoltra rispondi scarica rinomina fissa ricordami rifai annulla""".split())

# Esempi per comando, detti come li direbbe una persona (Whisper scrive senza punteggiatura sicura).
# Le richieste per l'assistente sono tante e varie apposta: sono loro a tenere stretto il campo.
EXAMPLES: dict[str, list[str]] = {
    "leggi_titolo": ["leggi il titolo", "che finestra è", "in che finestra sono", "titolo della finestra",
                     "come si chiama questa finestra", "dimmi il titolo", "che programma ho davanti",
                     "leggimi il titolo della finestra", "qual è la finestra aperta adesso"],
    "dove_sono": ["dove sono", "dove mi trovo", "dove sono adesso", "dimmi dove sono", "su cosa sono",
                  "dove ho il focus", "su che elemento sono", "in che punto sono"],
    "leggi_ora": ["che ore sono", "che ora è", "dimmi l'ora", "che giorno è oggi", "che giorno è",
                  "mi dici l'ora", "che data è oggi", "quanti ne abbiamo oggi", "dimmi la data di oggi"],
    "leggi_finestra": ["leggi la finestra", "leggi tutta la finestra", "leggi tutto",
                       "leggimi tutto quello che c'è nella finestra", "cosa c'è scritto nella finestra",
                       "leggi tutto il contenuto della finestra"],
    "leggi_da_qui": ["leggi da qui", "continua a leggere", "leggi da qui in poi", "vai avanti a leggere",
                     "leggi il resto", "prosegui la lettura", "leggi dal punto dove sono"],
    "leggi_selezione": ["leggi la selezione", "cosa ho selezionato", "che cosa ho selezionato",
                        "leggimi il testo selezionato", "cosa è evidenziato", "dimmi cosa ho selezionato"],
    "leggi_stato": ["leggi la barra di stato", "barra di stato", "cosa dice la barra di stato",
                    "leggimi la barra di stato in basso"],
    "leggi_riga": ["leggi la riga", "che riga è", "leggimi la riga corrente", "cosa c'è su questa riga",
                   "leggi la riga dove sono"],
    "descrivi_schermata": ["descrivi la schermata", "descrivi lo schermo", "cosa c'è sullo schermo",
                           "che cosa c'è sullo schermo", "com'è fatta questa finestra", "descrivimi cosa vedi",
                           "che cosa si vede sullo schermo"],
    "riassumi": ["riassumi", "riassumi la pagina", "riassumi la schermata", "fammi un riassunto",
                 "di cosa parla questa pagina", "in breve cosa dice questa pagina", "riassumimi il testo sullo schermo"],
    "piu_veloce": ["parla più veloce", "più veloce", "voce più veloce", "accelera la voce", "parla più in fretta"],
    "piu_lento": ["parla più lento", "più lento", "voce più lenta", "rallenta la voce", "parla più lentamente"],
    "piu_forte": ["parla più forte", "voce più forte", "alza la voce", "non ti sento bene, parla più forte"],
    "piu_piano": ["voce più bassa", "abbassa la voce", "parla a voce più bassa", "parla più sottovoce"],
    "ripeti_risposta": ["ripeti", "ripeti la risposta", "cosa hai detto", "puoi ripetere", "ridimmi la risposta",
                        "non ho capito, ripeti"],
}
BRAIN: list[str] = [
    "apri il blocco note", "apri word", "apri google chrome", "chiudi excel", "chiudi questa finestra",
    "apri la finestra delle impostazioni", "apri la cartella documenti", "crea un nuovo documento",
    "salva il file", "stampa questo documento", "rinomina il file", "cerca il file preventivo",
    "dove ho salvato il file", "dove sono i miei file", "dove si trova milano", "dove si trova la stazione",
    "scrivi una mail a mario", "leggi la mail di mario", "leggi l'ultima mail", "leggimi le mail di oggi",
    "rispondi a mario che arrivo", "inoltra questa mail a giulia", "elimina la mail", "scarica l'allegato",
    "quante mail non lette ho", "riassumi la mail di paolo", "fammi un riassunto delle mail di oggi",
    "riassumi il documento e mandalo a paolo", "manda un messaggio su teams a paolo",
    "leggi l'ultimo messaggio di teams", "cosa ho in calendario oggi", "fissa una riunione domani alle dieci",
    "che tempo fa domani", "che ore sono a new york", "che giorno è pasqua quest'anno",
    "a che ora parte il treno per roma", "imposta un timer di cinque minuti", "ricordami di chiamare luca",
    "alza il volume", "abbassa il volume", "alza il volume della musica", "metti in pausa la musica",
    "abbassa la luminosità", "spegni il computer", "blocca il pc", "attiva il bluetooth",
    "copia questo testo", "incolla", "seleziona tutto", "copia la selezione", "scrivi ciao a tutti",
    "clicca su invia", "premi il pulsante salva", "vai alla pagina successiva", "torna indietro",
    "aggiorna la pagina", "cerca su internet le ricette di pasta", "traduci questa frase in inglese",
    "che cos'è la fotosintesi", "quanto fa ventiquattro per diciassette", "chi ha scritto i promessi sposi",
    "registra due ore su gestionale", "apri il ticket 4512", "leggi il ticket 4512",
    "compila il modulo con i miei dati", "metti in grassetto il titolo", "cambia il titolo del documento",
    "leggi tutto il documento di mario", "descrivi la foto che mi ha mandato giulia",
    "cosa c'è nel file preventivo", "scrivi nella barra di ricerca meteo", "cerca la riga con il totale",
    "rifai l'ultima operazione", "annulla", "raccontami una barzelletta", "come stai", "grazie mille",
    "va bene", "sì procedi", "no lascia stare", "ascolta", "mandami la schermata", "condividi lo schermo",
    "apri il pannello di controllo", "installa un programma", "chiudi tutte le finestre",
    "leggi la pagina di wikipedia sulla luna", "vai sul sito della banca", "apri youtube",
]

# La scelta locale del controllo (scelta.py).
# Parole che non dicono quale controllo: articoli, preposizioni, congiunzioni.
_EMPTY = frozenset("""il lo la i gli le l un uno una di a da in con su per tra fra del dello della dei degli delle
al allo alla ai agli alle dal dallo dalla dai dagli dalle nel nello nella nei negli nelle sul sullo sulla sui sugli
sulle e ed o od ma che chi cui mi ti ci si me te ne se poi anche solo quale quali questo questa questi queste quello
quella quelli quelle mio mia miei mie suo sua tuo tua dove come quando cosa qualcosa va bene non piu""".split())
# Tipi di controllo e verbi generici: non servono e non bastano (li hanno in tanti).
_TYPES_AND_VERBS = frozenset("""pulsante pulsanti bottone tasto tasti voce voci campo casella caselle scheda schede menu
tendina link collegamento opzione opzioni icona elemento controllo riquadro scritta sezione finestra elenco lista barra
riga pannello area zona parte apri aprire clicca cliccare premi premere usa usare seleziona selezionare scegli
scegliere vai andare passa passare entra entrare torna tornare mostra mostrare vedi vedere trova trovare scrivi scrivere
inserisci inserire chiedi chiedere fai fare metti mettere avvia avviare serve bisogna""".split())
# Oggetti generici: non servono e non bastano.
_OBJECTS = frozenset("""mail email posta messaggio messaggi documento documenti file pagina testo chat conversazione
programma app applicazione cartella sito""".split())

# Nomi di file detti bene (nomi_file.py): dati spostati da lì così come erano.
# Estensioni comuni e come dirle. Solo dopo un punto: molte sono anche parole («app», «log», «go»).
# «com» manca apposta, perché è la fine degli indirizzi web.
_EXTENSIONS = {
    # documenti
    "pdf": "pi di effe", "doc": "doc", "docx": "doc ics", "dot": "dot", "dotx": "dot ics",
    "odt": "o di ti", "ods": "o di esse", "odp": "o di pi", "odg": "o di gi", "rtf": "erre ti effe",
    "txt": "ti ics ti", "md": "emme di", "epub": "i pab", "mobi": "mobi", "pages": "peigis",
    "xls": "ics elle esse", "xlsx": "ics elle esse ics", "xlsm": "ics elle esse emme", "csv": "ci esse vu",
    "ppt": "pi pi ti", "pptx": "pi pi ti ics", "pps": "pi pi esse", "ppsx": "pi pi esse ics",
    "p7m": "pi sette emme", "p7s": "pi sette esse", "xml": "ics emme elle", "json": "geison",
    "yaml": "iamel", "yml": "iamel", "toml": "tomel", "ini": "ini", "cfg": "config", "conf": "conf",
    "log": "log", "srt": "esse erre ti",
    # posta e contatti
    "eml": "e emme elle", "msg": "emme esse gi", "pst": "pi esse ti", "ics": "i ci esse",
    "vcf": "vu ci effe",
    # immagini
    "jpg": "gei peg", "jpeg": "gei peg", "png": "pi enne gi", "gif": "gif", "bmp": "bi emme pi",
    "tif": "tiff", "tiff": "tiff", "svg": "esse vu gi", "webp": "web pi", "heic": "eic",
    "ico": "icona", "psd": "pi esse di", "raw": "rou", "dng": "di enne gi",
    # audio e video
    "mp3": "emme pi tre", "mp4": "emme pi quattro", "m4a": "emme quattro a", "wav": "uav",
    "flac": "flac", "ogg": "ogg", "aac": "a a ci", "wma": "vu emme a", "opus": "opus",
    "avi": "avi", "mkv": "emme cappa vu", "mov": "mov", "wmv": "vu emme vu", "webm": "web emme",
    "m4v": "emme quattro vu",
    # archivi e immagini disco
    "zip": "zip", "rar": "rar", "7z": "sette zeta", "tar": "tar", "gz": "gi zeta", "tgz": "ti gi zeta",
    "bz2": "bi zeta due", "xz": "ics zeta", "iso": "iso", "img": "i emme gi", "dmg": "di emme gi",
    "cab": "cab",
    # programmi e sistema
    "exe": "e ics e", "msi": "emme esse i", "msix": "emme esse i ics", "appx": "app ics",
    "dll": "di elle elle", "sys": "sis", "bat": "bat", "cmd": "ci emme di", "ps1": "pi esse uno",
    "vbs": "vu bi esse", "reg": "reg", "lnk": "collegamento", "url": "u erre elle", "apk": "a pi cappa",
    "jar": "giar", "deb": "deb", "rpm": "erre pi emme", "bak": "bak", "tmp": "temp", "old": "old",
    # codice
    "py": "pai", "pyw": "pai vu", "ipynb": "i pai enne bi", "js": "gei esse", "mjs": "emme gei esse",
    "ts": "ti esse", "tsx": "ti esse ics", "jsx": "gei esse ics", "html": "acca ti emme elle",
    "htm": "acca ti emme", "css": "ci esse esse", "php": "pi acca pi", "java": "giava",
    "class": "class", "c": "ci", "h": "acca", "cpp": "ci pi pi", "hpp": "acca pi pi", "cs": "ci esse",
    "rs": "erre esse", "rb": "erre bi", "sh": "esse acca", "lua": "lua", "sql": "esse cu elle",
    "db": "di bi", "sqlite": "esse cu lait", "mdb": "emme di bi", "accdb": "a ci ci di bi",
    "onnx": "o enne enne ics",
    # caratteri
    "ttf": "ti ti effe", "otf": "o ti effe", "woff": "uof", "woff2": "uof due",
}

_LETTERS = {
    "a": "a", "b": "bi", "c": "ci", "d": "di", "e": "e", "f": "effe", "g": "gi", "h": "acca", "i": "i",
    "j": "i lunga", "k": "cappa", "l": "elle", "m": "emme", "n": "enne", "o": "o", "p": "pi", "q": "cu",
    "r": "erre", "s": "esse", "t": "ti", "u": "u", "v": "vu", "w": "doppia vu", "x": "ics", "y": "ipsilon",
    "z": "zeta",
}
_MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
         "ottobre", "novembre", "dicembre")

_FILE_NAMES = FileNameWords(
    extensions=_EXTENSIONS,
    letters=_LETTERS,
    months=_MONTHS,
    vowels=frozenset("aeiouyàèéìíòóùú"),
    dot="punto",
    version="versione {number}",
    date="{day} {month} {year}",
    time="ore {hour} e {minute}",
    seconds=" e {second}",
)

PROFILE = LanguageProfile(
    code="it",
    whisper="it",
    phonemizer="it",
    sapi_lcid="410",
    piper_voice="it_IT-paola-medium",
    kokoro_voices=("if_sara", "im_nicola"),
    braille_table="it-it-comp6",
    ocr_language="it-IT",
    time_locales=("it_IT.UTF-8", "Italian_Italy.1252", "it-IT"),
    llm_language_name="Italian",
    respell_english_words=True,  # «account» detto «accàunt» da una voce italiana
    command_phrases=_PHRASES,
    command_examples=EXAMPLES,
    assistant_examples=BRAIN,
    stopwords=NEUTRAL,
    action_verbs=ACTIONS,
    fillers=("ehi", "ehm", "allora", "senti", "scusa", "ok", "okay", "grillo", "per favore"),
    trailing_fillers=("per favore", "grazie", "grillo"),
    stem_length=5,  # lettere che contano per dire che una parola c'è negli esempi («lentamente» e «lento» no)
    # Il sì e il no scritti nel file delle impostazioni (con quelli di en.py e 1/0).
    yes_words=frozenset({"si", "sì", "vero"}),
    no_words=frozenset({"no", "falso"}),
    multi_step_words=("poi", "dopo", "quindi", "infine", "successivamente", "alla fine"),
    control_stopwords=_EMPTY,
    control_generic=_TYPES_AND_VERBS | _OBJECTS,
    file_names=_FILE_NAMES,
)
