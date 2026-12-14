# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""elevation.pywin32_gen_protected with a stand-in for win32com: where pywin32's cache points, with and without
uiAccess. The real pywin32, with a planted cache in %TEMP%, is in test_pywin32_cache_windows.py."""

import logging
import sys
import types

import pytest

from grillo import elevation


@pytest.fixture
def win32com(tmp_path, monkeypatch):
    """A win32com as pywin32 leaves it when its package has no gen_py: the cache in the user's %TEMP%."""
    site = tmp_path / "site"
    (site / "win32com" / "gen_py").mkdir(parents=True)
    (site / "win32com" / "gen_py" / "dicts.dat").write_bytes(b"index")
    temp = tmp_path / "temp" / "gen_py" / "3.12"
    package = types.ModuleType("win32com")
    package.__file__ = str(site / "win32com" / "__init__.py")
    package.__gen_path__ = str(temp)
    gen_py = types.ModuleType("win32com.gen_py")
    gen_py.__path__ = [str(temp)]
    package.gen_py = gen_py
    for name in ("win32com", "win32com.gen_py", "win32com.client", "win32com.client.gencache"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setitem(sys.modules, "win32com", package)
    monkeypatch.setitem(sys.modules, "win32com.gen_py", gen_py)
    monkeypatch.setattr(elevation, "_resolve", lambda p: p)
    return package, site / "win32com" / "gen_py", temp


def test_with_ui_access_the_cache_is_the_installation_one(win32com, monkeypatch, caplog):
    package, own, temp = win32com
    monkeypatch.setattr(elevation, "_UI_ACCESS", [True])
    with caplog.at_level(logging.INFO, logger="grillo.elevation"):
        elevation.pywin32_gen_protected()
    assert package.__gen_path__ == str(own)
    assert sys.modules["win32com.gen_py"].__path__ == [str(own)]
    assert str(temp) in caplog.text and "ERROR" not in caplog.text


def test_without_ui_access_nothing_changes(win32com, monkeypatch):
    package, own, temp = win32com
    monkeypatch.setattr(elevation, "_UI_ACCESS", [False])
    elevation.pywin32_gen_protected()
    assert package.__gen_path__ == str(temp) and sys.modules["win32com.gen_py"].__path__ == [str(temp)]


def test_with_ui_access_and_no_index_never_the_user_folder(win32com, monkeypatch, caplog):
    """A package without dicts.dat (tools/package_check.py refuses it): win32com.client will not load, but %TEMP%
    is never used instead, and the log says why."""
    package, own, temp = win32com
    (own / "dicts.dat").unlink()
    monkeypatch.setattr(elevation, "_UI_ACCESS", [True])
    with caplog.at_level(logging.INFO, logger="grillo.elevation"):
        elevation.pywin32_gen_protected()
    assert package.__gen_path__ == str(own) and sys.modules["win32com.gen_py"].__path__ == [str(own)]
    assert "has no dicts.dat" in caplog.text


def test_with_ui_access_a_cache_already_read_is_in_the_log(win32com, monkeypatch, caplog):
    package, own, temp = win32com
    monkeypatch.setitem(sys.modules, "win32com.client.gencache", types.ModuleType("win32com.client.gencache"))
    monkeypatch.setattr(elevation, "_UI_ACCESS", [True])
    with caplog.at_level(logging.INFO, logger="grillo.elevation"):
        elevation.pywin32_gen_protected()
    assert "already read from" in caplog.text and package.__gen_path__ == str(own)


def test_prepare_core_closes_the_pywin32_cache_multithreaded(monkeypatch):
    """The core: comtypes and pywin32 both prepared, with COM multithreaded as events.py wants (pythoncom reads
    sys.coinit_flags when it is loaded, and with uiAccess pywin32_gen_protected loads it)."""
    pytest.importorskip("psutil")  # grillo.__main__ / memory need it; the GitHub tests do not install it
    from grillo import __main__ as grillo_main

    calls = []
    monkeypatch.delattr(sys, "coinit_flags", raising=False)
    monkeypatch.setattr(elevation, "prepare_comtypes", lambda: calls.append(("comtypes", sys.coinit_flags)))
    monkeypatch.setattr(elevation, "pywin32_gen_protected", lambda: calls.append(("pywin32", sys.coinit_flags)))
    grillo_main.prepare_core()
    assert calls == [("comtypes", 0), ("pywin32", 0)]
