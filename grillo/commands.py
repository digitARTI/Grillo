# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""I comandi del lettore di schermo: tasto Grillo + tasto -> cosa fa.

Stanno qui e non in reader.py perché li mostra anche l'interfaccia (finestra «Comandi da
tastiera»), che non deve caricare il lettore: il lettore imposta COM in modo multithread e Qt,
nello stesso processo, non potrebbe più usare gli appunti.

I testi (nomi dei tasti, cosa fa ogni comando, spiegazioni) si fanno al momento dell'uso, nella lingua di
Grillo: COMANDI, CATEGORIE, SPIEGAZIONI e SENZA_GRILLO si usano come tabelle e liste, ma si costruiscono
alla prima lettura (la lingua si sceglie dopo l'importazione).

I tasti si possono cambiare (fase 5 del piano): le scelte dell'utente stanno in tasti.json accanto
alle impostazioni, come {metodo: [control, maiuscolo, tasto]} (con Alt, un quarto elemento true)
oppure {metodo: null} per un comando senza tasto. attivi() mette insieme i tasti di base e quelli scelti.
"""

import json
import logging
import os
from collections.abc import Sequence
from functools import reduce
from pathlib import Path
from typing import Callable

from .i18n import _, current_language
from .keys import VK, TablePerLanguage

log = logging.getLogger("grillo.commands")
# (control, maiuscolo, codice del tasto), e un quarto elemento true se c'è anche Alt: senza Alt restano
# tre elementi, così i COMANDI di sempre e i tasti.json di oggi non cambiano.
Key = tuple[bool, bool, int] | tuple[bool, bool, int, bool]


def key(ctrl: bool, shift: bool, vk: int, alt: bool = False) -> Key:
    return (ctrl, shift, vk, True) if alt else (ctrl, shift, vk)


class ListPerLanguage(Sequence):
    """Come TabellaPerLingua (keys.py), ma una lista: si fa alla prima lettura, nella lingua di Grillo."""

    def __init__(self, build: Callable[[], list]):
        self._build = build
        self._per_language: dict[str, list] = {}

    def _data(self) -> list:
        language = current_language()
        if language not in self._per_language:
            self._per_language[language] = self._build()
        return self._per_language[language]

    def __getitem__(self, i):
        return self._data()[i]

    def __len__(self) -> int:
        return len(self._data())


def _plus(*parts: str) -> str:
    """«Control più Maiuscolo più K»: i nomi uniti da «plus» (l'ordine delle parole è della lingua)."""
    return reduce(lambda a, b: _("{first} plus {second}").format(first=a, second=b), parts)


def _commands() -> dict[Key, tuple[str, str, str]]:
    return {
        (False, False, VK["tab"]): ("leggi_focus", "Tab", _("the element that has focus")),
        (False, False, VK["t"]): ("leggi_titolo", "T", _("the window title")),
        (False, False, VK["b"]): ("leggi_finestra", "B", _("the whole window")),
        (False, True, VK["b"]): ("leggi_ocr", _("Shift plus B"), _("the text in the window, read from the pixels")),
        (False, True, VK["r"]): ("revisione", _("Shift plus R"),
                                 _("screen review: text and icons from the pixels, to move through and click")),
        (False, False, VK["d"]): ("descrivi_schermata", "D", _("describes the screen, with the model")),
        (False, True, VK["d"]): ("descrivi_immagine", _("Shift plus D"),
                                 _("describes the image or element I have reached, with the model")),
        (False, False, VK["u"]): ("aggiorna", "U", _("checks for a new version of Grillo and installs it")),
        (False, False, VK["e"]): ("etichetta", "E", _("give a name to the element I have reached")),
        (False, True, VK["e"]): ("etichetta_vista", _("Shift plus E"),
                                 _("asks the model to name the element I have reached")),
        (False, False, VK["r"]): ("riassumi", "R", _("summarizes the page or document, with the model")),
        (False, False, VK["g"]): ("chiedi", "G", _("a question about the screen, with the model")),
        (False, False, VK["fine"]): ("leggi_stato", _("End"), _("the status bar")),
        (False, True, VK["s"]): ("leggi_selezione", _("Shift plus S"), _("the selected text")),
        (False, False, VK["l"]): ("leggi_riga", _("L, or up arrow"), _("the line with the cursor")),
        (False, False, VK["su"]): ("leggi_riga", "", ""),
        (False, False, VK["a"]): ("leggi_da_qui", _("A, or down arrow"), _("all the text from here on")),
        (False, False, VK["giu"]): ("leggi_da_qui", "", ""),
        (False, True, VK["destra"]): ("oggetto_successivo", _("Shift plus right arrow"), _("the next element")),
        (False, True, VK["sinistra"]): ("oggetto_precedente", _("Shift plus left arrow"), _("the previous element")),
        (False, True, VK["su"]): ("oggetto_contenitore", _("Shift plus up arrow"), _("the container")),
        (False, True, VK["giu"]): ("oggetto_contenuto", _("Shift plus down arrow"), _("the first element inside")),
        (False, True, VK["o"]): ("oggetto_corrente", _("Shift plus O"), _("the element I have reached")),
        (False, False, VK["invio"]): ("oggetto_attiva", _("Enter"), _("activates the element I have reached")),
        (True, False, VK["f"]): ("cerca", _("Control plus F"), _("searches for an element by name")),
        (False, False, VK["f3"]): ("cerca_successivo", "F3", _("the next result")),
        (False, True, VK["f3"]): ("cerca_precedente", _("Shift plus F3"), _("the previous result")),
        (False, False, VK["spazio"]): ("cambia_modalita", _("Space"), _("on web pages, browse mode or focus mode")),
        (False, False, VK["canc"]): ("dove_sono", _("Delete"), _("where I am")),
        (False, False, VK["f12"]): ("leggi_ora", "F12", _("the time and date")),
        (True, False, VK["su"]): ("piu_veloce", _("Control plus up arrow"), _("faster voice")),
        (True, False, VK["giu"]): ("piu_lento", _("Control plus down arrow"), _("slower voice")),
        (True, False, VK["destra"]): ("piu_forte", _("Control plus right arrow"), _("louder volume")),
        (True, False, VK["sinistra"]): ("piu_piano", _("Control plus left arrow"), _("lower volume")),
        (False, False, VK["2"]): ("cambia_eco_caratteri", "2", _("character echo")),
        (False, False, VK["3"]): ("cambia_eco_parole", "3", _("word echo")),
        (False, False, VK["s"]): ("cambia_voce", "S", _("speech on or off")),
        (False, False, VK["v"]): ("parla_assistente", _("V, held down"), _("talk to the assistant while you hold it")),
        (False, False, VK["h"]): ("ripeti_risposta", "H", _("repeats the assistant's last answer")),
        (False, False, VK["esc"]): ("annulla", "Esc", _("stops the assistant's work")),
        (False, False, VK["n"]): ("menu", "N", _("the Grillo menu: settings, history, exit")),
        (False, False, VK["1"]): ("aiuto", "1", _("the commands window")),
        (False, False, VK["q"]): ("chiudi", "Q", _("closes Grillo")),
        (False, False, VK["destra"], True): ("rotore_destra", _("Alt plus right arrow"), _("turns the rotor forward")),
        (False, False, VK["sinistra"], True): ("rotore_sinistra", _("Alt plus left arrow"), _("turns the rotor back")),
        (False, False, VK["su"], True): ("rotore_su", _("Alt plus up arrow"), _("goes to the previous one, following the rotor")),
        (False, False, VK["giu"], True): ("rotore_giu", _("Alt plus down arrow"), _("goes to the next one, following the rotor")),
        (False, True, VK["t"]): ("modalita_touchpad", _("Shift plus T"), _("rotor on the touchpad: enter and leave")),
    }


# (ctrl, maiusc, tasto) -> (metodo, come si dice il tasto, cosa fa). Dove esiste, è il tasto di NVDA.
COMMANDS = TablePerLanguage(_commands)

# The command ids are data: the keys of tasti.json, «comando:<id>» in braille_tasti.json, the «comando»
# message of the channel. They keep their Italian names (docs/compat-contracts.md, 9.A); the reader's
# methods are English. method() goes from one to the other; an id it does not know is taken as the
# method name itself, so the English names work too.
METHODS = {
    "aggiorna": "aggiorna",
    "aiuto": "help",
    "annulla": "cancel",
    "cambia_eco_caratteri": "change_character_echo",
    "cambia_eco_parole": "change_word_echo",
    "cambia_modalita": "change_mode",
    "cambia_voce": "change_voice",
    "cerca": "find",
    "cerca_precedente": "find_previous",
    "cerca_successivo": "find_next",
    "chiedi": "ask",
    "chiudi": "close",
    "descrivi_immagine": "describe_image",
    "descrivi_schermata": "describe_screen",
    "dove_sono": "where_am_i",
    "etichetta": "label",
    "etichetta_vista": "vision_label",
    "leggi_da_qui": "read_from_here",
    "leggi_finestra": "read_window",
    "leggi_focus": "read_focus",
    "leggi_ocr": "read_ocr",
    "leggi_ora": "read_time",
    "leggi_riga": "read_line",
    "leggi_selezione": "read_selection",
    "leggi_stato": "read_status_bar",
    "leggi_titolo": "read_title",
    "menu": "menu",
    "modalita_touchpad": "touchpad_mode",
    "oggetto_attiva": "object_activate",
    "oggetto_contenitore": "object_parent",
    "oggetto_contenuto": "object_first_child",
    "oggetto_corrente": "object_current",
    "oggetto_precedente": "object_previous",
    "oggetto_successivo": "object_next",
    "parla_assistente": "talk_to_assistant",
    "piu_forte": "louder",
    "piu_lento": "slower",
    "piu_piano": "quieter",
    "piu_veloce": "faster",
    "revisione": "review",
    "riassumi": "summarize",
    "ripeti_risposta": "repeat_answer",
    "rotore_destra": "rotor_right",
    "rotore_giu": "rotor_down",
    "rotore_sinistra": "rotor_left",
    "rotore_su": "rotor_up",
}


def method(command_id: str) -> str:
    """The reader's method for a command id (Italian, as stored) or a method name."""
    return METHODS.get(command_id, command_id)


def _categories() -> list[tuple[str, list[str]]]:
    return [
        (_("Reading"), ["leggi_focus", "leggi_titolo", "leggi_finestra", "leggi_riga", "leggi_da_qui",
                        "leggi_selezione", "leggi_stato", "dove_sono", "leggi_ora"]),
        (_("Moving between elements"), ["oggetto_successivo", "oggetto_precedente", "oggetto_contenitore",
                                        "oggetto_contenuto", "oggetto_corrente", "oggetto_attiva",
                                        "cambia_modalita"]),
        (_("Searching"), ["cerca", "cerca_successivo", "cerca_precedente"]),
        (_("Rotor"), ["rotore_destra", "rotore_sinistra", "rotore_su", "rotore_giu", "modalita_touchpad"]),
        (_("Reading the screen from pixels, and labels"), ["leggi_ocr", "revisione", "etichetta", "etichetta_vista"]),
        (_("Voice and echo"), ["cambia_voce", "piu_veloce", "piu_lento", "piu_forte", "piu_piano",
                               "cambia_eco_caratteri", "cambia_eco_parole"]),
        (_("Assistant and model"), ["parla_assistente", "chiedi", "ripeti_risposta", "annulla", "descrivi_schermata",
                                    "descrivi_immagine", "riassumi"]),
        (_("Grillo"), ["aiuto", "menu", "aggiorna", "chiudi"]),
    ]


# Gli argomenti della finestra «Comandi da tastiera», in ordine: ogni comando principale sta in uno.
CATEGORIES: Sequence[tuple[str, list[str]]] = ListPerLanguage(_categories)


def _explanations() -> dict[str, str]:
    return {
        "leggi_focus": _("Repeats the name, type and state of the element you are on, for example a button or a "
                         "field."),
        "leggi_titolo": _("Says the title of the window in front: useful to know which program you are in."),
        "leggi_finestra": _("Reads, one after another, all the named elements in the window in front."),
        "leggi_riga": _("In a field or a document, reads the line with the cursor."),
        "leggi_da_qui": _("In a field or a document, reads all the text from the cursor on. Any key stops it."),
        "leggi_selezione": _("Reads the text you selected, for example with Shift and the arrow keys."),
        "leggi_stato": _("Reads the status bar at the bottom of the window, where programs show page, line or "
                         "notices."),
        "dove_sono": _("Says the window title and the element you are on, together."),
        "leggi_ora": _("Says today's time and date."),
        "oggetto_successivo": _("Explores the window without moving focus: goes to the element after the one you "
                                "have reached and reads it."),
        "oggetto_precedente": _("Explores the window without moving focus: goes to the element before and reads "
                                "it."),
        "oggetto_contenitore": _("Leaves the element you have reached and goes to the one that contains it, for "
                                 "example from the button to its box."),
        "oggetto_contenuto": _("Enters the element you have reached and goes to the first one it contains."),
        "oggetto_corrente": _("Reads again the element you have reached by exploring, which can be different from "
                              "the one with focus."),
        "oggetto_attiva": _("Activates the element you have reached by exploring, as if you clicked it."),
        "cambia_modalita": _("On web pages, switches from browse mode, where letters jump between headings and "
                             "links, to focus mode, where you type in fields, and back."),
        "cerca": _("Searches the window for an element by name: type a part of the name and press Enter."),
        "cerca_successivo": _("After a search, goes to the next result."),
        "cerca_precedente": _("After a search, goes back to the previous result."),
        "leggi_ocr": _("Recognizes the text drawn in the window and reads it one piece after another. Useful "
                       "when the program tells the reader nothing."),
        "revisione": _("Turns the window into a list of text and icons recognized from the pixels, to move through "
                       "with the arrow keys and click with Enter. Esc leaves. All its keys are in the topic "
                       "\"Screen review, without the Grillo key\"."),
        "etichetta": _("Gives a name to an element that has none, like an icon: type the name and press Enter. "
                       "From then on the reader uses it."),
        "etichetta_vista": _("Like Grillo plus E, but the model suggests the name by looking at the element: Enter "
                             "saves it."),
        "cambia_voce": _("Turns the reader's voice off or on again."),
        "piu_veloce": _("The voice speaks faster. It stays that way next time too."),
        "piu_lento": _("The voice speaks slower. It stays that way next time too."),
        "piu_forte": _("Raises the volume of the voice. It stays that way next time too."),
        "piu_piano": _("Lowers the volume of the voice. It stays that way next time too."),
        "cambia_eco_caratteri": _("Turns on or off reading every character as you type. It stays that way "
                                  "next time too."),
        "cambia_eco_parole": _("Turns on or off reading every word when you finish typing it. It stays that "
                               "way next time too."),
        "parla_assistente": _("Hold down the Grillo key and V, say what you want and let go: the assistant listens "
                              "and answers, and can also act for you."),
        "chiedi": _("Type a question or a request to the assistant, who looks at the screen to answer."),
        "ripeti_risposta": _("Says the assistant's last answer again."),
        "annulla": _("Stops what the assistant is doing."),
        "descrivi_schermata": _("Sends the screen to the model and tells you what is there."),
        "descrivi_immagine": _("Sends the model only the image or element you have reached and describes it to "
                               "you."),
        "riassumi": _("Has the model summarize the page or document in front of you."),
        "aiuto": _("Opens this window, with all the commands divided by topic."),
        "menu": _("Opens the Grillo menu: settings, commands, dictionary, history, overlay, speech paused, "
                  "diagnostics, setup guide, update, going back to the previous version, exit."),
        "aggiorna": _("Checks for a new version of Grillo and, if there is one, installs it."),
        "chiudi": _("Closes Grillo. Asks you to press it a second time, so you do not close it by mistake."),
        "rotore_destra": _("Turns the rotor to the next mode, for example from Headings to Links, and says the name "
                           "of the mode. The modes depend on where you are: on web pages headings, links, fields, "
                           "buttons and landmarks; in text fields characters, words and lines; always speed, "
                           "volume and echo. It uses the left Alt: the right Alt is AltGr."),
        "rotore_sinistra": _("Turns the rotor to the previous mode and says the name of the mode."),
        "rotore_su": _("Does backwards what the rotor says: the previous heading or link, the character before, or "
                       "raises the speed or the volume or turns the echo on and off. What you change stays saved."),
        "rotore_giu": _("Does forwards what the rotor says: the next heading or link, the character after, or "
                        "lowers the speed or the volume or turns the echo on and off. What you change stays saved."),
        "modalita_touchpad": _("Turns the rotor on the touchpad on and off, with the VoiceOver gestures: the "
                               "gestures are in the topic \"Rotor on the touchpad, gestures\". While it is on, the "
                               "touchpad and the mouse do not move the pointer: Esc to leave. It needs Windows 11 "
                               "and a precision touchpad."),
    }


# Una spiegazione breve per comando: la finestra la mostra sotto l'elenco e il lettore la dice arrivandoci.
EXPLANATIONS = TablePerLanguage(_explanations)



def argument_of(method: str) -> str | None:
    return next((name for name, methods in CATEGORIES if method in methods), None)


# --- tasti scelti dall'utente ---------------------------------------------------------------------

# Come si chiamano a voce i tasti che non sono una lettera o una cifra.
def _names() -> dict[int, str]:
    return {VK["tab"]: "Tab", VK["invio"]: _("Enter"), VK["esc"]: "Esc", VK["spazio"]: _("Space"),
            VK["pagsu"]: _("Page up"), VK["paggiu"]: _("Page down"), VK["fine"]: _("End"), VK["inizio"]: _("Home"),
            VK["sinistra"]: _("left arrow"), VK["su"]: _("up arrow"), VK["destra"]: _("right arrow"),
            VK["giu"]: _("down arrow"), VK["canc"]: _("Delete"),
            0x08: "Backspace", 0x2D: "Ins", **{0x70 + i: f"F{i + 1}" for i in range(12)},
            # I tasti accanto alle lettere hanno un nome che dipende dalla tastiera: qui quello della tastiera
            # americana, e la traduzione italiana dice quello della tastiera italiana.
            0xBA: _("semicolon key"), 0xBB: _("equals key"), 0xBC: _("comma key"), 0xBD: _("minus key"),
            0xBE: _("period key"), 0xBF: _("slash key"), 0xC0: _("grave accent key"), 0xDB: _("open bracket key"),
            0xDC: _("backslash key"), 0xDD: _("close bracket key"), 0xDE: _("apostrophe key"),
            0xE2: _("less than key")}


_NAMES = TablePerLanguage(_names)
UNASSIGNABLE = {0x10, 0x11, 0x12, 0x14, 0x2D, 0x5D, 0x91, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}  # modificatori e tasto Grillo


def key_name(key: Key | None) -> str:
    """Come si dice a voce: «Control più Maiuscolo più K»."""
    if key is None:
        return _("no key")
    ctrl, shift, vk, *rest = key
    name = _NAMES.get(vk) or (chr(vk) if 0x30 <= vk <= 0x5A else _("key {code}").format(code=vk))
    return _plus(*[*([_("Control")] if ctrl else []), *([_("Shift")] if shift else []),
                  *([_("Alt")] if rest and rest[0] else []), name])


def main() -> dict[str, Key]:
    """Il tasto di base di ogni comando (quello che ha un nome: gli altri sono doppioni)."""
    return {method: key for key, (method, spoken, _) in COMMANDS.items() if spoken}


def descriptions() -> dict[str, str]:
    return {method: what for method, _, what in COMMANDS.values() if what}


def file() -> Path | None:
    from . import settings

    user = settings.SETTINGS.user_file
    return user.parent / "tasti.json" if user else None


def custom(f: Path | None = None) -> dict[str, Key | None]:
    f = f or file()
    if f is None:
        return {}
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("Custom keys unreadable (%s): using the default ones", e)
        return {}
    methods = set(main())
    out: dict[str, Key | None] = {}
    for method, t in (data.items() if isinstance(data, dict) else ()):
        if method not in methods:
            continue
        if t is None:
            out[method] = None
        elif (isinstance(t, list) and len(t) in (3, 4) and isinstance(t[2], int) and t[2] not in UNASSIGNABLE
              and (len(t) == 3 or isinstance(t[3], bool))):
            out[method] = key(bool(t[0]), bool(t[1]), int(t[2]), len(t) == 4 and t[3])
    return out


def save_custom(choices: dict[str, Key | None], f: Path | None = None) -> None:
    f = f or file()
    if f is None:
        raise RuntimeError(_("No user file: the keys cannot be saved"))
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    data = {m: (list(t) if t is not None else None) for m, t in sorted(choices.items())}
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def active_ones(choices: dict[str, Key | None] | None = None) -> dict[Key, tuple[str, str, str]]:
    """La mappa che usa il lettore: i tasti di base, con quelli scelti al posto dei principali. Un tasto
    scelto vince su chi lo aveva (l'interfaccia chiede prima di toglierlo); i doppioni restano."""
    choices = custom() if choices is None else choices
    out = dict(COMMANDS)
    for method, key in choices.items():
        for t, (m, spoken, __) in list(out.items()):
            if m == method and spoken:
                del out[t]  # il tasto principale di prima
    for method, key in choices.items():
        if key is None:
            continue
        out.pop(key, None)
        out[key] = (method, key_name(key), descriptions().get(method, ""))
    return out


def _web_keys() -> list[tuple[str, str]]:
    return [
        ("H", _("the next heading")), ("1 … 6", _("the heading of that level")), ("K", _("the next link")),
        ("F", _("the next field")), ("E", _("the next text field")), ("B", _("the next button")),
        ("X", _("the next check box")), ("C", _("the next combo box")),
        ("R", _("the next radio button")), ("T", _("the next table")),
        ("D", _("the next landmark")), ("G", _("the next image")), ("L", _("the next list")),
        (_("Up and down arrow"), _("one element at a time")), (_("Enter, Space"), _("activates the element")),
        (_("Control plus Alt plus arrow keys"), _("in tables, one cell at a time")),
        ("Esc", _("from focus mode goes back to browse mode")),
    ]


def _review_keys() -> list[tuple[str, str]]:
    return [
        (_("Down arrow, up arrow"), _("the element after and the one before (also Tab and Shift plus Tab)")),
        (_("Home, End"), _("the first and the last element")),
        (_("Page down, Page up"), _("the line after and the one before")),
        (_("A letter"), _("the next text that starts with that letter")),
        (_("Space"), _("moves only the mouse over the element")),
        (_("Enter"), _("clicks the element")), (_("Shift plus Enter"), _("double click")),
        (_("Applications key"), _("right click")), ("Esc", _("leaves the review")),
    ]


def _touchpad_gestures() -> list[tuple[str, str]]:
    return [
        (_("Turn two fingers"), _("turn the rotor, one mode every 30 degrees or so: clockwise goes forward")),
        (_("One finger up or down"), _("like Grillo plus Alt plus up or down arrow")),
        (_("One finger right or left"), _("the element after or before")), (_("Double tap"), _("activates the element")),
        (_("Tap with two fingers"), _("silences the voice")), ("Esc", _("leaves touchpad mode")),
    ]


def _always_keys() -> list[tuple[str, str]]:
    return [
        ("Control", _("silences the voice (any other key also stops the sentence)")),
        (_("Grillo key twice"), _("does its normal job, for example Caps Lock")),
        (_("Control plus Alt plus G"), _("starts Grillo when it is off, from anywhere")),
        (_("Y confirms; N or Esc cancels"), _("in an assistant confirmation: confirms, or cancels")),
        (_("Arrow keys in text fields"), _("the character to the right and left, the line up and down, the word "
                                           "with Control")),
    ]


def _without_grillo() -> list[tuple[str, str, list[tuple[str, str]], bool]]:
    """I tasti senza tasto Grillo, che non si cambiano: la finestra dei comandi li mostra in rami solo da leggere,
    dopo gli argomenti, e il lettore senza interfaccia li dice dopo i comandi. Ogni ramo è (argomento, dove valgono,
    tasti con cosa fanno, se Maiuscolo con una lettera va all'indietro)."""
    return [
        (_("Web pages, without the Grillo key"), _("On web pages, in browse mode."), _web_keys(), True),
        (_("Screen review, without the Grillo key"), _("After Grillo plus Shift plus R, until you leave."),
         _review_keys(), False),
        (_("Rotor on the touchpad, gestures"), _("After Grillo plus Shift plus T, on the touchpad."),
         _touchpad_gestures(), False),
        (_("Always, without the Grillo key"), _("They always work, while Grillo is on."), _always_keys(), False),
    ]


WITHOUT_GRILLO: Sequence[tuple[str, str, list[tuple[str, str]], bool]] = ListPerLanguage(_without_grillo)
