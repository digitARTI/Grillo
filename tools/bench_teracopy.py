# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
r"""Live tour of TeraCopy with the real reader (mute, keys sent as from the keyboard).

    .venv\Scripts\python tools\bench_teracopy.py --report FILE

Works only on its own files in C:\Tests\teracopy (src, dst). It reuses the tour of bench_system_apps.
"""
import argparse, collections, json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
import win32clipboard, win32con, win32gui
import bench_system_apps as b
from bench_system_apps import opened, close, key, combo, grillo, TAB, DOWN, UP, ESC, ENTER, SHIFT, CTRL
from grillo.dictionary import Pronunciation
from grillo.reader import Reader
from grillo.reader_start import reader_present
from grillo.speech import Speaker

TC = r"C:\Program Files\TeraCopy\TeraCopy.exe"
BASE = r"C:\Tests\teracopy"
SRC, DST = os.path.join(BASE, "src"), os.path.join(BASE, "dst")
SPACE, F2 = 0x20, 0x71


def kill_teracopy():
    subprocess.run(["taskkill", "/im", "TeraCopy.exe", "/f"], capture_output=True)
    time.sleep(1)


def listen(t, seconds, name):
    """What the reader says by itself while nobody presses anything."""
    t.step(name, lambda: None, wait=seconds)


def title(t):
    return win32gui.GetWindowText(t.hwnd)


def empty(reader, name):
    t, err, before = opened(reader, name, [TC], "teracopy")
    if not t:
        return err
    try:
        time.sleep(1)
        t.basics()
        for i in range(14):
            t.step(f"Tab {i + 1}", lambda: key(TAB))
        t.step("Maiusc+Tab", lambda: combo(SHIFT, TAB))
        t.read_window()
        t.assistant(click=False)
        # The menu button: Tab until it has the focus, then Space opens the menu.
        for i in range(20):
            if "≡" in (t.steps[-1].get("focus_nome") or "") or (b.events.focus_now() or {}).get("nome") == "≡":
                break
            key(TAB); time.sleep(0.3)
        t.notes.append(f"focus before the menu: {(b.events.focus_now() or {}).get('nome')}")
        t.step("Spazio: menu ≡", lambda: key(SPACE), wait=1.2)
        for i in range(4):
            t.step(f"menu Giù {i + 1}", lambda: key(DOWN))
        t.step("menu Esc", lambda: key(ESC))
    finally:
        close(t, before)
        kill_teracopy()
    return t


def copy(reader, name):
    shutil.rmtree(DST, ignore_errors=True)
    os.makedirs(DST)
    t, err, before = opened(reader, name, [TC, "Copy", SRC, DST, "/NoClose"], "teracopy|done|%", wait=20)
    if not t:
        return err
    try:
        t.notes.append(f"title at start «{title(t)}»")
        listen(t, 4, "ascolto 4 s durante la copia")
        t.step("Grillo+T: titolo durante la copia", lambda: grillo(ord("T")), check="%")
        t.step("Grillo+Tab: focus", lambda: grillo(TAB))
        for i in range(6):
            t.step(f"Tab {i + 1} (copia)", lambda: key(TAB))
        t.read_window()
        t.assistant(click=False)
        listen(t, 4, "ascolto 4 s durante la copia (2)")
        t.step("Grillo+T: titolo (2)", lambda: grillo(ord("T")))
        end = time.monotonic() + 120
        while time.monotonic() < end and ("%" in title(t) or "done" in title(t).lower()):
            time.sleep(1)
        t.notes.append(f"title at the end «{title(t)}»")
        listen(t, 3, "ascolto alla fine della copia")
        t.step("Grillo+T: titolo a copia finita", lambda: grillo(ord("T")))
        t.step("Grillo+Tab: focus a copia finita", lambda: grillo(TAB))
        for i in range(8):
            t.step(f"Tab {i + 1} (fine)", lambda: key(TAB))
        t.step("Giù nell'elenco?", lambda: key(DOWN))
        t.step("Giù nell'elenco? (2)", lambda: key(DOWN))
        t.read_window()
        t.assistant(click=False)
    finally:
        close(t, before)
        kill_teracopy()
    return t


def conflict(reader, name):
    # dst already holds src: copying again gives the "file exists" question.
    t, err, before = opened(reader, name, [TC, "Copy", SRC, DST], "esistente|exist", wait=20)
    if not t:
        return err
    try:
        time.sleep(1)
        t.notes.append(f"dialog «{title(t)}», class {win32gui.GetClassName(t.hwnd)}")
        t.basics()
        for i in range(6):
            t.step(f"Tab {i + 1} (domanda)", lambda: key(TAB))
        t.read_window()
        t.assistant(click=False)
        # The dialog's countdown changes its title every second: does the reader chatter?
        listen(t, 5, "ascolto 5 s (conto alla rovescia nel titolo)")
        # Answer «Salta tutti»: Tab until it has the focus, then Space.
        for i in range(15):
            if (b.events.focus_now() or {}).get("nome") == "Salta tutti":
                break
            key(TAB); time.sleep(0.3)
        t.notes.append(f"focus before answering: {(b.events.focus_now() or {}).get('nome')}")
        t.step("Spazio: Salta tutti", lambda: key(SPACE), wait=3)
        listen(t, 4, "ascolto dopo la risposta")
    finally:
        close(t, before)
        kill_teracopy()
    return t


def paste(reader, name):
    """Copy a file with Ctrl+C / Ctrl+V in Explorer: does TeraCopy take over, and does the reader follow?"""
    target = os.path.join(DST, "incolla")
    shutil.rmtree(target, ignore_errors=True)
    os.makedirs(target)
    t, err, before = opened(reader, name, ["explorer.exe", target], "incolla", wait=15)
    if not t:
        return err
    try:
        time.sleep(1.5)
        import struct
        files = os.path.join(SRC, "grande.bin") + "\0\0"
        data = struct.pack("Iiiii", 20, 0, 0, 0, 1) + files.encode("utf-16-le")
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_HDROP, data)
        win32clipboard.CloseClipboard()
        t.front = lambda: True
        t.step("Ctrl+V: incolla", lambda: combo(CTRL, ord("V")), wait=3)
        fg = b.user32.GetForegroundWindow()
        t.notes.append(f"in front after Ctrl+V «{win32gui.GetWindowText(fg)}», class {win32gui.GetClassName(fg)}, "
                       f"process {b.process_name(fg)}")
        listen(t, 4, "ascolto durante la copia da Esplora file")
        t.step("Grillo+T dopo Ctrl+V", lambda: grillo(ord("T")))
        end = time.monotonic() + 90
        while time.monotonic() < end and any(
                "%" in win32gui.GetWindowText(h) for h in b.visible_windows()
                if b.process_name(h).lower().startswith("teracopy")):
            time.sleep(1)
        listen(t, 3, "ascolto a copia finita")
        t.step("Grillo+T a copia finita", lambda: grillo(ord("T")))
        t.notes.append("files in target: " + ", ".join(os.listdir(target)))
    finally:
        close(t, before)
        kill_teracopy()
    return t


SCENES = {"vuota": empty, "copia": copy, "conflitto": conflict, "incolla": paste}


def uia_dump(hwnd, depth_max=12):
    import comtypes.client
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U
    uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
    w, lines = uia.RawViewWalker, []
    def walk(e, d):
        if len(lines) > 200 or d > depth_max:
            return
        try:
            lines.append("  " * d + f"[{e.CurrentControlType}] «{e.CurrentName}» cls={e.CurrentClassName} "
                         f"id={e.CurrentAutomationId} kb={e.CurrentIsKeyboardFocusable}")
        except Exception as ex:
            lines.append(f"error {ex!r}"); return
        c = w.GetFirstChildElement(e)
        while c:
            walk(c, d + 1); c = w.GetNextSiblingElement(c)
    walk(uia.ElementFromHandle(hwnd), 0)
    kids = []
    win32gui.EnumChildWindows(hwnd, lambda h, _: kids.append(f"{win32gui.GetClassName(h)} «{win32gui.GetWindowText(h)[:50]}» vis={win32gui.IsWindowVisible(h)}"), None)
    return lines + ["win32: " + "; ".join(kids)]


def focus_kind():
    f = b.events.focus_now() or {}
    return f.get("tipo"), f.get("nome") or ""


def tab_to(t, test, most=25):
    for _ in range(most):
        if test(*focus_kind()):
            return True
        key(TAB); time.sleep(0.35)
    return False


def file_list(reader, name):
    """The list of files after a copy: TeraCopy draws it itself."""
    small = os.path.join(BASE, "pochi")
    os.makedirs(small, exist_ok=True)
    for i in range(6):
        with open(os.path.join(small, f"documento {i}.txt"), "w") as f:
            f.write("riga\n" * (i + 1) * 100)
    target = os.path.join(BASE, "dst_pochi")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, [TC, "Copy", small, target, "/NoClose"], "teracopy", wait=20)
    if not t:
        return err
    try:
        time.sleep(4)
        t.notes.append(f"title «{title(t)}»")
        t.notes.append("tree: " + " | ".join(uia_dump(t.hwnd)))
        ok = tab_to(t, lambda k, n: k == 50020 and not n)
        t.notes.append(f"reached the nameless text: {ok}")
        t.step("Grillo+Tab sull'area senza nome", lambda: grillo(TAB))
        for i in range(4):
            t.step(f"Giù {i + 1} (elenco file)", lambda: key(DOWN))
        t.step("Su (elenco file)", lambda: key(UP))
        t.step("Fine (elenco file)", lambda: key(0x23))
        t.step("Inizio (elenco file)", lambda: key(0x24))
        t.step("Grillo+freccia giù: leggi tutto?", lambda: grillo(DOWN), wait=2)
        reader.voice.silence()
        t.assistant(click=False)
    finally:
        close(t, before)
        kill_teracopy()
    return t


def slow_copy(reader, name):
    """Many small files: the copy lasts long enough to move around while it runs."""
    many = os.path.join(BASE, "tanti")
    if not os.path.exists(os.path.join(many, "f39999.txt")):
        os.makedirs(many, exist_ok=True)
        for i in range(40000):
            with open(os.path.join(many, f"f{i}.txt"), "w") as f:
                f.write("x" * 2000)
    target = os.path.join(BASE, "dst_tanti")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, [TC, "Copy", many, target, "/NoClose"], "teracopy|done|%", wait=20)
    if not t:
        return err
    try:
        t.notes.append(f"title at start «{title(t)}»")
        t.notes.append("tree: " + " | ".join(uia_dump(t.hwnd)))
        listen(t, 5, "ascolto 5 s durante la copia")
        t.step("Grillo+T durante la copia", lambda: grillo(ord("T")), check="%")
        t.step("Grillo+Tab durante la copia", lambda: grillo(TAB))
        for i in range(8):
            t.step(f"Tab {i + 1} (in corso)", lambda: key(TAB))
        t.read_window()
        t.assistant(click=False)
        t.notes.append(f"title before pause «{title(t)}»")
        found = tab_to(t, lambda k, n: n == "Pausa")
        t.notes.append(f"reached Pausa: {found}")
        if found:
            t.step("Spazio: Pausa", lambda: key(SPACE), wait=1.5)
            t.step("Grillo+Tab dopo Pausa", lambda: grillo(TAB))
            t.step("Grillo+T in pausa", lambda: grillo(ORD_T))
            t.notes.append(f"title in pause «{title(t)}»")
            t.step("Spazio: riprendi", lambda: key(SPACE), wait=1.5)
        t.notes.append("tree late: " + " | ".join(uia_dump(t.hwnd)))
        listen(t, 4, "ascolto 4 s (2)")
        t.step("Grillo+T (2)", lambda: grillo(ORD_T))
    finally:
        close(t, before)
        kill_teracopy()
    return t


def paste_window(reader, name):
    """The window TeraCopy shows on Ctrl+V in Explorer."""
    target = os.path.join(DST, "incolla")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, ["explorer.exe", target], "incolla", wait=15)
    if not t:
        return err
    try:
        time.sleep(1.5)
        import struct
        files = os.path.join(SRC, "piccolo0.txt") + "\0\0"
        data = struct.pack("Iiiii", 20, 0, 0, 0, 1) + files.encode("utf-16-le")
        win32clipboard.OpenClipboard(); win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_HDROP, data); win32clipboard.CloseClipboard()
        t.front = lambda: True
        t.step("Ctrl+V: incolla", lambda: combo(CTRL, ord("V")), wait=2.5)
        fg = b.user32.GetForegroundWindow()
        t.notes.append(f"in front «{win32gui.GetWindowText(fg)}», class {win32gui.GetClassName(fg)}")
        t.notes.append("tree: " + " | ".join(uia_dump(fg)))
        t.step("Grillo+Tab", lambda: grillo(TAB))
        for i in range(4):
            t.step(f"Giù {i + 1}", lambda: key(DOWN))
        t.step("Tab", lambda: key(TAB))
        t.step("Grillo+B", lambda: grillo(ord("B")), wait=1.5, until=8)
        reader.voice.silence()
        t.hwnd = fg
        t.assistant(click=False)
        t.step("Esc", lambda: key(ESC), wait=1.5)
        t.notes.append("files in target: " + ", ".join(os.listdir(target)))
    finally:
        close(t, before)
        kill_teracopy()
    return t


ORD_T = ord("T")
SCENES.update({"elenco": file_list, "lenta": slow_copy, "incolla2": paste_window})


def ocr_and_review(t, prefix, downs=10):
    t.step(f"{prefix}: Grillo+Maiusc+B (testo dai pixel)", lambda: grillo(SHIFT, ord("B")), wait=2, until=12, more=3)
    t.reader.voice.silence()
    time.sleep(0.5)
    t.step(f"{prefix}: Grillo+Maiusc+R (esplorazione)", lambda: grillo(SHIFT, ord("R")), wait=2, until=12, more=2)
    for i in range(downs):
        t.step(f"{prefix}: esplorazione Giù {i + 1}", lambda: key(DOWN), wait=0.6)


def said_last(t):
    return " ".join(t.steps[-1].get("detto") or [])


def pixel_paste(reader, name):
    target = os.path.join(DST, "incolla3")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, ["explorer.exe", target], "incolla3", wait=15)
    if not t:
        return err
    try:
        time.sleep(1.5)
        import struct
        files = os.path.join(SRC, "piccolo0.txt") + "\0\0"
        data = struct.pack("Iiiii", 20, 0, 0, 0, 1) + files.encode("utf-16-le")
        win32clipboard.OpenClipboard(); win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_HDROP, data); win32clipboard.CloseClipboard()
        t.front = lambda: True
        t.step("Ctrl+V: incolla", lambda: combo(CTRL, ord("V")), wait=2.5)
        ocr_and_review(t, "incolla", downs=8)
        t.step("esplorazione Inizio", lambda: key(0x24))
        for _ in range(4):
            t.step("esplorazione lettera T", lambda: key(ord("T")))
            if said_last(t).strip().lower().startswith("teracopy") and "older" not in said_last(t).lower():
                break
        t.step("esplorazione Invio: clic", lambda: key(ENTER), wait=4)
        time.sleep(4)
        t.notes.append("files in target after the click: " + ", ".join(os.listdir(target)))
    finally:
        key(ESC)
        close(t, before)
        kill_teracopy()
    return t


def pixel_copy(reader, name):
    many = os.path.join(BASE, "tanti")
    target = os.path.join(BASE, "dst_tanti3")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, [TC, "Copy", many, target, "/NoClose"], "teracopy|done|%", wait=20)
    if not t:
        return err
    try:
        time.sleep(1)
        ocr_and_review(t, "copia", downs=14)
        key(ESC); time.sleep(0.5)
    finally:
        close(t, before)
        kill_teracopy()
    return t


def pixel_done(reader, name):
    small = os.path.join(BASE, "pochi")
    target = os.path.join(BASE, "dst_pochi2")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, [TC, "Copy", small, target, "/NoClose"], "teracopy", wait=20)
    if not t:
        return err
    try:
        time.sleep(4)
        ocr_and_review(t, "fine", downs=6)
        for _ in range(5):
            t.step("esplorazione lettera O", lambda: key(ord("O")))
            if said_last(t).lower().startswith("opzioni"):
                break
        t.step("esplorazione Invio: clic su Opzioni", lambda: key(ENTER), wait=2)
        t.step("Grillo+Tab dopo il clic", lambda: grillo(TAB))
        for i in range(6):
            t.step(f"Tab {i + 1} (Opzioni)", lambda: key(TAB))
        t.step("opzioni: Grillo+Maiusc+B", lambda: grillo(SHIFT, ord("B")), wait=2, until=12, more=3)
        reader.voice.silence()
    finally:
        key(ESC)
        close(t, before)
        kill_teracopy()
    return t


SCENES.update({"pixel_incolla": pixel_paste, "pixel_copia": pixel_copy, "pixel_fine": pixel_done})


def options_tab(reader, name):
    small = os.path.join(BASE, "pochi")
    target = os.path.join(BASE, "dst_pochi3")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, [TC, "Copy", small, target, "/NoClose"], "teracopy", wait=20)
    if not t:
        return err
    try:
        time.sleep(4)
        t.step("Grillo+Maiusc+R", lambda: grillo(SHIFT, ord("R")), wait=2, until=12, more=2)
        for _ in range(5):
            t.step("esplorazione lettera O", lambda: key(ord("O")))
            if said_last(t).lower().startswith("opzioni"):
                break
        t.step("esplorazione Invio: clic su Opzioni", lambda: key(ENTER), wait=2)
        t.step("Grillo+Tab dopo il clic", lambda: grillo(TAB))
        for i in range(14):
            t.step(f"Tab {i + 1} (Opzioni)", lambda: key(TAB))
        t.read_window()
        t.assistant(click=False)
        t.notes.append("tree: " + " | ".join(l for l in uia_dump(t.hwnd) if "Button" in l or "Edit" in l))
    finally:
        close(t, before)
        kill_teracopy()
    return t


def end_of_copy(reader, name):
    many = os.path.join(BASE, "tanti")
    target = os.path.join(BASE, "dst_tanti4")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, [TC, "Copy", many, target, "/NoClose"], "teracopy|done|%", wait=20)
    if not t:
        return err
    try:
        n = len(reader.voice.spoken)
        end = time.monotonic() + 150
        while time.monotonic() < end and ("%" in title(t) or "done" in title(t).lower()):
            time.sleep(0.5)
        t.notes.append(f"copy ended at {round(150 - (end - time.monotonic()))} s, title «{title(t)}»")
        time.sleep(5)
        said = list(reader.voice.spoken)[n:]
        f = b.events.focus_now() or {}
        t.steps.append({"passo": "detto da solo durante e alla fine della copia", "detto": said, "ok": bool(said),
                        "focus_nome": f.get("nome"), "focus_tipo": f.get("tipo")})
        t.step("Grillo+T a copia finita", lambda: grillo(ord("T")))
    finally:
        close(t, before)
        kill_teracopy()
    return t


def pause_copy(reader, name):
    """Pause and restart with the mouse (the buttons are drawn), then the end: what Grillo says by itself."""
    import win32api
    many = os.path.join(BASE, "tanti")
    if not os.path.exists(os.path.join(many, "f19999.txt")):
        os.makedirs(many, exist_ok=True)
        for i in range(20000):
            with open(os.path.join(many, f"f{i}.txt"), "w") as f:
                f.write("x" * 2000)
    target = os.path.join(BASE, "dst_pausa")
    shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    t, err, before = opened(reader, name, [TC, "Copy", many, target, "/NoClose"], "teracopy|done|%", wait=20)
    if not t:
        return err

    def click():
        r = win32gui.GetWindowRect(t.hwnd)
        win32api.SetCursorPos((r[0] + 30, r[1] + 130)); time.sleep(0.2)
        b.user32.mouse_event(2, 0, 0, 0, 0); b.user32.mouse_event(4, 0, 0, 0, 0)
    try:
        time.sleep(2)
        t.step("clic su pausa, poi 6 s", click, wait=6)
        t.notes.append(f"title in pause «{title(t)}»")
        t.step("clic su riprendi, poi 3 s", click, wait=3)
        n = len(reader.voice.spoken)
        end = time.monotonic() + 150
        while time.monotonic() < end and "%" in title(t):
            time.sleep(0.5)
        time.sleep(3)
        t.steps.append({"passo": "detto da solo fino alla fine", "detto": list(reader.voice.spoken)[n:], "ok": True})
        t.notes.append(f"title at the end «{title(t)}»")
    finally:
        close(t, before)
        kill_teracopy()
    return t


SCENES.update({"opzioni": options_tab, "fine_copia": end_of_copy, "pausa": pause_copy})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("which", nargs="*")
    p.add_argument("--report", required=True)
    args = p.parse_args()
    sys.stdout.reconfigure(line_buffering=True)
    voice = Speaker(mute=True)
    voice.pronunciation = Pronunciation([])
    voice.spoken = collections.deque()
    reader = Reader(voice=voice, also_injected=True, with_receivers=False)
    if not reader.ready_flag():
        sys.exit("The reader did not start")
    before = reader_present(True)
    os.makedirs(SRC, exist_ok=True)
    for i in range(5):
        p = os.path.join(SRC, f"piccolo{i}.txt")
        if not os.path.exists(p):
            with open(p, "w") as f:
                f.write("ciao\n" * 1000)
    big, big2 = os.path.join(SRC, "grande.bin"), os.path.join(SRC, "grande2.bin")
    if os.path.exists(big) and not os.path.exists(big2):
        shutil.copyfile(big, big2)
    kill_teracopy()
    report = {}
    try:
        for name in args.which or list(SCENES):
            t0 = time.monotonic()
            try:
                r = SCENES[name](reader, name)
            except Exception:
                import traceback
                r = traceback.format_exc()
            if isinstance(r, str):
                report[name] = {"errore": r}
                print(f"== {name}: NOT RUN {r}")
            else:
                report[name] = {"note": r.notes, "riassunto": b.summary(r), "passi": r.steps,
                                "secondi": round(time.monotonic() - t0, 1)}
                print(f"== {name}: {b.summary(r)}; {r.notes}")
            with open(args.report, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=1)
    finally:
        reader_present(before)
        reader.keys.close()
        kill_teracopy()


if __name__ == "__main__":
    main()
