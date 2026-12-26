# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo plus U when the code alone is not enough: the full installer is offered, downloaded after a yes, checked and
opened. A fake release on a local server, signed with a key made here."""

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

signing = pytest.importorskip("nacl.signing")

from grillo import aggiorna, i18n, updater  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import sign_installer  # noqa: E402

VERSION = "9.0.0"
NAME = f"Grillo-Setup-{VERSION}-unsigned.exe"
CONTENT = bytes(range(256)) * 8192   # 2 MB
pytestmark = pytest.mark.usefixtures("no_thread_left")
REAL_SLEEP = time.sleep


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The release: .files is what the server gives, .ranges the Range headers it was asked, .cut the bytes after which
    it drops each connection, .no_range to ignore Range."""
    i18n.set_language("en")
    key = signing.SigningKey.generate()
    public = key.verify_key.encode().hex()
    exe = tmp_path / NAME
    exe.write_bytes(CONTENT)
    manifest, signature = sign_installer.write_manifest(VERSION, exe, key.encode().hex(), tmp_path / "out", (public,))
    code = json.dumps({"versione": VERSION, "base": 9, "pacchetti_minimi": {}, "sha256": "0" * 64,
                       "dimensione": 1}).encode()
    files = {f"grillo-{VERSION}.json": code, f"grillo-{VERSION}.json.sig": key.sign(code).signature,
             manifest.name: manifest.read_bytes(), signature.name: signature.read_bytes(), NAME: CONTENT}
    s = SimpleNamespace(files=files, ranges=[], cut=None, no_range=False, key=key, keys=(public,), asked=[])

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            name = self.path.rsplit("/", 1)[-1]
            s.asked.append(name)
            if name == "latest":
                data = json.dumps({"tag_name": "v" + VERSION, "assets": [
                    {"name": n, "browser_download_url": f"http://127.0.0.1:{server.server_port}/{n}"}
                    for n in s.files]}).encode()
            else:
                data = s.files[name]
            since, asked = 0, self.headers.get("Range")
            if name == NAME:
                s.ranges.append(asked)
            if asked and not s.no_range:
                since = int(asked.removeprefix("bytes=").rstrip("-"))
            self.send_response(206 if since else 200)
            self.send_header("Content-Length", str(len(data) - since))
            self.end_headers()
            self.wfile.write(data[since:since + s.cut] if s.cut and name == NAME else data[since:])

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    s.source = aggiorna.Source(f"http://127.0.0.1:{server.server_port}/latest", ("127.0.0.1",), https=False)
    # Only aggiorna's waits between the tries: aggiorna.time.sleep would be time.sleep for the whole process.
    monkeypatch.setattr(aggiorna, "time", SimpleNamespace(sleep=lambda seconds: None))
    monkeypatch.setattr(updater, "RESTART_WAIT", 0.0)
    yield s
    server.shutdown()
    i18n.set_language("it")


def _updater(site, tmp_path, **kw):
    said, opened = [], []
    process = SimpleNamespace(poll=lambda: process.code, code=None)
    u = updater.Updater(said.append, kw.pop("busy", lambda: False), lambda: None, threading.Event(), lambda: True,
                        tmp_path, site.source, site.keys, "0.2.7", 4, kw.pop("mode", lambda: "ask"),
                        open_installer=lambda p: opened.append(p) or process, installer_folder=tmp_path / "inst", **kw)
    return u, said, opened


def _installer(site):
    return aggiorna.check(site.source, site.keys, 4, "0.2.7").installer


def test_the_release_stubs_no_sleep_but_the_downloads(site):
    """A time.sleep stubbed for the whole process turns every poll loop still alive into a busy one."""
    assert time.sleep is REAL_SLEEP


def test_nothing_is_downloaded_before_a_yes_and_nothing_is_opened_by_itself(site, tmp_path):
    u, said, opened = _updater(site, tmp_path)
    u.request()
    assert NAME not in site.asked and "about 2 megabytes" in said[-1] and "again within two minutes" in said[-1]
    u.request()
    assert said[-1] == f"The installer of Grillo {VERSION} is ready. Press Grillo plus U to open it."
    assert "Installer: 50 percent." in said and opened == []
    u.request()
    assert [p.read_bytes() for p in opened] == [CONTENT] and opened[0].suffix == ".exe"
    u.request()   # never two installers together
    assert len(opened) == 1 and said[-1] == "The installer is already open."
    u._opened.code = 0
    u.request()   # closed without installing: it opens again
    assert len(opened) == 2


def test_a_yes_that_comes_too_late_is_asked_again(site, tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "CONSENT", -1.0)
    u, said, opened = _updater(site, tmp_path)
    u.request()
    u.request()
    assert NAME not in site.asked and said[0] == said[1]


def test_the_assistant_at_work_puts_off_the_opening(site, tmp_path):
    busy = [False]
    u, said, opened = _updater(site, tmp_path, busy=lambda: busy[0])
    u.request()
    u.request()
    busy[0] = True
    u.request()
    assert opened == [] and said[-1] == "The assistant is working: try again in a moment."


def test_who_may_not_install_is_sent_to_the_releases_page(site, tmp_path):
    u, said, opened = _updater(site, tmp_path, may_install=lambda: False)
    u.request()
    u.request()
    assert NAME not in site.asked and all("releases page" in s for s in said)


@pytest.mark.parametrize("mode, key", [("ask", True), ("notify", False)])
def test_the_daily_notice_names_the_key_only_when_it_asks(site, tmp_path, mode, key):
    u, said, opened = _updater(site, tmp_path, mode=lambda: mode)
    u.check_and_announce()
    u.check_and_announce()
    assert len(said) == 1 and ("Grillo plus U" in said[0]) == key and NAME not in site.asked


def test_an_older_release_without_the_signed_installer(site, tmp_path):
    del site.files[f"grillo-{VERSION}-installer.json"]
    u, said, opened = _updater(site, tmp_path)
    u.request()
    assert "releases page" in said[-1]


def test_an_installer_manifest_signed_by_someone_else_is_not_believed(site):
    name = f"grillo-{VERSION}-installer.json"
    site.files[name + ".sig"] = signing.SigningKey.generate().sign(site.files[name]).signature
    assert _installer(site) is None


@pytest.mark.parametrize("change", [{"versione": "8.0.0"}, {"installatore": "altro.exe"}, {"dimensione": 5 << 30}])
def test_an_installer_manifest_that_does_not_match(site, change):
    name = f"grillo-{VERSION}-installer.json"
    site.files[name] = json.dumps({**json.loads(site.files[name]), **change}).encode()
    site.files[name + ".sig"] = site.key.sign(site.files[name]).signature
    assert _installer(site) is None


def test_a_connection_that_drops_goes_on_from_where_it_was(site, tmp_path):
    site.cut = 1 << 20
    i = _installer(site)
    path = aggiorna.download_installer(i, tmp_path / "inst", site.source)
    assert path.read_bytes() == CONTENT and site.ranges[0] is None and site.ranges[1] == f"bytes={1 << 20}-"


def test_a_server_without_range_starts_again(site, tmp_path):
    i, folder = _installer(site), tmp_path / "inst"
    folder.mkdir()
    (folder / f"Grillo-Setup-{VERSION}.exe.parte").write_bytes(CONTENT[:1000])
    site.no_range = True
    assert aggiorna.download_installer(i, folder, site.source).read_bytes() == CONTENT


def test_closing_grillo_keeps_the_piece(site, tmp_path):
    i, folder = _installer(site), tmp_path / "inst"
    assert aggiorna.download_installer(i, folder, site.source, stopped=lambda: True) is None
    part = folder / f"Grillo-Setup-{VERSION}.exe.parte"
    assert 0 < part.stat().st_size < len(CONTENT)
    assert aggiorna.download_installer(i, folder, site.source).read_bytes() == CONTENT
    assert site.ranges[-1].startswith("bytes=")


def test_a_different_file_is_thrown_away(site, tmp_path):
    i, folder = _installer(site), tmp_path / "inst"
    site.files[NAME] = b"x" + CONTENT[1:]
    with pytest.raises(aggiorna.ErroreAggiornamento):
        aggiorna.download_installer(i, folder, site.source)
    assert list(folder.iterdir()) == []


def test_a_file_changed_after_the_download_is_not_opened(site, tmp_path):
    u, said, opened = _updater(site, tmp_path)
    u.request()
    u.request()
    aggiorna.installer_path(_installer(site), tmp_path / "inst").write_bytes(b"x" + CONTENT[1:])
    u.request()
    assert opened == [] and "again within two minutes" in said[-1]


def test_no_room_on_the_disk(site, tmp_path, monkeypatch):
    monkeypatch.setattr(aggiorna.shutil, "disk_usage", lambda p: SimpleNamespace(free=100 << 20))
    with pytest.raises(aggiorna.ErroreAggiornamento, match="room"):
        aggiorna.download_installer(_installer(site), tmp_path / "inst", site.source)


def test_the_network_that_never_comes_back(site, tmp_path):
    i = _installer(site)
    site.files[NAME] = b""
    with pytest.raises(aggiorna.ErroreAggiornamento, match="go on from where it was"):
        aggiorna.download_installer(i, tmp_path / "inst", site.source)
    assert len(site.ranges) == aggiorna.INSTALLER_TRIES


def test_old_installers_are_removed_and_a_newer_one_stays(site, tmp_path):
    folder = tmp_path / "inst"
    folder.mkdir()
    for name in ("Grillo-Setup-0.2.7.exe", "Grillo-Setup-0.2.6.exe.parte", "Grillo-Setup-9.0.0.exe"):
        (folder / name).write_bytes(b"x")
    u, _, _ = _updater(site, tmp_path)
    u._forget_old_installers()
    assert [f.name for f in folder.iterdir()] == ["Grillo-Setup-9.0.0.exe"]


def test_the_wrong_installer_is_not_signed(site, tmp_path):
    with pytest.raises(SystemExit):
        sign_installer.write_manifest("9.1.0", tmp_path / NAME, site.key.encode().hex(), tmp_path / "out", site.keys)
