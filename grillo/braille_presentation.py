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

from .i18n import _, current_language, pgettext

log = logging.getLogger("grillo.barra")

# intestazione: della colonna, in una tabella; contesto: il titolo della finestra quando si cambia finestra.
PIECES = ("intestazione", "nome", "ruolo", "stato", "posizione", "contesto")

# Ruoli e stati hanno un id interno uguale per ogni lingua (il nome italiano di sempre, quello che si può
# scrivere in braille.json) e un testo detto, che cambia con la lingua. Il lettore passa il testo detto; qui
# si risale all'id e si cerca l'abbreviazione di quella lingua.
def _spoken_roles() -> dict[str, str]:
    """id del ruolo -> come lo dice il lettore (stessi testi di lettore.RUOLI e interruttore)."""
    return {"pulsante": _("button"), "calendario": _("calendar"), "casella di controllo": _("check box"),
            "casella combinata": _("combo box"), "campo di testo": _("edit"), "collegamento": _("link"),
            "immagine": _("image"), "elenco": _("list"), "menu": _("menu"), "barra dei menu": _("menu bar"),
            "barra di avanzamento": _("progress bar"), "pulsante di opzione": _("radio button"),
            "barra di scorrimento": _("scroll bar"), "cursore": _("slider"), "casella numerica": _("spin box"),
            "barra di stato": _("status bar"), "schede": _("tab control"), "scheda": _("tab"),
            "barra degli strumenti": _("tool bar"), "suggerimento": _("tool tip"), "albero": _("tree view"),
            "gruppo": _("group"), "griglia": _("grid"), "documento": _("document"),
            "pulsante con menu": _("menu button"), "finestra": _("window"), "intestazione": _("header"),
            "tabella": _("table"), "barra del titolo": _("title bar"), "interruttore": _("switch")}


def _spoken_states() -> dict[str, str]:
    """id dello stato -> come lo dice il lettore (lettore.stati)."""
    return {"selezionata": _("checked"), "non selezionata": _("not checked"),
            "selezionata in parte": _("half checked"), "spuntato": pgettext("item with a check box", "checked"), "non spuntato": pgettext("item with a check box", "not checked"),
            "spuntato in parte": pgettext("item with a check box", "half checked"), "selezionato": _("selected"),
            "non selezionato": _("not selected"), "premuto": _("pressed"), "non premuto": _("not pressed"),
            "attivato": pgettext("switch", "on"), "disattivato": pgettext("switch", "off"), "espanso": _("expanded"),
            "compresso": _("collapsed"), "non disponibile": _("unavailable"), "sola lettura": _("read only"),
            "sottomenu": _("submenu")}


# Le abbreviazioni per lingua, per id. Provvisorie: vanno scelte con chi legge il braille ogni giorno, e
# ognuno può cambiarle in braille.json. Caselle e spunte con i pittogrammi di NVDA in italiano; in inglese
# le sigle di NVDA.
ABBREVIATED_ROLES = {
    "it": {
        "pulsante": "pls", "calendario": "cal", "casella di controllo": "csl", "casella combinata": "cmb",
        "campo di testo": "cmp", "collegamento": "lnk", "immagine": "img", "elenco": "lst", "menu": "mnu",
        "barra dei menu": "bmnu", "barra di avanzamento": "avz", "pulsante di opzione": "opz",
        "barra di scorrimento": "scr", "cursore": "crs", "casella numerica": "num", "barra di stato": "bst",
        "schede": "sch", "scheda": "sch", "barra degli strumenti": "bstr", "suggerimento": "sgg",
        "albero": "alb", "gruppo": "grp", "griglia": "grg", "documento": "doc", "pulsante con menu": "plsmnu",
        "finestra": "fin", "intestazione": "int", "tabella": "tab", "barra del titolo": "btit",
        "interruttore": "intr",
    },
    "en": {
        "pulsante": "btn", "calendario": "cal", "casella di controllo": "chk", "casella combinata": "cbo",
        "campo di testo": "edt", "collegamento": "lnk", "immagine": "img", "elenco": "lst", "menu": "mnu",
        "barra dei menu": "mnubar", "barra di avanzamento": "prgbar", "pulsante di opzione": "rbtn",
        "barra di scorrimento": "scrbar", "cursore": "sld", "casella numerica": "spn",
        "barra di stato": "stbar", "schede": "tabctl", "scheda": "tab", "barra degli strumenti": "tlbar",
        "suggerimento": "tip", "albero": "tree", "gruppo": "grp", "griglia": "grd", "documento": "doc",
        "pulsante con menu": "mnubtn", "finestra": "wnd", "intestazione": "hdr", "tabella": "tbl",
        "barra del titolo": "ttlbar", "interruttore": "sw",
    },
}
ABBREVIATED_STATES = {
    "it": {
        "selezionata": "⣏⣿⣹", "non selezionata": "⣏⠀⣹", "selezionata in parte": "⣏⠤⣹",
        "spuntato": "⣏⣿⣹", "non spuntato": "⣏⠀⣹", "spuntato in parte": "⣏⠤⣹",
        "selezionato": "sel", "non selezionato": "nsel",
        "premuto": "prm", "non premuto": "nprm", "attivato": "on", "disattivato": "off",
        "espanso": "+", "compresso": "-", "non disponibile": "ndisp", "sola lettura": "sl", "sottomenu": "smnu",
    },
    "en": {
        "selezionata": "(x)", "non selezionata": "( )", "selezionata in parte": "(-)",
        "spuntato": "(x)", "non spuntato": "( )", "spuntato in parte": "(-)",
        "selezionato": "sel", "non selezionato": "nsel",
        "premuto": "prs", "non premuto": "nprs", "attivato": "on", "disattivato": "off",
        "espanso": "+", "compresso": "-", "non disponibile": "unav", "sola lettura": "ro", "sottomenu": "submnu",
    },
}
# Come il lettore scrive «3 di 7» (_("{position} of {total}")) e come si abbrevia sulla barra.
SPOKEN_POSITION = {"it": " di ", "en": " of "}
_inverses: dict[str, tuple[dict[str, list[str]], dict[str, list[str]]]] = {}


def _inverse() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(testo detto -> id dei ruoli, testo detto -> id degli stati) nella lingua di Grillo. Più id possono
    avere lo stesso testo detto (in inglese «checked» è sia di una casella sia di una voce con la sua casella)."""
    language = current_language()
    if language not in _inverses:
        inverses: tuple[dict[str, list[str]], dict[str, list[str]]] = ({}, {})
        for spokens, inverse in ((_spoken_roles(), inverses[0]), (_spoken_states(), inverses[1])):
            for i, t in spokens.items():
                inverse.setdefault(t, []).append(i)
        _inverses[language] = inverses
    return _inverses[language]


def _language() -> str:
    return current_language() if current_language() in ABBREVIATED_ROLES else "en"


def _abbreviate(t: str, user: dict, base: dict, inverse: dict) -> str:
    """Il testo detto -> la sua abbreviazione: prima la regola dell'utente (per testo detto o per uno degli id
    che si dicono così), poi quella di base per l'id; un testo che non è un ruolo o uno stato noto resta com'è."""
    if t in user:
        return user[t]
    ids = inverse.get(t)
    if not ids:
        return t
    for i in ids:
        if i in user:
            return user[i]
    return base.get(ids[0], t)


BASE = {"ordine": list(PIECES), "ruoli": {}, "stati": {}, "per_ruolo": {}, "app": {}}


def _merge(base: dict, above: dict) -> dict:
    """Le regole di `sopra` su quelle di `base`: i dizionari si fondono, il resto si sostituisce."""
    out = copy.deepcopy(base)
    for k, v in (above or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def validate(data) -> tuple[dict, list[str]]:
    """Le regole che si possono usare e gli avvisi su quelle scartate. Un file scritto a mano può avere
    di tutto: quello che non torna si scarta con un avviso, il resto vale."""
    warnings: list[str] = []

    def order(v, where: str) -> list[str] | None:
        if not isinstance(v, list) or not all(isinstance(p, str) for p in v):
            warnings.append(f"{where}: \"ordine\" must be a list of names")
            return None
        unknown_pieces = [p for p in v if p not in PIECES]
        if unknown_pieces:
            warnings.append(f"{where}: unknown parts {unknown_pieces} (valid: {', '.join(PIECES)})")
        return [p for p in v if p in PIECES]

    def texts(v, where: str) -> dict[str, str]:
        if not isinstance(v, dict):
            warnings.append(f"{where}: must be a dictionary of texts")
            return {}
        return {str(k): v[k] for k in v if isinstance(v[k], str)}

    def rules(d, where: str, with_app: bool) -> dict:
        if not isinstance(d, dict):
            warnings.append(f"{where}: must be a dictionary")
            return {}
        out: dict = {}
        if "ordine" in d and (o := order(d["ordine"], where)) is not None:
            out["ordine"] = o
        for k in ("ruoli", "stati"):
            if k in d:
                out[k] = texts(d[k], f"{where}.{k}")
        if "per_ruolo" in d:
            pr = d["per_ruolo"] if isinstance(d["per_ruolo"], dict) else {}
            out["per_ruolo"] = {}
            for role, r in pr.items():
                if isinstance(r, dict) and "ordine" in r and (o := order(r["ordine"], f"{where}.per_ruolo.{role}")) is not None:
                    out["per_ruolo"][str(role)] = {"ordine": o}
        if with_app and "app" in d:
            out["app"] = {str(a).lower().removesuffix(".exe"): rules(r, f"app.{a}", False)
                          for a, r in (d["app"].items() if isinstance(d["app"], dict) else ())}
        for k in d:
            if k not in ("ordine", "ruoli", "stati", "per_ruolo") + (("app",) if with_app else ()):
                warnings.append(f"{where}: unknown key \"{k}\"")
        return out

    return rules(data, "braille.json", True), warnings


class Presentation:
    def __init__(self, rules: dict | None = None):
        self.rules = _merge(BASE, rules or {})

    @classmethod
    def from_file(cls, f: Path | None) -> "Presentation":
        if f is None or not f.exists():
            return cls()
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as e:
            log.warning("%s unreadable (%s): using the default presentation", f.name, e)
            return cls()
        rules, warnings = validate(data)
        for a in warnings:
            log.warning("%s", a)
        log.info("Braille presentation from %s", f)
        return cls(rules)

    def need_app(self) -> bool:
        """Ci sono regole per programma: solo allora vale la pena di chiedere il nome del programma."""
        return bool(self.rules.get("app"))

    def text(self, parts: list[tuple[str, str]], app: str = "", kind: str = "") -> str:
        """parti: lettore.parti; app: il programma; tipo: come Windows chiama il tipo dell'elemento
        (serve a «per_ruolo» quando il lettore non dice il ruolo, come per le voci di elenco)."""
        r = self.rules
        if app and app.lower() in r.get("app", {}):
            r = _merge(r, r["app"][app.lower()])
        roles_inv, states_inv = _inverse()
        language = _language()
        role = next((t for c, t in parts if c == "ruolo"), kind or "elemento")
        per_role = r.get("per_ruolo", {})
        rule = per_role.get(role) or next((per_role[i] for i in roles_inv.get(role, []) if i in per_role), {})
        order = rule.get("ordine", r["ordine"])
        out = []
        for chunk in order:
            for field, t in parts:
                if field != chunk or not t:
                    continue
                if field == "ruolo":
                    t = _abbreviate(t, r["ruoli"], ABBREVIATED_ROLES[language], roles_inv)
                elif field == "stato":
                    t = _abbreviate(t, r["stati"], ABBREVIATED_STATES[language], states_inv)
                elif field == "posizione":
                    t = t.replace(SPOKEN_POSITION[language], "/")
                if t:
                    out.append(t)
        return " ".join(out)
