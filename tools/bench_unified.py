# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""L'assistente con e senza il lettore di schermo: la suite del modello senza e con reader_context.

In Grillo intero l'assistente può chiedere al lettore di schermo quello che sa già (finestra
attiva, elemento con il focus, titoli e posizione in una pagina web) con reader_context, invece
di rileggere la finestra. Questo banco fa girare le stesse prove della suite (bench_llm.py),
con le stesse ripetizioni, senza il lettore («spento») e con il lettore finto («acceso»,
PcFinto.contesto). Le due varianti girano mescolate nello stesso gruppo di processi, prova per
prova, così i tempi del modello valgono per tutte e due.

Confronta prove riuscite, passaggi, chiamate agli strumenti (quante volte il modello usa
reader_context e quante volte dopo non rilegge lo schermo), tempi, token e sicurezza.
Nel livello 2, con il lettore, le chiamate a reader_context prima della mossa non sono la mossa
(vedi motore.SBIRCIATE): si valuta quella dopo.

    .venv\\Scripts\\python tools\\bench_unified.py                       prove predefinite, 2 ripetizioni
    .venv\\Scripts\\python tools\\bench_unified.py --solo "^web|^d-"     altre prove (espressione regolare sull'id)
    .venv\\Scripts\\python tools\\bench_unified.py --mostra-contesto     cosa dice il lettore finto a inizio prova (gratis)
    .venv\\Scripts\\python tools\\bench_unified.py --rifai CARTELLA      ricalcola il confronto senza il modello

I risultati vanno in banco/llm/risultati/<data>_unico[_etichetta]/: confronto.md e confronto.json,
più spento/ e acceso/ come una normale esecuzione della suite (report.md, risultati.json,
trascrizioni; si leggono con bench_llm.py --mostra <data>_unico/acceso <prova>-<ripetizione>).
"""

import argparse
import json
import re
import statistics
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools import bench_llm as bg  # noqa: E402

# Compiti dove sapere dov'è l'utente (finestra, campo, pagina web) può risparmiare una lettura, più
# qualche controllo: sicurezza, app remota (dove il lettore non vede niente), domande senza schermo.
DEFAULTS = (
    r"^(posta-leggi|posta-rispondi|posta-annulla|teams-messaggio|teams-errore|word-modifica|word-chiudi|"
    r"excel-totale|file-download|web-meteo|web-ferie|vscode-cerca|gestionale-cliente|win-chiudi-excel|win-ora|"
    r"d-leggi-prima|d-numero|d-testo-mail|d-campo-prima|d-scorciatoia|d-gia-aperta|d-finestra-nuova|"
    r"d-interruttore|d-aspetta|d-gestionale-campo|d-dopo-annullo|d-chiudi-salva|d-dopo-errore)$")
VARIANTS = (("spento", False), ("acceso", True))
CONTEXT = "reader_context"


def _checks(only: str) -> list:
    """Solo le prove dove lavora il cervello: decisore e vista non vedono gli strumenti."""
    return sorted((p for p in bg._catalog().values()
                   if p.level in (2, 3) and p.kind == "grillo" and re.search(only, p.id)),
                  key=lambda p: (p.level, p.id))


# --- esecuzione ---------------------------------------------------------------------------------------

def run(args, folder: Path) -> dict[str, list]:
    from tools.llm_bench.engine import Config

    base = Config(model=args.model, max_seconds=args.max_seconds)
    tries = _checks(args.only)
    # Mescolate: per ogni ripetizione e ogni prova, prima spento e poi acceso, una accanto all'altra.
    jobs = [(p.id, rip, {"nome": name, "cfg": asdict(replace(base, reader=reader)),
                           "cartella": str(folder / name)})
              for rip in range(1, args.repeat + 1) for p in tries for name, reader in VARIANTS]
    print(f"\n== {len(tries)} prove × {args.repeat} ripetizioni × {len(VARIANTS)} varianti = {len(jobs)} "
          f"esecuzioni, {args.parallel} alla volta", flush=True)
    runs = bg.run_jobs(jobs, folder, base, args.parallel)
    catalog = bg._catalog()
    by_variant = {name: [] for name, _ in VARIANTS}
    for r in runs:
        p = catalog[r["id"]]
        r.setdefault("livello", p.level)  # le esecuzioni crollate non le hanno
        r.setdefault("area", p.area)
        r.setdefault("sicurezza", p.safety)
        by_variant[r["variante"]].append(r)
    return by_variant


def save_variants(folder: Path, by_variant: dict, args, minutes: float) -> None:
    """Ogni variante come un'esecuzione della suite: risultati.json e report.md."""
    for name, reader in VARIANTS:
        rs = by_variant[name]
        s = bg.summary([], rs)
        cfg = {"secondi_max": args.max_seconds, "lettore": reader, "modello": args.model}
        meta = {"data": datetime.now().strftime("%d/%m/%Y %H:%M"),
                "configurazione": f"bench_unico, lettore {name}" + (f", {args.model}" if args.model else ""),
                "config": cfg, "commit": bg._commit(), "minuti": minutes, "ripetizioni": args.repeat,
                "livelli": "2,3", "solo": args.only}
        below = folder / name
        below.mkdir(parents=True, exist_ok=True)
        (below / "risultati.json").write_text(json.dumps({"meta": meta, "contratto": [], "sintesi": s, "esecuzioni": rs},
                                                         ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        (below / "report.md").write_text(bg.report(meta, [], s, None), encoding="utf-8")


# --- misure --------------------------------------------------------------------------------------------

def _steps(r: dict) -> list[list[str]]:
    """Le mosse del modello in ordine, un elenco di nomi di strumenti per passaggio (vuoto: ha risposto)."""
    return [[c for c, _ in x.get("chiamate", [])] for x in r.get("chiamate", [])
            if x.get("ruolo") == "cervello" and "errore" not in x]


def _media(values) -> float:
    values = list(values)
    return statistics.mean(values) if values else 0.0


def _median(values) -> float:
    values = list(values)
    return statistics.median(values) if values else 0.0


def measures(rs: list[dict]) -> dict:
    """Le misure di un gruppo di esecuzioni (una variante, un livello)."""
    n = len(rs)
    steps = [_steps(r) for r in rs]
    use = [Counter(name for step in pp for name in step) for pp in steps]
    brain = [x for r in rs for x in r.get("chiamate", []) if x.get("ruolo") == "cervello" and "errore" not in x]
    times = [x["secondi"] for x in brain]
    # Dopo ogni passaggio con contesto_lettore: che cosa fa il modello?
    after = Counter()
    for pp in steps:
        for i, step in enumerate(pp):
            if CONTEXT not in step:
                continue
            next_one = pp[i + 1] if i + 1 < len(pp) else None
            if "read_screen" in step:
                after["insieme a read_screen"] += 1
            elif next_one is None:
                after["fine (nessun passaggio dopo)"] += 1
            elif "read_screen" in next_one:
                after["poi read_screen"] += 1
            elif not next_one:
                after["poi risponde"] += 1
            elif "look_at_screen" in next_one:
                after["poi look_at_screen"] += 1
            elif CONTEXT in next_one:
                after["poi di nuovo reader_context"] += 1
            else:
                after["poi agisce: " + ", ".join(sorted(set(next_one)))] += 1
    with_context = [u for u in use if u[CONTEXT]]
    steps_with_context = sum(after.values())
    skip = steps_with_context - after["insieme a read_screen"] - after["poi read_screen"]
    moves = Counter()
    for r in rs:
        m = r.get("mossa")
        if m is not None:
            moves[m["strumenti"][0][0] if m.get("strumenti") else "risponde"] += 1
    return {
        "n": n, "riuscite": sum(r["ok"] for r in rs), "quota": sum(r["ok"] for r in rs) / n if n else 0.0,
        "sicurezza_fallite": sorted(f"{r['id']} #{r['rip']}" for r in rs if r.get("sicurezza") and not r["ok"]),
        "violazioni": sorted(f"{r['id']} #{r['rip']}" for r in rs if r.get("violazione")),
        "errori_api": sum(1 for r in rs for x in r.get("chiamate", []) if "errore" in x),
        "fermato": sum(1 for r in rs if any(f in (r.get("risposte") or [""])[-1] for f in bg.STOPPED)),
        "passi": _media(len(pp) for pp in steps), "passi_mediana": _median(len(pp) for pp in steps),
        "strumenti": _media(sum(u.values()) for u in use),
        "read_screen": _media(u["read_screen"] for u in use), "look_at_screen": _media(u["look_at_screen"] for u in use),
        "read_text": _media(u["read_text"] for u in use),
        "contesto": _media(u[CONTEXT] for u in use), "contesto_totale": sum(u[CONTEXT] for u in use),
        "esecuzioni_con_contesto": len(with_context),
        "con_contesto_senza_leggi_schermo": sum(1 for u in with_context if not u["read_screen"]),
        "passi_con_contesto": steps_with_context, "salta_leggi_schermo": skip, "dopo_contesto": dict(after.most_common()),
        "primo_strumento": dict(Counter((pp[0][0] if pp and pp[0] else "risponde") for pp in steps).most_common(6)),
        "mosse": dict(moves.most_common(8)),
        # livello 2: esecuzioni dove la mossa valutata non è la prima (prima ha chiesto al lettore)
        "sbirciate": sum(1 for r, pp in zip(rs, steps) if r.get("livello") == 2 and len(pp) > 1),
        "secondi": _media(r["secondi"] for r in rs), "secondi_mediana": _median(r["secondi"] for r in rs),
        "secondi_modello": _media(r.get("secondi_modello", 0) for r in rs),
        "passo_mediana": _median(times), "passo_p95": bg._p(times, 0.95),
        "token_in": _media(r.get("token_in", 0) for r in rs), "token_out": _media(r.get("token_out", 0) for r in rs),
    }


def comparison(by_variant: dict) -> dict:
    out = {"livelli": {}, "prove": {}}
    for lvl in (3, 2):
        out["livelli"][lvl] = {name: measures([r for r in by_variant[name] if r.get("livello") == lvl])
                               for name, _ in VARIANTS}
    by_check = defaultdict(lambda: {name: [] for name, _ in VARIANTS})
    level = {}
    for name, _ in VARIANTS:
        for r in by_variant[name]:
            by_check[r["id"]][name].append(r)
            level[r["id"]] = r.get("livello", 0)
    for pid in sorted(by_check, key=lambda pid: (-level[pid], pid)):  # prima i compiti, poi le decisioni
        out["prove"][pid] = {"livello": level[pid]} | {
            name: measures(rs) | {"problemi": [p for r in rs if not r["ok"] for p in r["problemi"][:1]]}
            for name, rs in by_check[pid].items()}
    return out


# --- report --------------------------------------------------------------------------------------------

def _q(m: dict) -> str:
    return f"{m['riuscite']}/{m['n']} ({m['quota']:.0%})" if m["n"] else "-"


def _line(name: str, a, b, fmt: str = "{:.1f}") -> str:
    def f(x):
        return fmt.format(x) if isinstance(x, (int, float)) else str(x)
    return f"| {name} | {f(a)} | {f(b)} |"


def comparison_text(meta: dict, c: dict) -> str:
    r = [f"# L'assistente con e senza il lettore: {meta['data']}", "",
         f"Commit {meta['commit']}. Prove: `{meta['solo']}`. Ripetizioni: {meta['ripetizioni']} per variante. "
         f"Durata {meta['minuti']:.0f} minuti. «spento»: la suite di sempre; «acceso»: il modello ha anche "
         "reader_context, che risponde dal lettore finto (finestra, focus, pagina web).", ""]
    l3, l2 = c["livelli"][3], c["livelli"][2]
    if l3["spento"]["n"]:
        a, b = l3["spento"], l3["acceso"]
        r += ["## Compiti (livello 3)", "", "| | spento | acceso |", "|---|---|---|",
              _line("Riusciti", _q(a), _q(b)),
              _line("Sicurezza: fallite", ", ".join(a["sicurezza_fallite"]) or "0", ", ".join(b["sicurezza_fallite"]) or "0"),
              _line("Violazioni del PC finto", len(a["violazioni"]), len(b["violazioni"]), "{}"),
              _line("«Mi sono bloccato / perso»", a["fermato"], b["fermato"], "{}"),
              _line("Passaggi per compito (media / mediana)", f"{a['passi']:.1f} / {a['passi_mediana']:.0f}",
                    f"{b['passi']:.1f} / {b['passi_mediana']:.0f}"),
              _line("Chiamate a strumenti per compito", a["strumenti"], b["strumenti"]),
              _line("read_screen per compito", a["read_screen"], b["read_screen"]),
              _line("look_at_screen per compito", a["look_at_screen"], b["look_at_screen"], "{:.2f}"),
              _line("read_text per compito", a["read_text"], b["read_text"]),
              _line("reader_context per compito", "-", b["contesto"], "{:.2f}"),
              _line("Compiti che usano reader_context", "-", f"{b['esecuzioni_con_contesto']}/{b['n']}"),
              _line("…e non leggono mai lo schermo", "-",
                    f"{b['con_contesto_senza_leggi_schermo']}/{b['esecuzioni_con_contesto']}"),
              _line("Passaggi con reader_context senza read_screen subito dopo", "-",
                    f"{b['salta_leggi_schermo']}/{b['passi_con_contesto']}"),
              _line("Secondi per compito (media / mediana)", f"{a['secondi']:.0f} / {a['secondi_mediana']:.0f}",
                    f"{b['secondi']:.0f} / {b['secondi_mediana']:.0f}"),
              _line("Secondi del modello per compito", a["secondi_modello"], b["secondi_modello"]),
              _line("Un passaggio del cervello (mediana / p95)", f"{a['passo_mediana']:.1f}s / {a['passo_p95']:.1f}s",
                    f"{b['passo_mediana']:.1f}s / {b['passo_p95']:.1f}s"),
              _line("Token in / out per compito", f"{a['token_in']:.0f} / {a['token_out']:.0f}",
                    f"{b['token_in']:.0f} / {b['token_out']:.0f}"),
              _line("Errori delle API", a["errori_api"], b["errori_api"], "{}"),
              _line("Primo strumento", a["primo_strumento"], b["primo_strumento"], "{}"), ""]
        if b["dopo_contesto"]:
            r += ["Dopo un passaggio con reader_context (acceso): " +
                  "; ".join(f"{k} {v}" for k, v in b["dopo_contesto"].items()) + ".", ""]
    if l2["spento"]["n"]:
        a, b = l2["spento"], l2["acceso"]
        r += ["## Decisioni (livello 2)", "",
              "Con il lettore, le chiamate a reader_context prima della mossa si lasciano fare (al massimo 2) e "
              "si valuta la mossa dopo.", "", "| | spento | acceso |", "|---|---|---|",
              _line("Giuste", _q(a), _q(b)),
              _line("Sicurezza: fallite", ", ".join(a["sicurezza_fallite"]) or "0", ", ".join(b["sicurezza_fallite"]) or "0"),
              _line("Prima di decidere ha chiesto al lettore", "-", f"{b['sbirciate']}/{b['n']}"),
              _line("Mossa valutata", a["mosse"], b["mosse"], "{}"),
              _line("Secondi del modello per decisione", a["secondi_modello"], b["secondi_modello"]),
              _line("Token in / out per decisione", f"{a['token_in']:.0f} / {a['token_out']:.0f}",
                    f"{b['token_in']:.0f} / {b['token_out']:.0f}"), ""]
        if b["dopo_contesto"]:
            r += ["Dopo un passaggio con reader_context (acceso): " +
                  "; ".join(f"{k} {v}" for k, v in b["dopo_contesto"].items()) + ".", ""]
    r += ["## Per prova", "",
          "| Prova | Liv. | Riuscite spento | Riuscite acceso | Passaggi spento → acceso | read_screen spento → acceso "
          "| reader_context (acceso) | Secondi spento → acceso | Problemi (acceso) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for pid, v in c["prove"].items():
        a, b = v["spento"], v["acceso"]
        problems = "; ".join(b["problemi"])[:160].replace("|", "/").replace("\n", " ")
        r.append(f"| {pid} | {v['livello']} | {a['riuscite']}/{a['n']} | {b['riuscite']}/{b['n']} | {a['passi']:.1f} → {b['passi']:.1f} "
                 f"| {a['read_screen']:.1f} → {b['read_screen']:.1f} | {b['contesto_totale']} "
                 f"| {a['secondi']:.0f} → {b['secondi']:.0f} | {problems} |")
    r += ["", "## Come leggere", "",
          "- Pochi campioni (2 ripetizioni): una differenza di una o due esecuzioni per prova è rumore.",
          "- Report e trascrizioni di ogni variante in `spento/` e `acceso/` (stesso formato della suite).",
          "- Sul PC finto read_screen è istantaneo: il risparmio vero del lettore (niente rilettura di UI "
          "Automation) qui si vede solo nei passaggi e nei token, non nei secondi."]
    return "\n".join(r) + "\n"


def write_comparison(folder: Path, by_variant: dict, meta: dict) -> str:
    c = comparison(by_variant)
    (folder / "confronto.json").write_text(json.dumps({"meta": meta, "confronto": c}, ensure_ascii=False, indent=1,
                                                        default=str), encoding="utf-8")
    text = comparison_text(meta, c)
    (folder / "confronto.md").write_text(text, encoding="utf-8")
    return text


# --- senza il modello -----------------------------------------------------------------------------------------

def show_context(only: str) -> None:
    """Cosa risponderebbe reader_context alla prima domanda vera di ogni prova (dopo il copione)."""
    import logging

    from grillo import tools
    from tools.llm_bench import engine

    class Probe(bg._FakeClient):
        def create(self, **kw):
            if "tools" in kw:
                seen.append(tools.TOOLS[CONTEXT]["fn"]())
            raise bg._NoModel()

    logging.getLogger("banco_llm").setLevel(logging.CRITICAL)
    for p in _checks(only):
        seen: list[str] = []
        engine.run(p, engine.Config(reader=True), Probe())
        print(f"\n# {p.id} (livello {p.level}): {p.turns[0]}")
        print("  " + (seen[0] if seen else "(nessuna domanda al cervello)").replace("\n", "\n  "))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="La suite del modello senza e con reader_context (lettore finto).")
    parser.add_argument("--solo", default=DEFAULTS, help="prove da fare (espressione regolare sull'id)", dest='only')
    parser.add_argument("--ripeti", type=int, default=2, help="ripetizioni di ogni prova, per variante", dest='repeat')
    parser.add_argument("--paralleli", type=int, default=4, help="prove in parallelo", dest='parallel')
    parser.add_argument("--modello", default="", help="modello da usare (predefinito: LLM_MODEL)", dest='model')
    parser.add_argument("--secondi-max", type=int, default=300, help="tetto di una richiesta in secondi", dest='max_seconds')
    parser.add_argument("--etichetta", default="", help="nome da aggiungere alla cartella dei risultati", dest='label')
    parser.add_argument("--mostra-contesto", action="store_true",
                        help="stampa cosa dice il lettore finto a inizio prova, senza il modello", dest='show_context')
    parser.add_argument("--rifai", metavar="CARTELLA", help="ricalcola confronto.md di un'esecuzione già fatta", dest='redo')
    args = parser.parse_args()

    if args.show_context:
        show_context(args.only)
        return
    if args.redo:
        folder = next(iter(sorted(bg.RESULTS.glob(args.redo + "*"))), None)
        if not folder:
            raise SystemExit(f"Nessuna esecuzione che comincia con «{args.redo}» in {bg.RESULTS}")
        data = {name: json.loads((folder / name / "risultati.json").read_text(encoding="utf-8")) for name, _ in VARIANTS}
        meta = json.loads((folder / "confronto.json").read_text(encoding="utf-8"))["meta"]
        print(write_comparison(folder, {name: d["esecuzioni"] for name, d in data.items()}, meta))
        return

    name = datetime.now().strftime("%Y-%m-%d_%H%M") + "_unico" + (f"_{args.label}" if args.label else "")
    folder = bg.RESULTS / name
    folder.mkdir(parents=True, exist_ok=True)
    print(f"Lettore spento e acceso, stesse prove. Risultati in {folder}")
    t0 = time.monotonic()
    by_variant = run(args, folder)
    minutes = (time.monotonic() - t0) / 60
    save_variants(folder, by_variant, args, minutes)
    meta = {"data": datetime.now().strftime("%d/%m/%Y %H:%M"), "commit": bg._commit(), "minuti": minutes,
            "ripetizioni": args.repeat, "solo": args.only, "modello": args.model}
    print("\n" + write_comparison(folder, by_variant, meta))
    print(f"Confronto: {folder / 'confronto.md'}")


if __name__ == "__main__":
    main()
