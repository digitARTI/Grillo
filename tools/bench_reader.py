# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live test of the screen reader: what it says and how long after the key.

    .venv\\Scripts\\python tools\\bench_reader.py            mute: measures up to the delivery of the audio
    .venv\\Scripts\\python tools\\bench_reader.py --play    with the real voice (adds the speakers' latency)
    ... --outcome FILE                                        also writes the outcome per step to FILE (JSON)

Opens a test window, brings it to the foreground and sends it real keys (Tab, space, letters,
commands with the Grillo key). For about ten seconds keyboard and foreground are busy:
touch nothing until it closes. It does not work with the PC locked.
"""

import argparse

from cliflags import add_flag
import ctypes
import faulthandler
import logging
import os
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import outcome  # noqa: E402

if __name__ == "__main__":
    outcome.remove_old(sys.argv[1:])  # before anything that can break: an old outcome must not stay

from grillo.reader import Reader  # noqa: E402
from grillo.speech import STAGES, Speaker  # noqa: E402

user32 = ctypes.windll.user32
TAB, SPACE, INS, CTRL, DOWN, RIGHT, SHIFT, ENTER = 0x09, 0x20, 0x2D, 0x11, 0x28, 0x27, 0x10, 0x0D
TITLE = "Prova del lettore"
PAUSE = 0.6  # between one key and the next: enough for the sentence to start


def percentile(values: list[float], p: float) -> float:
    """The value below which p percent of the cases lie (the nearest one, without interpolating)."""
    ordered = sorted(values)
    return ordered[max(0, round(len(ordered) * p / 100) - 1)]


def print_phases(by_phase: dict[str, list[float]]) -> None:
    """Where the time goes, stage by stage (see grillo.speech.STAGES). A stage that is missing in a step
    (a key's echo does not wait for Windows events) does not count in that row."""
    print(f"\n  {'phase':12s} {'steps':>5s} {'p50':>6s} {'p95':>6s} {'p99':>6s} {'max':>6s}   (ms)")
    for f, v in by_phase.items():
        if v:
            print(f"  {f:12s} {len(v):5d} {percentile(v, 50):6.1f} {percentile(v, 95):6.1f} "
                  f"{percentile(v, 99):6.1f} {max(v):6.1f}")


# Keys that exist twice on the keyboard: without the "extended" flag Windows takes them for the numeric keypad, and
# with Num Lock on it lifts Shift for them, so Shift + arrow moves the cursor without selecting (see bench_system_apps).
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B}


def key(vk: int, down: bool = True, up: bool = True) -> None:
    flag = 1 if vk in EXTENDED else 0  # KEYEVENTF_EXTENDEDKEY, as a real keyboard sends them
    if down:
        user32.keybd_event(vk, 0, flag, 0)
    if up:
        user32.keybd_event(vk, 0, flag | 2, 0)


def window():
    # Qt only in the window's process: loading it in the reader's one initializes COM on the main
    # thread in a way that blocks the UI Automation event subscriptions.
    from PySide6 import QtWidgets

    w = QtWidgets.QWidget()
    w.setWindowTitle(TITLE)
    lay = QtWidgets.QVBoxLayout(w)
    name = QtWidgets.QLineEdit()
    name.setAccessibleName("Nome")
    remember = QtWidgets.QCheckBox("Ricordami")
    choice = QtWidgets.QComboBox()
    choice.setAccessibleName("Reparto")
    choice.addItems(["Vendite", "Acquisti", "Magazzino"])
    listing = QtWidgets.QListWidget()
    listing.setAccessibleName("Documenti")
    listing.addItems(["Preventivo", "Ordine", "Fattura"])
    send = QtWidgets.QPushButton("Invia")
    off = QtWidgets.QPushButton("Elimina")
    off.setEnabled(False)  # Tab skips it: from the Send button you go back to the field
    note = QtWidgets.QPlainTextEdit(chr(10).join(("Prima riga", "Seconda riga qui", "Terza")))
    note.setAccessibleName("Note")
    note.setTabChangesFocus(True)
    for x in (name, remember, choice, listing, send, off, note):
        lay.addWidget(x)
    w.resize(360, 460)
    return w


def in_foreground(hwnd: int) -> bool:
    if user32.GetForegroundWindow() == hwnd:
        return True
    # Windows grants the foreground to whoever has just sent a key. First a key that does
    # nothing; Alt only if that is not enough, because it lights up the menu bar of the window that receives it.
    for vk in (0xE8, 0x12):
        key(vk)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def script(reader: Reader, hwnd: int, outcome: dict) -> None:
    try:
        if not in_foreground(hwnd):
            outcome["errore"] = "the test window did not come to the foreground (PC locked?)"
            return
        voice, steps = reader.voice, []
        outcome["passi"] = steps  # even if the test is interrupted, the steps done stay

        def step(name: str, action, expected: str) -> None:
            voice.wait_for(4)
            if user32.GetForegroundWindow() != hwnd:
                # Someone is using the PC: the keys would end up in their window.
                raise RuntimeError("the test window lost the foreground: test interrupted")
            n_spoken, n_measures, n_phases = len(voice.spoken), len(voice.measures), len(voice.phases)
            action()
            time.sleep(PAUSE)
            spoken = list(voice.spoken)[n_spoken:]
            ms = [m for _, m in list(voice.measures)[n_measures:]]
            phases = [f for _, f in list(voice.phases)[n_phases:]]
            steps.append({"passo": name, "atteso": expected, "detto": spoken, "ms": ms[0] if ms else None,
                          "fasi": phases[0] if phases else None,
                          "ok": any(expected.lower() in d.lower() for d in spoken)})

        time.sleep(0.5)
        step("Tab: casella", lambda: key(TAB), "Ricordami, casella di controllo, non selezionata")
        step("Spazio: spunta", lambda: key(SPACE), "selezionata")
        step("Tab: combinata", lambda: key(TAB), "Reparto, casella combinata")
        step("Giù: valore", lambda: key(DOWN), "Acquisti")
        step("Tab: elenco", lambda: key(TAB), "Preventivo")
        step("Giù: voce", lambda: key(DOWN), "Ordine")
        step("Tab: pulsante", lambda: key(TAB), "Invia, pulsante")
        step("Tab: testo", lambda: key(TAB), "Note")
        step("Giù: riga", lambda: key(DOWN), "Seconda riga qui")
        step("Destra: carattere", lambda: key(RIGHT), "e")
        step("Ctrl+Destra: parola", lambda: (key(CTRL, up=False), key(RIGHT), key(CTRL, down=False)), "riga")
        step("Grillo+L: riga", lambda: (key(INS, up=False), key(ord("L")), key(INS, down=False)), "Seconda riga qui")
        step("Grillo+A: da qui", lambda: (key(INS, up=False), key(ord("A")), key(INS, down=False)), "Terza")
        # The cursor is before «riga»: Backspace removes the space, which was not just typed.
        step("Backspace: carattere tolto", lambda: key(0x08), "spazio")
        step("Tab: torna al campo", lambda: (key(TAB), time.sleep(0.05)), "campo di testo")
        step("Lettera", lambda: key(ord("C")), "c")
        for c in "IAO":
            key(ord(c))
            time.sleep(0.12)
        step("Parola", lambda: key(SPACE), "ciao")
        step("Grillo+T: titolo", lambda: (key(INS, up=False), key(ord("T")), key(INS, down=False)),
              "Prova del lettore")
        step("Grillo+Tab: focus", lambda: (key(INS, up=False), key(TAB), key(INS, down=False)),
              "Nome, campo di testo, ciao")
        if user32.GetForegroundWindow() != hwnd:
            raise RuntimeError("the test window lost the foreground: test interrupted")
        step("Grillo+F12: ora", lambda: (key(INS, up=False), key(0x7B), key(INS, down=False)), "Sono le")
        step("Oggetto successivo", lambda: (key(INS, up=False), key(SHIFT, up=False), key(RIGHT), key(SHIFT, down=False),
                                            key(INS, down=False)), "Ricordami, casella di controllo")
        step("Grillo+Invio: attiva", lambda: (key(INS, up=False), key(ENTER), key(INS, down=False)), "non selezionata")

        def find():
            key(INS, up=False), key(CTRL, up=False), key(ord("F")), key(CTRL, down=False), key(INS, down=False)
            time.sleep(0.3)
            for c in "INV":
                key(ord(c))
                time.sleep(0.1)
            key(ENTER)

        step("Cerca «inv»", find, "Invia, pulsante, 1 di 1")
        # Silence: a long sentence, then Ctrl
        key(INS, up=False), key(ord("1")), key(INS, down=False)
        time.sleep(0.5)
        was_speaking = voice.speak()
        t0 = time.perf_counter()
        key(CTRL)
        # Silence is when no more audio comes out: a sentence still being synthesized is not heard, and after
        # Ctrl it is thrown away.
        while voice.play() and time.perf_counter() - t0 < 1:
            time.sleep(0.001)
        time.sleep(0.3)
        steps.append({"passo": "Ctrl: silenzio", "atteso": "tace", "detto": [], "ok": was_speaking and not voice.play(),
                      "ms": (time.perf_counter() - t0) * 1000 - 300})
        outcome["passi"] = steps
    except Exception as e:
        outcome["errore"] = repr(e)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    add_flag(parser, "--play", "--suona", action="store_true", help="with the real voice instead of muted", dest='play')
    add_flag(parser, "--window", "--finestra", action="store_true", help=argparse.SUPPRESS, dest='window')
    add_flag(parser, "--outcome", "--esito", metavar="FILE", help="write the outcome per step to FILE", dest='outcome')
    args = parser.parse_args()
    if args.window:  # the child process: only the test window
        from PySide6 import QtWidgets

        app = QtWidgets.QApplication([])
        w = window()
        w.show()
        sys.exit(app.exec())
    result: dict = {}

    def steps() -> list[dict]:
        return [{"nome": p["passo"], "ok": bool(p["ok"]), "detto": " | ".join(map(str, p["detto"]))}
                for p in result.get("passi", [])]

    try:
        trial(args, result)
    except BaseException as e:
        code = outcome.write(args.outcome, "lettore", outcome.unique_names(steps()), outcome.reason(e))
        if isinstance(e, SystemExit) and e.code in (None, 0):  # ended halfway: it did not succeed
            sys.exit(code)
        raise
    sys.exit(outcome.write(args.outcome, "lettore", outcome.unique_names(steps())))


def trial(args: argparse.Namespace, result: dict) -> None:
    logging.basicConfig(level=logging.WARNING)
    # Safety net: this test holds the keyboard. If it hangs, after 60 seconds it writes where it
    # was stuck and closes everything, instead of leaving a hook hanging.
    faulthandler.dump_traceback_later(60, exit=True)
    # The window lives in another process, like real applications: a reader that queries
    # a window of its own process with UI Automation hangs together with it.
    child = subprocess.Popen([sys.executable, __file__, "--window"])
    try:
        reader = Reader(voice=Speaker(mute=not args.play), also_injected=True, with_receivers=False)
        if not reader.ready_flag():
            sys.exit("The reader did not start")
        hwnd, end = 0, time.monotonic() + 15
        while not hwnd and time.monotonic() < end:
            hwnd = user32.FindWindowW(None, TITLE)
            time.sleep(0.05)
        if not hwnd:
            sys.exit("The test window did not open")
        script(reader, hwnd, result)
        reader.keys.close()
    finally:
        child.kill()
    if "errore" in result:
        sys.exit("Test failed: " + result["errore"])
    times, by_phase = [], {f: [] for f in STAGES}
    for p in result["passi"]:
        ms = f"{p['ms']:.0f} ms" if p["ms"] is not None else "  -  "
        print(f"  {'ok ' if p['ok'] else 'NO '} {p['passo']:22s} {ms:>7s}  expected «{p['atteso']}»"
              + ("" if p["ok"] else f"  said {p['detto']}"))
        if p["ms"] is not None and p["passo"] != "Ctrl: silenzio":
            times.append(p["ms"])
        if p.get("fasi"):
            print("        " + "  ".join(f"{f} {v:.0f}" for f, v in p["fasi"].items() if v is not None))
            for f, v in p["fasi"].items():
                if v is not None:
                    by_phase[f].append(v)
    correct_total = sum(p["ok"] for p in result["passi"])
    print(f"\n{correct_total}/{len(result['passi'])} steps right. From key to first sound"
          f"{'' if args.play else ' (muted, without the speakers\' latency)'}: median {statistics.median(times):.0f} ms, "
          f"p95 {percentile(times, 95):.0f} ms, maximum {max(times):.0f} ms")
    print_phases(by_phase)


if __name__ == "__main__":
    main()
