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
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

pytest.importorskip("grillo.aggiorna")
import publish_release as P  # noqa: E402


def test_arguments_use_the_dest_names_main_reads():
    a = P.parse_arguments(["1.2.3", "--chiave", "k.key", "--note", "n", "--prova"])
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
