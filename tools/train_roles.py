# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Misura i ruoli dei controlli letti dai pixel: le regole fisse di grillo/roles.py (quelle in uso)
e, per confronto, un classificatore addestrato.

    .venv\\Scripts\\python tools\\train_roles.py --regole     le regole fisse
    .venv\\Scripts\\python tools\\train_roles.py              il classificatore: misura e salva in banco/
    .venv\\Scripts\\python tools\\train_roles.py --solo-misura

Il classificatore (una rete piccola in numpy) è rimasto un esperimento: su temi e app mai visti
indovina il 62% dei ruoli, e anche quando è sicurissimo sbaglia una volta su quattro. Nel lettore
vanno le regole fisse.

Dati: banco/pc (tools/collect_app.py, etichette di UI Automation) e banco/temi
(tools/generate_themes.py, Windows 98/XP/7, browser, terminale). Su ogni schermata gira la revisione
vera (revisione.leggi), e ogni elemento che trova prende il ruolo dell'etichetta più piccola che lo
contiene: il classificatore impara su quello che vedrà in uso, non sui riquadri perfetti.

La misura che conta è su quello che non ha mai visto: ogni tema d'epoca a turno tolto
dall'addestramento, e le app del PC divise in cinque gruppi di app. Riporta anche la copertura
(elementi su cui il modello è abbastanza sicuro da dire il ruolo) e la precisione su quelli.
"""

import argparse
import re
import json
import os
import sys
import time
from collections import Counter

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image  # noqa: E402

from grillo import review, roles  # noqa: E402
from grillo.config import ROOT  # noqa: E402

MAP = {"pulsante": "pulsante", "campo": "campo", "casella": "casella", "opzione": "opzione",
         "tendina": "tendina", "scheda": "scheda", "voce": "voce", "menu": "voce", "testo": "testo",
         "intestazione": "testo"}


# --- il classificatore (sperimentale: non va nel lettore, vedi grillo/ruoli.py) -------------------

SURE = 0.6  # sotto questa probabilità il ruolo non si direbbe
FILE = ROOT / "banco" / "ruoli_rete.npz"


def _hog(g: np.ndarray, cells: tuple[int, int], bins: int = 8) -> np.ndarray:
    """Istogrammi delle direzioni dei bordi su una griglia di celle (come HOG, senza blocchi)."""
    gy, gx = np.gradient(g)
    magnitude = np.hypot(gx, gy)
    ang = (np.arctan2(gy, gx) % np.pi) / np.pi * bins
    b = np.minimum(ang.astype(int), bins - 1)
    H, W = g.shape
    ch, cw = cells
    out = np.zeros((ch, cw, bins), dtype=np.float32)
    ys = np.minimum((np.arange(H) * ch) // H, ch - 1)
    xs = np.minimum((np.arange(W) * cw) // W, cw - 1)
    np.add.at(out, (ys[:, None].repeat(W, 1), xs[None, :].repeat(H, 0), b), magnitude)
    out /= np.linalg.norm(out) + 1e-6
    return out.ravel()


def _crop(a: np.ndarray, box, form: tuple[int, int]) -> np.ndarray:
    """Un pezzo dell'immagine in grigi (0-1), ridimensionato; fuori dall'immagine conta il bordo."""
    import cv2

    H, W = a.shape
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x1, y1 = max(x1, x0 + 2), max(y1, y0 + 2)
    pad = max(0, -x0, -y0, x1 - W, y1 - H)
    if pad:
        a = np.pad(a, pad, mode="edge")
        x0, y0, x1, y1 = x0 + pad, y0 + pad, x1 + pad, y1 + pad
    return cv2.resize(a[y0:y1, x0:x1], (form[1], form[0]), interpolation=cv2.INTER_AREA)


def _text(t: str) -> list[float]:
    t = t.strip()
    return [bool(t), min(len(t), 40) / 40, t.endswith(":"), t.endswith("...") or t.endswith("…"),
            bool(re.search(r"[<>]$|^[<>]", t)), bool(re.fullmatch(r"[\d.,/:\- %€]+", t)) if t else 0.0,
            t[:1].isupper(), len(t.split()) / 8]


def features(img, elements, window=None) -> np.ndarray:
    """Una riga di numeri per elemento. img: PIL della zona letta; elementi: oggetti con .rect (in
    coordinate dello schermo) e .testo; finestra: il rettangolo della zona (origine di img)."""
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32) / 255
    a = rgb.mean(axis=2)
    H, W = a.shape
    ox, oy = (window[0], window[1]) if window else (0, 0)
    lines = []
    for e in elements:
        x0, y0, x1, y1 = e.rect[0] - ox, e.rect[1] - oy, e.rect[2] - ox, e.rect[3] - oy
        w, h = max(2, x1 - x0), max(2, y1 - y0)
        m = max(4, 0.6 * h)
        tight = _crop(a, (x0, y0, x1, y1), (16, 48))
        wide = _crop(a, (x0 - 1.5 * m, y0 - m, x1 + 1.5 * m, y1 + m), (24, 72))
        left = _crop(a, (x0 - 1.6 * h, y0, x0, y1), (16, 16))
        cx, cy = int(np.clip((x0 + x1) / 2, 0, W - 1)), int(np.clip((y0 + y1) / 2, 0, H - 1))
        bottom = rgb[int(np.clip(y0 - 2, 0, H - 1)), int(np.clip(x0 - 2, 0, W - 1))]
        inside = rgb[cy, cx]
        geo = [np.log1p(w) / 7, np.log1p(h) / 5, np.log(w / h) / 4, (x0 + x1) / 2 / W, (y0 + y1) / 2 / H,
               tight.mean(), tight.std(), wide.mean(), wide.std(), left.std(),
               abs(wide[2:5].mean() - wide[8:16].mean()), abs(wide[:, 4:10].mean() - wide[:, 20:52].mean())]
        c = getattr(e, "frame", None)
        if c:
            c0, c1, c2, c3 = c[0] - ox, c[1] - oy, c[2] - ox, c[3] - oy
            cw, crop_height = max(2, c2 - c0), max(2, c3 - c1)
            inner = _crop(a, (c0 + 2, c1 + 2, c2 - 2, c3 - 2), (8, 32))
            right = _crop(a, (c2 - crop_height, c1, c2, c3), (12, 12))
            crop_features = [1, np.log(cw / w) / 3, np.log(crop_height / h) / 2, ((x0 + x1) / 2 - c0) / cw, (x0 - c0) / cw,
                   inner.mean(), inner.std(), np.median(inner), right.std(), abs(right.mean() - inner.mean())]
            crop_features += list(_hog(right, (1, 1)))
        else:
            crop_features = [0] * 18
        lines.append(np.concatenate([geo, _text(getattr(e, "text", "")), bottom, inside, bottom - inside, crop_features,
                                     _hog(tight, (2, 6)), _hog(wide, (3, 6)), _hog(left, (2, 2))]))
    return np.asarray(lines, dtype=np.float32).reshape(len(lines), -1)


def forward(m: dict, X: np.ndarray) -> np.ndarray:
    """Le probabilità dei ruoli per ogni riga di caratteristiche."""
    Z = (X - m["media"]) / m["scala"]
    Hh = np.maximum(0, Z @ m["W1"] + m["b1"])
    o = Hh @ m["W2"] + m["b2"]
    o -= o.max(axis=1, keepdims=True)
    p = np.exp(o)
    return p / p.sum(axis=1, keepdims=True)



def collection(name: str) -> list[tuple[str, np.ndarray, list[int]]]:
    """[(gruppo, caratteristiche, ruoli)] per schermata. La revisione si calcola una volta e si
    tiene in banco/<nome>/_revisione.json (si rifà se cambia review.py)."""
    base = ROOT / "banco" / name
    cache_f = base / "_revisione.json"
    version = str(os.path.getmtime(review.__file__))
    cache = json.loads(cache_f.read_text(encoding="utf-8")) if cache_f.exists() else {}
    if cache.get("_versione") != version:
        cache = {"_versione": version}
    out = []
    for jf in sorted((base / "data").glob("*/*.json")):
        png = base / "images" / jf.parent.name / (jf.stem + ".png")
        if not png.exists():
            continue
        img = Image.open(png).convert("RGB")
        key = f"{jf.parent.name}/{jf.stem}"
        if key not in cache:
            cache[key] = [[e.text, e.kind, list(e.rect), list(e.frame) if e.frame else None]
                          for e in review.read((0, 0, img.width, img.height), img)]
        elements = [review.Element(t, k, tuple(r), frame=tuple(c) if c else None) for t, k, r, c in cache[key]]
        gt = [(a["bbox"], MAP.get(a["category"])) for a in json.loads(jf.read_text(encoding="utf-8"))]
        chosen_ones, y = [], []
        for e in elements:
            cx, cy = e.center
            inside = [(b, r) for b, r in gt if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]]
            if not inside:
                continue
            b, r = min(inside, key=lambda d: (d[0][2] - d[0][0]) * (d[0][3] - d[0][1]))
            if r is None:
                continue  # icone, link, cursori: ruoli che il classificatore non dice
            chosen_ones.append(e)
            y.append(roles.ROLES.index(r))
        if chosen_ones:
            out.append((f"{name}/{jf.parent.name}", features(img, chosen_ones), y,
                        [r["ruolo"] for r in roles.rules(img, chosen_ones)]))
    cache_f.write_text(json.dumps(cache), encoding="utf-8")
    return out


def train(X: np.ndarray, y: np.ndarray, hidden: int = 96, epochs: int = 80, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    media, scale = X.mean(0), X.std(0) + 1e-4
    Z = (X - media) / scale
    k = len(roles.ROLES)
    W1 = rng.normal(0, np.sqrt(2 / Z.shape[1]), (Z.shape[1], hidden)).astype(np.float32)
    b1 = np.zeros(hidden, np.float32)
    W2 = rng.normal(0, np.sqrt(1 / hidden), (hidden, k)).astype(np.float32)
    b2 = np.zeros(k, np.float32)
    par = [W1, b1, W2, b2]
    mom = [np.zeros_like(p) for p in par]
    velocity = [np.zeros_like(p) for p in par]
    count = np.bincount(y, minlength=k).astype(np.float32)
    class_weight = np.where(count > 0, len(y) / (k * np.maximum(count, 1)), 0) ** 0.5  # bilancia a metà
    lr, l2, t = 2e-3, 1e-4, 0
    for _ in range(epochs):
        order = rng.permutation(len(y))
        for s in range(0, len(y), 128):
            idx = order[s:s + 128]
            zb, yb = Z[idx], y[idx]
            if rng.random() < 1:  # rumore leggero sulle caratteristiche: regge meglio stili nuovi
                zb = zb + rng.normal(0, 0.1, zb.shape).astype(np.float32)
            h = np.maximum(0, zb @ W1 + b1)
            o = h @ W2 + b2
            o -= o.max(1, keepdims=True)
            p = np.exp(o)
            p /= p.sum(1, keepdims=True)
            g = p.copy()
            g[np.arange(len(yb)), yb] -= 1
            g *= class_weight[yb][:, None] / len(yb)
            gW2 = h.T @ g + l2 * W2
            gb2 = g.sum(0)
            gh = (g @ W2.T) * (h > 0)
            gW1 = zb.T @ gh + l2 * W1
            gb1 = gh.sum(0)
            t += 1
            for i, gr in enumerate((gW1, gb1, gW2, gb2)):  # Adam
                mom[i] = 0.9 * mom[i] + 0.1 * gr
                velocity[i] = 0.999 * velocity[i] + 0.001 * gr * gr
                par[i] -= lr * (mom[i] / (1 - 0.9 ** t)) / (np.sqrt(velocity[i] / (1 - 0.999 ** t)) + 1e-8)
    return {"media": media.astype(np.float32), "scala": scale.astype(np.float32), "W1": W1, "b1": b1,
            "W2": W2, "b2": b2, "ruoli": np.array(roles.ROLES)}


def measure(m: dict, X: np.ndarray, y: np.ndarray) -> dict:
    p = forward(m, X)
    pred, conf = p.argmax(1), p.max(1)
    sure = conf >= SURE
    for_device = {r: f"{(pred[y == i] == i).mean():.0%} ({(y == i).sum()})" for i, r in enumerate(roles.ROLES) if (y == i).any()}
    curve = {s: ((conf >= s).mean(), (pred[conf >= s] == y[conf >= s]).mean() if (conf >= s).any() else 0.0)
             for s in (0.6, 0.8, 0.9, 0.95)}
    return {"curva": curve, "accuratezza": (pred == y).mean(), "copertura": sure.mean(),
            "precisione_sicuri": (pred[sure] == y[sure]).mean() if sure.any() else 0.0, "per_ruolo": for_device}


def measure_rules(data) -> None:
    """Per ogni ruolo: quante volte la regola lo dice, quante di queste ha ragione (precisione), e
    quanti degli elementi con quel ruolo riconosce (copertura). Per gruppo: temi uno per uno, app."""
    groups = {}
    for g, _, y, rr in data:
        k = g if g.startswith("temi/") else "app del PC"
        groups.setdefault(k, []).extend(zip([roles.ROLES[i] for i in y], rr))
    groups["in tutto"] = [c for v in list(groups.values()) for c in v]
    for name, pairs in groups.items():
        lines = []
        for role in roles.ROLES:
            spoken_texts = [v for v, r in pairs if r == role]
            real_ones = [r for v, r in pairs if v == role]
            if not spoken_texts and not real_ones:
                continue
            correct_total = sum(1 for v in spoken_texts if v == role)
            mistakes = Counter(v for v in spoken_texts if v != role).most_common(2)
            lines.append(f"{role} {correct_total}/{len(spoken_texts)} giusti" + (f" ({correct_total / len(spoken_texts):.0%})" if spoken_texts else "")
                         + f", copre {sum(1 for v, r in pairs if v == role and r == role)}/{len(real_ones)}"
                         + (f", sbaglia su {mistakes}" if mistakes else ""))
        print(f"\n{name}:\n  " + "\n  ".join(lines))


def merge(parts):
    return np.concatenate([p[1] for p in parts]), np.concatenate([np.array(p[2]) for p in parts])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--solo-misura", action="store_true")
    ap.add_argument("--regole", action="store_true", help="misura le regole fisse invece del classificatore", dest='rules')
    args = ap.parse_args()
    t0 = time.perf_counter()
    data = collection("pc") + collection("temi")
    if args.rules:
        return measure_rules(data)
    X, y = merge(data)
    print(f"{len(data)} schermate, {len(y)} elementi, {X.shape[1]} caratteristiche, "
          f"{time.perf_counter() - t0:.0f}s di preparazione")
    print("ruoli:", dict(Counter(roles.ROLES[i] for i in y)))
    tries = []
    for theme in ("win98", "winxp", "win7", "nudo", "terminale"):  # un tema d'epoca mai visto
        tries.append((f"tema {theme}", lambda g, t=theme: g == f"temi/{t}"))
    app = sorted({g for g, _, _ in data if g.startswith("pc/")})
    for k in range(5):  # app del PC mai viste, a gruppi
        group = set(app[k::5])
        tries.append((f"app PC gruppo {k + 1}", lambda g, s=group: g in s))
    print(f"\n{'prova':22} {'accuratezza':>11} {'copertura':>10} {'giusti se sicuro':>17}  per ruolo")
    tot = Counter()
    for name, test in tries:
        tr = [d for d in data if not test(d[0])]
        te = [d for d in data if test(d[0])]
        if not te:
            continue
        m = train(*merge(tr))
        r = measure(m, *merge(te))
        n = sum(len(d[2]) for d in te)
        tot["n"] += n
        tot["giusti"] += r["accuratezza"] * n
        tot["sicuri"] += r["copertura"] * n
        tot["giusti_sicuri"] += r["precisione_sicuri"] * r["copertura"] * n
        for s, (coverage, precision) in r["curva"].items():
            tot[f"cop{s}"] += coverage * n
            tot[f"ok{s}"] += coverage * precision * n
        print(f"{name:22} {r['accuratezza']:11.1%} {r['copertura']:10.1%} {r['precisione_sicuri']:17.1%}  "
              + ", ".join(f"{k} {v}" for k, v in r["per_ruolo"].items()))
    print(f"{'in tutto':22} {tot['giusti'] / tot['n']:11.1%} {tot['sicuri'] / tot['n']:10.1%} "
          f"{tot['giusti_sicuri'] / max(tot['sicuri'], 1):17.1%}")
    print("soglia -> copertura, giusti: " + "; ".join(
        f"{s}: {tot[f'cop{s}'] / tot['n']:.0%}, {tot[f'ok{s}'] / max(tot[f'cop{s}'], 1):.1%}" for s in (0.6, 0.8, 0.9, 0.95)))
    if not args.solo_misura:
        m = train(X, y)
        np.savez_compressed(FILE, **m)
        print(f"\nModello salvato in {FILE} ({FILE.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
