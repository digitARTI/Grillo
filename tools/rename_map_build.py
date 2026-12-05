# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The rename map of Task 8, written by area and merged into the one file tools/rename_identifiers.py reads.

    python tools/rename_map_build.py              # tools/rename_map/*.json -> tools/rename_map.json (error on a null)
    python tools/rename_map_build.py --placeholder --out X.json   # nulls -> <name>_tbd, only to measure
    python tools/rename_map_build.py --foreign-dump   # attributes of foreign base classes (run on Windows)
    python tools/rename_map_build.py --skeleton   # (re)write the area files: every path and name defined in the
                                                  # area that does not look English, with null; values already
                                                  # translated are kept

Area files: tools/rename_map/<area>.json = {"paths": {old: new}, "names": {old: new}, "_also": {name: [areas]}}.
A name defined in several areas is listed in the first one only; "_also" says where else it is defined.
Top-level keys starting with "_" are notes and are not merged. tools/rename_map/keep.json lists the names that must never
change (docs/compat-contracts.md); they never appear in the area files.
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AREA_DIR = ROOT / "tools" / "rename_map"
OUT = ROOT / "tools" / "rename_map.json"
AREAS = ("core", "interface", "braille", "languages_i18n", "tools", "tests")


class BuildError(Exception):
    pass


def area_of(rel):
    """The area of a path relative to the root (posix), or None."""
    p = Path(rel)
    parts = p.parts
    if parts[0] == "grillo":
        if len(parts) > 1 and parts[1] == "interfaccia":
            return "interface"
        if len(parts) > 1 and (parts[1] == "braille_produttori" or (len(parts) == 2 and parts[1].startswith("braille"))):
            return "braille"
        if len(parts) > 1 and (parts[1] in ("languages", "moduli") or rel == "grillo/i18n.py"):
            return "languages_i18n"
        return "core"
    if parts[0] == "tools":
        return "tools"
    if parts[0] == "tests" or rel == "avvio.py":
        return "tests"
    return None


def read_keep(area_dir=AREA_DIR):
    f = Path(area_dir) / "keep.json"
    return json.loads(f.read_text(encoding="utf-8"))["keep"] if f.exists() else []


def merge(area_dir=AREA_DIR, keep=None, placeholder=False):
    area_dir = Path(area_dir)
    keep = read_keep(area_dir) if keep is None else list(keep)
    paths, names, errors = {}, {}, []
    files = [area_dir / f"{a}.json" for a in AREAS if (area_dir / f"{a}.json").exists()]
    files += sorted(f for f in area_dir.glob("*.json") if f.stem not in AREAS and f.name != "keep.json")
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        for kind, into in (("paths", paths), ("names", names)):
            for old, new in data.get(kind, {}).items():
                if new is None and placeholder:
                    into[old] = None
                elif new is None:
                    errors.append(f"{f.name}: {kind[:-1]} {old!r} has no translation (null)")
                elif old in into and into[old] != new:
                    errors.append(f"{f.name}: {kind[:-1]} {old!r} -> {new!r}, but another area says {into[old]!r}")
                else:
                    into[old] = new
    if placeholder:
        for old in [o for o, n in names.items() if n is None]:
            names[old] = old + "_tbd"
        holes = {o for o, n in paths.items() if n is None}
        for old in holes:
            parts = Path(old).parts
            out = []
            for i, part in enumerate(parts):
                prefix = Path(*parts[: i + 1]).as_posix()
                if prefix in holes:
                    p = Path(part)
                    part = p.stem + "_tbd" + p.suffix if p.suffix == ".py" else part + "_tbd"
                elif prefix in paths:
                    part = Path(paths[prefix]).name
                out.append(part)
            paths[old] = Path(*out).as_posix()
    bad_keep = sorted(set(keep) & {o for o, n in names.items() if o != n})
    errors += [f"name {k!r} is in keep.json and cannot be renamed" for k in bad_keep]
    if errors:
        raise BuildError("\n".join(errors))
    return {"paths": paths, "names": names, "keep": keep}


# ---------------------------------------------------------------- skeleton

# Words that read as English in a dictionary but are Italian here (or Italian function words).
ITALIAN = set("""
ad al alla alle allo ai agli anche ancora apri aperta aperto avvia avvio bene breve brevi casa casella chi chiave
chiavi chiudi ciao come con cosa cose da dal dalla dalle dai dagli dato dati del della delle dei degli dello di dopo
ed fa fai fare fine fra gia già il la le lo lui ma mai meno mi molto ne nei nel nella nelle noi non nome
nomi nota note nuova nuovo nuove nuovi ogni ora per però piu più poco poi prima pronto pronta qui se sei senza si
sia solo sotto su sua sue suo suoi sul sulla sui tra tre tutti tutto tutte un una uno vecchia vecchio via vista
voce voci volta volte prova prove testo testi tasto tasti riga righe parola parole lettera lettere pagina pagine
lista elenco campo campi stato stati tipo tipi valore valori numero numeri ultimo ultima primo prima secondo
seconda passo passi parte parti modo modi tempo tempi conto finestra finestre schermo schermata schermate
gesto gesti dito dita punto punti cella celle barra ruolo ruoli regola regole fuoco tabella tabelle colonna
colonne segno segni giro dove quando quanto quanti quale quali perche perché cui altro altra altri altre ecco
dentro fuori sopra davanti dietro basso alto sinistra destra centro mezzo pieno piena vuoto vuota
pulsante pulsanti scheda schede voce opzione opzioni scritta scritte etichetta etichette oggetto oggetti
elemento elementi motore motori servizio servizi modello modelli cartella cartelle percorso percorsi
evento eventi messaggio messaggi errore errori avviso avvisi risposta risposte domanda domande richiesta
comando comandi azione azioni esito esiti scelta scelte criterio criteri impostazione impostazioni
lettore lettura legge leggi parla parlato dice detto dire suono suoni ferma fermo tace taci torna vai va
manda invia ricevi prendi metti togli cerca trova trovato porta porte nodo nodi albero foglia conta
sessione utente utenti chiamata chiamate ascolta ascolto capire capisce sentito durata pausa velocita velocità
lingua lingue tono pronuncia sillaba sillabe cifra cifre carattere caratteri spazio spazi
avanti banco basta carica catena centrale cornice corrente corta coda conte crea fiducia filo finale forte frase
genera giu largo lento linea lotto manifesto memoria mese mio modulo padre palmo partite perse peso piano piccolo
pipa predefinite presto programma punta puo quarto rami salta salva scala seme servente sigla stile tanti tema
terzo testa teste topo usa usi uso vale vera veri verso vicine visto volute diverse
agg amb det dil emb imp inp liv opz ril rif vel sess lung coll fam est mag ren
scrive ugo nomina misura saltate stabile serena paola anna ore registrate diapositive cor cop lok chh
""".split())

ITALIAN_ENDINGS = ("zione", "zioni", "mento", "menti", "ità", "abile", "ibile", "mente", "issimo", "issima",
                   "ando", "endo", "ato", "ata", "ati", "ate", "uto", "uta", "uti", "ito", "ita", "iti", "are",
                   "ere", "ire", "ore", "ori", "ura", "ure", "etto", "etta", "etti", "ette", "ello", "ella",
                   "ino", "ina", "ini", "oso", "osa", "aggio", "aggi", "ista", "isti", "ismo", "ione", "ioni",
                   "ezza", "anza", "enza", "tore", "trice", "iamo", "ete", "ono", "ava", "eva", "iva", "evo",
                   "ivo", "iva", "ivi", "ive", "elli", "egli", "ggi", "cchi", "cchio", "glia", "glie", "gli",
                   "ssa", "sse", "ssi", "sso", "tti", "tto", "tta")

# Words with those endings that are English (or English in code).
ENGLISH_OK = set("""
are care compare declare prepare share square aware rare spare hare fare stare ware software hardware firmware
here there where were sphere mere severe sincere interfere
fire wire hire desire entire require inquire acquire expire inspire retire tire empire
core more before store score ignore restore explore error mirror color colour monitor editor cursor sensor
vendor descriptor iterator generator operator selector locator factor actor author motor vector tensor
processor anchor indicator separator calculator detector collector constructor
data date late state create update rate gate plate template delegate separate validate translate
calculate activate deactivate generate iterate navigate migrate rotate duplicate private immediate
estimate ultimate candidate certificate approximate accurate locate indicate integrate evaluate
item write white quite site suite elite unite invite limit edit exit unit audit commit split submit emit
omit visit credit digit init bit kit fit hit sit wit pit spit admit permit transmit orbit habit
auto photo proto info demo memo video audio radio ratio studio portfolio photo logo go no so do to
into onto undo also too zero hero echo micro macro typo repo combo dto todo veto ditto lotto
pure sure cure secure capture feature future picture structure texture signature nature mature measure
failure closure figure procedure exposure temperature pressure gesture posture lecture adventure
fixture mixture pleasure treasure leisure creature literature
press dress stress less mess pass class glass bass mass boss loss cross moss toss kiss miss
access process success address express compress progress assess possess
ascii unicode utf
setting settings getting button bottom
lambda alpha beta gamma delta theta sigma omega data media area idea extra ultra camera
mega giga beta panda formula gamma cinema banana pizza
ini mini mini bikini
ok id grillo
config java menu touchpad mser fonts i18n tools languages wparam lparam hwnd json async args kwargs param params
enum impl repr dict bool func regex ctypes util utils attr attrs pywin comtypes numpy onnx onnxruntime qt pyside
liblouis brlapi brltty nvda jaws uia msaa iaccessible webview html xml http https ssml piper kokoro whisper
openai openrouter deepseek groq mistral gemini ollama lmstudio typesafe pytest monkeypatch tmp hid serial usb
bluetooth com dll exe ico png ssh scp tts stt llm ocr gpu cpu api url uri ui ux os sys io
extpkt hidp hidd hidpi catalog timeout ctrl desktop pixel pixels joystick allowlist auth diff mutex powershell
proc procs onecore sapi progid dirs combos noactivate boxes shortcut multi byte embedding automation bitmap
bitmaps guid callback clipboard countdown held hmod pids prev advapi docstring docstrings dropped pypi iscc lcid
msgid msgids msgs msgstr ngettext pgettext keyword keywords builtins clsid download qwerty hello humanware
hookproc poweroff powerdown hotkey keybdinput msll nvdactl onedrive readme runtime globs vgap emoji ftdi exstyle
llmhf offscreen overlapped rawinputdevice rawinputheader inputsink preparseddata typehid spif sendchange
devinfo srccopy excludefromcapture wineventproc winevent wndclass wndenumproc wndproc toolhelp wchar appdata
argtypes argv baudrate caplog capsys cfgmgr coinit ctype desc dest dirnames dirpath dist dists endpoint espeak
excepthook expanduser subprocess filenames fname hwid iface jsons lang langid lineno logit longest mapped
megabyte newline newurl oldest phonemizer popen prefetch pytestmark qapp qrel repl restype rmap startfile
startup stats stderr stdout textlike wifi wrect xywh memoized memoizes regexes fstring fstrings libreoffice
cdata backend formatting writedots passchar passdots onoff refrost relayout retheme dedup anim cmax hmax hmin
hier pred pref inst intra intro conf ridev bbook bnote esys gohubs loquendo digcf
""".split())

# English words that also end like Italian ones: in the word list, they count as English.
AMBIGUOUS = ("ate", "ite", "ure", "are", "ere", "ire", "ore", "ive", "ete", "ette", "sse", "ute", "ine", "ile",
             "ole", "ess")


def _in_words(part, words):
    """In the word list, also as a plural or an -ed / -ing / -er / -ly form."""
    if part in words:
        return True
    for suffix, repl in (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("ing", ""),
                         ("ing", "e"), ("ers", ""), ("er", ""), ("er", "e"), ("ly", ""), ("ness", "")):
        if part.endswith(suffix) and len(part) - len(suffix) >= 3 and part[: -len(suffix)] + repl in words:
            return True
    return False

_ENGLISH_WORDS = None


def english_words():
    global _ENGLISH_WORDS
    if _ENGLISH_WORDS is None:
        words = set()
        for f in ("/usr/share/dict/words", "/usr/share/dict/web2"):
            try:
                words |= {w.strip().lower() for w in Path(f).read_text(encoding="utf-8").split()}
            except OSError:
                pass
        _ENGLISH_WORDS = words
    return _ENGLISH_WORDS


def split_name(name):
    parts = []
    for chunk in re.split(r"[_\d]+", name):
        parts += re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-zà-ü]+|[A-Z]+", chunk)
    return [p.lower() for p in parts if p]


def italian_part(part, words):
    if part in ENGLISH_OK:
        return False
    if part in ITALIAN or re.search(r"[àèéìòù]", part):
        return True
    if len(part) <= 3:
        return False  # abbreviations: hwnd-like chunks, vk, uia, tts...
    known = _in_words(part, words)
    if part.endswith(ITALIAN_ENDINGS):
        return not (known and part.endswith(AMBIGUOUS))
    return not known  # not found in the word list: err on the side of including it


def looks_italian(name, words=None):
    words = english_words() if words is None else words
    return any(italian_part(p, words) for p in split_name(name))


def defined_names(text):
    """(names the file binds, names bound by an import without "as"): defs, classes, parameters, assignments,
    attributes it sets, imports, global/nonlocal, except and match names."""
    defined, imported = set(), set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, ast.arg):
            defined.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            defined.add(node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                bound = a.asname or a.name.split(".")[0]
                defined.add(bound)
                if not a.asname:
                    imported.add(bound)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            defined.update(node.names)
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            defined.add(node.name)
    return defined, imported


def skeleton(root=ROOT, area_dir=AREA_DIR):
    root, area_dir = Path(root), Path(area_dir)
    keep = set(read_keep(area_dir))
    words = english_words()
    sys.path.insert(0, str(ROOT / "tools"))
    import rename_identifiers as ri

    where = {}  # name -> list of areas, in AREAS order
    paths = {a: [] for a in AREAS}
    for f in ri.python_files(root):
        rel = f.relative_to(root).as_posix()
        area = area_of(rel)
        if area is None:
            continue
        text = ri.read_text(f)[0]
        defined, imported = defined_names(text)
        for n in defined - imported:
            if n.startswith("__") and n.endswith("__") or n in keep or n == "_":
                continue
            if looks_italian(n, words):
                where.setdefault(n, set()).add(area)
        p = Path(rel)
        candidates = [p] + [q for q in p.parents if q.parts and q.parts[0] in ("grillo", "tools", "tests")
                            and len(q.parts) > 1]
        for q in candidates:
            stem = q.stem if q.suffix == ".py" else q.name
            qrel = q.as_posix()
            if stem in keep or stem.startswith("__") or stem == "conftest":
                continue
            if looks_italian(stem, words) and qrel not in paths[area_of(qrel)]:
                paths[area_of(qrel)].append(qrel)

    area_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for area in AREAS:
        f = area_dir / f"{area}.json"
        old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        old_paths, old_names = old.get("paths", {}), old.get("names", {})
        names = sorted(n for n, areas in where.items() if min(areas, key=AREAS.index) == area)
        also = {n: sorted(where[n] - {area}, key=AREAS.index) for n in names if len(where[n]) > 1}
        data = {"paths": {p: old_paths.get(p) for p in sorted(paths[area])},
                "names": {n: old_names.get(n) for n in names}}
        if also:
            data["_also"] = also
        f.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts[area] = (len(data["paths"]), len(data["names"]))
    return counts


def foreign_dump(root=ROOT, out=None):
    """Write the attribute names of every foreign base class of the tree that imports here into
    tools/rename_map/foreign_attrs.json (entries for classes that do not import here are kept). Run it on
    Windows with the full requirements (PySide6, comtypes): the rename tool reads this file first."""
    sys.path.insert(0, str(ROOT / "tools"))
    import rename_identifiers as ri
    root = Path(root)
    out = Path(out) if out else ri.FOREIGN_DUMP
    sources = {f.relative_to(root).as_posix(): ri.read_text(f)[0] for f in ri.python_files(root)}
    index = ri.class_index(sources)
    wanted = set()
    for qual in index:
        wanted |= ri.foreign_ancestors(index, qual)
    dump = ri.load_foreign_dump(out)
    missing = []
    for qual in sorted(wanted):
        attrs = ri.foreign_attrs(qual, {}, live=True)
        if attrs is None:
            if qual not in dump:
                missing.append(qual)
        else:
            dump[qual] = sorted(attrs)
    out.write_text(json.dumps(dict(sorted(dump.items())), indent=0) + "\n", encoding="utf-8")
    return sorted(dump), missing


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skeleton", action="store_true", help="(re)write the area files from the code")
    ap.add_argument("--foreign-dump", action="store_true",
                    help="write tools/rename_map/foreign_attrs.json (run it on Windows with PySide6)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--placeholder", action="store_true",
                    help="fill the missing translations with <name>_tbd, to measure with --dry-run / --check; "
                         "never apply such a map")
    args = ap.parse_args(argv)
    if args.foreign_dump:
        done, missing = foreign_dump()
        print(f"{len(done)} classes dumped; not importable here: {', '.join(missing) or 'none'}")
        return 0
    if args.skeleton:
        for area, (np, nn) in skeleton().items():
            print(f"{area}: {np} paths, {nn} names")
        return 0
    try:
        merged = merge(placeholder=args.placeholder)
    except BuildError as e:
        print(e, file=sys.stderr)
        return 1
    Path(args.out).write_text(json.dumps(merged, ensure_ascii=False, indent=1, sort_keys=False) + "\n",
                              encoding="utf-8")
    print(f"{len(merged['paths'])} paths, {len(merged['names'])} names -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
