# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Rename Python identifiers and module paths across the project, from a map (Task 8 of the English move).

    python tools/rename_identifiers.py --map tools/rename_map.json --dry-run   # counts per file, writes nothing
    python tools/rename_identifiers.py --map tools/rename_map.json --check     # report of dynamic references
    python tools/rename_identifiers.py --map tools/rename_map.json             # apply: edit files, then git mv

The map (made by tools/rename_map_build.py from tools/rename_map/*.json):

    {"paths": {"grillo/lettore.py": "grillo/reader.py", "grillo/interfaccia": "grillo/interface", ...},
     "names": {"leggi_titolo": "read_title", ...},
     "keep":  ["applica", ...]}

How it works:
- Python files (grillo/, tools/, tests/, avvio.py): only NAME tokens from `tokenize` are replaced, spliced
  in by position, so comments, strings, docstrings and spacing stay exactly as they were. That covers
  definitions, uses, attribute access (`obj.nome`), keyword arguments and the expressions inside f-strings
  (Python 3.12 splits f-strings into tokens). A renamed module's old stem becomes a name of the map too
  (`lettore` -> `reader`), so `from grillo.lettore import X`, `import grillo.lettore as y`,
  `from .lettore import X` and `from grillo import lettore` all follow.
- `.bat`, `installatore/*.iss` and the CI workflows: a small text substitution limited to `-m grillo.<module>`
  and `tools\\<script>.py` (or `%~dp0<script>.py`) of the mapped paths; every change is printed.
- Then `git mv` for every path of the map (files first, inside their old folder; then folders, deepest first).
- `--check` writes no code: it lists every string literal equal to a mapped name (or a dotted / comma list of
  names with a mapped one in it, as in `mock.patch("grillo.lettore.Lettore")` or a parametrize list), and
  every `getattr`/`setattr`/`hasattr`/`delattr` with a literal name and every `__getattr__`. Those are the
  dynamic references to fix by hand.

A name mapped to itself is left alone (a way to say "already fine"). Names in `keep` are never renamed.
The tool refuses to run when the map has a collision in some file: two names of that file going to the same
new name, a new name already defined in that file, a new name that is a builtin used as a plain name there,
or a new name imported in that file from outside the project.
"""

import argparse
import ast
import builtins
import io
import json
import keyword
import re
import subprocess
import sys
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY_DIRS = ("grillo", "tools", "tests")
PY_FILES = ("avvio.py",)
# The tool, its map builder and its tests talk about Italian names on purpose: left out of the rename.
EXCLUDED = {"tools/rename_identifiers.py", "tools/rename_map_build.py", "tests/test_rename_tool.py"}
TEXT_GLOBS = ("*.bat", "tools/*.bat", "installatore/*.iss", ".github/workflows/*.yml")
PROJECT_TOP = {"grillo", "tools", "tests", "avvio", "conftest"}
DYNAMIC_ATTR = {"getattr", "setattr", "hasattr", "delattr"}
BUILTINS = set(dir(builtins))
NAMES_LIST = re.compile(r"^\s*[A-Za-z_]\w*(\s*[.,]\s*[A-Za-z_]\w*)*\s*,?\s*$")


class MapError(Exception):
    pass


@dataclass
class RenameMap:
    paths: dict  # old path (posix, relative to the root) -> new path
    names: dict  # old name -> new name (module stems of renamed paths included)
    keep: set = field(default_factory=set)

    def active(self):
        """The names that really change."""
        return {o: n for o, n in self.names.items() if o != n and o not in self.keep}

    def modules(self):
        """Old dotted module -> new dotted module, for every mapped path that is a module or a package."""
        out = {}
        for old, new in self.paths.items():
            out[_dotted(old)] = _dotted(new)
        return out


def _dotted(path):
    p = Path(path)
    parts = list(p.parent.parts) + [p.stem if p.suffix == ".py" else p.name]
    return ".".join(parts)


def _stem(path):
    p = Path(path)
    return p.stem if p.suffix == ".py" else p.name


def load_map(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return make_map(data.get("paths", {}), data.get("names", {}), data.get("keep", []))


def make_map(paths, names, keep=()):
    errors = []
    keep = set(keep)
    names = dict(names)
    for kind, table in (("path", paths), ("name", names)):
        for old, new in table.items():
            if new is None:
                errors.append(f"{kind} {old!r} has no translation (null)")
    for old, new in names.items():
        if new is None:
            continue
        if not new.isidentifier() or keyword.iskeyword(new):
            errors.append(f"name {old!r} -> {new!r}: not a valid identifier")
        if old in keep and new != old:
            errors.append(f"name {old!r} is in keep and cannot be renamed")
    for old, new in paths.items():
        if new is None:
            continue
        os_, ns = _stem(old), _stem(new)
        if Path(old).suffix != Path(new).suffix:
            errors.append(f"path {old!r} -> {new!r}: the extension changes")
        if not ns.isidentifier() or keyword.iskeyword(ns):
            errors.append(f"path {old!r} -> {new!r}: {ns!r} is not a valid module name")
        if os_ in keep and ns != os_:
            errors.append(f"path {old!r}: {os_!r} is in keep")
        if os_ != ns:
            if names.get(os_, ns) != ns:
                errors.append(f"module {os_!r} goes to {ns!r} as a path but to {names[os_]!r} as a name")
            names[os_] = ns
    if errors:
        raise MapError("\n".join(errors))
    rmap = RenameMap(dict(paths), names, keep)
    _check_path_layout(rmap)
    return rmap


def _map_path(rmap, path):
    """Where a path ends up once every entry of the map has moved (folders included)."""
    parts = Path(path).parts
    out = []
    for i in range(len(parts)):
        old = Path(*parts[: i + 1]).as_posix()
        new = rmap.paths.get(old)
        out.append(Path(new).name if new else parts[i])
    return Path(*out).as_posix()


def _check_path_layout(rmap):
    errors = []
    for old, new in rmap.paths.items():
        if _map_path(rmap, old) != Path(new).as_posix():
            errors.append(f"path {old!r} -> {new!r}: only the last part may change, and its folder must follow "
                          f"the map (expected {_map_path(rmap, old)!r})")
    if errors:
        raise MapError("\n".join(errors))


# ---------------------------------------------------------------- Python sources


def _lines(text):
    return io.StringIO(text).readlines()  # splits on "\n" only, like tokenize's readline


def rename_source(text, names):
    """Replace the NAME tokens of `text` found in `names`; everything else stays character for character.
    Returns (new text, number of replacements)."""
    lines = _lines(text)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    edits = []
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.NAME and tok.string in names:
            (r, c), (er, ec) = tok.start, tok.end
            edits.append((starts[r - 1] + c, starts[er - 1] + ec, names[tok.string]))
    out, last = [], 0
    for a, b, new in edits:
        out.append(text[last:a])
        out.append(new)
        last = b
    out.append(text[last:])
    return "".join(out), len(edits)


def read_text(path):
    raw = Path(path).read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return raw[3 if bom else 0:].decode("utf-8"), bom


def write_text(path, text, bom):
    Path(path).write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))


@dataclass
class FileNames:
    tokens: set   # every NAME token of the file
    defined: set  # names the file binds: defs, classes, parameters, assignments, attributes it sets, imports
    bare: set     # names used or bound as plain names (not as an attribute or a method/class attribute)
    foreign: set  # names bound by imports from outside the project
    imported: set = field(default_factory=set)  # names bound by an import without "as" (defined elsewhere)


def file_names(text):
    tokens = {t.string for t in tokenize.generate_tokens(io.StringIO(text).readline) if t.type == tokenize.NAME}
    tree = ast.parse(text)
    defined, bare, foreign, imported = set(), set(), set(), set()

    def visit(node, in_class):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
            if not in_class:
                bare.add(node.name)
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
            bare.add(node.arg)
        elif isinstance(node, ast.Name):
            bare.add(node.id)
            if isinstance(node.ctx, ast.Store):
                defined.add(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            defined.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            mod = node.module if isinstance(node, ast.ImportFrom) else None
            local = isinstance(node, ast.ImportFrom) and node.level > 0
            for a in node.names:
                bound = a.asname or a.name.split(".")[0]
                defined.add(bound)
                bare.add(bound)
                if not a.asname:
                    imported.add(bound)
                top = (mod or a.name).split(".")[0]
                if not local and top not in PROJECT_TOP:
                    foreign.add(bound)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            defined.update(node.names)
            bare.update(node.names)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
            bare.add(node.name)
        elif isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
            defined.add(node.name)
            bare.add(node.name)
        for child in ast.iter_child_nodes(node):
            # The body of a class holds attributes and methods; class-level assignments are attributes too.
            if isinstance(node, ast.ClassDef) and child in node.body:
                if isinstance(child, (ast.Assign, ast.AnnAssign)):
                    for t in (child.targets if isinstance(child, ast.Assign) else [child.target]):
                        if isinstance(t, ast.Name):
                            defined.add(t.id)
                    value = child.value
                    if value is not None:
                        visit(value, False)
                    continue
                visit(child, True)
            else:
                visit(child, False)

    visit(tree, False)
    return FileNames(tokens, defined, bare, foreign, imported)


def collisions(rel, fn, active):
    """Problems the map would cause in one file (see the module docstring)."""
    present = {o: n for o, n in active.items() if o in fn.tokens}
    problems = []
    by_new = {}
    for old, new in present.items():
        by_new.setdefault(new, []).append(old)
    for new, olds in sorted(by_new.items()):
        both = sorted(o for o in olds if o in fn.defined)
        if len(both) > 1:
            problems.append(f"{rel}: {', '.join(both)} would all become {new!r}")
        if new in fn.defined and new not in present:
            problems.append(f"{rel}: {', '.join(sorted(olds))} -> {new!r}, which this file already defines")
        if new in fn.foreign and new not in present:
            problems.append(f"{rel}: {', '.join(sorted(olds))} -> {new!r}, a name this file imports from a library")
        if new in BUILTINS:
            plain = sorted(o for o in olds if o in fn.bare)
            if plain:
                problems.append(f"{rel}: {', '.join(plain)} -> {new!r} would hide the builtin {new!r}")
    return problems


# ---------------------------------------------------------------- dynamic references (--check)


def dynamic_refs(rel, text, active, modules):
    """Lines of the --check report for one file."""
    out = []
    tree = ast.parse(text)
    module_names = set(modules)

    def mapped_in(value):
        if value in active:
            return "equal to a mapped name"
        if NAMES_LIST.match(value):
            pieces = re.findall(r"[A-Za-z_]\w*", value)
            hits = [p for p in pieces if p in active]
            if hits:
                return "names a mapped name: " + ", ".join(dict.fromkeys(hits))
        for m in module_names:
            if m in value and re.search(r"(?<![\w.])" + re.escape(m) + r"(?![\w])", value):
                return "names a mapped module: " + m
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            why = mapped_in(node.value)
            if why:
                out.append(f"{rel}:{node.lineno}: string {node.value!r} {why}")
        elif isinstance(node, ast.Call):
            f = node.func
            fname = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if fname in DYNAMIC_ATTR | {"__getattr__"}:
                # getattr(obj, "x"); obj.__getattr__("x"); monkeypatch.setattr(obj, "x", v) or ("mod.x", v)
                idx = (1,) if isinstance(f, ast.Name) else (0, 1)
                for a in [node.args[i] for i in idx if i < len(node.args)]:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        tag = f" -> {active[a.value]!r}" if a.value in active else ""
                        out.append(f"{rel}:{node.lineno}: {fname}(…, {a.value!r}){tag}")
                        break
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in ("__getattr__", "__getattribute__"):
            out.append(f"{rel}:{node.lineno}: def {node.name}: attribute names chosen at run time")
    return sorted(set(out), key=lambda s: (int(s.split(":")[1]), s))


# ---------------------------------------------------------------- .bat / .iss / workflows


def rename_text_refs(text, rmap):
    """`-m grillo.<module>` and `tools\\<script>.py` / `%~dp0<script>.py` of the mapped paths.
    Returns (new text, list of (old, new))."""
    modules = rmap.modules()
    scripts = {Path(o).name: Path(n).name for o, n in rmap.paths.items()
               if Path(o).parent.as_posix() == "tools" and o.endswith(".py")}
    changes = []

    def module(m):
        dotted = m.group(2)
        parts = dotted.split(".")
        new = list(parts)
        for i in range(len(parts)):
            old_prefix = ".".join(parts[: i + 1])
            if old_prefix in modules:
                new[i] = modules[old_prefix].split(".")[-1]
        result = ".".join(new)
        if result != dotted:
            changes.append((dotted, result))
        return m.group(1) + result

    def script(m):
        old = m.group(2)
        if old in scripts:
            changes.append((m.group(1) + old, m.group(1) + scripts[old]))
            return m.group(1) + scripts[old]
        return m.group(0)

    text = re.sub(r"(-m\s+)((?:grillo|tools)(?:\.\w+)+)", module, text)
    text = re.sub(r"(tools[\\/]|%~dp0)(\w+\.py)\b", script, text)
    return text, changes


# ---------------------------------------------------------------- files and moves


def python_files(root):
    root = Path(root)
    files = []
    for d in PY_DIRS:
        if (root / d).is_dir():
            files += sorted((root / d).rglob("*.py"))
    files += [root / f for f in PY_FILES if (root / f).is_file()]
    return [f for f in files if "__pycache__" not in f.parts and f.relative_to(root).as_posix() not in EXCLUDED]


def text_files(root):
    root = Path(root)
    out = []
    for g in TEXT_GLOBS:
        out += sorted(root.glob(g))
    return out


def moves(rmap):
    """(src, dst) pairs in the order git mv must run: deepest first, each one renaming only its last part."""
    out = []
    for old in sorted(rmap.paths, key=lambda p: (-len(Path(p).parts), p)):
        new = rmap.paths[old]
        if Path(old).name != Path(new).name:
            out.append((old, (Path(old).parent / Path(new).name).as_posix()))
    return out


def run(rmap, root, mode, report=None, out=sys.stdout):
    root = Path(root)
    active = rmap.active()
    py = python_files(root)
    sources = {}
    problems = []
    for f in py:
        rel = f.relative_to(root).as_posix()
        text, bom = read_text(f)
        sources[f] = (rel, text, bom)
        problems += collisions(rel, file_names(text), active)
    missing = [old for old in rmap.paths if not (root / old).exists()]
    if missing:
        raise MapError("these paths of the map do not exist, nothing done:\n" + "\n".join(missing))
    if problems:
        raise MapError("the map has collisions, nothing done:\n" + "\n".join(problems))

    if mode == "check":
        lines = []
        for f, (rel, text, _) in sources.items():
            lines += dynamic_refs(rel, text, active, rmap.modules())
        body = "\n".join(lines) + ("\n" if lines else "")
        target = Path(report) if report else root / "rename-check.txt"
        target.write_text(body, encoding="utf-8")
        print(f"{len(lines)} dynamic references -> {target}", file=out)
        return lines

    total = 0
    for f, (rel, text, bom) in sources.items():
        new, n = rename_source(text, active)
        if n:
            total += n
            print(f"{rel}: {n}", file=out)
            if mode == "apply":
                write_text(f, new, bom)
    for f in text_files(root):
        rel = f.relative_to(root).as_posix()
        text, bom = read_text(f)
        new, changes = rename_text_refs(text, rmap)
        for old, nw in changes:
            print(f"{rel}: {old} -> {nw}", file=out)
        if changes and mode == "apply":
            write_text(f, new, bom)
    for src, dst in moves(rmap):
        print(f"git mv {src} {dst}", file=out)
        if mode == "apply":
            subprocess.run(["git", "mv", src, dst], cwd=root, check=True)
    print(f"{total} names replaced in {len(py)} Python files", file=out)
    return total


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--map", default=str(ROOT / "tools" / "rename_map.json"))
    ap.add_argument("--root", default=str(ROOT))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="write the report of dynamic references, change nothing")
    g.add_argument("--dry-run", action="store_true", help="print the counts per file, change nothing")
    ap.add_argument("--report", help="where --check writes (default: rename-check.txt in the root)")
    args = ap.parse_args(argv)
    try:
        rmap = load_map(args.map)
        mode = "check" if args.check else "dry-run" if args.dry_run else "apply"
        run(rmap, args.root, mode, args.report)
    except MapError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
