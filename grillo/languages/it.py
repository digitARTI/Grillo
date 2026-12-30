# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Italian. The data are the earlier ones, moved here as they were: the grammar and the examples of the
spoken commands and the neutral words from grillo/route.py, the words of the local choice from grillo/choice.py,
the yes and no from grillo/settings.py, voices and braille table from the settings defaults.
The measures (tools/bench_route.py) hold for these data: changing them means running the bench again."""

from . import ClaimWords, DateWords, FileNameWords, LanguageProfile

# the whole phrase (after cleaning) -> reader method (reader.COMMANDS)
_PHRASES = {
    "leggi il titolo|che finestra e|in che finestra sono|titolo della finestra": "read_title",
    "dove sono|dove mi trovo": "where_am_i",
    "che ore sono|che ora e|dimmi l ora|che giorno e oggi|che giorno e": "read_time",
    "leggi la finestra|leggi tutta la finestra|leggi tutto": "read_window",
    "leggi da qui|continua a leggere|leggi da qui in poi": "read_from_here",
    "leggi la selezione|cosa ho selezionato|che cosa ho selezionato": "read_selection",
    "leggi la barra di stato|barra di stato": "read_status_bar",
    "leggi la riga|che riga e": "read_line",
    "descrivi la schermata|descrivi lo schermo|cosa c e sullo schermo|che cosa c e sullo schermo": "describe_screen",
    "riassumi|riassumi la pagina|riassumi la schermata|fammi un riassunto": "summarize",
    "parla piu veloce|piu veloce|voce piu veloce": "faster",
    "parla piu lento|parla piu piano|piu lento|voce piu lenta": "slower",
    # Not «alza il volume» ("raise the volume"): people usually mean the PC's volume, which is a job for the assistant.
    "parla piu forte|voce piu forte|alza la voce": "louder",
    "voce piu bassa|abbassa la voce": "quieter",
    "ripeti|ripeti la risposta|cosa hai detto": "repeat_answer",
}

# Words that do not say what the phrase is about: articles, questions, courtesy, «leggi» ("read") and «dimmi» ("tell me").
NEUTRAL = frozenset("""il lo la i gli le l un uno una di a da in con su per tra fra del dello della dei degli delle al
allo alla ai agli alle dal dalla dai nel nello nella nei sul sullo sulla e o ma che chi cosa come dove quale quali
qual quanto quanta mi ti ci si me te ne sono sei ho hai ha c po pure adesso ora ancora gia bene poco favore grazie
puoi potresti sai saresti riesci dirmi dimmi dici vorrei voglio fammi fai questo questa questi queste quello quella
qui qua ehm allora ok okay grillo scusa senti ehi non piu molto tanto troppo tutto tutta leggi leggimi rileggi
leggere scritto dice dicono cos com""".split())
# Verbs asking to do something: a phrase that contains them is for the assistant, unless the
# command uses them in its examples («vai avanti a leggere», "go on reading").
ACTIONS = frozenset("""seleziona copia incolla apri chiudi scrivi manda invia cerca clicca premi salva stampa elimina
cancella crea metti imposta registra traduci compila cambia vai torna aggiorna installa spegni accendi attiva
disattiva blocca condividi inoltra rispondi scarica rinomina fissa ricordami rifai annulla""".split())

# Examples per command, said the way a person would say them (Whisper's punctuation is not reliable).
# The requests for the assistant are many and varied on purpose: they are what keeps the field narrow.
EXAMPLES: dict[str, list[str]] = {
    "read_title": ["leggi il titolo", "che finestra è", "in che finestra sono", "titolo della finestra",
                     "come si chiama questa finestra", "dimmi il titolo", "che programma ho davanti",
                     "leggimi il titolo della finestra", "qual è la finestra aperta adesso"],
    "where_am_i": ["dove sono", "dove mi trovo", "dove sono adesso", "dimmi dove sono", "su cosa sono",
                  "dove ho il focus", "su che elemento sono", "in che punto sono"],
    "read_time": ["che ore sono", "che ora è", "dimmi l'ora", "che giorno è oggi", "che giorno è",
                  "mi dici l'ora", "che data è oggi", "quanti ne abbiamo oggi", "dimmi la data di oggi"],
    "read_window": ["leggi la finestra", "leggi tutta la finestra", "leggi tutto",
                       "leggimi tutto quello che c'è nella finestra", "cosa c'è scritto nella finestra",
                       "leggi tutto il contenuto della finestra"],
    "read_from_here": ["leggi da qui", "continua a leggere", "leggi da qui in poi", "vai avanti a leggere",
                     "leggi il resto", "prosegui la lettura", "leggi dal punto dove sono"],
    "read_selection": ["leggi la selezione", "cosa ho selezionato", "che cosa ho selezionato",
                        "leggimi il testo selezionato", "cosa è evidenziato", "dimmi cosa ho selezionato"],
    "read_status_bar": ["leggi la barra di stato", "barra di stato", "cosa dice la barra di stato",
                    "leggimi la barra di stato in basso"],
    "read_line": ["leggi la riga", "che riga è", "leggimi la riga corrente", "cosa c'è su questa riga",
                   "leggi la riga dove sono"],
    "describe_screen": ["descrivi la schermata", "descrivi lo schermo", "cosa c'è sullo schermo",
                           "che cosa c'è sullo schermo", "com'è fatta questa finestra", "descrivimi cosa vedi",
                           "che cosa si vede sullo schermo"],
    "summarize": ["riassumi", "riassumi la pagina", "riassumi la schermata", "fammi un riassunto",
                 "di cosa parla questa pagina", "in breve cosa dice questa pagina", "riassumimi il testo sullo schermo"],
    "faster": ["parla più veloce", "più veloce", "voce più veloce", "accelera la voce", "parla più in fretta"],
    "slower": ["parla più lento", "più lento", "voce più lenta", "rallenta la voce", "parla più lentamente"],
    "louder": ["parla più forte", "voce più forte", "alza la voce", "non ti sento bene, parla più forte"],
    "quieter": ["voce più bassa", "abbassa la voce", "parla a voce più bassa", "parla più sottovoce"],
    "repeat_answer": ["ripeti", "ripeti la risposta", "cosa hai detto", "puoi ripetere", "ridimmi la risposta",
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

# The local choice of a control (choice.py).
# Words that do not say which control: articles, prepositions, conjunctions.
_EMPTY = frozenset("""il lo la i gli le l un uno una di a da in con su per tra fra del dello della dei degli delle
al allo alla ai agli alle dal dallo dalla dai dagli dalle nel nello nella nei negli nelle sul sullo sulla sui sugli
sulle e ed o od ma che chi cui mi ti ci si me te ne se poi anche solo quale quali questo questa questi queste quello
quella quelli quelle mio mia miei mie suo sua tuo tua dove come quando cosa qualcosa va bene non piu""".split())
# Control types and generic verbs: not needed and not enough (many have them).
_TYPES_AND_VERBS = frozenset("""pulsante pulsanti bottone tasto tasti voce voci campo casella caselle scheda schede menu
tendina link collegamento opzione opzioni icona elemento controllo riquadro scritta sezione finestra elenco lista barra
riga pannello area zona parte apri aprire clicca cliccare premi premere usa usare seleziona selezionare scegli
scegliere vai andare passa passare entra entrare torna tornare mostra mostrare vedi vedere trova trovare scrivi scrivere
inserisci inserire chiedi chiedere fai fare metti mettere avvia avviare serve bisogna""".split())
# Generic objects: not needed and not enough.
_OBJECTS = frozenset("""mail email posta messaggio messaggi documento documenti file pagina testo chat conversazione
programma app applicazione cartella sito""".split())

# File names said well (file_names.py): data moved from there as they were.
# Common extensions and how to say them. Only after a dot: many are also words («app», «log», «go»).
# «com» is missing on purpose, because it is the end of web addresses.
_EXTENSIONS = {
    # documents
    "pdf": "pi di effe", "doc": "doc", "docx": "doc ics", "dot": "dot", "dotx": "dot ics",
    "odt": "o di ti", "ods": "o di esse", "odp": "o di pi", "odg": "o di gi", "rtf": "erre ti effe",
    "txt": "ti ics ti", "md": "emme di", "epub": "i pab", "mobi": "mobi", "pages": "peigis",
    "xls": "ics elle esse", "xlsx": "ics elle esse ics", "xlsm": "ics elle esse emme", "csv": "ci esse vu",
    "ppt": "pi pi ti", "pptx": "pi pi ti ics", "pps": "pi pi esse", "ppsx": "pi pi esse ics",
    "p7m": "pi sette emme", "p7s": "pi sette esse", "xml": "ics emme elle", "json": "geison",
    "yaml": "iamel", "yml": "iamel", "toml": "tomel", "ini": "ini", "cfg": "config", "conf": "conf",
    "log": "log", "srt": "esse erre ti",
    # mail and contacts
    "eml": "e emme elle", "msg": "emme esse gi", "pst": "pi esse ti", "ics": "i ci esse",
    "vcf": "vu ci effe",
    # images
    "jpg": "gei peg", "jpeg": "gei peg", "png": "pi enne gi", "gif": "gif", "bmp": "bi emme pi",
    "tif": "tiff", "tiff": "tiff", "svg": "esse vu gi", "webp": "web pi", "heic": "eic",
    "ico": "icona", "psd": "pi esse di", "raw": "rou", "dng": "di enne gi",
    # audio and video
    "mp3": "emme pi tre", "mp4": "emme pi quattro", "m4a": "emme quattro a", "wav": "uav",
    "flac": "flac", "ogg": "ogg", "aac": "a a ci", "wma": "vu emme a", "opus": "opus",
    "avi": "avi", "mkv": "emme cappa vu", "mov": "mov", "wmv": "vu emme vu", "webm": "web emme",
    "m4v": "emme quattro vu",
    # archives and disk images
    "zip": "zip", "rar": "rar", "7z": "sette zeta", "tar": "tar", "gz": "gi zeta", "tgz": "ti gi zeta",
    "bz2": "bi zeta due", "xz": "ics zeta", "iso": "iso", "img": "i emme gi", "dmg": "di emme gi",
    "cab": "cab",
    # programs and system
    "exe": "e ics e", "msi": "emme esse i", "msix": "emme esse i ics", "appx": "app ics",
    "dll": "di elle elle", "sys": "sis", "bat": "bat", "cmd": "ci emme di", "ps1": "pi esse uno",
    "vbs": "vu bi esse", "reg": "reg", "lnk": "collegamento", "url": "u erre elle", "apk": "a pi cappa",
    "jar": "giar", "deb": "deb", "rpm": "erre pi emme", "bak": "bak", "tmp": "temp", "old": "old",
    # code
    "py": "pai", "pyw": "pai vu", "ipynb": "i pai enne bi", "js": "gei esse", "mjs": "emme gei esse",
    "ts": "ti esse", "tsx": "ti esse ics", "jsx": "gei esse ics", "html": "acca ti emme elle",
    "htm": "acca ti emme", "css": "ci esse esse", "php": "pi acca pi", "java": "giava",
    "class": "class", "c": "ci", "h": "acca", "cpp": "ci pi pi", "hpp": "acca pi pi", "cs": "ci esse",
    "rs": "erre esse", "rb": "erre bi", "sh": "esse acca", "lua": "lua", "sql": "esse cu elle",
    "db": "di bi", "sqlite": "esse cu lait", "mdb": "emme di bi", "accdb": "a ci ci di bi",
    "onnx": "o enne enne ics",
    # fonts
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
    digits=("zero", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove"),
)

_DATES = DateWords(
    order="dmy",
    months=_MONTHS,
    month_abbreviations={"gen": 1, "feb": 2, "mar": 3, "apr": 4, "mag": 5, "giu": 6, "lug": 7, "ago": 8, "set": 9,
                         "sett": 9, "ott": 10, "nov": 11, "dic": 12},
    weekdays=("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"),
    weekday_abbreviations={"lun": 0, "mar": 1, "mer": 2, "gio": 3, "ven": 4, "sab": 5, "dom": 6},
    date="{day} {month} {year}",
    date_no_year="{day} {month}",
    month_year="{month} {year}",
    first_day="primo",
    time="{hour} e {minute}",
    time_exact="{hour} in punto",
    seconds=" e {second} secondi",
    at=", ore ",
    time_words=("ore", "alle", "dalle", "le", "h", "entro le", "verso le", "fino alle"),
    until="alle",
    range="da {start} a {end}",
    am_pm=False,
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
    respell_english_words=True,  # «account» said «accàunt» by an Italian voice
    command_phrases=_PHRASES,
    command_examples=EXAMPLES,
    assistant_examples=BRAIN,
    stopwords=NEUTRAL,
    action_verbs=ACTIONS,
    fillers=("ehi", "ehm", "allora", "senti", "scusa", "ok", "okay", "grillo", "per favore"),
    trailing_fillers=("per favore", "grazie", "grillo"),
    conversation_end=("basta", "ho finito", "chiudi la conversazione", "fine conversazione", "a dopo"),
    conversation_stop=("fermati", "stop", "annulla", "lascia stare"),
    stem_length=5,  # letters that count for saying a word is in the examples («lentamente» and «lento» do not)
    # The yes and no written in the settings file (with those of en.py and 1/0).
    yes_words=frozenset({"si", "sì", "vero"}),
    no_words=frozenset({"no", "falso"}),
    multi_step_words=("poi", "dopo", "quindi", "infine", "successivamente", "alla fine"),
    control_stopwords=_EMPTY,
    control_generic=_TYPES_AND_VERBS | _OBJECTS,
    file_names=_FILE_NAMES,
    dates=_DATES,
    version_point="punto",
    version_words=("versione", "version", "ver."),
    claims=ClaimWords(
        me="ho", passive="è stat[oa]|sono stat[ie]", denied="non|senza|né|hai|ha|avete|hanno|se",
        pressed="premut[oaie]|cliccat[oaie]|schiacciat[oaie]",
        done="inviat[oaie]|spedit[oaie]|prenotat[oaie]|eliminat[oaie]|acquistat[oaie]|pubblicat[oaie]"),
)
