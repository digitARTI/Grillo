# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Guards for tools/publish_release.py and tools/bench_llm.py against rename regressions.

pyflakes cannot see these: a string that names a renamed constant, an argparse dest read under the old name,
a dict filled with one key and read with another. Nothing is published, signed or sent over the network.
"""

import ast
import json
import re
import sys
import types
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

pytest.importorskip("grillo.aggiorna")
import package_check  # noqa: E402
import publish_release as P  # noqa: E402


def test_arguments_use_the_dest_names_main_reads():
    a = P.parse_arguments(["1.2.3", "--key", "k.key", "--notes", "n", "--dry-run"])
    assert (a.version, a.signing_key, a.note, a.trial) == ("1.2.3", Path("k.key"), "n", True)
    source = (ROOT / "tools" / "publish_release.py").read_text(encoding="utf-8")
    main = ast.get_source_segment(source, next(n for n in ast.parse(source).body
                                               if isinstance(n, ast.FunctionDef) and n.name == "main"))
    used = set(re.findall(r"\ba\.(\w+)", main))
    assert used <= set(vars(a)) | {"expanduser"}, used - set(vars(a))


def test_bump_version_edits_the_real_version_file():
    text = (ROOT / "grillo" / "version.py").read_text(encoding="utf-8")
    new = P.bump_version(text, "9.8.7")
    assert 'VERSION = "9.8.7"' in new
    ns: dict = {}
    exec(compile(new, "version.py", "exec"), ns)
    assert ns["VERSION"] == "9.8.7" and ns["BASE"] == int(re.search(r"BASE = (\d+)", text).group(1))


def test_bump_version_refuses_a_file_without_the_constant():
    with pytest.raises(SystemExit):
        P.bump_version('VERSIONE = "0.1.0"\n', "1.0.0")


def test_build_puts_the_new_version_in_the_zip_and_the_manifest(tmp_path):
    if not (ROOT / ".git").exists():
        pytest.skip("needs a git checkout (build zips the files git tracks)")
    new = P.bump_version((ROOT / "grillo" / "version.py").read_text(encoding="utf-8"), "9.8.7")
    z = P.build("9.8.7", 2, {}, "note", tmp_path, py_version=new)
    with zipfile.ZipFile(z) as zf:
        assert 'VERSION = "9.8.7"' in zf.read("grillo/version.py").decode()
    manifest = json.loads((tmp_path / "grillo-9.8.7.json").read_text(encoding="utf-8"))
    assert {"versione", "base", "pacchetti_minimi", "file", "sha256", "dimensione", "note"} <= set(manifest)


def test_the_secret_key_is_found_inside_a_compressed_file(tmp_path):
    secret = "ab" * 32
    z, clean = tmp_path / "grillo.zip", tmp_path / "pulito.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("grillo/a.py", "x = 1\n" * 200)
        zf.writestr("grillo/key.txt", f"{secret}\n" * 20)
    with zipfile.ZipFile(clean, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("grillo/a.py", "x = 1\n" * 200)
    assert P.contains_key(z, secret)
    assert not P.contains_key(clean, secret)


def test_changed_libraries_are_pointed_out():
    note = P.libraries_note(["grillo/tts.py", "requirements-windows.lock"], "v1.0.0")
    assert "requirements-windows.lock" in note and "v1.0.0" in note
    assert P.libraries_note(["grillo/tts.py", "requirements-dev.txt"], "v1.0.0") is None


def test_a_changed_avvio_is_pointed_out_for_windows():
    """A code-only update on Windows never replaces avvio.py: a note, not a refusal."""
    note = P.libraries_note(["avvio.py", "grillo/tts.py"], "v1.0.0")
    assert "avvio.py" in note and "v1.0.0" in note and "full installer" in note and "old one" in note
    both = P.libraries_note(["avvio.py", "requirements.txt"], "v1.0.0")
    assert "avvio.py" in both and "requirements.txt" in both
    assert not P.needs_base("avvio.py")


def test_bench_llm_worker_keys_match_between_writer_and_readers():
    tree = ast.parse((ROOT / "tools" / "bench_llm.py").read_text(encoding="utf-8"))
    written, read = set(), set()
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update"
                and isinstance(n.func.value, ast.Name) and n.func.value.id == "_worker"):
            written |= {k.arg for k in n.keywords}
        if (isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == "_worker"
                and isinstance(n.slice, ast.Constant)):
            read.add(n.slice.value)
    assert written and read <= written, read - written


def test_base_problem_only_when_files_outside_grillo_changed_and_base_did_not():
    native = ["nativo/liblouis/tables/en-ueb-g1.ctb", "grillo/reader.py"]
    assert "Raise BASE" in P.base_problem(native, 2, 2, "v0.1.19")
    assert "Raise BASE" in P.base_problem(["modelli.sha256"], 2, 2, "v0.1.19")
    assert P.base_problem(native, 2, 3, "v0.1.19") is None  # BASE raised
    assert P.base_problem(["grillo/reader.py", "docs/nativo/x.md"], 2, 2, "v0.1.19") is None  # only code
    assert P.base_problem(native, None, 2, "v0.1.19") is None  # old BASE unreadable: nothing to compare


@pytest.mark.parametrize("path", ["nativo/lettore/README.md", "nativo/liblouis/README.md", "nativo/nvdactl/nvdactl.c",
                                  "nativo/nvdactl/nvdaController.idl", "nativo/protetto/compila.ps1",
                                  "nativo/lettore/uiaccess.manifest"])
def test_base_problem_ignores_documents_and_the_sources_of_the_programs(path):
    assert P.base_problem([path], 2, 2, "v0.1.19") is None
    problem = P.base_problem([path, "nativo/grillo_lettore.exe"], 2, 2, "v0.1.19")  # the program itself still counts
    assert problem and "nativo/grillo_lettore.exe" in problem and path not in problem


@pytest.mark.parametrize("path", ["nativo/grillo_protetto.exe", "nativo/liblouis/liblouis.dll",
                                  "nativo/liblouis/COPYING.LESSER", "nativo/liblouis/tables/spaces.uti",
                                  "nativo/lettore/new.dll", "nativo/new.c", "nativo/liblouis/new.c", "modelli.sha256"])
def test_base_problem_still_sees_what_goes_in_the_package(path):
    assert "Raise BASE" in P.base_problem([path], 2, 2, "v0.1.19")


MAC_LIBLOUIS = ["nativo/liblouis/liblouis.dylib", "nativo/liblouis/build_mac.sh"]


@pytest.mark.parametrize("path", MAC_LIBLOUIS)
def test_base_problem_leaves_the_liblouis_of_the_mac_to_mac_base(path):
    assert P.base_problem([path], 4, 4, "v0.2.22") is None
    problem = P.base_problem([path, "nativo/liblouis/liblouis.dll"], 4, 4, "v0.2.22")
    assert "nativo/liblouis/liblouis.dll" in problem and path not in problem


@pytest.mark.parametrize("path", [
    "nativo/liblouis/other.dylib", "nativo/liblouis.dylib", "nativo/liblouis/liblouis.dylib.dll",
    "nativo/liblouis/tables/liblouis.dylib", "nativo/liblouis/tables/it-it-comp6.utb", "nativo/build_mac.sh",
    "nativo/liblouis/build.sh", "nativo/nvdactl/build_mac.sh", "nativo/liblouis/LIBLOUIS.DYLIB"])
def test_every_other_file_of_nativo_is_still_refused(path):
    assert "Raise BASE" in P.base_problem([path], 4, 4, "v0.2.22")


def test_the_liblouis_of_the_mac_is_not_in_the_windows_package():
    """It does not ask for a higher BASE: it may, only while tools/create_package.py leaves it out."""
    package = (ROOT / "tools" / "create_package.py").read_text(encoding="utf-8")
    copied = re.search(r'copytree\(ROOT / "nativo" / "liblouis".*?ignore_patterns\(([^)]*)\)', package, re.DOTALL)
    assert copied and {'"*.dylib"', '"*.sh"'} <= set(copied[1].split(", "))


def test_the_source_folders_of_the_programs_are_not_in_the_package():
    """base_problem ignores their sources: it may, only while tools/create_package.py does not copy them."""
    package = (ROOT / "tools" / "create_package.py").read_text(encoding="utf-8")
    assert all((ROOT / folder).is_dir() for folder in P.PROGRAM_SOURCES)
    copied = set(re.findall(r'ROOT / "nativo" / "([^"]+)"', package))
    assert copied and not copied & {folder.split("/")[1] for folder in P.PROGRAM_SOURCES}
    assert not re.search(r'ROOT / "nativo"(?! / ")', package)  # nor the whole folder


def _git(repo, *args):
    import subprocess
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


@pytest.mark.parametrize("old_file", ["grillo/version.py", "grillo/versione.py"])
def test_check_base_compares_with_the_last_release_tag(tmp_path, old_file):
    import shutil
    if not shutil.which("git"):
        pytest.skip("needs git")
    _git(tmp_path, "init", "-q")
    (tmp_path / "grillo").mkdir()
    (tmp_path / "nativo").mkdir()
    (tmp_path / old_file).write_text('VERSION = "0.1.1"\nBASE = 2\n', encoding="utf-8")
    (tmp_path / "nativo" / "a.dll").write_text("a")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "first")
    _git(tmp_path, "tag", "v0.1.1")
    _git(tmp_path, "tag", "v0.1.0")  # an older tag is not the one compared with
    if old_file != "grillo/version.py":
        _git(tmp_path, "mv", old_file, "grillo/version.py")
    (tmp_path / "nativo" / "b.dll").write_text("b")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "new native file")
    problem = P.check_base(tmp_path)
    assert problem and "v0.1.1" in problem and "nativo/b.dll" in problem
    (tmp_path / "grillo" / "version.py").write_text('VERSION = "0.1.1"\nBASE = 3\n', encoding="utf-8")
    assert P.check_base(tmp_path) is None


def test_build_writes_the_base_of_the_mac_package(tmp_path):
    if not (ROOT / ".git").exists():
        pytest.skip("needs a git checkout (build zips the files git tracks)")
    from grillo import version

    P.build("9.8.7", 4, {}, "", tmp_path / "a")
    manifest = json.loads((tmp_path / "a" / "grillo-9.8.7.json").read_text(encoding="utf-8"))
    assert manifest["base_mac"] == version.MAC_BASE and manifest["base"] == 4
    P.build("9.8.7", 4, {}, "", tmp_path / "b", base_mac=7)
    assert json.loads((tmp_path / "b" / "grillo-9.8.7.json").read_text(encoding="utf-8"))["base_mac"] == 7


def test_mac_base_of_counts_one_where_it_is_not_written():
    assert P.mac_base_of('VERSION = "0.2.17"\nBASE = 4\n') == 1
    assert P.mac_base_of('BASE = 4\nMAC_BASE = 3\nAPP_MAC = 9\n') == 3
    assert P.mac_base_of((ROOT / "grillo" / "version.py").read_text(encoding="utf-8")) >= 1


def test_mac_base_problem_only_when_the_mac_libraries_changed_and_mac_base_did_not():
    lock = ["requirements-mac.lock", "grillo/reader.py"]
    problem = P.mac_base_problem(lock, True, 1, 1, "v1.0.0")
    assert problem and "requirements-mac.lock" in problem and "v1.0.0" in problem and "MAC_BASE" in problem
    assert P.mac_base_problem(lock, True, 1, 2, "v1.0.0") is None            # raised
    assert P.mac_base_problem(lock, False, 1, 1, "v1.0.0") is None           # the first lock: it was not there
    assert P.mac_base_problem(["grillo/reader.py", "requirements-windows.lock", "requirements.txt"], True, 1, 1,
                              "v1.0.0") is None                              # the libraries of Windows are a note
    assert P.mac_base_problem(lock, True, 2, 1, "v1.0.0")                    # lowered is not raised


def _mac_repo(tmp_path, lock_at_tag: bool):
    import shutil
    if not shutil.which("git"):
        pytest.skip("needs git")
    _git(tmp_path, "init", "-q")
    (tmp_path / "grillo").mkdir()
    (tmp_path / "grillo" / "version.py").write_text('VERSION = "0.3.0"\nBASE = 4\nMAC_BASE = 1\n', encoding="utf-8")
    if lock_at_tag:
        (tmp_path / "requirements-mac.lock").write_text("numpy==2.0.0\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "first")
    _git(tmp_path, "tag", "v0.3.0")


def _commit(repo, name, text):
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", name)


def test_changed_mac_libraries_without_a_higher_mac_base_stop_the_release(tmp_path):
    _mac_repo(tmp_path, lock_at_tag=True)
    assert P.check_base(tmp_path) is None                                   # nothing changed
    _commit(tmp_path, "grillo/reader.py", "x = 1\n")
    assert P.check_base(tmp_path) is None                                   # only the code
    _commit(tmp_path, "requirements-mac.lock", "numpy==2.1.0\n")
    changed = ["requirements-mac.lock", "grillo/reader.py"]
    problem = P.needs_mac_base(changed, "v0.3.0", tmp_path)
    assert problem and "requirements-mac.lock" in problem and "v0.3.0" in problem and "MAC_BASE is still 1" in problem
    assert P.check_base(tmp_path) == problem                                # and the release stops on it
    (tmp_path / "grillo" / "version.py").write_text('VERSION = "0.3.0"\nBASE = 4\nMAC_BASE = 2\n', encoding="utf-8")
    assert P.needs_mac_base(changed, "v0.3.0", tmp_path) is None
    assert P.check_base(tmp_path) is None


def test_both_problems_are_said_together(tmp_path):
    _mac_repo(tmp_path, lock_at_tag=True)
    (tmp_path / "nativo").mkdir()
    _commit(tmp_path, "nativo/b.dll", "b")
    _commit(tmp_path, "requirements-mac.lock", "numpy==2.1.0\n")
    problem = P.check_base(tmp_path)
    assert "nativo/b.dll" in problem and "BASE is still 4" in problem
    assert "requirements-mac.lock" in problem and "MAC_BASE is still 1" in problem
    assert len(problem.splitlines()) == 2
    (tmp_path / "grillo" / "version.py").write_text('VERSION = "0.3.0"\nBASE = 6\nMAC_BASE = 1\n', encoding="utf-8")
    assert P.check_base(tmp_path) == P.needs_mac_base(["requirements-mac.lock"], "v0.3.0", tmp_path)


def test_the_first_mac_lock_does_not_stop_the_release(tmp_path):
    _mac_repo(tmp_path, lock_at_tag=False)
    _commit(tmp_path, "requirements-mac.lock", "numpy==2.0.0\n")
    assert P.needs_mac_base(["requirements-mac.lock"], "v0.3.0", tmp_path) is None
    assert P.check_base(tmp_path) is None


def test_a_mac_lock_changed_since_a_tag_without_mac_base_needs_more_than_one(tmp_path):
    """The tag's version.py has no MAC_BASE (it counts 1, as a manifest without base_mac): 1 now is not enough."""
    _mac_repo(tmp_path, lock_at_tag=True)
    _git(tmp_path, "tag", "-d", "v0.3.0")
    _commit(tmp_path, "grillo/version.py", 'VERSION = "0.3.1"\nBASE = 4\n')
    _git(tmp_path, "tag", "v0.3.1")
    _commit(tmp_path, "requirements-mac.lock", "numpy==2.1.0\n")
    _commit(tmp_path, "grillo/version.py", 'VERSION = "0.3.1"\nBASE = 4\nMAC_BASE = 1\n')
    assert "MAC_BASE is still 1" in P.check_base(tmp_path)
    (tmp_path / "grillo" / "version.py").write_text('VERSION = "0.3.1"\nBASE = 4\nMAC_BASE = 2\n', encoding="utf-8")
    assert P.check_base(tmp_path) is None


def test_the_real_repo_passes_the_mac_rule_today():
    """requirements-mac.lock is not there yet: whatever the last tag, the rule says nothing."""
    if not (ROOT / ".git").exists() or (ROOT / "requirements-mac.lock").exists():
        pytest.skip("needs a git checkout without the Mac lock")
    assert P.needs_mac_base(["grillo/version.py", "avvio.py"], "v0.0.0") is None


# --- what of the Mac app reaches an installed Mac only with the whole package ---------------------------------------

def _app_repo(tmp_path, app_at_tag: bool = True):
    """A repo with a tag v0.3.0; app_at_tag: the Mac app's files were already there."""
    import shutil
    if not shutil.which("git"):
        pytest.skip("needs git")
    _git(tmp_path, "init", "-q")
    (tmp_path / "grillo").mkdir()
    (tmp_path / "grillo" / "version.py").write_text(_versions(1, 1), encoding="utf-8")
    (tmp_path / "avvio.py").write_text("x = 1\n", encoding="utf-8")
    if app_at_tag:
        (tmp_path / "mac" / "it.lproj").mkdir(parents=True)
        for name in ("launcher.c", "Info.plist.in", "Grillo.icns", "it.lproj/InfoPlist.strings"):
            (tmp_path / "mac" / name).write_text("old\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "first")
    _git(tmp_path, "tag", "v0.3.0")


def _versions(mac_base: int, app_mac: int) -> str:
    return f'VERSION = "0.3.0"\nBASE = 4\nMAC_BASE = {mac_base}\nAPP_MAC = {app_mac}\n'


def _set_versions(repo, mac_base: int, app_mac: int):
    (repo / "grillo" / "version.py").write_text(_versions(mac_base, app_mac), encoding="utf-8")


@pytest.mark.parametrize("name", ["avvio.py", "mac/new-file"])
def test_outside_grillo_on_the_mac_needs_a_higher_mac_base(tmp_path, name):
    _app_repo(tmp_path)
    _commit(tmp_path, name, "new\n")
    problem = P.check_base(tmp_path)
    assert problem and name in problem and "v0.3.0" in problem and "MAC_BASE is still 1" in problem
    assert "APP_MAC is still" not in problem
    _set_versions(tmp_path, 2, 1)
    assert P.check_base(tmp_path) is None


@pytest.mark.parametrize("name", [*MAC_LIBLOUIS, "nativo/liblouis/tables/a.utb", "nativo/liblouis/COPYING.LESSER"])
def test_a_changed_liblouis_needs_a_higher_mac_base(tmp_path, name):
    _app_repo(tmp_path)
    (tmp_path / name).parent.mkdir(parents=True)
    _commit(tmp_path, name, "new\n")
    assert name in P.needs_mac_base([name], "v0.3.0", tmp_path)
    assert "MAC_BASE is still 1" in P.check_base(tmp_path)
    _set_versions(tmp_path, 2, 1)
    assert P.needs_mac_base([name], "v0.3.0", tmp_path) is None
    assert (P.check_base(tmp_path) is None) is (name in MAC_LIBLOUIS)   # the tables are also of Windows


@pytest.mark.parametrize("name", ["nativo/liblouis/liblouis.dll", "nativo/liblouis/README.md", "nativo/a.exe"])
def test_what_the_mac_package_does_not_hold_asks_nothing_of_mac_base(tmp_path, name):
    _app_repo(tmp_path)
    assert P.needs_mac_base([name], "v0.3.0", tmp_path) is None


def test_the_first_liblouis_comes_before_the_first_app(tmp_path):
    """No Mac has Grillo installed as an app yet: MAC_BASE stays 1, and so does BASE."""
    _app_repo(tmp_path, app_at_tag=False)
    (tmp_path / "nativo" / "liblouis").mkdir(parents=True)
    _commit(tmp_path, MAC_LIBLOUIS[0], "new\n")
    assert P.check_base(tmp_path) is None


@pytest.mark.parametrize("name", ["mac/launcher.c", "mac/Info.plist.in", "mac/Grillo.icns",
                                  "mac/it.lproj/InfoPlist.strings"])
def test_a_changed_app_needs_a_higher_app_mac_too(tmp_path, name):
    _app_repo(tmp_path)
    _commit(tmp_path, name, "new\n")
    problem = P.check_base(tmp_path)
    assert "MAC_BASE is still 1" in problem and "APP_MAC is still 1" in problem and name in problem
    _set_versions(tmp_path, 2, 1)   # the Macs get the package, whose script keeps the old app
    problem = P.check_base(tmp_path)
    assert "APP_MAC is still 1" in problem and "MAC_BASE is still" not in problem
    _set_versions(tmp_path, 1, 2)   # a new app that installed Macs never ask for
    problem = P.check_base(tmp_path)
    assert "MAC_BASE is still 1" in problem and "APP_MAC is still" not in problem
    _set_versions(tmp_path, 2, 2)
    assert P.check_base(tmp_path) is None


def test_a_higher_app_mac_alone_needs_a_higher_mac_base(tmp_path):
    _app_repo(tmp_path)
    _commit(tmp_path, "grillo/version.py", _versions(1, 2))
    problem = P.check_base(tmp_path)
    assert problem and "APP_MAC" in problem and "MAC_BASE is still 1" in problem
    _set_versions(tmp_path, 2, 2)
    assert P.check_base(tmp_path) is None


def test_the_first_release_of_the_mac_app_is_not_refused(tmp_path):
    """The app was not there at the last tag: no Mac is installed, although avvio.py is older and has changed."""
    _app_repo(tmp_path, app_at_tag=False)
    (tmp_path / "mac").mkdir()
    _commit(tmp_path, "mac/launcher.c", "new\n")
    _commit(tmp_path, "mac/Info.plist.in", "new\n")
    _commit(tmp_path, "avvio.py", "x = 2\n")
    assert P.check_base(tmp_path) is None


def test_check_base_sees_a_file_moved_out_of_the_package(tmp_path):
    """git shows a renamed file only with its new name, unless told otherwise: the old one must count."""
    import shutil
    if not shutil.which("git"):
        pytest.skip("needs git")
    _git(tmp_path, "init", "-q")
    for folder in ("grillo", "nativo/lettore"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "grillo" / "version.py").write_text("BASE = 2\n", encoding="utf-8")
    (tmp_path / "nativo" / "notes.dll").write_text("the same content\n" * 20)
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "first")
    _git(tmp_path, "tag", "v0.1.1")
    _git(tmp_path, "mv", "nativo/notes.dll", "nativo/lettore/README.md")
    _git(tmp_path, "commit", "-qm", "moved")
    problem = P.check_base(tmp_path)
    assert problem and "nativo/notes.dll" in problem


def test_check_base_without_tags_says_nothing(tmp_path):
    import shutil
    if not shutil.which("git"):
        pytest.skip("needs git")
    _git(tmp_path, "init", "-q")
    (tmp_path / "grillo").mkdir()
    (tmp_path / "grillo" / "version.py").write_text("BASE = 2\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "first")
    assert P.check_base(tmp_path) is None


def test_release_pushes_explicitly_to_main():
    commands = P.release_commands("9.8.7")
    assert commands[-1] == ["git", "push", "origin", "HEAD:main"]
    assert ["git", "commit", "-m", "Version 9.8.7"] in commands
    assert ["git", "push"] not in commands


def _git_run(cwd, *args):
    import subprocess
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def test_push_problem_wants_origin_main_to_be_an_ancestor(tmp_path):
    import shutil
    if not shutil.which("git"):
        pytest.skip("needs git")
    origin, work, other = tmp_path / "o.git", tmp_path / "w", tmp_path / "x"
    _git_run(tmp_path, "init", "--bare", "-b", "main", str(origin))
    ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
    _git_run(tmp_path, "clone", str(origin), str(work))
    (work / "f").write_text("1")
    _git_run(work, "add", "f")
    _git_run(work, *ident, "commit", "-m", "one")
    _git_run(work, "push", "origin", "HEAD:main")
    assert P.push_problem(work) is None
    _git_run(tmp_path, "clone", str(origin), str(other))
    (other / "g").write_text("2")
    _git_run(other, "add", "g")
    _git_run(other, *ident, "commit", "-m", "two")
    _git_run(other, "push", "origin", "HEAD:main")
    assert "ancestor" in P.push_problem(work)


def test_a_rejected_push_says_how_to_recover():
    message = P.push_failed_message()
    assert "git reset --hard HEAD~1" in message
    assert "origin/main" in message
    assert "run the script again" in message


def _package(tmp_path, *, launcher=True, secure=True, twin=False, gen=True, pywin32=True):
    (tmp_path / "python").mkdir(parents=True)
    (tmp_path / "python" / "python.exe").write_bytes(b"x")
    if launcher:
        (tmp_path / "python" / "grillo_lettore.exe").write_bytes(b"x")
    if secure:
        (tmp_path / "python" / "grillo_protetto.exe").write_bytes(b"x")
    if twin:
        (tmp_path / "python" / "grillo_lettore_prova.exe").write_bytes(b"x")
    if gen:
        folder = tmp_path / package_check.COMTYPES_GEN
        folder.mkdir(parents=True)
        (folder / "__init__.py").write_text("# comtypes.gen package\n", encoding="utf-8")
        for n, name in enumerate(package_check.COMTYPES_MODULES):
            wrapper = f"_{n:08X}_0000_0000_C000_000000000046_0_1_0"
            (folder / f"{name}.py").write_text(f"from enum import IntFlag\n\nimport comtypes.gen.{wrapper} as "
                                               "__wrapper_module__\n", encoding="utf-8")
            (folder / f"{wrapper}.py").write_text("_check_version('1.5.0', 1.0)\n", encoding="utf-8")
    if pywin32:
        folder = tmp_path / package_check.PYWIN32_GEN
        folder.mkdir(parents=True)
        (folder / "__init__.py").write_text(package_check.PYWIN32_INIT, encoding="utf-8")
        (folder / "dicts.dat").write_bytes(package_check.PYWIN32_INDEX)
    return tmp_path


def test_package_without_the_pywin32_cache_is_refused(tmp_path):
    """Without win32com\\gen_py pywin32 reads its index (a pickle) from %TEMP%: the core with uiAccess must not."""
    assert "gen_py" in P.package_problem(_package(tmp_path, pywin32=False))


def test_package_with_a_pywin32_index_that_is_not_empty_is_refused(tmp_path):
    package = _package(tmp_path)
    index = package / package_check.PYWIN32_GEN / "dicts.dat"
    index.write_bytes(package_check.PYWIN32_INDEX + b"x")
    assert "dicts.dat" in P.package_problem(package)
    index.unlink()
    assert "dicts.dat" in P.package_problem(package)


def test_the_package_pywin32_index_is_what_gencache_reads():
    """Two pickles, as win32com.client.gencache._LoadDicts loads them: the format version and an empty index."""
    import io
    import pickle

    reader = pickle.Unpickler(io.BytesIO(package_check.PYWIN32_INDEX))
    assert reader.load() == 1 and reader.load() == {}


def test_create_package_makes_the_pywin32_cache_the_check_wants(tmp_path):
    pytest.importorskip("dotenv")
    pytest.importorskip("PIL")
    pytest.importorskip("packaging")
    import create_package as C

    package = _package(tmp_path, pywin32=False)
    site = package / package_check.PYWIN32_GEN.parent.parent
    (site / "win32com" / "gen_py" / "3.12").mkdir(parents=True)          # what the .venv generated
    (site / "win32com" / "gen_py" / "dicts.dat").write_bytes(b"of the .venv")
    C.make_pywin32_gen(site)
    assert package_check.pywin32_problem(package) is None
    assert sorted(p.name for p in (site / "win32com" / "gen_py").iterdir()) == ["__init__.py", "dicts.dat"]


def test_package_without_comtypes_gen_is_refused(tmp_path):
    assert "comtypes" in P.package_problem(_package(tmp_path, gen=False))


def test_package_with_a_comtypes_module_missing_is_refused(tmp_path):
    package = _package(tmp_path)
    gen = package / package_check.COMTYPES_GEN
    (gen / "Accessibility.py").unlink()
    assert "Accessibility.py" in P.package_problem(package)
    wrapper = next(gen.glob("_00000002_*.py"))   # stdole's wrapper
    wrapper.unlink()
    (gen / "Accessibility.py").write_text("import comtypes.gen.X as __wrapper_module__\n", encoding="utf-8")
    assert "without its module" in P.package_problem(package)


def test_create_package_generates_comtypes_with_the_package_python(tmp_path, monkeypatch):
    pytest.importorskip("dotenv")
    pytest.importorskip("PIL")
    pytest.importorskip("packaging")
    import create_package as C

    site = tmp_path / "site"
    (site / "comtypes" / "gen" / "__pycache__").mkdir(parents=True)
    (site / "comtypes" / "gen" / "vecchio.py").write_text("", encoding="utf-8")
    calls = []

    def run(command, **kw):
        calls.append(command)
        (site / "comtypes" / "gen" / "__pycache__").mkdir(parents=True)
        return types.SimpleNamespace(returncode=0, stdout=f"{answer['gen']}\n", stderr="")

    answer = {"gen": site / "comtypes" / "gen"}
    monkeypatch.setattr(C.subprocess, "run", run)
    C.generate_comtypes(tmp_path / "python.exe", site)
    assert calls[0][:3] == [str(tmp_path / "python.exe"), "-E", "-s"]
    assert calls[0][-3:] == [str(site), "UIAutomationCore.dll", "oleacc.dll"]
    assert not (site / "comtypes" / "gen" / "vecchio.py").exists()      # generated anew
    assert not (site / "comtypes" / "gen" / "__pycache__").exists()
    answer["gen"] = tmp_path / "appdata" / "comtypes_cache"             # comtypes wrote to the user's cache
    with pytest.raises(SystemExit):
        C.generate_comtypes(tmp_path / "python.exe", site)


def test_package_with_the_launcher_and_not_its_test_twin_is_fine(tmp_path):
    assert P.package_problem(_package(tmp_path)) is None


def test_package_without_the_launcher_is_refused(tmp_path):
    assert "grillo_lettore.exe" in P.package_problem(_package(tmp_path, launcher=False))


def test_package_without_the_secure_launcher_is_refused(tmp_path):
    assert "grillo_protetto.exe" in P.package_problem(_package(tmp_path, secure=False))


def test_package_with_the_test_twin_is_refused_wherever_it_is(tmp_path):
    assert "grillo_lettore_prova.exe" in P.package_problem(_package(tmp_path, twin=True))
    other = tmp_path / "other"
    other.mkdir()
    _package(other)
    (other / "nativo").mkdir()
    (other / "nativo" / "grillo_lettore_prova.exe").write_bytes(b"x")
    assert "grillo_lettore_prova.exe" in P.package_problem(other)


class _Stop(Exception):
    """Raised by the fake build: main got past the package check."""


def _main(monkeypatch, tmp_path, *args):
    key = tmp_path / "outside.key"
    key.write_text("00" * 32)
    monkeypatch.setattr(sys, "argv", ["publish_release.py", "99.0.0", "--key", str(key), *map(str, args)])
    monkeypatch.setattr(P, "check_base", lambda repo=ROOT: None)
    monkeypatch.setattr(P.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=0, stdout="", stderr=""))

    def build(*a, **k):
        raise _Stop

    monkeypatch.setattr(P, "build", build)
    return P.main()


def test_main_refuses_a_wrong_package_and_says_why(tmp_path, monkeypatch, capsys):
    package = _package(tmp_path / "pkg", twin=True)
    assert _main(monkeypatch, tmp_path, "--package", package, "--dry-run") == 1
    assert "grillo_lettore_prova.exe" in capsys.readouterr().out


def test_main_goes_on_with_a_good_package(tmp_path, monkeypatch, capsys):
    package = _package(tmp_path / "pkg")
    with pytest.raises(_Stop):
        _main(monkeypatch, tmp_path, "--package", package, "--dry-run")
    assert "skipped" not in capsys.readouterr().out


def test_main_says_when_the_package_check_is_skipped(tmp_path, monkeypatch, capsys):
    with pytest.raises(_Stop):   # it goes on: only the check is skipped, with a line
        _main(monkeypatch, tmp_path, "--package", tmp_path / "nothing", "--dry-run")
    assert "Package check skipped" in capsys.readouterr().out


def test_create_package_stops_on_a_wrong_package(tmp_path):
    pytest.importorskip("dotenv")
    pytest.importorskip("PIL")
    pytest.importorskip("packaging")
    import create_package as C

    C.check_package(_package(tmp_path))
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(SystemExit) as stop:
        C.check_package(_package(other, launcher=False))
    assert "grillo_lettore.exe" in str(stop.value)
    twin = tmp_path / "twin"
    twin.mkdir()
    with pytest.raises(SystemExit) as stop:
        C.check_package(_package(twin, twin=True))
    assert "grillo_lettore_prova.exe" in str(stop.value)
