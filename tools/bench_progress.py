# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Live test of long waits: what the reader says of a progress bar, of its end and of the focus after it.

    .venv\Scripts\python tools\bench_progress.py --report FILE              every scenario, mute
    .venv\Scripts\python tools\bench_progress.py --report FILE percent focus-renamed
    .venv\Scripts\python tools\bench_progress.py --report FILE --listen 60  no window of its own: what the reader
                                                        says of the programs in front, and which bars they show
    ... --play                                          with the real voice

Each scenario opens a window with a real Windows progress bar in another process, moves it for twelve seconds and
presses nothing. The window holds the foreground: touch nothing until it closes.
"""

import argparse
import collections
import ctypes
import faulthandler
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import outcome  # noqa: E402

TITLE = "Prova avanzamento"
SCENARIOS = ("percent", "marquee", "vanish", "phases", "closed", "focus-disabled", "focus-renamed", "background",
             "minimised", "blocked", "two-bars", "error")
OPERATION = 12.0      # seconds of each operation
AFTER = 6.0           # seconds listened to after the end
RANGE = {"value": 30047, "minimum": 30049, "maximum": 30050}


# --- the window (child process) --------------------------------------------------------------------------------

def child(scenario: str) -> None:
    import win32con
    import win32gui

    PBM_SETPOS, PBM_SETMARQUEE, PBS_MARQUEE = 0x402, 0x40A, 0x08
    ctypes.windll.comctl32.InitCommonControls()
    state = {"start": None, "done": False, "step": -1}

    def message(hwnd, msg, wparam, lparam):
        if msg == win32con.WM_DESTROY:
            win32gui.PostQuitMessage(0)
            return 0
        return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

    c = win32gui.WNDCLASS()
    c.lpszClassName, c.lpfnWndProc, c.hbrBackground = "GrilloBenchProgress", message, win32con.COLOR_WINDOW
    win32gui.RegisterClass(c)
    visible = win32con.WS_CHILD | win32con.WS_VISIBLE
    w = win32gui.CreateWindow(c.lpszClassName, TITLE, win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
                              200, 200, 460, 220, 0, 0, 0, None)
    win32gui.CreateWindow("Static", "Copia dei documenti", visible, 20, 15, 400, 20, w, 0, 0, None)
    bar = win32gui.CreateWindow("msctls_progress32", "", visible | (PBS_MARQUEE if scenario == "marquee" else 0),
                                20, 50, 400, 24, w, 0, 0, None)
    button = win32gui.CreateWindow("Button", "Avanti", visible | win32con.WS_TABSTOP, 20, 110, 120, 30, w, 0, 0, None)
    win32gui.CreateWindow("Button", "Annulla", visible | win32con.WS_TABSTOP, 160, 110, 120, 30, w, 0, 0, None)
    if scenario == "marquee":
        win32gui.SendMessage(bar, PBM_SETMARQUEE, 1, 30)
    one_file = win32gui.CreateWindow("msctls_progress32", "", visible, 20, 80, 400, 24, w, 0, 0,
                                     None) if scenario == "two-bars" else 0
    end = 70 if scenario in ("vanish", "closed") else 100

    def tick() -> None:
        now = time.monotonic()
        if state["start"] is None:
            if win32gui.GetForegroundWindow() == w:
                win32gui.SetFocus(button)
                state["start"] = now + 1.5    # the window and its focus are said first
            return
        part = (now - state["start"]) / OPERATION
        if part < 0 or state["done"]:
            return
        if part < 1:
            step = int(part * end)
            if scenario == "phases":
                step = int(part * 200) % 100 if part < 0.5 else int((part - 0.5) * 200)
            if scenario != "marquee" and step != state["step"]:
                state["step"] = step
                win32gui.SendMessage(bar, PBM_SETPOS, step, 0)
            if one_file:   # four files: each one stays at the maximum for a second and a half
                win32gui.SendMessage(one_file, PBM_SETPOS, min(100, int(part * 4 % 1 * 200)), 0)
            if scenario == "blocked" and part > 0.4 and "slept" not in state:
                state["slept"] = time.sleep(7)
            if scenario == "error" and part > 0.8 and "error" not in state:
                state["error"] = win32gui.CreateWindow("Static", "Errore: 3 file non copiati", visible, 20, 150, 400,
                                                       20, w, 0, 0, None)
            if scenario in ("background", "minimised") and part > 0.3 and "other" not in state:
                state["other"] = win32gui.CreateWindow(
                    c.lpszClassName, "Altra finestra", win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE,
                    700, 200, 300, 150, 0, 0, 0, None)
                win32gui.SetForegroundWindow(state["other"])
                if scenario == "minimised":
                    win32gui.ShowWindow(w, win32con.SW_SHOWMINNOACTIVE)
            return
        state["done"] = True
        if scenario == "closed":
            win32gui.DestroyWindow(w)
        elif scenario in ("vanish", "marquee"):
            win32gui.DestroyWindow(bar)
        else:
            win32gui.SendMessage(bar, PBM_SETPOS, 100, 0)
            if one_file:
                win32gui.SendMessage(one_file, PBM_SETPOS, 100, 0)
            if scenario == "focus-disabled":
                win32gui.EnableWindow(button, False)
            elif scenario == "focus-renamed":
                win32gui.SetWindowText(button, "Fine")

    while True:
        code, msg = win32gui.PeekMessage(0, 0, 0, win32con.PM_REMOVE)
        if code:
            if msg[1] == win32con.WM_QUIT:
                return
            win32gui.TranslateMessage(msg)
            win32gui.DispatchMessage(msg)
            continue
        tick()
        # Not a sleep: the questions of UI Automation arrive as messages, and each one would wait for its end.
        ctypes.windll.user32.MsgWaitForMultipleObjects(0, None, False, 20, 0x4FF)  # QS_ALLINPUT


# --- the listening (parent process) ----------------------------------------------------------------------------

def bars(hwnd: int) -> tuple[list[dict], float]:
    """The progress bars UI Automation sees in a window, and the milliseconds the search took."""
    from grillo import events

    began, u = time.perf_counter(), events.uia()
    found = u.ElementFromHandle(hwnd).FindAll(4, u.CreatePropertyCondition(30003, 50012))
    out = []
    for i in range(found.Length):
        el = found.GetElement(i)
        one = {"name": el.CurrentName, "class": el.CurrentClassName, "range": bool(el.GetCurrentPropertyValue(30033)),
               "offscreen": bool(el.CurrentIsOffscreen), "text": str(el.GetCurrentPropertyValue(30045) or "")}
        one.update({k: el.GetCurrentPropertyValue(p) for k, p in RANGE.items()})
        out.append(one)
    return out, (time.perf_counter() - began) * 1000


class Ear:
    """What the reader says and what Windows signals, with the seconds from the start of the scenario."""

    def __init__(self, play: bool):
        from grillo import events
        from grillo.reader import Reader
        from grillo.speech import Speaker

        self.began, self.said, self.kinds = time.monotonic(), [], collections.Counter()
        voice, real, real_event = Speaker(mute=not play), None, events.Signals.event
        real = voice.say

        def say(text, *a, **k):
            if text:
                self.said.append([round(time.monotonic() - self.began, 1), str(text)])
            real(text, *a, **k)

        def event(signals, kind, hwnd, object, child_id):
            if kind != 0x800B:
                name = ctypes.create_unicode_buffer(64)
                ctypes.windll.user32.GetClassNameW(wintypes.HWND(hwnd), name, 64)
                self.kinds[f"{kind:#06x} {name.value}"] += 1
            real_event(signals, kind, hwnd, object, child_id)

        voice.say = say
        events.Signals.event = event
        self.reader = Reader(voice=voice, also_injected=True, with_receivers=False)
        if not self.reader.ready_flag():
            sys.exit("The reader did not start")

    def start(self) -> None:
        self.began, self.said = time.monotonic(), []
        self.kinds.clear()


def look(seen: list, hwnd: int, ear: Ear) -> None:
    try:
        found, ms = bars(hwnd)
    except Exception as e:  # the window closed meanwhile
        found, ms = [{"error": repr(e)}], 0.0
    name = ctypes.create_unicode_buffer(128)
    ctypes.windll.user32.GetClassNameW(wintypes.HWND(hwnd), name, 128)
    seen.append({"at": round(time.monotonic() - ear.began, 1), "window": name.value, "ms": round(ms, 1), "bars": found})


def scenario(name: str, ear: Ear) -> dict:
    from bench_reader import in_foreground

    user32, seen = ctypes.windll.user32, []
    process = subprocess.Popen([sys.executable, __file__, "--child", name])
    try:
        hwnd, end = 0, time.monotonic() + 15
        while not hwnd and time.monotonic() < end:
            hwnd = user32.FindWindowW(None, TITLE)
            time.sleep(0.05)
        ear.start()
        if not hwnd or not in_foreground(hwnd):
            return {"name": name, "error": "the test window did not come to the foreground"}
        end = time.monotonic() + 1.5 + OPERATION + AFTER
        while time.monotonic() < end:
            if user32.IsWindow(hwnd):
                look(seen, hwnd, ear)
            time.sleep(3)
        return {"name": name, "said": list(ear.said), "winevents": dict(ear.kinds), "uia": seen}
    finally:
        process.kill()
        time.sleep(1)


def listen(seconds: float, ear: Ear) -> dict:
    seen: list = []
    ear.start()
    while time.monotonic() - ear.began < seconds:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if hwnd:
            look(seen, hwnd, ear)
        time.sleep(1)
    return {"name": "listen", "said": list(ear.said), "winevents": dict(ear.kinds), "uia": seen}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split(chr(10))[0])
    parser.add_argument("scenarios", nargs="*", help=f"which ones (default: all): {', '.join(SCENARIOS)}")
    parser.add_argument("--report", metavar="FILE", help="write what was heard to FILE (JSON)")
    parser.add_argument("--listen", type=float, metavar="SECONDS", help="only listen to the programs in front")
    parser.add_argument("--play", action="store_true", help="with the real voice instead of muted")
    parser.add_argument("--child", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        child(args.child)
        return
    wrong = [s for s in args.scenarios if s not in SCENARIOS]
    if wrong:
        parser.error(f"unknown scenario: {', '.join(wrong)}")
    if args.report:
        Path(args.report).unlink(missing_ok=True)
    names = args.scenarios or SCENARIOS
    faulthandler.dump_traceback_later((args.listen or len(names) * 45) + 60, exit=True,
                                      file=sys.stderr or open(os.devnull, "w"))
    report: dict = {"scenarios": []}
    try:
        ear = Ear(args.play)
        done = [lambda: listen(args.listen, ear)] if args.listen else [lambda n=n: scenario(n, ear) for n in names]
        for one in done:
            report["scenarios"].append(one())
        ear.reader.keys.close()
    except BaseException as e:
        report["error"] = outcome.reason(e)
        raise
    finally:
        text = json.dumps(report, ensure_ascii=False, indent=1, default=str)
        if args.report:
            Path(args.report).write_text(text, encoding="utf-8")
        elif sys.stdout:
            print(text)
    for t in threading.enumerate():
        if t is not threading.main_thread() and not t.daemon:
            os._exit(0)


if __name__ == "__main__":
    main()
