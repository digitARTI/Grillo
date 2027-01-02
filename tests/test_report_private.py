# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The file of «Report a problem» holds only what is known to be harmless: the rest is a length or a label.
Hostile data: every word of BAD stands for something of the person."""

import logging
import sys

import pytest

from grillo import diagnosis, labels, private_log, report, reporting, settings

BAD = ("luisa", "rossi", "segret", "clinica", "mario")
T = "2026-12-31 10:00:00,000 "
ON = f"{T}INFO grillo.private_log: {private_log.TEXTS_ON}"
OFF = f"{T}INFO grillo.private_log: {private_log.TEXTS_OFF}"
BEGIN = T + r"INFO grillo.settings: Settings: C:\x\settings.json"


def clean(text):
    return report.redact(text, "", "", [])


def harmless(text):
    assert [w for w in BAD if w in text.lower()] == [], text


# --- 1. the logs of before ----------------------------------------------------------------------------

@pytest.fixture
def logs(tmp_path, settings_tmp, monkeypatch):
    folder = tmp_path / "logs"
    folder.mkdir()
    monkeypatch.setattr(report, "log_folders", lambda: [folder])
    return folder


def write(path, *lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


OLD = [BEGIN, f"{T}INFO grillo.i18n: Language: it", f"{T}INFO grillo.reader: Focus: Lettera a Luisa"]


def test_a_log_of_0_2_21_stays_out(logs):
    for name in ("reader.log", "braille.log", "errors-reader.log", "supervisor.log"):
        write(logs / name, *OLD)
    sections = dict(report.state_sections([]))
    for name in ("reader.log", "braille.log", "errors-reader.log", "supervisor.log"):
        harmless(sections[name])
        assert "3 older lines left out" in sections[name], sections[name]
    assert not report.texts_in_logs(list(sections.items()))


def test_only_the_lines_of_the_new_version_are_kept(logs):
    write(logs / "reader.log", *OLD, BEGIN, f"{T}WARNING grillo.settings: Setting x (from utente): y", OFF, f"{T}INFO grillo: new")
    text = dict(report.state_sections([]))["reader.log"]
    harmless(text)
    assert "grillo: new" in text and "Settings: " in text and "3 older lines left out" in text


def test_going_back_to_0_2_21_and_forward_again(logs):
    write(logs / "reader.log", BEGIN, OFF, f"{T}INFO grillo: first", *OLD, BEGIN, OFF, f"{T}INFO grillo: second")
    text = dict(report.state_sections([]))["reader.log"]
    harmless(text)
    assert "first" in text and "second" in text


def test_the_words_of_the_state_read_on_the_screen_do_not_count(logs):
    write(logs / "reader.log", *OLD, f"{T}INFO grillo.reader: Focus: {private_log.TEXTS_OFF}", f"{T}INFO grillo.reader: Luisa")
    harmless(dict(report.state_sections([]))["reader.log"])


def at(hour, text, name="grillo.private_log"):
    return f"2026-12-31 {hour}:00:00,000 INFO {name}: {text}"


def test_the_errors_of_an_earlier_start_of_this_version_stay(logs):
    """The reader that fell is why the person reports: the new one has written its line after that error."""
    off = private_log.TEXTS_OFF
    write(logs / "reader.log", *OLD, at(11, "Settings: no user file", "grillo.settings"), at(11, off),
          at(12, "Settings: no user file", "grillo.settings"), at(12, off))
    write(logs / "errors-reader.log", "Luisa", at(11, off), "Traceback of 11", at(12, off), "Traceback of 12")
    text = dict(report.state_sections([]))["errors-reader.log"]
    harmless(text)
    assert "Traceback of 11" in text and "Traceback of 12" in text


def test_the_errors_of_0_2_21_between_two_starts_of_this_version_stay_out(logs):
    off = private_log.TEXTS_OFF
    write(logs / "reader.log", at("08", "Settings: no user file", "grillo.settings"), at("08", off), *OLD,
          at(12, "Settings: no user file", "grillo.settings"), at(12, off))
    write(logs / "errors-reader.log", at("08", off), "Arguments: ('Luisa',)", at(12, off), "Traceback of 12")
    text = dict(report.state_sections([]))["errors-reader.log"]
    harmless(text)
    assert "Traceback of 12" in text
    write(logs / "reader.log", at("08", "Settings: no user file", "grillo.settings"), at("08", off), *OLD)
    harmless(dict(report.state_sections([]))["errors-reader.log"])


def test_cleaning_a_whole_report_is_quick():
    import time

    lines = ["x" * 2000, "a-" * 1000, "'" * 2000, "\\" * 2000, "a.b" * 600, "(" * 2000, "token" * 400, "/" * 2000,
             "C:\\a b\\" * 300, "é" * 2000, "1.2" * 600] * 45
    begin = time.perf_counter()
    clean("\n".join(lines))
    assert time.perf_counter() - begin < 10


def test_a_log_that_starts_again_says_the_state_first(tmp_path, settings_tmp, monkeypatch):
    monkeypatch.setattr(private_log, "_told", None)
    f = tmp_path / "reader.log"
    handler = private_log.LogFile(f, maxBytes=600, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.setLevel(logging.INFO)
    logger = logging.getLogger("grillo")
    monkeypatch.setattr(logger, "level", logging.INFO)
    logger.addHandler(handler)
    try:
        private_log.tell()
        for i in range(30):
            logging.getLogger("grillo.x").info("line %02d", i)
    finally:
        logger.removeHandler(handler)
        handler.close()
    assert (tmp_path / "reader.log.1").exists()
    for file in tmp_path.glob("reader.log*"):
        assert file.read_text(encoding="utf-8").splitlines()[0].endswith("private_log: " + private_log.TEXTS_OFF)
    assert "left out" not in report.log_tail(f, 20)


@pytest.fixture
def process(logs, settings_tmp, monkeypatch):
    """The logs of a reader, as __main__.py makes them: process() starts it, and returns what stops it."""
    format_ = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    main, braille = logging.getLogger("grillo"), logging.getLogger("grillo.barra")
    monkeypatch.setattr(main, "level", logging.INFO)
    running = []

    def stop():
        while running:
            logger, handler = running.pop()
            logger.removeHandler(handler) if logger else None
            handler.close()

    def start(size=100_000):
        monkeypatch.setattr(private_log, "_told", None)
        for logger, name, kept in ((main, "reader.log", 3), (braille, "braille.log", 1)):
            handler = private_log.LogFile(logs / name, maxBytes=size, backupCount=kept, encoding="utf-8")
            handler.main = logger is main
            handler.setFormatter(format_)
            logger.addHandler(handler)
            running.append((logger, handler))
        errors = open(logs / "errors-reader.log", "a", encoding="utf-8")
        running.append((None, errors))
        monkeypatch.setattr(private_log, "errors", errors)
        logging.getLogger("grillo.settings").info("Settings: no user file")
        private_log.tell()
        return errors
    yield start, stop
    stop()


def test_the_other_logs_of_the_process_have_the_state_too(logs, process):
    start, stop = process
    for name in ("braille.log", "errors-reader.log"):
        write(logs / name, "ValueError: Luisa")
    start().write("Traceback\n")
    logging.getLogger("grillo.barra").info("found")
    stop()
    sections = dict(report.state_sections([]))
    for name, word in (("braille.log", "found"), ("errors-reader.log", "Traceback")):
        harmless(sections[name])
        assert word in sections[name]


def test_after_a_long_session_the_last_error_is_still_there(logs, process):
    """The log of the reader starts again more times than the files kept: its first line of state is gone."""
    start, stop = process
    write(logs / "errors-reader.log", "ValueError: Luisa")
    errors = start(size=3000)
    first = (logs / "reader.log").read_text(encoding="utf-8").splitlines()[0]
    for i in range(250):
        logging.getLogger("grillo.x").info("line %03d %s", i, "x" * 20)
    logging.getLogger("grillo.barra").info("display unplugged")
    errors.write("Traceback of the end\n")
    stop()
    assert first not in "".join(f.read_text(encoding="utf-8") for f in logs.glob("reader.log*"))
    sections = dict(report.state_sections([]))
    harmless(sections["errors-reader.log"])
    assert "Traceback of the end" in sections["errors-reader.log"]
    assert "display unplugged" in sections["braille.log"]


def test_a_braille_log_that_started_again_more_often_than_the_reader_s_stays(logs, process):
    start, stop = process
    start(size=3000)
    main = next(h for h in logging.getLogger("grillo").handlers if getattr(h, "main", False))
    main.maxBytes = 10_000_000
    for i in range(250):
        logging.getLogger("grillo.barra").info("key %03d %s", i, "x" * 20)
    stop()
    assert "key 249" in dict(report.state_sections([]))["braille.log"]


def test_a_whole_line_of_log_inside_a_text_is_not_believed(logs):
    """A text on many lines, read by 0.2.21: one of its lines is that of the state, as in a report shown on the screen."""
    write(logs / "reader.log", *OLD, OFF, f"{T}INFO grillo.reader: Focus: Luisa")
    harmless(dict(report.state_sections([]))["reader.log"])
    write(logs / "reader.log", BEGIN, OFF, f"{T}INFO grillo: new")
    write(logs / "braille.log", f"{T}INFO grillo.barra: a", OFF.replace("10:00:00,000", "10:00:07,123"), f"{T}INFO grillo.barra: Luisa")
    harmless(dict(report.state_sections([]))["braille.log"])
    f = logs / "reader.log"
    write(f, *OLD)
    mark = report.log_mark(f)
    with open(f, "a", encoding="utf-8") as more:
        more.write(f"{OFF}\n{T}INFO grillo.reader: Focus: Luisa\n")
    harmless(report.log_since(f, mark))


def test_the_texts_known_to_be_there_are_still_said(logs):
    write(logs / "reader.log", BEGIN, ON, *[f"{T}INFO grillo.reader: Focus: {i}" for i in range(50)])
    sections = report.state_sections([], 10)
    assert report.texts_in_logs(sections) and "Focus: 49" in dict(sections)["reader.log"]


def test_a_recording_over_a_log_that_does_not_say(logs):
    f = logs / "reader.log"
    write(f, *OLD)
    mark = report.log_mark(f)
    with open(f, "a", encoding="utf-8") as more:
        more.write(f"{T}INFO grillo.reader: Focus: Luisa\n")
    harmless(report.log_since(f, mark))


def test_the_notes_say_that_an_error_may_quote_a_text():
    notes = " ".join(report.warnings([("a", "b")]))
    assert "only their length" in notes and "error message" in notes
    assert "HOLD TEXTS" in report.warnings([("reader.log", ON)])[0]


# --- 2. the settings --------------------------------------------------------------------------------------

def test_no_free_text_of_the_settings_goes_in(logs, settings_tmp, monkeypatch):
    real = settings_tmp.value
    free = {k for k, s in settings.SCHEMA.items() if s.kind == "testo"}
    monkeypatch.setattr(settings_tmp, "value", lambda k: "Cuffie di Luisa" if k in free else real(k))
    sections = dict(report.state_sections([]))
    harmless(sections["Settings"] + sections["Grillo"])
    assert "audio.speech_output = chosen (" in sections["Settings"]


def test_what_is_known_is_written(logs, settings_tmp, monkeypatch):
    known = {"reader.voice_piper": "it_IT-paola-medium", "assistant.voice_kokoro": "if_sara", "listening.whisper": "small",
             "reader.voice_onecore": "Microsoft Cosimo - Italian (Italy)", "braille.port": "COM3", "board.port": "off",
             "engines.brain.model": "gpt-5.2-mini", "services.openrouter.model": "anthropic/claude-sonnet-4.5",
             "reader.engine": "onecore", "services.ollama.model": "qwen3:8b"}
    real = settings_tmp.value
    monkeypatch.setattr(settings_tmp, "value", lambda k: known.get(k, real(k)))
    lines = dict(report.state_sections([]))["Settings"]
    for key, value in known.items():
        assert f"{key} = {value} (" in lines
    assert "audio.speech_output = default (" in lines


@pytest.mark.parametrize("address, expected", [
    ("https://mario:segreto@api.example.com:8443/v1/clinica?key=1", "https://api.example.com"),
    ("http://192.168.2.10:11434/v1", "local address"), ("http://localhost:1234", "local address"),
    ("http://pc-di-luisa:1234/v1", "local address"), ("http://nas-rossi.local/v1", "local address"),
    ("http://[fe80::1]/v1", "local address"), ("http://93.184.216.34/v1", "address in numbers"),
    ("segreto", "local address"), ("http://[segreto", "address not valid")])
def test_of_an_address_only_the_host(address, expected):
    assert report.address(address) == expected


def test_a_value_left_out_of_the_settings_goes_from_the_logs_too(settings_tmp, monkeypatch):
    real = settings_tmp.value
    monkeypatch.setattr(settings_tmp, "value", lambda k: "Cuffie di Luisa" if k == "audio.speech_output" else real(k))
    harmless(report.clean("Audio device 'Cuffie di Luisa' not found"))


@pytest.mark.parametrize("address", ["http://mario:segreto@pcluisa:1234/v1", "pcluisa:1234/v1", "pcluisa"])
@pytest.mark.parametrize("written", ["http://mario:segreto@pcluisa:1234/v1/clinica?a=rossi", "pcluisa:1234/v1/clinica",
                                     "host='pcluisa', port=1234"])
def test_an_address_of_the_settings_goes_with_what_follows_it(settings_tmp, monkeypatch, address, written):
    real = settings_tmp.value
    monkeypatch.setattr(settings_tmp, "value", lambda k: address if k == "services.compatible.url" else real(k))
    harmless(report.clean(f"Connection to {written} failed"))
    assert report.clean(f"Connection to {written} failed").endswith("failed")


@pytest.mark.parametrize("value", ["ollama", "Grillo", "reader", "openai", "speech", "lm-studio"])
def test_a_common_value_does_not_spoil_the_report(settings_tmp, monkeypatch, value):
    real, secret = settings_tmp.value, next(k for k, s in settings.SCHEMA.items() if s.kind == "segreto")
    monkeypatch.setattr(settings_tmp, "value",
                        lambda k: value if k in (secret, "engines.brain.model", "services.compatible.url") else real(k))
    text = "INFO grillo.reader: services.ollama.url, openai, grillo.speech, lm-studio"
    assert report.clean(text) == text


def test_a_hidden_value_goes_only_as_a_whole_word_and_a_key_everywhere(settings_tmp, monkeypatch):
    real, secret = settings_tmp.value, next(k for k, s in settings.SCHEMA.items() if s.kind == "segreto")
    values = {"audio.speech_output": "casa", secret: "chiavesegreta9"}
    monkeypatch.setattr(settings_tmp, "value", lambda k: values.get(k, real(k)))
    assert report.clean("casa, casale; Xchiavesegreta9X") == "<setting>, casale; X<key>X"


def test_the_problems_of_the_settings_are_not_quoted(logs, settings_tmp, monkeypatch):
    monkeypatch.setitem(settings_tmp.problems, "reader.rate", "«Luisa» is not a number")
    harmless(dict(report.state_sections([]))["Settings"])
    assert "Problem: reader.rate" in dict(report.state_sections([]))["Settings"]
    write(logs / "reader.log", BEGIN, f"{T}WARNING grillo.settings: Setting reader.rate (from utente): «Luisa» is not a number", OFF)
    text = dict(report.state_sections([]))["reader.log"]
    harmless(text)
    assert "Setting reader.rate (from utente)" in text


def test_the_name_of_an_audio_device_is_not_in_the_log(settings_tmp, caplog):
    from grillo import audio_devices

    audio_devices.resolve(audio_devices.OUTPUT, "Cuffie di Luisa", "auto", query=lambda: ([], []))
    harmless(caplog.text)


# --- 3. paths, addresses, keys -----------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    (r"cannot open D:\Clinica Rossi\Lettera a Luisa.docx: in use", "cannot open <path>.docx: in use"),
    (r"cannot open \\nas-rossi\mario\esame.pdf now", "cannot open <path>.pdf now"),
    (r"'\\\\nas-rossi\\mario\\esame.pdf'", "'<path>.pdf'"),
    (r"folder C:\Users\Mario Rossi", "folder <path>"),
    (r"C:\Documents and Settings\Mario\x.log", "<path>.log"),
    (r"%USERPROFILE%\Clinica\Luisa.txt", "<path>.txt"),
    (r"[Errno 2] No such file or directory: 'C:\\Clinica\\Luisa.txt'", "[Errno 2] No such file or directory: '<path>.txt'"),
    ("[Errno 2] No such file or directory: 'Lettera a Luisa.txt'", "[Errno 2] No such file or directory: '<file>.txt'"),
    ("[WinError 32] in use: 'Luisa.txt' -> 'Mario.txt'", "[WinError 32] in use: '<file>.txt' -> '<file>.txt'"),
    (r'File "D:\L\'amico Mario\x.py", line 3', 'File "<path>.py", line 3'),
    (r"from D:\Luisa\a to E:\Mario\b", "from <path><path>"),
    ("file:///C:/Users/Mario%20Rossi/a.html", "<path>.html"),
    ("C%3A%5CUsers%5CMario%5Ca.txt", "<path>"),
    ("/Users/mario/Clinica Rossi/a.txt", "<path>.txt"),
    ("open luisa.docx", "open <file>.docx"),
    (r"open D:\Progetti v1.2 di Luisa\piano.v2 Rossi.txt now", "open <path>.txt now"),
    (r"cannot open \\?\UNC\nas-rossi\mario\esame.pdf now", "cannot open <path>.pdf now"),
    (r"cannot open \\?\D:\Luisa\esame.pdf now", "cannot open <path>.pdf now"),
    (r"'\\\\?\\UNC\\nas-rossi\\mario\\esame.pdf'", "'<path>.pdf'"),
    ("file://nas-rossi/mario/Clinica%20Rossi/a.pdf", "<path>.pdf"),
    (r"open Clinica\Luisa\esame.pdf now", "open <path>.pdf now"),
    ("open clinica/rossi/luisa now", "open <path> now"),
    (r"open 'Clinica Rossi\Lettere di Luisa\a.pages' now", "open '<path>' now"),
    ("open 'Lettera a Luisa.pages' and \"Mario.gdoc\"", "open '<file>' and \"<file>\""),
    (r"open D:\Luisa.txt.bak\segreto", "open <path>"),
    # In quotes the end of the name is known: an extension in the middle does not end it.
    (r"'C:\\Clinica\\Referto v2.pdf di Luisa Rossi.pages' is not there", "'<path>' is not there"),
    (r'open "C:\Clinica\Referto v2.pdf di Luisa Rossi.pages" now', 'open "<path>" now'),
    (r"'C:\\Clinica\\Referto v2.pdf di Luisa.docx'", "'<path>.docx'"),
    (r'"C:\Clinica\Luisa.exe" --run', '"<path>.exe" --run'),
    ("cwd=%2FUsers%2Fmario%2FClinica%20Rossi%2Fa.txt now", "cwd=<path> now"),
    ("%2fhome%2fmario%2fsegreto", "<path>"),
    ("to mario%40clinica.it and mario@clinica.it", "to <email> and <email>"),
    ("Authorization: Bearer segreto.segreto", "Authorization: <key>"),
    ("Bearer segreto.segreto", "Bearer <key>"),
    ("x?access_token=segreto&b=1", "x?access_token=<key>&b=1"),
    ("password=segreto, next", "password=<key>, next"),
    ('{"api_key": "segreto"}', '{"api_key": "<key>"}'),
    ("xai-segreto0123456789abcdef", "<key>"),
    ("POST https://mario:segreto@api.example.com/clinica failed", "POST https://api.example.com failed")])
def test_what_is_taken_out(text, expected):
    assert clean(text) == expected
    harmless(clean(text))


@pytest.mark.parametrize("text", [
    "password: False", "Tree: 26 elements; by type {50030: 1}", "Version: 0.2.21, base 4", "a/b and 01/02 at 10:20:30",
    "21:38:02,182  class Chrome_WidgetWin_1, type 50030", "Token: limited (elevated: Grillo runs as administrator)",
    "grillo.reader: Command: read_title", "Grillo key: Ins o Bloc Maiusc", "engines.brain.key = set (stored key)",
    "on 31/12/2026 at 10", "No module named 'grillo.boh'", "has no attribute 'comtypes.gen'", "'reader.rate' and '0.2.21'",
    "Tree: {'msedge.exe (6992)': 1, 'msedge.exe (10888)': 27}", "volume and/or rate"])
def test_what_says_nothing_of_anyone_stays(text):
    assert clean(text) == text


def test_the_paths_of_grillo_and_of_python_stay_readable():
    sep = "\\" if sys.platform == "win32" else "/"
    assert clean(f'File "{settings.ROOT}{sep}grillo{sep}reader.py", line 5') == f'File "<Grillo>{sep}grillo{sep}reader.py", line 5'
    assert clean(f'File "{sys.base_prefix}{sep}Lib{sep}os.py", line 5') == f'File "<Python>{sep}Lib{sep}os.py", line 5'


def test_a_file_of_the_person_inside_grillo_s_folder_is_not_grillo_s():
    sep = "\\" if sys.platform == "win32" else "/"
    harmless(clean(f"open '{settings.ROOT}{sep}Lettera a Luisa.docx'"))


# --- 4. names that come from a page -----------------------------------------------------------------------

@pytest.mark.parametrize("value, native, expected", [
    ("Edit", True, "Edit"), ("#32770", True, "#32770"), ("15", True, "15"), ("Chrome_WidgetWin_1", True, "Chrome_WidgetWin_1"),
    ("HwndWrapper[Clinica.exe;;0f0f]", True, "HwndWrapper[...]"), ("Lettera a Luisa", True, "<15 characters>"),
    ("x" * 61, True, "<61 characters>"), ("luisa", False, "<5 characters>"), ("", True, ""), (None, True, "")])
def test_a_class_or_an_identifier(value, native, expected):
    assert diagnosis.name_of(value, native) == expected


def test_the_card_has_no_names_of_a_page():
    page = {"tipo": 50004, "classe": "campo-luisa", "id_auto": "rossi", "tipo_locale": "Segreteria", "hwnd": 0}
    card = diagnosis.element_card(page)
    assert card["classe"] == "<11 characters>" and card["id_auto"] == "<5 characters>" and "tipo_locale" not in card
    assert diagnosis.element_card({"tipo": 50004, "classe": "Edit", "id_auto": "15", "hwnd": 7})["classe"] == "Edit"


@pytest.mark.parametrize("d, web, expected", [
    ({"tipo": 50025, "tipo_locale": "grafico"}, False, "grafico"),
    ({"tipo": 50025, "tipo_locale": "Segreteria di Luisa"}, False, "<19 characters>"),
    ({"tipo": 50025, "tipo_locale": "luisa"}, True, "<5 characters>"),
    ({"tipo": 50004, "tipo_locale": "luisa"}, False, None)])
def test_the_localized_type_only_when_the_type_says_nothing(d, web, expected):
    from types import SimpleNamespace

    from grillo import reader_text

    reader = SimpleNamespace(phrase=reader_text.phrase, ROLES=reader_text.ROLES)
    line = diagnosis.element_line({**d, "nome": "a", "classe": "luisa" if web else "Edit", "hwnd": 0}, reader, False, web)
    harmless(line)
    assert expected is None or f"[type {d['tipo']} {expected}," in line


@pytest.mark.parametrize("framework", ["Chrome", "Gecko"])
def test_an_element_of_a_page_is_known_by_its_framework(framework):
    """Qt WebEngine and the like: the page is in a window whose class says nothing."""
    from types import SimpleNamespace

    from grillo import reader_text

    reader = SimpleNamespace(phrase=reader_text.phrase, ROLES=reader_text.ROLES)
    d = {"tipo": 50025, "nome": "a", "tipo_locale": "rossi", "classe": "luisa", "hwnd": 0, "framework": framework}
    harmless(diagnosis.element_line(d, reader, False, False))


def test_the_framework_is_asked_with_the_rest_only_in_the_process_of_the_report(monkeypatch):
    from types import SimpleNamespace

    import grillo
    from grillo import events

    assert diagnosis.FRAMEWORK not in events.PROPERTIES.values()  # the reader would pay for it at every key
    fake = SimpleNamespace(PROPERTIES={"nome": 30005})
    for name, module in (("events", fake), ("reader", SimpleNamespace()), ("understand", SimpleNamespace(TOO_FEW=3))):
        monkeypatch.setitem(sys.modules, f"grillo.{name}", module)
        monkeypatch.setattr(grillo, name, module, raising=False)
    monkeypatch.setattr(diagnosis, "Windows", lambda: None)
    monkeypatch.setattr(diagnosis.platform, "MAC", False)
    diagnosis.load()
    assert fake.PROPERTIES["framework"] == diagnosis.FRAMEWORK


def test_an_error_of_time_says_it():
    e = OSError()
    e.hresult = -2146233083
    assert "0x80131505 timeout" in diagnosis.error_text(e, False)


def test_the_numbers_of_a_slider_are_not_written():
    from types import SimpleNamespace

    from grillo import reader_text

    reader = SimpleNamespace(phrase=reader_text.phrase, ROLES=reader_text.ROLES)
    d = {"tipo": 50015, "nome": "Peso", "ha_intervallo": True, "intervallo": 87.5, "di_menu": ["Luisa"]}
    line = diagnosis.element_line(d, reader, False, False)
    harmless(line)
    assert "87" not in line


def test_a_label_saved_does_not_bring_the_identifier_to_the_log(tmp_path, caplog, monkeypatch):
    monkeypatch.setattr(labels, "signature", lambda d, *a: "msedge.exe|50000|id=luisa")
    with caplog.at_level(logging.INFO):
        labels.Labels(tmp_path / "labels.json").set({}, "Rossi")
    harmless(caplog.text)
    assert "msedge.exe|50000" in caplog.text


def test_the_length_of_a_huge_text_is_quick():
    import time

    huge = "parola " * 1_500_000
    begin = time.perf_counter()
    assert diagnosis.mask(huge, False) == f"<{len(huge)} characters>"
    assert time.perf_counter() - begin < 0.02
    assert diagnosis.mask("  \n ", False) == ""


# --- 5. the late answer of the reader ---------------------------------------------------------------------

def test_an_answer_counts_only_for_its_own_question():
    now = [100.0]
    started = []
    r = reporting.Reporter(lambda t: None, lambda request: started.append(request) or (_ for _ in ()).throw(OSError()),
                           lambda: now[0])
    first = r.asked("record")
    now[0] += 3
    r.look()  # it went on without the reader
    assert len(started) == 1 and not r.answered(first)
    second = r.asked("record")
    assert second != first and not r.answered(first) and r.answered(second) and not r.answered(second)


# --- 12. the Desktop is a link --------------------------------------------------------------------------------

def test_as_administrator_a_folder_that_is_a_link_is_refused(tmp_path, monkeypatch):
    from datetime import datetime

    real, link, other = tmp_path / "real", tmp_path / "link", tmp_path / "other"
    real.mkdir()
    other.mkdir()
    try:
        link.symlink_to(real, target_is_directory=True)
    except OSError:
        pytest.skip("no permission to make links")
    monkeypatch.setattr(report, "folders", lambda: [(link, "desktop"), (other, "documents")])
    monkeypatch.setattr(report, "_administrator", lambda: True)
    assert report.save("a", datetime(2027, 1, 1))[1] == "documents" and not list(real.iterdir())
    monkeypatch.setattr(report, "_administrator", lambda: False)
    assert report.save("a", datetime(2027, 1, 1))[1] == "desktop"
