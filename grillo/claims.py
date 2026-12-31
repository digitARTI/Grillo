# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""What the answer of the assistant says it pressed, sent or booked, against what was really done. A model can stop
half way and say «I pressed Book» all the same (gpt-oss did): who does not see the screen would believe it.

The words are those of the language in use (languages/, ClaimWords). In doubt nothing is said: a claim that is not
recognized leaves things as they were, while a wrong correction would make a true answer sound false."""

import re
from dataclasses import dataclass, field

from .languages import ClaimWords

_SENTENCE = re.compile(r"(?<=[.!?…;])\s+|\n+")
_QUOTED = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"]*\"")


@dataclass
class Presses:
    """The presses of a request."""
    names: set[str] = field(default_factory=set)  # of the controls clicked, fields too
    seen: set[str] = field(default_factory=set)  # of the controls that were on the screen
    buttons: bool = False  # something that is not a field was clicked
    wrote: bool = False  # a text was written
    others: bool = False  # keys, a command, a program: they may have pressed anything


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def _first(text: str, names: set[str]) -> str:
    """The name that comes first in a text, the longest one if two start there; '' if there is none."""
    text = f" {_words(text)} "
    found = [(text.find(f" {w} "), -len(w), n) for n in names if (w := _words(n)) and f" {w} " in text]
    return min(found)[2] if found else ""


def _same(a: str, b: str) -> bool:
    a, b = f" {_words(a)} ", f" {_words(b)} "
    return a in b or b in a


def false_claims(answer: str, done: Presses, words: ClaimWords) -> list[str]:
    """The controls that the answer says were pressed and were not; '' for a press or a deed without a known name."""
    if done.others:
        return []
    out = []
    for sentence in _SENTENCE.split(answer):
        if sentence.rstrip().endswith("?"):
            continue
        quoted = [m.span() for m in _QUOTED.finditer(sentence)]
        verbs = [m for m in re.finditer(rf"\b(?:(?P<press>{words.pressed})|{words.done})\b", sentence, re.I)
                 if not any(a < m.start() < b for a, b in quoted)]
        for i, verb in enumerate(verbs):
            head = sentence[:verb.start()]
            starts = list(re.finditer(rf"\b(?:{words.me}|(?P<passive>{words.passive}))\b", head, re.I))
            if not starts:
                continue
            start = starts[-1]
            if re.search(rf"\b(?:{words.denied})\b", head[start.start():], re.I) or re.search(
                    rf"\b(?:{words.denied})\b\W*(?:\w{{1,2}}\W+)?$", head[:start.start()], re.I):
                continue
            if not verb["press"]:
                # «The mail was sent yesterday» only tells what is on the screen, unless it was working on it.
                if not done.buttons and not (start["passive"] and not (done.names or done.wrote)):
                    out.append("")
                continue
            tail = sentence[verb.end():verbs[i + 1].start() if i + 1 < len(verbs) else None]
            name = _first(head[:start.start()] if start["passive"] else tail, done.names | done.seen)
            if name and not any(_same(name, n) for n in done.names):
                out.append(name)
            elif not name and not done.names:
                out.append("")
    return list(dict.fromkeys(out))
