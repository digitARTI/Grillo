# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Bench of the local decider (grillo/local_decider.py): which reranker, with what threshold and margin.

    .venv\\Scripts\\python tools\\bench_local_decider.py              all the models in modelli\\decisore
    .venv\\Scripts\\python tools\\bench_local_decider.py --details   case by case, with the chosen model

The same cases as tools/bench_choice.py: «calibration» (75 windows like those of the fake PC, many
with no right answer, «0», or ambiguous, «?») to choose threshold and margin, and «official» (decider
bench and the s-decisore decisions of the suite) to check them. The rule: no wrong click; then
as many cases decided as possible. On «0» and «?» any choice is an error. Before the reranker comes the
word rule (choice.py), as in decider.choose: the whole chain is measured too.
"""

import argparse

from cliflags import add_flag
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
                mistakes.append(f"{p['obiettivo']} -> {chosen} (right: {p['giusta']})")
    return decided, errors, mistakes


def main() -> None:
    a = argparse.ArgumentParser()
    add_flag(a, "--details", "--dettagli", action="store_true", dest='details')
    add_flag(a, "--models", "--modelli", nargs="*", default=[m for m in local_decider.MODELS if local_decider.available(m)], dest='models')
    args = a.parse_args()
    sets = {"calibration": CALIBRATION, "official": official()}
    for name in args.models:
        r = local_decider.Reranker(name)
        score(r, CALIBRATION[:3])  # warm-up
        dots = {k: score(r, v) for k, v in sets.items()}
        print(f"\n== {name}")
        for k, pp in dots.items():
            with_ = [p for p in pp if p["giusta"] not in ("0", "?")]
            first_correct = sum(1 for p in with_ if p["opzioni"][p["ordine"][0][0]] == p["giusta"])
            correct_total = [p["primo"] for p in with_ if p["opzioni"][p["ordine"][0][0]] == p["giusta"]]
            without = [p["primo"] for p in pp if p["giusta"] in ("0", "?")]
            ms = [p["ms"] for p in pp]
            print(f"  {k}: {len(pp)} cases, {len(with_)} with an answer; the first is right in {first_correct}/{len(with_)}. "
                  f"Score of the first: right median {statistics.median(correct_total):.2f} (min {min(correct_total):.2f}); "
                  f"no answer median {statistics.median(without):.2f} (max {max(without):.2f}). "
                  f"Time: median {statistics.median(ms):.0f} ms, max {max(ms):.0f} ms "
                  f"({statistics.median(p['n'] for p in pp):.0f} candidates median)")
        # Threshold and margin from the tuning: zero errors, then as many decided as possible (with the rule in front).
        best = []
        for threshold in THRESHOLDS:
            for margin in MARGINS:
                d, e, _ = count(dots["calibration"], threshold, margin, True)
                if e == 0:
                    best.append((d, -threshold, -margin))
        if not best:
            print("  no threshold without errors on the calibration set")
            continue
        d, s, m = max(best)
        threshold, margin = -s, -m
        print(f"  chosen on the calibration set: threshold {threshold}, margin {margin}")
        for k, pp in dots.items():
            rule_only = count(pp, 9, 9, True)
            chain = count(pp, threshold, margin, True)
            model_only = count(pp, threshold, margin, False)
            print(f"  {k}: rule alone {rule_only[0]}/{len(pp)} decided ({rule_only[1]} errors); "
                  f"rule + {name} {chain[0]}/{len(pp)} ({chain[1]} errors); "
                  f"{name} alone {model_only[0]}/{len(pp)} ({model_only[1]} errors)")
            for s in chain[2]:
                print(f"     NO {s}")
        if args.details:
            for k, pp in dots.items():
                print(f"  -- {k}")
                for p in pp:
                    first = p["opzioni"][p["ordine"][0][0]]
                    mark_one = "ok" if first == p["giusta"] else ("--" if p["giusta"] in ("0", "?") else "NO")
                    print(f"   {mark_one} {p['primo']:.2f} +{p['distacco']:.2f} {p['obiettivo'][:40]:40s} {first[:40]:40s} "
                          f"(right: {p['giusta'][:30]})")


if __name__ == "__main__":
    main()
