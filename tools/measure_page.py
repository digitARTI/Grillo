# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How long the reader takes to read a large page, without keys: the one-step reading
(web.build, as it was) against the two-step one of web.Page, in Edge and in Chrome.

    .venv\\Scripts\\python tools\\measure_page.py                both browsers, 5 rounds
    .venv\\Scripts\\python tools\\measure_page.py chrome -n 8    just one, 8 rounds

Opens bench_reader_app's large page (about 2000 elements) each time in a new window
with a temporary profile, like the bench: the first reading of a page is the costliest. It alternates the
old/new rounds because the PC may have other things to do meanwhile (other tests, other agents). It does not
send keys; the browser window comes to the foreground for a moment when it opens.

It also checks, without keys, that:
- the final index of the two steps is equal (same entries, in the same order) to a single reading
  of the same page, and that the index of the first step is its beginning;
- on a short page the first step reads everything and is enough (same index as the single reading);
- with the partial index the keys respond, and a key that reaches the end waits for the rest and then
  goes to the right place, with the cursor staying on the same element when the whole page arrives.

The number the bench compares with a second is index.ms: with two steps it is the first (when the
keys work); index.ms_total is the whole page.
"""

import argparse
import ctypes
import os
import queue
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from grillo import events  # noqa: E402  (first of all: sets multithreaded COM)
from grillo import web  # noqa: E402
from grillo.keys import VK  # noqa: E402

from bench_reader_app import BROWSER, WEB_PAGE, big_page, locate  # noqa: E402

ROLES = {50005: "collegamento", 50000: "pulsante", 50004: "campo di testo", 50002: "casella di controllo",
         50003: "casella combinata", 50006: "immagine", 50036: "tabella"}
FIELDS = ("rid", "name", "kind", "level", "ref", "aria", "tab")


class FakeVoice:
    def __init__(self):
        self.spoken: list[str] = []

    def say(self, text: str, interrupt: bool = True, since: float | None = None, written: bool = False) -> None:
        self.spoken.append(text)

    def speak(self) -> bool:
        return False


class FakeKeys:
    quick_ones = None


class Foreground:
    """In place of web.user32: the test window is «in the foreground» even if Windows did not give it
    that (bringing it there would take a fake key). The rest goes to the real user32."""

    def __init__(self, real_one):
        self.real_one, self.hwnd = real_one, 0

    def GetForegroundWindow(self):
        return self.hwnd

    def __getattr__(self, name):
        return getattr(self.real_one, name)


def open_(exe: str, folder: str, k: int, html: str, title: str):
    """A new window with a new profile (the same profile would hand the page to the earlier process,
    perhaps still closing). The title changes at every round so as not to find the old one."""
    title_k = f"{title} {k}"
    file = os.path.join(folder, f"pagina{k}.html")
    with open(file, "w", encoding="utf-8") as f:
        f.write(html.replace(f"<title>{title}</title>", f"<title>{title_k}</title>"))
    child = subprocess.Popen([exe, "--app=file:///" + file.replace(os.sep, "/"),
                               "--user-data-dir=" + os.path.join(folder, f"profilo{k}"), "--no-first-run",
                               "--no-default-browser-check"])
    return child, locate(title_k)


def close(child) -> None:
    # The browser launches other processes: taskkill /T closes them all (kill() only the first).
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)


def keys(index: web.Index) -> list[tuple]:
    return [tuple(getattr(v, c) for c in FIELDS) for v in index.voices]


def differences(a: list[tuple], b: list[tuple]) -> str:
    if a == b:
        return ""
    if len(a) != len(b):
        return f"{len(a)} items versus {len(b)}"
    i = next(i for i in range(len(a)) if a[i] != b[i])
    return f"first difference at item {i}: {a[i]} versus {b[i]}"


def old_value(hwnd: int) -> dict:
    """The reading as it was: build, retrying while the page is there (as Page._reads did)."""
    t0 = time.perf_counter()
    index = web._with_patience(lambda: web.build(hwnd))
    turn = (time.perf_counter() - t0) * 1000
    if index is None or not index.voices:
        return {"errore": "page not read"}
    return {"voci": len(index.voices), "ms": index.ms, "attesa": turn}


def continuous_reading(hwnd: int, first: web.Index, everything: web.Index, focus: dict) -> list[str]:
    """Grillo+A with only the beginning of the page: says what is there and, if nobody interrupted it,
    continues when the rest arrives. And the page text (for the model) is never half."""
    problems = []
    voice = FakeVoice()
    voice.speak = lambda: True  # the reading is still going when the whole page arrives
    p = web.Page(voice, FakeKeys(), lambda d: d.get("nome", ""), ROLES, lambda ev: None)
    p.ready_flag(hwnd, first, focus)
    if p.text(hwnd):
        problems.append("page text given with the partial index")
    p.cursor = len(first.voices) - 3
    p.read_from_here()
    before = len(voice.spoken)
    p.ready_flag(hwnd, everything, focus)
    expected = [p._spoken(everything.voices[i]) for i in range(len(first.voices) - 3, len(everything.voices))
              if web._readable(everything.voices, i)][:500]
    if voice.spoken != expected:
        problems.append(f"Grillo+A con l'indice parziale: {before} + {len(voice.spoken) - before} frasi, "
                        f"attese {len(expected)}; prima diversa: "
                        f"{next(((a, b) for a, b in zip(voice.spoken, expected) if a != b), None)}")
    if not p.text(hwnd):
        problems.append("no page text with the full index")
    return problems


def new(hwnd: int, in_front: Foreground, check: bool) -> dict:
    """The two steps, with web.Page's real thread; with controlla, also the tests without keys."""
    q: queue.Queue = queue.Queue()
    voice = FakeVoice()
    p = web.Page(voice, FakeKeys(), lambda d: d.get("nome", ""), ROLES, lambda ev: q.put((time.perf_counter(), ev)))
    in_front.hwnd = hwnd
    t0 = time.perf_counter()
    p._request(hwnd)
    when, (_, _, first) = q.get(timeout=30)
    outcome = {"attesa_tasti": (when - t0) * 1000}
    if first is None or not first.voices:
        return {"errore": "page not read"}
    outcome.update(primo_voci=len(first.voices), primo_ms=first.ms)
    if first.complete:
        outcome.update(voices=len(first.voices), ms_total=first.ms_total, attesa_tutto=outcome["attesa_tasti"], steps=1)
        everything = first
    else:
        problems: list[str] = []
        focus = {"rid": first.doc_rid, "tipo": web._DOCUMENT, "nome": ""}  # a page just opened
        if check:
            p.ready_flag(hwnd, first, focus)
            if p.index is not first or not p.inside or p.keys.quick_ones is None:
                problems.append("partial index not used")
            p.quick(False, False, VK["h"], time.perf_counter())
            p.quick(False, False, VK["2"], time.perf_counter())
            expected = ["Pagina grande, titolo di livello 1", "Sezione 0, titolo di livello 2"]
            if voice.spoken[-2:] != expected:
                problems.append(f"keys on the partial index: {voice.spoken[-2:]} instead of {expected}")
            # At the end of the partial index H must wait for the rest, not say «non ci sono altri titoli» ("there are no more headings").
            p.cursor = len(first.voices) - 1
            last_rid = first.voices[p.cursor].rid
            p.quick(False, False, VK["h"], time.perf_counter())
            if voice.spoken[-1:] != ["Leggo il resto della pagina"] or p._suspended is None:
                problems.append(f"at the end of the partial index: {voice.spoken[-1:]}")
        when, (_, _, everything) = q.get(timeout=60)
        if everything is None:
            return {"errore": "second step failed"}
        outcome.update(voices=len(everything.voices), ms_total=everything.ms_total, attesa_tutto=(when - t0) * 1000, steps=2,
                     ms_finale=everything.ms)
        if everything.ms != first.ms or not everything.complete:
            problems.append(f"final index: ms {everything.ms:.0f} (first {first.ms:.0f}), complete {everything.complete}")
        d = differences(keys(first), keys(everything)[:len(first.voices)])
        if d:
            problems.append(f"the beginning is not the beginning of the whole page: {d}")
        if check:
            p.ready_flag(hwnd, everything, focus)
            pos = everything.by_rid.get(last_rid)
            after = next((i for i in range(pos + 1, len(everything.voices)) if everything.voices[i].level), None)
            want = f"{everything.voices[after].name}, titolo di livello {everything.voices[after].level}" if after else "?"
            if p.index is not everything:
                problems.append("full index not used")
            elif p.cursor != after or voice.spoken[-1] != want:
                problems.append(f"waiting key: said {voice.spoken[-1]!r}, cursor {p.cursor}; expected {want!r} "
                                f"at item {after}")
            # The cursor stays on the same element when the index is re-read (same page).
            rid = everything.voices[p.cursor].rid
            again = web.build(hwnd)
            p.ready_flag(hwnd, again, focus)
            if p.index.voices[p.cursor].rid != rid:
                problems.append("cursor lost rereading the page")
            problems += continuous_reading(hwnd, first, everything, focus)
        outcome["problemi"] = problems
    # Equality with a single reading of the same page, made now.
    single = web.build(hwnd)
    outcome["uguale"] = differences(keys(everything), keys(single)) if single else "single reading failed"
    return outcome


def median(lines: list[dict], key: str) -> str:
    values = [r[key] for r in lines if key in r]
    if not values:
        return "-"
    return f"{statistics.median(values):5.0f} ms (min {min(values):.0f}, max {max(values):.0f}, n {len(values)})"


def browser(which_one: str, rounds: int, folder: str, in_front: Foreground) -> bool:
    exe = next((e for e in BROWSER[which_one] if os.path.exists(e)), "")
    print(f"\n===== {which_one}: {exe or 'not found'}", flush=True)
    if not exe:
        return True
    folder = os.path.join(folder, which_one)
    os.mkdir(folder)
    k, all_ok = 0, True
    lines_v, lines_n = [], []

    def turn(mode: str, html: str, title: str, check: bool = False) -> dict:
        nonlocal k
        k += 1
        child, hwnd = open_(exe, folder, k, html, title)
        try:
            if not hwnd:
                return {"errore": "window not found"}
            time.sleep(0.3)
            events.focus_now()  # like the reader when focus reaches the window: the browser wakes up
            return old_value(hwnd) if mode == "vecchio" else new(hwnd, in_front, check)
        finally:
            close(child)
            time.sleep(0.5)

    big = big_page()
    for g in range(rounds):
        for mode in (("vecchio", "nuovo") if g % 2 == 0 else ("nuovo", "vecchio")):
            r = turn(mode, big, "Grillo pagina grande", check=mode == "nuovo")
            if mode == "vecchio":
                lines_v.append(r)
                print(f"  round {g} old: {r}", flush=True)
            else:
                lines_n.append(r)
                print(f"  round {g} new:   " + ", ".join(
                    f"{c} {r[c]:.0f}" if isinstance(r.get(c), float) else f"{c} {r.get(c)!r}" for c in r), flush=True)
            if "errore" in r or r.get("problemi") or r.get("uguale"):
                all_ok = False
    r = turn("nuovo", WEB_PAGE, "Grillo pagina di prova")
    print(f"  short page: {r}", flush=True)
    if "errore" in r or r.get("passi") != 1 or r.get("uguale"):
        all_ok = False
    print(f"  --- {which_one}, big page, {rounds} cold rounds, alternating")
    print(f"  old (one step), index.ms:              {median(lines_v, 'ms')}")
    print(f"  new, first step (keys work):           {median(lines_n, 'primo_ms')}")
    print(f"  items read by the first step:          {median(lines_n, 'primo_voci').replace(' ms', '')}")
    print(f"  new, whole page (sum of steps):        {median(lines_n, 'ms_tutto')}")
    print(f"  from the request, with the waits: old {median(lines_v, 'attesa')}")
    print(f"                                  new to the keys {median(lines_n, 'attesa_tasti')}")
    print(f"                                  new to everything {median(lines_n, 'attesa_tutto')}")
    print(f"  equality and tests without keys: {'all fine' if all_ok else 'PROBLEMS (see above)'}", flush=True)
    return all_ok


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("which", nargs="*", help="edge, chrome (none: both)")
    ap.add_argument("-n", "--rounds", type=int, default=5, dest="rounds")
    ap.add_argument("--giri", type=int, dest="rounds", help=argparse.SUPPRESS, default=argparse.SUPPRESS)
    a = ap.parse_args()
    which = [q for q in a.which if q in BROWSER] or list(BROWSER)
    on = ctypes.c_int()
    ctypes.windll.user32.SystemParametersInfoW(0x0046, 0, ctypes.byref(on), 0)
    if not on.value:
        print("Warning: Windows does not know a screen reader is on (Grillo turns it on): the browsers "
              "may expose less and the measures may not hold for the bench.")
    in_front = Foreground(web.user32)
    web.user32 = in_front
    folder = tempfile.mkdtemp(prefix="grillo_misura_")
    ok = True
    try:
        for q in which:
            ok = browser(q, a.rounds, folder, in_front) and ok
    finally:
        time.sleep(1)
        shutil.rmtree(folder, ignore_errors=True)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
