# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The shell commands of the assistant on the Mac (tools.run_shell), what PowerShell is on Windows.

Every command asks first, with the whole command read aloud (tools.describe_call). Here is the rest:
- refused(): what is not even asked, with the reason for the model. It reads the text, so it can be got round: it is
  there to explain, not to stop.
- warnings(): what is said before the command in the question. It adds, and never takes the question away.
- run(): the command in a sandbox of macOS (sandbox-exec), which is what stops: the kernel applies it to the command and
  to whatever it starts, however it is written. Without the sandbox nothing runs.

The sandbox leaves the user's files and the network, and denies: every setuid program (sudo, su; also ps and top), the
system services except the few of SERVICES (so no Apple events, accessibility, screen, LaunchServices, keychain), the
other terminals, the local sockets, and writing where something would run later outside it: Grillo, its Python and its
settings, LaunchAgents, the files the shells read at start.
"""

import ctypes
import fcntl
import logging
import os
import re
import secrets
import shlex
import signal
import site
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

import psutil

from .. import install_mode, settings, unexpected
from ..i18n import _

log = logging.getLogger("grillo.mac")

SANDBOX = "/usr/bin/sandbox-exec"
SHELL = "/bin/zsh"
LONGEST = 1000   # characters: a longer command cannot be judged by ear
SECONDS = 60
KEPT = 16_000    # bytes of output kept, the last ones (the tool gives the model less)

NO_SANDBOX = ("Error: macOS did not start the sandbox that protects the Mac from commands, so nothing was run and commands "
              "cannot be used now: use another tool or tell the user")

# --- What is refused and what is said first: from the text ----------------------------------------------------------

_ADMIN = "commands as administrator are not allowed: tell the user to do it in Terminal"
_OUTSIDE = ("it makes other programs work outside Grillo's sandbox, so it is not allowed: use the other tools "
            "(open_program, open_web, press_keys, click)")
_GUARDS = "permissions, passwords, users and protections of the Mac cannot be changed or read from here: tell the user"
_LISTS = "it does not work in Grillo's sandbox: for the processes use pgrep -lf"
FORBIDDEN = {
    **dict.fromkeys(("sudo", "su", "doas", "login", "sudoedit", "visudo", "authopen"), _ADMIN),
    **dict.fromkeys(("osascript", "open", "launchctl", "at", "batch", "crontab", "shortcuts", "automator"), _OUTSIDE),
    **dict.fromkeys(("tccutil", "csrutil", "spctl", "security", "dscl", "dseditgroup", "sysadminctl", "sandbox-exec",
                     "profiles", "fdesetup", "passwd"), _GUARDS),
    **dict.fromkeys(("ps", "top"), _LISTS),
}
# They run what comes after them: the command is the next word.
_BEFORE = {"env", "nohup", "time", "command", "exec", "builtin", "nice", "xargs", "noglob", "nocorrect", "caffeinate", "if",
           "then", "else", "elif", "do", "while", "until", "!", "{", "setsid", "stdbuf", "-"}
_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "csh", "tcsh", "fish", "eval", "source", "."}
_LANGUAGES = {"python", "python3", "perl", "ruby", "node", "php", "swift", "tclsh", "lua", "awk"}
_DELETES = {"rm", "rmdir", "unlink", "mv", "dd", "truncate", "tee", "cp", "rsync", "install", "ditto", "srm", "shred"}
_SYSTEM = ("/bin/", "/usr/bin/", "/sbin/", "/usr/sbin/")


def _commands(text: str, depth: int = 0) -> list[list[str]]:
    """The simple commands of a line, each as its words, also those inside substitutions and given to a shell."""
    if depth > 4:
        return []
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";|&()<>`\n")
    lexer.whitespace, lexer.whitespace_split, lexer.commenters = " \t\r", True, ""
    try:
        words = list(lexer)
    except ValueError:   # a quote left open
        words = re.findall(r"[;|&()<>`\n]+|[^\s;|&()<>`]+", text)
    lines, line = [], []
    for word in words:
        if re.fullmatch(r"[;|&()`\n]+", word) or word in ("$", "${"):
            lines.append(line)
            line = []
        else:
            line.append(word)
    lines.append(line)
    out = []
    for line in lines:
        started = bool(line)
        while line and (line[0] in _BEFORE or re.match(r"[A-Za-z_]\w*\+?=", line[0]) or line[0].startswith("-")):
            line = line[1:]
        if not line:
            if started:
                out.append(["-"])
            continue
        out.append(line)
        if _name(line) in _SHELLS:
            out += [c for w in line[1:] for c in _commands(w, depth + 1)]
            out += _commands(" ".join(line[1:]), depth + 1) if _name(line) == "eval" else []
        for i, w in enumerate(line[:-1]):
            if w in ("-exec", "-execdir", "-ok", "-okdir"):
                out.append(line[i + 1:])
    for inside in re.findall(r"\$\(([^()]*)\)|`([^`]*)`", text):   # within double quotes too
        out += _commands("".join(inside), depth + 1)
    return out


def _name(line: list[str]) -> str:
    return line[0].rsplit("/", 1)[-1].lower()


def _hidden(text: str) -> bool:
    """Characters that are not heard or seen: with them the command run is not the one that was read."""
    return any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp", "Co", "Cs", "Cn") and c not in "\n\t"
               or unicodedata.category(c) == "Zs" and c != " " for c in text)


def refused(command: str) -> str:
    """Why the command is not even asked, for the model; '' if it can be."""
    if not command.strip():
        return "Error: the command is empty"
    if _hidden(command):
        return "Error: the command has invisible characters, which the user would not hear: write it without them"
    if len(command) > LONGEST:
        return (f"Error: the command is longer than {LONGEST} characters, too many to judge by ear: nothing was asked nor "
                "run. Use a shorter one")
    for line in _commands(command):
        name = _name(line)
        if name in FORBIDDEN:
            return f"Error: {name}: {FORBIDDEN[name]}"
        if name == "xattr" and ("-c" in line or "-cr" in line or "-rc" in line or "com.apple.quarantine" in line):
            return f"Error: {name}: {_GUARDS}"
    return "" if ready() else NO_SANDBOX


def warnings(command: str) -> list[str]:
    """What is said before the command, for the forms that do harm more easily."""
    lines = _commands(command)
    names = {_name(line) for line in lines}
    runs_text = names & (_SHELLS | _LANGUAGES)
    out = []
    replaces = re.search(r"(?<![0-9&>])[0-9&]?>{1,2}\|?\s*(?!/dev/null|&)\S", command)
    if names & _DELETES or "-delete" in {w for line in lines for w in line} or replaces or \
            any(_name(line) == "git" and {"clean", "reset", "checkout", "restore"} & set(line) for line in lines):
        out.append(_("It can delete or replace files."))
    if names & {"curl", "wget"} and runs_text:
        out.append(_("It downloads something from the internet and runs it."))
    elif runs_text or "$(" in command or "`" in command or "<(" in command:
        out.append(_("It runs commands that are not all written here, or a small program."))
    if any(_name(line) == "defaults" and {"write", "delete", "import", "rename"} & set(line) for line in lines):
        out.append(_("It changes settings of the Mac or of an app."))
    if names & {"kill", "killall", "pkill"}:
        out.append(_("It closes programs, without saving."))
    if any(_name(line) == "chmod" or "/" in line[0] and not line[0].startswith(_SYSTEM) for line in lines):
        out.append(_("It runs a file, or makes one able to run."))
    return out


# --- The sandbox ----------------------------------------------------------------------------------------------------

# The services of the system that common commands need. None opens programs, reads the screen or the keychain, or sends
# keys. Everything else is denied, also what a future macOS adds.
SERVICES = (
    "com.apple.system.opendirectoryd.libinfo", "com.apple.system.opendirectoryd.membership", "com.apple.system.logger",
    "com.apple.logd", "com.apple.system.notification_center", "com.apple.trustd", "com.apple.trustd.agent",
    "com.apple.cfprefsd.agent", "com.apple.cfprefsd.daemon", "com.apple.metadata.mds", "com.apple.metadata.mds.index",
    "com.apple.metadata.mds.legacy", "com.apple.SystemConfiguration.configd", "com.apple.SystemConfiguration.DNSConfiguration",
    "com.apple.networkd", "com.apple.dnssd.service", "com.apple.bsd.dirhelper", "com.apple.sysmond")

# In the home: what a shell or macOS runs by itself later, outside the sandbox. In any case of the letters, because the
# file may not be there yet and the disk of the Mac does not tell them apart.
_STARTS_LATER = (".zshrc", ".zshenv", ".zprofile", ".zlogin", ".zlogout", ".bashrc", ".bash_profile", ".bash_login",
                 ".bash_logout", ".profile", ".ssh", ".config/fish", "Library/LaunchAgents")


def _real(path: Path | str) -> str:
    """The path as the kernel writes it: links followed, the letters as on the disk. Of what is not there, its folder's."""
    path = os.path.realpath(path)
    rest = ""
    while True:
        try:
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_EVTONLY", 0x8000))
        except OSError:
            path, name = os.path.split(path)
            if not name:
                return "/" + rest
            rest = f"{name}/{rest}" if rest else name
            continue
        try:
            there = fcntl.fcntl(fd, 50, bytes(1024)).split(b"\0", 1)[0].decode()   # F_GETPATH
        finally:
            os.close(fd)
        return f"{there.rstrip('/')}/{rest}" if rest else there


def _quoted(text: str) -> str:
    if _hidden(text) or "\n" in text or "\t" in text:
        raise ValueError("a path cannot be written in the sandbox's profile")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _any_case(path: str) -> str:
    """A regular expression for the path and what is in it, in any case of its letters."""
    out = "".join(f"[{c.lower()}{c.upper()}]" if c.isascii() and c.isalpha() else re.escape(c) if c.isascii() else "." for c in path)
    if '"' in out:
        raise ValueError("a path cannot be written in the sandbox's profile")
    return f'(regex #"^{out}(/|$)")'


def _kept_folders() -> list[str]:
    """Never written by a command: Grillo, its data and settings, the Python that runs it."""
    folders = [install_mode.ROOT, install_mode.data_dir(), sys.prefix, sys.base_prefix, sys.exec_prefix,
               site.getusersitepackages(), Path.home() / "Library/Application Support/Grillo",
               "/Library/Application Support/Grillo"]
    if settings.SETTINGS.user_file is not None:
        folders.append(settings.SETTINGS.user_file)
    return sorted({_real(f) for f in folders} - {"/", _real(Path.home())})


def profile(mark: str) -> str:
    """The rules of the sandbox. mark: the name of a service, which is not there, that only this sandbox lets
    be asked for: it tells its processes from all the others (_ours)."""
    home = _real(Path.home())
    kept = _kept_folders()
    later = [f"{home}/{name}" for name in _STARTS_LATER]
    secret = [f"{home}/Library/Keychains", f"{home}/Library/Application Support/com.apple.TCC"]
    env = [_real(install_mode.ROOT / ".env")]
    # Moving a folder that holds them would take them away from these rules.
    above = sorted({str(p) for path in kept + later + secret + env for p in Path(path).parents} - {"/"})
    services = " ".join(f"(global-name {_quoted(s)})" for s in SERVICES)
    return "\n".join([
        "(version 1)", "(allow default)",
        "(deny mach-lookup)", f"(allow mach-lookup {services} (global-name {_quoted(mark)}))",
        "(deny mach-register)", "(deny mach-priv-task-port)", "(deny job-creation)", "(deny appleevent-send)", "(deny lsopen)",
        "(deny network-outbound (remote unix-socket))",
        '(allow network-outbound (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))',
        '(deny network-outbound (remote ip "localhost:22"))',
        '(deny file-read* file-write* file-ioctl (regex #"^/dev/tty"))',
        '(deny file-write-xattr (xattr "com.apple.quarantine"))',
        "(deny process-exec " + " ".join(f'(literal "{p}")' for p in (
            "/usr/bin/osascript", "/usr/bin/open", "/bin/launchctl", "/usr/bin/security", "/usr/bin/tccutil")) + ")",
        "(deny file-write* " + " ".join([f"(subpath {_quoted(p)})" for p in kept] + [_any_case(p) for p in later + secret]
                                        + [f"(literal {_quoted(p)})" for p in above]) + ")",
        "(deny file-read* " + " ".join([_any_case(p) for p in secret + env]) + ")",
    ])


def _environment() -> dict[str, str]:
    """Not Grillo's own: in development the keys of the services are there (.env)."""
    given = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR") if k in os.environ}
    return {"LANG": "en_US.UTF-8", **given, "HOME": str(Path.home()), "SHELL": SHELL, "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}


def _start(command: str, mark: str, **options) -> subprocess.Popen:
    return subprocess.Popen([SANDBOX, "-p", profile(mark), SHELL, "-f", "-c", command], cwd=Path.home(), env=_environment(),
                            start_new_session=True, **options)


def _mark() -> str:
    return f"grillo.{secrets.token_hex(16)}"


def _may_ask(pid: int, service: str) -> bool:
    """Whether that process may ask for that service. sandbox_check is in the system library, not in the documents."""
    check = ctypes.CDLL("/usr/lib/libSystem.B.dylib").sandbox_check
    check.argtypes, check.restype = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int), ctypes.c_int   # then the service
    return check(pid, b"mach-lookup", 0x40000000 | 2, ctypes.c_char_p(service.encode())) == 0   # no report | its name


def _ours(pid: int, mark: str) -> bool:
    """A process of the sandbox with that mark: the sandbox stays on whoever leaves the group, or loses its parent.
    Outside any sandbox both are allowed, in another one both are denied."""
    return _may_ask(pid, mark) and not _may_ask(pid, mark + ".other")


def _close(mark: str, seconds: float = 5.0) -> tuple[int, bool]:
    """Closes every process of that sandbox: how many, and whether none is left. First all still, so that none starts
    another meanwhile."""
    closed, clear, end = set(), 0, time.monotonic() + seconds
    while time.monotonic() < end:
        found = [pid for pid in psutil.pids() if pid > 1 and _ours(pid, mark) and not _ended(pid)]
        if not found:
            clear += 1
            if clear == 2:
                return len(closed), True
            continue
        clear = 0
        for sign in (signal.SIGSTOP, signal.SIGKILL):
            for pid in found:
                try:
                    if _ours(pid, mark):
                        os.kill(pid, sign)
                        closed.add(pid)
                except ProcessLookupError:
                    pass
        time.sleep(0.02)
    return len(closed), False


def _ended(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.Error:
        return True


def ready() -> bool:
    """The sandbox starts, its profile loads, and its processes are recognized. Without all three no command runs."""
    if not os.access(SANDBOX, os.X_OK):
        log.error("Shell commands: no %s", SANDBOX)
        return False
    mark, process = _mark(), None
    try:
        process = _start("read x", mark, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.monotonic() + 5
        while process.poll() is None and time.monotonic() < end:
            if _ours(process.pid, mark):
                return True
            time.sleep(0.01)
        log.error("Shell commands: the sandbox did not start (code %s)", process.poll())
    except Exception as e:
        unexpected.note()
        log.error("Shell commands: the sandbox did not start (%s)", type(e).__name__)
    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
    return False


def run(command: str) -> str:
    """Runs a confirmed command in the sandbox and gives what it wrote. When it ends, or after SECONDS, whatever it
    started is closed. TimeoutExpired if it did not finish."""
    if why := refused(command):   # also here: the sandbox may have stopped starting since the question
        return why
    mark, kept = _mark(), bytearray()
    process = _start(command, mark, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def read() -> None:
        while part := process.stdout.read1(65536):
            kept.extend(part)
            del kept[:-KEPT]

    reader = threading.Thread(target=read, name="comando", daemon=True)
    reader.start()
    late = None
    try:
        process.wait(SECONDS)
    except subprocess.TimeoutExpired as e:
        late = e
    finally:
        closed, clear = _close(mark)
        if process.poll() is None:
            process.kill()
        process.wait()
    reader.join(2)
    if not clear:
        log.error("Shell commands: something the command started is still running")
    if late:
        raise late
    out = bytes(kept).decode("utf-8", "replace")
    out = "".join(c for c in out if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf")).strip()
    result = f"Done (code {process.returncode})" + (f"\n{out[-3000:]}" if out else "")
    if closed:
        result += "\n(What the command left running was closed: nothing stays running after a command.)"
    if not clear:
        result += "\n(Something the command started could not be closed: tell the user.)"
    if process.returncode and "not permitted" in out.lower():
        result += "\n(Grillo's sandbox does not allow it: do not try another way, tell the user.)"
    return result
