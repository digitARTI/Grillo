# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""«Report a problem» on the Mac: what is taken out of the file, what it says of the Mac, where it is saved, the
clipboard. What asks macOS is skipped elsewhere."""

import sys
import threading
import time
from datetime import datetime

import pytest

from grillo import report
from grillo.mac import report as mac_report

WHEN = datetime(2027, 1, 1, 15, 30)
MACOS = pytest.mark.skipif(sys.platform != "darwin", reason="solo su macOS")
PRIVATE = ("luisa", "bianchi", "lettera", "clinica", "macbook di")


@pytest.fixture
def luisa(monkeypatch, settings_tmp):
    """The Mac of Luisa Bianchi, whose account is «lbianchi»."""
    monkeypatch.setattr(report.sys, "platform", "darwin")
    monkeypatch.setattr(report.Path, "home", staticmethod(lambda: report.Path("/Users/lbianchi")))
    monkeypatch.setattr(report.getpass, "getuser", lambda: "lbianchi")
    monkeypatch.setattr(report.socket, "gethostname", lambda: "MacBook-di-Luisa.local")
    monkeypatch.setattr(mac_report, "_full_name", lambda: "Luisa Bianchi")
    monkeypatch.setattr(mac_report, "_scutil", lambda what: {
        "ComputerName": "MacBook di Luisa", "LocalHostName": "MacBook-di-Luisa", "HostName": ""}[what])


@pytest.mark.parametrize("text", [
    "/Users/lbianchi/Documents/Lettera a Luisa.docx", "/Users/luisa/x.log", "/Volumes/Clinica Bianchi/a.txt",
    "file:///Users/lbianchi/Lettera%20a%20Luisa.pdf", "/System/Volumes/Data/Users/luisa/Lettera", "~/Lettera a Luisa.txt",
    "'~/Clinica/Lettera'", "~luisa/Desktop", "/private/var/folders/a1/luisa/T/x", "/Network/Servers/clinica/home/luisa",
    "smb://MacBook-di-Luisa.local/Clinica", "afp://luisa@macbook-di-luisa.local/Public",
    "connected to MacBook di Luisa", "MACBOOK DI LUISA (2)", "MacBook-di-Luisa.local answered", "user lbianchi",
    "Luisa Bianchi", "AirPods di Luisa", "Luisa’s iPhone", "Luisa's iPhone"])
def test_nothing_of_the_person_stays(luisa, text):
    out = report.clean(f"open {text}\nnext line")
    assert not [w for w in PRIVATE if w in out.lower()], out
    assert out.startswith("open ") and out.endswith("\nnext line")


@pytest.mark.parametrize("text, out", [
    ("/Users/x/Documents/Perche no? Lettera alla clinica.docx", "<path>.docx"),
    ("'/Users/x/Perche no? Lettera alla clinica.docx' not read", "'<path>.docx' not read"),
    ('"/Users/x/Clinica: lettera*", line 3', '"<path>", line 3'),
    ("/Volumes/Clinica <Villa>|Lettera", "<path>"),
    ("~/Clinica: Villa/Lettera.pdf (2)", "<path>.pdf (2)"),
    ("file:///Users/x/Clinica: Villa/Lettera.pdf", "<path>.pdf"),
    ("[Errno 2] No such file or directory: '/Users/x/Perche no? Lettera'", "[Errno 2] No such file or directory: '<path>'"),
    ("cwd:/Users/x/Clinica Villa/Lettera", "cwd:<path>"), ("cwd:~/Clinica Villa/Lettera", "cwd:<path>"),
    ("'/Users/x/Clinica' -> '/Users/x/Lettera: due'", "'<path>' -> '<path>'"),
    ("/Users/x/Clinica->/Users/x/Lettera", "<path>"),
    ("'/Users/x/Referto v2.pdf di Anna Rossi.pages' not read", "'<path>' not read"),
    ('"/Users/x/Referto v2.pdf di Anna Rossi.docx", line 3', '"<path>.docx", line 3')])
def test_a_path_of_the_mac_holds_what_windows_does_not_allow(luisa, text, out):
    """On the Mac only / and the end of the line cannot be in a name."""
    assert report.clean(text) == out


def test_on_windows_a_path_ends_where_a_name_cannot_go_on(luisa, monkeypatch):
    monkeypatch.setattr(report.sys, "platform", "win32")
    assert report.clean("/home/x/foo: 3 windows") == "<path>: 3 windows"
    assert report.clean(r"C:\Clinica\Lettera: 3 windows") == "<path>: 3 windows"


@pytest.mark.parametrize("text, out", [
    ("Cuffie Luisa", "Cuffie <user>"), ("Luisa-iPhone", "<user>-iPhone"), ("iPhone (Luisa)", "iPhone (<user>)"),
    ("luisa-iphone answered", "<user>-iphone answered"), ("ipad_luisa", "ipad_<user>"), ("LUISA HEADSET", "<user> HEADSET"),
    ("Luisas iPhone", "<user>s iPhone")])
def test_the_owner_s_name_in_a_device_goes_wherever_it_is(luisa, text, out):
    assert report.clean(text) == out


def test_the_rest_of_the_line_stays(luisa):
    assert report.clean("MacBook di Luisa: 3 windows") == "<computer>: 3 windows"
    assert report.clean("process 12 of Safari, AXButton:AXCloseButton") == "process 12 of Safari, AXButton:AXCloseButton"


@pytest.mark.parametrize("name", ["Mac", "iMac", "MacBook Pro", "Mac mini", "localhost", "MacBook-Pro"])
def test_a_computer_named_as_every_mac_does_not_spoil_the_rest(luisa, monkeypatch, name):
    monkeypatch.setattr(mac_report, "_scutil", lambda what: name)
    monkeypatch.setattr(report.socket, "gethostname", lambda: f"{name}.local")
    text = "on the Mac, macOS 15, iMac, MacBook Pro, Mac mini, localhost, MacBook-Pro"
    assert report.clean(text) == text


def test_a_name_that_is_a_word_does_not_spoil_the_rest(luisa, monkeypatch):
    monkeypatch.setattr(mac_report, "_full_name", lambda: "Will Page")
    assert report.clean("the page will open") == "the page will open"
    assert report.clean("Will Page, Will’s iPad") == "<user>, <user>’s iPad"


def test_a_mac_that_does_not_say_its_names(luisa, monkeypatch):
    def broken(*a):
        raise OSError("no")

    monkeypatch.setattr(mac_report, "_full_name", broken)
    monkeypatch.setattr(mac_report, "_scutil", broken)
    users, computers = report.identity()
    assert "lbianchi" in users and "MacBook-di-Luisa" in computers


@pytest.mark.parametrize("value, shown", [
    ("com.apple.voice.compact.it-IT.Alice", True), ("com.apple.speech.synthesis.voice.Luca", True),
    ("com.apple.speech.personalvoice.Luisa", False), ("Voce di Luisa", False)])
def test_the_apple_voice(settings_tmp, value, shown):
    settings_tmp.set("reader.voice_apple", value)
    assert report._setting("reader.voice_apple") == (value if shown else f"<{len(value)} characters>")


# --- what it says of the Mac ------------------------------------------------------------------------------

def test_the_facts_of_the_mac(settings_tmp, monkeypatch):
    monkeypatch.setattr(report.sys, "platform", "darwin")
    monkeypatch.setattr(mac_report, "FACTS", (
        ("macOS", lambda: "15.8.3 (24H241)"), ("Processor", lambda: "x86_64"), ("VoiceOver", lambda: 1 / 0)))
    lines = report._about().splitlines()
    assert "macOS: 15.8.3 (24H241)" in lines and "Processor: x86_64" in lines
    assert "VoiceOver: not known (ZeroDivisionError)" in lines  # the others stay
    assert not [line for line in lines if line.startswith(("Windows", "Token"))]


@MACOS
def test_the_real_facts():
    facts = dict(line.split(": ", 1) for line in mac_report.facts())
    assert list(facts) == ["macOS", "Processor", "Permission, Accessibility", "Permission, Input monitoring",
                           "Permission, Screen recording", "Permission, Microphone", "VoiceOver"]
    assert facts["macOS"][0].isdigit() and "(" in facts["macOS"]
    assert facts["Processor"].split(" ")[0].rstrip(",") in ("arm64", "x86_64")
    assert {facts["Permission, Accessibility"], facts["Permission, Input monitoring"],
            facts["Permission, Screen recording"]} <= {"given", "MISSING"}
    assert facts["Permission, Microphone"] in ("given", "MISSING", "not asked yet")
    assert facts["VoiceOver"] in ("on", "off")


@MACOS
def test_no_permission_is_asked(monkeypatch):
    from grillo.mac import permissions

    asked = []
    for name in ("accessibility", "screen_recording", "input_monitoring"):
        monkeypatch.setattr(permissions, name, lambda ask=False: asked.append(ask) or True)
    mac_report.facts()
    assert asked == [False] * 3


# --- where it is saved ----------------------------------------------------------------------------------

@pytest.fixture
def folders(tmp_path, monkeypatch, settings_tmp):
    monkeypatch.setattr(report.sys, "platform", "darwin")
    monkeypatch.setattr(mac_report, "SAVE_WAIT", 0.2)
    monkeypatch.setattr(report.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(report.install_mode, "data_dir", lambda: tmp_path / "data")
    for name in ("Desktop", "Documents", "data"):
        (tmp_path / name).mkdir()
    return tmp_path


def test_the_folders_of_the_mac(folders):
    assert report.folders() == [(folders / "Desktop", "desktop"), (folders / "Documents", "documents"),
                                (folders / "data" / "segnalazioni", "grillo")]


def test_it_is_saved_on_the_desktop(folders):
    path, where = report.save("perché", WHEN)
    assert where == "desktop" and path.parent == folders / "Desktop"
    assert path.read_bytes() == b"\xef\xbb\xbf" + "perché".encode()


def test_denied_folders_are_left_at_once(folders, monkeypatch):
    real = report._write_new

    def denied(folder, *a):
        if folder.name != "segnalazioni":
            raise PermissionError(1, "Operation not permitted")
        return real(folder, *a)

    monkeypatch.setattr(report, "_write_new", denied)
    path, where = report.save("a", WHEN)
    assert where == "grillo" and path.read_text(encoding="utf-8-sig") == "a"


def test_a_question_of_macos_is_not_waited_for(folders, monkeypatch):
    """macOS asks the person whether the program may use the Desktop, and the write waits for the answer."""
    real, answer, late = report._write_new, threading.Event(), threading.Event()

    def asked(folder, *a):
        if folder.name == "Desktop":
            answer.wait(10)
            path = real(folder, *a)
            late.set()
            return path
        return real(folder, *a)

    monkeypatch.setattr(report, "_write_new", asked)
    begin = time.monotonic()
    path, where = report.save("a", WHEN)
    assert where == "documents" and path.exists() and time.monotonic() - begin < 2
    answer.set()  # the person says yes later: a second file nobody was told about does not stay
    assert late.wait(5)
    end = time.monotonic() + 5
    while list((folders / "Desktop").iterdir()) and time.monotonic() < end:
        time.sleep(0.01)
    assert list((folders / "Desktop").iterdir()) == []


@pytest.mark.parametrize("name", ["Niccol\u00f2 Bianchi", "Niccolo\u0300 Bianchi"])
@pytest.mark.parametrize("written", ["Niccol\u00f2", "Niccolo\u0300"])
def test_an_accent_is_the_same_however_it_is_written(luisa, monkeypatch, name, written):
    """macOS writes ò as one character or as two, as it happens."""
    monkeypatch.setattr(mac_report, "_full_name", lambda: name)
    assert report.clean(f"Cuffie {written}") == "Cuffie <user>"
    assert report.redact(f"by {written} now", name.split()[0], "", []) == "by <user> now"
    assert report.redact(f"{written}123", "", "", [name.split()[0] + "123"]) == "<key>"


def test_closing_grillo_while_macos_asks_does_not_lose_the_report(folders, monkeypatch):
    """The supervisor waits CLOSE_WAIT seconds, then ends the process: no folder that macOS asks about can take them all."""
    import io
    import json

    from grillo import diagnosis, report_run, reporting

    monkeypatch.setattr(mac_report, "SAVE_WAIT", 3.0)   # the real one
    monkeypatch.setattr(report, "state_sections", lambda processes: [])
    monkeypatch.setattr(diagnosis, "photograph", lambda write, hwnd, texts=False: write("WINDOW"))
    monkeypatch.setattr(report_run, "to_clipboard", lambda path: False)
    real, answer, asked = report._write_new, threading.Event(), threading.Event()

    def write(folder, *a):
        if folder.name != "segnalazioni":
            asked.set()
            answer.wait(20)
        return real(folder, *a)

    monkeypatch.setattr(report, "_write_new", write)

    class Input:
        lines = [json.dumps({"mode": "photo", "hwnd": 1}).encode() + b"\n"]

        def readline(self, size=-1):
            if self.lines:
                return self.lines.pop()
            assert asked.wait(10)
            return b""   # Grillo closes, with the question on the screen

    out = io.StringIO()
    runner = threading.Thread(target=report_run.run, args=(Input(), out), daemon=True)
    runner.start()
    assert asked.wait(10)
    runner.join(reporting.CLOSE_WAIT - 0.5)
    answer.set()
    assert not runner.is_alive(), "the supervisor would have ended it: no report"
    assert json.loads(out.getvalue())["where"] == "grillo"
    assert len(list((folders / "data" / "segnalazioni").iterdir())) == 1


@MACOS
def test_the_main_thread_hears_which_app_comes_in_front(monkeypatch):
    """NSWorkspace learns it from the run loop of the main thread: without one it goes on naming the app of the start."""
    Foundation = pytest.importorskip("Foundation")
    from grillo import report_run

    heard, seen = threading.Event(), []

    def run(source, output):
        Foundation.NSOperationQueue.mainQueue().addOperationWithBlock_(heard.set)
        seen.append(heard.wait(5))

    monkeypatch.setattr(report_run, "run", run)
    monkeypatch.setattr(report_run, "Pipe", lambda fd: None)
    monkeypatch.setattr(report_run.elevation, "prepare_comtypes", lambda: None)
    monkeypatch.setattr(report_run.os, "_exit", seen.append)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(sys, "coinit_flags", 0, raising=False)
    report_run.main()
    assert seen == [True, 0]


# --- the clipboard --------------------------------------------------------------------------------------

@MACOS
def test_the_file_goes_in_the_clipboard_as_finder_copies_it(tmp_path):
    AppKit = pytest.importorskip("AppKit")
    path = tmp_path / "Segnalazione Grillo perché.txt"
    path.write_text("a", encoding="utf-8")
    board = AppKit.NSPasteboard.pasteboardWithUniqueName()  # not the one of whoever is at the Mac
    if board is None:
        pytest.skip("no graphical session")
    try:
        board.setString_forType_("before", AppKit.NSPasteboardTypeString)
        assert mac_report.to_clipboard(path, board)
        urls = board.readObjectsForClasses_options_([AppKit.NSURL], None)
        assert [report.Path(str(u.path())).samefile(path) for u in urls] == [True]
        assert "public.file-url" in board.types() and board.stringForType_(AppKit.NSPasteboardTypeString) != "before"
    finally:
        board.releaseGlobally()
