# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""English. The same commands as it.py, with the same number of examples each, said the way English
speakers say them. The measures are in tools/bench_route.py (GRILLO_LANGUAGE=en): changing these
lists means running the bench again."""

from . import ClaimWords, DateWords, FileNameWords, LanguageProfile

# The whole phrase (after cleaning: lower case, no punctuation, apostrophes as spaces) -> reader method.
_PHRASES = {
    "read the title|what window is this|what window am i in|which window am i in|window title|"
    "read the window title": "read_title",
    "where am i|where am i now|where is the focus|where s the focus": "where_am_i",
    "what time is it|what s the time|tell me the time|what day is it|what day is it today|what s the date|"
    "what is the date|what s the date today": "read_time",
    "read the window|read the whole window|read everything": "read_window",
    "read from here|keep reading|continue reading|read from here on|say all": "read_from_here",
    "read the selection|what did i select|what have i selected|what is selected|what s selected": "read_selection",
    "read the status bar|status bar": "read_status_bar",
    "read the line|read this line|what line is this|what line am i on": "read_line",
    "describe the screen|describe the window|what s on the screen|what is on the screen|"
    "what s on screen": "describe_screen",
    "summarize|summarise|summarize the page|summarize the screen|give me a summary": "summarize",
    "speak faster|talk faster|faster|faster voice": "faster",
    "speak slower|talk slower|slower|slower voice|speak more slowly": "slower",
    # Not «volume up»: people usually mean the PC's volume, which is a job for the assistant.
    "speak louder|louder voice|raise your voice|speak up": "louder",
    "quieter voice|lower your voice|speak more quietly|speak softer": "quieter",
    "repeat|repeat that|repeat the answer|what did you say|say that again": "repeat_answer",
}

# Words that do not say what the phrase is about: articles, question words, courtesy, «read» and «tell».
_STOPWORDS = frozenset("""the a an of to from in on at with for by into onto over this that these those it its
is are am was were be been being do does did can could would will shall should may might must i me my you your we us
our he she him her they them their what which who whom how where when why there here now then just still already also
again yet some any all whole entire everything much very too so quite really bit little please thanks thank ok okay
hey um uh er erm well grillo sorry excuse listen tell say says said read reads reading reread give let lets want like
s t m re ve ll d not don doesn didn isn aren cannot""".split())
# Verbs asking to do something: a phrase with one of them is for the assistant, unless the command uses
# it in its examples («go on reading»).
_ACTIONS = frozenset("""select copy paste open close write type send search find click press save print delete erase
remove create put set record translate fill change go back refresh update install shut turn switch enable disable
lock share forward reply download upload rename schedule remind redo undo cancel play pause mute unmute start launch
run move scroll zoom log""".split())

# Examples per command, said the way a person would say them (Whisper's punctuation is not reliable).
_EXAMPLES: dict[str, list[str]] = {
    "read_title": ["read the title", "what window is this", "which window am i in", "window title",
                     "what is this window called", "tell me the title", "what program am i in",
                     "read me the window title", "which window is open right now"],
    "where_am_i": ["where am i", "where am i now", "tell me where i am", "where is the focus", "what am i on",
                  "what element am i on", "what has the focus", "what part of the window am i in"],
    "read_time": ["what time is it", "what's the time", "tell me the time", "what day is it today", "what day is it",
                  "can you tell me the time", "what's the date today", "what's today's date", "tell me today's date"],
    "read_window": ["read the window", "read the whole window", "read everything",
                       "read me everything in the window", "what does the window say",
                       "read all the contents of the window"],
    "read_from_here": ["read from here", "keep reading", "read from here on", "go on reading",
                     "read the rest", "continue reading", "read from where i am"],
    # Not «select»: it is an action verb, and «select all» is for the assistant.
    "read_selection": ["read the selection", "what have i selected", "what text is selected",
                        "read me the selected text", "what is highlighted", "tell me what i've selected"],
    "read_status_bar": ["read the status bar", "status bar", "what does the status bar say",
                    "read me the status bar at the bottom"],
    "read_line": ["read the line", "what line is this", "read me the current line", "what's on this line",
                   "read the line i'm on"],
    "describe_screen": ["describe the screen", "describe the window", "what's on the screen",
                           "what is on the screen", "what does this window look like", "describe what you see",
                           "what can you see on the screen"],
    "summarize": ["summarize", "summarize the page", "summarize the screen", "give me a summary",
                 "what is this page about", "briefly what does this page say", "summarize the text on the screen"],
    "faster": ["speak faster", "faster", "faster voice", "speed up the voice", "talk more quickly"],
    "slower": ["speak slower", "slower", "slower voice", "slow down the voice", "speak more slowly"],
    "louder": ["speak louder", "louder voice", "raise your voice", "i can't hear you well, speak louder"],
    "quieter": ["quieter voice", "lower your voice", "speak more quietly", "speak softer"],
    "repeat_answer": ["repeat", "repeat the answer", "what did you say", "can you repeat that",
                        "say the answer again", "i didn't understand, repeat"],
}
# Requests for the assistant, many and varied on purpose: they keep the commands narrow.
_ASSISTANT = [
    "open notepad", "open word", "open google chrome", "close excel", "close this window",
    "open the settings window", "open the documents folder", "create a new document",
    "save the file", "print this document", "rename the file", "search for the quote file",
    "where did i save the file", "where are my files", "where is london", "where is the train station",
    "write an email to mark", "read mark's email", "read the last email", "read me today's emails",
    "reply to mark that i'm coming", "forward this email to julia", "delete the email", "download the attachment",
    "how many unread emails do i have", "summarize paul's email", "give me a summary of today's emails",
    "summarize the document and send it to paul", "send a message to paul on teams",
    "read the last teams message", "what's on my calendar today", "schedule a meeting tomorrow at ten",
    "what's the weather tomorrow", "what time is it in new york", "what day is easter this year",
    "what time does the train to boston leave", "set a timer for five minutes", "remind me to call luke",
    "turn up the volume", "turn down the volume", "turn up the music", "pause the music",
    "lower the brightness", "shut down the computer", "lock the pc", "turn on bluetooth",
    "copy this text", "paste", "select all", "copy the selection", "type hello everyone",
    "click send", "press the save button", "go to the next page", "go back",
    "refresh the page", "search the internet for pasta recipes", "translate this sentence into italian",
    "what is photosynthesis", "what's twenty four times seventeen", "who wrote pride and prejudice",
    "log two hours in the timesheet", "open ticket 4512", "read ticket 4512",
    "fill in the form with my details", "make the title bold", "change the document title",
    "read all of mark's document", "describe the photo julia sent me",
    "what's in the quote file", "type weather in the search bar", "find the line with the total",
    "redo the last action", "undo", "tell me a joke", "how are you", "thank you very much",
    "all right", "yes go ahead", "no never mind", "listen", "send me the screenshot", "share the screen",
    "open the control panel", "install a program", "close all windows",
    "read the wikipedia page about the moon", "go to the bank's website", "open youtube",
]

# The local choice of a control (choice.py).
# Words that do not say which control: articles, prepositions, conjunctions.
_CONTROL_STOPWORDS = frozenset("""the a an of to from in on at with for by about into onto and or but nor that which
who whom whose if then also only just this these those my your his her its our their me you it where how when what
something anything not more ok okay""".split())
# Control types, generic verbs and generic objects: needed neither to choose nor enough to choose.
_CONTROL_GENERIC = frozenset("""button buttons key keys item items field fields box boxes checkbox tab tabs menu
dropdown link links option options icon element control pane panel section window list bar row line area zone part
label open click press use select choose go pass enter return show see find write type insert ask do make put start
need mail email message messages document documents file page text chat conversation program app application folder
site website""".split())

# File names said well (file_names.py). Extensions only after a dot: many are also words ("app", "log").
# "com" is missing on purpose: it ends web addresses.
_EXTENSIONS = {
    # documents
    "pdf": "P D F", "doc": "doc", "docx": "doc X", "dot": "dot", "dotx": "dot X",
    "odt": "O D T", "ods": "O D S", "odp": "O D P", "odg": "O D G", "rtf": "R T F",
    "txt": "T X T", "md": "markdown", "epub": "ee pub", "mobi": "mobi", "pages": "pages",
    "xls": "X L S", "xlsx": "X L S X", "xlsm": "X L S M", "csv": "C S V",
    "ppt": "P P T", "pptx": "P P T X", "pps": "P P S", "ppsx": "P P S X",
    "p7m": "P 7 M", "p7s": "P 7 S", "xml": "X M L", "json": "jason",
    "yaml": "yammel", "yml": "yammel", "toml": "tomel", "ini": "I N I", "cfg": "config", "conf": "conf",
    "log": "log", "srt": "S R T",
    # mail and contacts
    "eml": "E M L", "msg": "M S G", "pst": "P S T", "ics": "I C S",
    "vcf": "V C F",
    # images
    "jpg": "jay peg", "jpeg": "jay peg", "png": "P N G", "gif": "gif", "bmp": "B M P",
    "tif": "tiff", "tiff": "tiff", "svg": "S V G", "webp": "web P", "heic": "H E I C",
    "ico": "icon", "psd": "P S D", "raw": "raw", "dng": "D N G",
    # audio and video
    "mp3": "M P 3", "mp4": "M P 4", "m4a": "M 4 A", "wav": "wave",
    "flac": "flac", "ogg": "ogg", "aac": "A A C", "wma": "W M A", "opus": "opus",
    "avi": "A V I", "mkv": "M K V", "mov": "mov", "wmv": "W M V", "webm": "web M",
    "m4v": "M 4 V",
    # archives and disk images
    "zip": "zip", "rar": "rar", "7z": "7 zip", "tar": "tar", "gz": "G Z", "tgz": "T G Z",
    "bz2": "B Z 2", "xz": "X Z", "iso": "I S O", "img": "I M G", "dmg": "D M G",
    "cab": "cab",
    # programs and system
    "exe": "E X E", "msi": "M S I", "msix": "M S I X", "appx": "app X",
    "dll": "D L L", "sys": "sys", "bat": "bat", "cmd": "C M D", "ps1": "P S 1",
    "vbs": "V B S", "reg": "reg", "lnk": "shortcut", "url": "U R L", "apk": "A P K",
    "jar": "jar", "deb": "deb", "rpm": "R P M", "bak": "bak", "tmp": "temp", "old": "old",
    # code
    "py": "pie", "pyw": "pie W", "ipynb": "I pie N B", "js": "J S", "mjs": "M J S",
    "ts": "T S", "tsx": "T S X", "jsx": "J S X", "html": "H T M L",
    "htm": "H T M", "css": "C S S", "php": "P H P", "java": "java",
    "class": "class", "c": "C", "h": "H", "cpp": "C P P", "hpp": "H P P", "cs": "C S",
    "rs": "R S", "rb": "R B", "sh": "S H", "lua": "lua", "sql": "sequel",
    "db": "D B", "sqlite": "S Q lite", "mdb": "M D B", "accdb": "A C C D B",
    "onnx": "onyx",
    # fonts
    "ttf": "T T F", "otf": "O T F", "woff": "woff", "woff2": "woff 2",
}

_LETTERS = {
    "a": "ay", "b": "bee", "c": "see", "d": "dee", "e": "ee", "f": "eff", "g": "gee", "h": "aitch", "i": "eye",
    "j": "jay", "k": "kay", "l": "el", "m": "em", "n": "en", "o": "oh", "p": "pee", "q": "cue",
    "r": "ar", "s": "ess", "t": "tee", "u": "you", "v": "vee", "w": "double you", "x": "ex", "y": "why",
    "z": "zee",
}

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December")

_FILE_NAMES = FileNameWords(
    extensions=_EXTENSIONS,
    letters=_LETTERS,
    months=_MONTHS,
    vowels=frozenset("aeiouy"),
    dot="dot",
    version="version {number}",
    date="{month} {day}, {year}",
    time="at {hour}:{minute:02d}",
    seconds=":{second:02d}",
    digits=("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"),
)

_DATES = DateWords(
    order="mdy",
    months=_MONTHS,
    month_abbreviations={"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
                         "sept": 9, "oct": 10, "nov": 11, "dec": 12},
    weekdays=("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    weekday_abbreviations={"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4,
                           "sat": 5, "sun": 6},
    date="{month} {day}, {year}",
    date_no_year="{month} {day}",
    month_year="{month} {year}",
    first_day="",
    time="{hour}:{minute:02d}",
    time_exact="{hour}:00",
    seconds=":{second:02d}",
    at=", at ",
    time_words=("at", "by", "from", "until"),
    until="to",
    range="{start} to {end}",
    am_pm=True,
)

PROFILE = LanguageProfile(
    code="en",
    whisper="en",
    phonemizer="en-us",
    sapi_lcid="409",
    piper_voice="en_US-ljspeech-medium",
    kokoro_voices=("af_heart", "am_michael"),
    braille_table="en-ueb-g1",
    ocr_language="en-US",
    time_locales=("en_US.UTF-8", "English_United States.1252", "en-US"),
    llm_language_name="English",
    respell_english_words=False,  # an English voice says English words right: no Italian respelling
    command_phrases=_PHRASES,
    command_examples=_EXAMPLES,
    assistant_examples=_ASSISTANT,
    stopwords=_STOPWORDS,
    action_verbs=_ACTIONS,
    fillers=("hey", "um", "uh", "er", "erm", "so", "ok", "okay", "well", "listen", "sorry", "excuse me", "grillo",
             "please"),
    trailing_fillers=("please", "thanks", "thank you", "grillo"),
    conversation_end=("that's all", "i'm done", "close the conversation", "end the conversation", "goodbye"),
    conversation_stop=("stop", "cancel", "never mind"),
    # 5 like Italian. Measured with tools/bench_route.py on 5/12/2026: with 5, 2 errors leaving one example
    # out at a time and 38/55 new phrases recognized; with 4, 3 errors and 39/55. Both 0 wrong, 0 false.
    stem_length=5,
    yes_words=frozenset({"yes", "true", "on"}),
    no_words=frozenset({"no", "false", "off"}),
    multi_step_words=("then", "after", "after that", "afterwards", "next", "finally", "and then", "at the end", "once done"),
    control_stopwords=_CONTROL_STOPWORDS,
    control_generic=_CONTROL_GENERIC,
    file_names=_FILE_NAMES,
    dates=_DATES,
    version_point="point",
    version_words=("version", "versione", "ver."),
    claims=ClaimWords(
        me="I|I['’]ve", passive="has been|have been|was|were",
        denied=r"not|\w+n['’]t|cannot|never|without|nor|you|you['’]ve|if",
        pressed="pressed|clicked", done="sent|booked|deleted|purchased|published"),
)
