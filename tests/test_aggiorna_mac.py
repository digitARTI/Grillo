# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The check for updates on a Mac installed as an app: `base` does not count, `base_mac` does. And everywhere else
nothing changes, with or without the new key in the manifest. A fake release on a local server, signed with a key
made here; the app's root is a folder of the test."""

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


def test_in_the_app_the_first_failure_restarts_and_the_second_closes_for_good(tmp_path, monkeypatch):
    i18n.set_language("en")
    try:
        closed = []
        u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
        _on_trial(tmp_path)
        u.fail()
        assert relaunched == [1] and closed == [] and "I am restarting" in said[-1]
        # the restart could not put the old version back (the trial is still there, marked): the same version fails again
        u.fail()
        assert relaunched == [1] and closed == [1]
        assert said[-1] == ("The update does not work and I could not put the previous version back. I am closing "
                            "Grillo: install it again.")
        assert aggiorna.marked_failed(tmp_path)   # the next start by hand still tries to go back
    finally:
        i18n.set_language("it")


def test_in_the_app_a_grillo_already_closing_is_not_closed_again(tmp_path, monkeypatch):
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    _on_trial(tmp_path, fallita=True)
    u.stopped.set()
    u.fail()
    assert closed == [] and relaunched == []


def test_elsewhere_a_second_failure_restarts_as_before(tmp_path, monkeypatch):
    u, said, relaunched = _failing(tmp_path, monkeypatch, None)   # Windows, and Grillo from the source
    _on_trial(tmp_path, fallita=True)
    u.fail()
    assert relaunched == [1]
    assert said == [i18n._("The update does not work: I am going back to the previous version. I am restarting.")]


def test_nothing_on_trial_nothing_happens(tmp_path, monkeypatch):
    closed = []
    u, said, relaunched = _failing(tmp_path, monkeypatch, lambda: closed.append(1))
    u.fail()
    assert said == [] and relaunched == [] and closed == []
