# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The file of «Report a problem»: the state of Grillo, what must not be in it taken out, where it is saved.

The content is plain English, like the logs: whoever develops Grillo reads it. It never holds keys, the user's name, the
computer's name or the texts of the screen (the logs hold only their length, see private_log.py; if the person turned the
texts on, texts_in_logs says it). See docs/faq.md.
"""

import contextlib
import getpass
import ipaddress
import logging
import os
import re
import socket
import sys
import threading
import unicodedata
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import core_launch, install_mode, model_urls, private_log, settings, version, voices
from .i18n import _, current_language
from .mac import report as mac_report  # it asks macOS only when it is called

log = logging.getLogger("grillo.report")

MOST = 2_000_000  # bytes of the file, at most: a chat takes it, a phone opens it
LOGS = ("supervisor", "reader", "braille", "assistant", "interface")
_LOG_BYTES = 1_200_000  # of a log, the last ones: the rotated logs stop before, errors-*.log never does
_LINE = 2000  # characters of a line of a log
_ROTATED = 3  # backupCount of the logs (__main__.py)
Section = tuple[str, str]

FOLDERID_DESKTOP = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"
FOLDERID_DOCUMENTS = "FDD39AD0-238F-46AF-ADB4-6C85480369C7"

# --- what is taken out ------------------------------------------------------------------------
# What is known to be harmless stays, the rest becomes a label: nobody can list what a message of an error may quote.

_EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+(?:@|%40)[\w-]+(?:\.[\w-]+)+", re.IGNORECASE)
# Keys that are not in the settings (any more): the known shapes, and what follows their usual names.
_KEYS = re.compile(r"\b(?:(?:sk|xai)-[\w-]{16,}|(?:gsk|hf|gh[pousr]|github_pat)_\w{16,}|AIza[\w-]{30,}|AKIA\w{12,}"
                   r"|eyJ[\w-]{10,}\.[\w.-]+)")
_AUTHORIZATION = re.compile(r"(\bauthorization[\"']?\s*[:=]\s*[\"']?)[^\"'\r\n]+", re.IGNORECASE)
_BEARER = re.compile(r"\b(bearer\s+)(?!<key>)[^\s\"',;]+", re.IGNORECASE)
_KEY_NAMES = (r"(?:(?:access|refresh|auth|id)[_-]?token|api[_-]?key|client[_-]?secret|passw(?:or)?d|passphrase|pwd|secret"
              r"|token|key)")
_KEY_QUOTED = re.compile(rf"(?<![^\W_])({_KEY_NAMES}[\"']?\s*[:=]\s*)([\"'])(?:(?!\2).)+\2", re.IGNORECASE)
_KEY_EQUALS = re.compile(rf"(?<![^\W_])({_KEY_NAMES}=)(?![\"'\s]|<key>)[^\s,;&\"')\]}}]+", re.IGNORECASE)
_PASSWORD_IS = re.compile(r"(?<![^\W_])((?:passw(?:or)?d|passphrase|pwd|secret|(?:access|refresh)[_-]?token|api[_-]?key):\s+)"
                          r"(?!(?:true|false|none|yes|no|set|-)\b|[\"'<])[^\s,;\"')\]}]+", re.IGNORECASE)
_URL = re.compile(r"\b(?!file:)[a-z][a-z0-9+.-]{0,20}://[^\s\"'<>]+", re.IGNORECASE)

# The extensions that are kept: the last part of a path up to one of them is the name of a file, spaces included.
_DOCUMENTS = ("docx? docm dotx? odt ods odp rtf txt pdf xlsx? xlsm csv tsv pptx? ppsx? epub md html? eml msg vcf ics jpe?g "
              "png gif bmp webp heic tiff? svg mp3 mp4 m4a wav flac ogg wma avi mkv mov wmv zip rar 7z").replace(" ", "|")
_PROGRAMS = "pyc?|pyd|dll|exe|msi|sys|bat|cmd|ps1|log|json|toml|ya?ml|ini|cfg|xml|db|sqlite|onnx|bin|tmp|lnk|tlb|so|dylib|mo|po"
_END = r"(?![\w\\/]|\.\w)"
_EXTENSION = re.compile(rf"\.(?:{_DOCUMENTS}|{_PROGRAMS}){_END}", re.IGNORECASE)
# Where a path starts: a disk, a folder of the network, a variable of Windows, a folder of the Mac.
_PATH = re.compile(r"(?:\\{2,}[?.]\\+(?:UNC\\+|[a-z]:[\\/]|(?=[^\\\s]))|(?:file:/+)?(?:(?<![^\W_])[a-z]:[\\/]|(?<![\w\\/>%])\\{2,}(?=[^\\\s])|%\w+%[\\/]"
                   r"|(?<![\w/.:%>])/(?:users|home|volumes|private|tmp|var|opt|usr|etc|applications|library|system|network)/"
                   r"|(?<![\w/.:%>])~[\w.-]*/)|file:/+(?=\S))"
                   r"(?P<rest>(?:(?!(?<![^\W_])[a-z]:[\\/])[^:*?\"<>|\r\n])*)", re.IGNORECASE)
# On the Mac only / and the end of the line cannot be in a name: the rest of the line may be part of it.
_PATH_MAC = re.compile(r"(?:file:/+|(?<![\w/.%])(?<!\w>)(?<!\b[a-z]:)(?:/(?=(?:users|home|volumes|private|tmp|var|opt|usr|etc|applications|library"
                       r"|system|network)/)|~[\w.-]*/))(?P<rest>[^\r\n]+)", re.IGNORECASE)
# Without a start: in quotes with spaces too, otherwise one word; two separators at least, and a letter (not a date).
_RELATIVE_QUOTED = re.compile(r"(?<!\w)(['\"])(?=[^'\"\r\n]*[^\W\d_])(?![<])[^'\"<>\r\n]*(?:[\\/]+[^'\"<>\\/\r\n]+){2,}\1")
_RELATIVE = re.compile(r"(?<![\w\\/>%.:()+-])(?=[\d_.()+\\/-]*[^\W\d_])[\w.()+-]+(?:[\\/]+[\w.()+-]+){2,}")
_PATH_ENCODED = re.compile(r"(?:(?<![^\W_])[a-z](?:%3a|:)(?:%5c|%2f)|%2f(?:users|home|volumes|private|tmp|var|opt|applications|library)%2f)"
                           r"[^\s\"']*", re.IGNORECASE)
# The files of Grillo and of Python: in their own folders, with names that have no spaces.
_OUR_FILE = (r"(?=[\\/]+(?:grillo|nativo|python|libs?|dlls|logs|modelli|tools|tests|\.venv|scripts|bin)"
             r"(?:[\\/]+[\w.+-]+)*[\\/]+[\w.+-]+\.(?:" + _PROGRAMS + r")(?![\w\\/]))")
_FILE_ERROR = re.compile(r"\[(?:Errno|WinError) -?\d+\]")
_QUOTED = re.compile(r"'((?:\\.|[^'\\\r\n])*)'|\"((?:\\.|[^\"\\\r\n])*)\"")
_QUOTED_FILE = re.compile(rf"(?<!\w)(['\"])[^'\"\\/<>\r\n]*(\.(?:{_DOCUMENTS}))\1", re.IGNORECASE)
# In quotes with an extension that is not one of these: a file, unless it is a name of a program (grillo.reader).
_QUOTED_OTHER = re.compile(r"(?<!\w)(['\"])([^'\"\\/<>\r\n:]*)\.[a-z][a-z0-9]{1,9}\1", re.IGNORECASE)
_MODULES = {"grillo", "comtypes", "win32com", "numpy", "onnxruntime", "openai", "httpx", "sounddevice", "piper", "PySide6",
            "kokoro_onnx", "faster_whisper", "ctranslate2", "huggingface_hub", "google", *sys.stdlib_module_names,
            *(key.partition(".")[0] for key in settings.SCHEMA)}
_BARE_FILE = re.compile(rf"(?<![\w.()+>-])[\w(+-][\w.()+-]*(\.(?:{_DOCUMENTS})){_END}", re.IGNORECASE)
# Names that say nothing of anyone, and that the logs are full of.
_COMMON = {"grillo", "windows", "reader", "user", "utente", "admin", "administrator", "desktop", "log"}
# The same for a setting, and for the word put in place of a key where none is needed: services and parts of Grillo.
_OWN_WORDS = _COMMON | {"none", "dummy", "local", "localhost", "lm-studio", "lm_studio", *settings.SERVICES,
                        *(f.stem.lower() for f in Path(__file__).parent.glob("*.py"))}


def address(url: str) -> str:
    """Of an address only the protocol and the host; of one of the local network, whose names people choose, nothing."""
    try:
        parts = urlsplit(url if "://" in url else f"//{url}")
        host = parts.hostname or ""
    except ValueError:
        return "address not valid"
    if not host:
        return "address not valid"
    try:
        return "address in numbers" if ipaddress.ip_address(host.partition("%")[0]).is_global else "local address"
    except ValueError:
        pass
    if "." not in host or host.endswith((".local", ".lan", ".home", ".internal", ".localhost", ".localdomain", ".arpa")):
        return "local address"
    return f"{parts.scheme}://{host}" if parts.scheme else host


def _word(name: str) -> re.Pattern | None:
    """The name as a whole word (letters and digits), None if it is too short or common to be taken out."""
    name = name.strip()
    if len(name) < 3 or name.lower() in _COMMON:
        return None
    return re.compile(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", re.IGNORECASE)


def _without_name(rest: str, quoted: bool) -> str:
    """What stays of a path: the extension, and what follows it. quoted: rest ends where the name does, so an extension
    before the end is part of the name («Report v2.pdf of Anna.pages») and nothing of it stays."""
    for found in _EXTENSION.finditer(rest, max(rest.rfind("\\"), rest.rfind("/")) + 1):
        if not quoted or found.end() == len(rest):
            return f"<path>{found[0].lower()}{rest[found.end():]}"
    return "<path>"


def _path(m: re.Match) -> str:
    """Of a path only the extension. Without a known one it goes to the end of the line: where a name with spaces ends
    is not known."""
    rest, after = m["rest"], ""
    quote = m.string[m.start() - 1] if m.start() else ""
    quoted = quote == '"' == m.string[m.end():m.end() + 1]  # rest never holds a "
    if quote == "'" and (end := re.search(r"(?<!\\)'(?!\w)", rest)):
        rest, after, quoted = rest[:end.start()], rest[end.start():], True
    return _without_name(rest, quoted) + after


def _path_mac(m: re.Match) -> str:
    """The same for _PATH_MAC: up to the quote that closes it, if it is in quotes, then whatever follows."""
    rest, after, quoted = m["rest"], "", False
    quote = m.string[m.start() - 1] if m.start() else ""
    if quote in ("'", '"') and (end := re.search(rf"(?<!\\){quote}(?!\w)", rest)):
        rest, after, quoted = rest[:end.start()], rest[end.start():], True
    return _without_name(rest, quoted) + _PATH_MAC.sub(_path_mac, after)


def _relative(m: re.Match) -> str:
    quote = m[0][0] if m[0][0] in "'\"" else ""
    found = re.search(rf"\.(?:{_DOCUMENTS}|{_PROGRAMS})$", m[0].strip("'\""), re.IGNORECASE)
    return f"{quote}<path>{found[0].lower() if found else ''}{quote}"


def _other_file(m: re.Match) -> str:
    name = m[2]
    known = re.search(rf"\.(?:{_PROGRAMS})$", m[0][1:-1], re.IGNORECASE)
    if " " not in name and (known or name.partition(".")[0] in _MODULES):
        return m[0]
    return f"{m[1]}<file>{known[0].lower() if known else ''}{m[1]}"


def _files_of_error(line: str) -> str:
    """[Errno 2] No such file or directory: 'name': what is in quotes is the name of a file, whatever it looks like."""
    if not (error := _FILE_ERROR.search(line)):
        return line

    def name(m: re.Match) -> str:
        inside = m[1] if m[1] is not None else m[2]
        if inside.startswith(("<path>", "<Grillo>", "<Python>")):
            return m[0]
        found = re.search(rf"\.(?:{_DOCUMENTS}|{_PROGRAMS})$", inside, re.IGNORECASE)
        return f"{m[0][0]}<file>{found[0].lower() if found else ''}{m[0][0]}"

    return line[:error.end()] + _QUOTED.sub(name, line[error.end():])


def _ours(folder: str) -> re.Pattern | None:
    """Grillo's folder, or Python's, however it is written (one or two backslashes, any case), before one of their files."""
    parts = [re.escape(p) for p in re.split(r"[\\/]+", folder) if p]
    if len(parts) < 2:
        return None  # a whole disk
    return re.compile((r"[\\/]+" if folder[0] in "\\/" else "") + r"[\\/]+".join(parts) + _OUR_FILE, re.IGNORECASE)


def _redact(text: str, users: Iterable[str], computers: Iterable[str], secrets: Iterable[str],
            hidden: Iterable[str] = ()) -> str:
    # An accent can be a character of its own or part of the letter: macOS writes both.
    text = unicodedata.normalize("NFC", text)
    users, computers, secrets, hidden = ([unicodedata.normalize("NFC", v) for v in values]
                                         for values in (users, computers, secrets, hidden))
    # The longest first: a name inside another one would leave the rest of it.
    for secret in sorted({v for v in secrets if len(v) >= 4 and v.lower() not in _OWN_WORDS}, key=len, reverse=True):
        text = text.replace(secret, "<key>")
    text = _URL.sub(lambda m: address(m[0]), text)  # before the values below: part of an address would leave the rest
    for value in sorted({v for v in hidden if len(v) >= 4 and v.lower() not in _OWN_WORDS}, key=len, reverse=True):
        # As a whole word, with what follows it in an address.
        text = re.sub((r"(?<![^\W_])" if value[0].isalnum() else "") + re.escape(value)
                      + (r"(?![^\W_])" if value[-1].isalnum() else "") + r"(?:[:/?][^\s\"'<>]*)?", "<setting>", text,
                      flags=re.IGNORECASE)
    text = _KEYS.sub("<key>", text)
    text = _AUTHORIZATION.sub(r"\1<key>", text)
    text = _BEARER.sub(r"\1<key>", text)
    text = _KEY_QUOTED.sub(r"\1\2<key>\2", text)
    text = _KEY_EQUALS.sub(r"\1<key>", text)
    text = _PASSWORD_IS.sub(r"\1<key>", text)
    text = _EMAIL.sub("<email>", text)
    for folder, instead in sorted({(str(settings.ROOT), "<Grillo>"), (sys.base_prefix, "<Python>"), (sys.prefix, "<Python>")},
                                  key=lambda f: len(f[0]), reverse=True):
        if ours := _ours(unicodedata.normalize("NFC", folder)):
            text = ours.sub(instead, text)
    if sys.platform == "darwin":
        text = _PATH_MAC.sub(_path_mac, text)
    text = _PATH.sub(_path, _PATH_ENCODED.sub("<path>", text))
    text = _RELATIVE.sub(_relative, _RELATIVE_QUOTED.sub(_relative, text))
    if "[Errno" in text or "[WinError" in text:
        text = "\n".join(map(_files_of_error, text.split("\n")))
    text = _QUOTED_FILE.sub(lambda m: f"{m[1]}<file>{m[2].lower()}{m[1]}", text)
    text = _QUOTED_OTHER.sub(_other_file, text)
    text = _BARE_FILE.sub(lambda m: f"<file>{m[1].lower()}", text)
    for names, instead in ((computers, "<computer>"), (users, "<user>")):
        for name in sorted(set(names), key=len, reverse=True):
            if word := _word(name):
                text = word.sub(instead, text)
    return text


def redact(text: str, user: str, computer: str, secrets: Iterable[str]) -> str:
    """text without the paths, the user's and the computer's name, the keys, the email addresses; of the addresses the host."""
    return _redact(text, [user], [computer], secrets)


def identity() -> tuple[list[str], list[str]]:
    """The names of the user and those of this computer."""
    users = [Path.home().name, os.environ.get("USERNAME", "")]
    try:
        users.append(getpass.getuser())
    except (OSError, KeyError, ImportError):
        pass
    computers = [socket.gethostname(), os.environ.get("COMPUTERNAME", "")]
    if sys.platform == "darwin":
        more_users, more_computers = mac_report.names()
        return users + more_users, mac_report.telling(computers + more_computers)
    return users, computers


def _secrets() -> list[str]:
    return [str(settings.SETTINGS.value(k) or "") for k, spec in settings.SCHEMA.items() if spec.kind == "segreto"]


def _hidden() -> list[str]:
    """The values that the settings of the report do not say: a log may repeat them."""
    out = []
    for key, spec in settings.SCHEMA.items():
        value = str(settings.SETTINGS.value(key) or "") if spec.kind == "testo" else ""
        if value and _setting(key) != value:
            out.append(value)
            if _setting(key) == "local address":
                with contextlib.suppress(ValueError):
                    host = urlsplit(value if "://" in value else f"//{value}").hostname or ""
                    out += [host] if host.lower() not in ("localhost", "127.0.0.1") else []
    return out


def clean(text: str) -> str:
    """redact, with the names of this computer and what the settings hold."""
    users, computers = identity()
    text = _redact(text, users, computers, _secrets(), _hidden())
    return mac_report.without_owner(text) if sys.platform == "darwin" else text


# --- the state of Grillo ------------------------------------------------------------------------

_WHO = {"nucleo": "core", "assistente": "assistant", "interfaccia": "interface"}


def _windows() -> str:
    """The version of the system. Not platform.platform(): on Windows it asks WMI, which may not answer."""
    if sys.platform != "win32":
        return f"not Windows ({sys.platform})"
    import winreg

    v = sys.getwindowsversion()
    extra = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            for name in ("UBR", "DisplayVersion", "EditionID"):
                try:
                    extra.append(f"{name} {winreg.QueryValueEx(key, name)[0]}")
                except OSError:
                    pass
    except OSError:
        pass
    return f"{v.major}.{v.minor} build {v.build}" + (f" ({', '.join(extra)})" if extra else "")


def _about() -> str:
    engine = settings.read("reader.engine")
    voice = f"reader.voice_{engine}"
    chosen = voice in settings.SCHEMA and settings.read(voice)
    system = mac_report.facts() if sys.platform == "darwin" else (
        f"Windows: {_windows()}",
        f"Install: {'all users' if install_mode.all_users() else 'per user'}",
        f"Token: {core_launch.token_kind()} (elevated: Grillo runs as administrator)")
    return "\n".join((
        f"Version: {version.VERSION}, base {version.BASE}", *system,
        f"Language: {current_language()}",
        f"Voice: {_setting('reader.engine')}, {_setting(voice) if chosen else 'the default one'}",
        f"Texts in the logs: {'YES' if settings.read('security.log_texts') else 'no'}"))


def _process(p: dict) -> str:
    state = ("stopped, too many crashes" if p.get("rinuncia") else "stopped" if not p.get("vivo")
             else "running" if p.get("collegato", True) else "running, not connected")
    return (f"{_WHO.get(p.get('chi'), p.get('chi'))}: {state}, process {p.get('pid') or '-'}, starts {p.get('avvii')}, "
            f"last exit code {'-' if p.get('ultimo_codice') is None else p['ultimo_codice']}"
            + (f", apps started as administrator: {p['ui_access']}" if p.get("ui_access") else ""))


# The values in free text that say nothing of the person. Of a model, a name made only of these words, sizes and versions.
_MODEL_WORDS = set("""gpt chatgpt oss claude sonnet opus haiku fable gemini gemma llama qwen qwq mistral mixtral ministral
    magistral codestral devstral pixtral deepseek phi glm kimi grok jev command nova whisper mmarco minilm minilmv
    openai anthropic google meta mistralai moonshotai cohere microsoft nvidia nemotron x ai z
    mini nano pro max plus flash lite turbo fast large medium small tiny base preview latest instruct it chat coder code
    vision vl audio think thinking reasoning reasoner exp experimental free distil distill en r v k o l m a e b""".split())
_MODEL = re.compile(r"[\w./:-]{1,80}", re.ASCII)
_MICROSOFT_VOICE = re.compile(r"Microsoft [A-Z][a-z]+(?: Desktop| Mobile)?(?: - [A-Z][a-z]+ ?\([A-Z][A-Za-z ]+\))?")
_APPLE_VOICE = re.compile(r"com\.apple\.(?:voice|ttsbundle|eloquence|speech\.synthesis\.voice)\.[\w.-]+")  # not a Personal Voice
_DEVICES = ("listening.microphone", "audio.speech_output")


def _known_model(value: str) -> bool:
    return bool(_MODEL.fullmatch(value)) and all(
        word.lower() in _MODEL_WORDS for word in re.findall(r"[A-Za-z]+", value))


def _free_text(key: str, value: str) -> str:
    """A setting in free text: what is known to be harmless, or its length."""
    spec = settings.SCHEMA[key]
    if key in _DEVICES:
        return "chosen"
    if key.rsplit(".", 1)[1] in ("url", "typesafe_url"):
        return address(value)
    if (value == spec.default or value in (spec.choices or ()) or (spec.data_format and re.fullmatch(spec.data_format, value))
            or value in {v["nome"] for v in model_urls.ALL_PIPER_VOICES} | {v for v, __ in voices.KOKORO_VOICE_CHOICES}
            or (key.startswith("reader.voice_") and (_MICROSOFT_VOICE.fullmatch(value) or _APPLE_VOICE.fullmatch(value)))
            or (key.rsplit(".", 1)[1] in ("model", "local_model", "jev_model", "whisper") and _known_model(value))):
        return value
    return f"<{len(value)} characters>"


def _setting(key: str) -> str:
    value, kind = settings.SETTINGS.value(key), settings.SCHEMA[key].kind
    if kind == "segreto":
        return "set" if value else "-"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return str(value)
    if value in ("", None):
        return "default" if key in _DEVICES else "(empty)"
    return _free_text(key, str(value))


def log_folders() -> list[Path]:
    """The folder of the logs and, if it is another one, that of avvio.log (avvio.py always writes it there)."""
    folders = [install_mode.data_dir() / "logs"]
    if local := os.environ.get("LOCALAPPDATA"):
        folders.append(Path(local) / "Grillo" / "logs")
    return list(dict.fromkeys(folders))


# The lines that Grillo writes at the start of a process (settings.tell, then private_log.tell).
_START = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} \w+ grillo\.settings: Settings: ")
_SETTINGS_LINE = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} \w+ grillo\.settings: ")
_TOLD = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}) \w+ grillo\.private_log: "
                   rf"({re.escape(private_log.TEXTS_ON)}|{re.escape(private_log.TEXTS_OFF)})")
_TIME = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}(?= )")
_SETTING_WARNING = re.compile(r"(.{23} (?:WARNING|ERROR) grillo\.settings: )(Setting [a-z_.]+ \(from \w+\): )?.*")
_LEFT_OUT = "older lines left out: it is not known whether they hold texts of the screen"


def _lines(path: Path) -> tuple[list[str], bool]:
    """The last lines of a log, and whether the first one is the first of the file."""
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - _LOG_BYTES))
        lines = f.read().decode("utf-8", "replace").splitlines()
    return (lines[1:], False) if size > _LOG_BYTES else (lines, True)


def _history(path: Path) -> tuple[list[str], set[int]]:
    """The lines of a log with those of the rotated ones before, from the oldest, and which ones are the first of a file.
    OSError if the log is not there."""
    pieces = [_lines(path)]
    for i in range(1, _ROTATED + 1):
        try:
            pieces.insert(0, _lines(path.with_name(f"{path.name}.{i}")))
        except OSError:
            break
    return _join(pieces)


def _join(pieces: list[tuple[list[str], bool]]) -> tuple[list[str], set[int]]:
    lines, firsts = [], set()
    for more, first in pieces:
        if first:
            firsts.add(len(lines))
        lines += more
    return lines, firsts


def _told(lines: list[str], firsts: set[int]) -> list[str | None]:
    """For each line of a log whether the texts were on: TEXTS_ON, TEXTS_OFF, None if the log does not say.

    The versions up to 0.2.21 never said it. Every start of a process begins with the line of the settings: from there
    nothing is known again, until the line of private_log, which this version writes right after the settings, and as the
    first one of a file (firsts). Anywhere else, where nothing is known, it may be a piece of a text on many lines."""
    out: list[str | None] = []
    state, start = None, None  # start: where the lines of the settings began, as long as nothing else follows them
    for i, line in enumerate(lines):
        if (told := _TOLD.fullmatch(line)) and (state or start is not None or i in firsts):
            state = told[2]
            if start is not None:
                out[start:] = [state] * (i - start)
            start = None
        elif _START.match(line):
            state, start = None, i
        elif not _SETTINGS_LINE.match(line):
            start = None
        out.append(state)
    return out


def _marks(path: Path) -> tuple[set[str], str]:
    """Of the log of a whole process, after the last line of which it is not known whether it holds texts: the lines of
    state, and the time of the first line ("~", after every time, if there is none)."""
    try:
        lines, firsts = _history(path)
    except OSError:
        return set(), "~"
    told = _told(lines, firsts)
    known = lines[max((i for i, state in enumerate(told) if state is None), default=-1) + 1:]
    return ({line for line in known if _TOLD.fullmatch(line)},
            next((time[0] for line in known if (time := _TIME.match(line))), "~"))


def _told_by(main: Path, lines: list[str], firsts: set[int]) -> list[str | None]:
    """_told for a log without the line of the settings (braille.log, errors-*.log): it is known from a line of state that
    is also, with the same time, in the log of the same process, or from the first one of a file that started later."""
    marks, since = _marks(main)
    for i, line in enumerate(lines):
        if line in marks or (i in firsts and (m := _TOLD.fullmatch(line)) and m[1] >= since):
            return [None] * i + _told(lines[i:], {0})
    return [None] * len(lines)


def _written(lines: list[str]) -> list[str]:
    """The lines as they go in the report: shorter, and without the value a setting was wrong for."""
    return [_SETTING_WARNING.sub(lambda m: f"{m[1]}{m[2] or ''}<not written>", line[:_LINE]) for line in lines]


def log_tail(path: Path, n: int, main: Path | None = None) -> str:
    """The last n lines of a log, rotated ones included, without those of which it is not known whether they hold texts.
    If the texts had been turned on before these lines, the first line says so: texts_in_logs must not miss it.

    main: for a log without the line of the settings (braille.log, errors-*.log), the log of the same process."""
    try:
        lines, firsts = _history(path)
    except FileNotFoundError:
        return "(no log)"
    except OSError as e:
        return f"(not readable: {type(e).__name__})"
    told = _told_by(main, lines, firsts) if main else _told(lines, firsts)
    known = [i for i, state in enumerate(told) if state]
    tail = known[-n:]
    out = _written([lines[i] for i in tail])
    if tail and told[tail[0]] == private_log.TEXTS_ON and private_log.TEXTS_ON not in out[0]:
        out.insert(0, f"({private_log.TEXTS_ON}: turned on before these lines)")
    if len(known) < len(lines) and len(known) <= n:
        out.insert(0, f"({len(lines) - len(known)} {_LEFT_OUT})")
    return "\n".join(out)


Mark = tuple[int, int] | None  # the file (its number on the disk) and the position in it; None: there was no log


def log_mark(path: Path) -> Mark:
    """Where a log ends now, for log_since."""
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_ino, st.st_size


def log_since(path: Path, mark: Mark) -> str:
    """What was written in a log after mark, also if it has rotated in the meantime (the old file keeps its number),
    without the lines of which it is not known whether they hold texts."""
    pieces: list[tuple[list[str], bool]] = []
    before: list[str] = []

    def lines_of(data: bytes) -> list[str]:
        return data.decode("utf-8", "replace").splitlines()

    try:
        for i in range(_ROTATED + 1):
            f = path if i == 0 else path.with_name(f"{path.name}.{i}")
            if mark is None and i:
                break  # a log born after the mark
            data = f.read_bytes()
            here = mark is not None and f.stat().st_ino == mark[0]
            if here:
                before = lines_of(data[:mark[1]])
                pieces[:0] = [(before, True), (lines_of(data[mark[1]:]), False)]
                break
            pieces.insert(0, (lines_of(data), True))
    except FileNotFoundError:
        if not pieces:
            return "(no log)"
    except OSError as e:
        return f"(not readable: {type(e).__name__})"
    whole, firsts = _join(pieces)
    told = _told(whole, firsts)[len(before):]
    lines = _written([line for line, state in zip(whole[len(before):], told, strict=True) if state])
    if told and told[0] == private_log.TEXTS_ON:
        lines.insert(0, f"({private_log.TEXTS_ON}: turned on before these lines)")
    if unknown := told.count(None):
        lines.insert(0, f"({unknown} {_LEFT_OUT})")
    return "\n".join(lines)


# settings.ORIGINS, as the file says them.
_ORIGINS = {"bloccata": "fixed by the administrator", "ambiente": "environment variable", "utente": "set by the user",
            "criteri": "default of the administrator", "predefinita": "default", "credenziali": "stored key",
            "manca": "not there"}


def _start_log(path: Path, n: int) -> str:
    """avvio.log: avvio.py writes it before Grillo is there, and only its own sentences and the errors of a start."""
    try:
        return "\n".join(_written(_lines(path)[0][-n:]))
    except FileNotFoundError:
        return "(no log)"
    except OSError as e:
        return f"(not readable: {type(e).__name__})"


def state_sections(processes: list[dict], log_lines: int = 200) -> list[Section]:
    """Version, system, processes (Supervisor.state), settings and the last lines of the logs: (title, text)."""
    lines = [f"{k} = {_setting(k)} ({_ORIGINS[settings.SETTINGS.origin(k)]})" for k in settings.SCHEMA]
    lines += [f"Problem: {key}" for key in settings.SETTINGS.problems]  # not its words: they quote the value
    sections = [("Grillo", _about()),
                ("Processes", "\n".join(map(_process, processes)) or "(the supervisor did not say)"),
                ("Settings", "\n".join(lines))]
    folders = log_folders()
    sections += [(f"{name}.log", log_tail(folders[0] / f"{name}.log", log_lines,
                                          folders[0] / "reader.log" if name == "braille" else None)) for name in LOGS]
    start = next((f / "avvio.log" for f in folders if (f / "avvio.log").exists()), folders[0] / "avvio.log")
    sections.append(("avvio.log", _start_log(start, log_lines)))
    sections += [(f.name, log_tail(f, log_lines, f.with_name(f.name.removeprefix("errors-"))))
                 for f in sorted(folders[0].glob("errors-*.log"))]
    return sections


def texts_in_logs(sections: list[Section]) -> bool:
    """The texts of the screen may be in the logs of these sections: they are on now, or were in those lines."""
    return bool(settings.read("security.log_texts")) or any(private_log.TEXTS_ON in text for __, text in sections)


def warnings(sections: list[Section]) -> list[str]:
    """What whoever sends the report must know, for its first lines."""
    return ["THE LOGS HOLD TEXTS FROM THE SCREEN: read this report before you send it." if texts_in_logs(sections)
            else "The texts of the screen are not here, only their length. The keys pressed are not recorded.",
            "An error message in the logs may quote a piece of a text: have a look before you send it."]


# --- one file ---------------------------------------------------------------------------------------

def _size(text: str) -> int:
    return len(text.encode("utf-8", "replace"))


def _shorten(text: str, most: int) -> str:
    """The last lines of text that stay in `most` bytes, and how many were left out."""
    if _size(text) <= most:
        return text
    kept = text.encode("utf-8", "replace")[-max(0, most - 60):].decode("utf-8", "ignore")
    kept = kept.partition("\n")[2] or kept
    return f"({text.count(chr(10)) - kept.count(chr(10))} older lines left out)\n{kept}"


def compose(sections: list[Section], notes: list[str]) -> str:
    """The file: the notes, then the sections. Over MOST bytes the longest logs lose their oldest lines; the other
    sections only if that is not enough."""
    sections = list(sections)
    head = "\n".join(["Grillo report", *notes, ""])
    room = MOST - _size(head) - 3 - sum(_size(title) + 12 for title, __ in sections)
    for shortened in ([i for i, (t, __) in enumerate(sections) if t.endswith(".log")], list(range(len(sections)))):
        sizes = [_size(text) for __, text in sections]
        left = room - sum(s for i, s in enumerate(sizes) if i not in shortened)
        if sum(sizes) <= room:
            break
        # Each of the short ones stays whole, the long ones share what is left.
        most = 0
        for n, size in enumerate(sorted(sizes[i] for i in shortened)):
            most = max(0, left // (len(shortened) - n))
            if size > most:
                break
            left -= size
        for i in shortened:
            sections[i] = (sections[i][0], _shorten(sections[i][1], max(most, 100)))
    return head + "".join(f"\n=== {title} ===\n{text}\n" for title, text in sections)


def folders() -> list[tuple[Path, str]]:
    """Where the file goes, in order: the Desktop as Windows knows it (also moved to OneDrive), Documents, Grillo's."""
    if sys.platform == "darwin":
        return mac_report.folders(Path.home(), install_mode.data_dir())
    out = [(install_mode.known_folder(FOLDERID_DESKTOP), "desktop"),
           (install_mode.known_folder(FOLDERID_DOCUMENTS), "documents"),
           (Path(os.environ.get("LOCALAPPDATA") or install_mode.data_dir()) / "Grillo" / "segnalazioni", "grillo")]
    return [(folder, where) for folder, where in out if folder]


def _write_new(folder: Path, name: str, data: bytes) -> Path:
    """A new file, never one that is there, nor what a link in its place points to."""
    for n in range(1, 100):
        path = folder / (f"{name}.txt" if n == 1 else f"{name} ({n}).txt")
        if os.path.lexists(path):  # on Windows O_EXCL alone follows a link to a file that is not there
            continue
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        except FileExistsError:
            continue
        try:
            while data:
                data = data[os.write(fd, data):]
        except OSError:
            os.close(fd)
            path.unlink(missing_ok=True)
            raise
        os.close(fd)
        return path
    raise FileExistsError(name)


def _administrator() -> bool:
    return core_launch.token_kind() == "elevated"


def save(text: str, when: datetime, closing: threading.Event | None = None) -> tuple[Path, str]:
    """Saves the file and says where: "desktop", "documents" or "grillo". OSError if there is no place. closing: Grillo is
    closing, and there is no time for a folder that does not answer (on the Mac)."""
    name = _("Grillo report {when}.txt").format(when=f"{when:%Y-%m-%d %H-%M}").removesuffix(".txt")
    data = text.encode("utf-8-sig", "replace")
    for folder, where in folders():
        if _administrator() and (os.path.islink(folder) or os.path.isjunction(folder)):
            # Any program of the user can make one, and would choose where an administrator writes.
            log.warning("The report was not saved in %s: the folder is a link", where)
            continue

        def write(folder=folder, where=where) -> Path:
            if where == "grillo":
                folder.mkdir(parents=True, exist_ok=True)
            return _write_new(folder, name, data)

        try:
            return mac_report.write_in_time(write, closing) if sys.platform == "darwin" else write(), where
        except OSError as e:
            log.warning("The report was not saved in %s: %s", where, type(e).__name__)
    raise OSError("no folder for the report")
