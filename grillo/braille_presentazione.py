# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Come un elemento va sulla barra braille: quali pezzi, in che ordine, con quali abbreviazioni.

Il lettore dà i pezzi dell'annuncio (lettore.parti: nome, ruolo, stato, posizione). Qui si decide come
scriverli, con le regole di base qui sotto e quelle dell'utente in braille.json, accanto alle
impostazioni. È la richiesta più commentata di NVDA sul braille (#7232, aperta dal 2017): scegliere
l'ordine e togliere quello che non serve.

braille.json, tutto facoltativo:

    {
      "ordine": ["nome", "ruolo", "stato", "posizione"],
      "ruoli": {"pulsante": "pls", "collegamento": "lnk"},
      "stati": {"selezionata": "⣏⣿⣹"},
      "per_ruolo": {"collegamento": {"ordine": ["ruolo", "nome"]},
                    "voce di elenco": {"ordine": ["nome", "posizione"]}},
      "app": {"excel": {"ordine": ["nome", "stato"]}}
    }

- «ordine»: i pezzi e la loro sequenza; un pezzo che manca non si mostra.
- «ruoli», «stati»: come si scrive un ruolo o uno stato. "" lo toglie. Quelli non elencati restano
  quelli di base, e quelli che non hanno un'abbreviazione restano interi.
- «per_ruolo»: un ordine diverso per un ruolo (il nome del ruolo come lo dice la voce).
- «app»: le stesse chiavi, solo per un programma (il nome dell'eseguibile senza «.exe»).

Il ruolo di un elemento senza ruolo detto (una voce di elenco, un testo) per «per_ruolo» si chiama
come lo chiama Windows, se il lettore lo sa (tipo_locale), altrimenti «elemento».
"""

import copy
import json
import logging
from pathlib import Path

log = logging.getLogger("grillo.barra")

# intestazione: della colonna, in una tabella; contesto: il titolo della finestra quando si cambia finestra.
PEZZI = ("intestazione", "nome", "ruolo", "stato", "posizione", "contesto")

# Le abbreviazioni dei ruoli che il lettore dice (lettore.RUOLI). Provvisorie: vanno scelte con chi legge il
# braille ogni giorno, e ognuno può cambiarle in braille.json.
RUOLI = {
    "pulsante": "pls", "calendario": "cal", "casella di controllo": "csl", "casella combinata": "cmb",
    "campo di testo": "cmp", "collegamento": "lnk", "immagine": "img", "elenco": "lst", "menu": "mnu",
    "barra dei menu": "bmnu", "barra di avanzamento": "avz", "pulsante di opzione": "opz",
    "barra di scorrimento": "scr", "cursore": "crs", "casella numerica": "num", "barra di stato": "bst",
    "schede": "sch", "scheda": "sch", "barra degli strumenti": "bstr", "suggerimento": "sgg", "albero": "alb",
    "gruppo": "grp", "griglia": "grg", "documento": "doc", "pulsante con menu": "plsmnu", "finestra": "fin",
    "intestazione": "int", "tabella": "tab", "barra del titolo": "btit", "interruttore": "intr",
}
# Gli stati (lettore.STATI_DETTI). Caselle e spunte con i pittogrammi di NVDA: una casella vuota, piena o a
# metà si riconosce con il dito più in fretta di una parola.
STATI = {
    "selezionata": "⣏⣿⣹", "non selezionata": "⣏⠀⣹", "selezionata in parte": "⣏⠤⣹",
    "spuntato": "⣏⣿⣹", "non spuntato": "⣏⠀⣹", "spuntato in parte": "⣏⠤⣹",
    "selezionato": "sel", "non selezionato": "nsel",
    "premuto": "prm", "non premuto": "nprm", "attivato": "on", "disattivato": "off",
    "espanso": "+", "compresso": "-", "non disponibile": "ndisp", "sola lettura": "sl", "sottomenu": "smnu",
}
BASE = {"ordine": list(PEZZI), "ruoli": RUOLI, "stati": STATI, "per_ruolo": {}, "app": {}}


def _unisci(base: dict, sopra: dict) -> dict:
    """Le regole di `sopra` su quelle di `base`: i dizionari si fondono, il resto si sostituisce."""
    out = copy.deepcopy(base)
    for k, v in (sopra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def valida(dati) -> tuple[dict, list[str]]:
    """Le regole che si possono usare e gli avvisi su quelle scartate. Un file scritto a mano può avere
    di tutto: quello che non torna si scarta con un avviso, il resto vale."""
    avvisi: list[str] = []

    def ordine(v, dove: str) -> list[str] | None:
        if not isinstance(v, list) or not all(isinstance(p, str) for p in v):
            avvisi.append(f"{dove}: «ordine» deve essere un elenco di nomi")
            return None
        ignoti = [p for p in v if p not in PEZZI]
        if ignoti:
            avvisi.append(f"{dove}: pezzi sconosciuti {ignoti} (validi: {', '.join(PEZZI)})")
        return [p for p in v if p in PEZZI]

    def testi(v, dove: str) -> dict[str, str]:
        if not isinstance(v, dict):
            avvisi.append(f"{dove}: deve essere un dizionario di testi")
            return {}
        return {str(k): v[k] for k in v if isinstance(v[k], str)}

    def regole(d, dove: str, con_app: bool) -> dict:
        if not isinstance(d, dict):
            avvisi.append(f"{dove}: deve essere un dizionario")
            return {}
        out: dict = {}
        if "ordine" in d and (o := ordine(d["ordine"], dove)) is not None:
            out["ordine"] = o
        for k in ("ruoli", "stati"):
            if k in d:
                out[k] = testi(d[k], f"{dove}.{k}")
        if "per_ruolo" in d:
            pr = d["per_ruolo"] if isinstance(d["per_ruolo"], dict) else {}
            out["per_ruolo"] = {}
            for ruolo, r in pr.items():
                if isinstance(r, dict) and "ordine" in r and (o := ordine(r["ordine"], f"{dove}.per_ruolo.{ruolo}")) is not None:
                    out["per_ruolo"][str(ruolo)] = {"ordine": o}
        if con_app and "app" in d:
            out["app"] = {str(a).lower().removesuffix(".exe"): regole(r, f"app.{a}", False)
                          for a, r in (d["app"].items() if isinstance(d["app"], dict) else ())}
        for k in d:
            if k not in ("ordine", "ruoli", "stati", "per_ruolo") + (("app",) if con_app else ()):
                avvisi.append(f"{dove}: chiave sconosciuta «{k}»")
        return out

    return regole(dati, "braille.json", True), avvisi


class Presentazione:
    def __init__(self, regole: dict | None = None):
        self.regole = _unisci(BASE, regole or {})

    @classmethod
    def da_file(cls, f: Path | None) -> "Presentazione":
        if f is None or not f.exists():
            return cls()
        try:
            dati = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            log.warning("%s illeggibile (%s): uso la presentazione di base", f.name, e)
            return cls()
        regole, avvisi = valida(dati)
        for a in avvisi:
            log.warning("%s", a)
        log.info("Presentazione braille da %s", f)
        return cls(regole)

    def servono_app(self) -> bool:
        """Ci sono regole per programma: solo allora vale la pena di chiedere il nome del programma."""
        return bool(self.regole.get("app"))

    def testo(self, parti: list[tuple[str, str]], app: str = "", tipo: str = "") -> str:
        """parti: lettore.parti; app: il programma; tipo: come Windows chiama il tipo dell'elemento
        (serve a «per_ruolo» quando il lettore non dice il ruolo, come per le voci di elenco)."""
        r = self.regole
        if app and app.lower() in r.get("app", {}):
            r = _unisci(r, r["app"][app.lower()])
        ruolo = next((t for c, t in parti if c == "ruolo"), tipo or "elemento")
        ordine = r.get("per_ruolo", {}).get(ruolo, {}).get("ordine", r["ordine"])
        out = []
        for pezzo in ordine:
            for campo, t in parti:
                if campo != pezzo or not t:
                    continue
                if campo == "ruolo":
                    t = r["ruoli"].get(t, t)
                elif campo == "stato":
                    t = r["stati"].get(t, t)
                elif campo == "posizione":
                    t = t.replace(" di ", "/")
                if t:
                    out.append(t)
        return " ".join(out)
