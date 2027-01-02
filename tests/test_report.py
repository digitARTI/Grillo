# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""report.py: the file of «Report a problem»: what is in it, what is taken out, where it is saved."""

import logging
import os
from datetime import datetime

import pytest

from grillo import private_log, report, settings

WHEN = datetime(2027, 1, 1, 15, 30)
TIME = "2027-01-01 10:00:00,000 INFO grillo.private_log: "
ON, OFF = TIME + private_log.TEXTS_ON, TIME + private_log.TEXTS_OFF


def redact(text, user="Mario Rossi", computer="DESKTOP-AB12", secrets=()):
    return report.redact(text, user, computer, secrets)


# --- what is taken out ------------------------------------------------------------------------

@pytest.mark.parametrize("path", [
    r"C:\Users\Mario Rossi\x.log", r"C:\\Users\\Mario Rossi\\x.log", "C:/Users/Mario Rossi/x.log",
    r"c:\users\MARIO ROSSI\x.log", "file:///C:/Users/Mario%20Rossi/x.log"])
def test_the_home_folder_goes(path):
    assert redact(f"open {path} failed") == "open <path>.log failed"


@pytest.mark.parametrize("path", [r"C:\Users\MARIOR~1\AppData\x", r"D:\Users\anna\x", r"C:\Users\Public\x", r"C:\Windows\x"])
def test_the_other_folders_go(path):
    assert redact(path) == "<path>"


def test_the_name_alone_goes_only_as_a_whole_word():
    assert redact("Cuffie di mario, mario_2, Mariolino", user="Mario") == "Cuffie di <user>, <user>_2, Mariolino"


def test_a_short_or_common_name_does_not_spoil_the_rest():
    text = "a log of the logs: catalog"
    assert redact(text, user="a") == text
    assert redact(text, user="Lo") == text
    assert redact("logs catalog", user="Log") == "logs catalog"
    assert redact(r"grillo\logs, Windows, reader", user="Grillo") == r"grillo\logs, Windows, reader"


def test_the_computer_the_keys_and_the_addresses_go():
    out = redact("on desktop-ab12, key abcd1234efgh, mario@example.com", secrets=["abcd1234efgh", ""])
    assert out == "on <computer>, key <key>, <email>"


def test_a_key_that_is_not_in_the_settings_goes_too():
    out = redact("sk-proj-abcdefghijklmnop1234 and https://x.it/v1?key=qwerty99&model=a")
    assert out == "<key> and https://x.it"


def test_clean_uses_this_computer_and_the_keys_of_the_settings(settings_tmp, monkeypatch):
    monkeypatch.setattr(report, "identity", lambda: (["Mario"], ["PC-DI-MARIO"]))
    monkeypatch.setattr(report, "_secrets", lambda: ["chiave-segreta"])
    assert report.clean("PC-DI-MARIO mario chiave-segreta") == "<computer> <user> <key>"


# --- the state of Grillo ------------------------------------------------------------------------

@pytest.fixture
def logs(tmp_path, settings_tmp, monkeypatch):
    folder = tmp_path / "logs"
    folder.mkdir()
    monkeypatch.setattr(report, "log_folders", lambda: [folder])
    return folder


def test_the_state_says_versions_and_logs(logs, monkeypatch):
    (logs / "reader.log").write_text(f"{OFF}\n" + "\n".join(f"line {i}" for i in range(500)), encoding="utf-8")
    (logs / "errors-reader.log").write_text(f"{OFF}\nTraceback", encoding="utf-8")
    (logs / "avvio.log").write_text("does not start", encoding="utf-8")
    sections = dict(report.state_sections([{"chi": "nucleo", "vivo": True, "pid": 7, "avvii": 2, "ui_access": "yes"}]))
    about = sections["Grillo"]
    system = ("macOS: ", "Processor: ") if report.sys.platform == "darwin" else ("Windows: ", "Token: ", "Install: ")
    for word in ("Version: ", "base ", *system, "Voice: ", "Texts in the logs: no"):
        assert word in about, word
    assert "core: running, process 7, starts 2" in sections["Processes"]
    assert "line 499" in sections["reader.log"] and "line 300" in sections["reader.log"]
    assert "line 299" not in sections["reader.log"]
    assert sections["errors-reader.log"].endswith("Traceback") and sections["avvio.log"] == "does not start"
    for name in ("supervisor.log", "braille.log", "assistant.log", "interface.log"):
        assert sections[name] == "(no log)"


def test_a_log_just_rotated_continues_from_the_one_before(logs):
    (logs / "reader.log").write_text("new", encoding="utf-8")
    (logs / "reader.log.1").write_text(f"{OFF}\nolder\nold", encoding="utf-8")
    assert dict(report.state_sections([], 2))["reader.log"] == "old\nnew"


def test_a_log_that_cannot_be_read_says_it(logs):
    (logs / "reader.log").mkdir()
    assert dict(report.state_sections([]))["reader.log"].startswith("(not readable: ")


def test_no_processes_is_said(logs):
    assert dict(report.state_sections([]))["Processes"] == "(the supervisor did not say)"


def test_the_keys_only_say_whether_they_are_there(logs, settings_tmp, monkeypatch):
    secret = next(k for k, s in settings.SCHEMA.items() if s.kind == "segreto")
    real = settings_tmp.value
    monkeypatch.setattr(settings_tmp, "value", lambda k: "abcdef123456" if k == secret else real(k))
    lines = dict(report.state_sections([]))["Settings"].splitlines()
    assert f"{secret} = set" in [line.split(" (")[0] for line in lines]
    for k, spec in settings.SCHEMA.items():
        line = next(line for line in lines if line.startswith(f"{k} = "))
        if spec.kind == "segreto":
            assert line.split(" (")[0].split(" = ")[1] in ("set", "-"), line
    assert "abcdef123456" not in "\n".join(lines)


# --- texts in the logs ----------------------------------------------------------------------------

def test_the_log_says_when_the_texts_are_turned_on_and_off(settings_tmp, caplog, monkeypatch):
    monkeypatch.setattr(private_log, "_told", None)
    with caplog.at_level(logging.INFO):
        private_log.tell()
        assert caplog.messages == [private_log.TEXTS_OFF]
        settings_tmp.set("security.log_texts", True)
        private_log.said("x")
        private_log.said("y")
        settings_tmp.set("security.log_texts", False)
        private_log.said("z")
    assert caplog.messages == [private_log.TEXTS_OFF, private_log.TEXTS_ON, private_log.TEXTS_OFF]


def test_texts_in_the_logs_are_found_in_the_lines_and_in_the_setting(logs, settings_tmp):
    (logs / "reader.log").write_text(f"{OFF}\na\n", encoding="utf-8")
    assert not report.texts_in_logs(report.state_sections([]))
    (logs / "reader.log").write_text(f"{ON}\nFocus: hello\n{OFF}", encoding="utf-8")
    assert report.texts_in_logs(report.state_sections([]))
    (logs / "reader.log").write_text(f"{OFF}\na", encoding="utf-8")
    assert not report.texts_in_logs(report.state_sections([]))
    settings_tmp.set("security.log_texts", True)
    assert report.texts_in_logs(report.state_sections([]))


@pytest.mark.parametrize("where", ["reader.log", "reader.log.2"])
def test_texts_turned_on_before_the_lines_included_are_found(logs, where):
    (logs / "reader.log").write_text("\n".join(f"Focus: {i}" for i in range(50)), encoding="utf-8")
    if where != "reader.log":
        (logs / "reader.log.1").write_text("Focus: a\n" * 50, encoding="utf-8")
    old = (logs / where).read_text(encoding="utf-8") if (logs / where).exists() else ""
    (logs / where).write_text(f"{ON}\n{old}", encoding="utf-8")
    sections = report.state_sections([], 10)
    assert report.texts_in_logs(sections)
    assert len(dict(sections)["reader.log"].splitlines()) == 11


# --- one file of at most 2 MB ---------------------------------------------------------------------

def test_the_file_has_the_notes_first(logs):
    text = report.compose([("Grillo", "Version: 1"), ("reader.log", "a")], ["Careful"])
    assert text.index("Careful") < text.index("=== Grillo ===") < text.index("=== reader.log ===")


def test_a_huge_log_loses_its_oldest_lines():
    huge = "\n".join(f"línea {i}" for i in range(400_000))
    text = report.compose([("Grillo", "Version: 1"), ("reader.log", huge), ("braille.log", "short")], [])
    assert len(text.encode("utf-8-sig")) <= report.MOST
    assert "Version: 1" in text and "línea 399999" in text and "short" in text
    assert "línea 5\n" not in text and "older lines left out" in text


def test_everything_huge_still_fits():
    line = "x" * 99 + "\n"
    text = report.compose([("Window", line * 30_000), ("reader.log", line * 30_000), ("One line", "y" * 3_000_000)], [])
    assert len(text.encode("utf-8-sig")) <= report.MOST


# --- where it is saved ------------------------------------------------------------------------------

@pytest.fixture
def folders(tmp_path, monkeypatch):
    out = [(tmp_path / name, name) for name in ("desktop", "documents", "grillo")]
    for folder, __ in out[:2]:
        folder.mkdir()
    monkeypatch.setattr(report, "folders", lambda: out)
    return out


def test_it_is_saved_on_the_desktop_with_a_bom(folders):
    path, where = report.save("perché", WHEN)
    assert where == "desktop" and path.parent == folders[0][0]
    assert path.name == "Segnalazione Grillo 2027-01-01 15-30.txt"
    assert path.read_bytes() == b"\xef\xbb\xbf" + "perché".encode()


def test_a_name_already_there_gets_a_number(folders):
    first, second = report.save("a", WHEN)[0], report.save("b", WHEN)[0]
    assert first != second and second.name.endswith(" (2).txt")
    assert first.read_text(encoding="utf-8-sig") == "a"


def test_the_next_folder_when_one_fails(folders):
    folders[0][0].rmdir()
    assert report.save("a", WHEN)[1] == "documents"
    folders[1] = (folders[0][0] / "missing", "documents")
    path, where = report.save("a", WHEN)
    assert where == "grillo" and path.exists()


def test_a_full_disk_leaves_no_half_file(folders, monkeypatch):
    real = os.write

    def full(fd, data):
        monkeypatch.setattr(os, "write", real)
        real(fd, data[:2])
        raise OSError(28, "No space left")

    monkeypatch.setattr(os, "write", full)
    assert report.save("abcdef", WHEN)[1] == "documents"
    assert list(folders[0][0].iterdir()) == []


def test_a_link_in_its_place_is_not_followed(folders, tmp_path):
    target = tmp_path / "target.txt"
    try:
        (folders[0][0] / "Segnalazione Grillo 2027-01-01 15-30.txt").symlink_to(target)
    except OSError:
        pytest.skip("no permission to make links")
    path, __ = report.save("a", WHEN)
    assert not target.exists() and path.name.endswith(" (2).txt")


def test_nowhere_to_save_is_an_error(folders, monkeypatch):
    monkeypatch.setattr(report, "folders", lambda: [])
    with pytest.raises(OSError):
        report.save("a", WHEN)


def test_the_report_of_the_diagnostics_is_the_same_one(logs, monkeypatch):
    from types import SimpleNamespace

    from conftest import import_or_skip

    windows = import_or_skip("grillo.ui.windows")
    (logs / "reader.log").write_text(f"{OFF}\nfor mario@example.com", encoding="utf-8")
    copied, said = [], []
    monkeypatch.setattr(windows, "QApplication",
                        SimpleNamespace(clipboard=lambda: SimpleNamespace(setText=copied.append)))
    windows.DiagnosticsWindow._copy(SimpleNamespace(_processes=[{"chi": "nucleo", "vivo": True, "pid": 7}],
                                                    ui=SimpleNamespace(say=said.append)))
    assert "=== Grillo ===" in copied[0] and "core: running, process 7" in copied[0]
    assert "for <email>" in copied[0] and len(said) == 1


@pytest.mark.parametrize("on", [False, True])
def test_the_report_of_the_diagnostics_warns_of_the_texts(logs, settings_tmp, monkeypatch, on):
    from types import SimpleNamespace

    from conftest import import_or_skip

    windows = import_or_skip("grillo.ui.windows")
    (logs / "reader.log").write_text(f"{ON if on else OFF}\na", encoding="utf-8")
    copied, said = [], []
    monkeypatch.setattr(windows, "QApplication",
                        SimpleNamespace(clipboard=lambda: SimpleNamespace(setText=copied.append)))
    windows.DiagnosticsWindow._copy(SimpleNamespace(_processes=[], ui=SimpleNamespace(say=said.append)))
    assert ("HOLD TEXTS" in copied[0]) is on and ("rileggi tutto" in said[0]) is on


def test_where_a_setting_comes_from_is_in_english(settings_tmp):
    from grillo import settings

    assert set(report._ORIGINS) == set(settings.ORIGINS)
    text = dict(report.state_sections([]))["Settings"]
    assert "(default)" in text and "(not there)" in text
    assert not [o for o in settings.ORIGINS if f"({o})" in text]
