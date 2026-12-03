# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Misura i ruoli dei controlli letti dai pixel: le regole fisse di grillo/ruoli.py (quelle in uso)
e, per confronto, un classificatore addestrato.

    .venv\\Scripts\\python tools\\addestra_ruoli.py --regole     le regole fisse
    .venv\\Scripts\\python tools\\addestra_ruoli.py              il classificatore: misura e salva in banco/
    .venv\\Scripts\\python tools\\addestra_ruoli.py --solo-misura

Il classificatore (una rete piccola in numpy) è rimasto un esperimento: su temi e app mai visti
indovina il 62% dei ruoli, e anche quando è sicurissimo sbaglia una volta su quattro. Nel lettore
vanno le regole fisse.

Dati: banco/pc (tools/raccogli_app.py, etichette di UI Automation) e banco/temi
(tools/genera_temi.py, Windows 98/XP/7, browser, terminale). Su ogni schermata gira la revisione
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

from grillo import revisione, ruoli  # noqa: E402
from grillo.config import ROOT  # noqa: E402

MAPPA = {"pulsante": "pulsante", "campo": "campo", "casella": "casella", "opzione": "opzione",
         "tendina": "tendina", "scheda": "scheda", "voce": "voce", "menu": "voce", "testo": "testo",
         "intestazione": "testo"}


# --- il classificatore (sperimentale: non va nel lettore, vedi grillo/ruoli.py) -------------------

SICURO = 0.6  # sotto questa probabilità il ruolo non si direbbe
FILE = ROOT / "banco" / "ruoli_rete.npz"


def _hog(g: np.ndarray, celle: tuple[int, int], bins: int = 8) -> np.ndarray:
    """Istogrammi delle direzioni dei bordi su una griglia di celle (come HOG, senza blocchi)."""
    gy, gx = np.gradient(g)
    mag = np.hypot(gx, gy)
    ang = (np.arctan2(gy, gx) % np.pi) / np.pi * bins
    b = np.minimum(ang.astype(int), bins - 1)
    H, W = g.shape
    ch, cw = celle
    out = np.zeros((ch, cw, bins), dtype=np.float32)
    ys = np.minimum((np.arange(H) * ch) // H, ch - 1)
    xs = np.minimum((np.arange(W) * cw) // W, cw - 1)
    np.add.at(out, (ys[:, None].repeat(W, 1), xs[None, :].repeat(H, 0), b), mag)
    out /= np.linalg.norm(out) + 1e-6
    return out.ravel()


def _ritaglio(a: np.ndarray, box, forma: tuple[int, int]) -> np.ndarray:
    """Un pezzo dell'immagine in grigi (0-1), ridimensionato; fuori dall'immagine conta il bordo."""
    import cv2

    H, W = a.shape
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    x1, y1 = max(x1, x0 + 2), max(y1, y0 + 2)
    pad = max(0, -x0, -y0, x1 - W, y1 - H)
    if pad:
        a = np.pad(a, pad, mode="edge")
        x0, y0, x1, y1 = x0 + pad, y0 + pad, x1 + pad, y1 + pad
    return cv2.resize(a[y0:y1, x0:x1], (forma[1], forma[0]), interpolation=cv2.INTER_AREA)


def _testo(t: str) -> list[float]:
    t = t.strip()
    return [bool(t), min(len(t), 40) / 40, t.endswith(":"), t.endswith("...") or t.endswith("…"),
            bool(re.search(r"[<>]$|^[<>]", t)), bool(re.fullmatch(r"[\d.,/:\- %€]+", t)) if t else 0.0,
            t[:1].isupper(), len(t.split()) / 8]


def caratteristiche(img, elementi, finestra=None) -> np.ndarray:
    """Una riga di numeri per elemento. img: PIL della zona letta; elementi: oggetti con .rect (in
    coordinate dello schermo) e .testo; finestra: il rettangolo della zona (origine di img)."""
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32) / 255
    a = rgb.mean(axis=2)
    H, W = a.shape
    ox, oy = (finestra[0], finestra[1]) if finestra else (0, 0)
    righe = []
    for e in elementi:
        x0, y0, x1, y1 = e.rect[0] - ox, e.rect[1] - oy, e.rect[2] - ox, e.rect[3] - oy
        w, h = max(2, x1 - x0), max(2, y1 - y0)
        m = max(4, 0.6 * h)
        stretto = _ritaglio(a, (x0, y0, x1, y1), (16, 48))
        largo = _ritaglio(a, (x0 - 1.5 * m, y0 - m, x1 + 1.5 * m, y1 + m), (24, 72))
        sinistra = _ritaglio(a, (x0 - 1.6 * h, y0, x0, y1), (16, 16))
        cx, cy = int(np.clip((x0 + x1) / 2, 0, W - 1)), int(np.clip((y0 + y1) / 2, 0, H - 1))
        fondo = rgb[int(np.clip(y0 - 2, 0, H - 1)), int(np.clip(x0 - 2, 0, W - 1))]
        dentro = rgb[cy, cx]
        geo = [np.log1p(w) / 7, np.log1p(h) / 5, np.log(w / h) / 4, (x0 + x1) / 2 / W, (y0 + y1) / 2 / H,
               stretto.mean(), stretto.std(), largo.mean(), largo.std(), sinistra.std(),
               abs(largo[2:5].mean() - largo[8:16].mean()), abs(largo[:, 4:10].mean() - largo[:, 20:52].mean())]
        c = getattr(e, "cornice", None)
        if c:
            c0, c1, c2, c3 = c[0] - ox, c[1] - oy, c[2] - ox, c[3] - oy
            cw, chh = max(2, c2 - c0), max(2, c3 - c1)
            interno = _ritaglio(a, (c0 + 2, c1 + 2, c2 - 2, c3 - 2), (8, 32))
            destra = _ritaglio(a, (c2 - chh, c1, c2, c3), (12, 12))
            cor = [1, np.log(cw / w) / 3, np.log(chh / h) / 2, ((x0 + x1) / 2 - c0) / cw, (x0 - c0) / cw,
                   interno.mean(), interno.std(), np.median(interno), destra.std(), abs(destra.mean() - interno.mean())]
            cor += list(_hog(destra, (1, 1)))
        else:
            cor = [0] * 18
        righe.append(np.concatenate([geo, _testo(getattr(e, "testo", "")), fondo, dentro, fondo - dentro, cor,
                                     _hog(stretto, (2, 6)), _hog(largo, (3, 6)), _hog(sinistra, (2, 2))]))
    return np.asarray(righe, dtype=np.float32).reshape(len(righe), -1)


def avanti(m: dict, X: np.ndarray) -> np.ndarray:
    """Le probabilità dei ruoli per ogni riga di caratteristiche."""
    Z = (X - m["media"]) / m["scala"]
    Hh = np.maximum(0, Z @ m["W1"] + m["b1"])
    o = Hh @ m["W2"] + m["b2"]
    o -= o.max(axis=1, keepdims=True)
    p = np.exp(o)
    return p / p.sum(axis=1, keepdims=True)



def raccolta(nome: str) -> list[tuple[str, np.ndarray, list[int]]]:
    """[(gruppo, caratteristiche, ruoli)] per schermata. La revisione si calcola una volta e si
    tiene in banco/<nome>/_revisione.json (si rifà se cambia revisione.py)."""
    base = ROOT / "banco" / nome
    cache_f = base / "_revisione.json"
    versione = str(os.path.getmtime(revisione.__file__))
    cache = json.loads(cache_f.read_text(encoding="utf-8")) if cache_f.exists() else {}
    if cache.get("_versione") != versione:
        cache = {"_versione": versione}
    out = []
    for jf in sorted((base / "data").glob("*/*.json")):
        png = base / "images" / jf.parent.name / (jf.stem + ".png")
        if not png.exists():
            continue
        img = Image.open(png).convert("RGB")
        key = f"{jf.parent.name}/{jf.stem}"
        if key not in cache:
            cache[key] = [[e.testo, e.tipo, list(e.rect), list(e.cornice) if e.cornice else None]
                          for e in revisione.leggi((0, 0, img.width, img.height), img)]
        elementi = [revisione.Elemento(t, k, tuple(r), cornice=tuple(c) if c else None) for t, k, r, c in cache[key]]
        gt = [(a["bbox"], MAPPA.get(a["category"])) for a in json.loads(jf.read_text(encoding="utf-8"))]
        scelti, y = [], []
        for e in elementi:
            cx, cy = e.centro
            dentro = [(b, r) for b, r in gt if b[0] <= cx <= b[2] and b[1] <= cy <= b[3]]
            if not dentro:
                continue
            b, r = min(dentro, key=lambda d: (d[0][2] - d[0][0]) * (d[0][3] - d[0][1]))
            if r is None:
                continue  # icone, link, cursori: ruoli che il classificatore non dice
            scelti.append(e)
            y.append(ruoli.RUOLI.index(r))
        if scelti:
            out.append((f"{nome}/{jf.parent.name}", caratteristiche(img, scelti), y,
                        [r["ruolo"] for r in ruoli.regole(img, scelti)]))
    cache_f.write_text(json.dumps(cache), encoding="utf-8")
    return out


def addestra(X: np.ndarray, y: np.ndarray, nascosti: int = 96, epoche: int = 80, seme: int = 0) -> dict:
    rng = np.random.default_rng(seme)
    media, scala = X.mean(0), X.std(0) + 1e-4
    Z = (X - media) / scala
    k = len(ruoli.RUOLI)
    W1 = rng.normal(0, np.sqrt(2 / Z.shape[1]), (Z.shape[1], nascosti)).astype(np.float32)
    b1 = np.zeros(nascosti, np.float32)
    W2 = rng.normal(0, np.sqrt(1 / nascosti), (nascosti, k)).astype(np.float32)
    b2 = np.zeros(k, np.float32)
    par = [W1, b1, W2, b2]
    mom = [np.zeros_like(p) for p in par]
    vel = [np.zeros_like(p) for p in par]
    conta = np.bincount(y, minlength=k).astype(np.float32)
    peso_classe = np.where(conta > 0, len(y) / (k * np.maximum(conta, 1)), 0) ** 0.5  # bilancia a metà
    lr, l2, t = 2e-3, 1e-4, 0
    for _ in range(epoche):
        ordine = rng.permutation(len(y))
        for s in range(0, len(y), 128):
            idx = ordine[s:s + 128]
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
            g *= peso_classe[yb][:, None] / len(yb)
            gW2 = h.T @ g + l2 * W2
            gb2 = g.sum(0)
            gh = (g @ W2.T) * (h > 0)
            gW1 = zb.T @ gh + l2 * W1
            gb1 = gh.sum(0)
            t += 1
            for i, gr in enumerate((gW1, gb1, gW2, gb2)):  # Adam
                mom[i] = 0.9 * mom[i] + 0.1 * gr
                vel[i] = 0.999 * vel[i] + 0.001 * gr * gr
                par[i] -= lr * (mom[i] / (1 - 0.9 ** t)) / (np.sqrt(vel[i] / (1 - 0.999 ** t)) + 1e-8)
    return {"media": media.astype(np.float32), "scala": scala.astype(np.float32), "W1": W1, "b1": b1,
            "W2": W2, "b2": b2, "ruoli": np.array(ruoli.RUOLI)}


def misura(m: dict, X: np.ndarray, y: np.ndarray) -> dict:
    p = avanti(m, X)
    pred, conf = p.argmax(1), p.max(1)
    sicuri = conf >= SICURO
    per = {r: f"{(pred[y == i] == i).mean():.0%} ({(y == i).sum()})" for i, r in enumerate(ruoli.RUOLI) if (y == i).any()}
    curva = {s: ((conf >= s).mean(), (pred[conf >= s] == y[conf >= s]).mean() if (conf >= s).any() else 0.0)
             for s in (0.6, 0.8, 0.9, 0.95)}
    return {"curva": curva, "accuratezza": (pred == y).mean(), "copertura": sicuri.mean(),
            "precisione_sicuri": (pred[sicuri] == y[sicuri]).mean() if sicuri.any() else 0.0, "per_ruolo": per}


def misura_regole(dati) -> None:
    """Per ogni ruolo: quante volte la regola lo dice, quante di queste ha ragione (precisione), e
    quanti degli elementi con quel ruolo riconosce (copertura). Per gruppo: temi uno per uno, app."""
    gruppi = {}
    for g, _, y, rr in dati:
        k = g if g.startswith("temi/") else "app del PC"
        gruppi.setdefault(k, []).extend(zip([ruoli.RUOLI[i] for i in y], rr))
    gruppi["in tutto"] = [c for v in list(gruppi.values()) for c in v]
    for nome, coppie in gruppi.items():
        righe = []
        for ruolo in ruoli.RUOLI:
            detti = [v for v, r in coppie if r == ruolo]
            veri = [r for v, r in coppie if v == ruolo]
            if not detti and not veri:
                continue
            giusti = sum(1 for v in detti if v == ruolo)
            sbagli = Counter(v for v in detti if v != ruolo).most_common(2)
            righe.append(f"{ruolo} {giusti}/{len(detti)} giusti" + (f" ({giusti / len(detti):.0%})" if detti else "")
                         + f", copre {sum(1 for v, r in coppie if v == ruolo and r == ruolo)}/{len(veri)}"
                         + (f", sbaglia su {sbagli}" if sbagli else ""))
        print(f"\n{nome}:\n  " + "\n  ".join(righe))


def unisci(parti):
    return np.concatenate([p[1] for p in parti]), np.concatenate([np.array(p[2]) for p in parti])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--solo-misura", action="store_true")
    ap.add_argument("--regole", action="store_true", help="misura le regole fisse invece del classificatore")
    args = ap.parse_args()
    t0 = time.perf_counter()
    dati = raccolta("pc") + raccolta("temi")
    if args.regole:
        return misura_regole(dati)
    X, y = unisci(dati)
    print(f"{len(dati)} schermate, {len(y)} elementi, {X.shape[1]} caratteristiche, "
          f"{time.perf_counter() - t0:.0f}s di preparazione")
    print("ruoli:", dict(Counter(ruoli.RUOLI[i] for i in y)))
    prove = []
    for tema in ("win98", "winxp", "win7", "nudo", "terminale"):  # un tema d'epoca mai visto
        prove.append((f"tema {tema}", lambda g, t=tema: g == f"temi/{t}"))
    app = sorted({g for g, _, _ in dati if g.startswith("pc/")})
    for k in range(5):  # app del PC mai viste, a gruppi
        gruppo = set(app[k::5])
        prove.append((f"app PC gruppo {k + 1}", lambda g, s=gruppo: g in s))
    print(f"\n{'prova':22} {'accuratezza':>11} {'copertura':>10} {'giusti se sicuro':>17}  per ruolo")
    tot = Counter()
    for nome, test in prove:
        tr = [d for d in dati if not test(d[0])]
        te = [d for d in dati if test(d[0])]
        if not te:
            continue
        m = addestra(*unisci(tr))
        r = misura(m, *unisci(te))
        n = sum(len(d[2]) for d in te)
        tot["n"] += n
        tot["giusti"] += r["accuratezza"] * n
        tot["sicuri"] += r["copertura"] * n
        tot["giusti_sicuri"] += r["precisione_sicuri"] * r["copertura"] * n
        for s, (cop, prec) in r["curva"].items():
            tot[f"cop{s}"] += cop * n
            tot[f"ok{s}"] += cop * prec * n
        print(f"{nome:22} {r['accuratezza']:11.1%} {r['copertura']:10.1%} {r['precisione_sicuri']:17.1%}  "
              + ", ".join(f"{k} {v}" for k, v in r["per_ruolo"].items()))
    print(f"{'in tutto':22} {tot['giusti'] / tot['n']:11.1%} {tot['sicuri'] / tot['n']:10.1%} "
          f"{tot['giusti_sicuri'] / max(tot['sicuri'], 1):17.1%}")
    print("soglia -> copertura, giusti: " + "; ".join(
        f"{s}: {tot[f'cop{s}'] / tot['n']:.0%}, {tot[f'ok{s}'] / max(tot[f'cop{s}'], 1):.1%}" for s in (0.6, 0.8, 0.9, 0.95)))
    if not args.solo_misura:
        m = addestra(X, y)
        np.savez_compressed(FILE, **m)
        print(f"\nModello salvato in {FILE} ({FILE.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
