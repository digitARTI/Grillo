# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Shared helpers for the reader tests: settings on temporary files and a fake Reader.

The fixtures that touch reader.py need Windows: elsewhere, whoever uses them is skipped along with its file.
"""

import importlib
import json
import os
import sys
from types import SimpleNamespace

import pytest

# The tests speak Italian, before any grillo import: the assertions on the Italian messages
# stay a guard for the translation (grillo/i18n.py).
os.environ["GRILLO_LANGUAGE"] = "it"


@pytest.fixture(autouse=True)
def _system_language_is_windows_s(monkeypatch):
    """The tests choose the system language by faking the Windows one (i18n._ui_language): on a Mac the system
    language would be the Mac's own instead. test_i18n.py tests the Mac's reading by itself."""
    from grillo import i18n

    monkeypatch.setattr(i18n, "system_language", lambda: i18n.windows_language())


@pytest.fixture(params=("it", "en"))
def language(request, monkeypatch):
    """Runs the test once in Italian and once in English ("it", "en"): the language applies to all of Grillo
    (environment variable and i18n.set_language) and at the end goes back to Italian, as for the other tests.
    The assertions on spoken texts compare with `_("English msgid")`, which gives the right text in both;
    a few assertions with the Italian written out in full, only under `language == "it"`, are anchors: a
    broken catalog does not pass silently."""
    from grillo import i18n

    monkeypatch.setenv("GRILLO_LANGUAGE", request.param)
    i18n.set_language(request.param)
    try:
        yield request.param
    finally:
        i18n.set_language("it")


def import_or_skip(name: str, minversion: str | None = None, reason: str | None = None):
    """Like pytest.importorskip, but only for external libraries: if a Grillo module fails to load
    (a wrong name, a broken import) the test fails instead of skipping. On GitHub the tests run
    without PySide6 and the NVDA program, and those must skip; an error inside Grillo must not."""
    try:
        return importlib.import_module(name)
    except ImportError as e:
        if (e.name or "").split(".")[0] == "grillo":
            raise
        pytest.skip(reason or f"non si carica {name!r}: {e}", allow_module_level=True)


if sys.platform == "win32":
    # The tests use pytest.importorskip in many places: on Windows the rule above applies. Elsewhere the
    # Windows modules do not load at all, and the Windows tests already skip by themselves.
    pytest.importorskip = import_or_skip


@pytest.fixture
def settings_tmp(tmp_path, monkeypatch):
    """Real settings, but on files in tmp_path (GRILLO_SETTINGS and GRILLO_POLICIES): no
    policies and no user files, and no environment variables that shift the values."""
    from grillo import settings

    monkeypatch.setenv("GRILLO_SETTINGS", str(tmp_path / "settings.json"))
    monkeypatch.setenv("GRILLO_POLICIES", str(tmp_path / "policies.json"))
    for spec in settings.SCHEMA.values():
        for name in spec.env:
            monkeypatch.delenv(name, raising=False)
    new = settings._open()
    monkeypatch.setattr(settings, "SETTINGS", new)
    return new


@pytest.fixture
def policies_lock_speed(tmp_path, settings_tmp):
    """IT policies pin the speed to 3."""
    (tmp_path / "policies.json").write_text(json.dumps({"locked": {"reader.rate": 3}}), encoding="utf-8")
    settings_tmp.reload()
    return settings_tmp


class _FakeVoice:
    """Just enough of the Voice: it speaks into a list, and speed and volume change as in the real one."""

    def __init__(self):
        from grillo.speech import Speaker

        self._Voice = Speaker
        self.spoken = []
        self.speed = 3
        self.volume = 100
        self.activate = True
        self._short_phrases = []
        self._to_prepare = []
        self.last_text = ""
        self.calls = []  # (text, keyword arguments) of each say, for the tests that look at how it was said

    def say(self, text, interrupt=True, since=None, force=False, generation=None, raw=False, written=False,
            on_start=None, speed_offset=0, pause_ms=0, remember=True, beep=None):
        self.spoken.append(text)
        self.calls.append((text, {"interrupt": interrupt, "generation": generation, "raw": raw,
                                  "written": written, "speed_offset": speed_offset, "pause_ms": pause_ms,
                                  "remember": remember, "beep": beep}))
        if remember and text:  # like the Speaker: the spelling pieces are not remembered
            self.last_text = " ".join(str(text).split())

    def prepare(self, phrases, spelling=(), spelling_offset=0):
        pass

    def sound(self, name):
        pass

    def _wake(self):
        pass

    def silence(self):
        self.silenced = True

    def generation(self):
        return 0

    def change_speed(self, step):
        return self._Voice.change_speed(self, step)

    def _series(self):
        return self._Voice._series(self)

    def change_volume(self, step):
        return self._Voice.change_volume(self, step)


class _FakeDisplay:
    """A 20-cell braille bar that remembers the lines written (see braille.Display)."""

    def __init__(self, cells=20):
        self.cells = cells
        self.written_ones = []

    def write(self, cells, cursor):
        assert len(cells) == self.cells  # a line is always written in full, with spaces at the end
        self.written_ones.append(("".join(cells), cursor))

    @property
    def line(self):
        return self.written_ones[-1][0].rstrip()

    @property
    def cursor(self):
        return self.written_ones[-1][1]


@pytest.fixture
def fake_display():
    return _FakeDisplay()


@pytest.fixture
def fake_reader(settings_tmp):
    """The real Reader with nothing started (Reader.for_tests): fake voice, no channel, no web page
    in front, test settings. The Reader's fields are the real ones: a new one shows up by itself."""
    reader = pytest.importorskip("grillo.reader")
    l = reader.Reader.for_tests(_FakeVoice())
    l.sent = []
    l.web = SimpleNamespace(index=None, typing=False, inside=False)  # no web page in front
    return l


@pytest.fixture
def busy(monkeypatch):
    """busy(file): from now on that file does not open (another program holds it, or it is not ours); busy(None): it does."""
    import builtins
    import io

    held, real_open = [None], open

    def fake(f, *a, **k):
        if held[0] is not None and str(f) == str(held[0]):
            raise PermissionError(13, "in use", str(f))
        return real_open(f, *a, **k)

    monkeypatch.setattr(builtins, "open", fake)
    monkeypatch.setattr(io, "open", fake)   # the one of Path.read_text
    return lambda file: held.__setitem__(0, file)
