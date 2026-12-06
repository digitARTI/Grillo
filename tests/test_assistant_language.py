# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant in both languages: the prompts are English and name the language of the reply, the
messages for the user go through the catalog, and the parts that read text back (tool results, the model's
answers) look for the same English text the prompts and the tools now write."""

import pytest

from grillo import i18n
from grillo.languages import profile


@pytest.fixture
def language():
    def use(code):
        i18n.set_language(code)
    yield use
    i18n._reset()


def test_language_names():
    assert profile("en").llm_language_name == "English"
    assert profile("it").llm_language_name == "Italian"


def test_decider_question_is_recognized():
    pytest.importorskip("httpx")
    from grillo import decider

    q = decider.QUESTION.format("send the mail")
    assert decider._QUESTION.fullmatch(q).group(1) == "send the mail"


def test_local_choice_skips_none_of_these():
    from grillo import choice

    s = choice.choose("Invia", {"1": "button «Invia»", "2": "button «Elimina»", "0": "none of these"})
    assert s.choice == "1"
    # English words that do not say which control: «the ... button» is enough for the only Send button.
    s = choice.choose("the Send button", {"1": "button «Send»", "2": "button «Delete»"})
    assert s.choice == "1"


def _llm():
    for m in ("openai", "PIL", "psutil", "win32gui"):
        pytest.importorskip(m)
    from grillo import llm, screen

    return llm, screen


@pytest.mark.parametrize("code, name", [("en", "English"), ("it", "Italian")])
def test_system_prompt_names_the_language(language, code, name):
    llm, _ = _llm()
    language(code)
    text = llm.SYSTEM.format(user="u", language=profile().llm_language_name, now="now", where="", plan="",
                             journal="")
    assert f"Always reply in {name}." in text or f"Always reply in {name}," in text
    assert "italiano" not in text.lower()


def test_effect_and_journal_speak_the_same_words():
    llm, screen = _llm()

    def snap(controls, focus=""):
        return screen.Snapshot(1, "Win", (0, 0, 100, 100),
                               [screen.Control(i, k, n, (0, 0, 10, 10), None) for i, (k, n) in enumerate(controls)],
                               focus)

    a = snap([("pulsante", "Invia")])
    effect = screen.effect(a, a)
    assert effect.startswith("Effect: no visible change")
    b = llm.Brain(None, confirm=lambda t: True, on_tool=lambda n: None)
    b._note("click", {"number": 3}, "Clicked [3] button «Invia» in «Win»\n" + effect)
    assert b._journal[-1]["esito"] == "no effect"
    assert b._journal[-1]["azione"] == "click on button «Invia»"
    b._note("press_keys", {"keys": "x"}, "Unknown key in 'x'")
    assert b._journal[-1]["esito"] == "failed"
    # A click on the field that already had the focus: nothing visible, as expected.
    after = snap([("campo di testo", "Cerca")], focus="text field «Cerca»")
    assert llm._expected_silence("click", {}, "Clicked [5] text field «Cerca» in «Win»", after)
    assert snap([("pulsante", "Invia")]).controls[0].label() == "button «Invia»"


def test_confirmations_are_messages(language):
    llm, screen = _llm()
    from grillo import tools

    language("it")
    assert tools.describe_call("run_powershell", {"command": "dir"}) == "Eseguo: dir"
    assert tools.describe_call("shutdown_pc", {"action": "riavvia"}) == "Riavvio il PC"
    language("en")
    assert tools.describe_call("run_powershell", {"command": "dir"}) == "Run: dir"
    assert tools.describe_call("shutdown_pc", {"action": "sospendi"}) == "Put the PC to sleep"


def test_plan_stop_message(language):
    llm, _ = _llm()
    b = llm.Brain(None, confirm=lambda t: True, on_tool=lambda n: None)
    b._create_plan(["Apri Outlook", "Leggi la mail"])
    language("it")
    assert b._stop_stuck().startswith("Mi sono bloccato al passo 1, Apri Outlook:")
    language("en")
    b._create_plan(["Open Outlook"])
    assert b._stop_stuck().startswith("I got stuck at step 1, Open Outlook:")


def test_unknown_name_in_any_language(monkeypatch):
    pytest.importorskip("win32gui")
    from grillo import understand

    for answer, expected in ((("Cerca", True), "Cerca"), (("Non so.", True), ""), (("I don't know", True), ""),
                             (("UNKNOWN", True), ""), (("The model did not answer.", False), "")):
        monkeypatch.setattr(understand, "_ask", lambda *a, r=answer, **k: r)
        assert understand.name_from("pulsante", "data:") == expected


@pytest.mark.parametrize("answer, expected", [
    ("B", "2"), ("B.", "2"), ("**B**", "2"), ("I think B", "2"), ("A good fit is C", "3"),
    ("A", "1"), ("I", "9"), ("Not A, it is B", None), ("none", None), ("", None),
])
def test_decider_reads_the_letter(answer, expected):
    pytest.importorskip("httpx")
    from grillo import decider

    letters = dict(zip("ABCDEFGHI", "123456789"))
    got = decider._letter(answer, letters)
    assert (letters[got] if got else None) == expected


@pytest.mark.parametrize("code, multi, simple", [
    ("en", "open Outlook then reply to Mario", "open Outlook"),
    ("it", "apri Outlook poi rispondi a Mario", "apri Outlook"),
])
def test_several_actions_hint(language, code, multi, simple):
    llm, _ = _llm()
    language(code)
    assert llm._looks_complex(multi)
    assert not llm._looks_complex(simple)


def test_multi_step_words_in_both_profiles():
    assert profile("it").multi_step_words == ("poi", "dopo", "quindi", "infine", "successivamente", "alla fine")
    assert "then" in profile("en").multi_step_words
