# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Plays the English words of the built-in list for listening, before and after the rewrite.

    .venv\\Scripts\\python tools\\check_words.py              all the words, one at a time
    .venv\\Scripts\\python tools\\check_words.py --from cloud  resumes from a word
    .venv\\Scripts\\python tools\\check_words.py --list     only prints them, without voice

For each word it first says how it is written and then the rewrite, with the reader voice chosen in the
settings and without the pronunciation dictionary, then waits: Enter if it is fine, x if it needs review (the
voice already said it well, or the rewrite is worse), r to hear it again, q to quit. At the end it prints
the words to review: they are removed or corrected in grillo\\risorse\\pronuncia_inglese.json.
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cliflags import english  # noqa: E402
from grillo import dictionary  # noqa: E402

PAUSE = 0.4  # seconds between the word as written and the rewrite


def arguments(argv: list[str]) -> tuple[str, bool]:
    """(word to resume from, lowercase; list only)."""
    since, listing, rest = "", False, english(argv, {"--elenco": "--list", "--da": "--from"})
    while rest:
        a = rest.pop(0)
        if a == "--list":
            listing = True
        elif a == "--from" and rest:
            since = rest.pop(0).strip().lower()
        else:
            raise SystemExit(__doc__)
    return since, listing


def index_from(voices: list[dict], since: str) -> int:
    """The position to resume from: the word, or the first one that comes after it in alphabetical order."""
    return next((i for i, v in enumerate(voices) if v["written"] >= since), len(voices))


def listen(voices: list[dict]) -> list[dict]:
    """Says every voice and asks how it went. Returns the ones to review."""
    from grillo import events  # noqa: F401  multithreaded COM, as in the reader
    from grillo.speech import Speaker

    voice = Speaker()  # without dictionary: the written word must sound as it is
    to_review = []
    for n, v in enumerate(voices, 1):
        print(f"{n}/{len(voices)}  {v['written']} -> {v['spoken']}")
        while True:
            voice.say(v["written"], force=True)
            voice.wait_for()
            time.sleep(PAUSE)
            voice.say(v["spoken"], force=True)
            voice.wait_for()
            answer = input("  Invio va bene, x da rivedere, r risenti, q esci: ").strip().lower()
            if answer != "r":
                break
        if answer == "q":
            break
        if answer == "x":
            to_review.append(v)
    return to_review


def main(argv: list[str] | None = None) -> int:
    since, listing = arguments(sys.argv[1:] if argv is None else argv)
    voices = sorted(dictionary.read_built_in(), key=lambda v: v["written"])
    voices = voices[index_from(voices, since):]
    if listing:
        for v in voices:
            print(f"{v['written']} -> {v['spoken']}")
        return 0
    to_review = listen(voices)
    print(f"\nTo review: {len(to_review)}")
    for v in to_review:
        print(f"{v['written']} -> {v['spoken']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
