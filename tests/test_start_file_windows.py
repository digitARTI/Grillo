# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The start file of the core with uiAccess (core_launch.read_start_file), for real: opened by handle, checked,
read and deleted. Each test has its own LOCALAPPDATA (local=). Windows is required."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

from grillo import core_launch  # noqa: E402

NAME = "0f0e0d0c-0b0a-4908-8706-050403020100"


@pytest.fixture
def local(tmp_path):
    folder = tmp_path / "Local"
    (folder / core_launch.START_FOLDER).mkdir(parents=True)
    return folder


def _file(local: Path, content: bytes = b'{"GRILLO_CHANNEL": "pipe|chiave", "GRILLO_SETTINGS": "x"}',
          name: str = NAME) -> Path:
    path = local / core_launch.START_FOLDER / f"{name}.json"
    path.write_bytes(content)
    core_launch._owner_to_this_user(path)   # over SSH the tests run elevated: owner Administrators otherwise
    return path


def _refused(local: Path, name: str = NAME) -> str:
    with pytest.raises(core_launch.StartFileError) as error:
        core_launch.read_start_file(name, local)
    return str(error.value)


def test_a_good_file_is_read_and_deleted(local):
    path = _file(local)
    assert core_launch.read_start_file(NAME, local) == {"GRILLO_CHANNEL": "pipe|chiave"}
    assert not path.exists()


def test_the_supervisors_file_is_read(local):
    name = core_launch.write_start_file({"GRILLO_CHANNEL": "a|b", "GRILLO_MUTE": "1", "PATH": "x"},
                                        local / core_launch.START_FOLDER)
    assert core_launch.read_start_file(name, local) == {"GRILLO_CHANNEL": "a|b", "GRILLO_MUTE": "1"}
    assert list((local / core_launch.START_FOLDER).iterdir()) == []


def test_missing_file(local):
    assert "cannot open" in _refused(local)


def test_not_a_uuid(local):
    _file(local, name="settings")
    assert "not a start file name" in _refused(local, "settings")
    assert "not a start file name" in _refused(local, "..\\" + NAME)


def test_too_big(local):
    path = _file(local, b"{" + b" " * core_launch.START_MAX + b"}")
    assert "bytes" in _refused(local)
    assert path.exists()                                   # not deleted: it was not read


def test_another_owner(local):
    """As a file an elevated process made and left (owner Administrators)."""
    path = _file(local)
    done = subprocess.run(["icacls", str(path), "/setowner", "*S-1-5-32-544"], capture_output=True, text=True)
    if done.returncode:
        pytest.skip(f"the owner cannot be changed here (not elevated?): {done.stdout}{done.stderr}")
    assert "owner" in _refused(local)
    assert path.exists()


def test_a_junction_on_the_way(local, tmp_path):
    import _winapi

    elsewhere = tmp_path / "altrove"
    elsewhere.mkdir()
    (local / core_launch.START_FOLDER).rmdir()
    _winapi.CreateJunction(str(elsewhere), str(local / core_launch.START_FOLDER))
    (elsewhere / f"{NAME}.json").write_bytes(b'{"GRILLO_CHANNEL": "pipe|chiave"}')
    assert "junction" in _refused(local)
    assert (elsewhere / f"{NAME}.json").exists()


def test_a_hard_link(local, tmp_path):
    other = tmp_path / "altro.json"
    other.write_bytes(b'{"GRILLO_CHANNEL": "pipe|chiave"}')
    core_launch._owner_to_this_user(other)
    os.link(other, local / core_launch.START_FOLDER / f"{NAME}.json")
    assert "2 links" in _refused(local)


def test_a_symbolic_link_is_not_followed(local, tmp_path):
    other = tmp_path / "altro.json"
    other.write_bytes(b'{"GRILLO_CHANNEL": "pipe|chiave"}')
    try:
        os.symlink(other, local / core_launch.START_FOLDER / f"{NAME}.json")
    except OSError as e:
        pytest.skip(f"no symbolic links here: {e}")
    assert "reparse point" in _refused(local)
    assert other.exists()


def test_bad_content_is_deleted_all_the_same(local):
    path = _file(local, b"[1, 2]")
    assert "not an object" in _refused(local)
    assert not path.exists()


def test_the_real_folder_is_the_known_one():
    """Without local=, the folder Windows gives for this user, not %LOCALAPPDATA%."""
    from grillo import install_mode

    known = install_mode.known_folder(install_mode.FOLDERID_LOCAL_APP_DATA)
    assert core_launch.start_folder() == known / core_launch.START_FOLDER
    saved = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = r"C:\finto"
    try:
        assert core_launch.start_folder() == known / core_launch.START_FOLDER
    finally:
        os.environ["LOCALAPPDATA"] = saved
