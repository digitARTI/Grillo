# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The screen reader's commands: Grillo key + key -> what it does.

They live here and not in reader.py because the interface also shows them ("Keyboard commands"
window), and it must not load the reader: the reader sets COM to multithreaded mode and Qt,
in the same process, could no longer use the clipboard.

The texts (key names, what each command does, explanations) are built at the time of use, in Grillo's
language: COMMANDS, CATEGORIES, EXPLANATIONS and WITHOUT_GRILLO are used as tables and lists, but are built
on first read (the language is chosen after the import).

The keys can be changed (phase 5 of the plan): the user's choices are in keys.json next to the
settings (tasti.json in 0.1.x, with the Italian command ids, which are still valid), as {method: [control, shift, key]} (with Alt, a fourth element true)
or {method: null} for a command with no key. active_ones() puts together the base keys and the chosen ones.
"""

import json
import logging
import os
import sys
from collections.abc import Sequence
from functools import reduce
from pathlib import Path
from typing import Callable

from . import migrate
from .i18n import _, current_language
from .keys import VK, TablePerLanguage

log = logging.getLogger("grillo.commands")
MAC = sys.platform == "darwin"
# (control, shift, key code), and a fourth element true if Alt is also there: without Alt there are still
# three elements, so the COMMANDS of old and today's keys.json do not change.
Key = tuple[bool, bool, int] | tuple[bool, bool, int, bool]


def key(ctrl: bool, shift: bool, vk: int, alt: bool = False) -> Key:
    return (ctrl, shift, vk, True) if alt else (ctrl, shift, vk)


class ListPerLanguage(Sequence):
    """Like TablePerLanguage (keys.py), but a list: built on first read, in Grillo's language."""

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
    """"Control plus Shift plus K": the names joined by "plus" (the word order belongs to the language)."""
    return reduce(lambda a, b: _("{first} plus {second}").format(first=a, second=b), parts)


def _commands() -> dict[Key, tuple[str, str, str]]:
    table = {
        (False, False, VK["tab"]): ("read_focus", "Tab", _("the element that has focus")),
        (False, False, VK["t"]): ("read_title", "T", _("the window title")),
        (False, False, VK["b"]): ("read_window", "B", _("the whole window")),
        (False, True, VK["b"]): ("read_ocr", _("Shift plus B"), _("the text in the window, read from the pixels")),
        (False, True, VK["r"]): ("review", _("Shift plus R"),
                                 _("screen review: text and icons from the pixels, to move through and click")),
        (False, False, VK["d"]): ("describe_screen", "D", _("describes the screen, with the model")),
        (False, True, VK["d"]): ("describe_image", _("Shift plus D"),
                                 _("describes the current image or element, with the model")),
        (False, False, VK["u"]): ("update", "U", _("checks for a new version of Grillo and installs it")),
        (False, False, VK["e"]): ("label", "E", _("gives a name to the current element")),
        (False, True, VK["e"]): ("vision_label", _("Shift plus E"),
                                 _("asks the model to name the current element")),
        (False, False, VK["r"]): ("summarize", "R", _("summarizes the page or document, with the model")),
        (False, False, VK["g"]): ("ask", "G", _("a question about the screen, with the model")),
        (False, True, VK["g"]): ("explore_chart", _("Shift plus G"),
                                 _("explores the Activity Monitor chart point by point") if MAC
                                 else _("explores the Task Manager chart point by point")),
        (False, False, VK["fine"]): ("read_status_bar", _("End"), _("the status bar")),
        (False, True, VK["s"]): ("read_selection", _("Shift plus S"), _("the selected text")),
        (False, False, VK["l"]): ("read_line", _("L, or up arrow"), _("the line with the cursor")),
        (False, False, VK["su"]): ("read_line", "", ""),
        (False, False, VK["k"]): ("read_word", "K", _("the word with the cursor")),
        (False, True, VK["k"]): ("read_character", _("Shift plus K"), _("the character with the cursor")),
        (False, False, VK["x"]): ("spell_last", "X", _("spells the last thing said")),
        (False, False, VK["a"]): ("read_from_here", _("A, or down arrow"), _("all the text from here on")),
        (False, False, VK["giu"]): ("read_from_here", "", ""),
        (False, True, VK["destra"]): ("object_next", _("Shift plus right arrow"), _("the next element")),
        (False, True, VK["sinistra"]): ("object_previous", _("Shift plus left arrow"), _("the previous element")),
        (False, True, VK["su"]): ("object_parent", _("Shift plus up arrow"), _("the container")),
        (False, True, VK["giu"]): ("object_first_child", _("Shift plus down arrow"), _("the first element inside")),
        (False, True, VK["o"]): ("object_current", _("Shift plus O"), _("the current element in object navigation")),
        (False, False, VK["invio"]): ("object_activate", _("Enter"), _("activates the current element")),
        (True, False, VK["f"]): ("find", _("Control plus F"), _("searches for an element by name")),
        (False, False, VK["f3"]): ("find_next", "F3", _("the next result")),
        (False, True, VK["f3"]): ("find_previous", _("Shift plus F3"), _("the previous result")),
        (False, False, VK["spazio"]): ("change_mode", _("Space"), _("on web pages, browse mode or focus mode")),
        (False, False, VK["p"]): ("read_position", "P", _("position and selection in the program")),
        (False, True, VK["p"]): ("follow_element", _("Shift plus P"),
                                 _("follows the current element: says it when a key changes it")),
        (False, False, VK["canc"]): ("where_am_i", _("Delete"), _("where I am")),
        (False, False, VK["f12"]): ("read_time", "F12", _("the time and date")),
        (True, False, VK["su"]): ("faster", _("Control plus up arrow"), _("faster voice")),
        (True, False, VK["giu"]): ("slower", _("Control plus down arrow"), _("slower voice")),
        (True, False, VK["destra"]): ("louder", _("Control plus right arrow"), _("louder volume")),
        (True, False, VK["sinistra"]): ("quieter", _("Control plus left arrow"), _("lower volume")),
        (False, False, VK["2"]): ("change_character_echo", "2", _("character echo")),
        (False, False, VK["3"]): ("change_word_echo", "3", _("word echo")),
        (False, False, VK["s"]): ("change_voice", "S", _("speech on or off")),
        (False, False, VK["v"]): ("talk_to_assistant", _("V, held down"),
                                     _("talk to the assistant while you hold it; with the conversation on, press "
                                       "it once")),
        (False, False, VK["h"]): ("repeat_answer", "H", _("repeats the assistant's last answer")),
        (False, False, VK["esc"]): ("cancel", "Esc", _("stops the assistant's work")),
        (False, False, VK["n"]): ("menu", "N", _("the Grillo menu: settings, history, exit")),
        (False, True, VK["n"]): ("report_problem", _("Shift plus N"),
                                 _("reports a problem: saves a file to send; twice, it records")),
        (False, False, VK["1"]): ("help", "1", _("the commands window")),
        (False, False, VK["q"]): ("close", "Q", _("closes Grillo")),
        (False, False, VK["destra"], True): ("rotor_right", _("Alt plus right arrow"), _("turns the rotor forward")),
        (False, False, VK["sinistra"], True): ("rotor_left", _("Alt plus left arrow"), _("turns the rotor back")),
        (False, False, VK["su"], True): ("rotor_up", _("Alt plus up arrow"), _("goes to the previous one, following the rotor")),
        (False, False, VK["giu"], True): ("rotor_down", _("Alt plus down arrow"), _("goes to the next one, following the rotor")),
        (False, True, VK["t"]): ("touchpad_mode", _("Shift plus T"), _("rotor on the touchpad: enter and leave")),
    }
    if sys.platform == "darwin":
        table[(False, False, VK["f5"])] = ("hand_to_voiceover", "F5", _("hands the Mac to VoiceOver, and back"))
    return table


# (ctrl, shift, key) -> (method, how the key is said, what it does). Where it exists, it is NVDA's key.
COMMANDS = TablePerLanguage(_commands)

# The command ids are the reader's method names. They are data too: the keys of keys.json, «command:<id>» in
# braille_keys.json, the «comando» message of the channel. Grillo 0.1.x wrote Italian ids (tasti.json,
# braille_tasti.json): migrate.COMMAND_ALIASES maps them, forever (docs/compat-contracts.md, 9.A).
def method(command_id: str) -> str:
    """The reader's method for a command id, old (Italian) or new."""
    return migrate.command_id(command_id)


def _categories() -> list[tuple[str, list[str]]]:
    return [
        (_("Reading"), ["read_focus", "read_title", "read_window", "read_line", "read_from_here",
                        "read_selection", "read_word", "read_character", "spell_last",
                        "read_status_bar", "read_position", "follow_element", "where_am_i", "read_time"]),
        (_("Moving between elements"), ["object_next", "object_previous", "object_parent",
                                        "object_first_child", "object_current", "object_activate",
                                        "change_mode"]),
        (_("Searching"), ["find", "find_next", "find_previous"]),
        (_("Rotor"), ["rotor_right", "rotor_left", "rotor_up", "rotor_down", "touchpad_mode"]),
        (_("Reading the screen as an image, and labels"), ["read_ocr", "review", "explore_chart", "label",
                                                           "vision_label"]),
        (_("Voice and echo"), ["change_voice", "faster", "slower", "louder", "quieter",
                               "change_character_echo", "change_word_echo"]),
        (_("Assistant and model"), ["talk_to_assistant", "ask", "repeat_answer", "cancel", "describe_screen",
                                    "describe_image", "summarize"]),
        (_("Grillo"), ["help", "menu", "report_problem", "update", "close"]
                      + (["hand_to_voiceover"] if sys.platform == "darwin" else [])),
    ]


# The topics of the "Keyboard commands" window, in order: each main command is in one of them.
CATEGORIES: Sequence[tuple[str, list[str]]] = ListPerLanguage(_categories)


def _explanations() -> dict[str, str]:
    twice = " " + _("Pressed twice, it spells; three times, it spells phonetically.")
    table = {
        "read_focus": _("Repeats the name, type and state of the element you are on, for example a button or a "
                         "field.") + twice,
        "read_title": _("Says the title of the foreground window: useful to know which program you are in.") + twice,
        "read_window": _("Reads, one after another, all the named elements in the foreground window."),
        "read_line": _("In a field or a document, reads the line with the cursor.") + twice,
        "read_from_here": _("In a field or a document, reads all the text from the cursor on. Any key stops it."),
        "read_selection": _("Reads the text you selected, for example with Shift and the arrow keys.") + twice,
        "read_word": _("In a field or a document, reads the word with the cursor.") + twice,
        "read_character": _("In a field or a document, reads the character with the cursor. Pressed twice, it "
                            "says it with a word; three times, with its number."),
        "spell_last": _("Spells the last thing the reader said. Pressed twice, it spells phonetically."),
        "read_status_bar": _("Reads the status bar at the bottom of the window, where programs show page, line or "
                         "notices."),
        "read_position": _("In programs that have a position, like an audio editor, says where the cursor is and "
                           "what is selected. Press it twice in a row for the detail: start, end and length."),
        "follow_element": _("In a program that does not say what changes, follows the element you have reached "
                            "by exploring, or the one with focus: after each key, if it changed, Grillo says it, "
                            "and Grillo plus P reads it. Pressed on an element already followed, stops."),
        "where_am_i": _("Says the window title and the element you are on, together."),
        "read_time": _("Says today's time and date."),
        "object_next": _("Explores the window without moving focus: goes to the element after the one you "
                                "have reached and reads it."),
        "object_previous": _("Explores the window without moving focus: goes to the element before and reads "
                                "it."),
        "object_parent": _("Leaves the element you have reached and goes to the one that contains it, for "
                                 "example from the button to its box."),
        "object_first_child": _("Enters the element you have reached and goes to the first one it contains."),
        "object_current": _("Reads again the element you have reached by exploring, which can be different from "
                              "the one with focus.") + twice,
        "object_activate": _("Activates the element you have reached by exploring, as if you clicked it."),
        "change_mode": _("On web pages, switches from browse mode, where letters jump between headings and "
                             "links, to focus mode, where you type in fields, and back."),
        "find": _("Searches the window for an element by name: type a part of the name and press Enter."),
        "find_next": _("After a search, goes to the next result."),
        "find_previous": _("After a search, goes back to the previous result."),
        "read_ocr": _("Recognizes the text drawn in the window and reads it one piece after another. Useful "
                       "when the program tells the reader nothing."),
        "review": _("Turns the window into a list of text and icons recognized from the pixels, to move through with "
                    'the arrow keys and click with Enter. Escape leaves. All its keys are in the topic "Screen '
                    'review, without the Grillo key".'),
        "explore_chart": _("In Activity Monitor, explores the chart of the open tab point by point: the value of each "
                           "second, the highest and lowest, the trend. Grillo measures the values itself while "
                           "Activity Monitor is open. Escape leaves. All its keys are in the topic \"Chart "
                           "exploration, without the Grillo key\".") if MAC else
                         _("In the Performance tab of Task Manager, explores the chart you are on point by point: "
                           "the value of each second, the highest and lowest, the trend. Grillo measures the values "
                           'itself while Task Manager is open. Escape leaves. All its keys are in the topic "Chart '
                           'exploration, without the Grillo key".'),
        "label": _("Gives a name to an element that has none, like an icon: type the name and press Enter. "
                       "From then on the reader uses it."),
        "vision_label": _("Like Grillo plus E, but the model suggests the name by looking at the element: Enter "
                             "saves it."),
        "change_voice": _("Turns the reader's voice off or on again."),
        "faster": _("The voice speaks faster. It stays that way next time too."),
        "slower": _("The voice speaks slower. It stays that way next time too."),
        "louder": _("Raises the volume of the voice. It stays that way next time too."),
        "quieter": _("Lowers the volume of the voice. It stays that way next time too."),
        "change_character_echo": _("Turns on or off reading every character as you type. It stays that way "
                                  "next time too."),
        "change_word_echo": _("Turns on or off reading every word when you finish typing it. It stays that "
                               "way next time too."),
        "talk_to_assistant": _("Hold down the Grillo key and V, say what you want and let go: the assistant listens "
                              "and answers, and can also act for you. With «Grillo+V opens a conversation» on in the "
                              "settings, press it once instead: Grillo listens, answers and listens again, until you "
                              "press it again, say «that's all» or stay silent."),
        "ask": _("Type a question or a request to the assistant, who looks at the screen to answer."),
        "repeat_answer": _("Says the assistant's last answer again."),
        "cancel": _("Stops what the assistant is doing."),
        "describe_screen": _("Sends the screen to the model and tells you what is there."),
        "describe_image": _("Sends the model only the image or element you have reached and describes it to "
                               "you."),
        "summarize": _("Has the model summarize the page or document in front of you."),
        "help": _("Opens this window, with all the commands divided by topic."),
        "menu": _("Opens the Grillo menu: settings, commands, dictionary, history, overlay, speech paused, "
                  "reporting a problem, diagnostics, setup guide, update, going back to the previous version, exit."),
        "report_problem": _("Saves on the Desktop a file with what Grillo knows of the program you are in, ready to "
                            "paste in a chat with Control plus V. Pressed twice in a row, it records: do again what "
                            "does not work, then press it once more. Normally the file does not hold "
                            "what is on the screen or the keys you press, but have a look at it before you send it."),
        "update": _("Checks for a new version of Grillo and, if there is one, installs it."),
        "close": _("Closes Grillo. Asks you to press it a second time, so you do not close it by mistake."),
        "rotor_right": _("Turns the rotor to the next mode, for example from Headings to Links, and says the name "
                           "of the mode. The modes depend on where you are: on web pages headings, links, fields, "
                           "buttons and landmarks; in text fields characters, words and lines; always speed, "
                           "volume and echo. It uses the left Alt: the right Alt is AltGr."),
        "rotor_left": _("Turns the rotor to the previous mode and says the name of the mode."),
        "rotor_up": _("Goes to the previous item for the rotor mode (heading, link, character), or raises the rate "
                      "or the volume, or turns the echo on and off. What you change stays saved."),
        "rotor_down": _("Goes to the next item for the rotor mode (heading, link, character), or lowers the rate or "
                        "the volume, or turns the echo on and off. What you change stays saved."),
        "touchpad_mode": _("Turns the rotor on the touchpad on and off, with the VoiceOver gestures: the gestures "
                           'are in the topic "Rotor on the touchpad, gestures". While it is on, the touchpad and the '
                           "mouse do not move the pointer: Escape to leave. It needs Windows 11 and a precision "
                           "touchpad."),
    }
    if sys.platform == "darwin":
        table["report_problem"] = _("Saves on the Desktop a file with what Grillo knows of the program you are in, ready to "
                                    "paste in a chat with Command plus V. Pressed twice in a row, it records: do again what "
                                    "does not work, then press it once more. Normally the file does not hold "
                                    "what is on the screen or the keys you press, but have a look at it before you send it.")
        table["touchpad_mode"] = _("Turns the rotor on the trackpad on and off, with the VoiceOver gestures: the "
                                   'gestures are in the topic "Rotor on the touchpad, gestures". While it is on, the '
                                   "trackpad and the mouse do not move the pointer: Escape to leave. It needs a "
                                   "trackpad.")
        table["hand_to_voiceover"] = _("On the Mac, turns VoiceOver on and keeps Grillo silent, for the windows "
                                       "Grillo cannot read. Pressed again, it turns VoiceOver off and Grillo speaks "
                                       "again.")
    return table


# A short explanation per command: the window shows it under the list and the reader says it on arriving there.
EXPLANATIONS = TablePerLanguage(_explanations)



def argument_of(method: str) -> str | None:
    return next((name for name, methods in CATEGORIES if method in methods), None)


# --- keys chosen by the user ---------------------------------------------------------------------

# How the keys that are not a letter or a digit are said aloud.
def _names() -> dict[int, str]:
    return {VK["tab"]: "Tab", VK["invio"]: _("Enter"), VK["esc"]: "Esc", VK["spazio"]: _("Space"),
            VK["pagsu"]: _("Page up"), VK["paggiu"]: _("Page down"), VK["fine"]: _("End"), VK["inizio"]: _("Home"),
            VK["sinistra"]: _("left arrow"), VK["su"]: _("up arrow"), VK["destra"]: _("right arrow"),
            VK["giu"]: _("down arrow"), VK["canc"]: _("Delete"),
            0x08: "Backspace", 0x2D: "Ins", **{0x70 + i: f"F{i + 1}" for i in range(12)},
            # The keys next to the letters have a name that depends on the keyboard: here the American keyboard's,
            # and the Italian translation gives the Italian keyboard's.
            0xBA: _("semicolon key"), 0xBB: _("equals key"), 0xBC: _("comma key"), 0xBD: _("minus key"),
            0xBE: _("period key"), 0xBF: _("slash key"), 0xC0: _("grave accent key"), 0xDB: _("open bracket key"),
            0xDC: _("backslash key"), 0xDD: _("close bracket key"), 0xDE: _("apostrophe key"),
            0xE2: _("less than key")}


_NAMES = TablePerLanguage(_names)
UNASSIGNABLE = {0x10, 0x11, 0x12, 0x14, 0x2D, 0x5D, 0x91, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}  # modifiers and Grillo key


def key_name(key: Key | None) -> str:
    """How it is said aloud: "Control plus Shift plus K"."""
    if key is None:
        return _("no key")
    ctrl, shift, vk, *rest = key
    name = _NAMES.get(vk) or (chr(vk) if 0x30 <= vk <= 0x5A else _("key {code}").format(code=vk))
    return _plus(*[*([_("Control")] if ctrl else []), *([_("Shift")] if shift else []),
                  *([_("Alt")] if rest and rest[0] else []), name])


def main() -> dict[str, Key]:
    """The base key of each command (the one that has a name: the others are duplicates)."""
    return {method: key for key, (method, spoken, _) in COMMANDS.items() if spoken}


def descriptions() -> dict[str, str]:
    return {method: what for method, _, what in COMMANDS.values() if what}


def file() -> Path | None:
    from . import settings

    user = settings.SETTINGS.user_file
    return user.parent / "keys.json" if user else None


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
    data = migrate.translate_keys_file(data)  # the Italian command ids of 0.1.x too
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
    """The map the reader uses: the base keys, with the chosen ones in place of the main ones. A chosen
    key wins over whoever had it (the interface asks before removing it); the duplicates stay."""
    choices = custom() if choices is None else choices
    out = dict(COMMANDS)
    for method, key in choices.items():
        for t, (m, spoken, __) in list(out.items()):
            if m == method and spoken:
                del out[t]  # the main key from before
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
        (_("Up and down arrow"), _("one element at a time")),
        (_("Left and right arrow"), _("the character before and after, in the text of the element")),
        # The word: Control plus the arrows on the Mac changes desktop, so there it is Option.
        (_("Option plus left and right arrow") if sys.platform == "darwin" else _("Control plus left and right arrow"),
         _("the word before and after")),
        (_("Enter, Space"), _("activates the element")),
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


def _chart_keys() -> list[tuple[str, str]]:
    return [
        (_("Left arrow, right arrow"), _("the point before and the one after")),
        (_("Page up, Page down"), _("10 points back or forward")),
        (_("Home, End"), _("the oldest point and now")),
        (_("Up arrow, down arrow"), _("the series before and the one after, in a chart with more than one")),
        (_("Tab, Shift plus Tab"), _("the next chart and the previous one")),
        ("S", _("minimum, maximum, mean and trend")),
        (_("M, Shift plus M"), _("the highest point and the lowest one")),
        ("C", _("copies the data of the chart, to paste into a spreadsheet")),
        (_("Minus, plus"), _("the last 10 minutes and the last 60 seconds")),
        ("R", _("reads the chart again, with the newest values")),
        ("Esc", _("leaves the exploration")),
    ]


def _touchpad_gestures() -> list[tuple[str, str]]:
    return [
        (_("Rotate two fingers"), _("turn the rotor, one mode every 30 degrees or so: clockwise goes forward")),
        (_("One finger up or down"), _("like Grillo plus Alt plus up or down arrow")),
        (_("One finger right or left"), _("the element after or before")), (_("Double tap"), _("activates the element")),
        (_("Two-finger tap"), _("silences the voice")), ("Esc", _("leaves touchpad mode")),
    ]


def _always_keys() -> list[tuple[str, str]]:
    return [
        ("Control", _("silences the voice (any other key also stops the sentence)")),
        (_("Grillo key twice"), _("does its normal job, for example Caps Lock")),
        (_("Control plus Alt plus G"), _("starts Grillo when it is off, from anywhere")),
        (_("Y, or N or Escape"), _("in an assistant confirmation: confirms, or cancels")),
        (_("Arrow keys in text fields"), _("the character to the right and left, the line up and down, the word "
                                           "with Control")),
        (_("Shift with the arrows, Home, End, Page Up or Page Down in text fields"),
         _("the piece just selected or unselected, as in NVDA")),
        (_("Control plus A in text fields"), _("what is now selected")),
        (_("Caps Lock, Num Lock, Scroll Lock"), _("whether they are now on or off")),
    ]


def _without_grillo() -> list[tuple[str, str, list[tuple[str, str]], bool]]:
    """The keys without the Grillo key, which cannot be changed: the commands window shows them in read-only branches,
    after the topics, and the reader without an interface says them after the commands. Each branch is (topic, where they apply,
    keys with what they do, whether Shift with a letter goes backwards)."""
    return [
        (_("Web pages, without the Grillo key"), _("On web pages, in browse mode."), _web_keys(), True),
        (_("Screen review, without the Grillo key"), _("After Grillo plus Shift plus R, until you leave."),
         _review_keys(), False),
        (_("Chart exploration, without the Grillo key"), _("After Grillo plus Shift plus G, until you leave."),
         _chart_keys(), False),
        (_("Rotor on the touchpad, gestures"), _("After Grillo plus Shift plus T, on the touchpad."),
         _touchpad_gestures(), False),
        (_("Always, without the Grillo key"), _("They always work, while Grillo is on."), _always_keys(), False),
    ]


WITHOUT_GRILLO: Sequence[tuple[str, str, list[tuple[str, str]], bool]] = ListPerLanguage(_without_grillo)
