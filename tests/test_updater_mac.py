# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo plus U on a Mac installed as an app, when the libraries changed: the whole package is offered, downloaded
after a yes, checked, extracted and handed to its own install script. A fake release on a local server, signed with a
key made here; the app's root is a folder of the test and no real install script ever runs."""

import errno
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

signing = pytest.importorskip("nacl.signing")

from grillo import aggiorna, i18n, supervisor, updater  # noqa: E402
from grillo.mac import app_install  # noqa: E402

VERSION = "9.0.0"
NOW = "0.2.18"
NAME = f"Grillo-mac-arm64-{VERSION}.tar.gz"
MANIFEST = f"grillo-{VERSION}-mac-arm64.json"
SCRIPT = b"#!/bin/bash\nexit 0\n"
FILLER = os.urandom(2 << 20)   # 2 MB that do not compress: the size is said, and downloaded in steps
posix = pytest.mark.skipif(sys.platform == "win32", reason="the Mac's install: not on Windows")
pytestmark = pytest.mark.usefixtures("no_thread_left")
REAL_SLEEP = time.sleep


def add(t: tarfile.TarFile, name: str, data: bytes = b"", type_=tarfile.REGTYPE, link: str = "", mode: int = 0o644):
    info = tarfile.TarInfo(name)
    info.type, info.linkname, info.mode = type_, link, mode
    info.size = len(data) if type_ == tarfile.REGTYPE else 0
    t.addfile(info, io.BytesIO(data) if info.size else None)


def package(extra=None, script: bool = True) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as t:
        if script:
            add(t, "install-grillo.sh", SCRIPT, mode=0o755)
        add(t, "python", type_=tarfile.DIRTYPE, mode=0o755)
        add(t, "python/bin/python3.12", b"#!/bin/sh\n", mode=0o755)
        add(t, "python/bin/python3", type_=tarfile.SYMTYPE, link="python3.12")
        add(t, "grillo/version.py", b'VERSION = "9.0.0"\n')
        add(t, "filler", FILLER)
        if extra:
            extra(t)
    return out.getvalue()


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The release. .publish() signs the code's manifest and the Mac package's; .root is a Mac installed as an app."""
    i18n.set_language("en")
    key = signing.SigningKey.generate()
    s = SimpleNamespace(files={}, asked=[], key=key, keys=(key.verify_key.encode().hex(),), root=tmp_path / "root")
    s.root.mkdir()
    (s.root / "mac-app.json").write_text('{"base_mac": 1, "arch": "arm64", "app_mac": 1}', encoding="utf-8")
    monkeypatch.setattr(aggiorna, "_root", lambda: s.root)
    monkeypatch.setattr(app_install, "sys", SimpleNamespace(platform="darwin"))

    def sign(name, data):
        s.files[name] = data
        s.files[name + ".sig"] = key.sign(data).signature

    def publish(content: bytes | None = None, **change):
        content = package() if content is None else content
        sign(f"grillo-{VERSION}.json", json.dumps(
            {"versione": VERSION, "base": 4, "base_mac": 2, "pacchetti_minimi": {}, "sha256": "0" * 64,
             "dimensione": 1}).encode())
        manifest = {"versione": VERSION, "arch": "arm64", "base_mac": 2, "pacchetto": NAME,
                    "dimensione": len(content), "sha256": hashlib.sha256(content).hexdigest(), **change}
        sign(MANIFEST, json.dumps(manifest).encode())
        s.files[NAME] = content
        return content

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
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    s.source = aggiorna.Source(f"http://127.0.0.1:{server.server_port}/latest", ("127.0.0.1",), https=False)
    s.sign, s.publish = sign, publish
    s.check = lambda: aggiorna.check(s.source, s.keys, 4, NOW)
    s.package = lambda: s.check().mac_package
    # Only aggiorna's waits between the tries: aggiorna.time.sleep would be time.sleep for the whole process.
    monkeypatch.setattr(aggiorna, "time", SimpleNamespace(sleep=lambda seconds: None))
    monkeypatch.setattr(updater, "RESTART_WAIT", 0.0)
    yield s
    server.shutdown()
    i18n.set_language("it")


class Process:
    """The install script, as subprocess.Popen: .end(code) makes it finish."""

    def __init__(self):
        self.code, self._done = None, threading.Event()

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        self._done.wait(timeout)
        return self.code

    def end(self, code):
        self.code = code
        self._done.set()


def make(site, tmp_path, version=NOW, **kw):
    said, opened = [], []
    process = Process()

    def open_installer(path):
        opened.append((path, list(said)))
        return process

    u = updater.Updater(said.append, kw.pop("busy", lambda: False), lambda: None, kw.pop("stopped", threading.Event()),
                        lambda: True, site.root, site.source, site.keys, version, 4, kw.pop("mode", lambda: "ask"),
                        open_installer=kw.pop("open_installer", open_installer),
                        installer_folder=tmp_path / "inst", **kw)
    return u, said, opened, process


def wait_for(condition, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


def watched() -> None:
    """The threads that follow a script have finished."""
    for t in threading.enumerate():
        if t.name == "installazione":
            t.join(10)
            assert not t.is_alive()


FINAL = f"I am installing Grillo {VERSION}: Grillo closes and opens again by itself."
FAILED = (f"I could not install Grillo {VERSION}. Press Grillo plus U to try again, or run the install command again.")


def marker(site) -> Path:
    return site.root / "aggiornamenti" / "mac-install.json"


def test_the_release_stubs_no_sleep_but_the_downloads(site):
    """A time.sleep stubbed for the whole process turns every poll loop still alive into a busy one."""
    assert time.sleep is REAL_SLEEP


# --- what is believed ----------------------------------------------------------------------------------------------

def test_the_package_of_this_mac_is_offered(site):
    content = site.publish()
    p = site.package()
    assert (p.version, p.arch, p.size, p.sha256) == (VERSION, "arm64", len(content),
                                                     hashlib.sha256(content).hexdigest())
    assert p.url.endswith("/" + NAME)


@pytest.mark.parametrize("change", [
    {"arch": "x86_64"}, {"versione": "8.0.0"}, {"pacchetto": "altro.tar.gz"},
    {"pacchetto": f"Grillo-mac-x86_64-{VERSION}.tar.gz"}, {"dimensione": 5 << 30}, {"dimensione": 0},
    {"sha256": "short"}, {"trial": True}, {"trial": "no"}], ids=str)
def test_a_manifest_that_does_not_match_is_not_believed(site, change):
    site.publish(**change)
    r = site.check()
    assert isinstance(r, aggiorna.NeedsInstaller) and r.mac_package is None


def test_a_manifest_signed_by_someone_else_is_not_believed(site):
    site.publish()
    site.files[MANIFEST + ".sig"] = signing.SigningKey.generate().sign(site.files[MANIFEST]).signature
    assert site.package() is None


def test_a_release_without_the_package_of_this_mac(site):
    site.publish()
    del site.files[NAME]
    assert site.package() is None
    site.publish()
    del site.files[MANIFEST]
    assert site.package() is None


def test_an_unknown_architecture_is_not_offered(site):
    site.publish()
    (site.root / "mac-app.json").write_text('{"base_mac": 1, "arch": "../x"}', encoding="utf-8")
    assert site.package() is None


# --- the file ------------------------------------------------------------------------------------------------------

def test_the_downloaded_package_is_the_signed_one(site, tmp_path):
    content = site.publish()
    p, folder = site.package(), tmp_path / "inst"
    assert not aggiorna.mac_package_ready(p, folder)
    path = aggiorna.download_mac_package(p, folder, site.source)
    assert path.name == NAME and path.read_bytes() == content and aggiorna.mac_package_ready(p, folder)


def test_a_wrong_hash_deletes_the_file(site, tmp_path):
    content = site.publish()
    p, folder = site.package(), tmp_path / "inst"
    site.files[NAME] = content[:-1] + bytes([content[-1] ^ 1])
    with pytest.raises(aggiorna.ErroreAggiornamento):
        aggiorna.download_mac_package(p, folder, site.source)
    assert list(folder.iterdir()) == []
    (folder / NAME).write_bytes(site.files[NAME])
    assert not aggiorna.mac_package_ready(p, folder) and list(folder.iterdir()) == []


def test_nothing_is_extracted_from_a_file_that_is_not_the_signed_one(site, tmp_path):
    content = site.publish()
    p, folder = site.package(), tmp_path / "inst"
    aggiorna.download_mac_package(p, folder, site.source)
    (folder / NAME).write_bytes(content + b"x")
    with pytest.raises(aggiorna.ErroreAggiornamento):
        aggiorna.extract_mac_package(p, folder)
    assert not (folder / "extracted").exists()


def downloaded(site, tmp_path, content):
    site.publish(content)
    p, folder = site.package(), tmp_path / "inst"
    aggiorna.download_mac_package(p, folder, site.source)
    return p, folder


@posix
def test_the_package_is_extracted_in_a_private_folder(site, tmp_path):
    p, folder = downloaded(site, tmp_path, package())
    (folder / "extracted").mkdir()
    (folder / "extracted" / "of-before").write_text("x")
    out = aggiorna.extract_mac_package(p, folder)
    assert out == folder / "extracted"
    assert out.stat().st_mode & 0o777 == 0o700 and folder.stat().st_mode & 0o777 == 0o700
    assert (out / "install-grillo.sh").read_bytes() == SCRIPT and os.access(out / "python/bin/python3.12", os.X_OK)
    assert os.readlink(out / "python/bin/python3") == "python3.12"
    assert not (out / "of-before").exists()
    assert (folder / NAME).exists()   # for another try, without downloading it again


def bad(name, type_=tarfile.REGTYPE, link=""):
    return lambda t: add(t, name, type_=type_, link=link)


def two_links(t):
    add(t, "here", type_=tarfile.SYMTYPE, link=".")
    add(t, "out", type_=tarfile.SYMTYPE, link="here/..")


@pytest.mark.parametrize("extra", [
    bad("../outside"), bad("python/../../outside"), bad("/tmp/grillo-outside-test"),
    bad("way", tarfile.SYMTYPE, "/etc"), bad("way", tarfile.SYMTYPE, ".."),
    bad("grillo/way", tarfile.SYMTYPE, "../../x"),
    bad("way", tarfile.LNKTYPE, "/etc/hosts"), bad("way", tarfile.LNKTYPE, "../x"),
    bad("device", tarfile.CHRTYPE), bad("block", tarfile.BLKTYPE), bad("pipe", tarfile.FIFOTYPE),
], ids=["dotdot", "dotdot-inside", "absolute", "link-absolute", "link-dotdot", "link-deeper",
        "hard-absolute", "hard-dotdot", "char-device", "block-device", "fifo"])
def test_an_entry_that_could_leave_the_folder_refuses_the_package(site, tmp_path, extra):
    if sys.platform == "win32":
        pytest.skip("links: the Mac's install")
    p, folder = downloaded(site, tmp_path, package(extra))
    with pytest.raises(aggiorna.ErroreAggiornamento, match="discarding"):
        aggiorna.extract_mac_package(p, folder)
    assert not (folder / "extracted").exists() and not (folder / NAME).exists()
    assert sorted(f.name for f in tmp_path.iterdir()) == ["inst", "root"]


def test_a_link_through_another_link_never_leads_out(site, tmp_path):
    """Refused, or harmless: from 3.12.16 (not yet in 3.12.13) tarfile writes «here/..» as «.», which stays inside."""
    if sys.platform == "win32":
        pytest.skip("links: the Mac's install")
    p, folder = downloaded(site, tmp_path, package(two_links))
    try:
        out = aggiorna.extract_mac_package(p, folder)
    except aggiorna.ErroreAggiornamento as e:
        assert "discarding" in str(e)
        assert not (folder / "extracted").exists() and not (folder / NAME).exists()
    else:
        assert (out / "out").resolve() == out.resolve()


def test_a_package_without_the_install_script_is_refused(site, tmp_path):
    p, folder = downloaded(site, tmp_path, package(script=False))
    with pytest.raises(aggiorna.ErroreAggiornamento, match="not a version"):
        aggiorna.extract_mac_package(p, folder)
    assert not (folder / "extracted").exists()


def test_a_damaged_archive_is_refused(site, tmp_path):
    p, folder = downloaded(site, tmp_path, b"not an archive")
    with pytest.raises(aggiorna.ErroreAggiornamento, match="damaged"):
        aggiorna.extract_mac_package(p, folder)


def test_no_room_to_install(site, tmp_path, monkeypatch):
    p, folder = downloaded(site, tmp_path, package())
    monkeypatch.setattr(aggiorna.shutil, "disk_usage", lambda path: SimpleNamespace(free=100 << 20))
    with pytest.raises(aggiorna.ErroreAggiornamento, match="room on the disk to install"):
        aggiorna.extract_mac_package(p, folder)
    assert (folder / NAME).exists() and not (folder / "extracted").exists()


# --- Grillo plus U -------------------------------------------------------------------------------------------------

@posix
def test_three_presses_say_download_and_install(site, tmp_path):
    site.publish()
    u, said, opened, process = make(site, tmp_path)
    u.request()
    assert NAME not in site.asked and "needs the full installer, about 2 megabytes" in said[-1]
    u.request()
    assert said[-1] == f"The installer of Grillo {VERSION} is ready. Press Grillo plus U to open it."
    assert opened == []
    u.request()
    [(folder, said_before)] = opened
    assert folder == tmp_path / "inst" / "extracted" and (folder / "install-grillo.sh").is_file()
    assert said_before[-1] == FINAL   # said before the script starts
    assert json.loads(marker(site).read_text()) == {"versione": VERSION}
    u.request()   # never two installs together
    assert len(opened) == 1 and said[-1] == "The installer is already open."
    process.end(0)


@posix
def test_a_script_that_fails_with_grillo_still_on_is_said_and_can_be_tried_again(site, tmp_path):
    site.publish()
    u, said, opened, process = make(site, tmp_path)
    for _ in range(3):
        u.request()
    process.end(1)
    assert wait_for(lambda: said[-1] == FAILED)
    assert not marker(site).exists() and not (tmp_path / "inst" / "extracted").exists()
    assert (tmp_path / "inst" / NAME).exists()
    u.request()
    assert len(opened) == 2


@posix
def test_a_grillo_the_script_is_closing_leaves_the_outcome_to_the_next_start(site, tmp_path):
    site.publish()
    stopped = threading.Event()
    u, said, opened, process = make(site, tmp_path, stopped=stopped)
    for _ in range(3):
        u.request()
    stopped.set()
    process.end(1)
    watched()
    assert said[-1] == FINAL and marker(site).exists()
    u2, said2, *_ = make(site, tmp_path)   # the Grillo that starts afterwards, still the old version
    u2._after_mac_install()
    assert said2 == [FAILED] and not marker(site).exists()
    assert not (tmp_path / "inst" / "extracted").exists() and (tmp_path / "inst" / NAME).exists()
    u2._after_mac_install()
    assert said2 == [FAILED]   # once


def test_after_a_good_install_nothing_is_left_and_nothing_is_said(site, tmp_path):
    folder = tmp_path / "inst"
    (folder / "extracted" / "python").mkdir(parents=True)
    for name in (NAME, NAME + ".parte", "Grillo-mac-arm64-9.1.0.tar.gz"):
        (folder / name).write_bytes(b"x")
    aggiorna._write(marker(site), {"versione": VERSION})
    u, said, *_ = make(site, tmp_path, version=VERSION)
    u._after_mac_install()
    assert said == [] and not marker(site).exists()
    assert [f.name for f in folder.iterdir()] == ["Grillo-mac-arm64-9.1.0.tar.gz"]   # a newer one stays


@posix
def test_while_the_script_still_runs_nothing_is_touched(site, tmp_path):
    import fcntl

    folder = tmp_path / "inst"
    (folder / "extracted").mkdir(parents=True)
    aggiorna._write(marker(site), {"versione": VERSION})
    with open(site.root / "install.lock", "w") as lock:   # as lockf(1) in the script
        fcntl.flock(lock, fcntl.LOCK_EX)
        u, said, *_ = make(site, tmp_path)
        u._after_mac_install()
        assert said == [] and marker(site).exists() and (folder / "extracted").exists()
    u._after_mac_install()   # a lock file left by a script that was killed does not count
    assert said == [FAILED] and not (folder / "extracted").exists()


def test_the_loop_says_a_failed_install_at_the_start(site, tmp_path):
    aggiorna._write(marker(site), {"versione": VERSION})
    stopped = threading.Event()
    u, said, *_ = make(site, tmp_path, stopped=stopped, mode=lambda: "off")
    stopped.set()
    u.loop()
    assert said == [FAILED]


def test_outside_the_app_nothing_of_this_happens(site, tmp_path, monkeypatch):
    monkeypatch.setattr(app_install, "sys", SimpleNamespace(platform="win32"))
    aggiorna._write(marker(site), {"versione": VERSION})
    u, said, *_ = make(site, tmp_path)
    u._after_mac_install()
    assert said == [] and marker(site).exists()


@posix
def test_the_assistant_at_work_puts_off_the_install(site, tmp_path, monkeypatch):
    site.publish()
    busy = [False]
    u, said, opened, process = make(site, tmp_path, busy=lambda: busy[0])
    u.request()
    u.request()
    busy[0] = True
    u.request()
    assert opened == [] and said[-1] == "The assistant is working: try again in a moment."
    assert not (tmp_path / "inst" / "extracted").exists()
    # busy during the seconds of the sentence
    busy[0] = False
    say = u.say
    u.say = lambda text: (say(text), busy.__setitem__(0, text == FINAL))
    u.request()
    assert opened == [] and said[-1] == "The assistant is working: try again in a moment."
    assert not (tmp_path / "inst" / "extracted").exists() and not marker(site).exists()


@posix
def test_a_script_that_cannot_start(site, tmp_path):
    site.publish()

    def cannot(path):
        raise OSError("no bash")

    u, said, *_ = make(site, tmp_path, open_installer=cannot)
    for _ in range(3):
        u.request()
    assert said[-1] == "I could not open the installer." and not marker(site).exists()
    assert not (tmp_path / "inst" / "extracted").exists()


def test_the_daily_notice_offers_the_key(site, tmp_path):
    site.publish()
    u, said, opened, process = make(site, tmp_path)
    u.check_and_announce()
    assert said == [f"Grillo {VERSION} is available. It needs the full installer: press Grillo plus U if you want to "
                    "download it."]


@posix
def test_the_daily_notice_is_not_said_while_the_script_installs(site, tmp_path):
    site.publish()
    u, said, opened, process = make(site, tmp_path)
    for _ in range(3):
        u.request()
    u.check_and_announce()
    assert said[-1] == FINAL
    process.end(1)   # it failed, with this Grillo still on: the next look may offer it again
    assert wait_for(lambda: said[-1] == FAILED)
    u.check_and_announce()
    assert "is available" in said[-1]


def test_without_a_way_to_install_it_names_the_releases_page(site, tmp_path):
    site.publish()
    u, said, *_ = make(site, tmp_path, open_installer=None)
    u.request()
    assert "releases page" in said[-1] and NAME not in site.asked


def test_the_package_goes_in_the_folder_of_the_updates(site):
    u = updater.Updater(lambda text: None, lambda: False, lambda: None, threading.Event(), lambda: True, site.root)
    assert u.mac_folder == site.root / "aggiornamenti" / "mac-package"


# --- the supervisor ------------------------------------------------------------------------------------------------

def test_the_supervisor_starts_the_script_on_its_own(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(aggiorna, "_root", lambda: tmp_path / "root")
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)) or "process")
    (tmp_path / "root").mkdir()
    fake = SimpleNamespace(restart_environment=lambda: {"HOME": "x"})
    folder = tmp_path / "extracted"
    assert supervisor.Supervisor._open_mac_installer(fake, folder) == "process"
    [(args, kw)] = calls
    assert args == ["/bin/bash", str(folder / "install-grillo.sh"), "--from", str(folder), "--open"]
    assert kw["start_new_session"] is True and kw["stdin"] == subprocess.DEVNULL
    assert kw["stderr"] == subprocess.STDOUT and Path(kw["stdout"].name) == tmp_path / "root" / "logs" / "install.log"
    assert kw["cwd"] == str(tmp_path / "root") and kw["env"] == {"HOME": "x"}


@posix
def test_the_script_runs_in_its_own_session_and_writes_the_log(tmp_path, monkeypatch):
    """A stand-in for the script, really run: what it says goes after what the log had."""
    monkeypatch.setattr(aggiorna, "_root", lambda: tmp_path)
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs" / "install.log").write_text("before\n")
    folder = tmp_path / "extracted"
    folder.mkdir()
    (folder / "install-grillo.sh").write_text('echo "$@"; echo oops >&2; read x || echo no-input\n'
                                              f'{sys.executable} -c "import os; print(os.getsid(0))"\n')
    fake = SimpleNamespace(restart_environment=lambda: dict(os.environ))
    process = supervisor.Supervisor._open_mac_installer(fake, folder)
    assert process.wait(30) == 0
    lines = (tmp_path / "logs" / "install.log").read_text().splitlines()
    assert lines[:4] == ["before", f"--from {folder} --open", "oops", "no-input"]
    assert int(lines[4]) == process.pid != os.getsid(0)


def test_a_script_still_running_at_the_start_is_looked_at_again(site, tmp_path, monkeypatch):
    """The script opens the new Grillo just before it ends: the files it used must not wait for the start after."""
    answers = [True]
    monkeypatch.setattr(app_install, "installing", lambda root=None: answers.pop() if answers else False)
    monkeypatch.setattr(updater, "SUCCESS_AFTER", 0.01)
    folder = tmp_path / "inst"
    (folder / "extracted").mkdir(parents=True)
    aggiorna._write(marker(site), {"versione": VERSION})
    stopped = threading.Event()
    u, said, *_ = make(site, tmp_path, version=VERSION, stopped=stopped, mode=lambda: "off")
    loop = threading.Thread(target=u.loop, daemon=True)
    loop.start()
    try:
        assert wait_for(lambda: not marker(site).exists())
        assert not (folder / "extracted").exists() and said == []
    finally:
        stopped.set()
        loop.join(10)


# --- the clean-up never meets an install under way ----------------------------------------------------------------

@posix
@pytest.mark.parametrize("moment", ["during the sentence", "between the marker and the script"])
def test_the_later_look_at_an_install_leaves_the_one_under_way(site, tmp_path, moment):
    """loop() looks again after two minutes: a Grillo plus U pressed at the start may be installing just then."""
    site.publish()
    u, said, opened, process = make(site, tmp_path)
    u.request()
    u.request()
    seen = []

    def look():
        u._check_mac_install()
        seen.append(((tmp_path / "inst" / "extracted" / "install-grillo.sh").is_file(), FAILED in said))

    if moment == "during the sentence":
        say = u.say
        u.say = lambda text: (say(text), look() if text == FINAL else None)
    else:
        start = u.open_installer
        u.open_installer = lambda path: (look(), start(path))[1]
    u.request()
    assert seen == [(True, False)]
    [(folder, _)] = opened
    assert (folder / "install-grillo.sh").is_file() and marker(site).exists()
    process.end(0)


@posix
def test_the_end_of_an_old_script_does_not_remove_the_files_of_the_next(site, tmp_path):
    site.publish()
    u, said, opened, first = make(site, tmp_path)
    for _ in range(3):
        u.request()
    second = Process()
    u._opened = second   # another install started meanwhile
    (tmp_path / "inst" / "extracted" / "of-the-second").write_text("x")
    first.end(1)
    watched()
    assert (tmp_path / "inst" / "extracted" / "of-the-second").exists() and said[-1] == FINAL
    second.end(0)


# --- the assistant starts nothing new while the script is at work ---------------------------------------------------

@posix
def test_the_assistant_is_held_from_the_sentence_until_the_script_ends(site, tmp_path):
    site.publish()
    held, seen = [], []
    u, said, opened, process = make(site, tmp_path, hold_assistant=held.append)
    say = u.say
    u.say = lambda text: (seen.append(list(held)) if text == FINAL else None, say(text))
    for _ in range(3):
        u.request()
    assert seen == [[True]] and held == [True]
    process.end(1)
    assert wait_for(lambda: held == [True, False])


@posix
def test_the_assistant_is_let_go_when_the_script_does_not_start(site, tmp_path):
    site.publish()

    def cannot(path):
        raise OSError("no bash")

    held = []
    u, said, *_ = make(site, tmp_path, open_installer=cannot, hold_assistant=held.append)
    for _ in range(3):
        u.request()
    assert held == [True, False]


def test_the_supervisor_tells_the_assistant_also_a_new_one(monkeypatch):
    sent = []
    s = supervisor.Supervisor.__new__(supervisor.Supervisor)
    s.hub = SimpleNamespace(send=lambda who, msg: sent.append((who, msg)))
    s.children, s.busy, s.pid = {}, False, lambda: {}
    s._message("assistente", {"t": "collegato"}, b"")
    assert [m["t"] for _, m in sent] == ["pid"]   # nothing to hold
    s._hold_assistant(True)
    assert sent[-1] == ("assistente", {"t": "installazione", "v": True})
    sent.clear()
    s._message("assistente", {"t": "collegato"}, b"")
    assert ("assistente", {"t": "installazione", "v": True}) in sent
    s._hold_assistant(False)
    assert sent[-1] == ("assistente", {"t": "installazione", "v": False})


def test_while_installing_the_assistant_refuses_new_work():
    from grillo.__main__ import Grillo

    i18n.set_language("en")
    try:
        done, noticed = [], []
        g = Grillo.__new__(Grillo)
        g.installing = True
        g._notice = noticed.append
        g._press_for_conversation = lambda: done.append("conversation") or False
        g._start_listening = lambda: done.append("listen")
        g._stop_listening = lambda: done.append("stop")
        g.speaker = SimpleNamespace(stop=lambda: done.append("silence"))
        g._phase, g._awaiting_confirm = "idle", False
        for ev in ({"t": "talk", "s": "down"}, {"t": "typed", "msg": "x"}, {"t": "nuova"}):
            g.handle(ev)
        assert done == []
        assert noticed == ["Grillo is installing an update: try again when it has opened again."] * 3
        g.handle({"t": "cancel"})   # what stops things still works
        g.handle({"t": "talk", "s": "up"})
        assert done == ["silence", "stop"]
        g.installing = False
        g.handle({"t": "talk", "s": "down"})
        assert done[-2:] == ["conversation", "listen"]
    finally:
        i18n.set_language("it")


# --- the package's libraries and the disk -----------------------------------------------------------------------------

@pytest.mark.parametrize("base_mac", [1, "x", None])
def test_a_package_with_older_libraries_than_the_code_asks_is_refused(site, base_mac):
    site.publish(base_mac=base_mac)   # the code's manifest asks 2
    assert site.package() is None


def test_a_package_with_newer_libraries_is_taken(site):
    site.publish(base_mac=3)
    assert site.package() is not None


def test_a_disk_that_fills_while_extracting_is_said_as_such(site, tmp_path, monkeypatch):
    p, folder = downloaded(site, tmp_path, package())

    def full(*args, **kwargs):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(aggiorna.tarfile.TarFile, "extractall", full)
    with pytest.raises(aggiorna.ErroreAggiornamento, match="room on the disk to install"):
        aggiorna.extract_mac_package(p, folder)
    assert (folder / NAME).exists() and not (folder / "extracted").exists()


@pytest.mark.parametrize("before_it_is_ready", [False, True])
def test_the_assistant_takes_the_hold_from_the_channel(monkeypatch, before_it_is_ready):
    from grillo import assistant, route, stt

    links, seen = [], []
    grillo = SimpleNamespace(brain=SimpleNamespace(cancel=lambda: None), speaker=SimpleNamespace(stop=lambda: None),
                             close_conversation=lambda: False)

    class Link:
        def __init__(self, name, callback, on_closed=None):
            self.callback = callback
            links.append(self)
            if before_it_is_ready:
                callback({"t": "installazione", "v": True}, b"")

        def send(self, *a, **k):
            pass

        ask = reply = send

    def ready():   # the last thing the start does: the assistant is there
        link = links[0]
        seen.append(grillo.installing)
        link.callback({"t": "installazione", "v": False}, b"")
        seen.append(grillo.installing)
        link.callback({"t": "installazione", "v": True}, b"")
        seen.append(grillo.installing)
        link.callback({"t": "esci"}, b"")

    monkeypatch.setattr(assistant.platform, "MAC", False)
    monkeypatch.setattr(assistant, "Link", Link)
    monkeypatch.setattr(stt, "whisper_missing", lambda: False)
    monkeypatch.setattr(route, "prepare", ready)
    monkeypatch.setattr(assistant.settings, "read", lambda key: False if key != "decider.engine" else "cloud")
    monkeypatch.setattr(assistant, "Pronunciation", lambda: SimpleNamespace(load=lambda: None))
    assistant.main(lambda **kw: grillo)
    assert seen == [before_it_is_ready, False, True]
