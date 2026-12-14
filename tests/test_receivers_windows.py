# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the receivers that need real Windows: COM, the registry, the NVDA program.

Run them on Windows (python -m pytest tests/test_receivers_windows.py); elsewhere they are skipped.
The NVDA client is looked up in GRILLO_CLIENT_NVDA (a 64-bit nvdaControllerClient): without it, the
tests that use it are skipped.
"""

import os
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

from grillo import receivers as r  # noqa: E402

KEY = r"Software\Classes\FreedomSci.JawsApi"

# How Sonarpad calls: by name, late-bound. It prints what it answers and how long it takes.
JAWS_CLIENT = r'''
import sys, time
import win32com.client.dynamic as d
t = time.perf_counter()
try:
    j = d.Dispatch("FreedomSci.JawsApi")
    for testo in sys.argv[1:]:
        print("SayString", repr(j.SayString(testo, False)))
    j.StopSpeech()
    print("RunFunction", repr(j.RunFunction('BrailleString("x")')))
except Exception as e:
    print("ERRORE", type(e).__name__)
print("secondi", round(time.perf_counter() - t, 2))
'''

# A fake reader in another process: it keeps the JAWS receiver on until it is killed.
SERVER = r'''
import sys, time
sys.coinit_flags = 0
from grillo import receivers as r
j = r.JawsReceiver(r.Intake(lambda e: None))
print("avviato", j.start(), flush=True)
time.sleep(60)
'''


def _client(*texts):
    done = subprocess.run([sys.executable, "-c", JAWS_CLIENT, *texts], capture_output=True, text=True, timeout=20)
    return done.stdout


def _wait_for(condition, seconds=5.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.02)
    return condition()


def _seconds(output):
    return float(output.rsplit("secondi", 1)[1])


def _registered():
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY))
        return True
    except OSError:
        return False


@pytest.fixture
def jaws():
    seen_ones = []
    j = r.JawsReceiver(r.Intake(seen_ones.append))
    assert j.start() and j.active
    yield j, seen_ones
    j.stop()


def test_jaws_say_string_reaches_grillo(jaws):
    _, seen_ones = jaws
    output = _client("      Copiato", "")
    assert output.count("SayString True") == 2 and "RunFunction True" in output and "ERRORE" not in output
    # The empty string answers true and is not spoken; BrailleString("x") arrives for the bar.
    assert [(e[0], e[1], e[2]) for e in seen_ones] == [("detto_da_app", "Copiato", "jaws"), ("braille_da_app", "x", "jaws")]


def _plant_volatile(below: str, value: str) -> None:
    """A value under Grillo's volatile CLSID key, as any program of the user can write it (volatile like its parent)."""
    import ctypes
    import winreg

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    key = ctypes.c_void_p()
    outcome = advapi.RegCreateKeyExW(ctypes.c_void_p(winreg.HKEY_CURRENT_USER),
                                     ctypes.c_wchar_p(r"Software\Classes\CLSID" + "\\" + r.CLSID_GRILLO_JAWS + "\\" + below),
                                     0, None, 1, winreg.KEY_WRITE, None, ctypes.byref(key), None)
    assert not outcome, outcome
    data = ctypes.create_unicode_buffer(value)
    assert not advapi.RegSetValueExW(key, None, 0, winreg.REG_SZ, data, ctypes.sizeof(data))
    advapi.RegCloseKey(key)


def test_jaws_the_class_is_never_read_from_the_registry(jaws, tmp_path):
    """A normal program of the user writes PythonCOM and PythonCOMPath under Grillo's class in HKCU: pywin32's own
    factory would import its module in the reader (with uiAccess, at the level of administrators' windows). The
    object is bound in code: the planted module never runs, and the messages arrive as before."""
    _, seen_ones = jaws
    signal = tmp_path / "signal.txt"
    (tmp_path / "piantato.py").write_text(
        f"open({str(signal)!r}, 'a').write('importato')\n"
        "def crea():\n    raise SystemExit\n", encoding="utf-8")
    _plant_volatile("PythonCOMPath", str(tmp_path))
    _plant_volatile("PythonCOM", "piantato.crea")
    _plant_volatile("PythonCOMPolicy", "piantato.crea")
    output = _client("legato")
    assert "SayString True" in output and "ERRORE" not in output, output
    assert not signal.exists() and str(tmp_path) not in sys.path
    assert [(e[1], e[2]) for e in seen_ones if e[0] == "detto_da_app"] == [("legato", "jaws")]


def test_jaws_registers_no_pythoncom_key(jaws):
    import winreg

    with pytest.raises(OSError):
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                       r"Software\Classes\CLSID" + "\\" + r.CLSID_GRILLO_JAWS + r"\PythonCOM"))


def test_stopped_jaws_does_not_stay_registered(jaws):
    j, _ = jaws
    assert _registered() and not r.foreign_progid()
    j.stop()
    assert not j.active and not _registered()
    output = _client("x")
    assert "ERRORE" in output and _seconds(output) < 2


def test_jaws_fallen_reader_does_not_make_wait():
    server = subprocess.Popen([sys.executable, "-c", SERVER], stdout=subprocess.PIPE, text=True)
    try:
        assert server.stdout.readline().strip() == "avviato True"
        assert "SayString True" in _client("vivo")
        server.kill()
        server.wait(5)
        assert _registered()                         # the crash leaves the keys
        output = _client("morto")
        assert "ERRORE" in output and _seconds(output) < 2
    finally:
        server.kill()
        r.remove_registration()
    assert not _registered()


def test_jaws_restarts_on_the_remains_of_a_crash():
    r.JawsReceiver._register()                     # leftover keys, nobody serving
    j = r.JawsReceiver(r.Intake(lambda e: None))
    try:
        assert j.start()
        assert "SayString True" in _client("dopo")
    finally:
        j.stop()


def test_remove_registration_without_anything_is_not_an_error():
    r.remove_registration()
    r.remove_registration()
    assert not _registered()


CLIENT_NVDA = os.environ.get("GRILLO_CLIENT_NVDA", "")
NVDA_CLIENT = r'''
import ctypes, sys
d = ctypes.WinDLL(sys.argv[1])
d.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
d.nvdaController_brailleMessage.argtypes = [ctypes.c_wchar_p]
f = d.nvdaController_brailleMessage if len(sys.argv) > 3 else d.nvdaController_speakText
print(d.nvdaController_testIfRunning(), f(sys.argv[2]) if len(sys.argv) > 2 else "-")
'''


@pytest.mark.skipif(not os.path.exists(CLIENT_NVDA), reason="manca GRILLO_CLIENT_NVDA")
def test_nvda_real_program_and_real_client():
    seen_ones = []
    n = r.NvdaReceiver(r.Intake(seen_ones.append))

    def call(*a):
        return subprocess.run([sys.executable, "-c", NVDA_CLIENT, CLIENT_NVDA, *a], capture_output=True,
                              text=True, timeout=30).stdout.split()

    try:
        assert n.start()
        assert call("prova nvda") == ["0", "0"]
        assert _wait_for(lambda: seen_ones)
        assert [(e[1], e[2]) for e in seen_ones] == [("prova nvda", "nvda")]
        assert call("riga 3", "braille") == ["0", "0"]   # brailleMessage: it arrives as braille, not as voice
        assert _wait_for(lambda: len(seen_ones) == 2)
        assert seen_ones[1][:3] == ("braille_da_app", "riga 3", "nvda")
        assert not r.NvdaReceiver(r.Intake(lambda e: None)).start()   # the name is already taken
        n.stop()
        assert call()[0] != "0"                    # program closed, the name is free
    finally:
        n.stop()


# An application that creates the object once and keeps it: it speaks at every line it receives.
CLIENT_THAT_HOLDS = r'''
import sys
import win32com.client.dynamic as d
j = d.Dispatch("FreedomSci.JawsApi")
print("pronto", flush=True)
for riga in sys.stdin:
    try:
        print(repr(j.SayString(riga.strip(), False)), flush=True)
    except Exception as e:
        print("ERRORE", type(e).__name__, flush=True)
'''


def test_jaws_an_app_holding_the_object_no_longer_speaks_to_a_stopped_grillo(jaws):
    j, seen_ones = jaws
    app = subprocess.Popen([sys.executable, "-c", CLIENT_THAT_HOLDS], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           text=True)
    try:
        assert app.stdout.readline().strip() == "pronto"
        app.stdin.write("prima\n")
        app.stdin.flush()
        assert app.stdout.readline().strip() == "True"
        j.stop()                                    # Grillo steps aside (JAWS open, or setting off)
        app.stdin.write("dopo\n")
        app.stdin.flush()
        # False (the object still answers) or COM error (it is gone): either way, for the app, JAWS is not here.
        assert app.stdout.readline().strip() in ("False", "ERRORE com_error")
        assert [e[1] for e in seen_ones] == ["prima"]
    finally:
        app.kill()


# --- 32-bit applications: the 32-bit PowerShell of Windows acts as the application --------------

PS32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "SysWOW64", "WindowsPowerShell", "v1.0",
                    "powershell.exe")
CLIENT_NVDA_32 = os.environ.get("GRILLO_CLIENT_NVDA_32", "")


def _ps32(commands):
    done = subprocess.run([PS32, "-NoProfile", "-Command", commands], capture_output=True, text=True, timeout=60)
    return done.stdout.split()


@pytest.mark.skipif(not os.path.exists(PS32), reason="manca il PowerShell a 32 bit")
def test_jaws_from_a_32_bit_application(jaws):
    _, seen_ones = jaws
    output = _ps32("[IntPtr]::Size; $j = New-Object -ComObject FreedomSci.JawsApi; $j.SayString('da trentadue', $false)")
    assert output == ["4", "True"]                   # 4: it really is a 32-bit process
    assert [(e[1], e[2]) for e in seen_ones] == [("da trentadue", "jaws")]


@pytest.mark.skipif(not (os.path.exists(PS32) and os.path.exists(CLIENT_NVDA_32)),
                    reason="manca il PowerShell a 32 bit o GRILLO_CLIENT_NVDA_32")
def test_nvda_from_a_32_bit_application():
    seen_ones = []
    n = r.NvdaReceiver(r.Intake(seen_ones.append))
    signature = ('[DllImport(@"' + CLIENT_NVDA_32 + '")] public static extern int nvdaController_testIfRunning(); '
             '[DllImport(@"' + CLIENT_NVDA_32 + '", CharSet = CharSet.Unicode)] '
             "public static extern int nvdaController_speakText(string testo);")
    try:
        assert n.start()
        output = _ps32("[IntPtr]::Size; $c = Add-Type -MemberDefinition '" + signature + "' -Name Nvda32 -PassThru; "
                       "$c::nvdaController_testIfRunning(); $c::nvdaController_speakText('da trentadue')")
        assert output == ["4", "0", "0"]
        assert _wait_for(lambda: seen_ones)
        assert [(e[1], e[2]) for e in seen_ones] == [("da trentadue", "nvda")]
    finally:
        n.stop()


# --- the real NVDA program, without a client: name, shutdown, reader crash ----------------------------------

# A fake reader in another process: it keeps the NVDA program on until it is killed.
NVDA_PARENT = r"""
import time
from grillo import receivers as r
n = r.NvdaReceiver(r.Intake(lambda e: None))
print("avviato", n.start(), flush=True)
time.sleep(60)
"""


def _nvda_mute():
    return r.NvdaReceiver(r.Intake(lambda e: None))


def test_nvda_the_name_belongs_to_one_only_and_is_freed():
    first, second = _nvda_mute(), _nvda_mute()
    try:
        assert first.start() and first.active
        assert not second.start() and "1740" in second.reason   # the service name is already taken
        first.stop()
        assert not first.active
        assert second.start()                       # program closed, the name is free at once
    finally:
        first.stop()
        second.stop()


def test_nvda_fallen_reader_the_program_exits_and_frees_the_name():
    parent = subprocess.Popen([sys.executable, "-c", NVDA_PARENT], stdout=subprocess.PIPE, text=True)
    after = _nvda_mute()
    try:
        assert parent.stdout.readline().strip() == "avviato True"
        assert not after.start()                      # while the reader lives the name is its own
        parent.kill()
        parent.wait(5)
        assert _wait_for(after.start, 5.0)             # reader crashed, the program exits by itself
    finally:
        parent.kill()
        after.stop()


def test_jaws_failed_registration_leaves_no_keys(monkeypatch):
    import pythoncom

    def broken(*a):
        raise RuntimeError("finto")

    monkeypatch.setattr(pythoncom, "CoRegisterClassObject", broken)
    j = r.JawsReceiver(r.Intake(lambda e: None))
    try:
        assert not j.start() and "finto" in j.reason
        assert not _registered()
    finally:
        j.stop()


def test_open_processes_only_of_this_session():
    io = os.path.basename(sys.executable).lower()
    assert io in r.open_processes()
    assert io not in r.open_processes(session=0x7FFFFFF0)   # a session that does not exist: we are not there


# --- the real NVDA program with the real client and hostile input -------------------------------

HOSTILE_CLIENT = r"""
import ctypes, sys, threading
d = ctypes.WinDLL(sys.argv[1])
d.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
d.nvdaController_speakSsml.argtypes = [ctypes.c_wchar_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
modo = sys.argv[2]
if modo == "ssml":
    ssml = "<speak>uno <mark name='m'/>due &amp; tre</speak>"
    print(d.nvdaController_speakSsml(ssml, -1, 0, 1), d.nvdaController_speakSsml(ssml.replace("uno", "quattro"), -1, 0, 0))
elif modo == "enorme":
    print(d.nvdaController_speakText("x" * 200_000), d.nvdaController_speakText("dopo"))
elif modo == "surrogato":
    print(d.nvdaController_speakText("mezzo \ud83d carattere"), d.nvdaController_speakText("dopo"))
elif modo == "insieme":
    esiti = []
    def parla(n):
        for i in range(50):
            esiti.append(d.nvdaController_speakText(f"filo {n} messaggio {i} " + "abc " * 40))
    fili = [threading.Thread(target=parla, args=(n,)) for n in range(8)]
    [f.start() for f in fili]
    [f.join() for f in fili]
    print(len(esiti), sum(1 for e in esiti if e))
"""


class Everything:
    """An input with no limits, to see everything the NVDA program passes on."""

    def __init__(self):
        self.seen_ones = []

    def text(self, raw, channel, ssml=False):
        self.seen_ones.append(r.without_ssml(raw) if ssml else r.clean(raw))


@pytest.fixture
def real_nvda():
    everything = Everything()
    n = r.NvdaReceiver(everything)
    assert n.start()
    yield n, everything.seen_ones
    n.stop()


def _hostile(mode):
    return subprocess.run([sys.executable, "-c", HOSTILE_CLIENT, CLIENT_NVDA, mode], capture_output=True, text=True,
                          timeout=60).stdout.split()


with_client = pytest.mark.skipif(not os.path.exists(CLIENT_NVDA), reason="manca GRILLO_CLIENT_NVDA")


@with_client
def test_nvda_speak_ssml_with_the_real_client(real_nvda):
    n, seen_ones = real_nvda
    assert _hostile("ssml") == ["0", "0"]             # async and sync: both return at once
    assert _wait_for(lambda: len(seen_ones) == 2)
    assert seen_ones == ["uno due & tre", "quattro due & tre"] and n.active


@with_client
def test_nvda_a_huge_message_is_cut_and_the_program_stays(real_nvda):
    n, seen_ones = real_nvda
    assert _hostile("enorme") == ["0", "0"]
    assert _wait_for(lambda: len(seen_ones) == 2)
    assert seen_ones == ["x" * r.LONG, "dopo"] and n.active


@with_client
def test_nvda_half_a_character_breaks_nothing(real_nvda):
    n, seen_ones = real_nvda
    assert _hostile("surrogato")[-1] == "0"           # the next one arrives anyway
    assert _wait_for(lambda: "dopo" in seen_ones)
    assert n.active and all("\ud83d" not in v for v in seen_ones)
    if len(seen_ones) == 2:
        assert seen_ones[0].startswith("mezzo") and seen_ones[0].endswith("carattere")


@with_client
def test_nvda_many_calls_at_once_arrive_whole(real_nvda):
    import re

    n, seen_ones = real_nvda
    assert _hostile("insieme") == ["400", "0"]        # 8 threads for 50 messages, no error
    assert _wait_for(lambda: len(seen_ones) == 400, 10.0)
    correct = re.compile(r"filo \d messaggio \d+ (abc ){39}abc")
    assert all(correct.fullmatch(v) for v in seen_ones)   # no line mixed with another
    assert len(set(seen_ones)) == 400 and n.active


# --- how the Reader says what it receives (Reader._spoken_from_app, without starting a reader) -----

class FakeVoice:
    """Records what it is asked to say. With key=True, a key arrives after the first piece."""

    def __init__(self, key=False):
        self.gen, self.key, self.spoken_texts = 0, key, []

    def generation(self):
        return self.gen

    def speak(self):
        return False

    def say(self, text, interrupt=True, since=None, force=False, generation=None, written=False):
        self.spoken_texts.append((text, generation))
        if self.key:
            self.gen += 1


@pytest.fixture
def fake_reader():
    from types import SimpleNamespace

    module = pytest.importorskip("grillo.reader")
    fake = SimpleNamespace(voice=FakeVoice(), intake=SimpleNamespace(spoken=lambda: None), _backlog=r.Backlog(),
                            _announced={}, _spoken_by_apps={}, braille=pytest.importorskip("grillo.braille").Braille(None))
    return module.Reader, fake


def test_reader_a_key_halfway_stops_the_following_pieces_too(fake_reader):
    Reader, fake = fake_reader
    fake.voice = FakeVoice(key=True)
    Reader._spoken_from_app(fake, "parole da dire " * 80, "nvda", time.perf_counter())
    assert len(fake.voice.spoken_texts) >= 4
    # All the pieces with the generation from before the key: the voice, which now has another, discards them.
    assert {g for _, g in fake.voice.spoken_texts} == {0}


def test_reader_after_a_long_message_the_following_one_passes(fake_reader):
    Reader, fake = fake_reader
    t = time.perf_counter()
    Reader._spoken_from_app(fake, "x" * 4000, "nvda", t)
    before = len(fake.voice.spoken_texts)
    Reader._spoken_from_app(fake, "dopo", "nvda", t)   # the voice is idle: nothing waiting
    assert fake.voice.spoken_texts[before:] == [("dopo", 0)]


def test_reader_notice_and_message_equal_are_said_once(fake_reader):
    Reader, fake = fake_reader
    t = time.perf_counter()
    Reader._spoken_from_app(fake, "Copiato", "nvda", t)
    Reader._announcement(fake, "Copiato", 0, t)         # the same sentence as a Windows notification
    assert [d[0] for d in fake.voice.spoken_texts] == ["Copiato"]
    Reader._announcement(fake, "Salvato", 0, t)
    Reader._spoken_from_app(fake, "Salvato", "jaws", t)
    assert [d[0] for d in fake.voice.spoken_texts] == ["Copiato", "Salvato"]
    Reader._spoken_from_app(fake, "Riga 3", "nvda", t)
    Reader._spoken_from_app(fake, "Riga 3", "nvda", t)   # the app said it twice on purpose: twice
    assert [d[0] for d in fake.voice.spoken_texts][2:] == ["Riga 3", "Riga 3"]
