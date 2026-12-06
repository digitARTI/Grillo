# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Local choice of the control to use, before the online decider (decider.py).

When a click receives a control described in words and the name is not enough (screen._resolve), the
candidates go to the decider, that is, to an online model: 1 to 5 seconds, sometimes 30. Here
we try first on the PC, in under 10 ms even with 600 controls.

It chooses on its own only when one candidate, and only one, "explains" the goal:
- every content word of the goal is in its label (even with another ending:
  "inoltrare" and "Inoltra"). Control types and generic verbs (button, open...), generic objects
  (mail, message, file...) and the words of the window title are not needed;
- at least one of those words is not generic: "apri la mail" (open the mail) does not say which;
- if more than one explains it, the one with the other words of the goal too wins (the title, the
  control type): "chiudi la scheda di YouTube" (close the YouTube tab) in Chrome is "Chiudi scheda YouTube", not
  "Chiudi scheda Gmail". On a tie the online model decides.
If no candidate explains the goal ("la chat con Paolo Neri", the chat with Paolo Neri, without Paolo among the candidates),
the online model decides, as before: it can answer "none of these", the local choice cannot.
A wrong click made with confidence is worse than a second of waiting.

The model of the meaning of spoken commands (multilingual-e5-small, route.py) is not used here,
even though the research foresaw it (PROGETTO_SCREEN_READER.md, section 5). Measured on 18/11/2026
(tools/bench_choice.py --griglia): the candidates are all between 0.80 and 0.95, the first beats the
second by 0.005-0.06 even when it is wrong, and long entries end up at the bottom ("la chat con
Mario" puts "Mario Rossi, Ci sei domani?, 10:02" sixteenth out of twenty). Put in order with the
words it improves the order of the candidates little, and giving the decider only the first 5 did worse
(11 right out of 17 and 3 timeouts, against 14 out of 18 with all of them).
"""

import functools
import os
import re
import time
from dataclasses import dataclass

from .i18n import current_language
from .languages import profile

# On or off: the setting "smart.local_choice" if there is one, otherwise GRILLO_LOCAL_CHOICE
# (or GRILLO_SCELTA_LOCALE, the 0.1.x name) (1/0), otherwise the DEFAULT. On: in the suite (^s-decisore x 2) same outcome with 8 calls to the
# decider instead of 24, no wrong local choice on the 92 cases of bench_choice, level 3
# tasks unchanged.
DEFAULT = True

_ACCENTS = str.maketrans("àáèéìíòóùú", "aaeeiioouu")
# The words that do not say which control (articles, prepositions, conjunctions) and the generic ones,
# which are not needed and not enough (control types, generic verbs and objects: many have them), are
# those of the language: grillo/languages, control_stopwords and control_generic.


def activate() -> bool:
    try:
        from .settings import SCHEMA, read

        if "smart.local_choice" in SCHEMA:
            return bool(read("smart.local_choice"))
    except Exception:
        pass
    v = os.environ.get("GRILLO_LOCAL_CHOICE", os.environ.get("GRILLO_SCELTA_LOCALE"))
    return DEFAULT if v is None else v.strip().lower() not in ("", "0", "no", "false")


def words(text: str) -> tuple[str, ...]:
    return _words(text, current_language())


@functools.lru_cache(maxsize=20_000)  # the labels come back the same at every reading of the window
def _words(text: str, language: str) -> tuple[str, ...]:
    # The English words too: the goal is written by the model, which reads prompts in English.
    empty_ones = profile(language).control_stopwords | profile("en").control_stopwords
    text = text.lower().translate(_ACCENTS)
    return tuple(w for w in re.findall(r"[a-z]+|\d+", text) if w.isdigit() or (len(w) > 1 and w not in empty_ones))


@functools.lru_cache(maxsize=50_000)
def same_word(a: str, b: str) -> bool:
    """The same word, even with another ending: "inoltrare" and "inoltra", "registrare" and
    "registrazione", "dispositivo" and "dispositivi"; not "commerciale" and "commenti", nor "ora" and "ore"."""
    if a == b:
        return True
    if a.isdigit() or b.isdigit():
        return False
    short = min(len(a), len(b))
    if short < 5:  # short words: only the plural ("team" and "teams")
        return abs(len(a) - len(b)) == 1 and (a.startswith(b) or b.startswith(a))
    return len(os.path.commonprefix([a, b])) >= max(5, short - 2)


def in_common(goal: str, label: str) -> set[str]:
    """The words of the goal that are in the label."""
    own = words(label)
    return {w for w in words(goal) if any(same_word(w, x) for x in own)}


@dataclass
class Choice:
    choice: str | None  # the chosen id, None if the online model must decide
    reason: str         # why it did not choose on its own (for the log)
    ms: float


def choose(goal: str, options: dict[str, str], window: str = "") -> Choice:
    """The control for a goal among the options (id -> label), if it can be said with confidence.
    window: the title, whose words may be missing from the label. The option "none of these"
    is not considered."""
    t0 = time.perf_counter()
    ids = [i for i in options if i != "0"]  # "0": none of these (decider.NONE_OF_THESE)
    if not ids or not goal.strip():
        return Choice(None, "nothing to compare", 0.0)
    ha = {i: in_common(goal, options[i]) for i in ids}
    title = words(window)
    generic = profile().control_generic | profile("en").control_generic
    distinguishing = [w for w in dict.fromkeys(words(goal)) if w not in generic]
    needed = [w for w in distinguishing if not any(same_word(w, t) for t in title)]
    # Who explains the goal: has all the words that matter and at least one that is not generic.
    explain = [i for i in ids if all(w in ha[i] for w in needed) and ha[i] & set(distinguishing)]
    # Among these, who has all the words of the others and some more.
    better = [i for i in explain if all(ha[j] < ha[i] for j in explain if j != i)]
    if not explain:
        without = [w for w in needed if not any(w in ha[i] for i in ids)]
        reason = (f"words no candidate has: {', '.join(without[:4])}" if without
                  else "no candidate has all the words" if needed else "no word that tells them apart")
    elif not better:
        reason = f"{len(explain)} candidates with the same words"
    else:
        reason = ""
    return Choice(None if reason else better[0], reason, (time.perf_counter() - t0) * 1000)
