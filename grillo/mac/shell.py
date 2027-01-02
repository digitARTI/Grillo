# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The shell commands of the assistant on the Mac (tools.run_shell), what PowerShell is on Windows.

Every command asks first, with the whole command read aloud (tools.describe_call). Here is the rest:
- refused(): what is not even asked, with the reason for the model. It reads the text, so it can be got round: it is
  there to explain, not to stop.
- warnings(): what is said before the command in the question. It adds, and never takes the question away.
- run(): the command in a sandbox of macOS (sandbox-exec), which is what stops: the kernel applies it to the command and
  to whatever it starts, however it is written. Without the sandbox nothing runs, nor without the guard that closes it
  when Grillo cannot (shell_guard.py).

The sandbox leaves the user's files and the network, and denies: every setuid program (sudo, su; also ps and top), the
system services except the few of SERVICES (so no Apple events, accessibility, screen, LaunchServices, keychain), the
other terminals, the local sockets, and writing where something would run later outside it: Grillo, its Python and its
settings, LaunchAgents, the files the shells read at start. Of each of these places, also every link on the way to it.
"""

import fcntl
import functools
import itertools
import logging
import os
import re
import secrets
import select
import shlex
import site
import struct
import subprocess
import sys
import sysconfig
import threading
import time
import unicodedata
from pathlib import Path

from .. import install_mode, settings, unexpected
from ..i18n import _
from . import shell_guard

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


# Not in the categories below, and yet nothing is seen: what Unicode calls "default ignorable" (joiners, fillers, variation
# selectors), and the braille cell without dots.
_IGNORABLE = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U0001d173-\U0001d17a"
                        "\U000e0000-\U000e0fff]")


def _hidden(text: str) -> bool:
    """Characters that are not heard or seen: with them the command run is not the one that was read."""
    return bool(_IGNORABLE.search(text)) or any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp", "Co", "Cs", "Cn") and c not in "\n\t"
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
# file may not be there yet and the disk of the Mac does not tell them apart. The first ones are how the names begin: a
# shell has many (.zshrc, its compiled .zshrc.zwc, .zcompdump-...), and so have the collections that .zshrc loads. _FOLDERS:
# also the files that the installers of common tools have .zshrc load. Such a list cannot be complete: a start file may load
# any file, and docs/macos.md says so.
_BEGIN = (".z", ".bash", ".profile", ".login", ".logout", ".csh", ".tcsh", ".ksh", ".mksh", ".oh-my", ".p10k", ".fzf",
          ".antigen", ".iterm2", ".alias", ".functions", ".exports", ".shrc", ".inputrc", ".xonsh")
_FOLDERS = (".ssh", ".config/fish", ".config/zsh", ".config/xonsh", ".config/nushell", ".config/powershell", ".config/starship.toml",
            "Library/LaunchAgents", "Library/Application Support/nushell", ".cargo/env", ".nvm/nvm.sh", ".nvm/bash_completion",
            ".sdkman/bin", ".rvm/scripts", ".local/bin/env", ".deno/env", ".bun/_bun", ".ghcup/env", ".opam/opam-init",
            ".orbstack/shell", ".docker/init-zsh.sh", ".docker/init-bash.sh", ".docker/completions")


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


def _any_case(path: str, tail: str = "(/|$)") -> str:
    """A regular expression for the path and what is in it, in any case of its letters. tail "": also the names that only
    begin like it."""
    out = "".join(f"[{c.lower()}{c.upper()}]" if c.isascii() and c.isalpha() else re.escape(c) if c.isascii() else "." for c in path)
    if '"' in out:
        raise ValueError("a path cannot be written in the sandbox's profile")
    return f'(regex #"^{out}{tail}")'


def _way(path: Path | str) -> tuple[set[str], str]:
    """Every link met going to path, and where it ends. Whoever changes one of those links changes what is found there."""
    links: set[str] = set()
    at, parts = "/", [p for p in os.path.join(os.getcwd(), path).split("/") if p]
    for _step in range(4000):
        if not parts:
            break
        name = parts.pop(0)
        if name in (".", ".."):
            at = os.path.dirname(at) if name == ".." else at
            continue
        here = os.path.join(at, name)
        try:
            to = os.readlink(here)
        except OSError:
            at = here
            continue
        place = f"{_real(at).rstrip('/')}/{name}"
        if place in links and len(links) > 100:   # links that go round
            break
        links.add(place)
        parts = [p for p in to.split("/") if p] + parts
        at = "/" if to.startswith("/") else at
    return links, _real(path)


_SYSTEM_PLACES = ("/System/", "/usr/lib/", "/usr/share/", "/Library/Apple/")   # macOS lets nobody write there


def _needs(file: str) -> set[str]:
    """The libraries a program or a library of the Mac loads, from the texts at its start: the full paths, and those from
    its own folder or from the folders it names (@rpath)."""
    with open(file, "rb") as f:
        head = f.read(65536)
        if head[:4] == b"\xca\xfe\xba\xbe":   # one part for each processor
            n = min(struct.unpack(">I", head[4:8])[0], 8)
            starts = [struct.unpack(">I", head[16 + 20 * i:20 + 20 * i])[0] for i in range(n)]
            head = b""
            for start in starts:
                f.seek(start)
                head += f.read(65536)
    texts = {t.decode("ascii") for t in re.findall(rb"(?<=\0)[/@][\x20-\x7e]{3,}", head)}
    texts = {t.replace("@loader_path", os.path.dirname(file)).replace("@executable_path", os.path.dirname(sys.executable))
             for t in texts}
    full = {t for t in texts if t.startswith("/")}
    full |= {f"{folder}/{t.removeprefix('@rpath/')}" for t in texts if t.startswith("@rpath/")
             for folder in full if os.path.isdir(folder)}
    return {t for t in full if not t.startswith(_SYSTEM_PLACES) and os.path.isfile(t)}


@functools.lru_cache(1)
def _libraries() -> tuple[str, ...]:
    """The libraries Python and its modules load from elsewhere: with Homebrew each is a package of its own."""
    folders = {sysconfig.get_path("platstdlib") + "/lib-dynload", *(p for p in sys.path if p.endswith("-packages"))}
    todo = {os.path.realpath(sys.executable), os.path.join(sysconfig.get_config_var("LIBDIR") or "", sysconfig.get_config_var(
        "LDLIBRARY") or "")}
    for folder in folders:
        for base, _dirs, files in os.walk(folder):
            todo |= {os.path.join(base, f) for f in files if f.endswith((".so", ".dylib"))}
    seen: set[str] = set()
    found: set[str] = set()
    while todo:
        file = todo.pop()
        real = os.path.realpath(file)
        if real in seen or not os.path.isfile(real):
            continue
        seen.add(real)
        new = _needs(real)
        found |= new
        todo |= new
    return tuple(sorted(found))


def _kept_places() -> tuple[set[str], set[str]]:
    """Never written by a command: Grillo, its data and settings, the Python that runs it with its libraries. As (the
    places, the links that lead there)."""
    places = [install_mode.ROOT, install_mode.data_dir(), sys.prefix, sys.base_prefix, sys.exec_prefix, sys.executable,
              getattr(sys, "_base_executable", ""), site.getusersitepackages(), *sys.path, *_libraries(),
              Path.home() / "Library/Application Support/Grillo", "/Library/Application Support/Grillo"]
    if settings.SETTINGS.user_file is not None:
        places.append(settings.SETTINGS.user_file)
    return _ways(p for p in places if str(p))


def _ways(places) -> tuple[set[str], set[str]]:
    """Where the places end and the links met on the way, without the home and what it is in: that would stop everything."""
    ends, links = set(), set()
    for place in places:
        met, end = _way(place)
        links |= met
        ends.add(end)
    home = _real(Path.home())
    return {e for e in ends if e != "/" and not f"{home}/".startswith(f"{e}/")}, links


def _start_files() -> tuple[set[str], set[str]]:
    """What the files of _BEGIN and _FOLDERS really are, when they are links or hold links (the collections of settings
    kept in a folder of their own): the same as _kept_places."""
    home = Path.home()
    homes = {home, Path(os.environ.get("ZDOTDIR") or home)}
    todo = [e.path for h in homes if h.is_dir() for e in os.scandir(h) if e.name.lower().startswith(_BEGIN)]
    todo += [str(home / f) for f in _FOLDERS]
    ends, links, seen = set(), set(), set()
    while todo:
        path = todo.pop()
        if os.path.islink(path):
            more = _ways([path])
            ends |= more[0]
            links |= more[1]
            if not more[0]:
                continue
        real = os.path.realpath(path)
        if real in seen or not os.path.isdir(real):
            continue
        seen.add(real)
        for base, dirs, files in os.walk(real):
            todo += [p for n in itertools.chain(dirs, files) if os.path.islink(p := os.path.join(base, n))]
    return ends, links


def profile(mark: str) -> str:
    """The rules of the sandbox. mark: the name of a service, which is not there, that only this sandbox lets
    be asked for: it tells its processes from all the others (shell_guard.ours)."""
    home = _real(Path.home())
    kept, links = _kept_places()
    start, more = _start_files()
    homes = {home, _real(os.environ.get("ZDOTDIR") or home)}
    begin = [f"{h}/{name}" for h in sorted(homes) for name in _BEGIN]
    later = [f"{home}/{name}" for name in _FOLDERS]
    secret = [f"{home}/Library/Keychains", f"{home}/Library/Application Support/com.apple.TCC"]
    env = [_real(install_mode.ROOT / ".env")]
    any_case = sorted({*later, *secret, *start, *links, *more})
    # Moving a folder that holds them would take them away from these rules.
    above = sorted({str(p) for path in (*kept, *any_case, *begin, *env) for p in Path(path).parents} - {"/"})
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
        "(deny file-write* " + " ".join([f"(subpath {_quoted(p)})" for p in sorted(kept)] + [_any_case(p) for p in any_case]
                                        + [_any_case(p, "") for p in begin]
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


def _guard(mark: str) -> subprocess.Popen:
    """The process that closes the command if Grillo cannot any more. It is ready when this returns."""
    guard = subprocess.Popen([sys.executable, "-I", "-S", "-B", shell_guard.__file__], stdin=subprocess.PIPE, cwd="/",
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=_environment(), start_new_session=True)
    try:
        guard.stdin.write(f"{mark} {SECONDS + 15}".encode())
        guard.stdin.flush()
        if guard.stdout.readline() != shell_guard.READY:
            raise RuntimeError("the guard did not start")
    except BaseException:
        guard.kill()
        _leave(guard)
        raise
    return guard


def _leave(guard: subprocess.Popen) -> None:
    """Nothing more to say to the guard: it ends by itself, when it has nothing left to close."""
    for pipe in (guard.stdin, guard.stdout):
        try:
            pipe.close()
        except OSError:   # it has already ended
            pass
    threading.Thread(target=guard.wait, name="guardia-comando", daemon=True).start()


def _ask_to_close(guard: subprocess.Popen) -> tuple[int, bool] | None:
    """How many the guard closed and whether none is left; None if it does not answer."""
    try:
        guard.stdin.write(shell_guard.CLOSE)
        guard.stdin.flush()
        if not select.select([guard.stdout], [], [], shell_guard.FIRST + 3)[0]:
            return None
        closed, clear = guard.stdout.readline().split()
        return int(closed), clear == b"1"
    except (OSError, ValueError):
        return None


def _close(guard: subprocess.Popen, mark: str) -> tuple[int, bool]:
    """Closes what is left of the command. A guard that the command has killed or stopped is replaced."""
    outcome = _ask_to_close(guard)
    _leave(guard)
    if outcome is None:
        log.warning("Shell commands: the guard does not answer, starting another one")
        guard.kill()
        try:
            other = _guard(mark)
        except Exception as e:
            unexpected.note()
            log.error("Shell commands: no other guard (%s)", type(e).__name__)
            return 0, False
        outcome = _ask_to_close(other)
        _leave(other)
    return outcome or (0, False)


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
            if shell_guard.ours(process.pid, mark):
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
    try:
        guard = _guard(mark)
    except Exception as e:
        unexpected.note()
        log.error("Shell commands: the guard did not start (%s)", type(e).__name__)
        return NO_SANDBOX
    try:
        process = _start(command, mark, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    except BaseException:
        _leave(guard)
        raise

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
        closed, clear = _close(guard, mark)
        if process.poll() is None:
            process.kill()
        process.wait()
    reader.join(2)
    out = bytes(kept).decode("utf-8", "replace")
    out = "".join(c for c in out if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf")).strip()
    if not clear:
        log.error("Shell commands: something the command started may still be running")
        return ("Error: the command is not finished: it started something that does not let itself be closed and may still be "
                "running. Tell the user, and do not run other commands" + (f"\n{out[-3000:]}" if out else ""))
    if late:
        raise late
    result = f"Done (code {process.returncode})" + (f"\n{out[-3000:]}" if out else "")
    if closed:
        result += "\n(What the command left running was closed: nothing stays running after a command.)"
    if process.returncode and "not permitted" in out.lower():
        result += "\n(Grillo's sandbox does not allow it: do not try another way, tell the user.)"
    return result
