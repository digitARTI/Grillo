# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Come un elemento va sulla barra braille: quali pezzi, in che ordine, con quali abbreviazioni.

Il lettore dà i pezzi dell'annuncio (lettore.parti: nome, ruolo, stato, posizione). Qui si decide come
scriverli, con le regole di base qui sotto e quelle dell'utente in braille.json, accanto alle
impostazioni. È la richiesta più commentata di NVDA sul braille (#7232, aperta dal 2017): scegliere
l'ordine e togliere quello che non serve.

braille.json, tutto facoltativo:

    {
      "order": ["name", "role", "state", "position"],
      "roles": {"button": "pls", "link": "lnk"},
      "states": {"checked": "⣏⣿⣹"},
      "per_role": {"link": {"order": ["role", "name"]},
                   "voce di elenco": {"order": ["name", "position"]}},
      "app": {"excel": {"order": ["name", "state"]}}
    }

- «order»: i pezzi (header, name, role, state, position, context) e la loro sequenza; un pezzo che manca
  non si mostra.
- «roles», «states»: come si scrive un ruolo o uno stato, per id (ROLE_ALIASES, STATE_ALIASES: gli id
  inglesi e quelli italiani della 0.1.x) o per testo detto. "" lo toglie. Quelli non elencati restano
  quelli di base, e quelli che non hanno un'abbreviazione restano interi.
- «per_role»: un ordine diverso per un ruolo (l'id, o il nome del ruolo come lo dice la voce).
- «app»: le stesse chiavi, solo per un programma (il nome dell'eseguibile senza «.exe»).

I nomi italiani della 0.1.x («ordine», «ruoli», «stati», «per_ruolo», «nome», «ruolo», «pulsante»,
«selezionata»...) valgono ancora, per sempre: il file si scrive a mano e non si migra.

Il ruolo di un elemento senza ruolo detto (una voce di elenco, un testo) per «per_role» si chiama
come lo chiama Windows, se il lettore lo sa (tipo_locale), altrimenti «element».
"""

import copy
import json
import logging
from pathlib import Path

from .i18n import _, current_language, pgettext

log = logging.getLogger("grillo.barra")

# header: della colonna, in una tabella; context: il titolo della finestra quando si cambia finestra.
PIECES = ("header", "name", "role", "state", "position", "context")

# braille.json is written by hand: the Italian names of Grillo 0.1.x are accepted forever, and mean the same
# as the English ones (docs/compat-contracts.md, 9.4 and decision 4). The reader still names the parts in
# Italian («nome», «ruolo»...): text() reads them with the same table.
SECTION_ALIASES = {"ordine": "order", "ruoli": "roles", "stati": "states", "per_ruolo": "per_role"}
PIECE_ALIASES = {"intestazione": "header", "nome": "name", "ruolo": "role", "stato": "state", "posizione": "position",
                 "contesto": "context"}
ROLE_ALIASES = {"pulsante": "button", "calendario": "calendar", "casella di controllo": "check box",
                "casella combinata": "combo box", "campo di testo": "edit", "collegamento": "link",
                "immagine": "image", "elenco": "list", "barra dei menu": "menu bar",
                "barra di avanzamento": "progress bar", "pulsante di opzione": "radio button",
                "barra di scorrimento": "scroll bar", "cursore": "slider", "casella numerica": "spin box",
                "barra di stato": "status bar", "schede": "tab control", "scheda": "tab",
                "barra degli strumenti": "tool bar", "suggerimento": "tool tip", "albero": "tree view",
                "gruppo": "group", "griglia": "grid", "documento": "document",
                "pulsante con menu": "menu button", "finestra": "window", "intestazione": "header",
                "tabella": "table", "barra del titolo": "title bar", "interruttore": "switch",
                "elemento": "element"}
STATE_ALIASES = {"selezionata": "checked", "non selezionata": "not checked",
                 "selezionata in parte": "half checked", "spuntato": "ticked", "non spuntato": "not ticked",
                 "spuntato in parte": "half ticked", "selezionato": "selected",
                 "non selezionato": "not selected", "premuto": "pressed", "non premuto": "not pressed",
                 "attivato": "on", "disattivato": "off", "espanso": "expanded", "compresso": "collapsed",
                 "non disponibile": "unavailable", "sola lettura": "read only", "sottomenu": "submenu"}

# Ruoli e stati hanno un id interno uguale per ogni lingua (in inglese; in braille.json valgono anche gli id
# italiani della 0.1.x) e un testo detto, che cambia con la lingua. Il lettore passa il testo detto; qui
# si risale all'id e si cerca l'abbreviazione di quella lingua.
def _spoken_roles() -> dict[str, str]:
    """id del ruolo -> come lo dice il lettore (stessi testi di lettore.RUOLI e interruttore)."""
    return {"button": _("button"), "calendar": _("calendar"), "check box": _("check box"),
            "combo box": _("combo box"), "edit": _("edit"), "link": _("link"),
            "image": _("image"), "list": _("list"), "menu": _("menu"), "menu bar": _("menu bar"),
            "progress bar": _("progress bar"), "radio button": _("radio button"),
            "scroll bar": _("scroll bar"), "slider": _("slider"), "spin box": _("spin box"),
            "status bar": _("status bar"), "tab control": _("tab control"), "tab": _("tab"),
            "tool bar": _("tool bar"), "tool tip": _("tool tip"), "tree view": _("tree view"),
            "group": _("group"), "grid": _("grid"), "document": _("document"),
            "menu button": _("menu button"), "window": _("window"), "header": _("header"),
            "table": _("table"), "title bar": _("title bar"), "switch": _("switch")}


def _spoken_states() -> dict[str, str]:
    """id dello stato -> come lo dice il lettore (lettore.stati)."""
    return {"checked": _("checked"), "not checked": _("not checked"),
            "half checked": _("half checked"), "ticked": pgettext("item with a check box", "checked"),
            "not ticked": pgettext("item with a check box", "not checked"),
            "half ticked": pgettext("item with a check box", "half checked"), "selected": _("selected"),
            "not selected": _("not selected"), "pressed": _("pressed"), "not pressed": _("not pressed"),
            "on": pgettext("switch", "on"), "off": pgettext("switch", "off"), "expanded": _("expanded"),
            "collapsed": _("collapsed"), "unavailable": _("unavailable"), "read only": _("read only"),
            "submenu": _("submenu")}


# Le abbreviazioni per lingua, per id. Provvisorie: vanno scelte con chi legge il braille ogni giorno, e
# ognuno può cambiarle in braille.json. Caselle e spunte con i pittogrammi di NVDA in italiano; in inglese
# le sigle di NVDA.
ABBREVIATED_ROLES = {
    "it": {
        "button": "pls", "calendar": "cal", "check box": "csl", "combo box": "cmb",
        "edit": "cmp", "link": "lnk", "image": "img", "list": "lst", "menu": "mnu",
        "menu bar": "bmnu", "progress bar": "avz", "radio button": "opz",
        "scroll bar": "scr", "slider": "crs", "spin box": "num", "status bar": "bst",
        "tab control": "sch", "tab": "sch", "tool bar": "bstr", "tool tip": "sgg",
        "tree view": "alb", "group": "grp", "grid": "grg", "document": "doc", "menu button": "plsmnu",
        "window": "fin", "header": "int", "table": "tab", "title bar": "btit",
        "switch": "intr",
    },
    "en": {
        "button": "btn", "calendar": "cal", "check box": "chk", "combo box": "cbo",
        "edit": "edt", "link": "lnk", "image": "img", "list": "lst", "menu": "mnu",
        "menu bar": "mnubar", "progress bar": "prgbar", "radio button": "rbtn",
        "scroll bar": "scrbar", "slider": "sld", "spin box": "spn",
        "status bar": "stbar", "tab control": "tabctl", "tab": "tab", "tool bar": "tlbar",
        "tool tip": "tip", "tree view": "tree", "group": "grp", "grid": "grd", "document": "doc",
        "menu button": "mnubtn", "window": "wnd", "header": "hdr", "table": "tbl",
        "title bar": "ttlbar", "switch": "sw",
    },
}
ABBREVIATED_STATES = {
    "it": {
        "checked": "⣏⣿⣹", "not checked": "⣏⠀⣹", "half checked": "⣏⠤⣹",
        "ticked": "⣏⣿⣹", "not ticked": "⣏⠀⣹", "half ticked": "⣏⠤⣹",
        "selected": "sel", "not selected": "nsel",
        "pressed": "prm", "not pressed": "nprm", "on": "on", "off": "off",
        "expanded": "+", "collapsed": "-", "unavailable": "ndisp", "read only": "sl", "submenu": "smnu",
    },
    "en": {
        "checked": "(x)", "not checked": "( )", "half checked": "(-)",
        "ticked": "(x)", "not ticked": "( )", "half ticked": "(-)",
        "selected": "sel", "not selected": "nsel",
        "pressed": "prs", "not pressed": "nprs", "on": "on", "off": "off",
        "expanded": "+", "collapsed": "-", "unavailable": "unav", "read only": "ro", "submenu": "submnu",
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


BASE = {"order": list(PIECES), "roles": {}, "states": {}, "per_role": {}, "app": {}}


def _merge(base: dict, above: dict) -> dict:
    """Le regole di `sopra` su quelle di `base`: i dizionari si fondono, il resto si sostituisce."""
    out = copy.deepcopy(base)
    for k, v in (above or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        else:
            out[k] = v
    return out


def _english(d: dict) -> dict:
    """The sections of one level of rules with their English names. With both names, the English one wins
    (dictionaries are merged, the English keys winning)."""
    out = {k: v for k, v in d.items() if k not in SECTION_ALIASES}
    for old, new in SECTION_ALIASES.items():
        if old not in d:
            continue
        if new not in d:
            out[new] = d[old]
        elif isinstance(d[old], dict) and isinstance(d[new], dict):
            out[new] = {**d[old], **d[new]}
    return out


def _ids(texts: dict, aliases: dict) -> dict:
    """Role or state rules keyed by English id: an Italian id of 0.1.x becomes the English one, which wins."""
    out = {aliases[k]: v for k, v in texts.items() if k in aliases and aliases[k] not in texts}
    out.update({k: v for k, v in texts.items() if k not in aliases})
    return out


def validate(data) -> tuple[dict, list[str]]:
    """Le regole che si possono usare e gli avvisi su quelle scartate. Un file scritto a mano può avere
    di tutto: quello che non torna si scarta con un avviso, il resto vale."""
    warnings: list[str] = []

    def order(v, where: str) -> list[str] | None:
        if not isinstance(v, list) or not all(isinstance(p, str) for p in v):
            warnings.append(f"{where}: \"order\" must be a list of names")
            return None
        v = [PIECE_ALIASES.get(p, p) for p in v]
        unknown_pieces = [p for p in v if p not in PIECES]
        if unknown_pieces:
            warnings.append(f"{where}: unknown parts {unknown_pieces} (valid: {', '.join(PIECES)})")
        return [p for p in v if p in PIECES]

    def texts(v, where: str, aliases: dict) -> dict[str, str]:
        if not isinstance(v, dict):
            warnings.append(f"{where}: must be a dictionary of texts")
            return {}
        return _ids({str(k): v[k] for k in v if isinstance(v[k], str)}, aliases)

    def rules(d, where: str, with_app: bool) -> dict:
        if not isinstance(d, dict):
            warnings.append(f"{where}: must be a dictionary")
            return {}
        d = _english(d)
        out: dict = {}
        if "order" in d and (o := order(d["order"], where)) is not None:
            out["order"] = o
        for k, aliases in (("roles", ROLE_ALIASES), ("states", STATE_ALIASES)):
            if k in d:
                out[k] = texts(d[k], f"{where}.{k}", aliases)
        if "per_role" in d:
            pr = d["per_role"] if isinstance(d["per_role"], dict) else {}
            out["per_role"] = {}
            for role, r in pr.items():
                r = _english(r) if isinstance(r, dict) else r
                if isinstance(r, dict) and "order" in r and (o := order(r["order"], f"{where}.per_role.{role}")) is not None:
                    out["per_role"][str(role)] = {"order": o}
            out["per_role"] = _ids(out["per_role"], ROLE_ALIASES)
        if with_app and "app" in d:
            out["app"] = {str(a).lower().removesuffix(".exe"): rules(r, f"app.{a}", False)
                          for a, r in (d["app"].items() if isinstance(d["app"], dict) else ())}
        for k in d:
            if k not in ("order", "roles", "states", "per_role") + (("app",) if with_app else ()):
                warnings.append(f"{where}: unknown key \"{k}\"")
        return out

    return rules(data, "braille.json", True), warnings


class Presentation:
    def __init__(self, rules: dict | None = None):
        """rules: as validate() returns them; Italian names of 0.1.x are accepted here too."""
        self.rules = _merge(BASE, validate(rules)[0] if rules else {})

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
        """parti: lettore.parti (field names in Italian or English); app: il programma; tipo: come Windows
        chiama il tipo dell'elemento (serve a «per_role» quando il lettore non dice il ruolo, come per le voci
        di elenco)."""
        parts = [(PIECE_ALIASES.get(field, field), t) for field, t in parts]
        r = self.rules
        if app and app.lower() in r.get("app", {}):
            r = _merge(r, r["app"][app.lower()])
        roles_inv, states_inv = _inverse()
        language = _language()
        role = next((t for c, t in parts if c == "role"), kind or "element")
        per_role = r.get("per_role", {})
        rule = per_role.get(role) or next((per_role[i] for i in roles_inv.get(role, []) if i in per_role), {})
        order = rule.get("order", r["order"])
        out = []
        for chunk in order:
            for field, t in parts:
                if field != chunk or not t:
                    continue
                if field == "role":
                    t = _abbreviate(t, r["roles"], ABBREVIATED_ROLES[language], roles_inv)
                elif field == "state":
                    t = _abbreviate(t, r["states"], ABBREVIATED_STATES[language], states_inv)
                elif field == "position":
                    t = t.replace(SPOKEN_POSITION[language], "/")
                if t:
                    out.append(t)
        return " ".join(out)
