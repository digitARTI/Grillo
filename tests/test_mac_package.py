# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The Mac package (tools/create_mac_package.py), its signing (tools/sign_mac_package.py) and the lock of its libraries.

The package is built from a fake tree: a fake «Python», a fake Grillo.app, an empty lock. Nothing is downloaded or
installed, and nothing needs git (the suite also runs on a copy of the code without it). What needs macOS (codesign,
openssl of the system, a shell script as Python) is skipped elsewhere. Keys and
certificates are temporary, in tmp_path; the keychain search list, which signing has to change, is compared before
and after."""

import hashlib
import json
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import create_mac_app  # noqa: E402
import create_mac_package  # noqa: E402
import generate_mac_certificate  # noqa: E402
import generate_third_party  # noqa: E402
import i18n  # noqa: E402
import sign_mac_package  # noqa: E402

from grillo import aggiorna  # noqa: E402
from grillo.version import APP_MAC, MAC_BASE, VERSION  # noqa: E402

MAC = pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
WAIT = 120
COMMIT = "0123456789abcdef0123456789abcdef01234567"
TOP = {"Grillo.app", "python", "grillo", "avvio.py", "mac-app.json", "install-grillo.sh", "SOURCE_CODE.txt",
       "THIRD_PARTY.md", "LICENSE", "licenses", "nativo"}
SITE = "python/lib/python3.12/site-packages"


def write(path: Path, text: str = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def fake_python(folder: Path) -> Path:
    write(folder / "bin" / "python3.12", "#!/bin/sh\nexit 0\n").chmod(0o755)
    write(folder / "bin" / "pip3", f"#!{folder}/bin/python3.12\n")
    lib = folder / "lib" / "python3.12"
    write(lib / "EXTERNALLY-MANAGED")
    write(lib / "os.py")
    write(lib / "LICENSE.txt", "license")
    write(lib / "_sysconfigdata__darwin_darwin.py", f"prefix = '{folder}'\n")
    for name in ("test/test_os.py", "idlelib/idle.py", "tkinter/__init__.py", "ensurepip/__init__.py",
                 "__pycache__/os.cpython-312.pyc", "config-3.12-darwin/Makefile", "site-packages/pip/__init__.py",
                 "json/__init__.py"):
        write(lib / name)
    write(folder / "lib" / "libpython3.12.dylib")
    write(folder / "lib" / "libtcl9.0.dylib")
    write(folder / "lib" / "tk9.0" / "tk.tcl")
    write(folder / "lib" / "pkgconfig" / "python3.pc", f"prefix={folder}\n")
    write(folder / "include" / "python3.12" / "Python.h")
    write(folder / "share" / "man" / "man1" / "python3.1")
    return folder


def files_of_grillo(repo: Path) -> list[str]:
    """Stands for publish_release.tracked(), which asks git: a copy of the code may have no repository."""
    return sorted(p.relative_to(repo).as_posix() for p in (repo / "grillo").rglob("*")
                  if p.is_file() and not p.name.startswith(".") and "__pycache__" not in p.parts)


def fake_app(folder: Path, app_mac: int = APP_MAC, identifier: str = "it.digitarti.grillo") -> Path:
    app = folder / "Grillo.app"
    write(app / "Contents" / "MacOS" / "Grillo", "launcher")
    (app / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps({"CFBundleIdentifier": identifier, "CFBundleVersion": str(app_mac)}))
    return app


def fake_liblouis(folder: Path) -> Path:
    for name in ("liblouis.dylib", "liblouis.dll", "build_mac.sh", "README.md", "COPYING.LESSER", "tables/it.utb",
                 "tables/en.ctb"):
        write(folder / name, name)
    return folder


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """The fake inputs, with the install script stubbed; the import check, which runs Python, is not run."""
    monkeypatch.setattr(create_mac_package, "check_imports", lambda package: None)
    script = write(tmp_path / "in" / "install-grillo.sh", "#!/bin/bash\n# stub\n")
    monkeypatch.setattr(create_mac_package, "INSTALL_SCRIPT", script)
    monkeypatch.setattr(create_mac_package, "uncommitted", lambda repo: [])  # whatever this checkout holds
    monkeypatch.setattr(create_mac_package, "tracked", files_of_grillo)
    monkeypatch.setattr(create_mac_package, "check_liblouis", lambda library, arch: None)
    monkeypatch.setattr(create_mac_package, "LIBLOUIS", fake_liblouis(tmp_path / "in" / "liblouis"))

    class Tree:
        python = fake_python(tmp_path / "in" / "python")
        app = fake_app(tmp_path / "in")
        lock = write(tmp_path / "in" / "empty.lock", "# nothing\n")
        output = tmp_path / "out"

        def build(self, **more):
            args = {"version": VERSION, "arch": "arm64", "python": self.python, "app": self.app,
                    "output": self.output, "lock": self.lock, "commit": COMMIT, **more}
            return create_mac_package.build(**args)

    return Tree()


def names(package: Path) -> list[str]:
    with tarfile.open(package) as t:
        return t.getnames()


def content(package: Path, name: str) -> bytes:
    with tarfile.open(package) as t:
        return t.extractfile(name).read()


# --- the package ------------------------------------------------------------------------------------------

def test_the_name_and_the_top_of_the_package(tree):
    package = tree.build()
    assert package == tree.output / f"Grillo-mac-arm64-{VERSION}.tar.gz"
    assert {n.split("/")[0] for n in names(package)} == TOP
    assert [p.name for p in tree.output.iterdir()] == [package.name]  # no leftover of the build


@pytest.mark.parametrize("arch", ["arm64", "x86_64"])
def test_mac_app_json(tree, arch):
    package = tree.build(arch=arch)
    assert package.name == f"Grillo-mac-{arch}-{VERSION}.tar.gz"
    assert json.loads(content(package, "mac-app.json")) == {"base_mac": MAC_BASE, "arch": arch, "app_mac": APP_MAC}


def test_the_code_the_launcher_and_the_texts(tree):
    package = tree.build()
    inside = names(package)
    assert "grillo/__init__.py" in inside and "grillo/mac/app_install.py" in inside
    assert "grillo/locale/it/LC_MESSAGES/grillo.mo" in inside
    assert content(package, "avvio.py") == (ROOT / "avvio.py").read_bytes()
    assert content(package, "install-grillo.sh") == b"#!/bin/bash\n# stub\n"
    source = content(package, "SOURCE_CODE.txt").decode("utf-8")
    assert VERSION in source and COMMIT in source and "\r" not in source
    assert content(package, "THIRD_PARTY.md") == (ROOT / "THIRD_PARTY.md").read_bytes()


def test_liblouis_with_only_what_the_mac_needs(tree):
    assert sorted(n for n in names(tree.build()) if n.startswith("nativo")) == [
        "nativo", "nativo/liblouis", "nativo/liblouis/COPYING.LESSER", "nativo/liblouis/liblouis.dylib",
        "nativo/liblouis/tables", "nativo/liblouis/tables/en.ctb", "nativo/liblouis/tables/it.utb"]


@pytest.mark.parametrize("gone", ["liblouis.dylib", "COPYING.LESSER", "tables"])
def test_without_a_part_of_liblouis_nothing_is_built(tree, gone):
    create_mac_package.remove(create_mac_package.LIBLOUIS / gone)
    with pytest.raises(SystemExit, match=gone):
        tree.build()
    assert list(tree.output.glob("*.tar.gz")) == []


@MAC
def test_the_liblouis_of_the_repository_is_for_both_chips_and_signed(tmp_path):
    library = create_mac_package.LIBLOUIS / "liblouis.dylib"
    for arch in ("arm64", "x86_64"):
        create_mac_package.check_liblouis(library, arch)
    thin = tmp_path / "liblouis.dylib"
    subprocess.run(["/usr/bin/lipo", library, "-thin", "x86_64", "-output", thin], check=True, timeout=WAIT)
    with pytest.raises(SystemExit, match="arm64"):
        create_mac_package.check_liblouis(thin, "arm64")
    spoiled = tmp_path / "spoiled.dylib"
    data = bytearray(library.read_bytes())
    data[len(data) // 4] ^= 1
    spoiled.write_bytes(data)
    with pytest.raises(SystemExit):
        create_mac_package.check_liblouis(spoiled, "x86_64")
        create_mac_package.check_liblouis(spoiled, "arm64")
    with pytest.raises(SystemExit, match="not a library"):
        create_mac_package.check_liblouis(write(tmp_path / "text.dylib", "text"), "arm64")


@MAC
def test_the_check_of_the_package_translates_with_every_table(tmp_path):
    """The command that runs in the finished package, here on the code and the liblouis of the repository."""
    shutil.copytree(ROOT / "grillo", tmp_path / "grillo", ignore=shutil.ignore_patterns("__pycache__"))
    create_mac_package.copy_liblouis(tmp_path)
    braille = create_mac_package.CHECK.partition("; ")[2]
    command = [sys.executable, "-E", "-s", "-B", "-c", braille]
    assert subprocess.run(command, cwd=tmp_path, capture_output=True, timeout=WAIT).returncode == 0
    (tmp_path / "nativo" / "liblouis" / "tables" / "en-ueb-g1.ctb").unlink()
    assert subprocess.run(command, cwd=tmp_path, capture_output=True, timeout=WAIT).returncode != 0


def test_the_translations_are_compiled_from_the_catalogs(tree, tmp_path, monkeypatch):
    stale = tmp_path / "stale"
    for name in ("grillo/__init__.py", "grillo/locale/it/LC_MESSAGES/grillo.po"):
        (stale / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, stale / name)
    write(stale / "grillo/locale/it/LC_MESSAGES/grillo.mo", "stale")
    monkeypatch.setattr(create_mac_package, "tracked", lambda repo: [
        "grillo/__init__.py", "grillo/locale/it/LC_MESSAGES/grillo.po", "grillo/locale/it/LC_MESSAGES/grillo.mo"])
    out = tmp_path / "copy"
    create_mac_package.copy_code(stale, out)
    packed = (out / "grillo/locale/it/LC_MESSAGES/grillo.mo").read_bytes()
    # Not the .mo of the repository: its header names the version of Babel that compiled it.
    assert packed == i18n.compiled(ROOT / "grillo/locale/it/LC_MESSAGES/grillo.po", "it")


def test_python_without_tests_documentation_caches_and_the_mark_of_uv(tree):
    inside = names(tree.build())
    assert "python/bin/python3.12" in inside and "python/lib/libpython3.12.dylib" in inside
    assert "python/lib/python3.12/json/__init__.py" in inside and "python/lib/python3.12/LICENSE.txt" in inside
    unwanted = re.compile(r"__pycache__|EXTERNALLY-MANAGED|^python/(include|share|lib/pkgconfig|lib/tk|lib/libtcl)"
                          r"|^python/lib/python3\.12/(test|idlelib|tkinter|ensurepip|config-)"
                          r"|site-packages/pip|^python/bin/pip")
    assert [n for n in inside if unwanted.search(n)] == []
    assert (tree.python / "lib" / "python3.12" / "EXTERNALLY-MANAGED").exists()  # the given Python is not touched


def test_the_folder_of_the_builder_is_not_in_the_package(tree):
    package = tree.build()
    assert str(tree.python) not in content(package, "python/lib/python3.12/_sysconfigdata__darwin_darwin.py").decode()
    with tarfile.open(package) as t:
        assert {(m.uid, m.gid, m.uname, m.gname) for m in t.getmembers()} == {(0, 0, "", "")}


def test_a_file_with_the_home_folder_of_the_builder_is_refused(tree):
    write(tree.app / "Contents" / "notes.txt", f"built in {Path.home() / 'somewhere'}")
    with pytest.raises(SystemExit, match="home folder"):
        tree.build()


@MAC
def test_the_install_name_of_libpython_does_not_say_where_uv_put_it(tree, tmp_path):
    """uv writes the folder it installed Python in into the library's install name."""
    library = tree.python / "lib" / "libpython3.12.dylib"
    source = write(tmp_path / "empty.c", "int grillo(void) { return 0; }\n")
    subprocess.run(["/usr/bin/clang", "-dynamiclib", "-install_name", str(library), "-o", str(library), str(source)],
                   check=True, capture_output=True, timeout=WAIT)
    package = tree.build()
    built = tmp_path / "libpython3.12.dylib"
    built.write_bytes(content(package, "python/lib/libpython3.12.dylib"))
    shown = subprocess.run(["/usr/bin/otool", "-D", str(built)], check=True, capture_output=True, text=True,
                           timeout=WAIT).stdout.splitlines()
    assert shown[-1] == "/install/lib/libpython3.12.dylib"
    assert str(tree.python).encode() not in built.read_bytes()
    subprocess.run(["/usr/bin/codesign", "--verify", str(built)], check=True, capture_output=True, timeout=WAIT)


@pytest.mark.parametrize("folder,given", [("in", "python"), ("in/python", ".")])
def test_a_relative_python_is_read_as_its_full_path(tree, tmp_path, monkeypatch, folder, given):
    """Replaced as bare text, «python» turned /x/lib/python3.12 into /x/lib//install3.12, and «.» every dot."""
    # both line endings, which must stay as they are
    text = f"prefix = '{tree.python}'\nstdlib = '{tree.python}/lib/python3.12'\r\nso = 'a.b'\n"
    write(tree.python / "lib" / "python3.12" / "_sysconfigdata__darwin_darwin.py", text)
    monkeypatch.chdir(tmp_path / folder)
    package = tree.build(python=Path(given))
    assert content(package, "python/lib/python3.12/_sysconfigdata__darwin_darwin.py").decode() == text.replace(
        str(tree.python), "/install")


def dist_info(site: Path, name: str, *files: str) -> None:
    write(site / f"{name}.dist-info" / "METADATA")
    for file in files:
        write(site / f"{name}.dist-info" / file)


def test_a_library_without_a_license_text_stops_the_build(tree, tmp_path, monkeypatch):
    site = tree.python / "lib" / "python3.12" / "site-packages"
    dist_info(site, "with_one-1.0", "licenses/LICENSE.txt")
    dist_info(site, "old_style-1.0", "COPYING")
    dist_info(site, "No.Text-2.0", "AUTHORS", "licenses/AUTHORS")
    dist_info(site, "pyobjc_framework_Vision-13.1")
    dist_info(site, "PySide6_Essentials-6.0")
    dist_info(site, "shiboken6-6.0")
    with pytest.raises(SystemExit, match="license") as stopped:
        tree.build()
    assert str(stopped.value).endswith(": no-text")
    monkeypatch.setattr(create_mac_package, "LICENSES", tmp_path / "none")
    assert create_mac_package.without_license(site) == ["no-text", "pyobjc-framework-vision", "pyside6-essentials",
                                                        "shiboken6"]


def test_the_license_texts_that_the_libraries_do_not_carry():
    def text(name):
        return (ROOT / "licenses" / name).read_text(encoding="utf-8")

    assert "GNU LESSER GENERAL PUBLIC LICENSE" in text("lgpl-3.0.txt") and "Version 3" in text("lgpl-3.0.txt")
    assert text("gpl-3.0.txt") == (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Ronald Oussoren" in text("pyobjc.txt") and "Permission is hereby granted" in text("pyobjc.txt")
    assert "Microsoft Corporation" in text("onnxruntime.txt")


def test_the_check_imports_the_libraries_that_are_pinned_or_pruned():
    imported = set(re.split(r"[\s,]+", create_mac_package.CHECK.partition("; ")[0].removeprefix("import ")))
    assert {"onnxruntime", "cv2", "av", "faster_whisper", "piper", "kokoro_onnx", "rapidocr", "nacl",
            "AVFoundation", "Vision"} <= imported


def test_uncommitted_code_is_refused_or_said(tree, monkeypatch):
    monkeypatch.setattr(create_mac_package, "uncommitted", lambda repo: ["grillo/reader.py"])
    with pytest.raises(SystemExit, match="grillo/reader.py"):
        tree.build()
    package = tree.build(allow_dirty=True)
    assert f"{COMMIT}, plus uncommitted changes" in content(package, "SOURCE_CODE.txt").decode("utf-8")


def test_a_clean_tree_says_only_the_commit(tree):
    assert "uncommitted" not in content(tree.build(), "SOURCE_CODE.txt").decode("utf-8")


def git_in(folder: Path):
    def git(*args):
        subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], check=True, capture_output=True, timeout=WAIT)

    return git


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_what_counts_as_uncommitted(tmp_path):
    git = git_in(tmp_path)
    packed = ("avvio.py", "install-grillo.sh", "requirements-mac.lock", "LICENSE", "THIRD_PARTY.md", "licenses/a.txt",
              "nativo/liblouis/liblouis.dylib")
    for name in ("grillo/a.py", "other.py", *packed):
        write(tmp_path / name)
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "x")
    write(tmp_path / "other.py", "changed")
    write(tmp_path / "grillo" / "untracked.py")  # not packed: only what git knows is
    assert create_mac_package.uncommitted(tmp_path) == []
    for name in ("grillo/a.py", *packed):
        write(tmp_path / name, "changed")
    assert create_mac_package.uncommitted(tmp_path) == sorted(["grillo/a.py", *packed])


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_an_install_script_git_does_not_know_is_uncommitted(tmp_path):
    git = git_in(tmp_path)
    write(tmp_path / "avvio.py")
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "x")
    write(tmp_path / "install-grillo.sh")  # copied into the package as it is on disk
    write(tmp_path / "licenses" / "new.txt")  # licenses/ is copied whole
    assert create_mac_package.uncommitted(tmp_path) == ["install-grillo.sh", "licenses/new.txt"]


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_outside_a_git_checkout_nothing_is_built(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(SystemExit, match="git checkout"):
        create_mac_package.uncommitted(tmp_path)


def test_without_git_nothing_is_built(tmp_path, monkeypatch):
    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(create_mac_package.subprocess, "run", no_git)
    with pytest.raises(SystemExit, match="git checkout"):
        create_mac_package.uncommitted(tmp_path)


def test_the_package_holds_the_install_script_of_the_repository(tree, monkeypatch):
    """The copy inside the package is the one the two signatures cover, and the one Grillo plus U runs."""
    script = ROOT / "install-grillo.sh"
    monkeypatch.setattr(create_mac_package, "INSTALL_SCRIPT", script)
    assert content(tree.build(), "install-grillo.sh") == script.read_bytes()


def test_the_shadow_files_of_macos_are_not_packed(tree):
    write(tree.python / "lib" / "python3.12" / "json" / "._decoder.py")
    write(tree.app / "Contents" / "._Info.plist")
    write(tree.app / "._Contents" / "x")
    assert [n for n in names(tree.build()) if "/._" in n] == []


def test_the_install_does_not_take_the_settings_of_uv_from_the_environment(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(create_mac_package, "run_tool", lambda *c, env=None: calls.append(env))
    monkeypatch.setenv("UV_INDEX_URL", "https://example.invalid/simple")
    monkeypatch.setenv("UV_EXTRA_INDEX_URL", "https://example.invalid/more")
    monkeypatch.setenv("GRILLO_PROBE", "kept")
    create_mac_package.install_libraries(tmp_path / "python", write(tmp_path / "lock", "six==1.17.0\n"), "arm64", "uv")
    assert len(calls) == 2
    for env in calls:
        assert not [name for name in env if name.startswith("UV_")]
        assert env["GRILLO_PROBE"] == "kept"


def test_libraries_lose_their_tests_and_their_documentation(tmp_path):
    site = tmp_path / "python" / "lib" / "python3.12" / "site-packages"
    for name in ("lib/__init__.py", "lib/tests/test_a.py", "lib/test/test_b.py", "lib/docs/index.rst",
                 "lib/doc/service.py", "lib/__pycache__/a.pyc", "lib-1.dist-info/licenses/docs/LICENSE",
                 "lib-1.dist-info/licenses/test/LICENSE"):
        write(site / name)
    create_mac_package.prune(tmp_path / "python")
    left = sorted(p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file())
    assert left == ["lib-1.dist-info/licenses/docs/LICENSE", "lib-1.dist-info/licenses/test/LICENSE",
                    "lib/__init__.py", "lib/doc/service.py"]  # «doc» with code in it is code


def test_the_libraries_are_installed_for_the_architecture_and_the_oldest_macos(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(create_mac_package, "run_tool", lambda *c, env=None: calls.append((c, env)))
    lock = write(tmp_path / "some.lock", "# head\nsix==1.17.0\n")
    python = tmp_path / "python" / "bin" / "python3.12"
    create_mac_package.install_libraries(python, lock, "x86_64", "uv")
    (install, env), (check, _env) = calls
    assert install[:3] == ("uv", "pip", "install")
    assert install[install.index("--python") + 1] == python
    assert install[install.index("--python-platform") + 1] == "x86_64-apple-darwin"
    assert install[install.index("--requirements") + 1] == lock
    assert "--no-deps" in install and "--no-config" in install
    assert env["MACOSX_DEPLOYMENT_TARGET"] == "13.0"
    assert check[:3] == ("uv", "pip", "check")


def test_an_empty_lock_installs_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(create_mac_package, "run_tool", lambda *c, env=None: pytest.fail(f"run: {c}"))
    create_mac_package.install_libraries(tmp_path / "python3.12", write(tmp_path / "lock", "\n# x\n"), "arm64", "uv")


@pytest.mark.parametrize("name,text", [("grillo.env/.env", "KEY=1"), ("lib/.env.local", ""), ("lib/uso.key", "00"),
                                       ("lib/grillo-mac.pem", "-----BEGIN PRIVATE KEY-----\n"),
                                       ("lib/x.keychain-db", ""), ("lib/avvio.log", "")])
def test_no_env_no_key_no_log(tree, name, text):
    write(tree.app / name, text)
    with pytest.raises(SystemExit, match=Path(name).name):
        tree.build()
    assert list(tree.output.iterdir()) == []


def test_a_public_certificate_is_no_key(tree):
    write(tree.app / "Contents" / "cacert.pem", "-----BEGIN CERTIFICATE-----\n")
    tree.build()


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need a privilege on Windows")
def test_a_link_that_leaves_the_package_is_refused(tree, tmp_path):
    (tree.python / "bin" / "python3").symlink_to("python3.12")
    assert "python/bin/python3" in names(tree.build())
    (tree.python / "lib" / "out").symlink_to(write(tmp_path / "elsewhere"))
    with pytest.raises(SystemExit, match="out"):
        tree.build()


def test_without_the_install_script_the_package_is_made_and_it_says_so(tree, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(create_mac_package, "INSTALL_SCRIPT", tmp_path / "missing.sh")
    assert "install-grillo.sh" not in names(tree.build())
    assert "WARNING: no install-grillo.sh" in capsys.readouterr().out


def test_a_failed_import_check_leaves_no_package(tree, monkeypatch):
    def fail(package):
        raise SystemExit("no PySide6")

    monkeypatch.setattr(create_mac_package, "check_imports", fail)
    with pytest.raises(SystemExit, match="PySide6"):
        tree.build()
    assert list(tree.output.iterdir()) == []


@pytest.mark.parametrize("change,said", [({"version": "9.9.9"}, "9.9.9"), ({"arch": "ppc"}, "ppc")])
def test_refused_arguments(tree, change, said):
    with pytest.raises(SystemExit, match=said):
        tree.build(**change)


def test_an_old_app_or_another_app_is_refused(tree, tmp_path):
    with pytest.raises(SystemExit, match="APP_MAC"):
        tree.build(app=fake_app(tmp_path / "old", app_mac=APP_MAC + 1))
    with pytest.raises(SystemExit, match="it.digitarti.grillo"):
        tree.build(app=fake_app(tmp_path / "other", identifier="com.example"))


def test_a_folder_that_is_no_python_is_refused(tree, tmp_path):
    with pytest.raises(SystemExit, match="python3.12"):
        tree.build(python=tmp_path)


@MAC
def test_the_import_check_runs_the_python_of_the_extracted_package(tmp_path):
    package = tmp_path / "package.tar.gz"
    source = write(tmp_path / "python3.12", '#!/bin/sh\necho "$@" > "$(dirname "$0")/../../seen"\n'
                                            'pwd -P >> "$(dirname "$0")/../../seen"\ntest -f mac-app.json\n')
    source.chmod(0o755)
    with tarfile.open(package, "w:gz") as t:
        t.add(source, "python/bin/python3.12")
        t.add(write(tmp_path / "mac-app.json"), "mac-app.json")
    create_mac_package.check_imports(package)
    with tarfile.open(package, "w:gz") as t:
        t.add(source, "python/bin/python3.12")  # without mac-app.json the fake Python fails
    with pytest.raises(SystemExit, match="import"):
        create_mac_package.check_imports(package)


def search_list() -> str:
    return subprocess.run(["/usr/bin/security", "list-keychains", "-d", "user"], capture_output=True, text=True,
                          check=True, timeout=WAIT).stdout


@pytest.fixture(scope="module")
def certificate(tmp_path_factory):
    """A temporary certificate. Its keychain is deleted at the end, and the search list must be as before."""
    before = search_list()
    folder = tmp_path_factory.mktemp("certificate") / "mac"
    try:
        sha1 = generate_mac_certificate.generate(folder)
        yield folder, sha1
    finally:
        keychain = folder / "grillo-mac.keychain-db"
        if keychain.exists():
            subprocess.run(["/usr/bin/security", "delete-keychain", str(keychain)], capture_output=True, timeout=WAIT)
        assert search_list() == before


@pytest.fixture
def signed(tree, certificate, tmp_path):
    """The fake tree with a real Mach-O for Python (the launcher compiles to one) and our app, signed."""
    folder, sha1 = certificate
    keychain = folder / "grillo-mac.keychain-db"
    create_mac_app.compile_launcher(tree.python / "bin" / "python3.12")
    tree.app = create_mac_app.build(tmp_path / "app", sha1, keychain)
    tree.sha1, tree.keychain = sha1, keychain
    tree.certificate = folder / "grillo-mac.cer.pem"
    tree.release = lambda: tree.build(identity=sha1, keychain=keychain)
    return tree


@MAC
def test_the_python_is_signed_with_our_certificate(signed, tmp_path):
    package = signed.release()
    with tarfile.open(package) as t:
        t.extractall(tmp_path / "extracted", filter="data")
    python = tmp_path / "extracted" / "python" / "bin" / "python3.12"
    assert create_mac_app.requirement(python) == (
        f'identifier "it.digitarti.grillo.python" and certificate leaf = H"{signed.sha1.lower()}"')
    for item in (python, tmp_path / "extracted" / "Grillo.app"):
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(item)], check=True, capture_output=True,
                       timeout=WAIT)
    unsigned = create_mac_app.build(tmp_path / "adhoc")
    with pytest.raises(SystemExit, match="certificate"):
        signed.build(app=unsigned, identity=signed.sha1, keychain=signed.keychain)


# --- the signature of the package ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def mac_key(tmp_path_factory):
    """A temporary RSA key, private and public, as generate_mac_certificate.py makes them."""
    folder = tmp_path_factory.mktemp("mac-key")
    key, public = folder / "grillo-mac.pem", folder / "grillo-mac.pub.pem"
    subprocess.run(["/usr/bin/openssl", "genrsa", "-out", str(key), "2048"], check=True, capture_output=True,
                   timeout=WAIT)
    subprocess.run(["/usr/bin/openssl", "rsa", "-in", str(key), "-pubout", "-out", str(public)], check=True,
                   capture_output=True, timeout=WAIT)
    return key, public


@pytest.fixture
def update_key():
    signing = pytest.importorskip("nacl.signing")
    k = signing.SigningKey.generate()
    return k.encode().hex(), k.verify_key.encode().hex()


def verifies(public: Path, package: Path, signature: Path) -> bool:
    r = subprocess.run(["/usr/bin/openssl", "dgst", "-sha256", "-verify", str(public), "-signature", str(signature),
                        str(package)], capture_output=True, timeout=WAIT)
    return r.returncode == 0


@MAC
def test_the_two_signatures(signed, tmp_path, mac_key, update_key):
    key, public = mac_key
    secret, verify_key = update_key
    package = signed.release()
    out = tmp_path / "release"
    files = sign_mac_package.write_signed(VERSION, "arm64", package, key, secret, out, keys=(verify_key,),
                                          certificate=str(signed.certificate))
    signature = Path(f"{package}.sig")
    manifest = out / f"grillo-{VERSION}-mac-arm64.json"
    assert files == [signature, manifest, out / f"{manifest.name}.sig"]
    data = aggiorna.verify_manifest(manifest.read_bytes(), files[2].read_bytes(), (verify_key,))
    assert data == {"versione": VERSION, "arch": "arm64", "base_mac": MAC_BASE, "pacchetto": package.name,
                    "dimensione": package.stat().st_size, "sha256": hashlib.sha256(package.read_bytes()).hexdigest()}
    assert verifies(public, package, signature)
    whole = bytearray(package.read_bytes())
    whole[len(whole) // 2] ^= 1
    changed = tmp_path / "changed"
    changed.write_bytes(bytes(whole))
    assert not verifies(public, changed, signature)


def signer(tmp_path, mac_key, update_key):
    secret, verify_key = update_key

    def sign(package, **more):
        args = {"version": VERSION, "arch": "arm64", "package": package, "mac_key": mac_key[0], "key_hex": secret,
                "output": tmp_path / "release", "keys": (verify_key,), **more}
        return sign_mac_package.write_signed(**args)

    return sign


@MAC
def test_a_package_without_the_install_script_is_not_signed(signed, tmp_path, monkeypatch, mac_key, update_key):
    monkeypatch.setattr(create_mac_package, "INSTALL_SCRIPT", tmp_path / "missing.sh")
    with pytest.raises(SystemExit, match="install-grillo.sh"):
        signer(tmp_path, mac_key, update_key)(signed.release(), certificate=signed.sha1)
    assert not list(tmp_path.glob("**/*.sig"))


@MAC
def test_a_package_not_signed_with_our_certificate_is_not_signed(signed, tmp_path, mac_key, update_key):
    sign = signer(tmp_path, mac_key, update_key)
    release = signed.release()
    with pytest.raises(SystemExit, match="python3.12"):
        sign(release, certificate="0" * 40)  # another certificate
    with pytest.raises(SystemExit, match="certificate"):
        sign(release, certificate=None)
    with pytest.raises(SystemExit, match="python3.12"):
        sign(signed.build(), certificate=signed.sha1)  # Python as it came
    create_mac_package.sign_python(signed.python / "bin" / "python3.12", signed.sha1, signed.keychain)
    adhoc = create_mac_app.build(tmp_path / "adhoc")
    with pytest.raises(SystemExit, match="Grillo.app"):
        sign(signed.build(app=adhoc), certificate=signed.sha1)  # Python ours, the app not
    assert not list(tmp_path.glob("**/*.sig"))


@MAC
def test_a_trial_is_signed_under_names_no_release_has(tree, tmp_path, monkeypatch, mac_key, update_key):
    monkeypatch.setattr(create_mac_package, "INSTALL_SCRIPT", tmp_path / "missing.sh")
    package = tree.build()
    files = signer(tmp_path, mac_key, update_key)(package, certificate=None, trial=True)
    manifest = f"grillo-{VERSION}-mac-arm64-TRIAL-DO-NOT-RELEASE.json"
    assert [f.name for f in files] == [f"{package.name}.TRIAL-DO-NOT-RELEASE.sig", manifest, f"{manifest}.sig"]
    assert not Path(f"{package}.sig").exists()
    assert not (tmp_path / "release" / f"grillo-{VERSION}-mac-arm64.json").exists()
    assert json.loads(files[1].read_bytes())["trial"] is True   # the mark is in what is signed


@pytest.mark.parametrize("trial, folder", [(True, "trial"), (False, "release")])
def test_a_trial_does_not_go_to_the_release_folder(tmp_path, monkeypatch, trial, folder):
    outputs = []
    monkeypatch.setattr(sign_mac_package, "write_signed",
                        lambda *args, **kw: outputs.append(args[5]) or [])
    key = write(tmp_path / "uso.key", "00" * 32)
    argv = [VERSION, "--arch", "arm64", "--package", str(tmp_path / "p.tar.gz"),
            "--mac-key", str(tmp_path / "grillo-mac.pem"), "--key", str(key)]
    assert sign_mac_package.main(argv + (["--trial"] if trial else ["--certificate", "0" * 40])) == 0
    assert outputs == [ROOT / "dist" / folder]


def test_a_release_needs_the_certificate_on_the_command_line(tmp_path, capsys):
    argv = [VERSION, "--arch", "arm64", "--package", str(tmp_path / "p.tar.gz"),
            "--mac-key", str(tmp_path / "grillo-mac.pem"), "--key", str(tmp_path / "uso.key")]
    with pytest.raises(SystemExit):
        sign_mac_package.main(argv)
    assert "--certificate" in capsys.readouterr().err


def test_what_is_not_signed(tree, tmp_path, update_key):
    # refused before openssl: any file with lines stands for the key of the certificate
    key = write(tmp_path / "no-key.pem", "-----BEGIN-----\nfirst\nsecond line of no key\n-----END-----\n")
    sign = signer(tmp_path, (key, None), update_key)
    package = tree.build()
    with pytest.raises(SystemExit, match="KEYS"):
        sign(package, keys=(), trial=True)
    with pytest.raises(SystemExit, match="x86_64"):
        sign(package, arch="x86_64", trial=True)  # not its name
    with pytest.raises(SystemExit, match="9.9.9"):
        sign(package, version="9.9.9", trial=True)
    renamed = package.with_name(f"Grillo-mac-x86_64-{VERSION}.tar.gz")
    renamed.write_bytes(package.read_bytes())
    with pytest.raises(SystemExit, match="mac-app.json"):
        sign(renamed, arch="x86_64", trial=True)  # its mac-app.json says arm64
    write(tree.app / "Contents" / "notes.txt", update_key[0])
    with pytest.raises(SystemExit, match="secret key"):
        sign(tree.build(), trial=True)
    assert not list(tmp_path.glob("**/*.sig"))


def test_a_key_inside_the_repository_is_refused(tmp_path, capsys):
    argv = [VERSION, "--arch", "arm64", "--package", str(tmp_path / "p.tar.gz"),
            "--mac-key", str(ROOT / "grillo-mac.pem"), "--key", str(tmp_path / "uso.key"), "--trial"]
    assert sign_mac_package.main(argv) == 1
    assert "inside the repository" in capsys.readouterr().out


# --- the libraries ------------------------------------------------------------------------------------------

def canonical(name: str) -> str:
    return generate_third_party.canonical_name(name)


def test_the_mac_lock_pins_every_library_once_for_both_architectures():
    lines = [ln for ln in (ROOT / "requirements-mac.lock").read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.startswith("#")]
    assert all(re.fullmatch(r"[A-Za-z0-9._-]+==[A-Za-z0-9._+!-]+", ln) for ln in lines), lines  # no markers
    pinned = [canonical(ln.split("==")[0]) for ln in lines]
    assert len(pinned) == len(set(pinned))
    wanted = {canonical(re.split("[<>=#]", ln)[0].strip())
              for ln in (ROOT / "requirements-mac.txt").read_text(encoding="utf-8").splitlines()
              if ln.split("#")[0].strip()}
    assert wanted <= set(pinned)
    assert not {"pywin32", "comtypes", "pycaw", "winrt-runtime", "colorama"} & set(pinned)


def test_pyobjc_is_one_that_loads_before_macos_26():
    """CoreMedia of PyObjC 13 asks for symbols that macOS 15 does not have: AVFoundation did not load, and the reader had
    no Apple voice (oldshark, 2026-12-23). The people who run Grillo from the source must not get it either."""
    lock = (ROOT / "requirements-mac.lock").read_text(encoding="utf-8")
    versions = set(re.findall(r"(?m)^pyobjc-[a-z-]+==(\S+)", lock))
    assert len(versions) == 1 and int(versions.pop().split(".")[0]) < 13
    assert re.search(r"(?m)^pyobjc-core<13\b", (ROOT / "requirements-mac.txt").read_text(encoding="utf-8"))


def test_third_party_lists_the_libraries_of_the_mac_package(monkeypatch, capsys):
    listed = {(canonical(r[2:].split(" ")[0]), r.split(" ")[2].rstrip(":"))
              for r in generate_third_party.mac_list_in_document()}
    windows = {(canonical(n), generate_third_party.short_version(v)) for n, v in generate_third_party.read_lock()}
    mac = {(canonical(n), v) for n, v in generate_third_party.read_lock(generate_third_party.MAC_LOCK)}
    assert listed == mac - windows
    monkeypatch.setattr(sys, "argv", ["generate_third_party.py", "--check"])
    assert generate_third_party.main() == 0, capsys.readouterr().out
