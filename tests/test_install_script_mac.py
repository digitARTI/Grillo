# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""install-grillo.sh, run for real with /bin/bash in a temporary home: a small fake package signed with a temporary
certificate, a release in a folder (or on a local server), and fake Grillos that hold the locks.

Nothing here touches the real home, /Applications or ~/Applications: HOME, GRILLO_APPS and TMPDIR are in the test's
folder. The script sets its own PATH, so the tests run a copy of it whose PATH starts with a folder of stubs: open,
say, osascript, tccutil, defaults, uname, sysctl, sw_vers and id never reach the real ones (the script calls them by
name only, which test_the_script_reaches_nothing_by_its_full_path keeps so)."""

import contextlib
import http.server
import json
import os
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "install-grillo.sh"
sys.path.insert(0, str(ROOT / "tools"))

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="install-grillo.sh runs on macOS only")

VERSION = "0.2.18"
WAIT = 120
KEY_BLOCK = re.compile(r"# BEGIN GRILLO KEY\n.*?# END GRILLO KEY\n", re.DOTALL)
PATH_LINE = "PATH='/usr/bin:/bin:/usr/sbin:/sbin'"
KILL_POINT = ': # after-rename "$item"'
FAIL_AT_GRILLO = '[ "$item" != grillo ] || cannot_write'  # in its place: the swap fails halfway
FIXED = ["python", "grillo", "grillo.vecchia", "grillo.guasta", "avvio.py", "mac-app.json", "LICENSE", "THIRD_PARTY.md", "licenses",
         "nativo", "aggiornamenti", "app.lock"]

# A fake Grillo: takes the lock as the launcher and instance.py do (flock), writes a PID in it and waits. "exit" ends
# on SIGTERM, "stay" ignores it; a third argument is the PID written instead of its own.
HOLDER = r"""
import fcntl, os, signal, sys, time
path, mode, log = sys.argv[1:4]
f = open(path, "a")
fcntl.flock(f, fcntl.LOCK_EX)
f.truncate(0)
f.write((sys.argv[4] if len(sys.argv) > 4 else str(os.getpid())) + "\n")
f.flush()

late = []   # "late": it closes some seconds after SIGTERM

def term(number, frame):
    with open(log, "a") as out:
        out.write("term\n")
    if mode == "exit":
        sys.exit(0)
    if mode == "late":
        late.append(time.monotonic() + 5)

signal.signal(signal.SIGTERM, term)
open(log + ".ready", "w").close()
end = time.monotonic() + 90
while time.monotonic() < end and not (late and time.monotonic() > late[0]):
    time.sleep(0.05)
"""


# What the stub of open starts: the launcher of the app, which takes app.lock, writes its PID there and stays.
LAUNCHER = r"""
import fcntl, os, sys, time
f = open(sys.argv[1], "a")
try:
    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit(0)
f.truncate(0)
f.write(f"{os.getpid()}\n")
f.flush()
with open(sys.argv[2], "a") as out:
    out.write(f"{os.getpid()}\n")
time.sleep(60)
"""


def write(path: Path, data: str | bytes = "", mode: int | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    if mode:
        path.chmod(mode)
    return path


def run(*command) -> None:
    subprocess.run([str(c) for c in command], check=True, capture_output=True, timeout=WAIT)


def wait_until(condition, timeout: float = 30.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.05)
    return False


def locked(path: Path) -> bool:
    import fcntl

    try:
        f = open(path)
    except FileNotFoundError:
        return False
    with f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


@pytest.fixture(scope="module")
def signing(tmp_path_factory):
    """A temporary certificate and Grillo.app signed with it, versions 1, 2 and 3, and one signed ad hoc. The
    certificate's keychain is deleted at the end and the search list must be as before."""
    import create_mac_app
    import generate_mac_certificate

    def search_list():
        return create_mac_app.search_list()

    before = search_list()
    base = tmp_path_factory.mktemp("signing")
    folder = base / "mac"
    keychain = folder / "grillo-mac.keychain-db"
    try:
        sha1 = generate_mac_certificate.generate(folder)
        template = base / "template" / "Grillo.app"
        create_mac_app.assemble(template)
        apps = {}
        for name, version, identity in (("1", "1", sha1), ("2", "2", sha1), ("3", "3", sha1), ("adhoc", "1", None)):
            app = base / name / "Grillo.app"
            shutil.copytree(template, app)
            plist = app / "Contents" / "Info.plist"
            info = plistlib.loads(plist.read_bytes())
            info["CFBundleVersion"] = version
            plist.write_bytes(plistlib.dumps(info))
            create_mac_app.sign(app, identity, keychain if identity else None)
            apps[name] = app
        yield {"key": folder / "grillo-mac.pem", "public": (folder / "grillo-mac.pub.pem").read_text(),
               "sha1": sha1, "apps": apps}
    finally:
        if keychain.exists():
            subprocess.run(["/usr/bin/security", "delete-keychain", str(keychain)], capture_output=True, timeout=WAIT)
        assert search_list() == before


class Mac:
    """A temporary home, a folder of releases and a copy of the script that trusts the temporary certificate."""

    def __init__(self, base: Path, signing: dict):
        self.base, self.signing = base, signing
        self.home = base / "home"
        self.apps = base / "apps"
        self.releases = base / "releases"
        self.tmp = base / "tmp"
        self.stubs = base / "stubs"
        self.calls = base / "calls.log"
        for folder in (self.home, self.tmp, self.stubs, self.releases):
            folder.mkdir(parents=True)
        self.root = self.home / "Library" / "Application Support" / "Grillo"
        self.support = self.root.parent
        self.url = self.releases.as_uri()
        self.processes: list[subprocess.Popen] = []
        self.packages = 0
        self.may_speak = False   # only the tests of the sentences the script speaks (the stub of say) allow it
        for name in ("say", "osascript", "tccutil"):
            self.stub(name, f'echo "{name} $*" >> "{self.calls}"')
        self.launched = base / "launched.pids"
        self.opens()
        self.language("en-US")
        self.machine("arm64", "15.5")
        self.stub("id", 'exec /usr/bin/id "$@"')

    def stub(self, name: str, body: str) -> None:
        write(self.stubs / name, f"#!/bin/sh\n{body}\n", 0o755)

    def opens(self, refused: int = 0, silent: int = 0) -> None:
        """The stub of open: it refuses the first `refused` times, then says yes `silent` times with no launcher
        coming up, then starts a launcher as macOS does."""
        nth = f'$(grep -c "^open " "{self.calls}")'
        launcher = self.stubs / "launcher.py"
        write(launcher, LAUNCHER)
        self.stub("open", f'echo "open $*" >> "{self.calls}"\n'
                          f'[ "{nth}" -gt {refused} ] || exit 1\n'
                          f'[ "{nth}" -gt {refused + silent} ] || exit 0\n'
                          f'[ -d "{self.root}" ] || exit 0\n'
                          f'"{sys.executable}" "{launcher}" "{self.root / "app.lock"}" "{self.launched}" '
                          '</dev/null >/dev/null 2>&1 &')

    def language(self, first: str) -> None:
        self.stub("defaults", f"printf '(\\n    \"{first}\",\\n    \"en-GB\"\\n)\\n'")

    def machine(self, arch: str, macos: str) -> None:
        self.stub("uname", f"echo {arch}")
        self.stub("sysctl", f"echo {1 if arch == 'arm64' else 0}")
        self.stub("sw_vers", f"echo {macos}")

    def script(self, *edits, key: bool = True) -> str:
        text = SCRIPT.read_text(encoding="utf-8")
        if key:
            block = (f"# BEGIN GRILLO KEY\nGRILLO_KEY='{self.signing['public'].strip()}'\n"
                     f"GRILLO_CERT='{self.signing['sha1']}'\n# END GRILLO KEY\n")
            text, count = KEY_BLOCK.subn(lambda m: block, text)
            assert count == 1
        for old, new in ((PATH_LINE, f"PATH='{self.stubs}:/usr/bin:/bin:/usr/sbin:/sbin'"), *edits):
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        return text

    def environment(self, **more) -> dict:
        return {"HOME": str(self.home), "TMPDIR": str(self.tmp), "GRILLO_APPS": str(self.apps),
                "GRILLO_INSTALL_URL": self.url, "GRILLO_LAUNCHER_QUIET": "1", "PATH": "/usr/bin:/bin", **more}

    def command(self, args) -> list[str]:
        return ["/bin/bash", "-s", "--", *map(str, args)]  # as `curl ... | bash -s -- ...`

    def run(self, *args, script: str | None = None, shell: str = "") -> subprocess.CompletedProcess:
        command = self.command(args)
        if shell:
            command = ["/bin/bash", "-c", f'{shell}; exec "$@"', "sh", *command]
        return subprocess.run(command, input=script or self.script(), capture_output=True, text=True,
                              env=self.environment(), cwd=self.base, timeout=WAIT)

    def start(self, *args, script: str | None = None) -> subprocess.Popen:
        p = subprocess.Popen(self.command(args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, env=self.environment(), cwd=self.base)
        p.stdin.write(script or self.script())
        p.stdin.close()
        self.processes.append(p)
        return p

    # --- releases -------------------------------------------------------------------------------------------------
    def folder(self, version=VERSION, app="1", base_mac=1, arch="arm64", mark="new") -> Path:
        """What a package holds."""
        self.packages += 1
        out = self.base / "build" / str(self.packages)
        write(out / "python" / "bin" / "python3.12", f"#!/bin/sh\n# {mark}\n", 0o755)
        (out / "python" / "bin" / "python3").symlink_to("python3.12")
        write(out / "python" / "lib" / "mark", mark)
        write(out / "grillo" / "version.py", f'VERSION = "{version}"\n')
        write(out / "grillo" / "mark", mark)
        write(out / "nativo" / "liblouis" / "liblouis.dylib", mark)
        write(out / "avvio.py", f"# {mark}\n")
        write(out / "mac-app.json",
              json.dumps({"base_mac": base_mac, "arch": arch, "app_mac": 1 if app == "adhoc" else int(app)}))
        for name in ("LICENSE", "SOURCE_CODE.txt", "THIRD_PARTY.md", "licenses/library.txt"):
            write(out / name, f"{name} {mark}")
        shutil.copytree(self.signing["apps"][app], out / "Grillo.app", symlinks=True)
        shutil.copyfile(SCRIPT, out / "install-grillo.sh")
        return out

    def release(self, version=VERSION, arch="arm64", key: Path | None = None, extra=None, **content) -> Path:
        """releases/download/vX.Y.Z/: the package and its signature, and releases/latest."""
        folder = content.pop("folder", None) or self.folder(version=version, arch=arch, **content)
        download = self.releases / "download" / f"v{version}"
        download.mkdir(parents=True, exist_ok=True)
        package = download / f"Grillo-mac-{arch}-{version}.tar.gz"
        with tarfile.open(package, "w:gz") as t:
            for item in sorted(folder.iterdir()):
                t.add(item, item.name)
            if extra:
                extra(t)
        run("/usr/bin/openssl", "dgst", "-sha256", "-sign", key or self.signing["key"], "-out", f"{package}.sig",
            package)
        write(self.releases / "latest", f"v{version}\n")
        return package

    # --- what is on the Mac ---------------------------------------------------------------------------------------
    def installed(self, version="0.2.17", app="1", base_mac=1) -> None:
        """An earlier install, with settings, an update folder and a log."""
        folder = self.folder(version=version, app=app, base_mac=base_mac, mark="old")
        self.root.mkdir(parents=True)
        for name in ("python", "grillo", "avvio.py", "mac-app.json"):
            (folder / name).rename(self.root / name)
        self.apps.mkdir(exist_ok=True)
        (folder / "Grillo.app").rename(self.apps / "Grillo.app")
        write(self.root / "settings.json", '{"values": {}}')
        write(self.root / "aggiornamenti" / "stato.json", "{}")
        write(self.root / "logs" / "avvio.log", "line")

    def mark(self, name="python/lib/mark") -> str:
        return (self.root / name).read_text()

    def app_version(self) -> str:
        return plistlib.loads((self.apps / "Grillo.app" / "Contents" / "Info.plist").read_bytes())["CFBundleVersion"]

    def app_inode(self) -> int:
        return (self.apps / "Grillo.app" / "Contents" / "MacOS" / "Grillo").stat().st_ino

    def snapshot(self) -> dict:
        """Every file of the root and of the apps folder, with what it holds."""
        out = {}
        for top in (self.root, self.apps):
            for path in sorted(top.rglob("*")):
                if path.is_file() and path.name != "app.lock":
                    out[path.relative_to(self.base).as_posix()] = path.read_bytes()
        return out

    def leftovers(self) -> list[str]:
        """What an install must not leave: staging folders, temporary folders, half-copied apps, its lock."""
        found = [p.name for p in self.support.glob(".grillo-install.*")] if self.support.is_dir() else []
        found += [p.name for p in self.tmp.iterdir()]
        found += [p.name for p in self.apps.glob(".Grillo.app.*")] if self.apps.is_dir() else []
        found += ["install.lock"] if (self.root / "install.lock").exists() else []
        return found

    def called(self) -> list[str]:
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def grillo(self, lock: str = "app.lock", mode: str = "exit", pid: int | None = None) -> Path:
        """A fake Grillo holding a lock of the root; the file where it says it got SIGTERM."""
        self.root.mkdir(parents=True, exist_ok=True)
        log = self.base / f"holder{len(self.processes)}.log"
        command = [sys.executable, "-c", HOLDER, str(self.root / lock), mode, str(log)]
        p = subprocess.Popen(command + ([str(pid)] if pid else []))
        self.processes.append(p)
        assert wait_until(lambda: Path(f"{log}.ready").exists())
        return log

    def free(self) -> None:
        """Waits for the locks of a script that was killed to be let go."""
        assert wait_until(lambda: not locked(self.root / "app.lock") and not locked(self.root / "install.lock"))

    def close(self) -> None:
        for pid in (self.launched.read_text().split() if self.launched.exists() else []):
            # still ours only if it is the process that holds the file open (the PID may have been used again)
            if subprocess.run(["/usr/sbin/lsof", "-a", "-p", pid, "-t", "--", str(self.root / "app.lock")],
                              capture_output=True).returncode == 0:
                os.kill(int(pid), signal.SIGTERM)
        for p in self.processes:
            if p.poll() is None:
                p.kill()
                p.wait(10)


@pytest.fixture
def mac(tmp_path, signing):
    m = Mac(tmp_path, signing)
    yield m
    m.close()
    assert not [c for c in m.called() if c.startswith("osascript ") or (c.startswith("say ") and not m.may_speak)]


def said(result: subprocess.CompletedProcess, code: int = 0) -> str:
    assert result.returncode == code, result.stdout + result.stderr
    assert result.stderr == "", result.stderr
    return result.stdout


# --- install ----------------------------------------------------------------------------------------------------

def test_a_clean_install(mac):
    mac.release()
    out = said(mac.run())
    assert mac.mark() == "new" and mac.mark("grillo/mark") == "new"
    assert sorted(p.name for p in mac.root.iterdir()) == ["LICENSE", "THIRD_PARTY.md", "app.lock", "avvio.py",
                                                          "grillo", "licenses", "mac-app.json", "nativo", "python"]
    assert mac.mark("licenses/library.txt") == "licenses/library.txt new"
    assert os.readlink(mac.root / "python" / "bin" / "python3") == "python3.12"
    run("/usr/bin/codesign", "--verify", "--strict", mac.apps / "Grillo.app")
    assert mac.leftovers() == []
    assert mac.called() == []
    assert f"Grillo {VERSION} is installed." in out and "Accessibility" in out
    assert "Downloading from the address in GRILLO_INSTALL_URL" in out
    assert "development" not in out


def test_the_messages_are_plain_lines_in_italian_on_an_italian_mac(mac):
    mac.language("it-IT")
    mac.release()
    out = said(mac.run())
    assert f"Grillo {VERSION} è installato." in out and "Scarico Grillo" in out
    assert "installed" not in out
    for line in out.splitlines():
        assert line.endswith(".") and not re.search(r"[%#=*|<>\[\]{}]", line), line


def test_the_size_is_said_before_the_download(mac):
    folder = mac.folder()
    write(folder / "python" / "lib" / "big", os.urandom(3_000_000))
    mac.release(folder=folder)
    assert "Downloading Grillo, about 3 megabytes." in said(mac.run())


def test_the_latest_release_is_the_one_github_redirects_to(mac):
    mac.release()
    with serve(mac) as url:
        mac.url = url
        said(mac.run())
    assert mac.mark() == "new"


@contextlib.contextmanager
def serve(mac, cut: str = ""):
    """A local server of the releases: releases/latest redirects to releases/tag/vX.Y.Z, as GitHub does. cut: the
    file with this ending is sent only by half."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_HEAD(self):
            self.answer(body=False)

        def do_GET(self):
            self.answer(body=True)

        def answer(self, body):
            if self.path == "/latest":
                self.send_response(302)
                self.send_header("Location", "/tag/" + (mac.releases / "latest").read_text().strip())
                self.end_headers()
                return
            path = mac.releases / self.path.lstrip("/")
            data = b"<html></html>" if self.path.startswith("/tag/") else path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if body:
                self.wfile.write(data[:len(data) // 2] if cut and self.path.endswith(cut) else data)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_from_a_verified_folder_it_installs_and_opens(mac):
    folder = mac.folder()
    mac.url = "file:///nowhere"
    out = said(mac.run("--from", folder, "--open"))
    assert mac.mark() == "new"
    assert mac.called() == [f"open {mac.apps / 'Grillo.app'}"]
    assert "Downloading" not in out and mac.leftovers() == []
    assert (folder / "python").is_dir()  # the folder stays with whoever made it


@pytest.mark.parametrize("failure", ["before closing", "after closing"])
def test_with_open_a_failure_after_grillo_was_closed_opens_it_again(mac, failure):
    """Grillo plus U: the person cannot be left without Grillo. One that was never closed is not opened."""
    mac.installed()
    folder = mac.folder()
    log = mac.grillo()
    before = mac.snapshot()
    if failure == "before closing":
        (folder / "avvio.py").unlink()
        script, code = None, 1
    else:
        script, code = mac.script((KILL_POINT, FAIL_AT_GRILLO)), 1
    said(mac.run("--from", folder, "--open", script=script), code)
    assert mac.snapshot() == before
    if failure == "before closing":
        assert not log.exists() and mac.called() == []
    else:
        assert log.read_text() == "term\n" and mac.called() == [f"open {mac.apps / 'Grillo.app'}"]


def test_without_open_a_failure_opens_nothing(mac):
    mac.installed()
    mac.release()
    mac.grillo()
    said(mac.run(script=mac.script((KILL_POINT, FAIL_AT_GRILLO))), 1)
    assert mac.called() == []


# --- with --open the person ends with Grillo, or hears what to do ---------------------------------------------------

INSTALL_AGAIN = "Open Terminal and run the Grillo install command again."
PUT_BACK_FAILS = ("    local item apps\n", "    return 1\n    local item apps\n")


def opened(mac) -> list[str]:
    return [c for c in mac.called() if c.startswith("open ")]


def spoken(mac) -> list[str]:
    return [c.removeprefix("say ") for c in mac.called() if c.startswith("say ")]


def failing_open(mac, times: int = 99) -> None:
    """open refuses the first times, as Launch Services may just after the app has quit."""
    mac.opens(refused=times)


def test_an_open_that_is_refused_is_tried_again(mac):
    mac.installed()
    failing_open(mac, times=2)
    out = said(mac.run("--from", mac.folder(), "--open", script=mac.script()))
    assert len(opened(mac)) == 3 and spoken(mac) == [] and "could not" not in out


@pytest.mark.parametrize(("language", "text"), [
    ("en-US", "Grillo is installed, but I could not open it. Open Grillo from the Applications folder."),
    ("it-IT", "Grillo è installato, ma non sono riuscito ad aprirlo. Apri Grillo dalla cartella "
              "Applicazioni."),
])
def test_an_open_that_never_works_after_the_install_is_spoken(mac, language, text):
    mac.may_speak = True
    mac.language(language)
    mac.installed()
    failing_open(mac)
    out = said(mac.run("--from", mac.folder(), "--open", script=mac.script(("OPEN_TRIES=10 ", "OPEN_TRIES=3 "))))
    assert len(opened(mac)) == 3 and spoken(mac) == [text] and text in out


QUICK_OPEN = (("OPEN_TRIES=10 ", "OPEN_TRIES=2 "), ("LAUNCH_WAIT=5 ", "LAUNCH_WAIT=1 "))


def test_an_open_that_brings_no_launcher_up_is_tried_again(mac):
    """open may say yes while macOS still counts the old app as running: nothing comes up."""
    mac.installed()
    mac.opens(silent=1)
    out = said(mac.run("--from", mac.folder(), "--open", script=mac.script(*QUICK_OPEN)))
    assert len(opened(mac)) == 2 and spoken(mac) == [] and "could not" not in out


@pytest.mark.parametrize("stale", [False, True])
def test_an_open_that_never_brings_a_launcher_up_is_spoken(mac, stale):
    mac.may_speak = True
    mac.installed()
    if stale:   # the PID of a launcher that is gone: this process, which does not have the file open
        write(mac.root / "app.lock", f"{os.getpid()}\n")
    mac.opens(silent=99)
    said(mac.run("--from", mac.folder(), "--open", script=mac.script(*QUICK_OPEN)))
    assert len(opened(mac)) == 2
    assert spoken(mac) == ["Grillo is installed, but I could not open it. Open Grillo from the "
                           "Applications folder."]


def test_an_open_that_never_works_after_a_failure_is_spoken(mac):
    mac.may_speak = True
    mac.installed()
    mac.grillo()
    failing_open(mac)
    script = mac.script(("OPEN_TRIES=10 ", "OPEN_TRIES=2 "), (KILL_POINT, FAIL_AT_GRILLO))
    said(mac.run("--from", mac.folder(), "--open", script=script), 1)
    assert len(opened(mac)) == 2
    assert spoken(mac) == ["The new Grillo was not installed, and I could not open Grillo again. Open Grillo from the "
                           "Applications folder."]


def test_files_that_could_not_be_put_back_open_nothing_and_it_is_spoken(mac):
    mac.may_speak = True
    mac.installed()
    mac.grillo()
    script = mac.script(PUT_BACK_FAILS, (KILL_POINT, FAIL_AT_GRILLO))
    out = said(mac.run("--from", mac.folder(), "--open", script=script), 1)
    assert "could not put everything back" in out
    assert opened(mac) == [] and len(spoken(mac)) == 1 and INSTALL_AGAIN in spoken(mac)[0]


def test_an_earlier_install_that_cannot_be_undone_opens_nothing_and_it_is_spoken(mac):
    mac.may_speak = True
    mac.installed()
    write(mac.support / ".grillo-install.left" / "swapping", str(mac.apps))
    mac.grillo()
    said(mac.run("--from", mac.folder(), "--open", script=mac.script(PUT_BACK_FAILS)), 1)
    assert opened(mac) == [] and len(spoken(mac)) == 1 and INSTALL_AGAIN in spoken(mac)[0]


def test_without_open_nothing_is_spoken(mac):
    mac.installed()
    mac.grillo()
    said(mac.run("--from", mac.folder(), script=mac.script(PUT_BACK_FAILS, (KILL_POINT, FAIL_AT_GRILLO))), 1)
    assert mac.called() == []


QUICK = (("CLOSE_WAIT=30 ", "CLOSE_WAIT=1 "), ("LATE_WAIT=30 ", "LATE_WAIT=20 "))


def test_a_grillo_that_closes_too_late_is_opened_again(mac):
    mac.installed()
    mac.grillo(mode="late")
    before = mac.snapshot()
    said(mac.run("--from", mac.folder(), "--open", script=mac.script(*QUICK)), 3)
    assert mac.snapshot() == before and len(opened(mac)) == 1 and spoken(mac) == []


def test_a_grillo_that_never_closes_is_spoken(mac):
    mac.may_speak = True
    mac.installed()
    mac.grillo(mode="stay")
    script = mac.script(QUICK[0], ("LATE_WAIT=30 ", "LATE_WAIT=1 "))
    said(mac.run("--from", mac.folder(), "--open", script=script), 3)
    assert opened(mac) == []
    assert spoken(mac) == ["Grillo did not close, so the new version was not installed. If you no longer hear it, open "
                           "Grillo from the Applications folder."]


# --- what is refused --------------------------------------------------------------------------------------------

def nothing_installed(mac) -> None:
    assert not mac.root.exists()
    assert not mac.apps.exists() or list(mac.apps.iterdir()) == []
    assert mac.leftovers() == []
    assert mac.called() == []


def test_a_signature_of_another_key_installs_nothing(mac, tmp_path):
    other = tmp_path / "other.pem"
    run("/usr/bin/openssl", "genrsa", "-out", other, "2048")
    mac.release(key=other)
    assert "signature" in said(mac.run(), 2)
    nothing_installed(mac)


@pytest.mark.parametrize("damage", ["cut", "changed"])
def test_a_package_that_is_not_the_signed_one_installs_nothing(mac, damage):
    package = mac.release()
    data = bytearray(package.read_bytes())
    if damage == "cut":
        data = data[:len(data) // 2]
    else:
        data[len(data) // 2] ^= 1
    package.write_bytes(bytes(data))
    said(mac.run(), 2)
    nothing_installed(mac)


@pytest.mark.parametrize("cut", [".tar.gz", ".sig"])
def test_a_download_cut_in_the_middle_leaves_the_earlier_install(mac, cut):
    mac.installed()
    mac.release()
    before = mac.snapshot()
    with serve(mac, cut=cut) as url:
        mac.url = url
        assert "download did not work" in said(mac.run(), 1)
    assert mac.snapshot() == before and mac.leftovers() == []


def test_a_release_that_is_not_there(mac):
    said(mac.run(), 1)
    nothing_installed(mac)


def test_an_app_not_signed_with_our_certificate_installs_nothing(mac):
    mac.release(app="adhoc")
    said(mac.run(), 2)
    nothing_installed(mac)


@pytest.mark.parametrize("name", ["../outside", "python/../../outside", "/tmp/grillo-outside-test"])
def test_a_package_with_a_path_that_leaves_it_is_refused(mac, name):
    def extra(t):
        info = tarfile.TarInfo(name)
        t.addfile(info)

    mac.release(extra=extra)
    assert "damaged" in said(mac.run(), 1)
    nothing_installed(mac)


@pytest.mark.parametrize("target", ["/etc", "../../..", "missing/../../../x"])
def test_a_package_with_a_link_that_leaves_it_is_refused(mac, target):
    folder = mac.folder()
    (folder / "grillo" / "way-out").symlink_to(target)
    mac.release(folder=folder)
    assert "damaged" in said(mac.run(), 1)
    nothing_installed(mac)


def test_a_package_for_another_chip_or_with_another_version_is_refused(mac):
    mac.release(folder=mac.folder(arch="x86_64"))
    said(mac.run(), 1)
    mac.release(folder=mac.folder(version="0.1.0"))
    said(mac.run(), 1)
    nothing_installed(mac)


@pytest.mark.parametrize(("arch", "macos", "text"), [("ppc64", "15.0", "processor"), ("arm64", "12.7.6", "macOS 13")])
def test_a_mac_grillo_cannot_run_on(mac, arch, macos, text):
    mac.machine(arch, macos)
    mac.release()
    assert text in said(mac.run(), 1)
    nothing_installed(mac)


def test_an_intel_mac_takes_the_intel_package(mac):
    mac.machine("x86_64", "13.0")
    mac.release(arch="x86_64")
    said(mac.run())
    assert '"x86_64"' in (mac.root / "mac-app.json").read_text()


def test_it_does_not_run_as_root(mac):
    mac.stub("id", "echo 0")
    mac.release()
    assert "without sudo" in said(mac.run(), 1)
    nothing_installed(mac)


@pytest.mark.parametrize("args", [["--nothing"], ["--purge"], ["--from"], ["--from", "/not/there"]])
def test_wrong_options(mac, args):
    mac.release()
    said(mac.run(*args), 1)
    nothing_installed(mac)


def test_another_program_called_grillo_is_left_alone(mac):
    log = mac.grillo(mode="stay")
    write(mac.apps / "Grillo.app" / "Contents" / "Info.plist",
          plistlib.dumps({"CFBundleIdentifier": "com.example.grillo", "CFBundleVersion": "1"}))
    mac.release()
    assert "Another program" in said(mac.run(), 1)
    assert not log.exists()  # refused before Grillo was asked to close
    mac.processes[0].kill()
    mac.processes[0].wait(10)
    assert [p.name for p in (mac.apps / "Grillo.app" / "Contents").iterdir()] == ["Info.plist"]
    said(mac.run("--uninstall"))
    assert (mac.apps / "Grillo.app" / "Contents" / "Info.plist").exists()


@pytest.mark.parametrize("fraction", [0.05, 0.3, 0.6, 0.9, 0.999])
def test_a_script_cut_in_the_middle_runs_nothing(mac, fraction):
    mac.release()
    text = mac.script()
    cut = text[:int(len(text) * fraction)]
    if fraction == 0.999:
        cut = text[:text.rindex("}")]  # everything but the closing brace of the last line
    r = subprocess.run(mac.command([]), input=cut, capture_output=True, text=True, env=mac.environment(),
                       timeout=WAIT)
    assert r.stdout == ""
    assert not mac.support.exists() and mac.called() == [] and list(mac.tmp.iterdir()) == []


def test_a_copy_with_the_development_key_says_so_on_its_first_line(mac):
    """Before the real certificate the repository held a development key, whose private key was deleted: a copy
    that still carries it says so, and installs nothing."""
    text = SCRIPT.read_text(encoding="utf-8")
    development = re.search(r"^DEVELOPMENT_CERT='([0-9a-f]{40})'", text, re.M).group(1)
    ours = re.search(r"^GRILLO_CERT='([0-9a-f]{40})'", text, re.M).group(1)
    copy = mac.script((f"GRILLO_CERT='{ours}'", f"GRILLO_CERT='{development}'"), key=False)   # with the stubs' PATH
    mac.release()
    out = said(mac.run(script=copy), 2)
    assert "development copy" in out.splitlines()[0]
    nothing_installed(mac)


def test_the_script_of_the_repository_is_not_a_development_copy(mac):
    """The released script carries our certificate, not the development one, and refuses a package signed by another."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert re.search(r"^GRILLO_CERT='([0-9a-f]{40})'", text, re.M).group(1) != re.search(
        r"^DEVELOPMENT_CERT='([0-9a-f]{40})'", text, re.M).group(1)
    mac.release()
    out = said(mac.run(script=mac.script(key=False)), 2)
    assert "development copy" not in out
    nothing_installed(mac)


def test_the_script_reaches_nothing_by_its_full_path():
    """What the tests replace with stubs is called by name."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"/(open|say|osascript|tccutil|defaults|uname|sysctl|sw_vers|id)\b(?![.-])",
                         text.replace("/Grillo.app", ""))
    assert "sudo " not in re.sub(r"(without|senza) sudo|uses sudo", "", text)
    assert text.rstrip().splitlines()[-1] == '{ main "$@" </dev/null; exit $?; }'
    assert "\r" not in text


@pytest.mark.parametrize(("case", "expected"), [("writable", "system"), ("not writable", "user"),
                                                ("already in the home", "user"), ("another's", "user")])
def test_where_the_app_goes(mac, tmp_path, case, expected):
    """A stand-in for /Applications, so that nothing of this Mac is looked at or written."""
    system, user = tmp_path / "system-applications", mac.home / "Applications"
    system.mkdir()
    if case == "not writable":
        system.chmod(0o500)
    elif case == "already in the home":
        shutil.copytree(mac.signing["apps"]["1"], user / "Grillo.app")
    elif case == "another's":
        write(system / "Grillo.app" / "Contents" / "Info.plist", plistlib.dumps({"CFBundleIdentifier": "x.y"}))
    mac.release()
    script = mac.script(("SYSTEM_APPS='/Applications'", f"SYSTEM_APPS='{system}'"))
    environment = mac.environment()
    del environment["GRILLO_APPS"]
    r = subprocess.run(mac.command([]), input=script, capture_output=True, text=True, env=environment, timeout=WAIT)
    out = said(r)
    target = system if expected == "system" else user
    run("/usr/bin/codesign", "--verify", "--strict", target / "Grillo.app")
    assert ("inside your home folder" in out) is (expected == "user")
    if expected == "system":
        assert not (user / "Grillo.app").exists()
    r = subprocess.run(mac.command(["--uninstall"]), input=script, capture_output=True, text=True, env=environment,
                       timeout=WAIT)
    said(r)
    assert not (target / "Grillo.app").exists()


# --- over an earlier install ------------------------------------------------------------------------------------

def test_settings_logs_and_the_update_folder_stay(mac):
    mac.installed()
    mac.release()
    said(mac.run())
    assert mac.mark() == "new" and mac.mark("grillo/mark") == "new"
    assert (mac.root / "settings.json").read_text() == '{"values": {}}'
    assert (mac.root / "aggiornamenti" / "stato.json").exists() and (mac.root / "logs" / "avvio.log").exists()
    assert mac.leftovers() == []


def test_a_whole_update_brings_the_new_liblouis_and_an_uninstall_takes_it_away(mac):
    mac.installed()
    assert not (mac.root / "nativo").exists()   # an install of before
    mac.release()
    said(mac.run())
    assert mac.mark("nativo/liblouis/liblouis.dylib") == "new"
    mac.release(version="0.2.19", mark="newer")
    said(mac.run())
    assert mac.mark("nativo/liblouis/liblouis.dylib") == "newer" and mac.leftovers() == []
    said(mac.run("--uninstall"))
    assert not (mac.root / "nativo").exists()


def test_a_package_without_liblouis_is_refused(mac):
    folder = mac.folder()
    (folder / "nativo" / "liblouis" / "liblouis.dylib").unlink()
    mac.release(folder=folder)
    said(mac.run(), 1)
    nothing_installed(mac)


def test_a_kept_newer_grillo_gets_the_liblouis_of_the_package(mac):
    """The newer grillo/ came with Grillo plus U, which brings nothing else."""
    mac.installed(version="0.2.20")
    mac.release()
    said(mac.run())
    assert mac.mark("grillo/mark") == "old" and mac.mark("nativo/liblouis/liblouis.dylib") == "new"


def test_a_newer_grillo_is_kept(mac):
    mac.installed(version="0.2.19")
    mac.release()
    out = said(mac.run())
    assert mac.mark("grillo/mark") == "old" and mac.mark() == "new"
    assert "version 0.2.19" in out and "Grillo 0.2.19 is installed." in out


def test_a_newer_grillo_with_newer_libraries_keeps_them_too(mac):
    mac.installed(version="0.2.100", base_mac=2)  # 100 is more than 18: compared as numbers
    mac.release()
    said(mac.run())
    assert mac.mark("grillo/mark") == "old" and mac.mark() == "old"


@pytest.mark.parametrize(("installed", "package", "replaced"), [("1", "1", False), ("1", "2", True),
                                                                ("3", "2", False)])
def test_the_app_changes_only_for_a_higher_version(mac, installed, package, replaced):
    mac.installed(app=installed)
    mac.release(app=package)
    inode = mac.app_inode()
    said(mac.run())
    assert (mac.app_inode() != inode) is replaced
    assert mac.app_version() == (package if replaced else installed)


def test_a_damaged_app_is_replaced(mac):
    mac.installed()
    write(mac.apps / "Grillo.app" / "Contents" / "Resources" / "Grillo.icns", "damaged")
    mac.release()
    said(mac.run())
    run("/usr/bin/codesign", "--verify", "--strict", mac.apps / "Grillo.app")


# --- with Grillo on ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("lock", ["app.lock", "grillo.lock"])
def test_a_running_grillo_is_closed(mac, lock):
    """app.lock: the launcher. grillo.lock: Grillo from the source code, or left on by a killed launcher."""
    mac.installed()
    log = mac.grillo(lock)
    mac.release()
    assert "Closing Grillo." in said(mac.run())
    assert log.read_text() == "term\n" and mac.mark() == "new"


@pytest.mark.parametrize("lock", ["app.lock", "grillo.lock"])
def test_a_grillo_that_does_not_close_stops_the_install(mac, lock):
    mac.installed()
    log = mac.grillo(lock, mode="stay")
    mac.release()
    before = mac.snapshot()
    assert "does not close" in said(mac.run(script=mac.script(("CLOSE_WAIT=30 ", "CLOSE_WAIT=2 "))), 3)
    assert log.read_text() == "term\n"  # asked once
    assert mac.snapshot() == before and mac.leftovers() == []


@pytest.mark.parametrize("lock", ["app.lock", "grillo.lock"])
def test_a_pid_left_in_a_free_lock_is_not_signalled(mac, lock):
    """app.lock keeps the PID after Grillo ends, and the system gives it to another process."""
    innocent = subprocess.Popen(["/bin/sleep", "60"])
    mac.processes.append(innocent)
    mac.installed()
    write(mac.root / lock, f"{innocent.pid}\n")
    mac.release()
    out = said(mac.run())
    assert innocent.poll() is None and "Closing" not in out


def test_only_the_process_that_has_the_lock_file_open_is_signalled(mac):
    innocent = subprocess.Popen(["/bin/sleep", "60"])
    mac.processes.append(innocent)
    mac.installed()
    mac.grillo(mode="stay", pid=innocent.pid)  # held, but the number in the file is another process's
    mac.release()
    said(mac.run(script=mac.script(("CLOSE_WAIT=30 ", "CLOSE_WAIT=2 "))), 3)
    assert innocent.poll() is None


def test_the_launcher_of_the_app_passes_the_request_to_close_on(mac):
    """The real launcher, with a fake Python in the root of the temporary home."""
    mac.installed()
    started, closed = mac.base / "started", mac.base / "closed"
    write(mac.root / "python" / "bin" / "python3.12",
          f"#!/bin/sh\ntrap 'echo > \"{closed}\"; exit 0' TERM\necho > \"{started}\"\n"
          "i=0; while [ $i -lt 900 ]; do sleep 0.1; i=$((i+1)); done\n", 0o755)
    launcher = subprocess.Popen([str(mac.apps / "Grillo.app" / "Contents" / "MacOS" / "Grillo")],
                                env=mac.environment(GRILLO_ROOT=str(mac.root)))
    mac.processes.append(launcher)
    assert wait_until(started.exists)
    mac.release()
    said(mac.run())
    assert closed.exists() and launcher.wait(10) == 0 and mac.mark() == "new"


def test_the_launcher_cannot_start_grillo_while_the_files_move(mac):
    mac.installed()
    mac.release()
    seen = mac.base / "seen"
    probe = f'/usr/bin/lockf -s -n -k -t 0 "$ROOT/app.lock" /usr/bin/true; echo $? >> "{seen}"'
    said(mac.run(script=mac.script((KILL_POINT, probe))))
    assert set(seen.read_text().split()) == {"75"}  # held, at every rename


def test_two_installs_at_once(mac):
    mac.installed()
    log = mac.grillo(mode="stay")
    mac.release()
    first = mac.start()  # it waits for Grillo to close
    assert wait_until(log.exists)
    assert "Another Grillo installation" in said(mac.run(), 1)
    assert mac.mark() == "old"
    mac.processes[0].kill()  # Grillo closes: the first goes on
    assert first.wait(WAIT) == 0, first.stdout.read()
    assert mac.mark() == "new" and mac.leftovers() == []


# --- interrupted ------------------------------------------------------------------------------------------------

def stop_after(item: str, what: str) -> tuple[str, str]:
    """An edit of the script: what happens after the rename of this item."""
    return KILL_POINT, f'[ "$item" != {item} ] || {what}'


@pytest.mark.parametrize("item", ["python", "grillo", "nativo", "mac-app.json"])
@pytest.mark.parametrize("how", ["kill -TERM $$", "cannot_write"])
def test_an_install_stopped_between_two_renames_puts_things_back(mac, item, how):
    mac.installed()
    mac.release(app="2")
    before = mac.snapshot()
    said(mac.run(script=mac.script(stop_after(item, how))), 1)
    assert mac.snapshot() == before and mac.leftovers() == []


@pytest.mark.parametrize("edit", [
    stop_after("python", "kill -9 $$"), stop_after("avvio.py", "kill -9 $$"),
    ('            mv "$APPS/$NEW_APP" "$APPS/Grillo.app" || cannot_write  # no exchange\n', "            kill -9 $$\n")],
    ids=["python", "avvio", "app"])
def test_the_next_run_undoes_an_install_that_was_killed(mac, edit):
    mac.installed()
    mac.release(app="2")
    before = mac.snapshot()
    assert mac.run(script=mac.script(edit)).returncode == -signal.SIGKILL
    mac.free()
    assert mac.snapshot() != before and list(mac.support.glob(".grillo-install.*"))
    (mac.releases / "latest").unlink()  # even a run that cannot download puts things back first
    said(mac.run(), 1)
    assert mac.snapshot() == before and mac.leftovers() == []
    mac.release(app="2")
    said(mac.run())
    assert mac.mark() == "new" and mac.app_version() == "2" and mac.leftovers() == []


AFTER_EXCHANGE = ": # after-exchange"


def real_python(mac, *folders: Path) -> None:
    """The python of a package is a stub that does nothing: here one that works, as on a Mac."""
    for folder in folders:
        write(folder / "python" / "bin" / "python3.12", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', 0o755)


def updating(mac) -> None:
    mac.installed()
    folder = mac.folder(app="2")
    real_python(mac, mac.root, folder)
    mac.release(folder=folder)


def test_there_is_an_app_to_open_at_every_moment(mac):
    """With the power gone between two renames, Grillo.app is what says at the next login that something is missing."""
    updating(mac)
    gone = mac.base / "gone"
    mac.stub("mv", f'/bin/mv "$@"; r=$?; [ -e "{mac.apps}/Grillo.app" ] || echo "$*" >> "{gone}"; exit $r')
    said(mac.run())
    assert mac.app_version() == "2" and mac.leftovers() == []
    assert not gone.exists(), gone.read_text()


@pytest.mark.parametrize("how", ["cannot_write", "kill -9 $$"])
def test_an_install_stopped_after_the_apps_changed_places_gives_the_old_one_back(mac, how):
    updating(mac)
    before = mac.snapshot()
    r = mac.run(script=mac.script((AFTER_EXCHANGE, how)))
    if how == "cannot_write":
        said(r, 1)
    else:
        assert r.returncode == -signal.SIGKILL and mac.app_version() == "2"
        mac.free()
        (mac.releases / "latest").unlink()
        said(mac.run(), 1)
    assert mac.snapshot() == before and mac.app_version() == "1" and mac.leftovers() == []


def test_a_full_disk_leaves_the_earlier_install(mac):
    mac.installed()
    folder = mac.folder()
    write(folder / "python" / "lib" / "big", bytes(20_000_000))  # small in the package, big on the disk
    mac.release(folder=folder)
    before = mac.snapshot()
    assert "free space" in said(mac.run(shell="ulimit -f 4096"), 1)
    assert mac.snapshot() == before and mac.leftovers() == []


# --- uninstall --------------------------------------------------------------------------------------------------

def test_uninstall_removes_only_the_fixed_list(mac):
    mac.installed()
    write(mac.root / "grillo.vecchia" / "x")
    write(mac.root / "grillo.guasta" / "x")
    write(mac.root / "models" / "voice")
    write(mac.root / "app.lock", "1\n")
    log = mac.grillo()
    out = said(mac.run("--uninstall"))
    assert log.read_text() == "term\n"
    assert sorted(p.name for p in mac.root.iterdir()) == ["logs", "models", "settings.json"]
    assert not any((mac.root / name).exists() for name in FIXED)
    assert not (mac.apps / "Grillo.app").exists()
    assert mac.called() == []
    assert "settings stay" in out and "--purge" in out
    assert mac.leftovers() == []


def test_uninstall_takes_away_the_start_at_login(mac):
    mac.installed()
    agents = mac.home / "Library" / "LaunchAgents"
    write(agents / "it.digitarti.grillo.login.plist", "x")
    write(agents / "other.plist", "x")
    said(mac.run("--uninstall"))
    assert [f.name for f in agents.iterdir()] == ["other.plist"]


def test_uninstall_leaves_nothing_of_a_run_but_the_logs(mac):
    """What a run of Grillo leaves in the root: Python's cache of avvio.py, the locks and the reader's heartbeats."""
    mac.installed()
    (mac.root / "settings.json").unlink()
    write(mac.root / "__pycache__" / "avvio.cpython-312.pyc")
    for name in ("app.lock", "grillo.lock", "reader.lock"):
        write(mac.root / name, "99999\n")
    for name in ("reader.heartbeat.123", "reader.heartbeat.4567"):
        write(mac.root / name, "beat")
    write(mac.root / "aggiornamenti" / "stato.json", "{}")
    out = said(mac.run("--uninstall"))
    assert sorted(p.name for p in mac.root.iterdir()) == ["logs"]
    assert (mac.root / "logs" / "avvio.log").read_text() == "line"
    assert "settings stay" in out and "--purge" in out
    assert mac.leftovers() == []


def test_uninstall_with_purge_removes_the_settings_and_the_permissions(mac):
    mac.installed()
    out = said(mac.run("--uninstall", "--purge"))
    assert not mac.root.exists() and not (mac.apps / "Grillo.app").exists()
    assert mac.called() == ["tccutil reset All it.digitarti.grillo"]
    assert "deleted" in out and mac.leftovers() == []


def test_uninstall_where_there_is_nothing(mac):
    said(mac.run("--uninstall"))
    nothing_installed(mac)


def test_uninstall_with_a_grillo_that_does_not_close_removes_nothing(mac):
    mac.installed()
    mac.grillo(mode="stay")
    before = mac.snapshot()
    said(mac.run("--uninstall", "--purge", script=mac.script(("CLOSE_WAIT=30 ", "CLOSE_WAIT=2 "))), 3)
    assert mac.snapshot() == before and mac.called() == []


# --- the state of the updates --------------------------------------------------------------------------------------

def update_state(mac) -> None:
    """A downloaded update waiting, a version on trial, the one before and a faulty one beside grillo/."""
    write(mac.root / "aggiornamenti" / "pronto.json", '{"versione": "0.2.18"}')
    write(mac.root / "aggiornamenti" / "nuova" / "grillo" / "version.py", 'VERSION = "0.2.18"\n')
    write(mac.root / "aggiornamenti" / "in_prova.json", '{"versione": "0.2.17", "avvii": 2}')
    write(mac.root / "grillo.vecchia" / "version.py", 'VERSION = "0.2.16"\n')
    write(mac.root / "grillo.guasta" / "version.py", 'VERSION = "0.2.15"\n')


def start_of_grillo(mac) -> None:
    """What avvio.main() does with the updates at every start."""
    from grillo import aggiorna

    aggiorna.applica(mac.root)
    aggiorna.all_avvio(mac.root)


@pytest.mark.parametrize("state", ["waiting", "on trial", "both"])
def test_the_state_of_the_updates_does_not_undo_an_install(mac, state):
    mac.installed()
    update_state(mac)
    if state == "waiting":
        (mac.root / "aggiornamenti" / "in_prova.json").unlink()
    elif state == "on trial":
        (mac.root / "aggiornamenti" / "pronto.json").unlink()
    mac.release(version="0.2.20")
    said(mac.run())
    for _ in range(4):  # more than the starts a version on trial is given
        start_of_grillo(mac)
    assert mac.mark("grillo/version.py") == 'VERSION = "0.2.20"\n' and mac.mark("grillo/mark") == "new"
    assert not (mac.root / "grillo.vecchia").exists() and not (mac.root / "grillo.guasta").exists()
    assert (mac.root / "aggiornamenti" / "stato.json").exists() and (mac.root / "aggiornamenti" / "nuova").is_dir()
    assert mac.leftovers() == []


def test_a_kept_newer_grillo_keeps_the_state_of_its_updates(mac):
    mac.installed(version="0.2.25")
    update_state(mac)
    mac.release(version="0.2.20")
    said(mac.run())
    for name in ("aggiornamenti/pronto.json", "aggiornamenti/in_prova.json", "grillo.vecchia", "grillo.guasta"):
        assert (mac.root / name).exists(), name


@pytest.mark.parametrize("how", ["kill -TERM $$", "cannot_write", "kill -9 $$"])
def test_an_undone_install_gives_the_state_of_the_updates_back(mac, how):
    mac.installed()
    update_state(mac)
    mac.release(version="0.2.20")
    before = mac.snapshot()
    r = mac.run(script=mac.script(stop_after("grillo", how)))
    if how == "kill -9 $$":
        assert r.returncode == -signal.SIGKILL
        mac.free()
        (mac.releases / "latest").unlink()
        said(mac.run(), 1)
    else:
        said(r, 1)
    assert mac.snapshot() == before and mac.leftovers() == []


# --- what is not there before an install is not there after a failed one --------------------------------------------

SIGNATURE_FAILS = ('signed "$APPS/Grillo.app" || fail 2', "false || fail 2")
DONE_FAILS = ('"$STAGE/done"; }', '"$STAGE/none/done"; }')


@pytest.mark.parametrize(("edit", "code"), [
    (stop_after("python", "cannot_write"), 1), (stop_after("grillo", "cannot_write"), 1),
    (stop_after("licenses", "kill -TERM $$"), 1), (SIGNATURE_FAILS, 2), (DONE_FAILS, 1)],
    ids=["python", "grillo", "licenses", "signature", "done"])
def test_a_clean_install_that_fails_leaves_nothing(mac, edit, code):
    mac.release()
    said(mac.run(script=mac.script(edit)), code)
    assert not mac.root.exists() and list(mac.apps.iterdir()) == []
    assert mac.leftovers() == []


@pytest.mark.parametrize(("edit", "code"), [(SIGNATURE_FAILS, 2), (DONE_FAILS, 1)], ids=["signature", "done"])
def test_a_failure_at_the_very_end_puts_the_earlier_install_back(mac, edit, code):
    mac.installed()
    mac.release(app="2")
    before = mac.snapshot()
    out = said(mac.run(script=mac.script(edit)), code)
    assert "is installed" not in out and "put things back" in out
    assert mac.snapshot() == before and mac.app_version() == "1" and mac.leftovers() == []


def test_a_clean_install_that_was_killed_leaves_nothing_after_the_next_run(mac):
    mac.release()
    edit = stop_after("mac-app.json", "kill -9 $$")
    assert mac.run(script=mac.script(edit)).returncode == -signal.SIGKILL
    mac.free()
    (mac.releases / "latest").unlink()
    said(mac.run(), 1)
    assert [p.name for p in mac.root.iterdir() if p.name != "app.lock"] == [] and mac.leftovers() == []


def test_a_lock_that_cannot_be_read_is_said_at_once(mac):
    mac.installed()
    write(mac.root / "app.lock", "1\n").chmod(0)
    mac.release()
    before = mac.snapshot()
    begun = time.monotonic()
    out = said(mac.run(), 1)
    (mac.root / "app.lock").chmod(0o600)
    assert "lock" in out and "does not close" not in out and time.monotonic() - begun < 25
    assert mac.snapshot() == before


@pytest.mark.parametrize("flag", ['"$WORK/app" -k\n    case $? in\n        0)  # Grillo is not on',
                                  "\"$WORK/install\" '' 2"], ids=["app", "install"])
def test_a_lock_that_cannot_be_taken_is_not_said_to_be_taken_by_another(mac, flag):
    """A temporary folder that cannot be written, for one of the two locks."""
    mac.installed()
    mac.release()
    before = mac.snapshot()
    out = said(mac.run(script=mac.script((flag, flag.replace("$WORK/", "$WORK/none/")))), 1)
    assert "lock" in out and "does not close" not in out and "Another" not in out
    assert mac.snapshot() == before


def test_uninstall_leaves_the_app_of_another_person(mac, tmp_path):
    """Not writable stands for owned by someone else."""
    system, user = tmp_path / "system-applications", mac.home / "Applications"
    for folder in (system, user):
        shutil.copytree(mac.signing["apps"]["1"], folder / "Grillo.app")
    (system / "Grillo.app").chmod(0o555)
    environment = mac.environment()
    del environment["GRILLO_APPS"]
    script = mac.script(("SYSTEM_APPS='/Applications'", f"SYSTEM_APPS='{system}'"))
    r = subprocess.run(mac.command(["--uninstall"]), input=script, capture_output=True, text=True, env=environment,
                       timeout=WAIT)
    (system / "Grillo.app").chmod(0o755)
    out = said(r)
    assert "another person" in out and "Grillo has been removed." in out
    assert (system / "Grillo.app" / "Contents" / "Info.plist").exists() and not (user / "Grillo.app").exists()


def test_purge_does_not_follow_a_root_that_is_a_link(mac, tmp_path):
    mac.installed()
    elsewhere = tmp_path / "elsewhere"
    mac.root.rename(elsewhere)
    mac.root.symlink_to(elsewhere)
    out = said(mac.run("--uninstall", "--purge"))
    assert mac.root.is_symlink() and (elsewhere / "settings.json").exists()
    assert not (elsewhere / "python").exists()  # the program is removed all the same
    assert "did not delete" in out and "have been deleted" not in out
