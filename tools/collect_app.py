# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Raccoglie schermate etichettate dalle app vere del PC, per misurare la revisione dello schermo e
addestrare il classificatore dei ruoli senza annotare niente a mano.

    .venv\\Scripts\\python tools\\collect_app.py [--solo nome,nome] [--schede 3]

Apre uno per uno programmi di Windows (soprattutto quelli vecchio stile: pannelli di controllo,
console di gestione, utilità d'epoca), cattura l'interno della finestra e salva come etichette i
controlli che UI Automation vede, con posizione e tipo. La revisione poi guarda solo i pixel, e si
confronta. Nei dialoghi a schede passa alle schede successive con Control+Tab, che non cambia
niente. Ogni finestra aperta si richiude. Per un paio di minuti lo schermo è occupato: non toccare
niente. Tutto resta in banco/pc/ (stessa forma di banco/groundcua/: images/<app>/*.png e
data/<app>/*.json con "bbox" e "category").
"""

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from grillo import events, ocr, review  # noqa: E402
from grillo.config import ROOT  # noqa: E402

user32 = ctypes.windll.user32
DATA = ROOT / "banco" / "pc"
W = r"C:\Windows"

# nome -> comando. Niente che chieda i diritti di amministratore (il prompt fermerebbe tutto).
APP = {
    "mappa_caratteri": ["charmap.exe"],
    "mouse": ["control.exe", "main.cpl"],
    "audio": ["control.exe", "mmsys.cpl"],
    "area_geografica": ["control.exe", "intl.cpl"],
    "opzioni_internet": ["control.exe", "inetcpl.cpl"],
    "data_ora": ["control.exe", "timedate.cpl"],
    "odbc32": [W + r"\SysWOW64\odbcad32.exe"],
    "sql_client": [W + r"\SysWOW64\cliconfg.exe"],
    "system_info": ["msinfo32.exe"],
    "servizi": ["mmc.exe", "services.msc"],
    "certificati": ["mmc.exe", "certmgr.msc"],
    "utilita_pianificazione": ["mmc.exe", "taskschd.msc"],
    "visualizzatore_eventi": ["mmc.exe", "eventvwr.msc"],
    "caratteri_privati": ["eudcedit.exe"],
    "composizione_telefono": ["dialer.exe"],
    "gestione_colori": ["colorcpl.exe"],
    "cleartype": ["cttune.exe"],
    "versione": ["winver.exe"],
    "mixer": ["sndvol.exe"],
    "iexpress": ["iexpress.exe"],
    "connessioni_rete": ["control.exe", "ncpa.cpl"],
    "blocco_note": ["notepad.exe"],
    "paint": ["mspaint.exe"],
    "esplora": ["explorer.exe", W],
    "impostazioni": ["explorer.exe", "ms-settings:display"],
}

# Tipi di controllo UI Automation -> ruolo. I contenitori (riquadri, gruppi, elenchi, barre) no:
# un clic lì non fa niente di preciso, e nella revisione non sono elementi.
ROLES = {50000: "pulsante", 50031: "pulsante", 50002: "casella", 50003: "tendina", 50004: "campo",
         50005: "link", 50006: "icona", 50007: "voce", 50024: "voce", 50029: "voce", 50011: "menu",
         50013: "opzione", 50019: "scheda", 50020: "testo", 50035: "intestazione", 50015: "cursore",
         50016: "contatore"}


def windows() -> set[int]:
    out = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def child_callback(h, _):
        if user32.IsWindowVisible(h) and user32.GetWindowTextLengthW(h) > 0:
            out.add(int(h))
        return True

    user32.EnumWindows(child_callback, 0)
    return out


def labels(hwnd: int, area: tuple[int, int, int, int]) -> list[dict]:
    u = events.uia()
    root = u.ElementFromHandle(hwnd)
    visible = u.CreateAndCondition(u.CreatePropertyCondition(30022, False), u.ControlViewCondition)
    found_ones = root.FindAllBuildCache(4, visible, events.cache())
    out = []
    for i in range(min(found_ones.Length, 1500)):
        d = events.describe(found_ones.GetElement(i))
        role = ROLES.get(d.get("tipo"))
        if not role or len(d["rect"]) != 4:
            continue
        x, y, w, h = d["rect"]
        b = [max(x, area[0]) - area[0], max(y, area[1]) - area[1],
             min(x + w, area[2]) - area[0], min(y + h, area[3]) - area[1]]
        if b[2] - b[0] < 4 or b[3] - b[1] < 4 or (b[2] - b[0]) * (b[3] - b[1]) < 0.5 * w * h:
            continue  # fuori dalla finestra, o per più di metà nascosto
        out.append({"bbox": b, "category": role, "nome": d["nome"][:80], "tipo": d.get("tipo")})
    return unique(out)


# Lo stesso rettangolo esposto più volte (la riga, la cella, il testo della cella): resta il ruolo
# più preciso.
PRIORITY = ["pulsante", "casella", "opzione", "scheda", "tendina", "campo", "link", "menu", "cursore",
            "contatore", "intestazione", "voce", "icona", "testo"]


def unique(el: list[dict]) -> list[dict]:
    best: dict[tuple, dict] = {}
    for e in el:
        k = tuple(e["bbox"])
        if k not in best or PRIORITY.index(e["category"]) < PRIORITY.index(best[k]["category"]):
            best[k] = e
    return list(best.values())


def in_foreground(hwnd: int) -> bool:
    for vk in (0, 0xE8, 0x12):
        if vk:
            user32.keybd_event(vk, 0, 0, 0)
            user32.keybd_event(vk, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.4)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def save(name: str, k: int, hwnd: int, views: set) -> bool:
    area = review.area(hwnd)
    if area[2] - area[0] < 150 or area[3] - area[1] < 100:
        return False
    user32.SetCursorPos(2, 2)  # niente suggerimenti aperti sopra
    time.sleep(0.3)
    img = ocr.grab(area)
    fingerprint = img.resize((32, 32)).tobytes()
    if fingerprint in views:
        return False  # la stessa schermata di prima: Control+Tab non ha cambiato niente
    views.add(fingerprint)
    el = labels(hwnd, area)
    if len(el) < 3:
        return False
    (DATA / "images" / name).mkdir(parents=True, exist_ok=True)
    (DATA / "data" / name).mkdir(parents=True, exist_ok=True)
    img.save(DATA / "images" / name / f"{k:02d}.png")
    (DATA / "data" / name / f"{k:02d}.json").write_text(json.dumps(el, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  {name} {k}: {img.width}x{img.height}, {len(el)} controlli")
    return True


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--solo", default="", help="solo queste app, separate da virgole", dest='only')
    p.add_argument("--schede", type=int, default=4, help="quante schede provare con Control+Tab", dest='tabs')
    args = p.parse_args()
    choices = [a for a in args.only.split(",") if a] or list(APP)
    for name in choices:
        before = windows()
        try:
            proc = subprocess.Popen(APP[name])
        except OSError as e:
            print(f"  {name}: non parte ({e})")
            continue
        hwnd, end = 0, time.monotonic() + 12
        while not hwnd and time.monotonic() < end:
            time.sleep(0.5)
            new = [h for h in windows() - before if not review.area(h)[2] - review.area(h)[0] < 150]
            hwnd = new[0] if new else 0
        if not hwnd:
            print(f"  {name}: nessuna finestra")
            proc.kill()
            continue
        time.sleep(2.0)  # le console di gestione riempiono gli elenchi dopo
        try:
            if not in_foreground(hwnd):
                print(f"  {name}: non va in primo piano (PC bloccato?)")
                continue
            views: set = set()
            k = 0
            k += save(name, k, hwnd, views)
            tabs = any(e["category"] == "scheda" for e in labels(hwnd, review.area(hwnd)))
            for _ in range(args.tabs if tabs else 0):
                if user32.GetForegroundWindow() != hwnd:
                    break
                user32.keybd_event(0x11, 0, 0, 0)
                user32.keybd_event(0x09, 0, 0, 0)
                user32.keybd_event(0x09, 0, 2, 0)
                user32.keybd_event(0x11, 0, 2, 0)
                time.sleep(0.8)
                k += save(name, k, hwnd, views)
        except Exception as e:
            print(f"  {name}: errore {e!r}")
        finally:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            time.sleep(0.8)
            if proc.poll() is None and name not in ("esplora", "impostazioni"):
                proc.kill()
    n = sum(1 for _ in (DATA / "images").rglob("*.png")) if (DATA / "images").exists() else 0
    print(f"{n} schermate in {DATA}")


if __name__ == "__main__":
    main()
