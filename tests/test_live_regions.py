# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live regions on Windows (grillo/events.py): what is said when one changes, when, and if it interrupts. With fake
UI Automation elements, so it runs on every system."""

import time
from types import SimpleNamespace

import pytest

from grillo import events
from grillo.i18n import _, ngettext

TEXT, LINK, GROUP = 50020, 50005, 50026


class Node:
    def __init__(self, kind=GROUP, name="", children=(), rid=None, control=True, **properties):
        self.kind, self.name, self.children = kind, name, list(children)
        self.rid = rid or (id(self),)
        self.values = {30003: kind, 30005: name, 30101: "", 30102: "", 30135: 0, 30016: control}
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


def block(*children):
    """A paragraph or a span: only the raw view has it, a screen reader's view gives its texts to the region."""
    return Node(children=[text(c) if isinstance(c, str) else c for c in children], control=False)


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


# --- only what was added, wherever it is (aria-relevant) -------------------------------------------------------------

ADDITIONS = "live=polite;atomic=false;relevant=additions"
DEFAULT = "live=polite;atomic=false;relevant=additions text"
SHORT, LONG = [f"message {i}" for i in range(4)], [f"message {i}" for i in range(300)]
both_ways = pytest.mark.parametrize("aria", ("live=polite", DEFAULT, ADDITIONS))
any_length = pytest.mark.parametrize("old", (SHORT, LONG))


def said_after(regions, before, *after, aria="live=polite", **more):
    """What is said for each of the states of a region, after the first one."""
    regions.change(region(*before, aria=aria, **more), 10)
    count = len(regions.said)
    for i, children in enumerate(after):
        regions.change(region(*children, aria=aria, **more), 20 + 10 * i)
    return [words for words, _ in regions.said[count:]]


@both_ways
@any_length
def test_a_message_that_takes_the_place_of_the_typing_notice_is_said_alone(regions, old, aria):
    chat = [block(m) for m in old]
    assert said_after(regions, [*chat, block("Anna is typing")], [*chat, block("hello")], aria=aria) == ["hello"]


@both_ways
@any_length
def test_a_message_added_at_the_top_or_in_the_middle_is_said_alone(regions, old, aria):
    chat = [block(m) for m in old]
    top = [block("on top"), *chat]
    middle = [*top[:3], block("in the middle"), *top[3:]]
    assert said_after(regions, chat, top, middle, aria=aria) == ["on top", "in the middle"]


@both_ways
def test_messages_added_in_several_places_are_said_in_the_order_of_the_page(regions, aria):
    a, b = block("a"), block("b")
    assert said_after(regions, [a, b], [block("one"), a, block("two"), b, block("three")], aria=aria) == ["one two three"]


@both_ways
@any_length
def test_a_deleted_message_is_silent_and_so_is_the_change_after_it(regions, old, aria):
    chat = [block(m) for m in old]
    fewer = [*chat[:1], *chat[2:]]
    assert said_after(regions, chat, fewer, fewer, aria=aria) == []


@any_length
def test_a_time_that_changes_with_a_new_message(regions, old):
    """By the standard a text that changes counts, unless the page asks for the additions alone."""
    def chat(when, *more, time=None):
        return [*messages, Node(children=[time or text(when)], rid=(7,), control=False), *more]

    messages = [block(m) for m in old]
    for time in (None, (8,)):  # the page puts another text in the element, or changes the one there
        def when(words, rid=time):
            return Node(TEXT, words, rid=rid)
        before, after = chat("", time=when("1 minute ago")), chat("", block("hello"), time=when("2 minutes ago"))
        regions.object._regions.clear()
        assert said_after(regions, before, after, aria=DEFAULT) == ["2 minutes ago hello"]
        regions.object._regions.clear()
        assert said_after(regions, before, after, aria=ADDITIONS) == ["hello"]


@pytest.mark.parametrize("same_text_element", (False, True))
def test_a_text_that_changes_alone(regions, same_text_element):
    def when(words):
        return Node(children=[Node(TEXT, words, rid=(8,) if same_text_element else None)], rid=(7,), control=False)

    messages = [block(m) for m in LONG[:6]]
    assert said_after(regions, [*messages, when("1 minute ago")], [*messages, when("2 minutes ago")]) == ["2 minutes ago"]
    regions.object._regions.clear()
    assert said_after(regions, [when("1 minute ago")], [when("2 minutes ago")], aria=ADDITIONS) == []


@pytest.mark.parametrize("same_text_element", (False, True))
def test_a_counter_is_said_whole(regions, same_text_element):
    def score(n):
        return Node(children=[Node(TEXT, n, rid=(8,) if same_text_element else None)], rid=(7,), control=False)

    two, a = block("2"), text("a")
    assert said_after(regions, [two, a, score("2")], [two, a, score("3")]) == ["2 a 3"]


def test_a_text_put_in_place_of_another_right_in_the_region_is_said(regions):
    """Nothing tells a status that changed from one removed and one added: better said."""
    assert said_after(regions, [text("Saving")], [text("Saved")], aria=ADDITIONS) == ["Saved"]


def test_two_equal_messages_are_both_said_also_close_together(regions):
    r, ok = regions.object, [block("ok") for _ in range(3)]
    start = [block("hello")]
    for at, count in ((10, 0), (20, 1), (21.2, 2)):
        r.changed(region(*start, *ok[:count]), 5, at)
        r.late(at + events.REGION_SETTLE + 0.01)
    assert [words for words, _ in regions.said] == ["hello", "ok", "ok"]


def test_the_reader_does_not_take_a_new_equal_message_for_a_double(monkeypatch):
    rd = pytest.importorskip("grillo.reader")
    monkeypatch.setattr(rd, "front_processes", lambda: {5})
    now, said = [100.0], []
    monkeypatch.setattr(rd.time, "perf_counter", lambda: now[0])
    reader = SimpleNamespace(_announced={}, _spoken_by_apps={}, module=SimpleNamespace(announcement=lambda source: False),
                             voice=SimpleNamespace(say=lambda text, **how: said.append(text)),
                             braille=SimpleNamespace(message=lambda text, t: None))
    for wait, source in ((0, {"added": True}), (0.1, {"added": True}), (1.1, {"added": True}), (1.1, {})):
        now[0] += wait
        rd.Reader._announcement(reader, "ok", 5, 0.0, source=source)
    assert said == ["ok", "ok"]  # at once: two regions, or two routes, for one message; without "added", as before


@pytest.mark.parametrize("old", (SHORT, LONG))
def test_a_chat_drawn_again_with_a_message_more_says_it_alone(regions, old):
    """All the elements are new: the texts tell."""
    def draw(texts):
        return [block(t) for t in texts]

    top = ["on top", *old]
    assert said_after(regions, draw(old), draw(top), draw([*top[:2], "in the middle", *top[2:]]),
                      draw([*top[:2], "in the middle", *top[2:], "at the end"])) == ["on top", "in the middle", "at the end"]


@pytest.mark.parametrize("drawn_again", (False, True))
def test_a_chat_that_drops_its_first_message_says_a_new_one_with_the_same_text(regions, drawn_again):
    ok, a, b, new = (lambda: block("ok")), block("a"), block("b"), block("ok")
    after = [block("a"), block("b"), new] if drawn_again else [a, b, new]
    assert said_after(regions, [ok(), a, b], after) == ["ok"]


def test_a_chat_drawn_again_in_a_new_list_is_compared_by_its_texts(regions):
    title = block("Chat with Anna, who is on the line since this morning")
    before, after = ([title, block(*map(block, texts))] for texts in (SHORT, [*SHORT[1:], "hello"]))
    assert said_after(regions, before, after) == ["hello"]


def test_thousands_of_equal_texts_drawn_again_are_compared_at_once(regions):
    start = time.perf_counter()
    said = said_after(regions, [text("word") for _ in range(4000)], [text("word") for _ in range(2000)] + [text("new")]
                      + [text("word") for _ in range(1999)] + [text("other")])
    assert said == ["new other"] and time.perf_counter() - start < 5


def test_one_message_drawn_again_is_silent(regions):
    chat = [block(m) for m in SHORT]
    assert said_after(regions, chat, [*chat[:2], block(SHORT[2]), chat[3]]) == []


def test_a_message_of_many_pieces_is_said_whole(regions):
    def message(who, what, when):
        return block(block(who), text(" "), block(what), block(when))

    chat = [message("Mario", "hello", "10:01"), message("Anna", "well", "10:02")]
    assert said_after(regions, chat, [chat[0], message("Eva", "ok", "10:03"), chat[1]], aria=ADDITIONS) == ["Eva ok 10:03"]


@pytest.mark.parametrize("relevant", ("removals", "all", "additions text removals", "additions removals"))
def test_what_is_removed_is_never_said(regions, relevant):
    chat = [block(m) for m in SHORT]
    assert said_after(regions, chat, chat[1:], [*chat[1:], block("hello")], aria=f"live=polite;relevant={relevant}") == ["hello"]


@both_ways
def test_an_atomic_region_ignores_what_is_relevant(regions, aria):
    chat = [block(m) for m in SHORT]
    atomic = aria.replace(";atomic=false", "") + ";atomic=true"
    assert said_after(regions, chat, [*chat, block("hello")], aria=atomic) == [" ".join([*SHORT, "hello"])]


def test_an_alert_that_changes_is_said_whole(regions):
    chat = [block("Error in"), block("Name"), block("Address")]
    assert said_after(regions, chat, [chat[0], chat[2]], role="alert", aria="") == ["Error in Address"]


def test_many_messages_added_together_are_shortened(regions):
    chat = [block(m) for m in SHORT]
    said = said_after(regions, chat, [*map(block, ERRORS), *chat], aria=ADDITIONS)
    assert said == [f"{' '.join(ERRORS[:9])}. {skipped(2)}. {ERRORS[11]}"]


def test_a_named_part_of_a_program_that_changes_its_name_says_it(regions):
    regions.change(Node(GROUP, "3 results", rid=(1,)), 10)
    regions.change(Node(GROUP, "4 results", rid=(1,)), 20)
    assert [words for words, _ in regions.said] == ["3 results", "4 results"]


def test_what_only_the_raw_view_has_is_not_said(regions):
    hidden = Node(GROUP, "decoration", control=False)
    regions.change(region(hidden, block("hello")), 10)
    assert regions.said[0][0] == "hello"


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
