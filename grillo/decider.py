# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Quick decider: chooses one option among a few, for example which control to click.

Three engines, chosen with the decider.engine setting (DECIDER):
  local   on the PC, a reranker (local_decider.py): no network, the screen text stays on the
          PC (the default since 20/11/2026). If it is not sure it answers "none" and the candidates go
          back to the brain
  llm     a language model, with a multiple-choice question. It is the brain's own,
          or another one given by DECIDER_PROVIDER / DECIDER_MODEL
  jev     TypeSafe Jev in the cloud: the screen text leaves the PC
For the choice of a control (QUESTION) the rule on the words is tried first (choice.py, if
on): when a single candidate has the words of the goal, the answer is immediate.
"""

import logging
import re
import string
import time

import httpx

from . import choice
from .config import CONFIG
from .private_log import said

log = logging.getLogger("grillo.decider")

# The question from screen._resolve, the state that goes with it and the option "none of these" (id "0"): they are
# for the model, so in English like all prompts.
QUESTION = "Which control should be used for: {}?"
_QUESTION = re.compile(r"Which control should be used for: (.+?)\?", re.S)
STATE = "Window: {}"
NONE_OF_THESE = "none of these"
_SYSTEM = "Reply only with the letter of the right option."


class Decision:
    def __init__(self, choice: str, confidence: float, seconds: float, engine: str):
        self.choice, self.confidence, self.seconds, self.engine = choice, confidence, seconds, engine

    def __repr__(self) -> str:
        return f"{self.choice} ({self.confidence:.2f}, {self.seconds:.2f}s, {self.engine})"


def choose(state: str, question: str, options: dict[str, str], locale: bool = True,
           engine: str | None = None) -> Decision:
    """options: id -> description. Returns the chosen id and how sure it is (0..1).
    locale: tries the rule on the words first, if the question is QUESTION (whoever has already tried it on all
    the controls of the window passes False: on a part only, one candidate can look like the only one).
    engine: the one to use instead of the setting (the suite's contract measures "llm")."""
    t0 = time.monotonic()
    m = _QUESTION.fullmatch(question.strip())
    if locale and m and choice.activate():
        prefix = STATE.format("")
        window = state.removeprefix(prefix) if state.startswith(prefix) else ""
        try:
            s = choice.choose(m.group(1), options, window)
        except Exception:
            log.exception("Local choice failed")
            s = None
        if s and s.choice:
            d = Decision(s.choice, 0.9, time.monotonic() - t0, "regola")  # conventional confidence, like _llm
            log.info("Local decision on %d options: %r", len(options), d)
            return d
        if s:
            log.info("Local choice: the engine decides (%s)", s.reason)
    used_engine = engine or CONFIG.decider
    if used_engine == "local":
        chosen, conf = _locale(m.group(1) if m else question, options)
    elif used_engine == "jev":
        chosen, conf = _jev(state, question, options)
    else:
        used_engine = "llm"
        chosen, conf = _llm(state, question, options)
    d = Decision(chosen, conf, time.monotonic() - t0, used_engine)
    log.info("Decision %s on %d options: %r", used_engine, len(options), d)
    return d


def _locale(goal: str, options: dict[str, str]) -> tuple[str, float]:
    """The reranker on the PC. If the model is missing or it is not sure: "0" with confidence 0, and the brain decides."""
    from . import local_decider

    if not local_decider.available():
        log.warning("Local decider: model %s missing in %s", local_decider.model(), local_decider.folder())
        return "0", 0.0
    s = local_decider.choose(goal, options)
    log.info('Local decider for "%s": %s (first %.2f, gap %.2f, %.0f ms; best %s)', said(goal),
             s.choice or "none", s.score, s.gap, s.ms,
             ", ".join(f"{said(options[k], 30)}={p:.2f}" for k, p in s.order[:3]))
    return (s.choice, max(s.score, 0.5)) if s.choice else ("0", 0.0)


def _jev(state: str, question: str, options: dict[str, str]) -> tuple[str, float]:
    if not CONFIG.typesafe_api_key:
        raise RuntimeError("TYPESAFE_API_KEY is missing from .env")
    url, model = CONFIG.typesafe_url, CONFIG.jev_model
    headers = {"Authorization": f"Bearer {CONFIG.typesafe_api_key}"}
    body = {"state": state, "model": model,
            "questions": {"scelta": {"type": "choice", "instructions": question, "criteria": options}}}
    r = httpx.post(url.rstrip("/") + "/v1/systemone", json=body, headers=headers, timeout=CONFIG.decider_timeout)
    r.raise_for_status()
    answer = r.json()["answers"]["scelta"]
    return answer["choice"], float(answer.get("confidence", 0))


def _llm(state: str, question: str, options: dict[str, str]) -> tuple[str, float]:
    from . import llm, provider

    ids = list(options)[: len(string.ascii_uppercase)]
    letters = dict(zip(string.ascii_uppercase, ids))
    listing = "\n".join(f"{l}) {options[i]}" for l, i in letters.items())
    # The reasoning sometimes drags on for tens of seconds: beyond DECIDER_TIMEOUT it gives up
    # and the candidates go back to the model that plans.
    api = llm.client("decisore").with_options(timeout=CONFIG.decider_timeout, max_retries=0)
    r = provider.create(
        api, "decisore", **provider.arguments("decisore", 2048),
        messages=[{"role": "system", "content": _SYSTEM},
                  {"role": "user", "content": f"{state}\n\n{question}\n\n{listing}"}])
    letter = _letter(r.choices[0].message.content or "", letters)
    if letter is None:
        return ids[0], 0.0
    return letters[letter], 0.9  # an LLM gives no probabilities: conventional confidence


def _letter(answer: str, letters) -> str | None:
    """The letter of the option in the decider's answer, None if there is none or if it is ambiguous.

    First an answer made only of the letter ("B", "B.", "**B**"). Otherwise the isolated capitals that are
    options, except "I" and "A" used as English words (followed by a lowercase word: "I think B",
    "A good fit is C"). If different letters remain the answer is ambiguous: no decision."""
    answer = re.sub(r"<think>.*?</think>", "", answer, flags=re.S)
    bare = answer.strip().strip("*_`.,:;!?()[]{}\"'«» \t\n")
    if len(bare) == 1 and bare in letters:
        return bare
    found = []
    for m in re.finditer(r"(?<![A-Za-z0-9])([A-Z])(?![A-Za-z0-9'’])", answer):
        c = m.group(1)
        if c in "IA" and re.match(r"\s+[a-z]", answer[m.end():]):
            continue  # "I think", "A good fit": words, not options
        if c in letters:
            found.append(c)
    return found[-1] if len(set(found)) == 1 else None
