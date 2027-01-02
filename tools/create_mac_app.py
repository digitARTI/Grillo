# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Build Grillo.app: the launcher (mac/launcher.c) for Apple and Intel chips, Info.plist, the icon and the permission
texts; then sign it. Python and Grillo's code are not inside. On macOS, with Apple's command line tools.

    python tools/create_mac_app.py --output DIR [--sign-identity SHA1 --keychain PATH]

Without an identity the signature is ad hoc, for trials only: macOS would ask the permissions again after every change.
With our certificate (tools/generate_mac_certificate.py) the requirement of the app is its identifier and that
certificate, whatever the app holds. codesign finds an identity only when its keychain is in the user's search list:
the keychain is added for the time of the signature, and the list is then put back as it was."""

import argparse
import contextlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from grillo.version import APP_MAC  # noqa: E402

SOURCES = ROOT / "mac"
IDENTIFIER = "it.digitarti.grillo"
MINIMUM_MACOS = "13.0"
ARCHITECTURES = ("arm64", "x86_64")
KEYCHAIN_PASSWORD = ""  # the key is beside it, in grillo-mac.pem, unencrypted: a password would protect nothing


def run(*command) -> str:
    """The standard output of the command; SystemExit with what it said if it fails."""
    r = subprocess.run([str(c) for c in command], capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise SystemExit(f"{Path(str(command[0])).name} {command[1]} failed ({r.returncode}): "
                         f"{(r.stderr or r.stdout).strip()}")
    return r.stdout


def search_list() -> list[str]:
    """The keychains of the user's search list."""
    out = run("/usr/bin/security", "list-keychains", "-d", "user")
    return [line.strip().strip('"') for line in out.splitlines() if line.strip()]


def set_search_list(keychains: list[str]) -> None:
    run("/usr/bin/security", "list-keychains", "-d", "user", "-s", *keychains)


@contextlib.contextmanager
def keeping_search_list():
    """Whatever happens inside, the user's search list is then as it was."""
    before = search_list()
    try:
        yield before
    finally:
        set_search_list(before)  # without reading it again: a failed read must not stop the restore


@contextlib.contextmanager
def in_search_list(keychain: Path):
    """The keychain, unlocked, in the user's search list for the time of the block."""
    keychain = keychain.resolve()
    if not keychain.is_file():
        raise SystemExit(f"No keychain at {keychain}")
    with keeping_search_list() as before:
        set_search_list([*before, str(keychain)])
        run("/usr/bin/security", "unlock-keychain", "-p", KEYCHAIN_PASSWORD, keychain)
        yield


def stop_like_ctrl_c() -> None:
    """SIGTERM and SIGHUP raise too, so that the search list is put back."""
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, signal.default_int_handler)


def compile_launcher(binary: Path, defines: tuple[str, ...] = ()) -> None:
    """defines: only for the tests, which put stubs in the place of the programs that speak and show a window."""
    arches = [option for arch in ARCHITECTURES for option in ("-arch", arch)]
    run("/usr/bin/clang", *arches, f"-mmacosx-version-min={MINIMUM_MACOS}", "-O2", "-Wall", "-Wextra",
        *(f"-D{define}" for define in defines), "-o", binary, SOURCES / "launcher.c", "-framework", "CoreFoundation")


def _copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)  # the contents only: codesign refuses the Finder's extended attributes


def assemble(app: Path) -> None:
    contents = app / "Contents"
    (contents / "MacOS").mkdir(parents=True)
    compile_launcher(contents / "MacOS" / "Grillo")
    plist = (SOURCES / "Info.plist.in").read_text(encoding="utf-8").replace("@APP_MAC@", str(APP_MAC))
    (contents / "Info.plist").write_text(plist, encoding="utf-8")
    _copy(SOURCES / "Grillo.icns", contents / "Resources" / "Grillo.icns")
    for strings in sorted(SOURCES.glob("*.lproj/InfoPlist.strings")):
        _copy(strings, contents / "Resources" / strings.parent.name / strings.name)


def requirement(app: Path) -> str:
    match = re.search(r"^designated => (.*)$", run("/usr/bin/codesign", "-d", "-r-", app), re.MULTILINE)
    return match.group(1).strip() if match else ""


def sign(app: Path, identity: str | None, keychain: Path | None) -> None:
    command = ["/usr/bin/codesign", "--force", "--identifier", IDENTIFIER, "--timestamp=none"]
    if identity is None:
        run(*command, "--sign", "-", app)
    else:
        with in_search_list(keychain):
            run(*command, "--sign", identity, "--keychain", keychain.resolve(), app)
        expected = f'identifier "{IDENTIFIER}" and certificate leaf = H"{identity.lower()}"'
        if requirement(app) != expected:
            raise SystemExit(f"The requirement of the signed app is {requirement(app)!r}, not {expected!r}")
    run("/usr/bin/codesign", "--verify", "--strict", app)


def build(output: Path, identity: str | None = None, keychain: Path | None = None) -> Path:
    """DIR/Grillo.app, replacing the one there only when the new one is built and signed."""
    output.mkdir(parents=True, exist_ok=True)
    app = output / "Grillo.app"
    with tempfile.TemporaryDirectory(prefix=".grillo-app-", dir=output) as temporary:
        new = Path(temporary) / "Grillo.app"
        assemble(new)
        sign(new, identity, keychain)
        if app.exists():
            shutil.rmtree(app)
        new.rename(app)
    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and sign Grillo.app.")
    parser.add_argument("--output", type=Path, required=True, metavar="DIR", help="where Grillo.app goes")
    parser.add_argument("--sign-identity", metavar="SHA1", help="SHA-1 of our certificate (not its name)")
    parser.add_argument("--keychain", type=Path, metavar="PATH", help="the keychain that holds it")
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        raise SystemExit("Grillo.app is built on macOS only.")
    if (args.sign_identity is None) != (args.keychain is None):
        parser.error("--sign-identity and --keychain go together")
    if args.sign_identity is not None and not re.fullmatch(r"[0-9A-Fa-f]{40}", args.sign_identity):
        parser.error("--sign-identity is the SHA-1 of the certificate: 40 hexadecimal digits")
    print(build(args.output, args.sign_identity, args.keychain))
    return 0


if __name__ == "__main__":
    stop_like_ctrl_c()
    sys.exit(main())
