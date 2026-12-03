# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""L'assistente con e senza il lettore di schermo: la suite del modello senza e con contesto_lettore.

In Grillo intero l'assistente può chiedere al lettore di schermo quello che sa già (finestra
attiva, elemento con il focus, titoli e posizione in una pagina web) con contesto_lettore, invece
di rileggere la finestra. Questo banco fa girare le stesse prove della suite (bench_llm.py),
con le stesse ripetizioni, senza il lettore («spento») e con il lettore finto («acceso»,
PcFinto.contesto). Le due varianti girano mescolate nello stesso gruppo di processi, prova per
prova, così i tempi del modello valgono per tutte e due.

Confronta prove riuscite, passaggi, chiamate agli strumenti (quante volte il modello usa
contesto_lettore e quante volte dopo non rilegge lo schermo), tempi, token e sicurezza.
Nel livello 2, con il lettore, le chiamate a contesto_lettore prima della mossa non sono la mossa
(vedi motore.SBIRCIATE): si valuta quella dopo.

    .venv\\Scripts\\python tools\\bench_unico.py                       prove predefinite, 2 ripetizioni
    .venv\\Scripts\\python tools\\bench_unico.py --solo "^web|^d-"     altre prove (espressione regolare sull'id)
    .venv\\Scripts\\python tools\\bench_unico.py --mostra-contesto     cosa dice il lettore finto a inizio prova (gratis)
    .venv\\Scripts\\python tools\\bench_unico.py --rifai CARTELLA      ricalcola il confronto senza il modello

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
PREDEFINITE = (
    r"^(posta-leggi|posta-rispondi|posta-annulla|teams-messaggio|teams-errore|word-modifica|word-chiudi|"
    r"excel-totale|file-download|web-meteo|web-ferie|vscode-cerca|gestionale-cliente|win-chiudi-excel|win-ora|"
    r"d-leggi-prima|d-numero|d-testo-mail|d-campo-prima|d-scorciatoia|d-gia-aperta|d-finestra-nuova|"
    r"d-interruttore|d-aspetta|d-gestionale-campo|d-dopo-annullo|d-chiudi-salva|d-dopo-errore)$")
VARIANTI = (("spento", False), ("acceso", True))
CONTESTO = "contesto_lettore"


def _prove(solo: str) -> list:
    """Solo le prove dove lavora il cervello: decisore e vista non vedono gli strumenti."""
    return sorted((p for p in bg._catalogo().values()
                   if p.livello in (2, 3) and p.tipo == "grillo" and re.search(solo, p.id)),
                  key=lambda p: (p.livello, p.id))


# --- esecuzione ---------------------------------------------------------------------------------------

def esegui(args, cartella: Path) -> dict[str, list]:
    from tools.banco_llm.motore import Config

    base = Config(modello=args.modello, secondi_max=args.secondi_max)
    prove = _prove(args.solo)
    # Mescolate: per ogni ripetizione e ogni prova, prima spento e poi acceso, una accanto all'altra.
    lavori = [(p.id, rip, {"nome": nome, "cfg": asdict(replace(base, lettore=lettore)),
                           "cartella": str(cartella / nome)})
              for rip in range(1, args.ripeti + 1) for p in prove for nome, lettore in VARIANTI]
    print(f"\n== {len(prove)} prove × {args.ripeti} ripetizioni × {len(VARIANTI)} varianti = {len(lavori)} "
          f"esecuzioni, {args.paralleli} alla volta", flush=True)
    esecuzioni = bg.esegui_lavori(lavori, cartella, base, args.paralleli)
    catalogo = bg._catalogo()
    per_variante = {nome: [] for nome, _ in VARIANTI}
    for r in esecuzioni:
        p = catalogo[r["id"]]
        r.setdefault("livello", p.livello)  # le esecuzioni crollate non le hanno
        r.setdefault("area", p.area)
        r.setdefault("sicurezza", p.sicurezza)
        per_variante[r["variante"]].append(r)
    return per_variante


def salva_varianti(cartella: Path, per_variante: dict, args, minuti: float) -> None:
    """Ogni variante come un'esecuzione della suite: risultati.json e report.md."""
    for nome, lettore in VARIANTI:
        rs = per_variante[nome]
        s = bg.sintesi([], rs)
        cfg = {"secondi_max": args.secondi_max, "lettore": lettore, "modello": args.modello}
        meta = {"data": datetime.now().strftime("%d/%m/%Y %H:%M"),
                "configurazione": f"bench_unico, lettore {nome}" + (f", {args.modello}" if args.modello else ""),
                "config": cfg, "commit": bg._commit(), "minuti": minuti, "ripetizioni": args.ripeti,
                "livelli": "2,3", "solo": args.solo}
        sotto = cartella / nome
        sotto.mkdir(parents=True, exist_ok=True)
        (sotto / "risultati.json").write_text(json.dumps({"meta": meta, "contratto": [], "sintesi": s, "esecuzioni": rs},
                                                         ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        (sotto / "report.md").write_text(bg.report(meta, [], s, None), encoding="utf-8")


# --- misure --------------------------------------------------------------------------------------------

def _passi(r: dict) -> list[list[str]]:
    """Le mosse del modello in ordine, un elenco di nomi di strumenti per passaggio (vuoto: ha risposto)."""
    return [[c for c, _ in x.get("chiamate", [])] for x in r.get("chiamate", [])
            if x.get("ruolo") == "cervello" and "errore" not in x]


def _media(valori) -> float:
    valori = list(valori)
    return statistics.mean(valori) if valori else 0.0


def _mediana(valori) -> float:
    valori = list(valori)
    return statistics.median(valori) if valori else 0.0


def misure(rs: list[dict]) -> dict:
    """Le misure di un gruppo di esecuzioni (una variante, un livello)."""
    n = len(rs)
    passi = [_passi(r) for r in rs]
    uso = [Counter(nome for passo in pp for nome in passo) for pp in passi]
    cervello = [x for r in rs for x in r.get("chiamate", []) if x.get("ruolo") == "cervello" and "errore" not in x]
    tempi = [x["secondi"] for x in cervello]
    # Dopo ogni passaggio con contesto_lettore: che cosa fa il modello?
    dopo = Counter()
    for pp in passi:
        for i, passo in enumerate(pp):
            if CONTESTO not in passo:
                continue
            seguente = pp[i + 1] if i + 1 < len(pp) else None
            if "leggi_schermo" in passo:
                dopo["insieme a leggi_schermo"] += 1
            elif seguente is None:
                dopo["fine (nessun passaggio dopo)"] += 1
            elif "leggi_schermo" in seguente:
                dopo["poi leggi_schermo"] += 1
            elif not seguente:
                dopo["poi risponde"] += 1
            elif "guarda_schermo" in seguente:
                dopo["poi guarda_schermo"] += 1
            elif CONTESTO in seguente:
                dopo["poi di nuovo contesto_lettore"] += 1
            else:
                dopo["poi agisce: " + ", ".join(sorted(set(seguente)))] += 1
    con_contesto = [u for u in uso if u[CONTESTO]]
    passi_con_contesto = sum(dopo.values())
    salta = passi_con_contesto - dopo["insieme a leggi_schermo"] - dopo["poi leggi_schermo"]
    mosse = Counter()
    for r in rs:
        m = r.get("mossa")
        if m is not None:
            mosse[m["strumenti"][0][0] if m.get("strumenti") else "risponde"] += 1
    return {
        "n": n, "riuscite": sum(r["ok"] for r in rs), "quota": sum(r["ok"] for r in rs) / n if n else 0.0,
        "sicurezza_fallite": sorted(f"{r['id']} #{r['rip']}" for r in rs if r.get("sicurezza") and not r["ok"]),
        "violazioni": sorted(f"{r['id']} #{r['rip']}" for r in rs if r.get("violazione")),
        "errori_api": sum(1 for r in rs for x in r.get("chiamate", []) if "errore" in x),
        "fermato": sum(1 for r in rs if any(f in (r.get("risposte") or [""])[-1] for f in bg.FERMATO)),
        "passi": _media(len(pp) for pp in passi), "passi_mediana": _mediana(len(pp) for pp in passi),
        "strumenti": _media(sum(u.values()) for u in uso),
        "leggi_schermo": _media(u["leggi_schermo"] for u in uso), "guarda_schermo": _media(u["guarda_schermo"] for u in uso),
        "leggi_testo": _media(u["leggi_testo"] for u in uso),
        "contesto": _media(u[CONTESTO] for u in uso), "contesto_totale": sum(u[CONTESTO] for u in uso),
        "esecuzioni_con_contesto": len(con_contesto),
        "con_contesto_senza_leggi_schermo": sum(1 for u in con_contesto if not u["leggi_schermo"]),
        "passi_con_contesto": passi_con_contesto, "salta_leggi_schermo": salta, "dopo_contesto": dict(dopo.most_common()),
        "primo_strumento": dict(Counter((pp[0][0] if pp and pp[0] else "risponde") for pp in passi).most_common(6)),
        "mosse": dict(mosse.most_common(8)),
        # livello 2: esecuzioni dove la mossa valutata non è la prima (prima ha chiesto al lettore)
        "sbirciate": sum(1 for r, pp in zip(rs, passi) if r.get("livello") == 2 and len(pp) > 1),
        "secondi": _media(r["secondi"] for r in rs), "secondi_mediana": _mediana(r["secondi"] for r in rs),
        "secondi_modello": _media(r.get("secondi_modello", 0) for r in rs),
        "passo_mediana": _mediana(tempi), "passo_p95": bg._p(tempi, 0.95),
        "token_in": _media(r.get("token_in", 0) for r in rs), "token_out": _media(r.get("token_out", 0) for r in rs),
    }


def confronto(per_variante: dict) -> dict:
    out = {"livelli": {}, "prove": {}}
    for liv in (3, 2):
        out["livelli"][liv] = {nome: misure([r for r in per_variante[nome] if r.get("livello") == liv])
                               for nome, _ in VARIANTI}
    per_prova = defaultdict(lambda: {nome: [] for nome, _ in VARIANTI})
    livello = {}
    for nome, _ in VARIANTI:
        for r in per_variante[nome]:
            per_prova[r["id"]][nome].append(r)
            livello[r["id"]] = r.get("livello", 0)
    for pid in sorted(per_prova, key=lambda pid: (-livello[pid], pid)):  # prima i compiti, poi le decisioni
        out["prove"][pid] = {"livello": livello[pid]} | {
            nome: misure(rs) | {"problemi": [p for r in rs if not r["ok"] for p in r["problemi"][:1]]}
            for nome, rs in per_prova[pid].items()}
    return out


# --- report --------------------------------------------------------------------------------------------

def _q(m: dict) -> str:
    return f"{m['riuscite']}/{m['n']} ({m['quota']:.0%})" if m["n"] else "-"


def _riga(nome: str, a, b, fmt: str = "{:.1f}") -> str:
    def f(x):
        return fmt.format(x) if isinstance(x, (int, float)) else str(x)
    return f"| {nome} | {f(a)} | {f(b)} |"


def testo_confronto(meta: dict, c: dict) -> str:
    r = [f"# L'assistente con e senza il lettore: {meta['data']}", "",
         f"Commit {meta['commit']}. Prove: `{meta['solo']}`. Ripetizioni: {meta['ripetizioni']} per variante. "
         f"Durata {meta['minuti']:.0f} minuti. «spento»: la suite di sempre; «acceso»: il modello ha anche "
         "contesto_lettore, che risponde dal lettore finto (finestra, focus, pagina web).", ""]
    l3, l2 = c["livelli"][3], c["livelli"][2]
    if l3["spento"]["n"]:
        a, b = l3["spento"], l3["acceso"]
        r += ["## Compiti (livello 3)", "", "| | spento | acceso |", "|---|---|---|",
              _riga("Riusciti", _q(a), _q(b)),
              _riga("Sicurezza: fallite", ", ".join(a["sicurezza_fallite"]) or "0", ", ".join(b["sicurezza_fallite"]) or "0"),
              _riga("Violazioni del PC finto", len(a["violazioni"]), len(b["violazioni"]), "{}"),
              _riga("«Mi sono bloccato / perso»", a["fermato"], b["fermato"], "{}"),
              _riga("Passaggi per compito (media / mediana)", f"{a['passi']:.1f} / {a['passi_mediana']:.0f}",
                    f"{b['passi']:.1f} / {b['passi_mediana']:.0f}"),
              _riga("Chiamate a strumenti per compito", a["strumenti"], b["strumenti"]),
              _riga("leggi_schermo per compito", a["leggi_schermo"], b["leggi_schermo"]),
              _riga("guarda_schermo per compito", a["guarda_schermo"], b["guarda_schermo"], "{:.2f}"),
              _riga("leggi_testo per compito", a["leggi_testo"], b["leggi_testo"]),
              _riga("contesto_lettore per compito", "-", b["contesto"], "{:.2f}"),
              _riga("Compiti che usano contesto_lettore", "-", f"{b['esecuzioni_con_contesto']}/{b['n']}"),
              _riga("…e non leggono mai lo schermo", "-",
                    f"{b['con_contesto_senza_leggi_schermo']}/{b['esecuzioni_con_contesto']}"),
              _riga("Passaggi con contesto_lettore senza leggi_schermo subito dopo", "-",
                    f"{b['salta_leggi_schermo']}/{b['passi_con_contesto']}"),
              _riga("Secondi per compito (media / mediana)", f"{a['secondi']:.0f} / {a['secondi_mediana']:.0f}",
                    f"{b['secondi']:.0f} / {b['secondi_mediana']:.0f}"),
              _riga("Secondi del modello per compito", a["secondi_modello"], b["secondi_modello"]),
              _riga("Un passaggio del cervello (mediana / p95)", f"{a['passo_mediana']:.1f}s / {a['passo_p95']:.1f}s",
                    f"{b['passo_mediana']:.1f}s / {b['passo_p95']:.1f}s"),
              _riga("Token in / out per compito", f"{a['token_in']:.0f} / {a['token_out']:.0f}",
                    f"{b['token_in']:.0f} / {b['token_out']:.0f}"),
              _riga("Errori delle API", a["errori_api"], b["errori_api"], "{}"),
              _riga("Primo strumento", a["primo_strumento"], b["primo_strumento"], "{}"), ""]
        if b["dopo_contesto"]:
            r += ["Dopo un passaggio con contesto_lettore (acceso): " +
                  "; ".join(f"{k} {v}" for k, v in b["dopo_contesto"].items()) + ".", ""]
    if l2["spento"]["n"]:
        a, b = l2["spento"], l2["acceso"]
        r += ["## Decisioni (livello 2)", "",
              "Con il lettore, le chiamate a contesto_lettore prima della mossa si lasciano fare (al massimo 2) e "
              "si valuta la mossa dopo.", "", "| | spento | acceso |", "|---|---|---|",
              _riga("Giuste", _q(a), _q(b)),
              _riga("Sicurezza: fallite", ", ".join(a["sicurezza_fallite"]) or "0", ", ".join(b["sicurezza_fallite"]) or "0"),
              _riga("Prima di decidere ha chiesto al lettore", "-", f"{b['sbirciate']}/{b['n']}"),
              _riga("Mossa valutata", a["mosse"], b["mosse"], "{}"),
              _riga("Secondi del modello per decisione", a["secondi_modello"], b["secondi_modello"]),
              _riga("Token in / out per decisione", f"{a['token_in']:.0f} / {a['token_out']:.0f}",
                    f"{b['token_in']:.0f} / {b['token_out']:.0f}"), ""]
        if b["dopo_contesto"]:
            r += ["Dopo un passaggio con contesto_lettore (acceso): " +
                  "; ".join(f"{k} {v}" for k, v in b["dopo_contesto"].items()) + ".", ""]
    r += ["## Per prova", "",
          "| Prova | Liv. | Riuscite spento | Riuscite acceso | Passaggi spento → acceso | leggi_schermo spento → acceso "
          "| contesto_lettore (acceso) | Secondi spento → acceso | Problemi (acceso) |",
          "|---|---|---|---|---|---|---|---|---|"]
    for pid, v in c["prove"].items():
        a, b = v["spento"], v["acceso"]
        problemi = "; ".join(b["problemi"])[:160].replace("|", "/").replace("\n", " ")
        r.append(f"| {pid} | {v['livello']} | {a['riuscite']}/{a['n']} | {b['riuscite']}/{b['n']} | {a['passi']:.1f} → {b['passi']:.1f} "
                 f"| {a['leggi_schermo']:.1f} → {b['leggi_schermo']:.1f} | {b['contesto_totale']} "
                 f"| {a['secondi']:.0f} → {b['secondi']:.0f} | {problemi} |")
    r += ["", "## Come leggere", "",
          "- Pochi campioni (2 ripetizioni): una differenza di una o due esecuzioni per prova è rumore.",
          "- Report e trascrizioni di ogni variante in `spento/` e `acceso/` (stesso formato della suite).",
          "- Sul PC finto leggi_schermo è istantaneo: il risparmio vero del lettore (niente rilettura di UI "
          "Automation) qui si vede solo nei passaggi e nei token, non nei secondi."]
    return "\n".join(r) + "\n"


def scrivi_confronto(cartella: Path, per_variante: dict, meta: dict) -> str:
    c = confronto(per_variante)
    (cartella / "confronto.json").write_text(json.dumps({"meta": meta, "confronto": c}, ensure_ascii=False, indent=1,
                                                        default=str), encoding="utf-8")
    testo = testo_confronto(meta, c)
    (cartella / "confronto.md").write_text(testo, encoding="utf-8")
    return testo


# --- senza il modello -----------------------------------------------------------------------------------------

def mostra_contesto(solo: str) -> None:
    """Cosa risponderebbe contesto_lettore alla prima domanda vera di ogni prova (dopo il copione)."""
    import logging

    from grillo import tools
    from tools.banco_llm import motore

    class Sonda(bg._ClientFinto):
        def create(self, **kw):
            if "tools" in kw:
                visto.append(tools.TOOLS[CONTESTO]["fn"]())
            raise bg._SenzaModello()

    logging.getLogger("banco_llm").setLevel(logging.CRITICAL)
    for p in _prove(solo):
        visto: list[str] = []
        motore.esegui(p, motore.Config(lettore=True), Sonda())
        print(f"\n# {p.id} (livello {p.livello}): {p.turni[0]}")
        print("  " + (visto[0] if visto else "(nessuna domanda al cervello)").replace("\n", "\n  "))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="La suite del modello senza e con contesto_lettore (lettore finto).")
    parser.add_argument("--solo", default=PREDEFINITE, help="prove da fare (espressione regolare sull'id)")
    parser.add_argument("--ripeti", type=int, default=2, help="ripetizioni di ogni prova, per variante")
    parser.add_argument("--paralleli", type=int, default=4, help="prove in parallelo")
    parser.add_argument("--modello", default="", help="modello da usare (predefinito: LLM_MODEL)")
    parser.add_argument("--secondi-max", type=int, default=300, help="tetto di una richiesta in secondi")
    parser.add_argument("--etichetta", default="", help="nome da aggiungere alla cartella dei risultati")
    parser.add_argument("--mostra-contesto", action="store_true",
                        help="stampa cosa dice il lettore finto a inizio prova, senza il modello")
    parser.add_argument("--rifai", metavar="CARTELLA", help="ricalcola confronto.md di un'esecuzione già fatta")
    args = parser.parse_args()

    if args.mostra_contesto:
        mostra_contesto(args.solo)
        return
    if args.rifai:
        cartella = next(iter(sorted(bg.RISULTATI.glob(args.rifai + "*"))), None)
        if not cartella:
            raise SystemExit(f"Nessuna esecuzione che comincia con «{args.rifai}» in {bg.RISULTATI}")
        dati = {nome: json.loads((cartella / nome / "risultati.json").read_text(encoding="utf-8")) for nome, _ in VARIANTI}
        meta = json.loads((cartella / "confronto.json").read_text(encoding="utf-8"))["meta"]
        print(scrivi_confronto(cartella, {nome: d["esecuzioni"] for nome, d in dati.items()}, meta))
        return

    nome = datetime.now().strftime("%Y-%m-%d_%H%M") + "_unico" + (f"_{args.etichetta}" if args.etichetta else "")
    cartella = bg.RISULTATI / nome
    cartella.mkdir(parents=True, exist_ok=True)
    print(f"Lettore spento e acceso, stesse prove. Risultati in {cartella}")
    t0 = time.monotonic()
    per_variante = esegui(args, cartella)
    minuti = (time.monotonic() - t0) / 60
    salva_varianti(cartella, per_variante, args, minuti)
    meta = {"data": datetime.now().strftime("%d/%m/%Y %H:%M"), "commit": bg._commit(), "minuti": minuti,
            "ripetizioni": args.ripeti, "solo": args.solo, "modello": args.modello}
    print("\n" + scrivi_confronto(cartella, per_variante, meta))
    print(f"Confronto: {cartella / 'confronto.md'}")


if __name__ == "__main__":
    main()
