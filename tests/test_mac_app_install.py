# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo installed as a Mac app: how the code knows it, one Grillo at a time between the app and the source, the
permission sentences and Grillo+U. No real permission is asked and nothing is spoken."""

import json
import os
import sys
from types import SimpleNamespace

import pytest
from conftest import _FakeVoice

from grillo import instance, reader, supervisor, version
from grillo.__main__ import mac_permissions
from grillo.i18n import _
from grillo.mac import app_install, permissions

MARK = {"base_mac": 1, "arch": "arm64", "app_mac": 1}


def mark(root, text=None):
    (root / "mac-app.json").write_text(json.dumps(MARK) if text is None else text, encoding="utf-8")


# --- the mark of an app install -------------------------------------------------------------------------------

def test_no_mark_no_app(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert app_install.info(tmp_path) is None
    assert not app_install.is_app(tmp_path)


def test_the_mark_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    mark(tmp_path)
    assert app_install.info(tmp_path) == MARK
    assert app_install.is_app(tmp_path)


@pytest.mark.parametrize("text", ["", "{", "[1]", "null", "3"])
def test_a_broken_mark_is_no_app(tmp_path, monkeypatch, text):
    monkeypatch.setattr(sys, "platform", "darwin")
    mark(tmp_path, text)
    assert app_install.info(tmp_path) is None
    assert not app_install.is_app(tmp_path)


def test_a_mark_that_cannot_be_read_is_no_app(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    (tmp_path / "mac-app.json").mkdir()
    assert app_install.info(tmp_path) is None
    (tmp_path / "mac-app.json").rmdir()
    (tmp_path / "mac-app.json").write_bytes(b"\xff\xfe\x00")
    assert app_install.info(tmp_path) is None


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_elsewhere_there_is_no_app_even_with_the_mark(tmp_path, monkeypatch, platform):
    mark(tmp_path)
    monkeypatch.setattr(sys, "platform", platform)
    assert app_install.info(tmp_path) is None
    assert not app_install.is_app(tmp_path)


def test_the_root_is_the_folder_of_the_grillo_package(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    mark(tmp_path)
    monkeypatch.setattr(app_install, "ROOT", tmp_path)
    assert app_install.info() == MARK and app_install.is_app()


def test_the_numbers():
    assert app_install.RESTART == 75
    assert (version.MAC_BASE, version.APP_MAC, version.BASE) == (1, 1, 4)


# --- one Grillo at a time, between the app and the source -----------------------------------------------------

needs_fcntl = pytest.mark.skipif(sys.platform == "win32", reason="the lock file: on Windows it is a mutex")


@needs_fcntl
def test_on_mac_two_roots_share_the_lock_of_the_settings_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("APPDATA", str(tmp_path / "support"))
    monkeypatch.setattr(instance, "data_dir", lambda: tmp_path / "app")
    first = instance.lock(role="supervisor")
    try:
        assert first is not None
        monkeypatch.setattr(instance, "data_dir", lambda: tmp_path / "clone")
        assert instance.lock() is None
        assert instance.holder_role() == (os.getpid(), "supervisor")
        assert (tmp_path / "support" / "Grillo" / "grillo.lock").exists()
    finally:
        first.close()
    assert instance.holder() == 0


@needs_fcntl
def test_on_mac_without_appdata_the_lock_is_in_application_support(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert instance.holder() == 0
    held = instance.lock()
    try:
        assert (tmp_path / "Library" / "Application Support" / "Grillo" / "grillo.lock").exists()
    finally:
        held.close()


@needs_fcntl
def test_elsewhere_the_lock_stays_in_the_data_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("APPDATA", str(tmp_path / "support"))
    monkeypatch.setattr(instance, "data_dir", lambda: tmp_path)
    held = instance.lock()
    try:
        assert (tmp_path / "grillo.lock").exists()
        assert not (tmp_path / "support").exists()
    finally:
        held.close()


# --- the permissions ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("given, expected", [
    ((True, True, True), []),
    ((False, False, False), ["accessibility", "input", "screen"]),
    ((True, False, True), ["input"]),
])
def test_missing_also_reports_input_monitoring(monkeypatch, given, expected):
    for name, value in zip(("accessibility", "input_monitoring", "screen_recording"), given):
        monkeypatch.setattr(permissions, name, lambda ask=False, value=value: value)
    assert permissions.missing(ask=True) == expected


SOURCE = {
    "accessibility": "Grillo cannot read the windows or press keys yet: in System Settings, Privacy and security, "
                     "Accessibility, turn on the program you started Grillo from (Terminal), then start Grillo again.",
    "input": "Grillo cannot hear the keys yet: in System Settings, Privacy and security, Input monitoring, "
             "turn on the program you started Grillo from, then start Grillo again.",
    "screen": "Grillo cannot see the screen yet: in System Settings, Privacy and security, Screen recording, "
              "turn on the program you started Grillo from (Terminal), then start Grillo again.",
}
APP = {
    "accessibility": "Grillo cannot read the windows or press keys yet: in System Settings, Privacy and security, "
                     "Accessibility, turn on Grillo, then close Grillo and open it again.",
    "input": "Grillo cannot hear the keys yet: in System Settings, Privacy and security, Input monitoring, "
             "turn on Grillo, then close Grillo and open it again.",
    "screen": "Grillo cannot see the screen yet: in System Settings, Privacy and security, Screen recording, "
              "turn on Grillo, then close Grillo and open it again.",
}


@pytest.fixture
def mac(monkeypatch):
    """permissions.missing, the panes and the system's voice, all fake."""
    state = SimpleNamespace(missing=[], panes=[], spoken=[], app=False)
    monkeypatch.setattr(permissions, "missing",
                        lambda ask=False, keys=True: [w for w in state.missing if keys or w != "input"])
    monkeypatch.setattr(permissions, "open_pane", state.panes.append)
    monkeypatch.setattr(supervisor, "say_without_core", state.spoken.append)
    monkeypatch.setattr(app_install, "is_app", lambda root=None: state.app)
    return state


@pytest.mark.parametrize("which", ["accessibility", "screen"])
def test_from_source_the_sentence_is_written_and_names_the_program(language, mac, capsys, which):
    mac.missing = [which]
    mac_permissions()
    assert capsys.readouterr().out == _(SOURCE[which]) + "\n"
    assert mac.spoken == [] and mac.panes == [which]


@pytest.mark.parametrize("which", ["accessibility", "screen"])
def test_in_the_app_the_sentence_is_spoken_and_names_grillo(language, mac, which):
    mac.app, mac.missing = True, [which]
    mac_permissions()
    assert mac.spoken == [_(APP[which])]
    assert mac.panes == [which]
    if language == "it":
        assert "attiva Grillo, poi chiudi Grillo e riaprilo" in mac.spoken[0]
        assert "Terminal" not in mac.spoken[0]


def test_only_the_first_missing_permission_is_said(mac):
    mac.app, mac.missing = True, ["accessibility", "input", "screen"]
    mac_permissions()
    assert mac.spoken == [_(APP["accessibility"])] and mac.panes == ["accessibility"]


def test_nothing_missing_nothing_said(mac, capsys):
    mac_permissions()
    assert capsys.readouterr().out == "" and mac.spoken == [] and mac.panes == []


@pytest.mark.parametrize("app", [True, False])
@pytest.mark.parametrize("which", ["accessibility", "input"])
def test_with_the_reader_the_sentence_is_said_once_and_the_page_opened_once(mac, monkeypatch, capsys, app, which):
    from grillo.mac import startup

    mac.app, mac.missing = app, [which, "screen"]
    monkeypatch.setattr(permissions, "accessibility", lambda ask=False: which != "accessibility")
    monkeypatch.setattr(permissions, "input_monitoring", lambda ask=False: which != "input")
    mac_permissions(reader=True)
    by_reader = []
    startup._permissions(by_reader.append)
    assert len(mac.spoken + by_reader) == 1 and capsys.readouterr().out == ""
    assert mac.panes == [which]


@pytest.mark.parametrize("app", [True, False])
def test_with_the_reader_the_screen_is_still_said_by_mac_permissions(mac, capsys, app):
    mac.app, mac.missing = app, ["screen"]
    mac_permissions(reader=True)
    assert mac.panes == ["screen"]
    said = mac.spoken[0] + "\n" if app else capsys.readouterr().out
    assert said == _((APP if app else SOURCE)["screen"]) + "\n"


def test_without_the_reader_input_monitoring_is_not_looked_at(mac):
    mac.app, mac.missing = True, ["input", "screen"]
    mac_permissions()
    assert mac.spoken == [_(APP["screen"])] and mac.panes == ["screen"]


def test_without_keys_input_monitoring_is_not_asked(monkeypatch):
    asked = []
    for name in ("accessibility", "input_monitoring", "screen_recording"):
        monkeypatch.setattr(permissions, name, lambda ask=False, name=name: asked.append(name) or False)
    assert permissions.missing(ask=True, keys=False) == ["accessibility", "screen"]
    assert asked == ["accessibility", "screen_recording"]


@needs_fcntl
@pytest.mark.parametrize("start_reader", [True, False])
def test_the_supervisor_says_whether_the_reader_starts(tmp_path, monkeypatch, start_reader):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(supervisor, "_mutex", None)
    monkeypatch.setattr(supervisor.signal, "signal", lambda *a: None)
    read = supervisor.read
    monkeypatch.setattr(supervisor, "read", lambda key: start_reader if key == "general.start_reader" else read(key))
    monkeypatch.setattr(supervisor.first_run, "prepare", lambda spec: False)
    monkeypatch.setattr(supervisor, "Supervisor", lambda **kw: SimpleNamespace(run=lambda: 0))
    seen = []
    monkeypatch.setattr("grillo.__main__.mac_permissions", lambda reader=False: seen.append(reader))
    try:
        assert supervisor.main() == 0
    finally:
        supervisor._mutex.close()
    assert seen == [start_reader]


@pytest.mark.parametrize("app", [True, False])
@pytest.mark.parametrize("which", ["accessibility", "input"])
def test_the_reader_names_grillo_in_the_app(monkeypatch, app, which):
    from grillo.mac import startup

    said, panes = [], []
    monkeypatch.setattr(app_install, "is_app", lambda root=None: app)
    monkeypatch.setattr(permissions, "accessibility", lambda ask=False: which != "accessibility")
    monkeypatch.setattr(permissions, "input_monitoring", lambda ask=False: which != "input")
    monkeypatch.setattr(permissions, "open_pane", panes.append)
    assert startup._permissions(said.append) is False
    assert panes == [which]
    if app:
        assert said == [_(APP[which])]
    elif which == "accessibility":  # from source the reader says what it said before
        assert said == [_("Grillo cannot read the windows yet: in System Settings, Privacy and security, "
                          "Accessibility, turn on the program you started Grillo from, then start Grillo again.")]
    else:
        assert said == [_(SOURCE[which])]


# --- Grillo+U -------------------------------------------------------------------------------------------------

def test_in_the_app_grillo_u_looks_for_updates(monkeypatch):
    voice = _FakeVoice()
    r = reader.Reader.for_tests(voice)
    sent = []
    r.channel, r.ui_alive = SimpleNamespace(send=sent.append), True
    monkeypatch.setattr(reader.platform, "MAC", True)
    monkeypatch.setattr(app_install, "is_app", lambda root=None: True)

    r.update()

    assert sent == [{"t": "aggiorna", "a": "supervisore"}]
    assert voice.spoken == [_("Checking for updates")]
