# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Every job put on the screen reader's queue reaches a method of the reader.

The reader's loop takes (name, *args) from its queue and calls the method for that name. The names are
written in many modules (the braille thread, the web index, the app receivers, the channel), so a job whose
name has no method is only logged as an error and the feature goes silent. This reads the code with `ast`
(no Windows needed) and checks every job name it can see.

How a name reaches its method: with the table _JOBS of the reader module when it has one (name -> method),
otherwise the method "_" + name.
"""

import ast
from pathlib import Path

GRILLO = Path(__file__).resolve().parent.parent / "grillo"
# The calls that put a job on the reader's queue: the queue itself and the callbacks the reader hands out.
ENQUEUERS = {"put", "_send", "queue_up", "_deliver"}
# The reader runs these in a thread and puts the result back under this keyword's name.
JOB_KEYWORD = "event"
# Other queues, not the reader's: what is put there is not a job of the reader (the console thread's requests).
OTHER_QUEUES = {"_requests"}


def _reader():
    for name in ("reader.py", "reader.py"):
        f = GRILLO / name
        if f.exists():
            return ast.parse(f.read_text(encoding="utf-8"))
    raise AssertionError("no reader module in grillo/")


def _methods_and_table():
    tree = _reader()
    methods, table = set(), None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Reader":
            parts = {b.id for b in node.bases}  # the parts in files of their own (reader_braille.py...)
            others = [n for f in GRILLO.glob("reader_*.py") for n in ast.parse(f.read_text(encoding="utf-8")).body
                      if isinstance(n, ast.ClassDef) and n.name in parts]
            methods |= {n.name for c in [node, *others] for n in c.body if isinstance(n, ast.FunctionDef)}
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "_JOBS"):
            table = ast.literal_eval(node.value)
    return tree, methods, table


def _str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def job_names():
    """{job name: [where]} for every job the code puts on the queue with a literal name."""
    out = {}
    reader_tree = _reader()
    for f in sorted(GRILLO.rglob("*.py")):
        tree = reader_tree if f.name in ("reader.py", "reader.py") and f.parent == GRILLO else \
            ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            callee = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
            owner = fn.value if isinstance(fn, ast.Attribute) else None
            if (owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", None)) in OTHER_QUEUES:
                continue
            names = []
            if callee in ENQUEUERS:
                if len(node.args) == 1 and isinstance(node.args[0], ast.Tuple) and node.args[0].elts:
                    names.append(_str(node.args[0].elts[0]))
                elif callee != "put":
                    names += [_str(a) for a in node.args]
            names += [_str(k.value) for k in node.keywords if k.arg == JOB_KEYWORD]
            for n in names:
                if n:
                    out.setdefault(n, []).append(f"{f.relative_to(GRILLO.parent).as_posix()}:{node.lineno}")
        for node in ast.walk(tree):  # the default of the keyword: def f(..., evento: str = "risposta")
            if isinstance(node, ast.FunctionDef):
                args = node.args.args[len(node.args.args) - len(node.args.defaults):]
                for a, d in zip(args, node.args.defaults):
                    if a.arg == JOB_KEYWORD and _str(d):
                        out.setdefault(_str(d), []).append(f"{f.relative_to(GRILLO.parent).as_posix()}:{node.lineno}")
    return out


def test_every_job_reaches_a_method_of_the_reader():
    _, methods, table = _methods_and_table()
    assert methods, "the reader class was not found"
    jobs = job_names()
    # the producers known today, so that a change in how they are written does not silently empty the check
    for known in ("barra", "barra_avviso", "barra_tasti", "indice", "detto_da_app", "braille_da_app",
                  "tasto", "comando", "finestra_letta", "risposta"):
        assert known in jobs, known
    missing = {}
    for name, where in sorted(jobs.items()):
        method = table.get(name) if table is not None else "_" + name
        if method not in methods:
            missing[name] = where
    assert not missing, missing


def test_the_table_points_only_to_methods():
    _, methods, table = _methods_and_table()
    if table is None:
        return  # before the rename the names are the methods themselves
    assert {m for m in table.values() if m not in methods} == set()
