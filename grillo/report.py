# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The file of «Report a problem»: the state of Grillo, what must not be in it taken out, where it is saved.

The content is plain English, like the logs: whoever develops Grillo reads it. It never holds keys, the user's name, the
computer's name or the texts of the screen (the logs hold only their length, see private_log.py; if the person turned the
texts on, texts_in_logs says it). See docs/faq.md.
"""

import getpass
import logging
import os
import re
import socket
import sys
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from . import core_launch, install_mode, private_log, settings, version
from .i18n import _, current_language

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

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Keys that are not in the settings (any more): the known shapes, and those in an address.
_KEYS = re.compile(r"\b(?:sk-[\w-]{16,}|gsk_\w{16,}|AIza[\w-]{30,})")
_KEY_IN_URL = re.compile(r"([?&](?:api[_-]?key|key|token)=)[^&\s\"']+", re.IGNORECASE)
# The folder of a person: another account, or the short name Windows gives to a folder (MARIOR~1).
_PEOPLE = re.compile(r"([a-z]:[\\/]+(?:users|utenti)[\\/]+)(?!(?:public|default|all users)[\\/])(?!<user>)"
                     r"[^\\/:*?\"<>|\r\n]+(?=[\\/])", re.IGNORECASE)
# Names that say nothing of anyone, and that the logs are full of.
_COMMON = {"grillo", "windows", "reader", "user", "utente", "admin", "administrator", "desktop", "log"}


def _word(name: str) -> re.Pattern | None:
    """The name as a whole word (letters and digits), None if it is too short or common to be taken out."""
    name = name.strip()
    if len(name) < 3 or name.lower() in _COMMON:
        return None
    return re.compile(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", re.IGNORECASE)


def _folder(home: str) -> re.Pattern | None:
    """The home folder however it is written: one or two backslashes, slashes, %20, any case."""
    parts = [p for p in re.split(r"[\\/]+", home) if p]
    if len(parts) < 2:
        return None  # not known, or a whole disk
    words = [re.escape(p).replace(r"\ ", "(?: |%20)") for p in parts]
    return re.compile((r"[\\/]" if home[0] in "\\/" else "") + r"[\\/]+".join(words) + r"(?![^\W_])", re.IGNORECASE)


def _redact(text: str, users: Iterable[str], home: str, computers: Iterable[str], secrets: Iterable[str]) -> str:
    # The longest first: a name inside another one would leave the rest of it.
    for secret in sorted({s for s in secrets if len(s) >= 4}, key=len, reverse=True):
        text = text.replace(secret, "<key>")
    text = _KEY_IN_URL.sub(r"\1<key>", _KEYS.sub("<key>", text))
    text = _EMAIL.sub("<email>", text)
    if folder := _folder(home):
        text = folder.sub("%USERPROFILE%", text)
    text = _PEOPLE.sub(r"\1<user>", text)
    for names, instead in ((computers, "<computer>"), (users, "<user>")):
        for name in sorted(set(names), key=len, reverse=True):
            if word := _word(name):
                text = word.sub(instead, text)
    return text


def redact(text: str, user: str, home: str, computer: str, secrets: Iterable[str]) -> str:
    """text without the home folder, the user's and the computer's name, the keys and the email addresses."""
    return _redact(text, [user], home, [computer], secrets)


def identity() -> tuple[list[str], str, list[str]]:
    """The names of the user, the home folder and the names of this computer."""
    home = str(Path.home())
    users = [Path(home).name, os.environ.get("USERNAME", "")]
    try:
        users.append(getpass.getuser())
    except (OSError, KeyError, ImportError):
        pass
    return users, home, [socket.gethostname(), os.environ.get("COMPUTERNAME", "")]


def _secrets() -> list[str]:
    return [str(settings.SETTINGS.value(k) or "") for k, spec in settings.SCHEMA.items() if spec.kind == "segreto"]


def clean(text: str) -> str:
    """redact, with the names of this computer and the keys in the settings."""
    users, home, computers = identity()
    return _redact(text, users, home, computers, _secrets())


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
    voice = settings.read(f"reader.voice_{engine}") if f"reader.voice_{engine}" in settings.SCHEMA else ""
    return "\n".join((
        f"Version: {version.VERSION}, base {version.BASE}",
        f"Windows: {_windows()}",
        f"Install: {'all users' if install_mode.all_users() else 'per user'}, {settings.ROOT}",
        f"Token: {core_launch.token_kind()} (elevated: Grillo runs as administrator)",
        f"Language: {current_language()}",
        f"Voice: {engine}, {voice or 'the default one'}",
        f"Texts in the logs: {'YES' if settings.read('security.log_texts') else 'no'}"))


def _process(p: dict) -> str:
    state = ("stopped, too many crashes" if p.get("rinuncia") else "stopped" if not p.get("vivo")
             else "running" if p.get("collegato", True) else "running, not connected")
    return (f"{_WHO.get(p.get('chi'), p.get('chi'))}: {state}, process {p.get('pid') or '-'}, starts {p.get('avvii')}, "
            f"last exit code {'-' if p.get('ultimo_codice') is None else p['ultimo_codice']}"
            + (f", apps started as administrator: {p['ui_access']}" if p.get("ui_access") else ""))


def _setting(key: str) -> str:
    value = settings.SETTINGS.value(key)
    if settings.SCHEMA[key].kind == "segreto":
        return "set" if value else "-"
    return {True: "yes", False: "no", "": "(empty)"}.get(value, str(value)) if isinstance(value, (bool, str)) else str(value)


def log_folders() -> list[Path]:
    """The folder of the logs and, if it is another one, that of avvio.log (avvio.py always writes it there)."""
    folders = [install_mode.data_dir() / "logs"]
    if local := os.environ.get("LOCALAPPDATA"):
        folders.append(Path(local) / "Grillo" / "logs")
    return list(dict.fromkeys(folders))


def _lines(path: Path) -> list[str]:
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - _LOG_BYTES))
        lines = f.read().decode("utf-8", "replace").splitlines()
    return [line[:_LINE] for line in (lines[1:] if size > _LOG_BYTES else lines)]


def _last_told(lines: list[str]) -> str | None:
    """Whether the texts were on at the end of these lines: TEXTS_ON, TEXTS_OFF, None if they do not say."""
    for line in reversed(lines):
        for told in (private_log.TEXTS_ON, private_log.TEXTS_OFF):
            if told in line:
                return told
    return None


def log_tail(path: Path, n: int) -> str:
    """The last n lines of a log, with those of the rotated one before if it has just started again. If the texts had
    been turned on before these lines, the first line says so: texts_in_logs must not miss it."""
    try:
        lines = _lines(path)
    except FileNotFoundError:
        return "(no log)"
    except OSError as e:
        return f"(not readable: {type(e).__name__})"
    told = None
    for i in range(1, _ROTATED + 1):
        told = _last_told(lines[:-n])
        if told and len(lines) >= n:
            break
        try:
            lines = _lines(path.with_name(f"{path.name}.{i}")) + lines
        except OSError:
            break
    else:
        told = _last_told(lines[:-n])
    tail = lines[-n:]
    if told == private_log.TEXTS_ON:
        tail.insert(0, f"({private_log.TEXTS_ON}: turned on before these lines)")
    return "\n".join(tail)


Mark = tuple[int, int] | None  # the file (its number on the disk) and the position in it; None: there was no log


def log_mark(path: Path) -> Mark:
    """Where a log ends now, for log_since."""
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_ino, st.st_size


def log_since(path: Path, mark: Mark) -> str:
    """What was written in a log after mark, also if it has rotated in the meantime (the old file keeps its number)."""
    out, before = [], []
    try:
        for i in range(_ROTATED + 1):
            f = path if i == 0 else path.with_name(f"{path.name}.{i}")
            if mark is None and i:
                break  # a log born after the mark
            data = f.read_bytes()
            here = mark is not None and f.stat().st_ino == mark[0]
            out.insert(0, data[mark[1]:] if here else data)
            if here:
                before = data[:mark[1]].decode("utf-8", "replace").splitlines()
                break
    except FileNotFoundError:
        if not out:
            return "(no log)"
    except OSError as e:
        out.append(f"\n(not readable: {type(e).__name__})".encode())
    lines = [line[:_LINE] for line in b"".join(out).decode("utf-8", "replace").splitlines()]
    if _last_told(before) == private_log.TEXTS_ON:
        lines.insert(0, f"({private_log.TEXTS_ON}: turned on before these lines)")
    return "\n".join(lines)


# settings.ORIGINS, as the file says them.
_ORIGINS = {"bloccata": "fixed by the administrator", "ambiente": "environment variable", "utente": "set by the user",
            "criteri": "default of the administrator", "predefinita": "default", "credenziali": "stored key",
            "manca": "not there"}


def state_sections(processes: list[dict], log_lines: int = 200) -> list[Section]:
    """Version, system, processes (Supervisor.state), settings and the last lines of the logs: (title, text)."""
    lines = [f"{k} = {_setting(k)} ({_ORIGINS[settings.SETTINGS.origin(k)]})" for k in settings.SCHEMA]
    lines += [f"Problem: {text}" for text in settings.SETTINGS.problems.values()]
    sections = [("Grillo", _about()),
                ("Processes", "\n".join(map(_process, processes)) or "(the supervisor did not say)"),
                ("Settings", "\n".join(lines))]
    folders = log_folders()
    sections += [(f"{name}.log", log_tail(folders[0] / f"{name}.log", log_lines)) for name in LOGS]
    start = next((f / "avvio.log" for f in folders if (f / "avvio.log").exists()), folders[0] / "avvio.log")
    sections.append(("avvio.log", log_tail(start, log_lines)))
    sections += [(f.name, log_tail(f, log_lines)) for f in sorted(folders[0].glob("errors-*.log"))]
    return sections


def texts_in_logs(sections: list[Section]) -> bool:
    """The texts of the screen may be in the logs of these sections: they are on now, or were in those lines."""
    return bool(settings.read("security.log_texts")) or any(private_log.TEXTS_ON in text for __, text in sections)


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


def save(text: str, when: datetime) -> tuple[Path, str]:
    """Saves the file and says where: "desktop", "documents" or "grillo". OSError if there is no place."""
    name = _("Grillo report {when}.txt").format(when=f"{when:%Y-%m-%d %H-%M}").removesuffix(".txt")
    data = text.encode("utf-8-sig", "replace")
    for folder, where in folders():
        try:
            if where == "grillo":
                folder.mkdir(parents=True, exist_ok=True)
            return _write_new(folder, name, data), where
        except OSError as e:
            log.warning("The report was not saved in %s: %s", where, type(e).__name__)
    raise OSError("no folder for the report")
