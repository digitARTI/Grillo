# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""report_run.py: the process that prepares the report. The applications, the Desktop and the clipboard are fakes."""

import io
import json
import logging
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from grillo import diagnosis, private_log, report, report_run

OFF = f"2027-01-01 10:00:00,000 INFO grillo.private_log: {private_log.TEXTS_OFF}"
ON = OFF.replace(private_log.TEXTS_OFF, private_log.TEXTS_ON)
ROOT = Path(__file__).resolve().parent.parent
ELEMENT = {"nome": "<14 characters>", "tipo": 50004, "classe": "Edit", "pid": 70}


@pytest.fixture
def place(tmp_path, settings_tmp, monkeypatch):
    desktop, logs = tmp_path / "desktop", tmp_path / "logs"
    desktop.mkdir()
    logs.mkdir()
    monkeypatch.setattr(report, "folders", lambda: [(desktop, "desktop")])
    monkeypatch.setattr(report, "log_folders", lambda: [logs])
    monkeypatch.setattr(report_run, "to_clipboard", lambda path: True)
    monkeypatch.setattr(diagnosis, "photograph", lambda write, hwnd, texts=False: write(f"WINDOW {hwnd}"))
    (logs / "reader.log").write_text(f"{OFF}\nline of the log\n", encoding="utf-8")
    return tmp_path


class Input:
    """The stdin of the process: the lines arrive when they are sent, None closes it."""

    def __init__(self, *lines):
        import queue

        self._q = queue.Queue()
        for line in lines:
            self.send(line)

    def send(self, line):
        self._q.put(b"" if line is None else (line if isinstance(line, bytes) else json.dumps(line).encode()) + b"\n")

    def readline(self, size=-1):
        return self._q.get()


def run(*lines, source=None):
    out = io.StringIO()
    report_run.run(source or Input(*lines), out)
    assert out.getvalue().count("\n") == 1 and out.getvalue().endswith("\n")
    return json.loads(out.getvalue())


def saved(place):
    files = list((place / "desktop").iterdir())
    assert len(files) == 1
    return files[0].read_text(encoding="utf-8-sig")


PHOTO = {"mode": "photo", "hwnd": 5, "element": ELEMENT, "processes": [{"chi": "nucleo", "vivo": True, "pid": 7}]}
RECORD = {**PHOTO, "mode": "record"}


def test_a_photograph_has_everything(place):
    answer = run(PHOTO)
    assert answer == {"ok": True, "where": "desktop", "name": next((place / "desktop").iterdir()).name,
                      "clipboard": True, "texts": False}
    text = saved(place)
    for piece in ("WINDOW 5", "core: running, process 7", "line of the log", "nome: <14 characters>", "tipo: 50004",
                  "Version: "):
        assert piece in text, piece


def test_a_window_that_does_not_answer_gives_a_file_all_the_same(place, monkeypatch):
    def stuck(write, hwnd, texts=False):
        write("before it got stuck")
        time.sleep(60)

    monkeypatch.setattr(diagnosis, "photograph", stuck)
    monkeypatch.setattr(report_run, "PHOTO_TIME", 0.5)
    begin = time.monotonic()
    assert run(PHOTO)["ok"]
    assert time.monotonic() - begin < 5
    text = saved(place)
    assert "The window did not answer" in text and "before it got stuck" in text and "line of the log" in text


def test_the_photograph_has_twenty_seconds():
    assert report_run.PHOTO_TIME == 20 and report_run.RECORD_TIME >= 300


def test_a_photograph_that_fails_gives_a_file_all_the_same(place, monkeypatch):
    def broken(write, hwnd, texts=False):
        raise ValueError("testo segreto")

    monkeypatch.setattr(diagnosis, "photograph", broken)
    assert run(PHOTO)["ok"]
    assert "ValueError" in saved(place) and "segreto" not in saved(place)


def test_closing_grillo_during_a_photograph_saves_what_there_is(place, monkeypatch):
    monkeypatch.setattr(diagnosis, "photograph", lambda write, hwnd, texts=False: time.sleep(60))
    begin = time.monotonic()
    assert run(PHOTO, None)["ok"]
    assert time.monotonic() - begin < 3


def test_a_text_of_the_element_that_is_not_masked_is_masked_here(place):
    run({**PHOTO, "element": {"nome": "Lettera a Luisa", "valore": ["segreto"], "boh": "segreto", "tipo": "segreto"}})
    assert "Luisa" not in saved(place) and "segreto" not in saved(place)
    assert "nome: <15 characters>" in saved(place)


@pytest.mark.parametrize("line", [b"", b"not json", b"[]", b"{}", b'{"mode": "format c:", "hwnd": 1}',
                                  b'{"mode": "photo", "hwnd": "5"}', b'{"mode": "photo", "hwnd": true}',
                                  b'{"mode": "photo", "hwnd": 5, "element": [], "processes": []}', b"\xff\xfe"])
def test_malformed_data_is_refused(place, line):
    assert run(line)["ok"] is False
    assert list((place / "desktop").iterdir()) == []


def test_the_process_refuses_malformed_data_too():
    done = subprocess.run([sys.executable, "-m", "grillo.report_run"], input=b"nonsense\n", cwd=ROOT, capture_output=True,
                          timeout=60)
    assert json.loads(done.stdout)["ok"] is False and done.stdout.count(b"\n") == 1


def test_no_place_to_save_is_an_answer(place, monkeypatch):
    monkeypatch.setattr(report, "folders", lambda: [])
    assert run(PHOTO)["ok"] is False


def test_the_clipboard_that_does_not_work_is_said(place, monkeypatch):
    monkeypatch.setattr(report_run, "to_clipboard", lambda path: False)
    answer = run(PHOTO)
    assert answer["ok"] and answer["clipboard"] is False


def test_the_texts_in_the_logs_are_said_at_the_top(place, settings_tmp):
    (place / "logs" / "reader.log").write_text(f"{ON}\nFocus: hello\n", encoding="utf-8")
    assert run(PHOTO)["texts"] is True
    assert saved(place).index("HOLD TEXTS FROM THE SCREEN") < saved(place).index("===")


# --- recording --------------------------------------------------------------------------------------

class FakeRecorder:
    def __init__(self, write, texts=False, first=0, **k):
        self.write, self.first = write, first

    def run(self, stop, seconds):
        self.write(f"recording of {self.first}")
        stop.wait(10)
        self.write("end of the recording")


@pytest.fixture
def recording(place, monkeypatch):
    """Starts a recording on a thread and gives its stdin and a function that waits for the answer."""
    monkeypatch.setattr(diagnosis, "Recorder", FakeRecorder)
    source, answers = Input(RECORD), []
    work = threading.Thread(target=lambda: answers.append(run(source=source)), daemon=True)
    work.start()
    time.sleep(0.3)

    def end():
        work.join(5)
        return answers[0]
    return source, end


@pytest.mark.parametrize("how", [b"stop", None])
def test_stop_or_a_closed_stdin_saves_the_recording(place, recording, how):
    source, end = recording
    source.send(how)
    assert end()["ok"]
    text = saved(place)
    assert "recording of 5" in text and "end of the recording" in text and "Version: " in text


def test_the_recording_has_what_the_reader_wrote_meanwhile(place, recording):
    source, end = recording
    with open(place / "logs" / "reader.log", "a", encoding="utf-8") as f:
        f.write("".join(f"Command: read_title {i}\n" for i in range(300)))
    source.send(b"stop")
    end()
    meanwhile = saved(place).split("=== During the recording: reader.log ===\n")[1].split("\n===")[0]
    assert "Command: read_title 0\n" in meanwhile and "read_title 299" in meanwhile
    assert "line of the log" not in meanwhile


def test_a_recorder_that_cannot_start_gives_a_file_all_the_same(place, monkeypatch):
    def broken(*a, **k):
        raise OSError("segreto")

    monkeypatch.setattr(diagnosis, "Recorder", broken)
    assert run(RECORD, b"stop")["ok"]
    assert "OSError" in saved(place) and "segreto" not in saved(place)


def _logger(path, rotated=3):
    handler = private_log.LogFile(path, maxBytes=2000, backupCount=rotated, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    handler.format = lambda record: OFF if record.name == "grillo.private_log" else record.getMessage()
    logger = logging.Logger("test")
    logger.addHandler(handler)
    return logger, handler


def test_the_log_is_followed_through_its_rotation(tmp_path, monkeypatch):
    monkeypatch.setattr(private_log, "_told", False)
    logger, handler = _logger(tmp_path / "reader.log")
    logger.info(OFF)
    mark = report.log_mark(tmp_path / "reader.log")
    for i in range(50):
        logger.info("line %03d %s", i, "x" * 60)
    handler.close()
    assert (tmp_path / "reader.log.1").exists()
    out = report.log_since(tmp_path / "reader.log", mark)
    assert [line[:8] for line in out.splitlines() if line != OFF] == [f"line {i:03d}" for i in range(50)]


def test_a_log_rotated_away_gives_what_is_left(tmp_path, monkeypatch):
    monkeypatch.setattr(private_log, "_told", False)
    logger, handler = _logger(tmp_path / "reader.log", rotated=1)
    logger.info(OFF)
    mark = report.log_mark(tmp_path / "reader.log")
    for i in range(200):
        logger.info("line %03d %s", i, "x" * 60)
    handler.close()
    out = report.log_since(tmp_path / "reader.log", mark)
    assert "line 199" in out and "line 000" not in out


def test_a_log_born_during_the_recording(tmp_path):
    mark = report.log_mark(tmp_path / "reader.log")
    assert report.log_since(tmp_path / "reader.log", mark) == "(no log)"
    (tmp_path / "reader.log").write_text(f"{OFF}\na\n", encoding="utf-8")
    assert report.log_since(tmp_path / "reader.log", mark) == f"{OFF}\na"


def test_texts_already_on_when_the_recording_starts_are_found(tmp_path):
    f = tmp_path / "reader.log"
    f.write_text(f"{ON}\n", encoding="utf-8")
    mark = report.log_mark(f)
    with open(f, "a", encoding="utf-8") as more:
        more.write(f"Focus: hello\n{OFF}\n")
    assert private_log.TEXTS_ON in report.log_since(f, mark)


def test_comtypes_is_prepared_before_any_question(monkeypatch):
    done = []
    monkeypatch.setattr(report_run.elevation, "prepare_comtypes", lambda: done.append(("comtypes", sys.coinit_flags)))
    monkeypatch.setattr(sys, "coinit_flags", 2, raising=False)
    monkeypatch.setattr(report_run, "Pipe", lambda fd: None)
    monkeypatch.setattr(report_run, "run", lambda *a: done.append("run"))
    monkeypatch.setattr(report_run.os, "_exit", lambda code: None)
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    report_run.main()
    assert done == [("comtypes", 0), "run"]  # multithreaded, as in the core
