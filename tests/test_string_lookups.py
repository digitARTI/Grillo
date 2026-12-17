# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Every Python name that grillo/ looks up by a string must exist.

A name written as a string is invisible to pyflakes and to a rename: after the English rename,
`globals()["progid_altrui"]` in receivers.py still named the old function, and the reader died at start
with KeyError while every test passed (they all injected the function). This test reads grillo/ with `ast`
and resolves each literal it finds:

- `globals()["x"]` and `globals().get("x")`: x is defined at the top of the same module;
- `sys.modules["m"]` and `sys.modules.get("m")`: a grillo module m exists;
- `getattr(mod, "x")`, `hasattr(mod, "x")`, `setattr(mod, "x", ...)`, `delattr(mod, "x")` where mod is an
  imported grillo module: mod has x. The module is imported when it loads here (macOS cannot load the
  Windows-only ones); otherwise its top-level definitions are read with `ast`.

It also checks the tables that turn a string into a reader attribute (commands, rotor, touchpad gestures,
echo settings) and the role table of `python -m grillo`.
"""

import ast
import importlib
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
GRILLO = ROOT / "grillo"
ACCESSORS = {"getattr", "hasattr", "setattr", "delattr"}


def _str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _module_name(path: Path) -> str:
    parts = path.relative_to(ROOT).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _module_file(name: str) -> Path | None:
    base = ROOT.joinpath(*name.split("."))
    for f in (base.with_suffix(".py"), base / "__init__.py"):
        if f.exists():
            return f
    return None


def _top_level_names(tree: ast.Module) -> set[str]:
    """Names bound at module level (also inside if/try at the top, and by `global` in functions)."""
    names = set()

    def bind(target):
        for n in ast.walk(target):
            if isinstance(n, ast.Name):
                names.add(n.id)

    def visit(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    bind(t)
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                bind(node.target)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names.update(a.asname or a.name.split(".")[0] for a in node.names)
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
                for field in ("body", "orelse", "finalbody"):
                    visit(getattr(node, field, []))
                for h in getattr(node, "handlers", []):
                    visit(h.body)
    visit(tree.body)
    for n in ast.walk(tree):
        if isinstance(n, ast.Global):
            names.update(n.names)
    return names


def _has(module: str, attr: str) -> bool:
    """Does grillo module `module` have `attr`? Imported if it loads here, otherwise read with ast."""
    try:
        return hasattr(importlib.import_module(module), attr)
    except Exception:  # noqa: BLE001 - a Windows-only module does not load on macOS
        pass
    f = _module_file(module)
    if f is None:
        return False
    if attr in _top_level_names(ast.parse(f.read_text(encoding="utf-8"))):
        return True
    return _module_file(f"{module}.{attr}") is not None  # a submodule of a package


def _imported_modules(tree: ast.Module, module: str, path: Path) -> dict[str, str]:
    """Local name -> grillo module, for every import in the file that binds a grillo module."""
    out = {}
    package = module if path.name == "__init__.py" else module.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] == "grillo":
                    out[a.asname or a.name.split(".")[0]] = a.name if a.asname else "grillo"
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[:len(base) - (node.level - 1)]
                source = ".".join(base + ([node.module] if node.module else []))
            else:
                source = node.module or ""
            if source.split(".")[0] != "grillo":
                continue
            for a in node.names:
                if _module_file(f"{source}.{a.name}"):
                    out[a.asname or a.name] = f"{source}.{a.name}"
    return out


def lookups(source: str, module: str, path: Path) -> list[tuple[int, str, str, bool]]:
    """(line, kind, literal, resolves) for every string lookup of a Python name in one module's source."""
    tree = ast.parse(source)
    mine = _top_level_names(tree)
    imported = _imported_modules(tree, module, path)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript):
            key, value = _str(node.slice), node.value
            if key is None:
                continue
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "globals":
                out.append((node.lineno, "globals()[]", key, key in mine))
            elif ast.unparse(value) == "sys.modules":
                out.append((node.lineno, "sys.modules[]", key,
                            key.split(".")[0] != "grillo" or _module_file(key) is not None))
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute) and fn.attr in ("get", "pop") and node.args and _str(node.args[0]):
                key = _str(node.args[0])
                owner = fn.value
                if isinstance(owner, ast.Call) and isinstance(owner.func, ast.Name) and owner.func.id == "globals":
                    out.append((node.lineno, f"globals().{fn.attr}()", key, key in mine))
                elif ast.unparse(owner) == "sys.modules":
                    out.append((node.lineno, f"sys.modules.{fn.attr}()", key,
                                key.split(".")[0] != "grillo" or _module_file(key) is not None))
            elif (isinstance(fn, ast.Name) and fn.id in ACCESSORS and len(node.args) >= 2
                  and _str(node.args[1]) is not None and isinstance(node.args[0], ast.Name)
                  and node.args[0].id in imported):
                target = imported[node.args[0].id]
                out.append((node.lineno, f"{fn.id}({node.args[0].id})", _str(node.args[1]),
                            _has(target, _str(node.args[1]))))
    return out


def _all_lookups():
    for f in sorted(GRILLO.rglob("*.py")):
        for line, kind, key, ok in lookups(f.read_text(encoding="utf-8"), _module_name(f), f):
            yield f"{f.relative_to(ROOT).as_posix()}:{line}", kind, key, ok


def test_every_string_lookup_in_grillo_names_something_that_exists():
    broken = [(where, kind, key) for where, kind, key, ok in _all_lookups() if not ok]
    assert not broken, broken


def test_the_check_catches_a_stale_name():
    """The case that reached a user: the parameter hides the function, so the code looked it up by name."""
    source = ("def foreign_progid():\n    return False\n\n"
              "class R:\n    def __init__(self, foreign_progid=None):\n"
              "        self.f = foreign_progid or globals()['progid_altrui']\n")
    found = lookups(source, "grillo.receivers", GRILLO / "receivers.py")
    assert found == [(6, "globals()[]", "progid_altrui", False)]
    source = "from . import settings\nimport sys\nx = getattr(settings, 'leggi')\ny = sys.modules['grillo.lettore']\n"
    found = lookups(source, "grillo.reader", GRILLO / "reader.py")
    assert [(k, ok) for _, _, k, ok in found] == [("leggi", False), ("grillo.lettore", False)]
    source = "from . import settings\nx = getattr(settings, 'read')\n"
    assert [ok for *_, ok in lookups(source, "grillo.reader", GRILLO / "reader.py")] == [True]


# --- tables that turn a string into an attribute of the reader ------------------------------------------


def _tree(name: str) -> ast.Module:
    return ast.parse((GRILLO / name).read_text(encoding="utf-8"))


def _table(tree: ast.Module, name: str):
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if len(targets) == 1 and isinstance(targets[0], ast.Name) and targets[0].id == name and node.value is not None:
            # literals and `("x",) * 2`: our own constant tables, evaluated without builtins
            return eval(compile(ast.Expression(node.value), name, "eval"), {"__builtins__": {}})  # noqa: S307
    raise AssertionError(f"{name} not found")


def _reader_classes() -> list[ast.ClassDef]:
    """Reader and the parts it is made of, each in a file of its own (reader_braille.py...)."""
    reader = next(n for n in _tree("reader.py").body if isinstance(n, ast.ClassDef) and n.name == "Reader")
    parts = {b.id for b in reader.bases}
    found = [n for f in sorted(GRILLO.glob("reader_*.py")) for n in _tree(f.name).body
             if isinstance(n, ast.ClassDef) and n.name in parts]
    assert len(found) == len(parts)
    return [reader, *found]


def _reader_attributes() -> set[str]:
    classes = _reader_classes()
    attrs = {n.name for cls in classes for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for n in (n for cls in classes for n in ast.walk(cls)):
        if (isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and isinstance(n.value, ast.Name)
                and n.value.id == "self"):
            attrs.add(n.attr)
    return attrs


def _method(command_id: str) -> str:
    """commands.method() without importing commands (it needs Windows): the old ids of 0.1.x through
    migrate.COMMAND_ALIASES, the new ones as they are."""
    return _table(_tree("migrate.py"), "COMMAND_ALIASES").get(command_id, command_id)


def _command_ids() -> set[str]:
    """Every command id written in commands.py: the first field of the key table and the categories."""
    ids = set()
    for fn in _tree("commands.py").body:
        if isinstance(fn, ast.FunctionDef) and fn.name in ("_commands", "_categories"):
            for n in ast.walk(fn):
                if isinstance(n, ast.Tuple) and n.elts and _str(n.elts[0]) and fn.name == "_commands":
                    ids.add(_str(n.elts[0]))
                if isinstance(n, ast.List) and fn.name == "_categories":
                    ids.update(_str(e) for e in n.elts if _str(e))
    return ids


def test_every_command_reaches_a_method_of_the_reader():
    attrs = _reader_attributes()
    methods = _table(_tree("migrate.py"), "COMMAND_ALIASES")
    ids = _command_ids()
    assert {"read_focus", "read_title", "rotor_right"} <= ids
    assert sorted(m for m in methods.values() if m not in attrs) == []
    assert sorted(i for i in ids if _method(i) not in attrs) == []


def test_the_reader_tables_point_to_reader_attributes():
    reader, attrs = _tree("reader.py"), _reader_attributes()
    commands = set()
    for up_down in _table(reader, "_ROTOR_SETTINGS").values():
        commands.update(up_down)
    commands.update(_table(reader, "_ROTOR_GESTURES").values())
    commands.update(_table(reader, "_OBJECT_GESTURES").values())
    assert sorted(c for c in commands if _method(c) not in attrs) == []
    echo = _table(reader, "_ECHO_ATTRIBUTES")
    assert sorted(a for a in echo.values() if a not in attrs) == []
    # Reader._rotor_value: a rotor mode that is a setting (other than speed and volume) is read as
    # getattr(self, _ECHO_ATTRIBUTES.get(key, key)).
    rotor = _tree("rotor.py")
    modes = [n for n in ast.walk(rotor) if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "Mode"]
    settings = [_str(m.args[0]) for m in modes if len(m.args) > 2 and isinstance(m.args[2], ast.Constant)
                and m.args[2].value is True]
    assert settings, "no setting modes found in rotor.py"
    assert sorted(k for k in settings if k not in ("velocita", "volume") and echo.get(k, k) not in attrs) == []


def test_the_roles_of_python_m_grillo_are_argparse_destinations():
    """__main__ finds its role with getattr(args, _DESTS[role]): each role's option must store into that dest."""
    main = _tree("__main__.py")
    dests = _table(main, "_DESTS")
    stored = {}  # role -> dest, for the options written one by one
    looped = set()  # roles added in `for who in (...): add_argument(f"--{who}", dest=_DESTS[who])`
    for n in ast.walk(main):
        if isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "add_argument" and n.args:
            dest = next((k.value for k in n.keywords if k.arg == "dest"), None)
            for arg in n.args:  # every name of the option (--settings, --impostazioni)
                option = _str(arg)
                if option and option.startswith("--"):
                    stored[option[2:]] = _str(dest) if dest is not None else _str(n.args[0])[2:].replace("-", "_")
        if isinstance(n, ast.For) and isinstance(n.iter, ast.Tuple) and "_DESTS[" in ast.unparse(n):
            looped.update(_str(e) for e in n.iter.elts)
        if isinstance(n, ast.GeneratorExp) and "_DESTS[" in ast.unparse(n):
            for g in n.generators:
                if isinstance(g.iter, ast.Tuple):
                    assert {_str(e) for e in g.iter.elts} <= set(dests), ast.unparse(g.iter)
    assert looped, "the loop over the hidden roles was not found"
    assert sorted(r for r in dests if r not in looped and stored.get(r) != dests[r]) == []
