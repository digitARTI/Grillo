# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""tools/rename_identifiers.py: only identifiers change, the rest of the text stays as it was."""

import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import rename_identifiers as ri  # noqa: E402
import rename_map_build as rb  # noqa: E402


def _ren(text, names):
    return ri.rename_source(text, names)[0]


def test_renames_names_not_strings():
    assert _ren('leggi = "leggi"\n', {"leggi": "read"}) == 'read = "leggi"\n'
    assert _ren("def leggi():\n    '''leggi il testo'''\n    return leggi\n", {"leggi": "read"}) == (
        "def read():\n    '''leggi il testo'''\n    return read\n")


def test_keeps_formatting():
    src = ("x  =   nome  # nome resta nel commento\r\n"
           "if nome :\t\n"
           "    y = (nome ,\n"
           "         nome)   \\\n"
           "        + 1\r\n")
    out = _ren(src, {"nome": "name"})
    assert out == src.replace("nome  #", "name  #").replace("if nome", "if name").replace(
        "(nome ,", "(name ,").replace("         nome)", "         name)")
    assert "# nome resta nel commento" in out
    assert _ren(src, {}) == src


def test_renames_imports():
    names = {"Lettore": "Reader", "lettore": "reader"}
    assert _ren("from grillo.lettore import Lettore\n", names) == "from grillo.reader import Reader\n"
    assert _ren("import grillo.lettore as y\n", names) == "import grillo.reader as y\n"
    assert _ren("from .lettore import Lettore\n", names) == "from .reader import Reader\n"
    assert _ren("from . import lettore\nlettore.Lettore()\n", names) == "from . import reader\nreader.Reader()\n"


def test_module_stems_from_paths_become_names():
    m = ri.make_map({"grillo/lettore.py": "grillo/reader.py"}, {"Lettore": "Reader"})
    assert m.active() == {"Lettore": "Reader", "lettore": "reader"}
    assert _ren("from grillo.lettore import Lettore\n", m.active()) == "from grillo.reader import Reader\n"
    with pytest.raises(ri.MapError):
        ri.make_map({"grillo/lettore.py": "grillo/reader.py"}, {"lettore": "player"})


def test_fstrings_attributes_keyword_args():
    names = {"nome": "name", "larghezza": "width", "testo": "text", "voce": "voice"}
    src = 'print(f"{nome!r:>{larghezza}} {{nome}} {obj.testo}", voce=voce, sep="nome")\n'
    assert _ren(src, names) == 'print(f"{name!r:>{width}} {{nome}} {obj.text}", voice=voice, sep="nome")\n'
    multi = 'msg = f"""\n{{a}} testo\n  {nome.testo}"""  # testo\n'
    assert _ren(multi, names) == 'msg = f"""\n{{a}} testo\n  {name.text}"""  # testo\n'


def test_keep_and_identity_are_not_renamed():
    m = ri.make_map({}, {"applica": "applica", "leggi": "read", "lettore": "lettore"}, keep=["applica"])
    assert m.active() == {"leggi": "read"}
    with pytest.raises(ri.MapError):
        ri.make_map({}, {"applica": "apply"}, keep=["applica"])
    with pytest.raises(ri.MapError):
        ri.make_map({"grillo/aggiorna.py": "grillo/update.py"}, {}, keep=["aggiorna"])


def test_refuses_bad_names():
    with pytest.raises(ri.MapError):
        ri.make_map({}, {"da": "from"})
    with pytest.raises(ri.MapError):
        ri.make_map({}, {"nome": None})
    with pytest.raises(ri.MapError):
        ri.make_map({"grillo/interfaccia/finestre.py": "grillo/interface/windows.py"}, {})


def _collisions(src, names):
    return ri.collisions("f.py", ri.file_names(src), names)


def test_collision_refusal():
    # two names of the same file on one new name
    assert _collisions("def leggi(): pass\ndef lettura(): pass\n", {"leggi": "read", "lettura": "read"})
    # a new name the file already defines
    assert _collisions("def leggi(): pass\ndef read(): pass\n", {"leggi": "read"})
    # a builtin used as a plain name
    assert _collisions("def apri(): pass\nopen('x')\n", {"apri": "open"})
    # a name imported from a library
    assert _collisions("from pathlib import Path\npercorso = 1\n", {"percorso": "Path"})
    # fine: a method may take a builtin's name, and a name that is only used (not defined) here
    assert not _collisions("class A:\n    def apri(self): pass\n    tipo = 1\nA().apri()\n",
                           {"apri": "open", "tipo": "type"})
    assert not _collisions("x.leggi()\nf.read()\n", {"leggi": "read"})
    # fine: swapping two names
    assert not _collisions("a = 1\nb = 2\n", {"a": "b", "b": "a"})


def test_reports_dynamic_refs():
    src = ("getattr(lettore, 'leggi')()\n"
           "setattr(x, 'altro', 1)\n"
           "hasattr(x, 'leggi')\n"
           "mock.patch('grillo.lettore.Lettore.leggi')\n"
           "pytest.mark.parametrize('nome,valore', [])\n"
           "s = 'leggi'\n"
           "frase = 'leggi il testo'\n"
           "class A:\n    def __getattr__(self, n): pass\n"
           "monkeypatch.setattr(lettore, 'leggi', None)\n")
    active = {"leggi": "read", "Lettore": "Reader", "lettore": "reader", "nome": "name"}
    out = ri.dynamic_refs("f.py", src, active, {"grillo.lettore": "grillo.reader"})
    text = "\n".join(out)
    assert "f.py:1: getattr(…, 'leggi') -> 'read'" in text
    assert "f.py:2: setattr(…, 'altro')" in text
    assert "f.py:3: hasattr(…, 'leggi') -> 'read'" in text
    assert "f.py:4: string 'grillo.lettore.Lettore.leggi'" in text
    assert "f.py:5: string 'nome,valore' names a mapped name: nome" in text
    assert "f.py:6: string 'leggi' equal to a mapped name" in text
    assert "leggi il testo" not in text
    assert "f.py:9: def __getattr__" in text
    assert "f.py:10: setattr(…, 'leggi') -> 'read'" in text


def test_text_refs():
    m = ri.make_map({"grillo/agente.py": "grillo/agent.py", "tools/crea_pacchetto.py": "tools/make_package.py",
                     "tools/diagnosi_app.py": "tools/diagnose_app.py"}, {})
    text = ('python -m grillo.agente --x\n.venv\\Scripts\\python tools\\crea_pacchetto.py --commit\n'
            '"%PY%" -E -s "%~dp0diagnosi_app.py" %*\n-m grillo.installa_passi --ferma\n-m avvio\n')
    new, changes = ri.rename_text_refs(text, m)
    assert new == ('python -m grillo.agent --x\n.venv\\Scripts\\python tools\\make_package.py --commit\n'
                   '"%PY%" -E -s "%~dp0diagnose_app.py" %*\n-m grillo.installa_passi --ferma\n-m avvio\n')
    assert len(changes) == 3


def test_moves_order():
    m = ri.make_map({"grillo/interfaccia": "grillo/interface",
                     "grillo/interfaccia/finestre.py": "grillo/interface/windows.py"}, {})
    assert ri.moves(m) == [("grillo/interfaccia/finestre.py", "grillo/interfaccia/windows.py"),
                           ("grillo/interfaccia", "grillo/interface")]


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_apply_in_a_repo(tmp_path):
    (tmp_path / "grillo" / "interfaccia").mkdir(parents=True)
    (tmp_path / "grillo" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "grillo" / "interfaccia" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "grillo" / "interfaccia" / "finestre.py").write_text(
        "class Finestra:\n    pass  # Finestra\n\nNOME = 'Finestra'\n", encoding="utf-8")
    (tmp_path / "grillo" / "uso.py").write_text(
        "from grillo.interfaccia.finestre import Finestra\nfrom .interfaccia import finestre\n"
        "f = finestre.Finestra()\n", encoding="utf-8")
    (tmp_path / "avvia.bat").write_text("python -m grillo.interfaccia.finestre\r\n", encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(git + ["add", "."], cwd=tmp_path, check=True)
    subprocess.run(git + ["commit", "-qm", "x"], cwd=tmp_path, check=True)
    mp = tmp_path / "map.json"
    mp.write_text(json.dumps({"paths": {"grillo/interfaccia": "grillo/interface",
                                        "grillo/interfaccia/finestre.py": "grillo/interface/windows.py"},
                              "names": {"Finestra": "Window"}, "keep": []}), encoding="utf-8")
    out = io.StringIO()
    ri.run(ri.load_map(mp), tmp_path, "dry-run", out=out)
    assert "grillo/uso.py: 7" in out.getvalue()
    assert not (tmp_path / "grillo" / "interface").exists()
    assert ri.main(["--map", str(mp), "--root", str(tmp_path), "--check",
                    "--report", str(tmp_path / "r.txt")]) == 0
    assert (tmp_path / "r.txt").read_text(encoding="utf-8") == (
        "grillo/interfaccia/finestre.py:4: string 'Finestra' equal to a mapped name\n")
    assert (tmp_path / "grillo" / "uso.py").read_text(encoding="utf-8").startswith("from grillo.interfaccia")
    assert ri.main(["--map", str(mp), "--root", str(tmp_path)]) == 0
    assert (tmp_path / "grillo" / "interface" / "windows.py").read_text(encoding="utf-8") == (
        "class Window:\n    pass  # Finestra\n\nNOME = 'Finestra'\n")
    assert (tmp_path / "grillo" / "uso.py").read_text(encoding="utf-8") == (
        "from grillo.interface.windows import Window\nfrom .interface import windows\nf = windows.Window()\n")
    assert (tmp_path / "avvia.bat").read_bytes() == b"python -m grillo.interface.windows\r\n"


def test_main_refuses_collisions(tmp_path):
    (tmp_path / "grillo").mkdir()
    (tmp_path / "grillo" / "a.py").write_text("def leggi(): pass\ndef read(): pass\n", encoding="utf-8")
    mp = tmp_path / "map.json"
    mp.write_text(json.dumps({"paths": {}, "names": {"leggi": "read"}, "keep": []}), encoding="utf-8")
    before = (tmp_path / "grillo" / "a.py").read_text(encoding="utf-8")
    assert ri.main(["--map", str(mp), "--root", str(tmp_path)]) == 1
    assert (tmp_path / "grillo" / "a.py").read_text(encoding="utf-8") == before


def test_build_merges_areas_and_refuses_nulls(tmp_path):
    (tmp_path / "core.json").write_text(json.dumps(
        {"paths": {"grillo/lettore.py": "grillo/reader.py"}, "names": {"leggi": "read", "_nome": "_name"},
         "_also": {"leggi": ["tools"]}}), encoding="utf-8")
    (tmp_path / "tools.json").write_text(json.dumps({"paths": {}, "names": {"scrivi": None}}), encoding="utf-8")
    with pytest.raises(rb.BuildError):
        rb.merge(tmp_path, keep=["applica"])
    (tmp_path / "tools.json").write_text(json.dumps({"paths": {}, "names": {"scrivi": "write"}}), encoding="utf-8")
    merged = rb.merge(tmp_path, keep=["applica"])
    assert merged == {"paths": {"grillo/lettore.py": "grillo/reader.py"},
                      "names": {"leggi": "read", "_nome": "_name", "scrivi": "write"}, "keep": ["applica"]}
