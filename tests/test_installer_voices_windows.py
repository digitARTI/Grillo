# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""installatore/voci.ps1: the 64-bit helper that lists the Windows voices for the installer and lets them speak.

The 32-bit installer starts it with the 64-bit PowerShell and talks to it through files (voci.txt, comando.txt,
detto.txt). Here it runs with -Muto: nothing is heard, and every sentence is written to detto.txt when its speech
stream starts, so the delay from the command to the voice can be measured (printed with -s).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("serve Windows", allow_module_level=True)

from grillo import voices  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "installatore" / "voci.ps1"
POWERSHELL = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0"
                 / "powershell.exe")
FAKE_32 = r"SOFTWARE\WOW6432Node\Microsoft\Speech\Voices\Tokens\GrilloProvaSolo32"


class Helper:
    """voci.ps1 started for a test, with a parent of its own that the test can kill."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
        self.process = subprocess.Popen([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                         "-File", str(SCRIPT), "-Cartella", str(folder), "-Padre",
                                         str(self.parent.pid), "-Muto"],
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self._read = 0  # lines of detto.txt already returned
        self.sent = 0.0  # when the last command was written

    def lines(self, timeout: float = 30) -> list[str]:
        """The lines of voci.txt, "fine" included, as soon as it is there."""
        path = self.folder / "voci.txt"
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if path.exists():
                return path.read_bytes().decode("utf-8-sig").splitlines()
            assert self.process.poll() is None, self.output()
            time.sleep(0.05)
        raise AssertionError("no voci.txt: " + self.output())

    def voices(self) -> list[tuple[str, str, str]]:
        """(family, name, language) for each voice, in the order of voci.txt."""
        lines = self.lines()
        assert lines[-1] == "fine"
        return [tuple(line.split("\t")) for line in lines[:-1]]

    def command(self, text: str) -> None:
        """comando.txt written aside and renamed, as the installer does."""
        aside = self.folder / "comando.tmp"
        aside.write_text(text + "\r\n", encoding="utf-8-sig")
        self.sent = time.monotonic()
        os.replace(aside, self.folder / "comando.txt")
        end = time.monotonic() + 5  # taken by the helper: the next command does not overwrite this one
        while (self.folder / "comando.txt").exists():
            assert time.monotonic() < end and self.process.poll() is None, "comando.txt not taken: " + self.output()
            time.sleep(0.005)

    def say(self, family: str, text: str) -> None:
        """The first voice of that family says text."""
        number = next(n for n, (f, _name, _lang) in enumerate(self.voices(), 1) if f == family)
        self.command(f"parla\t{number}\t{text}")

    def said(self, timeout: float = 5) -> str | None:
        """The next sentence the helper started to say, or None if none starts within timeout."""
        path = self.folder / "detto.txt"
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if path.exists():
                lines = path.read_bytes().decode("utf-8").splitlines()
                if len(lines) > self._read:
                    self._read += 1
                    return lines[self._read - 1]
            time.sleep(0.005)
        return None

    def kill_parent(self) -> None:
        self.parent.kill()
        self.parent.wait(5)

    def output(self) -> str:
        if self.process.poll() is None:
            return "(still running)"
        return self.process.stdout.read().decode("utf-8", "replace")

    def close(self) -> None:
        for p in (self.process, self.parent):
            if p.poll() is None:
                p.kill()
                p.wait(5)
        self.process.stdout.close()


@pytest.fixture
def helper(tmp_path):
    h = Helper(tmp_path)
    yield h
    h.close()


def test_lists_the_same_voices_as_grillo(helper):
    start = time.monotonic()
    helper.lines()
    print(f"voci.txt after {(time.monotonic() - start) * 1000:.0f} ms")
    found = [(f, n) for f, n, _lang in helper.voices() if f != "solo32"]
    assert found == [(v["famiglia"], v["nome"]) for v in voices.listing()]  # the same order: the installer keeps it


def test_the_list_is_utf8_with_bom_and_the_languages_are_those_of_grillo(helper):
    helper.lines()
    assert (helper.folder / "voci.txt").read_bytes().startswith(b"\xef\xbb\xbf")
    languages = {(v["famiglia"], v["nome"]): v["lingua"] for v in voices.listing()}
    for family, name, language in helper.voices():
        if family != "solo32":
            assert language == languages[(family, name)]
    assert not (helper.folder / "voci.tmp").exists()


def test_each_family_speaks(helper):
    for family in sorted({f for f, _n, _l in helper.voices()} - {"solo32"}):
        helper.say(family, "Prova")
        assert helper.said(timeout=5) == "Prova", family
        print(f"{family}: {(time.monotonic() - helper.sent) * 1000:.0f} ms from the command to the speech stream")


def test_every_voice_speaks(helper):
    listed = helper.voices()
    for again in (False, True):
        for number, (family, name, _lang) in enumerate(listed, 1):
            if family == "solo32":
                continue
            helper.command(f"parla\t{number}\tVoce {number}")
            assert helper.said(timeout=5) == f"Voce {number}", name
            print(f"{name}{' again' if again else ''}: {(time.monotonic() - helper.sent) * 1000:.0f} ms")


def test_a_tab_is_part_of_the_text(helper):
    helper.voices()
    helper.command("parla\t1\tDue\tcampi")  # a tab in the text is part of it
    assert helper.said(timeout=5) == "Due\tcampi"


def test_the_same_command_twice_speaks_twice(helper):
    helper.voices()
    for _ in range(2):
        helper.command("parla\t1\tAncora")
        assert helper.said(timeout=5) == "Ancora"


def test_a_wrong_command_is_ignored(helper):
    count = len(helper.voices())
    helper.command(f"parla\t{count + 1}\tNessuna")
    helper.command("altro")
    time.sleep(0.5)
    assert helper.process.poll() is None
    helper.command("parla\t1\tSì, ancora qui")
    assert helper.said(timeout=5) == "Sì, ancora qui"  # the wrong ones said nothing


def test_an_error_in_a_turn_does_not_end_it(helper):
    helper.voices()
    (helper.folder / "detto.txt").mkdir()  # detto.txt cannot be written: the turn fails
    helper.command("parla\t1\tPersa")
    time.sleep(0.5)
    assert helper.process.poll() is None
    (helper.folder / "detto.txt").rmdir()
    helper.command("parla\t1\tDopo l'errore")
    assert helper.said(timeout=5) == "Dopo l'errore"


def test_it_ends_with_esci(helper):
    helper.voices()
    helper.command("esci")
    assert helper.process.wait(5) == 0


def test_it_ends_with_its_parent(helper):
    helper.voices()
    helper.kill_parent()
    assert helper.process.wait(5) is not None


def test_it_ends_at_once_without_a_parent(tmp_path):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait(5)
    r = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                        str(SCRIPT), "-Cartella", str(tmp_path), "-Padre", str(gone.pid), "-Muto"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_it_refuses_what_it_does_not_know(tmp_path):
    for args in ([], ["-Cartella", "relativa", "-Padre", str(os.getpid())],
                 ["-Cartella", str(tmp_path / "manca"), "-Padre", str(os.getpid())],
                 ["-Cartella", str(tmp_path), "-Padre", "0"]):
        r = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                            str(SCRIPT), *args], capture_output=True, text=True, timeout=60)
        assert r.returncode == 2, (args, r.stdout + r.stderr)


def _elevated() -> bool:
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


@pytest.mark.skipif(not _elevated(), reason="writes a fake 32-bit voice in HKLM: administrators only")
def test_a_voice_only_32_bit_is_listed_as_such(tmp_path):
    import winreg

    flags = winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY
    try:
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, FAKE_32, 0, flags) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "Grillo Prova Solo32")
            with winreg.CreateKeyEx(key, "Attributes", 0, flags) as attributes:
                winreg.SetValueEx(attributes, "Language", 0, winreg.REG_SZ, "410;409")
                winreg.SetValueEx(attributes, "Vendor", 0, winreg.REG_SZ, "Prova")
        h = Helper(tmp_path)
        try:
            listed = h.voices()
        finally:
            h.close()
    finally:
        for sub in (FAKE_32 + r"\Attributes", FAKE_32):
            try:
                winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, sub, winreg.KEY_WOW64_64KEY)
            except FileNotFoundError:
                pass
    assert ("solo32", "Grillo Prova Solo32", "410") in listed
    assert "Grillo Prova Solo32" not in {v["nome"] for v in voices.listing()}
    # the 64-bit voices are not listed twice, even if they are in the 32-bit registry too
    assert [n for f, n, _l in listed if f == "solo32"] == ["Grillo Prova Solo32"]
