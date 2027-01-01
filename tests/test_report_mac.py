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
