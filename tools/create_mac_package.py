# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Creates the Mac package of one architecture: Grillo.app, a standalone Python with the libraries, and the code.
On macOS, with uv and babel.

    python tools/create_mac_package.py X.Y.Z --arch arm64|x86_64 --python DIR --app Grillo.app --output DIR
        [--sign-identity SHA1 --keychain PATH] [--commit SHA] [--allow-dirty]

--python is a python-build-standalone 3.12 of that architecture, as `uv python install 3.12` leaves it (`uv python
find 3.12` says where): it is copied, never changed. --app is made by tools/create_mac_app.py. The libraries are those
of requirements-mac.lock, downloaded by uv for the architecture and for the oldest macOS Grillo.app runs on.

In Grillo-mac-ARCH-X.Y.Z.tar.gz: Grillo.app, python/, grillo/ with the compiled translations, avvio.py, mac-app.json,
nativo/liblouis/ for braille, install-grillo.sh, SOURCE_CODE.txt, THIRD_PARTY.md, LICENSE and licenses/. Before the
file takes its name, its Python is run from an extracted copy: it imports what Grillo cannot do without, and liblouis
translates with each of its tables. tools/sign_mac_package.py then signs it.
The build stops if a library has no license text, in its own folder or in licenses/, outside a git checkout, and if
something it packs from the folder is not committed (--allow-dirty builds anyway, and SOURCE_CODE.txt says so).

With our certificate (tools/generate_mac_certificate.py) the Python executable is signed with its own identifier, so
that the keychain goes on answering it from one package to the next. A package without it is for trials only."""

import argparse
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from create_mac_app import (ARCHITECTURES, IDENTIFIER, MINIMUM_MACOS, in_search_list, requirement, run,  # noqa: E402
                            stop_like_ctrl_c)
from publish_release import tracked  # noqa: E402

from grillo.version import APP_MAC, MAC_BASE, VERSION  # noqa: E402

LOCK = ROOT / "requirements-mac.lock"
INSTALL_SCRIPT = ROOT / "install-grillo.sh"
# Besides grillo/ and avvio.py, what the package takes from the folder.
OTHER_SOURCES = ("install-grillo.sh", "requirements-mac.lock", "licenses", "LICENSE", "THIRD_PARTY.md",
                 "nativo/liblouis")
PYTHON_IDENTIFIER = IDENTIFIER + ".python"
PYTHON = Path("python") / "bin" / "python3.12"
TARGETS = {"arm64": "aarch64-apple-darwin", "x86_64": "x86_64-apple-darwin"}  # as uv names them
FROM_SOURCE = ("pyperclip",)  # it has no wheel: pure Python, the same on both architectures
# Imported from the finished package: what Grillo cannot do without, and the libraries pinned to an older version or
# pruned. Importing them opens no window and asks no permission.
CHECK = ("import grillo.version, PySide6, AppKit, Quartz, sounddevice, onnxruntime, cv2, av, faster_whisper, piper, "
         "kokoro_onnx, rapidocr, nacl, AVFoundation, Vision; "
         # and liblouis translates with each table: without it braille falls back on its own, and nobody would know
         "from grillo.braille_translate import Louis, TABLES; [Louis(table)('Grillo 1') for table in TABLES]")
LIBLOUIS = ROOT / "nativo" / "liblouis"
LICENSES = ROOT / "licenses"
LGPL = ("lgpl-3.0.txt", "gpl-3.0.txt")  # LGPL-3.0 is written as additions to GPL-3.0
# The texts in licenses/ of the libraries whose Mac package carries none; every pyobjc-* has pyobjc.txt.
LICENSE_TEXTS = {"ctranslate2": ("ctranslate2.txt",), "espeakng-loader": ("espeakng-loader.txt",),
                 "flatbuffers": ("flatbuffers.txt",), "onnxruntime": ("onnxruntime.txt",),
                 "pyserial": ("pyserial.txt",), "pyside6-essentials": LGPL, "shiboken6": LGPL,
                 "tokenizers": ("tokenizers.txt",)}
# Of the standalone Python, what Grillo never uses: building extensions, Tk, pip and the other commands.
STDLIB_SKIP = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "config-*", "EXTERNALLY-MANAGED",
               "lib-dynload/_tkinter*", "site-packages/pip", "site-packages/pip-*.dist-info")
PYTHON_SKIP = ("include", "share", "lib/pkgconfig", "lib/tcl*", "lib/tk*", "lib/itcl*", "lib/thread*", "lib/libtcl*")
COMMANDS = ("python", "python3", "python3.12")
KEY_SUFFIXES = (".key", ".p12", ".pfx", ".keychain", ".keychain-db", ".log")
MACH_O = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")

SOURCE_CODE = """Grillo {version}
The source code of this package is at https://github.com/digitARTI/Grillo
commit {commit}
License: GNU General Public License version 3 or later (file LICENSE).
The licenses of libraries and models are in THIRD_PARTY.md.

Il codice sorgente di questo pacchetto è su https://github.com/digitARTI/Grillo, al commit indicato sopra.
Licenza: GNU General Public License versione 3 o successiva (file LICENSE).
Le licenze di librerie e modelli sono in THIRD_PARTY.md.
"""


def log(msg: str) -> None:
    print(msg, flush=True)


def package_name(version: str, arch: str) -> str:
    return f"Grillo-mac-{arch}-{version}.tar.gz"


def is_mach_o(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(4) in MACH_O


def check_inputs(version: str, arch: str, python: Path, app: Path) -> None:
    if arch not in TARGETS:
        raise SystemExit(f"{arch} is not an architecture of a Mac package: {' or '.join(ARCHITECTURES)}")
    if version != VERSION:
        raise SystemExit(f"The code here is version {VERSION} (grillo/version.py), not {version}")
    binary = python / "bin" / "python3.12"
    if not binary.is_file():
        raise SystemExit(f"{python} is not a standalone Python: it has no bin/python3.12")
    if sys.platform == "darwin" and is_mach_o(binary) and arch not in run("/usr/bin/lipo", "-archs", binary).split():
        raise SystemExit(f"{binary} is not a Python for {arch}")
    try:
        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError) as e:
        raise SystemExit(f"{app} is not Grillo.app: {e}") from None
    if info.get("CFBundleIdentifier") != IDENTIFIER:
        raise SystemExit(f"{app} is not {IDENTIFIER}")
    if info.get("CFBundleVersion") != str(APP_MAC):
        raise SystemExit(f"{app} is version {info.get('CFBundleVersion')}, APP_MAC is {APP_MAC}: build it again")


def run_tool(*command, env: dict | None = None) -> None:
    """A long command: what it says goes straight to the terminal."""
    if subprocess.run([str(c) for c in command], env=env).returncode:
        raise SystemExit(f"{Path(str(command[0])).name} {command[1]} {command[2]} failed")


def install_libraries(python: Path, lock: Path, arch: str, uv: str) -> None:
    """The libraries of the lock in this Python's site-packages: exactly those, built for the architecture and for
    the oldest macOS of Grillo.app, whatever this computer is."""
    lines = lock.read_text(encoding="utf-8").splitlines()
    if not any(ln.strip() and not ln.lstrip().startswith("#") for ln in lines):
        return
    # No UV_* of whoever builds: --no-config leaves them, and one could name another index.
    env = {name: value for name, value in os.environ.items() if not name.startswith("UV_")}
    env["MACOSX_DEPLOYMENT_TARGET"] = MINIMUM_MACOS
    source = [part for name in FROM_SOURCE for part in ("--no-binary", name)]
    run_tool(uv, "pip", "install", "--no-config", "--python", python, "--python-platform", TARGETS[arch],
             "--only-binary", ":all:", *source, "--no-deps", "--link-mode", "copy", "--requirements", lock, env=env)
    run_tool(uv, "pip", "check", "--no-config", "--python", python, env=env)  # nothing the lock forgot


def remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def holds_code(folder: Path) -> bool:
    return any(p.suffix in (".py", ".so") for p in folder.rglob("*"))


def prune(python: Path) -> None:
    """Without the tests, the documentation and the caches."""
    stdlib = python / "lib" / "python3.12"
    for base, patterns in ((python, PYTHON_SKIP), (stdlib, STDLIB_SKIP)):
        for pattern in patterns:
            for path in list(base.glob(pattern)):
                remove(path)
    for path in (python / "bin").glob("*"):
        if path.name not in COMMANDS:  # their first line names the folder they were installed in
            remove(path)
    for folder in sorted((p for p in python.rglob("*") if p.is_dir() and not p.is_symlink()),
                         key=lambda p: len(p.parts), reverse=True):
        if any(part.endswith(".dist-info") for part in folder.relative_to(python).parts):
            continue  # the licenses of the libraries are there
        if folder.name in ("__pycache__", "tests", "test") or (folder.name in ("docs", "doc")
                                                               and not holds_code(folder)):
            shutil.rmtree(folder)


def without_license(site: Path) -> list[str]:
    """The libraries installed in this site-packages that have no license text: none in their dist-info folder, and
    not all of theirs in licenses/."""
    without = []
    for folder in site.glob("*.dist-info"):
        name = re.sub(r"[-_.]+", "-", folder.name.removesuffix(".dist-info").rsplit("-", 1)[0]).lower()
        if any(p.is_file() and re.search(r"licen[cs]e|copying", p.name, re.IGNORECASE) for p in folder.rglob("*")):
            continue
        texts = LICENSE_TEXTS.get(name, ("pyobjc.txt",) if name.startswith("pyobjc-") else ())
        if not texts or not all((LICENSES / text).is_file() for text in texts):
            without.append(name)
    return sorted(without)


def uncommitted(repo: Path) -> list[str]:
    """What the package takes from the folder that differs from the commit: of grillo/ and avvio.py what git knows
    (only that is copied), and of the rest also the files git does not know."""
    def status(untracked: str, *paths: str) -> list[str]:
        command = ["git", "-C", str(repo), "status", "--porcelain", f"--untracked-files={untracked}", "--", *paths]
        try:
            out = subprocess.run(command, capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as e:
            why = (getattr(e, "stderr", "") or str(e)).strip()
            raise SystemExit(f"Cannot tell what is committed, build from a git checkout: {why}") from None
        return [line[3:] for line in out.splitlines() if line]

    return sorted(status("no", "grillo", "avvio.py") + status("all", *OTHER_SOURCES))


def forget_the_builder(copy: Path, original: Path) -> None:
    """uv writes the folder it installed Python in (under the builder's home) into sysconfig's data and into the
    install name of libpython: the placeholder of python-build-standalone takes its place."""
    library = copy / "lib" / "libpython3.12.dylib"
    if sys.platform == "darwin" and library.is_file() and is_mach_o(library):
        run("/usr/bin/install_name_tool", "-id", "/install/lib/libpython3.12.dylib", library)
        run("/usr/bin/codesign", "--force", "--sign", "-", library)  # the change broke the signature it had
    for data in (copy / "lib" / "python3.12").glob("_sysconfigdata*.py"):
        text = data.read_bytes().decode("utf-8")  # as bytes: its line endings stay as they are
        # Full paths only: replaced as bare text, a relative one would change what merely looks like it.
        for folder in sorted({str(original.absolute()), str(original.resolve())}, key=len, reverse=True):
            text = text.replace(folder, "/install")
        data.write_bytes(text.encode("utf-8"))


def copy_code(repo: Path, out: Path) -> None:
    """The files of grillo/ that git knows (no caches, no forgotten secrets), with the translations compiled now."""
    from i18n import compiled

    for name in tracked(repo):
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo / name, target)
    catalogs = list((out / "grillo" / "locale").glob("*/LC_MESSAGES/grillo.po"))
    if not catalogs:
        raise SystemExit("There are no translations in grillo/locale: Grillo would speak only English")
    for po in catalogs:
        po.with_suffix(".mo").write_bytes(compiled(po, po.parent.parent.name))


def copy_liblouis(out: Path) -> None:
    """liblouis for braille (grillo/braille_translate.py): the library of the Mac, the tables and the license (LGPL: a
    file of its own, that whoever wants to can replace). Not the one of Windows."""
    target = out / "nativo" / "liblouis"
    target.mkdir(parents=True)
    for name in ("liblouis.dylib", "COPYING.LESSER"):
        if not (LIBLOUIS / name).is_file():
            raise SystemExit(f"{LIBLOUIS / name} is missing: braille would have only the fallback table")
        shutil.copyfile(LIBLOUIS / name, target / name)
    if not (LIBLOUIS / "tables").is_dir():
        raise SystemExit(f"{LIBLOUIS / 'tables'} is missing: liblouis does nothing without its tables")
    shutil.copytree(LIBLOUIS / "tables", target / "tables")


def check_liblouis(library: Path, arch: str) -> None:
    """It is for this architecture and its signature is whole: Apple silicon does not load a library without one. As the
    other libraries of the package, it does not need our certificate."""
    if not is_mach_o(library):
        raise SystemExit(f"{library.name} is not a library of macOS")
    if arch not in run("/usr/bin/lipo", "-archs", library).split():
        raise SystemExit(f"{library.name} is not for {arch}: build it with nativo/liblouis/build_mac.sh")
    run("/usr/bin/codesign", "--verify", "--strict", "--all-architectures", library)


def package_problem(folder: Path) -> str | None:
    """Why the folder must not be packed: a .env, a key or a log in it, a link that leaves it, or the path of the
    home folder of who builds it (it has their name)."""
    inside = folder.resolve()
    home = str(Path.home()).encode() + os.sep.encode()
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_symlink():
            if not path.resolve().is_relative_to(inside):
                return f"{name} is a link to something outside the package"
        elif path.is_file():
            if path.name == ".env" or path.name.startswith(".env.") or path.suffix.lower() in KEY_SUFFIXES:
                return f"{name} must not be in a package (settings, key or log)"
            data = path.read_bytes()
            if path.suffix.lower() == ".pem" and b"PRIVATE KEY" in data:
                return f"{name} is a private key"
            if home in data:
                return f"{name} holds the path of your home folder"
    return None


def sign_python(python: Path, identity: str, keychain: Path) -> None:
    with in_search_list(keychain):
        run("/usr/bin/codesign", "--force", "--identifier", PYTHON_IDENTIFIER, "--timestamp=none",
            "--sign", identity, "--keychain", keychain.resolve(), python)
    expected = f'identifier "{PYTHON_IDENTIFIER}" and certificate leaf = H"{identity.lower()}"'
    if requirement(python) != expected:
        raise SystemExit(f"The requirement of the signed Python is {requirement(python)!r}, not {expected!r}")
    run("/usr/bin/codesign", "--verify", "--strict", python)


def check_app(app: Path, identity: str | None) -> None:
    """The copy of the app is still signed, and with our certificate if the Python is."""
    if sys.platform != "darwin" or not is_mach_o(app / "Contents" / "MacOS" / "Grillo"):
        return
    run("/usr/bin/codesign", "--verify", "--strict", app)
    if identity and requirement(app) != f'identifier "{IDENTIFIER}" and certificate leaf = H"{identity.lower()}"':
        raise SystemExit(f"{app.name} is not signed with that certificate: build it with tools/create_mac_app.py")


def write_archive(folder: Path, archive: Path) -> None:
    def anonymous(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
        name = info.name.rsplit("/", 1)[-1]
        if name == ".DS_Store" or name.startswith("._"):  # what macOS leaves beside files
            return None
        info.uid, info.gid, info.uname, info.gname = 0, 0, "", ""  # not the name of who built it
        return info

    # 6, not the 9 of tarfile: several times faster on hundreds of MB, for about one per cent more
    with tarfile.open(archive, "w:gz", compresslevel=6) as t:
        for item in sorted(folder.iterdir()):
            t.add(item, item.name, filter=anonymous)


def check_imports(package: Path) -> None:
    """The Python of the package, from an extracted copy of it, imports what Grillo cannot do without."""
    with tempfile.TemporaryDirectory(prefix=".grillo-check-", dir=package.parent) as temporary:
        with tarfile.open(package) as t:
            t.extractall(temporary, filter="data")
        r = subprocess.run([str(Path(temporary) / PYTHON), "-E", "-s", "-B", "-c", CHECK], cwd=temporary,
                           capture_output=True, text=True, errors="replace")
        if r.returncode:
            raise SystemExit(f"The Python of the package cannot {CHECK}:\n{(r.stderr or r.stdout).strip()}")


def build(version: str, arch: str, python: Path, app: Path, output: Path, lock: Path = LOCK, commit: str = "",
          identity: str | None = None, keychain: Path | None = None, uv: str = "uv",
          allow_dirty: bool = False) -> Path:
    """OUTPUT/Grillo-mac-ARCH-X.Y.Z.tar.gz. It takes that name only when it is complete and checked."""
    check_inputs(version, arch, python, app)
    commit = commit or subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True,
                                      text=True).stdout.strip() or "unknown"
    if changed := uncommitted(ROOT):
        if not allow_dirty:
            raise SystemExit(f"Not committed: {', '.join(changed)}. SOURCE_CODE.txt names a commit: commit first "
                             "(or --allow-dirty, for a trial).")
        commit += ", plus uncommitted changes"
    output.mkdir(parents=True, exist_ok=True)
    package = output / package_name(version, arch)
    with tempfile.TemporaryDirectory(prefix=".grillo-mac-", dir=output) as temporary:
        out = Path(temporary) / "package"
        out.mkdir()
        log(f"Python from {python.resolve()}")
        shutil.copytree(python.resolve(), out / "python", symlinks=True)
        (out / "python" / "lib" / "python3.12" / "EXTERNALLY-MANAGED").unlink(missing_ok=True)
        log(f"Libraries of {lock.name} for {arch}, macOS {MINIMUM_MACOS}")
        install_libraries(out / PYTHON, lock, arch, uv)
        prune(out / "python")
        if missing := without_license(out / "python" / "lib" / "python3.12" / "site-packages"):
            raise SystemExit("No license text, in their dist-info or in licenses/: " + ", ".join(missing))
        forget_the_builder(out / "python", python)
        log("Grillo.app and the code")
        shutil.copytree(app, out / "Grillo.app", symlinks=True)
        check_app(out / "Grillo.app", identity)
        copy_code(ROOT, out)
        copy_liblouis(out)
        check_liblouis(out / "nativo" / "liblouis" / "liblouis.dylib", arch)
        shutil.copyfile(ROOT / "avvio.py", out / "avvio.py")
        (out / "mac-app.json").write_text(json.dumps({"base_mac": MAC_BASE, "arch": arch, "app_mac": APP_MAC}),
                                          encoding="utf-8")
        if INSTALL_SCRIPT.is_file():
            shutil.copyfile(INSTALL_SCRIPT, out / "install-grillo.sh")
            (out / "install-grillo.sh").chmod(0o755)
        else:
            log(f"WARNING: no install-grillo.sh at {INSTALL_SCRIPT}: this package cannot be released")
        (out / "SOURCE_CODE.txt").write_bytes(SOURCE_CODE.format(version=version, commit=commit).encode("utf-8"))
        for name in ("LICENSE", "THIRD_PARTY.md"):  # GPL and LGPL obligations: the license travels with the files
            shutil.copyfile(ROOT / name, out / name)
        shutil.copytree(ROOT / "licenses", out / "licenses")  # of the libraries whose package carries none
        if identity is None:
            log("WARNING: Python is not signed with our certificate: this package is for trials only")
        else:
            sign_python(out / PYTHON, identity, keychain)
        if problem := package_problem(out):
            raise SystemExit("The package is wrong: " + problem)
        log("Compressing")
        archive = Path(temporary) / package.name
        write_archive(out, archive)
        shutil.rmtree(out)  # the check extracts it again: not two copies on the disk
        log(f"Checking: {CHECK}")
        check_imports(archive)
        archive.replace(package)
    log(f"Package ready: {package} ({package.stat().st_size / 2**20:.0f} MB)")
    return package


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create the Mac package of one architecture.")
    parser.add_argument("version")
    parser.add_argument("--arch", required=True, choices=ARCHITECTURES)
    parser.add_argument("--python", type=Path, required=True, metavar="DIR", help="python-build-standalone 3.12")
    parser.add_argument("--app", type=Path, required=True, help="Grillo.app made by tools/create_mac_app.py")
    parser.add_argument("--output", type=Path, required=True, metavar="DIR", help="where the package goes")
    parser.add_argument("--sign-identity", metavar="SHA1", help="SHA-1 of our certificate (not its name)")
    parser.add_argument("--keychain", type=Path, metavar="PATH", help="the keychain that holds it")
    parser.add_argument("--commit", default="", help="the commit of github.com/digitARTI/Grillo the code comes from "
                        "(for SOURCE_CODE.txt; by default the one of this folder)")
    parser.add_argument("--allow-dirty", action="store_true", help="build with changes that are not "
                        "committed, and say so in SOURCE_CODE.txt")
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        raise SystemExit("The Mac package is built on macOS only.")
    if (args.sign_identity is None) != (args.keychain is None):
        parser.error("--sign-identity and --keychain go together")
    if args.sign_identity is not None and not re.fullmatch(r"[0-9A-Fa-f]{40}", args.sign_identity):
        parser.error("--sign-identity is the SHA-1 of the certificate: 40 hexadecimal digits")
    uv = shutil.which("uv")
    if uv is None:
        raise SystemExit("uv is needed to install the libraries: https://docs.astral.sh/uv/")
    build(args.version, args.arch, args.python, args.app, args.output.resolve(), commit=args.commit,
          identity=args.sign_identity, keychain=args.keychain, uv=uv, allow_dirty=args.allow_dirty)
    return 0


if __name__ == "__main__":
    stop_like_ctrl_c()
    sys.exit(main())
