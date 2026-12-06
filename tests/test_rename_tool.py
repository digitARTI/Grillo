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
    return ri.collisions("f.py", src, names)


def test_collision_refusal():
    # two names of the same scope on one new name
    assert _collisions("def leggi(): pass\ndef lettura(): pass\n", {"leggi": "read", "lettura": "read"})
    # a new name the scope already binds
    assert _collisions("def leggi(): pass\ndef read(): pass\n", {"leggi": "read"})
    # a builtin read in the scope
    assert _collisions("def apri(): pass\nopen('x')\n", {"apri": "open"})
    # a name imported from a library, in the same scope
    assert _collisions("from pathlib import Path\npercorso = 1\n", {"percorso": "Path"})
    # a name a library import spells is in the map; its "as" alias is ours
    assert _collisions("from bibli import valore\n", {"valore": "value"})
    assert not _collisions("from bibli import Valore as valore\nvalore()\n", {"valore": "value"})
    # fine: a method may take a builtin's name, and a name that is only used (not defined) here
    assert not _collisions("class A:\n    def apri(self): pass\n    tipo = 1\nA().apri()\n",
                           {"apri": "open", "tipo": "type"})
    assert not _collisions("x.leggi()\nf.read()\n", {"leggi": "read"})
    # fine: swapping two names
    assert not _collisions("a = 1\nb = 2\n", {"a": "b", "b": "a"})


def test_collisions_are_per_scope():
    m = {"testo": "text", "stato": "state", "tipo": "type"}
    # the same English name in different scopes, and as an attribute: fine
    assert not _collisions("def f(testo):\n    return testo\n"
                           "def g(w):\n    text = w.text()\n    w.text = 1\n    return text\n", m)
    assert not _collisions("class A:\n    def f(self, stato):\n        self.state = stato\n", m)
    # a builtin name taken where the builtin is not read: fine
    assert not _collisions("def f(tipo):\n    return tipo + 1\n", m)
    # two locals of one function
    probs = _collisions("def f(w):\n    testo = 1\n    text = 2\n    return testo + text\n", m)
    assert probs == ["f.py: in function f (line 1), testo, text would all become 'text'"]
    # a parameter and a local
    assert _collisions("def f(stato):\n    state = stato\n    return state\n", m)
    # the builtin read in that function, also from a nested function
    assert _collisions("def f(tipo):\n    return type(tipo)\n", m)
    assert _collisions("def f(tipo):\n    def g(x):\n        return type(x)\n    return g\n", m)
    # a module name read in the function, from inside a method
    probs = _collisions("text = 'x'\nclass A:\n    def f(self, testo):\n        return testo + text\n", m)
    assert probs and "function f (line 3), testo -> 'text' would hide" in probs[0]
    # a class body does not hide names from its methods
    assert not _collisions("text = 'x'\nclass A:\n    testo = 1\n    def f(self):\n        return text\n", m)
    # an outer name renamed onto a local of the function (`from grillo import scelta` read where `choice` is local)
    probs = _collisions("from grillo import scelta\ndef f():\n    choice = 1\n    return scelta.x, choice\n",
                        {"scelta": "choice"})
    assert probs == ["f.py: in function f (line 2), scelta -> 'choice' read from outside would find the local "
                     "'choice' instead"]
    # an outer name that is renamed too follows the rename: fine
    assert not _collisions("stato = 1\ndef f(testo):\n    return testo, stato\n", {"stato": "state",
                                                                                         "testo": "text"})


def _attr_problems(sources, names):
    return ri.attribute_collisions(ri.class_index(sources), names)


def test_attribute_collisions_per_class():
    m = {"testo": "text", "mostra": "show"}
    # one class with self.testo and a method text
    probs = _attr_problems({"grillo/a.py": "class A:\n    def __init__(self):\n        self.testo = 1\n"
                                           "    def text(self): pass\n"}, m)
    assert probs == ["grillo/a.py:1: class A: testo (A), text (A) would all become 'text'"]
    # through a project base class in another file
    srcs = {"grillo/a.py": "class A:\n    def text(self): pass\n",
            "grillo/b.py": "from grillo.a import A\nclass B(A):\n    def __init__(self):\n        self.testo = 1\n"}
    assert any("class B: testo (B), text (A)" in p for p in _attr_problems(srcs, m))
    # two unrelated classes: fine
    srcs = {"grillo/a.py": "class A:\n    def text(self): pass\nclass B:\n    testo = 1\n"}
    assert not _attr_problems(srcs, m)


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
    (tmp_path / "avvia.bat").write_bytes(b"python -m grillo.interfaccia.finestre\r\n")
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


INSTALLA_PASSI = '''import argparse
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--ferma", action="store_true", help="close Grillo if it runs from --cartella")
    parser.add_argument("--pulisci-dati", action="store_true", help="remove the user's settings, memory and keys")
    parser.add_argument("--cartella", type=Path, help="the Grillo folder")
    args = parser.parse_args(argv)
    return args.ferma, args.pulisci_dati, args.cartella
'''


def test_argparse_flags_stay_and_dest_follows():
    names = {"ferma": "stop", "pulisci_dati": "clean_data", "cartella": "folder"}
    out = _ren(INSTALLA_PASSI, names)
    assert 'parser.add_argument("--ferma", action="store_true", help="close Grillo if it runs from --cartella", ' \
           "dest='stop')" in out
    assert 'parser.add_argument("--pulisci-dati", action="store_true", ' in out and "dest='clean_data')" in out
    assert 'parser.add_argument("--cartella", type=Path, help="the Grillo folder", dest=\'folder\')' in out
    assert "return args.stop, args.clean_data, args.folder" in out
    ns = {}
    exec(compile(out, "installa_passi.py", "exec"), ns)
    assert ns["main"](["--ferma", "--pulisci-dati", "--cartella", "X"]) == (True, True, Path("X"))
    # explicit dest literal and positional name are rewritten; a flag without a mapped dest is left alone
    src = ('p.add_argument("-c", dest="cartella")\np.add_argument("cartella")\n'
           'p.add_argument("--verbose",)\nx = a.cartella\n')
    assert _ren(src, names) == ('p.add_argument("-c", dest="folder")\np.add_argument("folder")\n'
                                'p.add_argument("--verbose",)\nx = a.folder\n')


def test_string_annotations():
    names = {"Lettore": "Reader", "lettore": "reader", "Disponibile": "Available"}
    src = ('def f(x: "Lettore", y: "str") -> "grillo.lettore.Lettore":\n    z: list["Lettore"] = []\n'
           '    return "Lettore"\n'
           'def g() -> "Disponibile | str | None":\n    w: "dict[str, Lettore]" = {}\n')
    assert _ren(src, names) == ('def f(x: "Reader", y: "str") -> "grillo.reader.Reader":\n'
                                '    z: list["Reader"] = []\n    return "Lettore"\n'
                                'def g() -> "Available | str | None":\n    w: "dict[str, Reader]" = {}\n')


def test_fstring_conversion_letter_is_not_a_name():
    assert _ren('f"{a!r} {b!s:>{r}}"\n', {"r": "x", "s": "y", "a": "z"}) == 'f"{z!r} {b!s:>{x}}"\n'


def test_old_keywords_refused():
    for old in ("match", "type", "_", "class"):
        with pytest.raises(ri.MapError):
            ri.make_map({}, {old: "something"})


def test_reports_more_dynamic_refs():
    src = ('URL = "https://x/{revisione}/{nome:>3}/{{lettore}}"\n'
           'd = dict(nome=1, size=2)\n'
           'p = "grillo/lettore.py"\nq = "lettore.py"\nw = "grillo\\\\interfaccia"\n'
           'getattr(self, f"eco_{quale}")()\n'
           'getattr(self, "leggi_" + x)\n'
           'PROMPT = "Use apri_programma, then clicca."\n')
    active = {"revisione": "revision", "nome": "name", "lettore": "reader", "interfaccia": "interface",
              "eco_parole": "echo_words", "eco_caratteri": "echo_chars", "cambia_eco_parole": "x", "leggi_titolo": "read_title",
              "apri_programma": "open_program", "clicca": "click", "quale": "which"}
    paths = {"grillo/lettore.py": "grillo/reader.py", "grillo/interfaccia": "grillo/interface"}
    out = "\n".join(ri.dynamic_refs("f.py", src, active, {"grillo.lettore": "grillo.reader"}, paths,
                                    {"apri_programma", "clicca"}))
    assert "f.py:1: format placeholder {revisione}, {nome} in" in out
    assert "f.py:2: dict(nome=…): the keys would follow the rename" in out
    assert "f.py:3: string 'grillo/lettore.py' names a mapped path: grillo/lettore.py" in out
    assert "f.py:4: string 'lettore.py' names a mapped path: grillo/lettore.py" in out
    assert "f.py:5: string 'grillo\\\\interfaccia' names a mapped path: grillo/interfaccia" in out
    assert "f.py:6: getattr(…, built from ['eco_']): may reach eco_caratteri, eco_parole" in out
    assert "f.py:7: getattr(…, built from ['leggi_']): may reach leggi_titolo" in out
    assert "f.py:8: names the LLM tool apri_programma, clicca in" in out
    built = ri.dynamic_refs("g.py", 'for w in ("nucleo",):\n    p.add_argument(f"--{w}")\np.add_argument("--x")\n',
                            {"nucleo": "core"}, {})
    assert any(r.startswith("g.py:2: add_argument with an option built at run time") for r in built)
    assert not any(r.startswith("g.py:3:") for r in built)
    assert ri.llm_tool_names('@tool("x", nome="y")\ndef apri_programma(nome): pass\n'
                             '@t.tool\ndef clicca(): pass\ndef altro(): pass\n') == {"apri_programma", "clicca"}


def _base_problems(sources, names, dump):
    return ri.base_collisions(ri.class_index(sources), names, dump)


def test_foreign_base_methods_refused():
    dump = {"PySide6.QtWidgets.QWidget": ["show", "close", "update"]}
    sources = {"grillo/orb.py": "from PySide6.QtWidgets import QWidget\n"
                                "class Orb(QWidget):\n    def mostra(self): pass\n"
                                "    def chiudi_tutto(self): pass\n",
               "grillo/note.py": "from .orb import Orb\nclass Note(Orb):\n"
                                 "    def __init__(self):\n        self.aggiorna_ora = 1\n"}
    names = {"mostra": "show", "chiudi_tutto": "close_all", "aggiorna_ora": "update"}
    probs = _base_problems(sources, names, dump)
    assert any("Orb.mostra -> 'show', which PySide6.QtWidgets.QWidget already has" in p for p in probs)
    assert any("Note.aggiorna_ora -> 'update'" in p for p in probs)
    assert not any("chiudi_tutto" in p for p in probs)
    # without a dump entry, a stdlib base is imported here
    thread = {"tools/t.py": "import threading\nclass Lavoro(threading.Thread):\n"
                            "    def __init__(self):\n        self.nome = 'x'\n"}
    assert _base_problems(thread, {"nome": "name"}, {}) == [
        "tools/t.py:2: Lavoro.nome -> 'name', which threading.Thread already has"]
    # the shipped dump covers every foreign base class of the tree
    root = Path(__file__).resolve().parent.parent
    srcs = {f.relative_to(root).as_posix(): ri.read_text(f)[0] for f in ri.python_files(root)}
    index = ri.class_index(srcs)
    dumped = ri.load_foreign_dump()
    bases = set().union(*(ri.foreign_ancestors(index, q) for q in index))
    assert bases <= set(dumped), sorted(bases - set(dumped))


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_apply_refuses_a_dirty_tree(tmp_path):
    (tmp_path / "grillo").mkdir()
    f = tmp_path / "grillo" / "a.py"
    f.write_text("leggi = 1\n", encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(git + ["add", "."], cwd=tmp_path, check=True)
    subprocess.run(git + ["commit", "-qm", "x"], cwd=tmp_path, check=True)
    f.write_text("leggi = 2\n", encoding="utf-8")
    mp = tmp_path / "map.json"
    mp.write_text(json.dumps({"paths": {}, "names": {"leggi": "read"}, "keep": []}), encoding="utf-8")
    assert ri.main(["--map", str(mp), "--root", str(tmp_path)]) == 1
    assert f.read_text(encoding="utf-8") == "leggi = 2\n"
    assert ri.main(["--map", str(mp), "--root", str(tmp_path), "--dry-run"]) == 0
