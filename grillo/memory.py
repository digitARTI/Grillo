# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Mappa delle app: le schermate che Grillo ha già visto, cosa è successo quando ci ha
agito e le note che ha preso. È un indizio per orientarsi (dove sono, cosa ha funzionato
le altre volte), non una mappa da seguire alla cieca: l'Effetto verifica sempre.

Una schermata si riconosce dai suoi elementi stabili (pulsanti, schede, menu, campi,
titolo della finestra) e non dai dati (mail, righe, numeri): ogni visita conta quali
elementi ci sono, e quelli presenti in almeno metà delle visite ne formano il nucleo.
Le visite si contano solo quando Grillo agisce (record) o prende nota, non quando
descrive dove si trova.

Si salva in memoria/<app>.json, solo sul PC. Dei testi scritti e dei campi compilati
non resta niente: solo che cosa è stato fatto e che effetto ha avuto.
"""

import json
import logging
import re
import threading
import time
from pathlib import Path

from .config import ROOT

log = logging.getLogger("grillo.memory")

DIR = ROOT / "memoria"
SAME_SCREEN = 0.55   # quota minima del nucleo di una schermata che deve esserci per riconoscerla
CORE = 0.5           # un elemento fa parte del nucleo se c'è in almeno metà delle visite
OTHER_TITLE = 0.7    # con un titolo diverso la somiglianza conta meno
MAX_SCREENS = 80     # schermate per app
MAX_ELEMENTS = 300   # elementi ricordati per schermata
MAX_TRANSITIONS = 400
MAX_NOTES = 25

# Tipi di elemento che descrivono la struttura di una schermata. "voce" e "riga" no:
# sono quasi sempre dati (mail, chat, righe di tabella) e cambiano di continuo.
_STRUCTURAL = {"pulsante", "scheda", "voce di menu", "link", "campo di testo", "casella",
               "menu a tendina", "opzione", "scritta"}
# I comandi della cornice di ogni finestra.
_CHROME = {"riduci a icona", "ingrandisci", "ripristina", "ripristina giù", "chiudi", "sistema",
           "minimize", "maximize", "restore", "restore down", "close", "system"}


def _norm(text: str) -> str:
    """Minuscolo, senza cifre e punteggiatura: «Posta in arrivo 12» e «Posta in arrivo 3» coincidono."""
    return re.sub(r"\s+", " ", re.sub(r"[\d\W_]+", " ", text.lower())).strip()


def screen_title(title: str) -> str:
    """La parte del titolo che dice la schermata: «Posta in arrivo - Mario - Outlook» → «posta in arrivo»."""
    return _norm(re.split(r" - | \| | — ", title)[0])


def features(snap) -> set[str]:
    title = screen_title(snap.title)
    out = {"titolo:" + title}
    for c in snap.controls:
        if c.kind not in _STRUCTURAL:
            continue
        name = _norm(c.name)
        if name in _CHROME or name == title:
            continue  # ci sono in ogni finestra: non dicono quale schermata è
        # Le scritte lette con l'OCR lunghe sono quasi sempre dati (descrizioni, righe).
        words, chars = (4, 30) if c.kind == "scritta" else (5, 40)
        if name and len(name) <= chars and len(name.split()) <= words:
            out.add(f"{c.kind}:{name}")
    return out


def private(text: str) -> str:
    """Toglie i contenuti dei campi («active field: ... containing «...»», screen._focused) prima di salvarli."""
    return re.sub(r" containing «.*?»(?=\s|$)", "", text)


class Mappa:
    def __init__(self, folder: Path | None = DIR):
        self._dir = folder  # None: solo in memoria (banco di prova)
        self._apps: dict[str, dict] = {}
        self._lock = threading.RLock()

    # --- archivio ---------------------------------------------------------------------

    def _app(self, app: str) -> dict:
        if app not in self._apps:
            data = None
            path = self._path(app)
            if path and path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except ValueError:
                    log.warning("Mappa di %s illeggibile, ricomincio", app)
            self._apps[app] = data or {"app": app, "schermate": {}, "transizioni": [], "note": [], "prossima": 1}
        return self._apps[app]

    def _path(self, app: str) -> Path | None:
        return self._dir / (re.sub(r"[^\w.-]+", "_", app) + ".json") if self._dir else None

    def _save(self, app: str) -> None:
        path = self._path(app)
        if not path:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._apps[app], ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)

    # --- riconoscere ------------------------------------------------------------------

    @staticmethod
    def _core(s: dict) -> set[str]:
        return {e for e, n in s["elementi"].items() if n >= CORE * s["visite"]}

    def _match(self, data: dict, feats: set[str], title: str) -> tuple[str | None, float]:
        """La schermata di cui c'è la quota più grande del nucleo. Conta solo quanto del nucleo
        si ritrova, non i dati in più che la lettura di oggi ha e le altre no."""
        best, score = None, 0.0
        for sid, s in data["schermate"].items():
            core = self._core(s)
            if not core:
                continue
            sim = len(feats & core) / len(core)
            if s["titolo"] != title:
                sim *= OTHER_TITLE
            if sim > score:
                best, score = sid, sim
        return (best, score) if score >= SAME_SCREEN else (None, score)

    def recognize(self, snap) -> tuple[str, str | None]:
        """(app, schermata) senza cambiare la mappa; schermata None se è nuova."""
        with self._lock:
            data = self._app(snap.app or "sconosciuta")
            sid, _ = self._match(data, features(snap), screen_title(snap.title))
            return data["app"], sid

    def visit(self, snap, save: bool = True) -> tuple[str, str, bool]:
        """Riconosce la schermata (o la aggiunge) e ne aggiorna gli elementi. (app, schermata, nuova)."""
        with self._lock:
            app = snap.app or "sconosciuta"
            data = self._app(app)
            feats, title = features(snap), screen_title(snap.title)
            sid, _ = self._match(data, feats, title)
            new = sid is None
            now = time.time()
            if new:
                self._forget_screens(data)  # prima di aggiungere: la nuova non deve essere la scartata
                sid = f"s{data['prossima']}"
                data["prossima"] += 1
                data["schermate"][sid] = {"nome": self._name(data, snap, title or app), "titolo": title,
                                          "visite": 0, "elementi": {}, "creata": now}
            s = data["schermate"][sid]
            s["visite"] += 1
            s["visto"] = now
            for f in feats:
                s["elementi"][f] = s["elementi"].get(f, 0) + 1
            if len(s["elementi"]) > MAX_ELEMENTS:
                # Tiene quelli di questa visita e, degli altri, i più frequenti: così gli elementi
                # nuovi di un'app che cambia entrano e i dati vecchi escono.
                others = sorted((kv for kv in s["elementi"].items() if kv[0] not in feats), key=lambda kv: -kv[1])
                keep = max(0, MAX_ELEMENTS - len(feats))
                s["elementi"] = {**dict(others[:keep]), **{f: s["elementi"][f] for f in feats}}
            if save:
                self._save(app)
            return app, sid, new

    def _name(self, data: dict, snap, title: str) -> str:
        """Il titolo; se un'altra schermata ha lo stesso titolo (app remote, app a pagina unica)
        ci aggiunge l'elemento più in alto che c'è solo in questa, di solito l'intestazione:
        «gestionale · elenco ticket»."""
        twins = [s for s in data["schermate"].values() if s["titolo"] == title]
        if not twins:
            return title
        own = features(snap) - set().union(*(self._core(s) for s in twins))
        for c in sorted(snap.controls, key=lambda c: (c.rect[1], c.rect[0])):
            name = _norm(c.name)
            if f"{c.kind}:{name}" in own and len(name) >= 4:
                return f"{title} · {name}"
        return f"{title} ({len(twins) + 1})"

    def _forget_screens(self, data: dict) -> None:
        """Se l'app ha già troppe schermate, dimentica la meno visitata e più vecchia."""
        while len(data["schermate"]) >= MAX_SCREENS:
            oldest = min(data["schermate"],
                         key=lambda k: (data["schermate"][k]["visite"], data["schermate"][k].get("visto", 0)))
            del data["schermate"][oldest]
            data["transizioni"] = [t for t in data["transizioni"] if oldest not in (t["da"], t["a"])]

    # --- ricordare ----------------------------------------------------------------------

    def record(self, before, after, action: str, outcome: str, effect: str) -> None:
        """Una transizione: da quella schermata, quell'azione, ha portato lì con quell'esito."""
        with self._lock:
            app, src, _ = self.visit(before, save=False)
            # Un solo salvataggio per azione: l'app di partenza qui sotto, quella d'arrivo solo se è un'altra.
            app2, dst, _ = self.visit(after, save=(after.app or "sconosciuta") != app)
            data = self._app(app)
            to = dst if app2 == app else f"{app2}/{dst}"
            action, now = private(action)[:120], time.time()
            t = next((t for t in data["transizioni"] if t["da"] == src and t["azione"] == action), None)
            if not t:
                if len(data["transizioni"]) >= MAX_TRANSITIONS:  # via la meno usata e più vecchia
                    data["transizioni"].remove(min(data["transizioni"], key=lambda t: (t["volte"], t.get("visto", 0))))
                t = {"da": src, "azione": action, "esiti": {}, "volte": 0, "creata": now}
                data["transizioni"].append(t)
            t.update(a=to, effetto=private(effect)[:200], visto=now)
            t["volte"] += 1
            t["esiti"][outcome] = t["esiti"].get(outcome, 0) + 1
            self._save(app)

    def note(self, snap, text: str) -> str:
        with self._lock:
            app, sid, _ = self.visit(snap)
            data = self._app(app)
            data["note"] = [n for n in data["note"] if n["testo"].lower() != text.strip().lower()]
            data["note"].append({"testo": text.strip()[:300], "schermata": sid, "quando": time.time()})
            del data["note"][:-MAX_NOTES]
            self._save(app)
            return app

    # --- raccontare -----------------------------------------------------------------------

    def _screen_name(self, ref: str, app: str) -> str:
        other, _, sid = ref.rpartition("/")
        data = self._app(other or app)
        s = data["schermate"].get(sid)
        name = f"«{s['nome']}»" if s else "a forgotten screen"
        return f"{name} of {other}" if other else name

    def describe(self, snap, since: float = 0.0) -> str:
        """Per il prompt: dove si trova Grillo e cosa sa di questa schermata e di questa app.
        since: inizio della richiesta in corso (time.time()); quello che è successo dopo non è
        «le altre volte» ma quello che Grillo ha appena fatto, e lo racconta già il diario.
        Non conta come visita."""
        with self._lock:
            app, sid = self.recognize(snap)
            data = self._app(app)
            s = data["schermate"].get(sid) if sid else None
            if not s or s.get("creata", 0) >= since:
                where = f"«{s['nome']}»" if s else f"«{screen_title(snap.title) or snap.title}»"
                out = [f"Where you are: {where} in the app {app} (a screen new to you)."]
            else:
                out = [f"Where you are: «{s['nome']}» in the app {app} (you already know it)."]
                moves = sorted((t for t in data["transizioni"] if t["da"] == sid and t.get("creata", 0) < since),
                               key=lambda t: -t["volte"])[:8]
                if moves:
                    out.append("The other times, from here:")
                    for t in moves:
                        where = "stayed here" if t["a"] == sid else "went to " + self._screen_name(t["a"], app)
                        outcomes = ", ".join(f"{k} {v}" for k, v in t["esiti"].items())
                        effect = f": {t['effetto'][:120]}" if t.get("effetto") else ""
                        out.append(f"- {t['azione']} → {where}{effect} ({outcomes})")
            notes = sorted(data["note"], key=lambda n: (n["schermata"] != sid, -n["quando"]))[:6]
            if notes:
                out.append(f"Your notes on {app}:")
                out += [f"- {n['testo']}" for n in notes]
            return "\n".join(out)


MAPPA = Mappa()
