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
The tool refuses to run when the map has a collision, checked scope by scope (see `collisions`): two bindings
of one scope (module, class body, function) going to the same new name, a renamed binding taking the name of
something that scope reads from outside it (a module name, an enclosing function's name, a builtin), a
library import in the map, two attributes of one class (with its project bases) going to the same new name,
or a member taking the name of an attribute of a foreign base class (QWidget.show, Thread.name...).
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
EXCLUDED = {"tools/rename_identifiers.py", "tools/rename_map_build.py", "tools/rename_followups.py",
            "tests/test_rename_tool.py"}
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
        if keyword.iskeyword(old) or keyword.issoftkeyword(old):
            errors.append(f"name {old!r} is a keyword or a soft keyword")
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


def _offsets(text):
    """Character offset of each line start, and a converter from an ast (line, byte column) to an offset."""
    lines = _lines(text)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))

    def at(lineno, col):
        line = lines[lineno - 1]
        return starts[lineno - 1] + len(line.encode("utf-8")[:col].decode("utf-8"))

    return starts, at


DOTTED = re.compile(r"^[A-Za-z_]\w*(\.[A-Za-z_]\w*)*$")


def _literal_edit(text, at, node, new_value):
    """An edit that rewrites a plain one-quoted string literal to `new_value`, or None if it is not plain."""
    a, b = at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset)
    src = text[a:b]
    if len(src) >= 2 and src[0] in "'\"" and src[-1] == src[0] and src[1:-1] == node.value and src[:3] != src[0] * 3:
        return (a + 1, b - 1, new_value)
    return None


def _annotation_constants(tree):
    """String constants inside annotations (forward references such as `"Lettore"` or `"mod.Lettore"`)."""
    out = []
    for node in ast.walk(tree):
        anns = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            anns.append(node.returns)
        elif isinstance(node, ast.arg):
            anns.append(node.annotation)
        elif isinstance(node, ast.AnnAssign):
            anns.append(node.annotation)
        for ann in anns:
            if ann is not None:
                out += [c for c in ast.walk(ann) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
    return out


def _annotation_rename(value, names):
    """A string annotation is code Python evaluates later (`"Lettore"`, `"Disponibile | str | None"`,
    `"grillo.lettore.Lettore"`): its names follow the map. None if it does not parse or nothing changes."""
    try:
        ast.parse(value, mode="eval")
    except SyntaxError:
        return None
    if "\n" in value:
        return None
    new = rename_source(value, names)[0]
    return new if new != value else None


def _argparse_edits(tree, text, at, names):
    """`add_argument("--ferma")` stores `args.ferma`: the attribute is renamed with every other NAME, so the
    call gets `dest="<new name>"` and the flag itself stays (the command-line contract does not move).
    An explicit `dest="..."` literal and a positional name are rewritten instead."""
    edits = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument"):
            continue
        dest_kw = next((k for k in node.keywords if k.arg == "dest"), None)
        if dest_kw is not None:
            v = dest_kw.value
            if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value in names:
                e = _literal_edit(text, at, v, names[v.value])
                if e:
                    edits.append(e)
            continue
        opts = [a for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if not opts:
            continue
        if not opts[0].value.startswith("-"):  # positional: its name is the dest, and is never typed
            if opts[0].value in names:
                e = _literal_edit(text, at, opts[0], names[opts[0].value])
                if e:
                    edits.append(e)
            continue
        flag = next((o.value for o in opts if o.value.startswith("--")), opts[0].value)
        dest = flag.lstrip("-").replace("-", "_")
        if dest in names:
            last = max(node.args + node.keywords, key=lambda n: (n.end_lineno, n.end_col_offset))
            pos = at(last.end_lineno, last.end_col_offset)
            edits.append((pos, pos, f", dest={names[dest]!r}"))
    return edits


def source_edits(text, names):
    """The edits (start, end, new) that rename `text`: NAME tokens, argparse destinations, string annotations."""
    starts, at = _offsets(text)
    edits = []
    prev = None
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        # `{x!r}` in an f-string: the conversion letter after "!" is not a name
        if tok.type == tokenize.NAME and tok.string in names and not (prev and prev.string == "!"):
            (r, c), (er, ec) = tok.start, tok.end
            edits.append((starts[r - 1] + c, starts[er - 1] + ec, names[tok.string]))
        prev = tok
    if names:
        tree = ast.parse(text)
        edits += _argparse_edits(tree, text, at, names)
        for const in _annotation_constants(tree):
            new = _annotation_rename(const.value, names)
            if new is not None:
                e = _literal_edit(text, at, const, new)
                if e:
                    edits.append(e)
    return sorted(edits, key=lambda e: (e[0], e[1]))


def rename_source(text, names):
    """Apply `source_edits`; everything else stays character for character. Returns (new text, edits)."""
    edits = source_edits(text, names)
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


def _scope_label(table):
    kind = table.get_type()
    kind = getattr(kind, "value", kind)
    if kind == "module":
        return "the module"
    return f"{kind} {table.get_name()} (line {table.get_lineno()})"


def local_modules(rels):
    """Top-level names the project's own files can be imported by: the packages, and the scripts and folders of
    tools/ and tests/ (they import each other as `from bench_lettore import esito`, with tools/ on sys.path)."""
    out = set(PROJECT_TOP)
    for rel in rels:
        parts = Path(rel).parts
        if len(parts) > 1 and parts[0] in ("tools", "tests"):
            out.add(Path(parts[1]).stem)
    return out


def _foreign_imports(tree, local=PROJECT_TOP):
    """The names a library import spells (module parts and imported names; not an `as` alias, which is ours)."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mod = node.module if isinstance(node, ast.ImportFrom) else None
            for a in node.names:
                if (mod or a.name).split(".")[0] in local:
                    continue
                out |= set((mod or "").split(".")) | set(a.name.split("."))
    return out - {"", "*"}


def _is_function(table):
    return getattr(table.get_type(), "value", table.get_type()) == "function"


def _outer_reads(table):
    """Names read in this scope, or in the function scopes nested in it, that are not bound here: they come
    from an enclosing function, the module or the builtins. A class body is not seen by its methods."""
    reads = {s.get_name() for s in table.get_symbols() if s.is_referenced() and not s.is_local()}
    for child in table.get_children():
        reads |= _outer_reads(child)
    if _is_function(table):
        reads -= {s.get_name() for s in table.get_symbols() if s.is_local()}
    return reads


def collisions(rel, text, active, local=PROJECT_TOP):
    """Problems the map would cause in one file, scope by scope (module, class body, function; `symtable`):
    - two different bindings of one scope would get the same new name (`testo` and `text` both locals of one
      function, a parameter and a local, two functions of one module);
    - a renamed binding would get the name of something that scope reads from outside it (the module, an
      enclosing function, a builtin): the read would find the renamed binding instead. For a function, the
      reads of the functions nested in it count too, since they look through it;
    - a name the file imports from a library is in the map (the import would break).
    The same English name in two different scopes is fine (`testo` local in one function, `self.text` or a
    local `text` in another). Attributes are checked per class by `attribute_collisions`/`base_collisions`."""
    import symtable
    try:
        top = symtable.symtable(text, rel, "exec")
    except SyntaxError as e:
        return [f"{rel}: cannot read the scopes ({e})"]

    def new(n):
        return active.get(n, n)

    problems = []

    def walk(table):
        symbols = table.get_symbols()
        bound = {s.get_name() for s in symbols if s.is_local()}
        reads = {s.get_name() for s in symbols if s.is_referenced() and not s.is_local()}
        if _is_function(table):
            for child in table.get_children():
                reads |= _outer_reads(child) - bound
        if (bound | reads) & active.keys():
            by_new = {}
            for b in bound:
                by_new.setdefault(new(b), []).append(b)
            for n, olds in sorted(by_new.items()):
                if len(olds) > 1:
                    problems.append(f"{rel}: in {_scope_label(table)}, {', '.join(sorted(olds))} would all "
                                    f"become {n!r}")
            for r in sorted(reads):
                for b in sorted(by_new.get(new(r), [])):
                    if b in active:
                        problems.append(f"{rel}: in {_scope_label(table)}, {b} -> {new(b)!r} would hide the "
                                        f"{new(r)!r} that this scope reads from outside")
                    else:
                        problems.append(f"{rel}: in {_scope_label(table)}, {r} -> {new(r)!r} read from outside "
                                        f"would find the local {b!r} instead")
        for child in table.get_children():
            walk(child)

    walk(top)
    for name in sorted(_foreign_imports(ast.parse(text), local) & set(active)):
        problems.append(f"{rel}: {name!r} is imported from a library and cannot be renamed")
    return problems


def _project_ancestors(index, qual, seen=None):
    seen = set() if seen is None else seen
    for b in index.get(qual, (None, None, []))[2]:
        if b not in seen and _is_project(b) and b in index:
            seen.add(b)
            _project_ancestors(index, b, seen)
    return seen


def attribute_collisions(index, active):
    """Two different attributes of one class (its methods, class attributes and `self.x` stores, with those of
    its project base classes) that would get the same new name: `self.testo` and a method `text`, say."""
    problems = []
    for qual, (rel, node, _) in sorted(index.items()):
        members = {m: qual for m in class_members(node)}
        for anc in _project_ancestors(index, qual):
            for m in class_members(index[anc][1]):
                members.setdefault(m, anc)
        if not any(m in active for m in members):
            continue
        by_new = {}
        for m in members:
            by_new.setdefault(active.get(m, m), []).append(m)
        for n, olds in sorted(by_new.items()):
            if len(olds) > 1:
                where = ", ".join(f"{o} ({members[o].rsplit('.', 1)[-1]})" for o in sorted(olds))
                problems.append(f"{rel}:{node.lineno}: class {node.name}: {where} would all become {n!r}")
    return problems


# ---------------------------------------------------------------- foreign base classes

FOREIGN_DUMP = ROOT / "tools" / "rename_map" / "foreign_attrs.json"


def _module_of(rel):
    parts = list(Path(rel).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts), parts[-1] == "__init__"


def _import_table(tree, module, is_pkg):
    """Local name -> dotted name, for every import of the file (functions included)."""
    table = {}
    pkg = module.split(".") if is_pkg else module.split(".")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.asname:
                    table[a.asname] = a.name
                else:
                    table[a.name.split(".")[0]] = a.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg[: len(pkg) - (node.level - 1)] if node.level > 1 else pkg
                src = ".".join(base + ([node.module] if node.module else []))
            else:
                src = node.module
            for a in node.names:
                table[a.asname or a.name] = f"{src}.{a.name}"
    return table


def _dotted_expr(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return ".".join([node.id] + parts[::-1])
    return None


def class_index(sources):
    """{"module.Class": (rel, ClassDef, [base dotted names])} for every class of the given {rel: text}."""
    index = {}
    for rel, text in sources.items():
        tree = ast.parse(text)
        module, is_pkg = _module_of(rel)
        table = _import_table(tree, module, is_pkg)
        local = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = []
            for b in node.bases:
                d = _dotted_expr(b)
                if d is None:
                    continue
                head, _, rest = d.partition(".")
                if head in table:
                    q = table[head] + ("." + rest if rest else "")
                elif head in local and not rest:
                    q = f"{module}.{head}"
                elif head in BUILTINS and not rest:
                    q = f"builtins.{head}"
                else:
                    q = d
                bases.append(q)
            key = f"{module}.{node.name}"
            index[key if key not in index else f"{key}#{node.lineno}"] = (rel, node, bases)
    return index


def _is_project(qual):
    return qual.split(".")[0] in PROJECT_TOP


def foreign_ancestors(index, qual, seen=None):
    seen = set() if seen is None else seen
    if qual in seen:
        return set()
    seen.add(qual)
    if not _is_project(qual):
        return {qual}
    if qual not in index:
        return set()
    out = set()
    for b in index[qual][2]:
        out |= foreign_ancestors(index, b, seen)
    return out


def load_foreign_dump(path=FOREIGN_DUMP):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError:
        return {}


def foreign_attrs(qual, dump, live=True):
    """The attribute names of a foreign class: from the dump (made on Windows, with PySide6 and comtypes),
    else from importing it here. None if neither works."""
    if qual in dump:
        return set(dump[qual])
    if not live:
        return None
    import importlib
    parts = qual.split(".")
    for i in range(len(parts) - 1, 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:i]))
        except Exception:
            continue
        try:
            for attr in parts[i:]:
                obj = getattr(obj, attr)
        except AttributeError:
            return None
        return set(dir(obj))
    return None


def class_members(node):
    """Names a class defines on its instances: methods, class attributes, `self.x = ...` in its methods."""
    out = set()
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.add(child.name)
            selfname = child.args.args[0].arg if child.args.args else None
            for n in ast.walk(child):
                if (isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)
                        and isinstance(n.value, ast.Name) and n.value.id == selfname):
                    out.add(n.attr)
        elif isinstance(child, ast.Assign):
            out |= {t.id for t in child.targets if isinstance(t, ast.Name)}
        elif isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name):
            out.add(child.target.id)
    return out


def base_collisions(index, active, dump, uncovered=None):
    """A new name that an inherited foreign class already has (QWidget.show, Thread.name...): refused."""
    problems = []
    for qual, (rel, node, _) in sorted(index.items()):
        ancestors = foreign_ancestors(index, qual) - {"builtins.object"}
        if not ancestors:
            continue
        members = {m for m in class_members(node) if m in active}
        if not members:
            continue
        for anc in sorted(ancestors):
            attrs = foreign_attrs(anc, dump)
            if attrs is None:
                if uncovered is not None:
                    uncovered.add(anc)
                continue
            for m in sorted(members):
                if active[m] in attrs:
                    problems.append(f"{rel}:{node.lineno}: {node.name}.{m} -> {active[m]!r}, which {anc} "
                                    f"already has")
    return problems


# ---------------------------------------------------------------- dynamic references (--check)


PLACEHOLDER = re.compile(r"(?<!\{)\{([A-Za-z_]\w*)(?=[}:!.\[])")
WORD = re.compile(r"[A-Za-z_]\w*")


def llm_tool_names(text):
    """Functions exposed to the LLM: decorated with `@tool(...)` (grillo/tools.py, grillo/screen.py)."""
    out = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.decorator_list:
                f = d.func if isinstance(d, ast.Call) else d
                if (isinstance(f, ast.Name) and f.id == "tool") or (isinstance(f, ast.Attribute) and f.attr == "tool"):
                    out.add(node.name)
    return out


def _string_pieces(node):
    """The literal parts of an f-string or of a `+` concatenation, in order."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.JoinedStr):
        return [v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _string_pieces(node.left) + _string_pieces(node.right)
    return []


def dynamic_refs(rel, text, active, modules, paths=(), tool_names=()):
    """Lines of the --check report for one file."""
    out = []
    tree = ast.parse(text)
    module_names = set(modules)
    tools = set(tool_names) & set(active)
    path_forms = []
    for p in paths:
        forms = {p, p.replace("/", "\\")}
        if p.endswith(".py"):
            forms.add(Path(p).name)
        path_forms += [(p, f) for f in forms]
    rewritten = {id(c) for c in _annotation_constants(tree) if _annotation_rename(c.value, active) is not None}

    def mapped_in(value):
        if value in active:
            return "equal to a mapped name"
        for m in module_names:
            if m in value and re.search(r"(?<![\w.])" + re.escape(m) + r"(?![\w])", value):
                return "names a mapped module: " + m
        for p, form in path_forms:
            if form in value and re.search(r"(?<![\w.])" + re.escape(form) + r"(?![\w])", value):
                return "names a mapped path: " + p
        if NAMES_LIST.match(value):
            hits = [p for p in WORD.findall(value) if p in active]
            if hits:
                return "names a mapped name: " + ", ".join(dict.fromkeys(hits))
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in rewritten:
            v = node.value
            why = mapped_in(v)
            if why:
                out.append(f"{rel}:{node.lineno}: string {v!r} {why}")
            fields = [n for n in PLACEHOLDER.findall(v) if n in active]
            if fields:
                out.append(f"{rel}:{node.lineno}: format placeholder " + ", ".join(
                    "{" + n + "}" for n in dict.fromkeys(fields)) + f" in {v[:80]!r}")
            if tools and v not in active:
                hits = [w for w in WORD.findall(v) if w in tools]
                if hits:
                    out.append(f"{rel}:{node.lineno}: names the LLM tool " + ", ".join(dict.fromkeys(hits))
                               + f" in {v[:80]!r}")
        elif isinstance(node, ast.Call):
            f = node.func
            fname = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if fname == "dict" and isinstance(f, ast.Name):
                keys = [k.arg for k in node.keywords if k.arg in active]
                if keys:
                    out.append(f"{rel}:{node.lineno}: dict({', '.join(k + '=…' for k in keys)}): the keys "
                               f"would follow the rename")
            if fname in DYNAMIC_ATTR | {"__getattr__"}:
                # getattr(obj, "x"); obj.__getattr__("x"); monkeypatch.setattr(obj, "x", v) or ("mod.x", v)
                idx = (1,) if isinstance(f, ast.Name) else (0, 1)
                for a in [node.args[i] for i in idx if i < len(node.args)]:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        tag = f" -> {active[a.value]!r}" if a.value in active else ""
                        out.append(f"{rel}:{node.lineno}: {fname}(…, {a.value!r}){tag}")
                        break
                    pieces = _string_pieces(a)
                    if pieces:  # a name built at run time: f"eco_{quale}", "eco_" + quale
                        first = a.values[0] if isinstance(a, ast.JoinedStr) and a.values else a
                        while isinstance(first, ast.BinOp):
                            first = first.left
                        if isinstance(first, ast.Constant) and len(pieces[0]) >= 2:  # literal start: a prefix
                            hits = sorted(n for n in active if n.startswith(pieces[0]))
                        else:
                            hits = sorted(n for n in active if any(len(p) >= 2 and p in n for p in pieces))
                        if hits:
                            more = f" (+{len(hits) - 6})" if len(hits) > 6 else ""
                            out.append(f"{rel}:{node.lineno}: {fname}(…, built from {pieces!r}): may reach "
                                       + ", ".join(hits[:6]) + more)
                        break
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument"
                and node.args and not isinstance(node.args[0], ast.Constant)
                and not any(k.arg == "dest" for k in node.keywords)):
            out.append(f"{rel}:{node.lineno}: add_argument with an option built at run time: its dest is not "
                       f"followed (args.<old name> is renamed, the dest is not)")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in ("__getattr__", "__getattribute__"):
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


def dirty(root):
    """Changes to tracked files (untracked files do not count), or a message if git cannot tell."""
    r = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,
                       capture_output=True, text=True)
    if r.returncode:
        return "not a git working tree"
    return r.stdout.strip()


def run(rmap, root, mode, report=None, out=sys.stdout, dump=None):
    root = Path(root)
    active = rmap.active()
    if mode == "apply":
        d = dirty(root)
        if d:
            raise MapError("the working tree has changes, commit or stash them first:\n" + d)
    py = python_files(root)
    sources = {}
    problems = []
    local = local_modules(f.relative_to(root).as_posix() for f in py)
    for f in py:
        rel = f.relative_to(root).as_posix()
        text, bom = read_text(f)
        sources[f] = (rel, text, bom)
        problems += collisions(rel, text, active, local)
    uncovered = set()
    index = class_index({rel: text for rel, text, _ in sources.values()})
    problems += attribute_collisions(index, active)
    problems += base_collisions(index, active, load_foreign_dump() if dump is None else dump, uncovered)
    for anc in sorted(uncovered):
        print(f"warning: no attribute list for {anc} (not importable here, not in {FOREIGN_DUMP.name})",
              file=sys.stderr)
    missing = [old for old in rmap.paths if not (root / old).exists()]
    if missing:
        raise MapError("these paths of the map do not exist, nothing done:\n" + "\n".join(missing))
    if problems:
        raise MapError("the map has collisions, nothing done:\n" + "\n".join(problems))

    if mode == "check":
        tools = set()
        for rel, text, _ in sources.values():
            tools |= llm_tool_names(text)
        lines = []
        for f, (rel, text, _) in sources.items():
            lines += dynamic_refs(rel, text, active, rmap.modules(), rmap.paths, tools)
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
