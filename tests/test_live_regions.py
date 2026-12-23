# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live regions on Windows (grillo/events.py): what is said when one changes, when, and if it interrupts. With fake
UI Automation elements, so it runs on every system."""

from types import SimpleNamespace

import pytest

from grillo import events
from grillo.i18n import _, ngettext

TEXT, LINK, GROUP = 50020, 50005, 50026


class Node:
    def __init__(self, kind=GROUP, name="", children=(), rid=None, **properties):
        self.kind, self.name, self.children = kind, name, list(children)
        self.rid = rid or (id(self),)
        self.values = {30003: kind, 30005: name, 30101: "", 30102: "", 30135: 0}
        self.values.update({{"role": 30101, "aria": 30102, "live": 30135}[k]: v for k, v in properties.items()})
        self.CachedControlType, self.CachedName = kind, name

    def BuildUpdatedCache(self, request):
        return self

    def GetCachedPropertyValue(self, pid):
        return self.values[pid]

    def GetCachedChildren(self):
        if not self.children:
            return None
        return SimpleNamespace(Length=len(self.children), GetElement=self.children.__getitem__)

    def GetRuntimeId(self):
        return self.rid


def text(name):
    return Node(TEXT, name)


def region(*children, aria="live=polite", live=1, **more):
    return Node(children=children, rid=(1,), aria=aria, live=live, **more)


@pytest.fixture
def regions():
    said = []
    r = events.LiveRegions(None, lambda words, pid, t, source: said.append((words, source.get("assertive", False))),
                           lambda el: {"tipo": el.CachedControlType, "nome": el.CachedName, "padre": 0})

    def change(el, at, pid=5):
        r.changed(el, pid, at)
        r.late(at + events.REGION_SETTLE + events.REGION_EVERY)

    return SimpleNamespace(change=change, said=said, object=r)


def test_only_what_is_added_to_a_chat_is_said(regions):
    old = [text(f"message {i}") for i in range(300)]
    regions.change(region(*old), 10)
    regions.change(region(*old, text("the new one")), 20)
    assert regions.said[-1] == ("the new one", False)


def test_the_first_time_the_opening_is_said_within_the_limit(regions):
    regions.change(region(*[text("word") for _ in range(300)]), 10)
    assert len(regions.said[0][0].replace(f". {skipped(180)}.", "")) <= 600


def test_an_atomic_region_is_said_whole(regions):
    atomic = "live=polite;atomic=true"
    regions.change(region(text("Total"), text("3"), aria=atomic), 10)
    regions.change(region(text("Total"), text("3"), text("euro"), aria=atomic), 20)
    assert regions.said[-1][0] == "Total 3 euro"


@pytest.mark.parametrize("values", ({"live": 2}, {"aria": "live=assertive", "live": 0},
                                    {"role": "alert", "aria": "", "live": 0}))
def test_an_assertive_region_interrupts(regions, values):
    regions.change(region(text("Error"), **values), 10)
    assert regions.said == [("Error", True)]


@pytest.mark.parametrize("aria", ("live=off", "live=polite;busy=true"))
def test_a_region_that_is_off_or_busy_says_nothing(regions, aria):
    regions.change(region(text("loading"), aria=aria), 10)
    assert regions.said == []


def test_a_link_is_said_by_its_name_once(regions):
    link = Node(LINK, "Read more", children=[text("Read"), text("more")])
    regions.change(region(text("News."), link), 10)
    assert regions.said[0][0] == "News. Read more"


def test_a_labelled_web_region_says_its_contents_and_a_native_one_its_name(regions):
    regions.change(region(text("hello"), name="Chat"), 10)
    native = Node(GROUP, "3 results", children=[text("inside")])
    regions.change(native, 20)
    assert [words for words, _ in regions.said] == ["hello", "3 results"]


def test_changes_close_together_are_read_once_when_the_region_settles(regions):
    r, el = regions.object, region(text("Hel"))
    r.changed(el, 5, 10.0)
    r.late(10.05)
    assert regions.said == [] and r.next_due() == pytest.approx(10.0 + events.REGION_SETTLE)
    el.children = [text("Hello")]
    r.changed(el, 5, 10.1)
    r.late(10.3)
    assert [words for words, _ in regions.said] == ["Hello"]
    assert r.next_due() is None


def test_the_same_text_is_said_again_only_after_a_while(regions):
    el = region(text("Saved"))
    for at in (10, 11.5, 20):
        regions.change(el, at)
    assert [words for words, _ in regions.said] == ["Saved", "Saved"]


def test_the_first_change_of_a_log_says_its_last_entry_not_the_old_ones(regions):
    # On Windows nothing says that a region was there before its first change: in a log, what is new is at the end.
    regions.change(region(*[text(f"message {i}") for i in range(60)], role="log"), 10)
    assert regions.said[0][0] == "message 59"


ERRORS = [f"Field {i}: this value is not valid, write it again please" for i in range(12)]


def skipped(n):
    return ngettext("{n} item skipped", "{n} items skipped", n).format(n=n)


@pytest.mark.parametrize("values", ({}, {"aria": "live=assertive", "live": 2}, {"role": "alert"},
                                    {"aria": "live=polite;atomic=true"}))
@pytest.mark.parametrize("emptied", (False, True))
def test_a_form_with_many_errors_says_how_many_were_skipped(regions, language, values, emptied):
    if emptied:  # the form that clears its errors before it checks again
        regions.change(region(**values), 1)
    regions.change(region(*map(text, ERRORS), **values), 10)
    assert regions.said[0][0] == f"{' '.join(ERRORS[:9])}. {skipped(2)}. {ERRORS[11]}"
    if language == "it":
        assert "please. 2 elementi saltati. Field 11" in regions.said[0][0]


@pytest.mark.parametrize("errors", (ERRORS, ERRORS[:11]))
def test_a_form_filled_again_is_heard_though_the_browser_kept_quiet_when_it_was_emptied(regions, errors):
    # Edge has no event for what is removed (seen live): the same texts, or fewer, but in new elements.
    title = text("Errors")
    regions.change(region(title, *map(text, ERRORS)), 10)
    regions.change(region(title, *map(text, errors)), 20)
    assert len(regions.said) == 2
    assert regions.said[1][0] == f"Errors {' '.join(ERRORS[:9])}. {skipped(len(errors) - 10)}. {errors[-1]}"


def test_a_long_region_whose_elements_are_the_same_stays_silent(regions):
    old = [text(f"message {i}") for i in range(300)]
    regions.change(region(*old), 10)
    regions.change(region(*old), 20)
    regions.change(region(*old[:-1], text("message 299")), 30)  # one drawn again
    regions.change(region(*old[:-1]), 40)  # one removed
    assert len(regions.said) == 1


def test_an_error_fixed_says_again_how_many_were_skipped(regions):
    regions.change(region(*map(text, ERRORS)), 10)
    regions.change(region(*map(text, ERRORS[1:])), 20)
    assert regions.said[1][0] == f"{' '.join(ERRORS[1:10])}. {skipped(1)}. {ERRORS[11]}"
    assert skipped(1) == "1 elemento saltato"


def test_many_errors_added_under_a_title_say_how_many_were_skipped(regions):
    regions.change(region(text("Errors")), 10)
    regions.change(region(text("Errors"), *map(text, ERRORS)), 20)
    assert regions.said[1][0] == f"{' '.join(ERRORS[:9])}. {skipped(2)}. {ERRORS[11]}"


def test_what_is_skipped_is_counted_in_the_whole_region(regions):
    # It can be a chat that was already there (the new message is at the end) or one filled now: nothing tells.
    old = [f"message {i}" for i in range(300)]
    regions.change(region(*map(text, old)), 10)
    start, end = regions.said[0][0].split(f". {skipped(245)}. ")
    assert start == " ".join(old[:54]) and end == "message 299"


@pytest.mark.parametrize("length", (100, 116))
def test_a_long_new_message_at_the_end_is_said_whole(regions, length):
    message = "NEW " + "word " * length + "END"
    old = [f"old message {i}" for i in range(100)]
    regions.change(region(*map(text, [*old, message])), 10)
    words = regions.said[0][0]
    assert words.startswith("old message 0 old message 1 ") and words.endswith(f". {message}")


def test_a_long_text_after_its_title_is_said_with_the_title(regions):
    regions.change(region(text("Terms"), text("word " * 200)), 10)
    assert regions.said[0][0] == "Terms " + ("word " * 200)[:600].rstrip()


@pytest.mark.parametrize("values", ({}, {"role": "alert"}))
@pytest.mark.parametrize("known", (False, True))
def test_a_long_text_before_a_button_is_said_as_far_as_it_fits(regions, language, values, known):
    if known:  # added at the end of a region already read
        regions.change(region(text("Chat"), **values), 1)
    answer = " ".join(f"word{i}" for i in range(90))  # 710 characters
    start = [text("Chat")] if known else []
    regions.change(region(*start, text(answer), Node(50000, "Copy"), **values), 10)
    said, end = regions.said[-1][0].split(f". {_('Text cut short')}. ")
    assert end == "Copy"  # said in part: not one of the skipped
    assert answer.startswith(said + " ") and 580 < len(said) <= 596
    if language == "it":
        assert "Testo interrotto. Copy" in regions.said[-1][0]


def test_of_two_halves_just_too_long_only_a_word_is_lost(regions):
    one, two = ("one " * 75).strip() + "s", ("two " * 75).strip() + "s"
    regions.change(region(text(one), text(two)), 10)
    assert len(one) == 300
    assert regions.said[0][0] == f"{one[:295]}. {_('Text cut short')}. {two}"


def test_after_a_text_said_in_part_the_whole_ones_missing_are_counted(regions):
    long = "word " * 200
    regions.change(region(text("Title"), text(long), text("a"), text("b"), text("Close")), 10)
    words = regions.said[0][0]
    assert words.startswith("Title word word ")
    assert words.endswith(f"word. {_('Text cut short')}. {skipped(2)}. Close")


def test_a_long_text_without_spaces_is_cut_all_the_same(regions):
    regions.change(region(text("x" * 700), text("Close")), 10)
    assert regions.said[0][0].startswith("x" * 500)


def test_what_fits_is_said_whole_without_a_count(regions):
    regions.change(region(*map(text, ERRORS[:10])), 10)
    assert regions.said[0][0] == " ".join(ERRORS[:10])


def test_the_reader_says_a_shortened_region_to_its_end(regions, monkeypatch):
    """The reader has a limit of its own on what an application says: the notes and the last item are at the end."""
    rd = pytest.importorskip("grillo.reader")
    monkeypatch.setattr(rd, "front_processes", lambda: {5})
    said, shown = [], []
    reader = SimpleNamespace(_announced={}, _spoken_by_apps={}, module=SimpleNamespace(announcement=lambda source: False),
                             voice=SimpleNamespace(say=lambda text, **how: said.append(text)),
                             braille=SimpleNamespace(message=lambda text, t: shown.append(text)))
    old, message = [f"old message {i}" for i in range(100)], "NEW " + "word " * 118 + "END"
    regions.change(region(*map(text, [*old, message])), 10)
    rd.Reader._announcement(reader, regions.said[0][0], 5, 0.0, source={})
    assert said == shown == [regions.said[0][0]] and said[0].endswith("word END")


def test_a_named_part_of_a_program_with_long_contents_says_its_name_once(regions):
    regions.change(Node(GROUP, "3 results", children=[text(f"result {i}") for i in range(100)]), 10)
    assert regions.said[0][0] == "3 results"


def test_an_alert_and_its_live_region_are_one_reading(regions):
    r, el = regions.object, region(text("Payment failed"), role="alert", live=2)
    r.changed(el, 5, 10.0)   # the alert event
    r.changed(el, 5, 10.01)  # the live region event of the same element
    r.late(12.0)
    assert regions.said == [("Payment failed", True)]
