# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Grillo.app: the launcher (mac/launcher.c), the tool that builds and signs the app, and the one that makes our
code-signing certificate. On macOS only: they compile with clang and sign with codesign.

Nothing here touches the real root, the Applications folders or the login keychain: the launcher always runs with
GRILLO_ROOT (or HOME) in a temporary folder and without its spoken message, the certificate is a temporary one, and
the keychain search list, which signing has to change, is compared before and after."""

import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import create_mac_app  # noqa: E402
import generate_mac_certificate  # noqa: E402

from grillo.version import APP_MAC  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only: clang and codesign")

IDENTIFIER = "it.digitarti.grillo"
WAIT = 60  # seconds: generous, the computer may be busy


def run(*command, **options):
    return subprocess.run([str(c) for c in command], check=True, capture_output=True, text=True, timeout=WAIT, **options)


def search_list() -> str:
    return run("/usr/bin/security", "list-keychains", "-d", "user").stdout


def until(condition):
    end = time.monotonic() + WAIT
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def lock_is_free(root: Path) -> bool:
    import fcntl

    with open(root / "app.lock", "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        fcntl.flock(f, fcntl.LOCK_UN)
        return True


# --- the launcher -----------------------------------------------------------------------------

@pytest.fixture(scope="module")
def launcher(tmp_path_factory) -> Path:
    binary = tmp_path_factory.mktemp("launcher") / "Grillo"
    create_mac_app.compile_launcher(binary)
    return binary


def fake_python(root: Path, body: str) -> None:
    """A shell script where the launcher looks for Python."""
    path = root / "python" / "bin" / "python3.12"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)
    (root / "avvio.py").touch()


# What avvio.py does before it starts grillo: from there on it is Python's side that says what went wrong.
IN_CHARGE = 'eval "echo >&$GRILLO_LAUNCHER_FD"\n'


def environment(root: Path, **more) -> dict:
    return {**os.environ, "GRILLO_ROOT": str(root), "GRILLO_LAUNCHER_QUIET": "1", **more}


def launch(launcher: Path, root: Path, *arguments, **more):
    return subprocess.run([str(launcher), *arguments], env=environment(root, **more), capture_output=True, text=True,
                          encoding="utf-8", timeout=WAIT)


def log_of(root: Path) -> str:
    return (root / "logs" / "avvio.log").read_text(encoding="utf-8")


@pytest.fixture
def root(tmp_path) -> Path:
    path = tmp_path / "Library" / "Application Support" / "Grillo"  # with a space, as the real one
    path.mkdir(parents=True)
    return path


@pytest.fixture
def running(launcher, running_with):
    return lambda root: running_with(launcher, root)


@pytest.fixture
def running_with():
    """Start a launcher and leave it running; what is left of it is killed at the end, with its children."""
    started = []

    def start(binary: Path, root: Path) -> subprocess.Popen:
        p = subprocess.Popen([str(binary)], env=environment(root), start_new_session=True)
        started.append(p)
        return p

    yield start
    for p in started:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        p.wait(timeout=WAIT)


def test_starts_python_in_the_root_with_the_arguments_and_the_environment(launcher, root):
    fake_python(root, 'exec >&2; pwd -P; for a in "$@"; do echo "[$a]"; done; echo "$PROBE"; echo oops\n'
                      'echo "language=${GRILLO_LANGUAGE-unset}"\n')
    env = environment(root, PROBE="from the launcher")
    env.pop("GRILLO_LANGUAGE", None)
    r = subprocess.run([str(launcher), "--settings", "two words"], env=env, capture_output=True, text=True, timeout=WAIT)
    assert r.returncode == 0, r.stderr
    assert log_of(root).splitlines() == [str(root.resolve()), "[-E]", "[-s]", "[-m]", "[avvio]", "[--settings]", "[two words]",
                                         "from the launcher", "oops", "language=unset"]
    assert r.stdout == r.stderr == ""


def test_the_libraries_and_variables_of_the_person_are_not_loaded(launcher, root, tmp_path):
    """-E -s, as every start on Windows: nothing of PYTHONPATH & co. nor of ~/.local comes before the package."""
    theirs = tmp_path / "theirs" / "grillo"
    theirs.mkdir(parents=True)
    (theirs / "__init__.py").write_text("")
    fake_python(root, f'exec "{sys.executable}" "$@"\n')
    (root / "avvio.py").write_text("import importlib.util, sys\n"
                                   "spec = importlib.util.find_spec('grillo')\n"
                                   "print(spec.origin if spec else 'no grillo', file=sys.stderr)\n"
                                   "print(sys.flags.ignore_environment, sys.flags.no_user_site, file=sys.stderr)\n")
    r = launch(launcher, root, PYTHONPATH=str(theirs.parent))
    assert r.returncode == 0, log_of(root)
    assert str(theirs) not in log_of(root)
    assert log_of(root).splitlines()[-1] == "1 1"


DIED = ("Grillo stopped because of an error", "Grillo si è fermato per un errore")  # the Mac's language


@pytest.mark.parametrize("name", ["KILL", "SEGV", "ABRT"])
def test_a_python_killed_by_a_signal_nobody_asked_for_is_said(launcher, root, name):
    fake_python(root, f"kill -{name} $$\n")
    r = launch(launcher, root)
    assert r.returncode == 128 + getattr(signal, f"SIG{name}")
    assert any(text in log_of(root) for text in DIED)


@pytest.mark.parametrize("body", ["kill -TERM $$\n", "kill -INT $$\n", IN_CHARGE + "exit 1\n", "exit 0\n"])
def test_a_quit_or_a_python_that_ends_by_itself_is_not_said(launcher, root, body):
    """With exit 1 it is avvio.py that has spoken: the launcher does not say a second sentence."""
    fake_python(root, body)
    launch(launcher, root)
    assert "Grillo" not in log_of(root)


@pytest.mark.parametrize("body", ["exit 1\n", "echo 'No module named encodings' >&2; exit 1\n"])
def test_a_python_that_ends_before_avvio_can_speak_is_said(launcher, root, body):
    """A damaged Python (a file of its library missing) ends with 1 as an avvio.py that has spoken, but nobody spoke."""
    fake_python(root, body)
    assert launch(launcher, root).returncode == 1
    assert any(text in log_of(root) for text in DIED)


def test_the_real_avvio_takes_charge_of_what_is_said(launcher, root):
    """The real avvio.py with a grillo that does not load: one sentence, its own, and not the launcher's too."""
    fake_python(root, f'exec "{sys.executable}" "$@"\n')
    shutil.copy(ROOT / "avvio.py", root / "avvio.py")
    (root / "mac-app.json").write_text('{"base_mac": 1, "arch": "arm64", "app_mac": 1}')
    (root / "grillo").mkdir()
    (root / "grillo" / "__init__.py").write_text("")
    (root / "grillo" / "__main__.py").write_text("import os\nassert 'GRILLO_LAUNCHER_FD' not in os.environ\n"
                                                 "raise RuntimeError('broken')\n")
    r = launch(launcher, root, APPDATA=str(root / "settings"), GRILLO_LANGUAGE="en")
    assert r.returncode == 1
    assert "RuntimeError: broken" in log_of(root) and "Grillo does not start." in log_of(root)
    assert not any(text in log_of(root) for text in DIED)


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_python_that_dies_of_the_forwarded_quit_is_not_said(launcher, root, running, number):
    fake_python(root, 'trap "kill -KILL $$" TERM INT\ntouch ready\nwhile :; do sleep 0.1; done\n')
    p = running(root)
    until((root / "ready").exists)
    p.send_signal(number)
    p.wait(timeout=WAIT)
    assert not any(text in log_of(root) for text in DIED)


@pytest.fixture
def stubbed(tmp_path_factory):
    """A launcher whose say and osascript are a stub that records itself and stays, as a sentence being said and a
    window nobody has closed. Compiled in: a real launcher has no way to be pointed elsewhere. What the stubs left
    running is killed at the end."""
    folder = tmp_path_factory.mktemp("stubbed")
    started = folder / "started"

    def make(seconds: int) -> tuple[Path, Path]:
        stub = folder / "stub"
        stub.write_text(f'#!/bin/sh\necho $$ >> "{started}"\nexec /bin/sleep {seconds}\n', encoding="utf-8")
        stub.chmod(0o755)
        binary = folder / "Grillo"
        create_mac_app.compile_launcher(binary, (f'SAY="{stub}"', f'OSASCRIPT="{stub}"'))
        code = binary.read_bytes()
        assert b"/usr/bin/say" not in code and b"/usr/bin/osascript" not in code   # or the Mac would speak
        return binary, started

    yield make
    for pid in (started.read_text().split() if started.exists() else []):
        if subprocess.run(["/bin/ps", "-o", "command=", "-p", pid], capture_output=True, text=True).stdout.startswith(
                "/bin/sleep "):
            os.kill(int(pid), signal.SIGKILL)


def aloud(binary: Path, root: Path):
    """Without GRILLO_LAUNCHER_QUIET, for a stubbed launcher only; how long it took."""
    env = environment(root)
    del env["GRILLO_LAUNCHER_QUIET"]
    before = time.monotonic()
    r = subprocess.run([str(binary)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=WAIT)
    return r, time.monotonic() - before


def test_after_a_crash_the_launcher_does_not_wait_for_its_window(stubbed, root):
    """Waiting, it would hold app.lock and Grillo, which the sentence says to open again, would not open."""
    binary, started = stubbed(40)
    fake_python(root, "kill -KILL $$\n")
    r, took = aloud(binary, root)
    assert r.returncode == 128 + signal.SIGKILL and took < 20
    assert lock_is_free(root)
    until(lambda: started.exists() and len(started.read_text().split()) == 2)
    for pid in map(int, started.read_text().split()):
        assert os.getsid(pid) == pid   # alive, in a session of its own: it outlives the app
        opened = subprocess.run(["/usr/sbin/lsof", "-a", "-p", str(pid), "--", str(root / "app.lock")],
                                capture_output=True, text=True).stdout
        assert opened == ""


def test_without_an_install_the_launcher_waits_for_its_window(stubbed, root):
    binary, started = stubbed(3)
    r, took = aloud(binary, root)
    assert r.returncode == 1 and took >= 3
    assert len(started.read_text().split()) == 2


def test_the_root_is_in_the_home_folder_without_grillo_root(launcher, root, tmp_path):
    fake_python(root, "exit 7\n")
    env = environment(root, HOME=str(tmp_path))
    del env["GRILLO_ROOT"]
    r = subprocess.run([str(launcher)], env=env, capture_output=True, timeout=WAIT)
    assert r.returncode == 7
    assert (root / "app.lock").exists()


def test_the_lock_holds_the_pid_and_stops_a_second_start(launcher, root, running):
    fake_python(root, 'echo start >>starts; exec sleep 100\n')
    first = running(root)
    until((root / "starts").exists)
    assert (root / "app.lock").read_text() == f"{first.pid}\n"
    assert not lock_is_free(root)
    second = launch(launcher, root)
    assert second.returncode == 0, second.stderr
    assert (root / "starts").read_text() == "start\n"
    assert (root / "app.lock").read_text() == f"{first.pid}\n"


def test_a_lock_taken_by_someone_else_starts_nothing(launcher, root):
    import fcntl

    fake_python(root, "echo start >>starts\n")
    with open(root / "app.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert launch(launcher, root).returncode == 0
    assert not (root / "starts").exists()


def test_what_python_leaves_running_does_not_keep_the_lock(launcher, root):
    fake_python(root, "sleep 100 >/dev/null 2>&1 & echo $! >child\n")
    try:
        assert launch(launcher, root).returncode == 0
        assert lock_is_free(root)
    finally:
        os.kill(int((root / "child").read_text()), signal.SIGKILL)


def test_75_starts_python_again_no_more_than_once_a_second(launcher, root):
    fake_python(root, 'echo "$$ $*" >>starts; [ "$(wc -l <starts)" -lt 3 ] && exit 75; exit 0\n')
    before = time.monotonic()
    r = launch(launcher, root, "-x")
    assert r.returncode == 0, r.stderr
    lines = (root / "starts").read_text().splitlines()
    assert len(lines) == 3 and all(line.endswith(" -m avvio -x") for line in lines)
    assert time.monotonic() - before >= 2.0


@pytest.mark.parametrize("body,code", [("exit 3\n", 3), ("kill -KILL $$\n", 128 + 9),  # no signal.SIGKILL on Windows: this runs at import
                                       ("kill -TERM $$\n", 128 + signal.SIGTERM), ("exit 76\n", 76)])
def test_any_other_end_of_python_ends_the_launcher(launcher, root, body, code):
    fake_python(root, "echo start >>starts\n" + body)
    assert launch(launcher, root).returncode == code
    assert (root / "starts").read_text() == "start\n"


@pytest.mark.parametrize("number,name", [(signal.SIGTERM, "TERM"), (signal.SIGINT, "INT")])
def test_the_signal_is_passed_to_python(root, running, number, name):
    fake_python(root, f"trap 'echo {name} >got; kill $!; exit 5' {name}\nsleep 100 & echo ready >ready; wait\n")
    p = running(root)
    until((root / "ready").exists)
    p.send_signal(number)
    assert p.wait(timeout=WAIT) == 5
    assert (root / "got").read_text() == f"{name}\n"


def test_a_stopped_grillo_does_not_start_again(root, running):
    fake_python(root, "echo start >>starts\ntrap 'kill $!; exit 75' TERM\nsleep 100 & echo ready >ready; wait\n")
    p = running(root)
    until((root / "ready").exists)
    p.send_signal(signal.SIGTERM)
    assert p.wait(timeout=WAIT) == 128 + signal.SIGTERM
    assert (root / "starts").read_text() == "start\n"


def test_without_the_root_it_says_so_and_fails(launcher, tmp_path):
    r = launch(launcher, tmp_path / "missing")
    assert r.returncode == 1
    assert "install" in r.stderr
    assert not (tmp_path / "missing").exists()


def test_without_python_it_says_so_in_the_log_and_fails(launcher, root):
    r = launch(launcher, root)
    assert r.returncode == 1
    assert "install" in log_of(root)


def test_without_avvio_it_says_so_and_starts_nothing(launcher, root):
    fake_python(root, "echo start >>starts\n")
    (root / "avvio.py").unlink()
    r = launch(launcher, root)
    assert r.returncode == 1
    assert "install" in log_of(root)
    assert not (root / "starts").exists()


def test_a_lock_that_cannot_be_opened_is_said(launcher, root):
    fake_python(root, "echo start >>starts\n")
    (root / "app.lock").mkdir()  # as a lock of another user: it cannot be opened for writing
    r = launch(launcher, root)
    assert r.returncode == 1
    assert "Grillo cannot start" in r.stderr or "Grillo non può partire" in r.stderr
    assert not (root / "starts").exists()


def test_a_root_that_cannot_be_entered_is_said(launcher, root):
    root.chmod(0o000)
    try:
        r = launch(launcher, root)
    finally:
        root.chmod(0o700)
    assert r.returncode == 1
    assert "Grillo cannot start" in r.stderr or "Grillo non può partire" in r.stderr


def test_what_is_said_to_the_assistant_and_its_answers_are_not_in_the_log(launcher, root):
    """The assistant prints them for who started it in Terminal; the log is a file that gets attached to a report."""
    fake_python(root, f'exec "{sys.executable}" "{root}/assistant.py"\n')
    (root / "assistant.py").write_text(f"""
import sys
import threading
sys.path.insert(0, {str(ROOT)!r})
from types import SimpleNamespace
from grillo.__main__ import Grillo
g = Grillo.__new__(Grillo)
g._text = g._state = lambda *a: None
g._lock = threading.Lock()
g.brain = SimpleNamespace(ask=lambda text: "the private answer")
assert g._ask_brain("the private question") == "the private answer"
g._fail("the private failure")
sys.stderr.write("done")
""", encoding="utf-8")
    assert launch(launcher, root).returncode == 0, log_of(root)
    assert log_of(root).endswith("done")
    assert "private" not in log_of(root)


def test_the_log_stays_small_while_grillo_is_on(tmp_path, root, running_with):
    binary = tmp_path / "Grillo"
    create_mac_app.compile_launcher(binary, ("LOG_EVERY=1",))
    fake_python(root, "head -c 1500000 /dev/zero >&2; echo last >&2; touch full; while [ ! -e go ]; do sleep 0.1; done\n"
                      "echo after >&2; touch wrote; exec sleep 100\n")
    running_with(binary, root)
    until((root / "full").exists)
    until(lambda: (root / "logs" / "avvio.log").stat().st_size == 0)
    older = root / "logs" / "avvio.log.1"
    assert older.stat().st_size == 1024 * 1024 and older.read_bytes().endswith(b"\0last\n")   # the newest part
    assert older.stat().st_mode & 0o777 == 0o600
    (root / "go").touch()
    until((root / "wrote").exists)
    assert log_of(root) == "after\n"


def test_a_log_over_one_megabyte_is_set_aside(launcher, root):
    (root / "logs").mkdir()
    (root / "logs" / "avvio.log").write_text("x" * (1024 * 1024 + 1))
    (root / "logs" / "avvio.log.1").write_text("older")
    fake_python(root, "echo new >&2\n")
    assert launch(launcher, root).returncode == 0
    assert log_of(root) == "new\n"
    assert (root / "logs" / "avvio.log.1").stat().st_size == 1024 * 1024   # its newest part


def test_a_smaller_log_is_appended_to(launcher, root):
    (root / "logs").mkdir()
    (root / "logs" / "avvio.log").write_text("before\n")
    fake_python(root, "echo after >&2\n")
    assert launch(launcher, root).returncode == 0
    assert log_of(root) == "before\nafter\n"


def test_the_launcher_is_universal_and_runs_from_macos_13(launcher):
    assert sorted(run("/usr/bin/lipo", "-archs", launcher).stdout.split()) == ["arm64", "x86_64"]
    for arch in ("arm64", "x86_64"):
        load = run("/usr/bin/otool", "-arch", arch, "-l", launcher).stdout
        assert "minos 13.0" in load


# --- Grillo.app and the certificate -------------------------------------------------------------

def check_bundle(app: Path) -> None:
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == IDENTIFIER
    assert info["CFBundleExecutable"] == "Grillo"
    assert info["CFBundleVersion"] == info["CFBundleShortVersionString"] == str(APP_MAC)
    assert info["LSUIElement"] is True
    assert info["LSMinimumSystemVersion"] == "13.0"
    assert info["NSMicrophoneUsageDescription"] and info["NSAppleEventsUsageDescription"]
    resources = app / "Contents" / "Resources"
    assert (resources / f'{info["CFBundleIconFile"]}.icns').read_bytes()[:4] == b"icns"
    for language in ("en", "it"):  # the permission texts, in the person's language
        strings = (resources / f"{language}.lproj" / "InfoPlist.strings")
        texts = plistlib.loads(run("/usr/bin/plutil", "-convert", "xml1", "-o", "-", strings).stdout.encode())
        assert set(texts) == {"NSMicrophoneUsageDescription", "NSAppleEventsUsageDescription"}
    assert (app / "Contents" / "MacOS" / "Grillo").stat().st_mode & 0o111
    run("/usr/bin/codesign", "--verify", "--strict", app)


def test_the_version_is_put_only_where_it_belongs():
    assert (ROOT / "mac" / "Info.plist.in").read_text(encoding="utf-8").count("@APP_MAC@") == 2


def test_the_search_list_is_put_back_even_if_it_cannot_be_read_again(monkeypatch):
    reads, written = [], []

    def search_list():
        reads.append(None)
        if len(reads) > 1:
            raise SystemExit("security failed")
        return ["/a.keychain-db"]

    monkeypatch.setattr(create_mac_app, "search_list", search_list)  # nothing here touches the real list
    monkeypatch.setattr(create_mac_app, "set_search_list", written.append)
    with create_mac_app.keeping_search_list():
        pass
    assert written == [["/a.keychain-db"]]


def test_without_the_list_of_working_trees_nothing_is_made(tmp_path, monkeypatch):
    failed = subprocess.CompletedProcess([], 128, "", "fatal: not a git repository")
    monkeypatch.setattr(generate_mac_certificate.subprocess, "run", lambda *a, **k: failed)
    with pytest.raises(SystemExit, match="git"):
        generate_mac_certificate.generate(tmp_path / "keys")
    assert not (tmp_path / "keys").exists()


def test_without_an_identity_the_app_is_signed_ad_hoc(tmp_path):
    before = search_list()
    assert create_mac_app.main(["--output", str(tmp_path)]) == 0
    check_bundle(tmp_path / "Grillo.app")
    shown = run("/usr/bin/codesign", "-dv", tmp_path / "Grillo.app").stderr
    assert f"Identifier={IDENTIFIER}\n" in shown and "Signature=adhoc" in shown
    assert search_list() == before


def test_the_identity_and_the_keychain_go_together(tmp_path):
    with pytest.raises(SystemExit):
        create_mac_app.main(["--output", str(tmp_path), "--sign-identity", "0" * 40])
    assert not (tmp_path / "Grillo.app").exists()


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    """A temporary certificate. Its keychain is deleted at the end, and the search list must be as before."""
    before = search_list()
    folder = tmp_path_factory.mktemp("certificate") / "mac"
    try:
        sha1 = generate_mac_certificate.generate(folder)
        assert search_list() == before
        yield folder, sha1
    finally:
        keychain = folder / "grillo-mac.keychain-db"
        if keychain.exists():
            subprocess.run(["/usr/bin/security", "delete-keychain", str(keychain)], capture_output=True, timeout=WAIT)
        assert search_list() == before


def test_the_certificate_files(certificate):
    folder, sha1 = certificate
    # (macOS keeps a hidden lock file of its own beside a keychain)
    assert sorted(p.name for p in folder.iterdir() if not p.name.startswith(".")) == [
        "grillo-mac.cer.pem", "grillo-mac.keychain-db", "grillo-mac.pem", "grillo-mac.pub.pem"]
    assert folder.stat().st_mode & 0o777 == 0o700
    assert (folder / "grillo-mac.pem").stat().st_mode & 0o077 == 0
    text = run("/usr/bin/openssl", "x509", "-noout", "-text", "-in", folder / "grillo-mac.cer.pem").stdout
    assert "Code Signing" in text and "2048 bit" in text
    fingerprint = run("/usr/bin/openssl", "x509", "-noout", "-fingerprint", "-sha1", "-in",
                      folder / "grillo-mac.cer.pem").stdout
    assert fingerprint.strip().split("=")[1].replace(":", "") == sha1
    days = 7300 * 24 * 3600
    for seconds, expired in ((days - 24 * 3600, 0), (days + 24 * 3600, 1)):
        r = subprocess.run(["/usr/bin/openssl", "x509", "-noout", "-checkend", str(seconds), "-in",
                            str(folder / "grillo-mac.cer.pem")], capture_output=True, timeout=WAIT)
        assert r.returncode == expired
    # the public key checks what the private key signs, as install-grillo.sh will do
    signed = folder.parent / "signed"
    signed.write_bytes(b"package")
    run("/usr/bin/openssl", "dgst", "-sha256", "-sign", folder / "grillo-mac.pem", "-out", f"{signed}.sig", signed)
    run("/usr/bin/openssl", "dgst", "-sha256", "-verify", folder / "grillo-mac.pub.pem", "-signature",
        f"{signed}.sig", signed)


def test_an_existing_certificate_is_not_replaced(certificate):
    folder, _sha1 = certificate
    key = (folder / "grillo-mac.pem").read_bytes()
    with pytest.raises(SystemExit):
        generate_mac_certificate.generate(folder)
    assert (folder / "grillo-mac.pem").read_bytes() == key


@pytest.mark.parametrize("inside", [".", "mac", "tests/../dist/keys"])
def test_a_folder_inside_the_repository_is_refused(inside):
    folder = ROOT / inside / "certificate-that-must-not-exist"
    with pytest.raises(SystemExit):
        generate_mac_certificate.generate(folder)
    assert not folder.exists()


def test_a_link_into_the_repository_is_refused(tmp_path):
    (tmp_path / "link").symlink_to(ROOT / "tests")
    with pytest.raises(SystemExit):
        generate_mac_certificate.generate(tmp_path / "link" / "certificate-that-must-not-exist")
    assert not (ROOT / "tests" / "certificate-that-must-not-exist").exists()


def test_the_signed_app_is_bound_to_the_identifier_and_the_certificate(certificate, tmp_path):
    folder, sha1 = certificate
    before = search_list()
    assert create_mac_app.main(["--output", str(tmp_path), "--sign-identity", sha1,
                                "--keychain", str(folder / "grillo-mac.keychain-db")]) == 0
    assert search_list() == before
    app = tmp_path / "Grillo.app"
    check_bundle(app)
    shown = run("/usr/bin/codesign", "-d", "-r-", app).stdout.strip()
    assert shown == f'designated => identifier "{IDENTIFIER}" and certificate leaf = H"{sha1.lower()}"'
    run("/usr/bin/codesign", "--verify", f'-R=identifier "{IDENTIFIER}" and certificate leaf = H"{sha1}"', app)
    assert sorted(run("/usr/bin/lipo", "-archs", app / "Contents" / "MacOS" / "Grillo").stdout.split()) == [
        "arm64", "x86_64"]


def test_a_signature_that_fails_leaves_the_search_list_and_the_old_app(certificate, tmp_path):
    folder, _sha1 = certificate
    old = tmp_path / "Grillo.app" / "old"
    old.parent.mkdir()
    old.write_text("kept")
    before = search_list()
    with pytest.raises(SystemExit):
        create_mac_app.main(["--output", str(tmp_path), "--sign-identity", "0" * 40,
                             "--keychain", str(folder / "grillo-mac.keychain-db")])
    assert search_list() == before
    assert old.read_text() == "kept"
    assert [p.name for p in tmp_path.iterdir()] == ["Grillo.app"]


def test_the_search_list_comes_back_after_any_failure(certificate):
    folder, _sha1 = certificate
    before = search_list()
    keychain = folder / "grillo-mac.keychain-db"
    with pytest.raises(KeyboardInterrupt):
        with create_mac_app.in_search_list(keychain):
            assert str(keychain.resolve()) in search_list()
            raise KeyboardInterrupt
    assert search_list() == before


def test_the_icon_in_the_repository_is_an_icns():
    assert shutil.which("iconutil")
    assert (ROOT / "mac" / "Grillo.icns").read_bytes()[:4] == b"icns"
