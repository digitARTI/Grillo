# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Receivers of what applications say directly to NVDA and JAWS.

Some applications (Sonarpad is the case we started from) do not describe to Windows what
happens: they call the screen reader they know. Here Grillo takes the place of whoever
receives, on two channels:
- "nvda": the local service that nvdaControllerClient.dll talks to (see nativo/nvdactl/LEGGIMI.md);
- "jaws": the COM object FreedomSci.JawsApi, called by name.
Both deliver the text to Intake, which puts it in the reader's queue.

At the top only the standard library: what belongs to Windows is loaded inside the functions, so the
logic can also be tested on the Mac (tests/test_receivers.py).
"""

import collections
import html
import logging
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("grillo.receivers")

# Whoever speaks here is any program on the PC, even one closed in a container: what it
# sends is not trusted. Every measure below is a limit on how much it can make Grillo work or speak.
LONG = 5000     # characters: beyond this, an app's message is cut
RAW = 4 * LONG  # characters of a message that are looked at before cleaning it: the rest is thrown away at once
LINE = 4 * RAW + 64  # bytes of a line from the NVDA program (UTF-8: up to 4 bytes per character)
CHUNK = 300      # characters of a piece given to the voice: between one piece and the next a key stops it
QUEUED = 20     # messages not yet taken by the reader: beyond this, new ones are discarded
WAIT = 180.0   # seconds of voice from apps already waiting beyond which no more is queued
CHARS_PER_SECOND = 15.0  # how long, roughly, a spoken text lasts
DUPLICATE = 0.5   # seconds within which the same text arriving from the other channel is the same message
NOTICE_EVERY = 5.0     # seconds between two journal lines about discarded messages

# Control characters and half characters (unpaired surrogates, which can be neither written nor said).
_CONTROL = re.compile("[\x00-\x08\x0e-\x1f\x7f-\x9f\ud800-\udfff]")
_MARKUP = re.compile(r"<[^<>]*>")  # without "<" inside: on a text full of "<" it never backtracks


def clean(text: str | None) -> str:
    """The text as it is said: without control characters, spaces collapsed, at most LONG."""
    return " ".join(_CONTROL.sub("", (text or "")[:RAW]).split())[:LONG]


def _without_comments(text: str) -> str:
    """Removes the comments "<!-- ... -->" (an unclosed one runs to the end). A single pass."""
    chunks, since = [], 0
    while True:
        begin = text.find("<!--", since)
        if begin < 0:
            chunks.append(text[since:])
            break
        chunks.append(text[since:begin])
        end = text.find("-->", begin + 4)
        if end < 0:
            break
        since = end + 3
    return " ".join(chunks)


def without_ssml(ssml: str | None) -> str:
    """The text of an SSML message: markers removed, entities resolved. Does not raise on broken SSML."""
    whole = ssml or ""
    text = whole[:RAW]
    if len(whole) > RAW:   # cut: a marker left half open at the end is not text to say
        last = text.rfind("<")
        if last >= 0 and ">" not in text[last:]:
            text = text[:last]
    text = _without_comments(text).replace("<![CDATA[", " ").replace("]]>", " ")   # the CDATA content stays
    return clean(html.unescape(_MARKUP.sub(" ", text)))


def in_chunks(text: str, maximum: int = CHUNK) -> list[str]:
    """A long text split between words into pieces to give to the voice one at a time.

    The voice prepares a whole piece before it can be interrupted: a message of thousands of
    characters without punctuation would keep it busy for half a minute even after a key."""
    chunks: list[str] = []
    running = ""
    for word in text.split(" "):
        while len(word) > maximum:   # a "word" longer than a piece: it is broken
            if running:
                chunks.append(running)
                running = ""
            chunks.append(word[:maximum])
            word = word[maximum:]
        if not word:
            continue
        if running and len(running) + 1 + len(word) > maximum:
            chunks.append(running)
            running = word
        else:
            running = f"{running} {word}" if running else word
    if running:
        chunks.append(running)
    return chunks


class Backlog:
    """How much app voice is still waiting to be said, estimated from the length of the texts.

    A message is accepted if behind it there are not already more than WAIT seconds: an app that speaks faster
    than it can be said does not accumulate minutes of delay. A long message, alone,
    passes. When the voice is silenced (a key: its generation changes) it starts over from
    zero, and the same when the voice is idle: the duration is an estimate, and if it has already finished (or is off)
    there is nothing waiting. WAIT is wide on purpose: an app that reads a text sends it one
    paragraph at a time, all at once, and must not lose any. It is used only from the reader's thread."""

    def __init__(self, wait: float = WAIT, chars_per_second: float = CHARS_PER_SECOND):
        self.wait, self.chars_per_second = wait, chars_per_second
        self._end = 0.0
        self._generation: int | None = None

    def seconds(self, now: float) -> float:
        return max(0.0, self._end - now)

    def accept(self, text: str, now: float, generation: int, stop: bool = False) -> bool:
        """idle: the voice is not saying or preparing anything at this moment."""
        if stop:
            self._end = now
        if generation != self._generation:
            self._generation, self._end = generation, now
        if self.seconds(now) > self.wait:
            return False
        self._end = max(self._end, now) + len(text) / self.chars_per_second
        return True


class Duplicates:
    """Recognizes the same message arriving from both channels (Sonarpad sends it to both).

    The same text repeated on the same channel is not a duplicate: the app said it twice."""

    def __init__(self):
        self._when: dict[tuple[str, str], float] = {}  # (text, channel) -> when
        self._deadlines: collections.deque = collections.deque()  # (when, key), in time order
        self._lock = threading.Lock()

    def new(self, text: str, channel: str, t: float) -> bool:
        with self._lock:
            while self._deadlines and t - self._deadlines[0][0] >= DUPLICATE:
                when, key = self._deadlines.popleft()
                if self._when.get(key) == when:
                    del self._when[key]
            other = self._when.get((text, "jaws" if channel == "nvda" else "nvda"))
            if other is not None and t - other < DUPLICATE:
                return False
            self._when[(text, channel)] = t
            self._deadlines.append((t, (text, channel)))
            return True


def can_start(channel: str, processes: set[str], foreign_progid: bool) -> tuple[bool, str]:
    """Whether a channel's receiver can be on, and why not: in front of the real reader we step aside."""
    if channel == "nvda":
        if "nvda.exe" in processes:
            return False, "NVDA is open: its messages are left to it"
    elif "jfw.exe" in processes:
        return False, "JAWS is open: its messages are left to it"
    elif foreign_progid:
        return False, "FreedomSci.JawsApi is already registered by another program (JAWS installed)"
    return True, ""


_BRAILLE_STRING = re.compile(r'\s*BrailleString\s*\(\s*"((?:[^"\\]|\\.)*)"\s*\)\s*;?\s*', re.DOTALL)


def braille_string(call: str | None) -> str | None:
    """The text of a JAWS call "BrailleString("...")" (RunFunction), or None if it is not that one.
    Inside the quotes \\" and \\\\ stand for a quote and a backslash; the rest is taken as it is."""
    if not isinstance(call, str) or len(call) > RAW + 64:
        return None
    m = _BRAILLE_STRING.fullmatch(call)
    if not m:
        return None
    return re.sub(r"\\(.)", r"\1", m.group(1), flags=re.DOTALL)


class Intake:
    """The point where the two receivers deliver the text: from here it goes into the reader's queue.

    text() comes from the receivers' threads (RPC service, COM); spoken() from the reader's thread."""

    def __init__(self, put: Callable[[tuple], None]):
        self._put = put
        self._duplicates = Duplicates()
        self._braille_duplicates = Duplicates()
        self._queued = 0
        self._discarded = 0
        self._notice_at = 0.0
        self._lock = threading.Lock()

    def text(self, raw: str | None, channel: str, ssml: bool = False) -> None:
        """ssml: raw is SSML, from which to remove the markers (done here, after the queue check)."""
        self._deliver(raw, channel, "detto_da_app", without_ssml if ssml else clean, self._duplicates)

    def braille(self, raw: str | None, channel: str) -> None:
        """A message for the braille display (NVDA's brailleMessage, JAWS's BrailleString): same limits
        as the voice, and the same queue."""
        self._deliver(raw, channel, "braille_da_app", clean, self._braille_duplicates)

    def _deliver(self, raw, channel: str, kind: str, cleaner, duplicates: "Duplicates") -> None:
        t = time.perf_counter()
        with self._lock:
            if self._queued >= QUEUED:   # before any other work: a burst must not cost anything
                self._discard(channel, t)
                return
        text = cleaner(raw)
        if not text or not duplicates.new(text, channel, t):
            return
        with self._lock:
            if self._queued >= QUEUED:
                self._discard(channel, t)
                return
            self._queued += 1
        self._put((kind, text, channel, t))

    def _discard(self, channel: str, t: float) -> None:
        """A journal line now and then, not one per message: a burst must not fill it."""
        self._discarded += 1
        if t - self._notice_at >= NOTICE_EVERY:
            log.info("Too many messages waiting: discarded %d (the last from %s)", self._discarded, channel)
            self._notice_at, self._discarded = t, 0

    def spoken(self) -> None:
        """The reader has taken a message from the queue: there is room for another."""
        with self._lock:
            self._queued = max(0, self._queued - 1)


# --- NVDA: the service lives in a child program (nativo/nvdactl) ---------------------------

# Outside grillo\: an update brings only the code and cannot contain programs (aggiorna.py).
# In an installation made before it existed it is not there: the NVDA receiver stays off, and says so
# once in the journal.
NVDACTL = Path(__file__).parent.parent / "nativo" / "grillo_nvdactl.exe"
READY = 5.0     # seconds the child has to say "pronto" (ready)


class NvdaReceiver:
    """Starts grillo_nvdactl.exe, which opens NVDA's service, and reads what reaches it.

    It is a separate process because Windows leaves the service name to whoever opened it as long as
    it lives: to leave it to the real NVDA it must be closed (stop). If start() fails the reason
    is in reason: the watcher writes it in the journal, only once."""

    def __init__(self, intake: Intake, command: list[str] | None = None):
        self.intake = intake
        self.command = command or [str(NVDACTL)]
        self.reason = ""
        self._child: subprocess.Popen | None = None

    @property
    def active(self) -> bool:
        return self._child is not None and self._child.poll() is None

    def start(self) -> bool:
        self.stop()
        try:
            child = subprocess.Popen(
                self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.reason = f"cannot start {self.command[0]} ({e.strerror or e})"
            return False
        before: list[bytes] = []
        reading = threading.Thread(target=lambda: before.append(child.stdout.readline(LINE)), daemon=True)
        reading.start()
        reading.join(READY)
        answer = clean(before[0].decode("utf-8", "replace"))[:80] if before else ""
        if answer.split(" ")[0] != "pronto":   # after "pronto" a newer program may add more
            # "errore 1740": the service name belongs to another process (NVDA, another Grillo).
            self.reason = answer or "no answer from the program"
            self._close(child)
            reading.join(1.0)
            if not reading.is_alive():
                child.stdout.close()
            return False
        self.reason = ""
        self._child = child
        threading.Thread(target=self._read, args=(child,), name="ricevitore-nvda", daemon=True).start()
        return True

    def _read(self, child: subprocess.Popen) -> None:
        """One line, one message. It ends when the child closes; if it ends because of an error the child
        closes anyway: a service that nobody listens to must not stay "active"."""
        try:
            while True:
                raw_line = child.stdout.readline(LINE)
                if not raw_line:
                    break
                cut = not raw_line.endswith(b"\n")
                while cut:   # a line over the limit: the rest is read and thrown away
                    rest = child.stdout.readline(LINE)
                    cut = bool(rest) and not rest.endswith(b"\n")
                kind, _, text = raw_line.decode("utf-8", "replace").rstrip("\r\n").partition("\t")
                if kind == "testo":
                    self.intake.text(text, "nvda")
                elif kind == "ssml":
                    self.intake.text(text, "nvda", ssml=True)
                elif kind == "braille":   # from a new grillo_nvdactl.exe; the old one does not send it
                    self.intake.braille(text, "nvda")
        except Exception as e:
            log.warning("NVDA receiver: reading interrupted (%s)", type(e).__name__)
        finally:
            self._close(child)
            try:
                child.stdout.close()
            except OSError:
                pass

    def stop(self) -> None:
        child, self._child = self._child, None
        if child is not None:
            self._close(child)   # the standard output is closed by the reading thread, when it reaches the end

    @staticmethod
    def _close(child: subprocess.Popen) -> None:
        """Closes the standard input (the child exits by itself) and, if that is not enough, terminates it."""
        try:
            child.stdin.close()
        except OSError:
            pass
        try:
            child.wait(1.0)
        except subprocess.TimeoutExpired:
            try:
                child.kill()
                child.wait(2.0)
            except (OSError, subprocess.TimeoutExpired):
                log.warning("The NVDA program does not close (process %s)", child.pid)


# --- JAWS: a COM object served by this process and registered only while it is open ---------

PROGID_JAWS = "FreedomSci.JawsApi"
# Grillo's class identifier, not JAWS's: whoever looks for the object by name finds it,
# and with whoever looks for it by identifier (to load JAWS's DLL) we do not pass for it.
CLSID_GRILLO_JAWS = "{284CC687-5472-4502-9835-D9F3BB167048}"
_CLASSES = "Software\\Classes\\"
_VOLATILE = 1    # REG_OPTION_VOLATILE: the key disappears when the session ends

# Where the objects created by pywin32 deliver (one per process). None: the receiver is off,
# and the objects that an application still holds from before answer "failed".
_jaws_intake: Intake | None = None


class JawsObject:
    """What applications see as FreedomSci.JawsApi, called by name (IDispatch)."""

    _public_methods_ = ["SayString", "StopSpeech", "RunFunction", "RunScript", "Enable", "Disable"]

    def SayString(self, text=None, bFlush=True):
        # True even with empty text: Sonarpad uses it to know whether JAWS is there. bFlush is ignored:
        # the receivers never interrupt what Grillo is saying.
        intake = _jaws_intake
        if intake is None:
            return False   # Grillo has stepped aside: for whoever still holds the object, JAWS is not here
        try:
            intake.text(None if text is None else str(text)[:RAW], "jaws")
        except Exception as e:
            log.warning("JAWS receiver: message not read (%s)", type(e).__name__)
        return True

    def StopSpeech(self):
        return None

    def RunFunction(self, name=None):   # braille goes through here: BrailleString("...")
        intake = _jaws_intake
        if intake is None:
            return False
        try:
            text = braille_string(None if name is None else str(name)[:RAW + 64])
            if text is not None:
                intake.braille(text, "jaws")
        except Exception as e:
            log.warning("JAWS receiver: braille not read (%s)", type(e).__name__)
        return True

    def RunScript(self, name=None):
        return _jaws_intake is not None

    def Enable(self, without_hooks=False):
        return _jaws_intake is not None

    def Disable(self):
        return _jaws_intake is not None


def create_jaws_object() -> JawsObject:
    """A new object for an application that asks for FreedomSci.JawsApi (bound_create_instance)."""
    return JawsObject()


def bound_create_instance(clsid, iid):
    """What pywin32's class factory (MakePyFactory) calls, as win32com.server.policy.CreateInstance, when an
    application asks for the object: JawsObject, bound here, never read from the registry.

    pywin32's own CreateInstance reads CLSID\\{...}\\PythonCOM (the class), PythonCOMPath (folders put in sys.path),
    PythonCOMPolicy and PythonCOMDispatcher from HKEY_CLASSES_ROOT, which includes the user's
    HKCU\\Software\\Classes: any normal program of the user could make the reader import its module, and in the core
    with uiAccess that is code at the level of administrators' windows. The factory looks this name up in
    win32com.server.policy at every call (pywin32, PyFactory.cpp), so the receiver puts this function there; the reader
    serves no other Python class."""
    import pythoncom
    import winerror
    from win32com.server import policy
    from win32com.server.exception import COMException

    if str(clsid).upper() != CLSID_GRILLO_JAWS:
        raise COMException(hresult=winerror.CLASS_E_CLASSNOTAVAILABLE)
    return pythoncom.WrapObject(policy.DefaultPolicy(create_jaws_object()), iid)


def _progid_of(root) -> str | None:
    """The class identifier that FreedomSci.JawsApi points to under a registry root."""
    import winreg

    try:
        with winreg.OpenKey(root, _CLASSES + PROGID_JAWS + "\\CLSID") as key:
            return str(winreg.QueryValueEx(key, "")[0])
    except OSError:
        return None


def foreign_progid() -> bool:
    """Is FreedomSci.JawsApi registered by another program (JAWS installed)?"""
    import winreg

    of_all = _progid_of(winreg.HKEY_LOCAL_MACHINE)
    mine = _progid_of(winreg.HKEY_CURRENT_USER)
    return of_all is not None or (mine is not None and mine.upper() != CLSID_GRILLO_JAWS)


def remove_registration() -> None:
    """Removes Grillo's keys for JAWS from the user's registry; if they are not there it is not an error.

    It is called at close, at startup (the leftovers of a crash) and from the uninstaller."""
    import winreg

    # PythonCOM: written by older versions; the others: pywin32's names, if a program put them there (they are never
    # read, but with them the class key could not be deleted).
    keys = ["CLSID\\" + CLSID_GRILLO_JAWS + "\\" + name
            for name in ("PythonCOM", "PythonCOMPath", "PythonCOMPolicy", "PythonCOMDispatcher")]
    keys.append("CLSID\\" + CLSID_GRILLO_JAWS)
    mine = _progid_of(winreg.HKEY_CURRENT_USER)
    if mine is not None and mine.upper() == CLSID_GRILLO_JAWS:   # the name is removed only if it is ours
        keys = [PROGID_JAWS + "\\CLSID", PROGID_JAWS] + keys
    for key in keys:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _CLASSES + key)
        except OSError:
            pass


class JawsReceiver:
    """Serves FreedomSci.JawsApi from this process while it is running.

    The registry has only the name that leads to our class identifier, without a command
    to start the object: if the reader is not there (closed, or fell with keys left over) whoever
    looks for it gets "class not registered" right away, without waiting. If start() fails the reason
    is in reason: the watcher writes it in the journal, only once."""

    def __init__(self, intake: Intake):
        self.intake = intake
        self.active = False
        self.reason = ""
        self._enough = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _register() -> None:
        import ctypes
        import winreg

        advapi = ctypes.WinDLL("advapi32", use_last_error=True)
        # The key that holds the user's class identifiers must exist and stay: if
        # created below as volatile, it would disappear at the end of the session with the
        # registrations of other programs inside.
        winreg.CloseKey(winreg.CreateKey(winreg.HKEY_CURRENT_USER, _CLASSES + "CLSID"))
        name = "Grillo: messaggi destinati a JAWS"
        # No PythonCOM key: the class is bound in code (bound_create_instance). No LocalServer32 either, so nothing
        # to start.
        for below, value in ((PROGID_JAWS, name), (PROGID_JAWS + "\\CLSID", CLSID_GRILLO_JAWS),
                              ("CLSID\\" + CLSID_GRILLO_JAWS, name)):
            key = ctypes.c_void_p()
            outcome = advapi.RegCreateKeyExW(
                ctypes.c_void_p(winreg.HKEY_CURRENT_USER), ctypes.c_wchar_p(_CLASSES + below), 0, None,
                _VOLATILE, winreg.KEY_WRITE, None, ctypes.byref(key), None)
            if outcome:
                raise OSError(outcome, f"RegCreateKeyExW {below}")
            data = ctypes.create_unicode_buffer(value)
            outcome = advapi.RegSetValueExW(key, None, 0, winreg.REG_SZ, data, ctypes.sizeof(data))
            advapi.RegCloseKey(key)
            if outcome:
                raise OSError(outcome, f"RegSetValueExW {below}")

    def start(self) -> bool:
        self.stop()
        if self._thread is not None:
            # The earlier thread has not exited yet: starting now, when it exits it would remove from the
            # registry the keys just written. It is tried again on the next round.
            self.reason = "the previous shutdown has not finished yet"
            return False
        ready_flag = threading.Event()
        self._enough = threading.Event()
        self._thread = threading.Thread(target=self._serve, args=(ready_flag, self._enough), name="ricevitore-jaws",
                                        daemon=True)
        self._thread.start()
        ready_flag.wait(5.0)
        if not self.active and not self.reason:
            self.reason = "COM did not answer in time"
        return self.active

    def _serve(self, ready_flag: threading.Event, enough: threading.Event) -> None:
        """Registers the factory and stays alive: the calls arrive on COM's threads."""
        global _jaws_intake
        try:
            # pythoncom, when loaded, initializes COM on the thread that loads it: if nobody has
            # chosen (in the reader events.py does) here we want multithreaded, otherwise this thread
            # becomes an apartment without a message queue and whoever calls hangs.
            sys.coinit_flags = getattr(sys, "coinit_flags", 0)
            import pythoncom

            pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
            try:
                remove_registration()
                try:
                    self._register()
                    from win32com.server import policy

                    policy.CreateInstance = bound_create_instance   # never the class named in the registry
                    factory = pythoncom.MakePyFactory(CLSID_GRILLO_JAWS)
                    token = pythoncom.CoRegisterClassObject(
                        CLSID_GRILLO_JAWS, factory, pythoncom.CLSCTX_LOCAL_SERVER, pythoncom.REGCLS_MULTIPLEUSE)
                except Exception:
                    remove_registration()   # no half keys: nobody would serve them
                    raise
                try:
                    _jaws_intake = self.intake
                    self.reason = ""
                    self.active = True
                    ready_flag.set()
                    enough.wait()
                finally:
                    self.active = False
                    if _jaws_intake is self.intake:
                        _jaws_intake = None
                    pythoncom.CoRevokeClassObject(token)
                    remove_registration()
            finally:
                pythoncom.CoUninitialize()
        except Exception as e:
            self.reason = f"{type(e).__name__}: {e}"[:200]
            log.debug("JAWS receiver not active", exc_info=True)
        finally:
            ready_flag.set()

    def stop(self) -> None:
        global _jaws_intake
        if _jaws_intake is self.intake:
            _jaws_intake = None   # at once: whoever still holds an object stops talking to Grillo
        self._enough.set()
        if self._thread is not None:
            self._thread.join(3.0)
            if not self._thread.is_alive():
                self._thread = None


# --- the watcher: keeps on the receivers that can be on ------------------------

EVERY = 0.5       # seconds between one check and the next: NVDA, when it starts, must find its name free
JAWS_EVERY = 2.0  # for JAWS less often is enough: if it is installed we never take its name
RETRY = 60.0   # the maximum between two attempts to turn on a receiver that does not start
STABLE = 60.0   # on for this long: if it falls we start again from the shortest wait

_toolhelp = None  # (kernel32, the structure): prepared only once


def open_processes(session: int | None = None) -> set[str]:
    """The names (lowercase) of the programs open in this session. With Windows' list: a few milliseconds.

    Only this session (session is passed in the tests): another connected user's reader
    on the same PC has its own service and its own registry, and is no reason to step aside.
    A program whose session cannot be found out is counted: better to step aside for nothing."""
    global _toolhelp
    import ctypes
    from ctypes import wintypes

    if _toolhelp is None:
        class Speaker(ctypes.Structure):   # PROCESSENTRY32W
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                        ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                        ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", wintypes.WCHAR * 260)]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Speaker)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        _toolhelp = (kernel32, Speaker)
    kernel32, Speaker = _toolhelp
    say = wintypes.DWORD()
    if session is None and kernel32.ProcessIdToSessionId(kernel32.GetCurrentProcessId(), ctypes.byref(say)):
        session = say.value
    photo = kernel32.CreateToolhelp32Snapshot(2, 0)   # TH32CS_SNAPPROCESS
    if photo in (None, wintypes.HANDLE(-1).value):
        return set()
    names, voice = set(), Speaker()
    voice.dwSize = ctypes.sizeof(Speaker)
    try:
        goes = kernel32.Process32FirstW(photo, ctypes.byref(voice))
        while goes:
            if (session is None or not kernel32.ProcessIdToSessionId(voice.th32ProcessID, ctypes.byref(say))
                    or say.value == session):
                names.add(voice.szExeFile.lower())
            goes = kernel32.Process32NextW(photo, ctypes.byref(voice))
    finally:
        kernel32.CloseHandle(photo)
    return names


class Receivers:
    """The two receivers and whoever watches them: on if the user wants them and the real reader is not there.

    Each channel has its own thread and its own lock: the slow start of one does not delay the check
    of the other (NVDA, when it starts, must find the name of its service free).
    wants(channel) reads the setting; processes, foreign, clock, factories (who
    builds the receiver of each channel) and ui_access are passed only in the tests.

    With uiAccess (the core of an all-users install) the JAWS receiver never starts: COM serves its class object at
    the core's integrity, high (or medium + 16 for a standard account), and an application at medium level, such as
    Sonarpad, does not find it (REGDB_E_CLASSNOTREG, seen on elitedesk). Registering the name would only send those
    applications to an object they cannot reach. With every=0 no thread
    starts: the checks are done by calling step()."""

    def __init__(self, put: Callable[[tuple], None], wants: Callable[[str], bool],
                 processes: Callable[[], set[str]] | None = None, each: float = EVERY,
                 factories: dict[str, Callable[[Intake], object]] | None = None,
                 foreign: Callable[[], bool] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 ui_access: Callable[[], bool] | None = None):
        self.intake = Intake(put)
        if ui_access is None:
            from . import elevation

            ui_access = elevation.has_ui_access
        self._ui_access = ui_access
        self._wants = wants
        self._processes = processes or open_processes
        self._foreign = foreign or foreign_progid
        self._clock = clock
        self._factories = factories or {"nvda": NvdaReceiver, "jaws": JawsReceiver}
        channels = list(self._factories)
        self._receivers: dict[str, object | None] = dict.fromkeys(channels)
        self._locks = {channel: threading.Lock() for channel in channels}
        self._started = dict.fromkeys(channels, False)        # we turned it on and have not turned it off
        self._started_at = dict.fromkeys(channels, 0.0)
        self._wait = dict.fromkeys(channels, 0.0)      # how long to wait before retrying: it doubles
        self._retry_at = dict.fromkeys(channels, 0.0)
        self._state: dict[str, str] = {}   # the last state written in the journal, so as not to repeat it
        self._closed = threading.Event()
        if each > 0:
            for channel in channels:
                # Measured: a list of programs costs about 2 ms; so the two channels together
                # stay under 1% of a core.
                step = max(each, JAWS_EVERY) if channel == "jaws" else each
                threading.Thread(target=self._run, args=(channel, step), name=f"ricevitori-{channel}",
                                 daemon=True).start()

    def _run(self, channel: str, each: float) -> None:
        while not self._closed.is_set():
            self.step_of(channel)
            self._closed.wait(each)

    def active_ones(self) -> set[str]:
        return {channel for channel, r in self._receivers.items() if r is not None and r.active}

    def step(self) -> None:
        for channel in self._receivers:
            self.step_of(channel)

    def step_of(self, channel: str) -> None:
        """A check of one channel. Never raises: a broken receiver does not stop the other or the reader."""
        with self._locks[channel]:
            if self._closed.is_set():
                return
            try:
                self._check(channel, self._processes())
            except Exception as e:
                self._failed(channel, f"error ({type(e).__name__}: {e})"[:200])

    def _check(self, channel: str, open_ones: set[str]) -> None:
        receiver = self._receivers[channel]
        on = receiver is not None and receiver.active
        now = self._clock()
        if self._started[channel] and not on:   # it was on and no longer is: it fell by itself
            self._started[channel] = False
            self._failed(channel, "closed by itself")
        if not self._wants(channel):
            can, reason = False, "turned off in the settings"
        elif channel == "jaws" and self._ui_access():
            can, reason = False, ("the core has uiAccess: applications at medium level could not reach the JAWS "
                                  "object")
        else:
            # The registry is looked at only for JAWS, and only when off: when on the name is ours.
            can, reason = can_start(channel, open_ones, channel == "jaws" and not on and self._foreign())
        if not can:
            if on:
                receiver.stop()
            self._started[channel] = False
            self._wait[channel] = self._retry_at[channel] = 0.0   # when it can, it starts again at once
            self._log_note(channel, reason, 'Receiver "%s" turned off: %s', channel, reason)
        elif on:
            if now - self._started_at[channel] > STABLE:
                self._wait[channel] = 0.0
        elif now >= self._retry_at[channel]:
            if receiver is None:
                receiver = self._receivers[channel] = self._factories[channel](self.intake)
            if receiver.start():
                self._started[channel], self._started_at[channel] = True, now
                self._log_note(channel, "on", 'Receiver "%s" turned on', channel)
            else:
                self._failed(channel, getattr(receiver, "reason", "") or "does not start")

    def _failed(self, channel: str, reason: str) -> None:
        """It is retried, but ever more rarely: a receiver that cannot start (the program is missing,
        the name belongs to another) must not fill the journal nor start a process every half second."""
        self._wait[channel] = min(RETRY, max(EVERY, self._wait[channel] * 2))
        self._retry_at[channel] = self._clock() + self._wait[channel]
        self._log_note(channel, "failed: " + reason, 'Receiver "%s" not turned on: %s (will retry)', channel, reason)

    def _log_note(self, channel: str, state: str, message: str, *arguments) -> None:
        if self._state.get(channel) != state:   # a line at every change, not at every round
            self._state[channel] = state
            log.info(message, *arguments)

    def close(self) -> None:
        self._closed.set()
        for channel in self._receivers:
            with self._locks[channel]:
                receiver = self._receivers[channel]   # read in here: a round in progress may have just created it
                self._started[channel] = False
                if receiver is not None:
                    try:
                        receiver.stop()
                    except Exception as e:
                        log.warning('Receiver "%s" not closed cleanly: %s', channel, e)
