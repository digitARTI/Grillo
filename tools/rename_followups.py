# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The hand fixes around the identifier rename of Task 8, written down so they can be replayed.

    python tools/rename_followups.py pre  [--root R]   # on the Italian tree, before tools/rename_identifiers.py
    python tools/rename_followups.py post [--root R]   # after it (and after its git mv)

Order (Task 8b):
    python tools/rename_map_build.py
    python tools/rename_followups.py pre && git commit -qam "rename: prepare"     # the tool wants a clean tree
    python tools/rename_identifiers.py --map tools/rename_map.json
    python tools/rename_followups.py post
    (then squash the two commits into the one rename commit)

`pre` clears the clashes the global map cannot express: an English local that already has the name an
Italian name of the same scope is going to get (`engine` beside the parameter `motore` in decider.choose). It
renames that one local, in that one function, to another English name.

`post` fixes the dynamic references that tools/rename_identifiers.py --check lists: method names kept in
tables, getattr with a built name, imports by name, format placeholders, LLM tool names in prompt text, .py
paths in strings. Data that leaves the process (settings keys, command ids in tasti.json, channel messages,
memory keys) stays Italian, per docs/compat-contracts.md: only the code that maps them to methods moves.

Every edit says how many times its text must be found. All edits are checked before any file is written:
if one does not match (the code moved on), nothing is written and the error says which one.
"""

import argparse
import ast
import io
import json
import re
import sys
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class FollowupError(Exception):
    pass


class Edits:
    def __init__(self, root):
        self.root = Path(root)
        self.texts = {}
        self.errors = []
        self.done = []

    def _get(self, rel):
        if rel not in self.texts:
            p = self.root / rel
            if not p.exists():
                self.errors.append(f"{rel}: missing")
                return None
            self.texts[rel] = p.read_bytes().decode("utf-8")
        return self.texts[rel]

    def sub(self, rel, old, new, count=1, regex=False, why=""):
        """Replace `old` (text, or a regex) with `new`; it must be found exactly `count` times."""
        text = self._get(rel)
        if text is None:
            return
        pat = re.compile(old if regex else re.escape(old), re.M)
        found = len(pat.findall(text))
        if found != count:
            self.errors.append(f"{rel}: {old!r} found {found} times, expected {count}")
            return
        self.texts[rel] = pat.sub(new if (regex or callable(new)) else new.replace("\\", "\\\\"), text)
        self.done.append(f"{rel}: {old!r} -> {new!r} x{count}" + (f"  ({why})" if why else ""))

    def rename_in(self, rel, qualname, mapping, why="", attrs=False, kwargs=False):
        """Rename names inside one function or class, given as `Class.method` or `f.inner`: plain names only,
        or also attributes (`self.x`) with attrs=True."""
        text = self._get(rel)
        if text is None:
            return
        node = ast.parse(text) if not qualname else _find(ast.parse(text), qualname.split("."))
        if node is None:
            self.errors.append(f"{rel}: no {qualname}")
            return
        lines = io.StringIO(text).readlines()
        starts = [0]
        for line in lines:
            starts.append(starts[-1] + len(line))
        if isinstance(node, ast.Module):
            lo, hi = 0, len(text)
        else:
            first = min([d.lineno for d in getattr(node, "decorator_list", [])] + [node.lineno])
            lo, hi = starts[first - 1], starts[node.end_lineno]
        # keyword arguments of calls (`f(valore=1)`) name the callee's parameters or data keys: left alone
        keep_kw = set() if kwargs else {(k.lineno, k.col_offset) for k in ast.walk(node)
                                         if isinstance(k, ast.keyword) and k.arg in mapping}
        edits, prev, seen = [], None, {k: 0 for k in mapping}
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            a = starts[tok.start[0] - 1] + tok.start[1]
            if (tok.type == tokenize.NAME and tok.string in mapping and lo <= a < hi
                    and (attrs or not (prev is not None and prev.string == "."))
                    and (tok.start[0], _bcol(lines, tok)) not in keep_kw):
                edits.append((a, a + len(tok.string), mapping[tok.string]))
                seen[tok.string] += 1
            prev = tok
        for k, n in seen.items():
            if not n:
                self.errors.append(f"{rel}: {k!r} not found in {qualname}")
        for a, b, new in sorted(edits, reverse=True):
            text = text[:a] + new + text[b:]
        self.texts[rel] = text
        self.done.append(f"{rel}: in {qualname or 'the whole file'}, " + ", ".join(f"{k} -> {v} x{seen[k]}" for k, v in mapping.items())
                         + (f"  ({why})" if why else ""))

    def sub_in(self, rel, qualname, old, new, why=""):
        """A regex substitution inside one function only; it must match at least once."""
        text = self._get(rel)
        if text is None:
            return
        node = _find(ast.parse(text), qualname.split("."))
        if node is None:
            self.errors.append(f"{rel}: no {qualname}")
            return
        a, b = _node_span(text, node)
        part, n = re.subn(old, new, text[a:b])
        if not n:
            self.errors.append(f"{rel}: {old!r} not found in {qualname}")
            return
        self.texts[rel] = text[:a] + part + text[b:]
        self.done.append(f"{rel}: in {qualname}, {old!r} -> {new!r} x{n}" + (f"  ({why})" if why else ""))

    def write(self):
        if self.errors:
            raise FollowupError("nothing written:\n" + "\n".join(self.errors))
        for rel, text in self.texts.items():
            (self.root / rel).write_bytes(text.encode("utf-8"))


def _bcol(lines, tok):
    """The byte column of a token (ast columns are in UTF-8 bytes, tokenize columns in characters)."""
    return len(lines[tok.start[0] - 1][: tok.start[1]].encode("utf-8"))


def _find(tree, parts):
    nodes = [tree]
    for part in parts:
        nxt = None
        for n in nodes:
            for child in ast.walk(n):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child.name == part:
                    nxt = child
                    break
            if nxt:
                break
        if nxt is None:
            return None
        nodes = [nxt]
    return nodes[0]


# ---------------------------------------------------------------- pre: clashes inside one scope


def dict_keywords(e):
    """`dict(x, nome=v)` builds a data dict whose keys are written as keyword names: the rename would change
    the keys. Written as `{**x, "nome": v}` they stay data."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import rename_identifiers as ri
    active = ri.load_map(e.root / "tools" / "rename_map.json").active()
    for f in ri.python_files(e.root):
        rel = f.relative_to(e.root).as_posix()
        text = e._get(rel)
        edits = []
        for node in ast.walk(ast.parse(text)):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict"
                    and len(node.args) <= 1 and node.keywords
                    and all(k.arg for k in node.keywords) and any(k.arg in active for k in node.keywords)):
                continue
            parts = [f"**{ast.get_source_segment(text, node.args[0])}"] if node.args else []
            parts += [f"{json.dumps(k.arg)}: {ast.get_source_segment(text, k.value)}" for k in node.keywords]
            a, b = _node_span(text, node)
            edits.append((a, b, "{" + ", ".join(parts) + "}"))
        for a, b, new in sorted(edits, reverse=True):
            text = text[:a] + new + text[b:]
        if edits:
            e.texts[rel] = text
            e.done.append(f"{rel}: {len(edits)} dict(key=...) written as a dict literal (data keys)")


def kwargs_as_dict(e, rel, callee):
    """`col.rispondi(msg, testo=t)` where the callee keeps **kwargs as data (here the keys of a channel
    message, which the asker reads as msg["testo"]): written `col.rispondi(msg, **{"testo": t})`, the keys stay.
    The post stage leaves such dicts alone (DATA_KWARGS)."""
    text = e._get(rel)
    edits = []
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
        named = [k for k in node.keywords if k.arg]
        if name != callee or not named or len(named) != len(node.keywords):
            continue
        body = ", ".join(f"{json.dumps(k.arg)}: {ast.get_source_segment(text, k.value)}" for k in named)
        a, _ = _node_span(text, named[0])
        _, b = _node_span(text, named[-1])
        edits.append((a, b, f"**{{{body}}}"))
    if not edits:
        e.errors.append(f"{rel}: no {callee}(..., key=...) call")
    for a, b, new in sorted(edits, reverse=True):
        text = text[:a] + new + text[b:]
    e.texts[rel] = text
    e.done.append(f"{rel}: {len(edits)} {callee}(key=...) written with a dict (the keys are data)")


def keys_by_meaning(e):
    """«chiave» goes to key in the map (a dict key, mostly). Where it means something more precise, or would
    meet «tasto» (also key) in one scope, it gets its own name here."""
    e.rename_in("grillo/aggiorna.py", "", {"chiavi": "public_keys", "chiave": "public_key"}, kwargs=True,
                why="the Ed25519 public keys a manifest is checked with")
    e.rename_in("tools/pubblica_release.py", "", {"chiave": "signing_key"}, why="the private signing key")
    e.sub("tools/pubblica_release.py", 'ap.add_argument("--chiave", required=True, type=Path)',
          'ap.add_argument("--chiave", required=True, type=Path, dest="signing_key")',
          why="the flag stays, its dest is the new name")
    e.rename_in("avvio.py", "messaggio", {"chiave": "key_name"}, why="the name of a message in TESTI")
    e.rename_in("grillo/braille_brlapi.py", "", {"chiave": "brlapi_key"},
                why="module function beside tasto -> key in the same module")
    e.sub("tests/test_braille_brlapi.py", 'monkeypatch.setattr(b, "chiave",', 'monkeypatch.setattr(b, "brlapi_key",',
          count=2, why="braille_brlapi.chiave -> brlapi_key")
    e.sub("grillo/interfaccia/guida.py", r"\bself\.chiave\b", "self.service_key", count=12, regex=True,
          why="Guida has self.tasto -> key too")
    # «via»: go in the map (a signal to go on); two places mean something else
    e.rename_in("grillo/interfaccia/finestra_impostazioni.py", "FinestraImpostazioni._pagina", {"via": "clear_button"},
                why="the Clear button of a setting")
    e.rename_in("grillo/lettore.py", "Lettore._cursore", {"via": "deleted"}, why="the character Backspace removed")


def console_by_meaning(e):
    """grillo/moduli/console.py (merged from main after the map was made): names whose map entry means
    something else there."""
    c = "grillo/moduli/console.py"
    e.rename_in(c, "", {"USCITA": "OUTPUT_ACTIVITY"}, why="the Windows Terminal notification activity (USCITA is EXIT_TIME elsewhere)")
    e.sub("tests/test_console_windows.py", r"\bconsole\.USCITA\b", "console.OUTPUT_ACTIVITY", count=3, regex=True,
          why="console.USCITA -> OUTPUT_ACTIVITY")
    e.rename_in(c, "Raccoglitore", {"_ultimo": "_last_at"}, attrs=True,
                why="the time of the last line (_ultimo is the last element in the reader)")
    e.rename_in(c, "ModuloConsole", {"_richiesta": "_handle_request"}, attrs=True,
                why="handles one request of the console thread (_richiesta is a request counter in the reader)")
    # Raccoglitore.tempo(now): the lines, when it is time to say them (tempo is a timestamp elsewhere)
    e.sub(c, "    def tempo(self, adesso", "    def ready_lines(self, adesso", why="Raccoglitore.tempo -> ready_lines")
    e.sub(c, "self.raccoglitore.tempo(", "self.raccoglitore.ready_lines(", why="Raccoglitore.tempo -> ready_lines")
    e.sub("tests/test_console.py", r"\br\.tempo\(", "r.ready_lines(", count=8, regex=True,
          why="Raccoglitore.tempo -> ready_lines")
    e.sub("tests/test_console_windows.py", r"\.raccoglitore\.tempo\(", ".raccoglitore.ready_lines(", count=6,
          regex=True, why="Raccoglitore.tempo -> ready_lines")


def pre(e):
    dict_keywords(e)
    keys_by_meaning(e)
    console_by_meaning(e)
    kwargs_as_dict(e, "grillo/assistente.py", "rispondi")
    kwargs_as_dict(e, "tools/prova_unica.py", "rispondi")
    e.rename_in("grillo/decider.py", "choose", {"engine": "used_engine", "choice": "chosen"},
                why="the parameter motore becomes engine; the module scelta, read there, becomes choice")
    e.rename_in("grillo/llm.py", "_crea_piano", {"steps": "clean_steps"},
                why="the parameter passi becomes steps")
    e.rename_in("grillo/tools.py", "mostra_finestra", {"title": "window_title"},
                why="the parameter titolo becomes title (an LLM tool argument)")
    e.rename_in("grillo/tools.py", "premi_tasti", {"keys": "combo_keys"},
                why="the parameter tasti becomes keys (an LLM tool argument)")
    e.rename_in("tools/banco_llm/app_finte.py", "Word.type", {"testo": "body"},
                why="beside the parameter text")
    e.rename_in("tools/banco_llm/app_finte.py", "Teams", {"aperta": "open_chat"}, attrs=True,
                why="App.opened is a method")
    e.rename_in("tools/banco_llm/app_finte.py", "VSCode", {"aperto": "open_file"}, attrs=True,
                why="App.opened is a method")
    e.rename_in("tools/banco_llm/app_finte.py", "Excel", {"valore": "cell_value"}, attrs=True,
                why="App has the attribute value")
    e.sub("tools/banco_llm/motore.py", "    def chiamate(self)", "    def model_calls(self)",
          why="Esito already has the field calls")
    e.sub("tools/banco_llm/motore.py", r"\b(esito|e)\.chiamate\b", r"\1.model_calls", count=3, regex=True,
          why="Esito.chiamate -> model_calls")
    e.rename_in("tools/banco_llm/motore.py", "esegui", {"strumenti": "tool_calls"},
                why="strumenti -> tools would hide the module grillo.tools imported there")
    e.rename_in("tools/banco_llm/motore.py", "mossa.check", {"atteso": "want"},
                why="beside attesi -> expected of the enclosing function")
    e.rename_in("tools/banco_llm/pc_finto.py", "_observe", {"prima": "clock_before"},
                why="beside the parameter before")
    e.rename_in("tools/crea_pacchetto.py", "copy_models", {"nome": "model_name"},
                why="beside the loop variable name")
    e.rename_in("tools/misura_pagina.py", "nuovo", {"atteso": "want"},
                why="beside attesi -> expected in the same function")
    # «revisione» is both the screen review (grillo/revisione.py -> review.py, so the name goes to review)
    # and the revision of a model on Hugging Face: the second one becomes revision, with its placeholder.
    why = "a model revision, not the screen review"
    e.rename_in("grillo/scarica_voci.py", "url", {"revisione": "revision"}, why=why, kwargs=True)
    e.rename_in("tools/scarica_modelli.py", "", {"revisione": "revision"}, why=why, kwargs=True)
    e.sub("grillo/url_modelli.py", "{revisione}", "{revision}", count=2, why=why)
    e.sub("tools/scarica_modelli.py", "{revisione}", "{revision}", count=1, why=why)


# ---------------------------------------------------------------- post: dynamic references

GRILLO_DOTTED = re.compile(r"(?<![\w.])grillo(?:\.[A-Za-z_]\w*)+")
SETTING_KEY = re.compile(r"^[a-z_]+\.[a-z_0-9.]+$")
ATTR_CALLS = {"getattr", "setattr", "hasattr", "delattr"}
# Calls whose keyword arguments are data keys (made by kwargs_as_dict in the pre stage)
DATA_KWARGS = {("grillo/assistant.py", "reply"), ("tools/check_unified.py", "reply")}
# Helpers that work like setattr(obj, "name", value)
SETTER_CALLS = {("tools/llm_bench/fake_pc.py", "_set")}


def _load_map(root):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import rename_identifiers as ri
    rmap = ri.load_map(Path(root) / "tools" / "rename_map.json")
    return ri, rmap


def _node_span(text, node):
    lines = io.StringIO(text).readlines()
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))

    def at(lineno, col):
        return starts[lineno - 1] + len(lines[lineno - 1].encode("utf-8")[:col].decode("utf-8"))
    return at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset)


def _code_in_string(ri, value, active):
    """A string that is a Python program importing grillo (run with `python -c` or written to a file by a
    test): its names follow the map, like any code. None if it is not one, or nothing changes."""
    if "grillo" not in value or "import" not in value:
        return None
    try:
        tree = ast.parse(value)
    except SyntaxError:
        return None
    if not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree)):
        return None
    new = ri.rename_source(value, active)[0]
    return new if new != value else None


def automatic(e, ri, rmap):
    """Rules that need no judgement, over every Python file the rename touched:
    a. getattr/setattr/hasattr/delattr (also monkeypatch.setattr, mock.patch.object) with a mapped literal name;
    b. pytest parametrize argument names, usefixtures, getfixturevalue;
    c. dotted module paths `grillo.x.y` in any string (logger names, mock.patch targets, docstrings);
    d. `__all__` entries;
    e. the paths of the map in any string (`tools/bench_lettore.py`, `lettore.py`);
    f. a string that is exactly the name of an LLM tool, and tool names with an underscore inside any string
       (prompts, descriptions), never after a dot (`intelligenti.contesto_lettore` is a setting key)."""
    active = rmap.active()
    root = e.root
    new_paths = {}
    for old, new in rmap.paths.items():
        new_paths[old] = new
        if old.endswith(".py"):
            new_paths[Path(old).name] = Path(new).name
    path_re = re.compile(r"(?<![\w.])(" + "|".join(re.escape(p) for p in sorted(new_paths, key=len, reverse=True))
                         + r")(?![\w])")
    files = [f.relative_to(root).as_posix() for f in ri.python_files(root)]
    texts = {rel: e._get(rel) for rel in files}
    tools_new = set()
    for text in texts.values():
        tools_new |= ri.llm_tool_names(text)
    old_tools = {o: n for o, n in active.items() if n in tools_new}
    # the parameters of the LLM tools, old -> new: the keys of the argument dicts written by hand
    tool_params = set()
    for rel in ("grillo/tools.py", "grillo/screen.py"):
        for fn in ast.walk(ast.parse(texts[rel])):
            if isinstance(fn, ast.FunctionDef) and fn.name in tools_new:
                for a in fn.args.args + fn.args.kwonlyargs:
                    tool_params |= {o: n for o, n in active.items() if n == a.arg}.items()
    tool_params = dict(tool_params)
    tool_word = re.compile(r"(?<![\w.])(" + "|".join(sorted((o for o in old_tools if "_" in o), key=len,
                                                            reverse=True)) + r")(?![\w])")

    # the modules of the package, by their old dotted names: `grillo.vecchia` (a folder) is not one of them
    modules = set(rmap.modules())
    for rel in files:
        if rel.startswith("grillo/"):
            new_dotted = ri._dotted(rel).removesuffix(".__init__")
            old = {n: o for o, n in rmap.modules().items()}.get(new_dotted, new_dotted)
            modules.add(old)

    def dotted(value):
        parts = value.split(".")
        if len(parts) > 1 and ".".join(parts[:2]) not in modules:
            return value
        return ".".join(active.get(p, p) for p in parts)

    for rel, text in texts.items():
        tree = ast.parse(text)
        edits = []

        def put(node, value, strict=True):
            if value == node.value:
                return
            a, b = _node_span(text, node)
            src = text[a:b]
            prefix = len(src) - len(src.lstrip("rRuU"))  # r"..." keeps its prefix
            a, src = a + prefix, src[prefix:]
            q = 3 if src[:3] in ('"""', "'''") else 1
            body = src[q:-q] if len(src) >= 2 * q and src[:1] in ("'", '"') and src[-q:] == src[:q] else None
            if body == node.value and not (prefix and "\\" in value):
                edits.append((a + q, b - q, value))
            elif strict:
                e.errors.append(f"{rel}:{node.lineno}: literal {node.value!r} is not plain, fix by hand")
            else:
                e.done.append(f"{rel}:{node.lineno}: left alone, not a plain literal: {node.value[:60]!r}")

        def str_arg(node, i):
            if len(node.args) > i and isinstance(node.args[i], ast.Constant) and isinstance(node.args[i].value, str):
                return node.args[i]
            return None

        handled = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f = node.func
                name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
                # a. dynamic attributes; object.__setattr__(obj, "x", v), obj.__getattr__("x")
                if name in ("__setattr__", "__getattr__", "__delattr__", "__getattribute__") and isinstance(f, ast.Attribute):
                    c = str_arg(node, 1 if isinstance(f.value, ast.Name) and f.value.id == "object" else 0)
                    if c is not None and c.value in active:
                        put(c, active[c.value])
                        handled.add(id(c))
                # g. f(**{"apri": x}): the keys are keyword names (not for a fake that keeps **values as data)
                for k in (node.keywords if (rel, name) not in DATA_KWARGS else []):
                    if k.arg is None:
                        for d in ast.walk(k.value):
                            if isinstance(d, ast.Dict):
                                for key in d.keys:
                                    if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in active:
                                        put(key, active[key.value])
                                        handled.add(id(key))
                if name in ATTR_CALLS or (name == "object" and isinstance(f, ast.Attribute)) or (rel, name) in SETTER_CALLS:
                    first = str_arg(node, 0)
                    if first is not None and isinstance(f, ast.Attribute) and "." in first.value:
                        put(first, dotted(first.value))  # monkeypatch.setattr("grillo.x.y", v)
                        handled.add(id(first))
                    else:
                        c = str_arg(node, 1)
                        if c is not None and c.value in active:
                            put(c, active[c.value])
                            handled.add(id(c))
                # b. pytest
                if name == "parametrize" and str_arg(node, 0) is not None:
                    c = str_arg(node, 0)
                    put(c, re.sub(r"[A-Za-z_]\w*", lambda m: active.get(m.group(0), m.group(0)), c.value))
                    handled.add(id(c))
                if name in ("usefixtures", "getfixturevalue"):
                    for c in node.args:
                        if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value in active:
                            put(c, active[c.value])
                            handled.add(id(c))
                # h. type("Name", (Base,), {"attr": v}): the keys are attribute names
                if name == "type" and isinstance(f, ast.Name) and len(node.args) == 3 and isinstance(node.args[2], ast.Dict):
                    for key in node.args[2].keys:
                        if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in active:
                            put(key, active[key.value])
                            handled.add(id(key))
                if name == "patch" and str_arg(node, 0) is not None and ri.DOTTED.match(str_arg(node, 0).value):
                    c = str_arg(node, 0)
                    put(c, dotted(c.value))
                    handled.add(id(c))
            # i. ("click", {"numero": 3}) as a scripted tool call, or f("click", {"numero": 3}): argument keys
            seq = node.args if isinstance(node, ast.Call) else node.elts if isinstance(node, (ast.Tuple, ast.List)) else []
            if (len(seq) >= 2 and isinstance(seq[0], ast.Constant) and isinstance(seq[0].value, str)
                    and (seq[0].value in tools_new or seq[0].value in old_tools) and isinstance(seq[1], ast.Dict)):
                for key in seq[1].keys:
                    if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in tool_params:
                        put(key, tool_params[key.value])
                        handled.add(id(key))
            # j. module.__dict__["NAME"]
            if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
                    and node.value.attr == "__dict__" and isinstance(node.slice, ast.Constant)
                    and isinstance(node.slice.value, str) and node.slice.value in active):
                put(node.slice, active[node.slice.value])
                handled.add(id(node.slice))
            # d. __all__, __slots__
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in ("__all__", "__slots__")
                                                    for t in node.targets):
                for c in ast.walk(node.value):
                    if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value in active:
                        put(c, active[c.value])
                        handled.add(id(c))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in handled:
                continue
            v = node.value
            code = _code_in_string(ri, v, active)
            if code is not None:  # python -c "...", a child script written by a test
                put(node, code, strict=False)
                continue
            if v in old_tools:
                put(node, old_tools[v])
                continue
            nv = GRILLO_DOTTED.sub(lambda m: dotted(m.group(0)), v)
            nv = path_re.sub(lambda m: new_paths[m.group(1)], nv)
            if not SETTING_KEY.match(nv):
                nv = tool_word.sub(lambda m: old_tools[m.group(1)], nv)
            if nv != v:
                a, b = _node_span(text, node)
                src = text[a:b]
                # apply the same substitutions to the source text of the literal (escapes stay as they are)
                ns = GRILLO_DOTTED.sub(lambda m: dotted(m.group(0)), src)
                ns = path_re.sub(lambda m: new_paths[m.group(1)], ns)
                if not SETTING_KEY.match(nv):
                    ns = tool_word.sub(lambda m: old_tools[m.group(1)], ns)
                edits.append((a, b, ns))
        if edits:
            out, last = [], 0
            for a, b, new in sorted(edits):
                if a < last:
                    continue
                out += [text[last:a], new]
                last = b
            out.append(text[last:])
            e.texts[rel] = "".join(out)
            e.done.append(f"{rel}: {len(edits)} automatic string edits")


def _table(name, pairs, comment):
    body = "".join(f"    {json.dumps(k)}: {json.dumps(v)},\n" for k, v in sorted(pairs.items()))
    return f"{comment}{name} = {{\n{body}}}\n"


def allowlists(e, rmap):
    """tests/*_allowlist.txt start each line with the path of a Python file: the paths follow the moves."""
    for f in sorted((e.root / "tests").glob("*allowlist*.txt")):
        rel = f.relative_to(e.root).as_posix()
        text = e._get(rel)
        new = re.sub(r"^([\w/]+\.py):", lambda m: rmap_path(rmap, m.group(1)) + ":", text, flags=re.M)
        if new != text:
            e.texts[rel] = new
            e.done.append(f"{rel}: file paths follow the moves")


def rmap_path(rmap, path):
    """Where a path of the old tree is after the moves."""
    parts = Path(path).parts
    out = []
    for i in range(len(parts)):
        old = Path(*parts[: i + 1]).as_posix()
        out.append(Path(rmap.paths[old]).name if old in rmap.paths else parts[i])
    return Path(*out).as_posix()


def commands(e, active):
    """Command ids stay Italian (tasti.json keys, «comando:» in braille_tasti.json, the channel message
    «comando», docs/compat-contracts.md 9.A); the reader's methods are English. commands.method() maps them,
    and every getattr(self, <command id>) of the reader goes through it."""
    text = e._get("grillo/commands.py")
    ids = sorted(set(re.findall(r'\): \("(\w+)"', text)))
    methods = {i: active.get(i, i) for i in ids}
    e.sub("grillo/commands.py", "COMMANDS = TablePerLanguage(_commands)\n",
          "COMMANDS = TablePerLanguage(_commands)\n\n" + _table(
              "METHODS", methods,
              "# The command ids are data: the keys of tasti.json, «comando:<id>» in braille_tasti.json, the «comando»\n"
              "# message of the channel. They keep their Italian names (docs/compat-contracts.md, 9.A); the reader's\n"
              "# methods are English. method() goes from one to the other; an id it does not know is taken as the\n"
              "# method name itself, so the English names work too.\n") + "\n\n"
          "def method(command_id: str) -> str:\n"
          "    \"\"\"The reader's method for a command id (Italian, as stored) or a method name.\"\"\"\n"
          "    return METHODS.get(command_id, command_id)\n",
          why="command ids -> methods")
    r = "grillo/reader.py"
    e.sub(r, 'elif kind == "comando":\n            self._with_echo(getattr(self, what))',
          'elif kind == "comando":\n            self._with_echo(getattr(self, commands.method(what)))',
          why="«comando:<id>» from braille_tasti.json")
    k = "mode." + active["chiave"]  # rotore.Modo.chiave
    e.sub(r, f"getattr(self, _ROTOR_SETTINGS[{k}][0 if up else 1])()",
          f"getattr(self, commands.method(_ROTOR_SETTINGS[{k}][0 if up else 1]))()",
          why="rotor settings: command ids")
    e.sub(r, "self._with_echo(getattr(self, _ROTOR_GESTURES[name]))",
          "self._with_echo(getattr(self, commands.method(_ROTOR_GESTURES[name])))", why="touchpad gestures")
    e.sub(r, "self._with_echo(getattr(self, _OBJECT_GESTURES[name]))",
          "self._with_echo(getattr(self, commands.method(_OBJECT_GESTURES[name])))", why="touchpad gestures")
    e.sub(r, "self._with_echo(getattr(self, name[0]))", "self._with_echo(getattr(self, commands.method(name[0])))",
          why="keyboard commands (COMMANDS, tasti.json)")
    e.sub(r, "                getattr(self, name)()\n", "                getattr(self, commands.method(name))()\n",
          why="the «comando» message from the assistant (route.py)")
    # the echo settings: the rotor mode keys and eco() name them by their Italian setting key
    echo = {"eco_caratteri": active.get("eco_caratteri", "eco_caratteri"),
            "eco_parole": active.get("eco_parole", "eco_parole")}
    e.sub(r, "_ROTOR_SETTINGS = {",
          _table("_ECHO_ATTRIBUTES", echo, "# The echo attributes, by the key of their setting (tastiera.eco_*) and rotor mode\n")
          + "_ROTOR_SETTINGS = {", why="echo attributes by setting key")
    e.sub(r, 'on = not getattr(self, f"eco_{which_one}")',
          'on = not getattr(self, _ECHO_ATTRIBUTES[f"eco_{which_one}"])', why="echo attribute built from a key")
    e.sub(r, f'return _("on") if getattr(self, {k}) else _("off")',
          f'return _("on") if getattr(self, _ECHO_ATTRIBUTES.get({k}, {k})) else _("off")',
          why="rotor mode keys are the setting keys")


def _reader_methods(e):
    tree = ast.parse(e._get("grillo/reader.py"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Reader":
            return {n.name for n in node.body if isinstance(n, ast.FunctionDef)}
    e.errors.append("grillo/reader.py: no class Reader")
    return set()


def reader_jobs(e, active):
    """The reader's queue carries jobs by name, ("guarda", t) -> self._guarda(t). The names are written in many
    modules (the braille thread's callback, the web index, the app receivers, event="..." of _in_background),
    so the table is made from the methods: every private method _x of the reader whose name x is written in
    grillo/ where a job name can be (see below) is a job. An extra entry is harmless; a missing one would
    silence a feature (tests/test_reader_jobs.py checks the producers, before and after the rename)."""
    r = "grillo/reader.py"
    methods = _reader_methods(e)
    old_of = {}
    for o, n in active.items():
        if n in methods and o.startswith("_") and not o.startswith("__"):
            old_of.setdefault(n, set()).add(o)
    for m in methods:  # private methods whose name did not change
        if m.startswith("_") and not m.startswith("__") and m not in active.values():
            old_of.setdefault(m, set()).add(m)
    # where a job name can be written: first item of a tuple (put(("x", ...)), callback(("x", ...))), any
    # string argument of the calls that enqueue (receivers' _deliver(..., "detto_da_app", ...)), event="x"
    enqueuers = {active.get(o, o) for o in ("put", "_manda", "accoda", "_consegna")}
    keyword = active["evento"]
    literals = set()

    def lit(n):
        return n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) else None

    for f in sorted((e.root / "grillo").rglob("*.py")):
        for node in ast.walk(ast.parse(e._get(f.relative_to(e.root).as_posix()))):
            if isinstance(node, ast.Tuple) and node.elts and lit(node.elts[0]):
                literals.add(lit(node.elts[0]))
            elif isinstance(node, ast.Call):
                fn = node.func
                callee = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
                if callee in enqueuers:
                    literals |= {lit(a) for a in node.args if lit(a)}
                literals |= {lit(k.value) for k in node.keywords if k.arg == keyword and lit(k.value)}
            elif isinstance(node, ast.FunctionDef):
                args = node.args.args[len(node.args.args) - len(node.args.defaults):]
                literals |= {lit(d) for a, d in zip(args, node.args.defaults) if a.arg == keyword and lit(d)}
    jobs = {o[1:]: n for n, olds in old_of.items() for o in olds if o[1:] in literals}
    for must in ("barra", "barra_avviso", "barra_tasti", "indice", "detto_da_app", "braille_da_app", "tasto",
                 "finestra_letta", "ricerca_fatta", "risposta"):
        if must not in jobs:
            e.errors.append(f"_JOBS: the job {must!r} has no method")
    e.sub(r, "# Lavori del lettore che nascono da un evento",
          _table("_JOBS", jobs, "# The jobs of the reader's queue: (name, *args) -> method\n")
          + "# Lavori del lettore che nascono da un evento", why=f"queue job names -> methods ({len(jobs)})")
    e.sub(r, 'getattr(self, "_" + ev[0])(*ev[1:])', "getattr(self, _JOBS[ev[0]])(*ev[1:])",
          why="queue job names -> methods")
    # the permanent test names the enqueuing calls and the job keyword: they follow the rename
    t = "tests/test_reader_jobs.py"
    olds = ("put", "_manda", "accoda", "_consegna")
    e.sub(t, 'ENQUEUERS = {"put", "_manda", "accoda", "_consegna"}',
          "ENQUEUERS = {" + ", ".join(json.dumps(active.get(o, o)) for o in olds) + "}", why="enqueuing calls")
    e.sub(t, 'JOB_KEYWORD = "evento"', f'JOB_KEYWORD = "{active["evento"]}"', why="the job keyword")
    e.sub(t, 'OTHER_QUEUES = {"_richieste"}', f'OTHER_QUEUES = {{"{active["_richieste"]}"}}',
          why="the console thread's queue")


def check_tables(e, active):
    """METHODS and _JOBS must point to methods of Reader."""
    methods = _reader_methods(e)
    for rel, name in (("grillo/commands.py", "METHODS"), ("grillo/reader.py", "_JOBS")):
        m = re.search(rf"^{name} = (\{{.*?\n\}})", e._get(rel), re.S | re.M)
        if not m:
            e.errors.append(f"{rel}: no {name}")
            continue
        bad = sorted(v for v in ast.literal_eval(m.group(1)).values() if v not in methods)
        if bad:
            e.errors.append(f"{rel}: {name} points to names that are not methods of Reader: {bad}")


def llm(e, active):
    """The model sees the English tool and parameter names (they come from the renamed functions); the code
    that reads its arguments and the plan tools written by hand follow."""
    params = ["nome", "titolo", "tasti", "testo", "cartella", "livello", "comando", "azione", "incolla",
              "indirizzo", "secondi", "minuti", "messaggio", "cerca", "domanda", "numero", "obiettivo"]
    pat = r"\b(args|a)\.get\((['\"])(" + "|".join(params) + r")\2"
    counts = {"grillo/llm.py": 3, "grillo/screen.py": 3, "grillo/tools.py": 6, "tools/llm_bench/engine.py": 7}
    for rel, n in counts.items():
        e.sub(rel, pat, lambda m: f"{m.group(1)}.get({m.group(2)}{active[m.group(3)]}{m.group(2)}",
              count=n, regex=True, why="arguments of a tool call")
    e.sub("grillo/screen.py", 'args = {"numero": number, "obiettivo": goal}',
          'args = {"number": number, "goal": goal}', why="arguments of a tool call")
    e.sub("tools/llm_bench/contract.py", 'json.dumps({"nome": "blocco note"})', 'json.dumps({"name": "blocco note"})',
          why="arguments of a tool call")
    # the plan tools are written by hand in llm.py: their parameters are the methods' parameters
    for old, new in (("passi", "steps"), ("esito", "outcome"), ("nota", "remark")):
        e.sub("grillo/llm.py", f'"{old}": {{"type"', f'"{new}": {{"type"', why="plan tool parameter")
        e.sub("grillo/llm.py", f'"required": ["{old}"]', f'"required": ["{new}"]', why="plan tool parameter")
    expected = {("crea_piano", "grillo/llm.py"): 8, ("crea_piano", "tools/llm_bench/decisions.py"): 2,
                ("passo_fatto", "grillo/llm.py"): 3, ("annota_app", "grillo/llm.py"): 3,
                ("annota_app", "tools/llm_bench/decisions.py"): 1}
    names = {"crea_piano": "create_plan", "passo_fatto": "step_done", "annota_app": "annotate_app"}
    for (old, rel), n in expected.items():
        e.sub(rel, rf"(?<![\w.]){old}(?!\w)", names[old], count=n, regex=True, why="plan tool name")


def prose(e):
    """English prompts and tool descriptions that name a tool or an argument with a plain Italian word
    (the automatic rule only takes names with an underscore: «clicca», «cerca» are also Italian words)."""
    for old, new in (("to click, use clicca with that number", "to click, use click with that number"),
                     ("look for it with read_screen and cerca.", "look for it with read_screen and find."),
                     ("If an app is loading or answering, use aspetta,", "If an app is loading or answering, use wait_for,")):
        e.sub("grillo/llm.py", old, new, why="tool names in the system prompt")
    e.sub("grillo/llm.py", '_CLICK_BY_WORDS = "clicca describing', '_CLICK_BY_WORDS = "click describing',
          why="the journal line is built from the tool name")
    e.sub("grillo/llm.py", "use read_screen with cerca and then clicca with the number",
          "use read_screen with find and then click with the number", why="hint to the model")
    e.sub("grillo/screen.py", "If none is right, use read_screen with cerca.", "If none is right, use read_screen with find.",
          why="text for the model")
    e.sub("grillo/screen.py", "to use with clicca. With cerca it", "to use with click. With find it",
          why="tool description")
    e.sub("grillo/screen.py", "more controls: use read_screen with cerca", "more controls: use read_screen with find",
          why="text for the model")


def catalogs(e, ri, rmap):
    """The message catalogs quote the same paths and tool names as the code (a help text names
    tools/bench_unico.py and the contesto_lettore tool): msgid and msgstr change together, then the .mo
    files are compiled again (python tools/i18n.py compile)."""
    active = rmap.active()
    olds = {}
    for old, new in rmap.paths.items():
        olds[old] = new
        if old.endswith(".py"):
            olds[Path(old).name] = Path(new).name
    tools = {o: n for o, n in active.items() if "_" in o and n in _tool_names(e, ri)}
    olds.update(tools)
    word = re.compile(r"(?<![\w.])(" + "|".join(re.escape(k) for k in sorted(olds, key=len, reverse=True)) + r")(?![\w])")
    for f in sorted((e.root / "grillo" / "locale").rglob("*.po*")):
        rel = f.relative_to(e.root).as_posix()
        text = e._get(rel)
        new = word.sub(lambda m: olds[m.group(1)], text)
        if new != text:
            e.texts[rel] = new
            e.done.append(f"{rel}: paths and tool names in messages and references")


def _tool_names(e, ri):
    out = set()
    for rel in ("grillo/tools.py", "grillo/screen.py"):
        out |= ri.llm_tool_names(e._get(rel))
    return out


def by_hand(e, active):
    """Single places, each with its reason."""
    e.sub("tests/test_braille_baum.py", 'p.kw["velocita"]', 'p.kw["speed"]',
          why="keyword arguments recorded by a fake port")
    for rel in ("tests/test_braille_handytech.py", "tests/test_braille_eurobraille.py"):
        e.sub(rel, 'options["velocita"]', 'options["speed"]', why="keyword arguments recorded by a fake port")
        e.sub(rel, 'options["parita"]', 'options["parity"]', why="keyword arguments recorded by a fake port")
    e.sub("grillo/receivers.py", '__name__ + ".crea_oggetto_jaws"', f'__name__ + ".{active["crea_oggetto_jaws"]}"',
          why="the COM server is registered as module.function (rewritten at each start, row 11.10)")
    for rel in ("tests/test_touchpad_windows.py", "tests/test_reader_never_stalls_windows.py"):
        e.sub(rel, 'getattr(l, "_" + ev[0])(*ev[1:])', 'getattr(l, sys.modules[type(l).__module__]._JOBS[ev[0]])(*ev[1:])',
              why="the test runs the reader's queue jobs itself")
    e.sub("tests/test_commands_windows.py", "assert callable(getattr(reader.Reader, m))",
          "assert callable(getattr(reader.Reader, reader.commands.method(m)))", why="command ids -> methods")
    e.sub("tests/test_touchpad_windows.py", "monkeypatch.setattr(l, name, lambda name=name: done.append(name), raising=False)",
          "monkeypatch.setattr(l, sys.modules[type(l).__module__].commands.method(name),\n"
          "                            lambda name=name: done.append(name), raising=False)",
          why="command ids -> methods")
    # the fake UI Automation element keeps its keywords as property names, which events.PROPERTIES keeps Italian
    props = re.search(r"^PROPERTIES = \{(.*?)\n\}", e._get("grillo/events.py"), re.S | re.M)
    keys = {active[k]: k for k in re.findall(r'"(\w+)":', props.group(1)) if k in active} if props else {}
    if not keys:
        e.errors.append("grillo/events.py: PROPERTIES not found")
    e.sub("tests/test_focus_windows.py", "    def __init__(self, **values):\n        self.values = values\n",
          "    def __init__(self, **values):\n"
          "        # keywords with the English names; events.PROPERTIES and the readers keep the Italian keys\n"
          "        self.values = {_PROPERTY_KEYS.get(k, k): v for k, v in values.items()}\n",
          why="fake element: keyword names -> property keys")
    e.sub("tests/test_focus_windows.py", "\n\nclass Element:\n",
          "\n\n" + _table("_PROPERTY_KEYS", keys, "") + "\n\nclass Element:\n", why="fake element")
    # grillo/__main__.py: the hidden flags --nucleo, --assistente, --interfaccia are made in a loop, so
    # their dest stays Italian while args.nucleo became args.core: the loop names the dest; the role names
    # (process names, log names) stay
    dests = {w: active[w] for w in ("nucleo", "assistente", "interfaccia", "lettore", "impostazioni")}
    e.sub("grillo/__main__.py", 'for who in ("nucleo", "assistente", "interfaccia"):\n'
          '        parser.add_argument(f"--{who}", action="store_true", help=argparse.SUPPRESS)',
          'for who in ("nucleo", "assistente", "interfaccia"):\n'
          '        parser.add_argument(f"--{who}", action="store_true", help=argparse.SUPPRESS, dest=_DESTS[who])',
          why="argparse dest of a flag built at run time")
    e.sub("grillo/__main__.py", 'if getattr(args, r)),', 'if getattr(args, _DESTS[r])),',
          why="argparse dest by role name")
    e.sub("grillo/__main__.py", "\n\ndef main() -> None:\n",
          "\n\n" + _table("_DESTS", dests, "# The role of the process (as the supervisor names it) -> its argparse dest\n")
          + "\n\ndef main() -> None:\n", why="argparse dests by role name")
    # the LLM suite: the fake apps get their data as dicts of keyword arguments
    bench = "tools/llm_bench/scenarios.py"
    e.sub(bench, '{"claude": {"risposte": CLAUDE}, "codex": {"risposte": CODEX},',
          f'{{"claude": {{"{active["risposte"]}": CLAUDE}}, "codex": {{"{active["risposte"]}": CODEX}},',
          why="keyword arguments of the fake assistants")
    office = active["ufficio"]
    for rel in ("tools/llm_bench/scenarios.py", "tools/llm_bench/decisions.py"):
        text = e._get(rel)
        edits = []
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == office:
                for k in node.keywords:
                    if isinstance(k.value, ast.Dict):
                        for key in k.value.keys:
                            if isinstance(key, ast.Constant) and isinstance(key.value, str) and key.value in active:
                                a, b = _node_span(text, key)
                                edits.append((a, b, json.dumps(active[key.value])))
        for a, b, new in sorted(edits, reverse=True):
            text = text[:a] + new + text[b:]
        e.texts[rel] = text
        e.done.append(f"{rel}: {len(edits)} keys of {office}(app={{...}}) follow the app parameters")
    fields = ("rid", "nome", "tipo", "livello", "rif", "aria", "tab")
    e.sub("tools/measure_page.py", "= " + repr(fields).replace("'", '"'),
          "= (" + ", ".join(json.dumps(active.get(f, f)) for f in fields) + ")",
          why="getattr on the slots of web.Entry")
    # tools/check_settings.py: the «pacchetto» there is the install package, not a braille packet
    e.rename_in("tools/check_settings.py", "", {"packet": "package"}, kwargs=True,
                why="pacchetto is packet in braille, package here")
    keys = {"pacchetto": "package", "macchina": active["macchina"], "utente": active["utente"],
            "ambiente": active["ambiente"]}
    e.sub_in("tools/check_settings.py", "precedence", r'"(pacchetto|macchina|utente|ambiente)": \{',
             lambda m: f'"{keys[m.group(1)]}": {{', why="the cases are keyword arguments of new(**kw)")
    e.sub("tests/test_voices.py", '"piper_del_pacchetto(" in code', '"package_piper(" in code',
          why="the test reads the source of tools/create_package.py")
    e.sub("grillo/voices.py", 'if name == "PREDEFINITA":', 'if name == "DEFAULT":',
          why="module __getattr__: voci.PREDEFINITA is voices.DEFAULT now")
    e.sub("tests/test_i18n.py", 'if name == "IMPOSTAZIONI":', 'if name == "SETTINGS":',
          why="a fake module __getattr__: settings.SETTINGS")
    e.sub("tests/test_receivers.py", "righe = {righe!r}", "righe = {lines!r}", why="template filled by .format(lines=)")
    e.sub("tests/test_receivers.py", "if {resta!r}:", "if {stays!r}:", why="template filled by .format(stays=)")


def post(e):
    ri, rmap = _load_map(e.root)
    active = rmap.active()
    automatic(e, ri, rmap)
    allowlists(e, rmap)
    commands(e, active)
    reader_jobs(e, active)
    check_tables(e, active)
    llm(e, active)
    prose(e)
    catalogs(e, ri, rmap)
    by_hand(e, active)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("stage", choices=("pre", "post"))
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--dry-run", action="store_true", help="check every edit, write nothing")
    args = ap.parse_args(argv)
    e = Edits(args.root)
    (pre if args.stage == "pre" else post)(e)
    try:
        if not args.dry_run:
            e.write()
            if args.stage == "post":  # the .po files changed: the .mo files follow
                import subprocess
                subprocess.run([sys.executable, str(Path(args.root) / "tools" / "i18n.py"), "compile"], check=True,
                               cwd=args.root)
        elif e.errors:
            raise FollowupError("\n".join(e.errors))
    except FollowupError as err:
        print(err, file=sys.stderr)
        return 1
    for line in e.done:
        print(line)
    print(f"{len(e.done)} edits in {len(e.texts)} files" + (" (dry run)" if args.dry_run else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
