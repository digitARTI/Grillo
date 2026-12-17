# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""How an element goes on the braille bar: which parts, in what order, with which abbreviations.

The reader gives the parts of the announcement (reader.parts: name, role, state, position). Here we decide how to
write them, with the base rules below and the user's in braille.json, next to the
settings. It is NVDA's most commented braille request (#7232, open since 2017): choosing the
order and removing what is not needed.

braille.json, all optional:

    {
      "order": ["name", "role", "state", "position"],
      "roles": {"button": "pls", "link": "lnk"},
      "states": {"checked": "⣏⣿⣹"},
      "per_role": {"link": {"order": ["role", "name"]},
                   "voce di elenco": {"order": ["name", "position"]}},
      "app": {"excel": {"order": ["name", "state"]}}
    }

- "order": the parts (header, name, role, state, position, context) and their sequence; a part that is
  missing is not shown.
- "roles", "states": how a role or state is written, by id (ROLE_ALIASES, STATE_ALIASES: the English
  ids and the Italian ones of 0.1.x) or by spoken text. "" removes it. Those not listed stay
  the base ones, and those with no abbreviation stay whole.
- "per_role": a different order for a role (the id, or the role name as the voice says it).
- "app": the same keys, only for one program (the executable name without ".exe").

The Italian names of 0.1.x ("ordine", "ruoli", "stati", "per_ruolo", "nome", "ruolo", "pulsante",
"selezionata"...) are still valid, forever: the file is written by hand and is not migrated.

The role of an element with no spoken role (a list item, a text) is called, for "per_role", what
Windows calls it, if the reader knows (tipo_locale), otherwise "element".
"""

import copy
import json
import logging
from pathlib import Path

from .i18n import _, current_language, pgettext

log = logging.getLogger("grillo.barra")

# header: of the column, in a table; context: the window title when the window changes.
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
                "elemento": "element", "spin button": "spin box"}  # the id stays the one of braille.json
STATE_ALIASES = {"selezionata": "checked", "non selezionata": "not checked",
                 "selezionata in parte": "half checked", "spuntato": "ticked", "non spuntato": "not ticked",
                 "spuntato in parte": "half ticked", "selezionato": "selected",
                 "non selezionato": "not selected", "premuto": "pressed", "non premuto": "not pressed",
                 "attivato": "on", "disattivato": "off", "espanso": "expanded", "compresso": "collapsed",
                 "non disponibile": "unavailable", "sola lettura": "read only", "sottomenu": "submenu"}

# Roles and states have an internal id that is the same for every language (in English; in braille.json the
# Italian ids of 0.1.x are valid too) and a spoken text, which changes with the language. The reader passes the spoken text; here
# we go back to the id and look for the abbreviation in that language.
def _spoken_roles() -> dict[str, str]:
    """role id -> how the reader says it (same texts as reader.ROLES and the switch)."""
    return {"button": _("button"), "calendar": _("calendar"), "check box": _("check box"),
            "combo box": _("combo box"), "edit": _("edit"), "link": _("link"),
            "image": _("image"), "list": _("list"), "menu": _("menu"), "menu bar": _("menu bar"),
            "progress bar": _("progress bar"), "radio button": _("radio button"),
            "scroll bar": _("scroll bar"), "slider": _("slider"), "spin box": _("spin button"),
            "status bar": _("status bar"), "tab control": _("tab control"), "tab": _("tab"),
            "tool bar": _("tool bar"), "tool tip": _("tool tip"), "tree view": _("tree view"),
            "group": _("group"), "grid": _("grid"), "document": _("document"),
            "menu button": _("menu button"), "window": _("window"), "header": _("header"),
            "table": _("table"), "title bar": _("title bar"), "switch": _("switch")}


def _spoken_states() -> dict[str, str]:
    """state id -> how the reader says it (reader.states)."""
    return {"checked": _("checked"), "not checked": _("not checked"),
            "half checked": _("half checked"), "ticked": pgettext("item with a check box", "checked"),
            "not ticked": pgettext("item with a check box", "not checked"),
            "half ticked": pgettext("item with a check box", "half checked"), "selected": _("selected"),
            "not selected": _("not selected"), "pressed": _("pressed"), "not pressed": _("not pressed"),
            "on": pgettext("switch", "on"), "off": pgettext("switch", "off"), "expanded": _("expanded"),
            "collapsed": _("collapsed"), "unavailable": _("unavailable"), "read only": _("read only"),
            "submenu": _("submenu")}


# The abbreviations by language, by id. Provisional: they must be chosen with people who read braille every day, and
# anyone can change them in braille.json. Checkboxes and ticks with NVDA's pictograms in Italian; in English
# NVDA's abbreviations.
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
# How the reader writes "3 of 7" (_("{position} of {total}")) and how it is abbreviated on the bar.
SPOKEN_POSITION = {"it": " di ", "en": " of "}
_inverses: dict[str, tuple[dict[str, list[str]], dict[str, list[str]]]] = {}


def _inverse() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(spoken text -> role ids, spoken text -> state ids) in Grillo's language. Several ids can
    have the same spoken text (in English "checked" is both a checkbox's and a list item's with its checkbox)."""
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
    """The spoken text -> its abbreviation: first the user's rule (by spoken text or by one of the ids
    that are said this way), then the base one for the id; a text that is not a known role or state stays as it is."""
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
    """The rules of `over` on those of `base`: dictionaries are merged, the rest is replaced."""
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
    """The rules that can be used and the warnings about the discarded ones. A hand-written file can have
    anything: what does not fit is discarded with a warning, the rest is valid."""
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
        """There are rules per program: only then is it worth asking for the program name."""
        return bool(self.rules.get("app"))

    def text(self, parts: list[tuple[str, str]], app: str = "", kind: str = "") -> str:
        """parts: reader.parts (field names in Italian or English); app: the program; kind: what Windows
        calls the element's type (needed by "per_role" when the reader does not say the role, as for list
        items)."""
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
