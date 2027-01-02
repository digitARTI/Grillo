# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Starting at login on the Mac (grillo/mac/login.py): the file launchd reads, only for Grillo installed as an app."""

import plistlib
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="launchd is of macOS")

from grillo.mac import app_install, login  # noqa: E402


@pytest.fixture
def agents(tmp_path, monkeypatch):
    monkeypatch.setattr(app_install, "is_app", lambda root=None: True)
    return tmp_path / "LaunchAgents"


def test_on_opens_the_app_at_login_and_shows_its_name_to_macos(agents):
    assert login.autostart(True, agents) is True   # the folder is not there on a new Mac
    job = plistlib.loads((agents / login.FILE).read_bytes())
    # Through LaunchServices: started as a plain program it would not have the permissions given to the app.
    assert job == {"Label": "it.digitarti.grillo.login", "RunAtLoad": True, "LimitLoadToSessionType": "Aqua",
                   "ProgramArguments": ["/usr/bin/open", "-b", "it.digitarti.grillo"],
                   "AssociatedBundleIdentifiers": ["it.digitarti.grillo"]}
    assert (agents / login.FILE).stat().st_mode & 0o777 == 0o644   # launchd refuses one that others can write
    assert [f.name for f in agents.iterdir()] == [login.FILE]


def test_off_takes_it_away_and_twice_is_the_same(agents):
    login.autostart(True, agents)
    (agents / "other.plist").write_text("of another program")
    assert login.autostart(False, agents) is True and login.autostart(False, agents) is True
    assert [f.name for f in agents.iterdir()] == ["other.plist"]


def test_already_as_it_should_be_is_not_written_again(agents):
    login.autostart(True, agents)
    before = (agents / login.FILE).stat()
    login.autostart(True, agents)
    after = (agents / login.FILE).stat()
    assert (before.st_ino, before.st_mtime_ns) == (after.st_ino, after.st_mtime_ns)   # macOS would announce it again


def test_from_the_source_code_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(app_install, "is_app", lambda root=None: False)
    assert login.autostart(True, tmp_path / "x") is False and not (tmp_path / "x").exists()


def test_a_folder_that_cannot_be_written_is_an_error_for_who_asks(agents):
    agents.write_text("not a folder")
    with pytest.raises(OSError):
        login.autostart(True, agents)


@pytest.mark.parametrize("done, wanted, there", [(True, True, True), (True, False, False), (False, True, False)])
def test_at_the_start_the_file_follows_the_setting_once_the_guide_is_done(agents, monkeypatch, done, wanted, there):
    """Who had Grillo from the source code has done the guide already, and never sees its page."""
    monkeypatch.setattr(login, "FOLDER", agents)
    login.follow_setting({"general.first_start_done": done, "general.start_with_windows": wanted}.get)
    assert (agents / login.FILE).exists() is there


def test_at_the_start_an_error_is_only_logged(agents, monkeypatch):
    agents.write_text("not a folder")
    monkeypatch.setattr(login, "FOLDER", agents)
    login.follow_setting(lambda key: True)


def test_the_setting_is_offered_only_in_the_app(monkeypatch):
    from grillo import settings

    spec = settings.SCHEMA["general.start_with_windows"]
    for app in (True, False):
        monkeypatch.setattr(app_install, "is_app", lambda root=None, app=app: app)
        assert settings.offered(spec) is app
    assert "Windows" not in spec.label
    windows = next(x for x in settings._schema("win32").values() if x.key == spec.key)
    assert windows.label == "Start Grillo when you sign in to Windows"


def test_the_interface_follows_the_setting_and_says_when_it_cannot(monkeypatch):
    ui = pytest.importorskip("grillo.ui")
    asked, said = [], []
    monkeypatch.setattr(ui, "read", lambda key: True)
    monkeypatch.setattr(login, "autostart", lambda yes: asked.append(yes))
    ui.start_at_login(said.append)
    assert asked == [True] and said == []

    def cannot(yes):
        raise PermissionError("not yours")

    monkeypatch.setattr(login, "autostart", cannot)
    ui.start_at_login(said.append)
    assert said == [ui._("I could not change whether Grillo starts when you log in.")]
