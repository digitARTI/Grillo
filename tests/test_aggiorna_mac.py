# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The check for updates on a Mac installed as an app: `base` does not count, `base_mac` does. And everywhere else
nothing changes, with or without the new key in the manifest. A fake release on a local server, signed with a key
made here; the app's root is a folder of the test."""

import errno
import importlib.util
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

signing = pytest.importorskip("nacl.signing")

from grillo import aggiorna, i18n, updater  # noqa: E402
from grillo.mac import app_install  # noqa: E402

pytestmark = pytest.mark.usefixtures("no_thread_left")

ROOT = Path(__file__).resolve().parent.parent
VERSION = "9.0.0"
MISSING = object()


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The release. .publish(base, base_mac) signs and serves its manifest; .asked is what the server was asked.
    .root is where Grillo believes it is installed: .mark(base_mac) makes it a Mac installed as an app."""
    i18n.set_language("en")
    key = signing.SigningKey.generate()
    s = SimpleNamespace(files={}, asked=[], key=key, keys=(key.verify_key.encode().hex(),), root=tmp_path / "root")
    s.root.mkdir()
    monkeypatch.setattr(aggiorna, "_root", lambda: s.root)

    def system(platform):
        # Only for who looks for the mark: the whole of Python told it is another system would break the network
        monkeypatch.setattr(app_install, "sys", SimpleNamespace(platform=platform))

    def publish(base=4, base_mac=MISSING, **more):
        manifest = {"versione": VERSION, "base": base, "pacchetti_minimi": {}, "file": f"grillo-{VERSION}.zip",
                    "sha256": "0" * 64, "dimensione": 1, "note": "", **more}
        if base_mac is not MISSING:
            manifest["base_mac"] = base_mac
        data = json.dumps(manifest).encode()
        s.files.update({f"grillo-{VERSION}.json": data, f"grillo-{VERSION}.json.sig": key.sign(data).signature,
                        f"grillo-{VERSION}.zip": b"x"})
        return data

    def mark(base_mac=1, platform="darwin"):
        system(platform)
        (s.root / "mac-app.json").write_text(json.dumps({"base_mac": base_mac, "arch": "arm64", "app_mac": 1}),
                                             encoding="utf-8")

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
    s.publish, s.mark, s.system = publish, mark, system
    s.check = lambda base=4: aggiorna.check(s.source, s.keys, base, "0.2.18")
    yield s
    server.shutdown()
    i18n.set_language("it")


# --- a Mac installed as an app --------------------------------------------------------------------------------

def test_app_without_base_mac_in_the_manifest_takes_the_code(site):
    site.mark()
    site.publish()
    r = site.check()
    assert isinstance(r, aggiorna.Available) and r.version == VERSION
    assert aggiorna.last_outcome == "ok"


def test_app_ignores_a_higher_base(site):
    site.mark()
    site.publish(base=6, base_mac=1)
    assert isinstance(site.check(), aggiorna.Available)


def test_app_ignores_a_lower_base(site):
    site.mark()
    site.publish(base=3, base_mac=1)
    assert isinstance(site.check(), aggiorna.Available)


def test_app_with_a_higher_base_mac_needs_the_whole_package(site):
    site.mark(base_mac=1)
    site.publish(base=4, base_mac=2)
    r = site.check()
    assert isinstance(r, aggiorna.NeedsInstaller) and VERSION in r
    assert r.mac_package is None and r.installer is None
    assert aggiorna.last_outcome == "ok"
    assert not [n for n in site.asked if "installer" in n]   # the Windows installer is not looked for


def test_app_with_the_same_base_mac_takes_the_code(site):
    site.mark(base_mac=2)
    site.publish(base=6, base_mac=2)
    assert isinstance(site.check(), aggiorna.Available)


def test_app_with_a_mark_without_base_mac_counts_as_one(site):
    site.mark()
    (site.root / "mac-app.json").write_text('{"arch": "arm64", "base_mac": "x"}', encoding="utf-8")
    site.publish(base_mac=1)
    assert isinstance(site.check(), aggiorna.Available)
    site.publish(base_mac=2)
    assert isinstance(site.check(), aggiorna.NeedsInstaller)


def test_app_does_not_take_the_minimum_packages_of_windows(site):
    site.mark()
    site.publish(base_mac=1, pacchetti_minimi={"a-library-nobody-has": "1.0"})
    assert isinstance(site.check(), aggiorna.Available)


def test_app_still_refuses_a_wrong_signature(site):
    site.mark()
    site.publish(base_mac=1)
    site.files[f"grillo-{VERSION}.json.sig"] = signing.SigningKey.generate().sign(
        site.files[f"grillo-{VERSION}.json"]).signature
    assert site.check() is None and aggiorna.last_outcome == "errore"


# --- Windows, and Grillo from the source: as before -------------------------------------------------------------

@pytest.mark.parametrize("platform", ["win32", "darwin"])
@pytest.mark.parametrize("base_mac", [MISSING, 1, 2])
def test_without_the_mark_the_same_base_takes_the_code(site, platform, base_mac):
    site.system(platform)
    site.publish(base=4, base_mac=base_mac)
    r = site.check()
    assert isinstance(r, aggiorna.Available) and r.base == 4


@pytest.mark.parametrize("platform", ["win32", "darwin"])
@pytest.mark.parametrize("base_mac", [MISSING, 1, 2])
def test_without_the_mark_a_higher_base_needs_the_installer(site, platform, base_mac):
    site.system(platform)
    site.publish(base=6, base_mac=base_mac)
    r = site.check()
    assert isinstance(r, aggiorna.NeedsInstaller) and r.installer is None and r.mac_package is None


@pytest.mark.parametrize("base_mac", [MISSING, 1])
def test_without_the_mark_a_lower_base_is_nothing(site, base_mac):
    site.system("win32")
    site.publish(base=3, base_mac=base_mac)
    assert site.check() is None and aggiorna.last_outcome == "aggiornato"


def test_without_the_mark_the_minimum_packages_still_count(site):
    site.system("win32")
    site.publish(base=4, base_mac=1, pacchetti_minimi={"a-library-nobody-has": "1.0"})
    assert isinstance(site.check(), aggiorna.NeedsInstaller)


def test_on_windows_the_mark_of_a_mac_counts_for_nothing(site):
    site.mark(platform="win32")
    site.publish(base=6, base_mac=1)
    assert isinstance(site.check(), aggiorna.NeedsInstaller)


# --- the versions already installed ignore the new key ----------------------------------------------------------

def test_a_manifest_with_the_new_key_is_verified_as_before(site):
    data = site.publish(base=4, base_mac=3)
    man = aggiorna.verify_manifest(data, site.key.sign(data).signature, site.keys)
    assert man["base_mac"] == 3
    assert (man["versione"], man["base"], man["pacchetti_minimi"], man["dimensione"]) == (VERSION, 4, {}, 1)


@pytest.mark.parametrize("tag", ["v0.2.17", "v0.2.3"])
def test_the_code_of_an_installed_version_takes_a_manifest_with_the_new_key(site, tmp_path, tag):
    """aggiorna.py as it was released, loaded from git: its check() gives the same answer with and without base_mac."""
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "show", f"{tag}:grillo/aggiorna.py"], capture_output=True)
    except OSError:
        pytest.skip("needs git")
    if r.returncode:
        pytest.skip(f"needs the tag {tag}")
    old = tmp_path / "old" / "grillo" / "aggiorna.py"
    old.parent.mkdir(parents=True)
    old.write_bytes(r.stdout)
    spec = importlib.util.spec_from_file_location("grillo_aggiorna_old", old)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module._current_version = lambda: ("0.2.3", 4)   # loaded by path: there is no package to read it from
    source = module.Source(site.source.api, site.source.allowed, https=False)
    answers = []
    for base_mac in (MISSING, 7):
        site.publish(base=4, base_mac=base_mac)
        r = module.check(source, site.keys, 4, "0.2.3")
        answers.append((type(r).__name__, r.version, r.base, r.sha256, r.size))
    assert answers[0] == answers[1] == ("Available", VERSION, 4, "0" * 64, 1)


# --- a version that does not work and cannot be taken away: no round of restarts -------------------------------------

def _on_trial(root, **more):
    (root / "grillo.vecchia").mkdir(parents=True, exist_ok=True)
    aggiorna._write(root / "aggiornamenti" / "in_prova.json", {"versione": "9.0.0", "avvii": 1, **more})


def _failing(tmp_path, monkeypatch, give_up):
    monkeypatch.setattr(updater, "RESTART_WAIT", 0.0)
    said, relaunched = [], []
    u = updater.Updater(said.append, lambda: False, lambda: relaunched.append(1), threading.Event(), lambda: False,
                        tmp_path, give_up=give_up)
    return u, said, relaunched


def test_marked_failed_reads_the_trial(tmp_path):
    assert not aggiorna.marked_failed(tmp_path)
    _on_trial(tmp_path)
    assert not aggiorna.marked_failed(tmp_path)
    assert aggiorna.mark_failed(tmp_path) and aggiorna.marked_failed(tmp_path)
    (tmp_path / "aggiornamenti" / "in_prova.json").write_text("[1]")
    assert not aggiorna.marked_failed(tmp_path)


GOING_BACK = "The update does not work: I am going back to the previous version. I am restarting."
NOT_BACK = ("The update does not work and I could not put the previous version back. If the disk is full, free some space "
            "and open Grillo again; otherwise install it again. I am closing Grillo.")


@pytest.fixture
def english():
    i18n.set_language("en")
    yield
    i18n.set_language("it")


def test_in_the_app_a_failure_restarts_and_the_same_failure_at_the_next_start_closes_for_good(tmp_path, monkeypatch,
                                                                                               english):
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    _on_trial(tmp_path)
    u.fail()
    assert (said, relaunched, closed) == ([GOING_BACK], [1], [])
    # The next start: the restart could not put the old version back (the trial is still there, marked), and the same
    # version fails again. A new Grillo, so a new Updater.
    u2, said2, relaunched2 = _failing(tmp_path, monkeypatch, lambda: closed.append(2))
    u2.fail()
    assert (said2, relaunched2, closed) == ([NOT_BACK], [], [2])
    assert aggiorna.marked_failed(tmp_path)   # the next start by hand still tries to go back


@pytest.mark.parametrize("give_up", [True, False], ids=["app", "elsewhere"])
def test_two_processes_giving_up_together_are_one_failure(tmp_path, monkeypatch, english, give_up):
    """The reader and the interface give up within the wait of the sentence: fail() runs on two threads. The second
    finds the mark the first has just written, which says nothing about a rollback that was not tried yet."""
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, (lambda: closed.append(1)) if give_up else None)
    monkeypatch.setattr(updater, "RESTART_WAIT", 0.3)
    _on_trial(tmp_path)
    for _ in range(20):
        said.clear(), relaunched.clear()
        u._failing = False
        (tmp_path / "aggiornamenti" / "in_prova.json").write_text('{"versione": "9.0.0", "avvii": 1}')
        gate = threading.Barrier(2)

        def one():
            gate.wait(5)
            u.fail()

        threads = [threading.Thread(target=one) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        assert (said, relaunched, closed) == ([GOING_BACK], [1], [])


def test_a_later_failure_in_the_same_grillo_does_nothing(tmp_path, monkeypatch, english):
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    _on_trial(tmp_path)
    u.fail()
    u.fail()
    assert (said, relaunched, closed) == ([GOING_BACK], [1], [])


def test_in_the_app_a_rollback_asked_from_the_menu_is_not_a_failed_rollback(tmp_path, monkeypatch, english):
    """back() writes the mark before its wait: a process that gives up meanwhile must not hear that the previous
    version could not be put back. Nothing has been tried yet."""
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    _on_trial(tmp_path)
    assert aggiorna.ask_rollback(tmp_path) and aggiorna.marked_failed(tmp_path)   # what back() does first
    u.fail()
    assert said == [GOING_BACK] and closed == []


def test_in_the_app_a_rollback_from_the_menu_that_did_not_happen_counts_at_the_next_start(tmp_path, monkeypatch,
                                                                                         english):
    _on_trial(tmp_path)
    assert aggiorna.ask_rollback(tmp_path)
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))   # the Grillo that started after it
    u.fail()
    assert (said, relaunched, closed) == ([NOT_BACK], [], [1])


def test_in_the_app_with_a_full_disk_opening_grillo_again_goes_back(tmp_path, monkeypatch, english):
    """What the sentence promises: once there is space, the start by hand puts the previous version back. Installing
    again, which the sentence used to ask for first, needs even more space."""
    for name, text in (("grillo", "new"), ("grillo.vecchia", "old")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "mark").write_text(text, encoding="utf-8")
    _on_trial(tmp_path, fallita=True)
    full = [True]
    rename = aggiorna._rename

    def renamed(since, a):
        if full[0]:
            raise OSError(errno.ENOSPC, "No space left on device")
        rename(since, a)

    monkeypatch.setattr(aggiorna, "_rename", renamed)
    aggiorna.all_avvio(tmp_path)
    assert (tmp_path / "grillo" / "mark").read_text(encoding="utf-8") == "new"
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    u.fail()
    assert (said, relaunched, closed) == ([NOT_BACK], [], [1])
    assert said[0].index("free some space and open Grillo again") < said[0].index("install it again")
    full[0] = False
    aggiorna.all_avvio(tmp_path)
    assert (tmp_path / "grillo" / "mark").read_text(encoding="utf-8") == "old"


def test_in_the_app_a_grillo_already_closing_is_not_closed_again(tmp_path, monkeypatch):
    closed = []
    _on_trial(tmp_path, fallita=True)
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    u.stopped.set()
    u.fail()
    assert closed == [] and relaunched == []


def test_elsewhere_a_failure_marked_before_the_start_does_not_restart_for_ever(tmp_path, monkeypatch, english):
    _on_trial(tmp_path, fallita=True)
    u, said, relaunched = _failing(tmp_path, monkeypatch, None)   # Windows, and Grillo from the source
    u.fail()
    assert relaunched == [] and len(said) == 1 and said[0].startswith("I could not go back to the previous version.")


def test_nothing_on_trial_does_not_use_up_the_one_failure(tmp_path, monkeypatch, english):
    u, said, relaunched = _failing(tmp_path, monkeypatch, None)
    u.fail()
    assert said == [] and not u._failing
    _on_trial(tmp_path)
    u.fail()
    assert (said, relaunched) == ([GOING_BACK], [1])


def test_nothing_on_trial_nothing_happens(tmp_path, monkeypatch):
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    u.fail()
    assert said == [] and relaunched == [] and closed == []
