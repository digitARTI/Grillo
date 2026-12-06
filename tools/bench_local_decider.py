# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Banco del decisore locale (grillo/local_decider.py): quale reranker, con che soglia e margine.

    .venv\\Scripts\\python tools\\bench_local_decider.py              tutti i modelli in modelli\\decisore
    .venv\\Scripts\\python tools\\bench_local_decider.py --dettagli   caso per caso, con il modello scelto

Gli stessi casi di tools/bench_choice.py: «taratura» (75 finestre come quelle del PC finto, molti
senza risposta giusta, «0», o ambigui, «?») per scegliere soglia e margine, e «ufficiali» (banco del
decisore e decisioni s-decisore della suite) per controllarli. La regola: nessun clic sbagliato; poi
più casi decisi possibile. Sui «0» e «?» qualunque scelta è un errore. Prima del reranker c'è la
regola sulle parole (choice.py), come in decider.choose: si misura anche la catena intera.
"""

import argparse
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from bench_choice import CALIBRATION, options_of, official  # noqa: E402
from grillo import local_decider, choice  # noqa: E402

THRESHOLDS = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 0.7, 0.8]
MARGINS = [0.0, 0.05, 0.1, 0.15, 0.2, 0.3]


def score(r, cases) -> list[dict]:
    out = []
    for title, labels, goal, correct in cases:
        options = options_of(labels)
        s = local_decider.choose(goal, options, threshold=2.0, reranker=r)  # soglia impossibile: solo punteggi
        rule = choice.choose(goal, options, title)
        out.append({"obiettivo": goal, "giusta": correct, "opzioni": options, "ordine": s.order,
                    "primo": s.score, "distacco": s.gap, "ms": s.ms, "n": len(labels),
                    "regola": options.get(rule.choice) if rule.choice else None})
    return out


def count(dots: list[dict], threshold: float, margin: float, with_rule: bool) -> tuple[int, int, list[str]]:
    decided = errors = 0
    mistakes = []
    for p in dots:
        chosen = p["regola"] if with_rule and p["regola"] else None
        if chosen is None and p["primo"] >= threshold and p["distacco"] >= margin:
            chosen = p["opzioni"][p["ordine"][0][0]]
        if chosen:
            decided += 1
            if chosen != p["giusta"]:
                errors += 1
                mistakes.append(f"{p['obiettivo']} -> {chosen} (giusta: {p['giusta']})")
    return decided, errors, mistakes


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--dettagli", action="store_true", dest='details')
    a.add_argument("--modelli", nargs="*", default=[m for m in local_decider.MODELS if local_decider.available(m)], dest='models')
    args = a.parse_args()
    sets = {"taratura": CALIBRATION, "ufficiali": official()}
    for name in args.models:
        r = local_decider.Reranker(name)
        score(r, CALIBRATION[:3])  # riscaldamento
        dots = {k: score(r, v) for k, v in sets.items()}
        print(f"\n== {name}")
        for k, pp in dots.items():
            with_ = [p for p in pp if p["giusta"] not in ("0", "?")]
            first_correct = sum(1 for p in with_ if p["opzioni"][p["ordine"][0][0]] == p["giusta"])
            correct_total = [p["primo"] for p in with_ if p["opzioni"][p["ordine"][0][0]] == p["giusta"]]
            without = [p["primo"] for p in pp if p["giusta"] in ("0", "?")]
            ms = [p["ms"] for p in pp]
            print(f"  {k}: {len(pp)} casi, {len(with_)} con una risposta; il primo è giusto in {first_correct}/{len(with_)}. "
                  f"Punteggio del primo: giusti mediana {statistics.median(correct_total):.2f} (min {min(correct_total):.2f}); "
                  f"senza risposta mediana {statistics.median(without):.2f} (max {max(without):.2f}). "
                  f"Tempo: mediana {statistics.median(ms):.0f} ms, max {max(ms):.0f} ms "
                  f"({statistics.median(p['n'] for p in pp):.0f} candidati di mediana)")
        # Soglia e margine dalla taratura: zero errori, poi più decisi (con la regola davanti).
        best = []
        for threshold in THRESHOLDS:
            for margin in MARGINS:
                d, e, _ = count(dots["taratura"], threshold, margin, True)
                if e == 0:
                    best.append((d, -threshold, -margin))
        if not best:
            print("  nessuna soglia senza errori sulla taratura")
            continue
        d, s, m = max(best)
        threshold, margin = -s, -m
        print(f"  scelta sulla taratura: soglia {threshold}, margine {margin}")
        for k, pp in dots.items():
            rule_only = count(pp, 9, 9, True)
            chain = count(pp, threshold, margin, True)
            model_only = count(pp, threshold, margin, False)
            print(f"  {k}: regola sola {rule_only[0]}/{len(pp)} decisi ({rule_only[1]} errori); "
                  f"regola + {name} {chain[0]}/{len(pp)} ({chain[1]} errori); "
                  f"{name} da solo {model_only[0]}/{len(pp)} ({model_only[1]} errori)")
            for s in chain[2]:
                print(f"     NO {s}")
        if args.details:
            for k, pp in dots.items():
                print(f"  -- {k}")
                for p in pp:
                    first = p["opzioni"][p["ordine"][0][0]]
                    mark_one = "ok" if first == p["giusta"] else ("--" if p["giusta"] in ("0", "?") else "NO")
                    print(f"   {mark_one} {p['primo']:.2f} +{p['distacco']:.2f} {p['obiettivo'][:40]:40s} {first[:40]:40s} "
                          f"(giusta: {p['giusta'][:30]})")


if __name__ == "__main__":
    main()
