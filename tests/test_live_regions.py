# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Live regions on Windows (grillo/events.py): what is said when one changes, when, and if it interrupts. With fake
UI Automation elements, so it runs on every system."""

import itertools
import random
import time
from types import SimpleNamespace

import pytest

from grillo import events
from grillo.i18n import _, ngettext

TEXT, LINK, GROUP = 50020, 50005, 50026


NUMBERS = itertools.count(1000)  # as in a page: never the one of an element gone


class Node:
    def __init__(self, kind=GROUP, name="", children=(), rid=None, control=True, **properties):
        self.kind, self.name, self.children = kind, name, list(children)
        self.rid = rid or (next(NUMBERS),)
        self.values = {30003: kind, 30005: name, 30101: "", 30102: "", 30135: 0, 30016: control}
        self.values.update({{"role": 30101, "aria": 30102, "live": 30135}[k]: v for k, v in properties.items()})
        self.CachedControlType, self.CachedName, self.CachedIsControlElement = kind, name, control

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
                             voice=SimpleNamespace(say=lambda text, **how: said.append(now[0])),
                             braille=SimpleNamespace(message=lambda text, t: None))
    new, other = {"region": (1,), "added": True}, {"region": (2,), "added": True}
    for at, source in ((0, {"region": (1,)}), (0.1, new), (1.1, new), (1.6, other), (2.0, {"region": (1,)}), (2.5, None),
                       (3.0, new)):
        now[0] = 100 + at
        rd.Reader._announcement(reader, "ok", 5, 0.0, source=source)
    # Not at once, not from another region, not if it is not new, not by another route.
    assert said == [100, 101.1, 103]


def test_each_region_says_which_one_it_is_and_whether_it_is_new():
    sources = []
    r = events.LiveRegions(None, lambda words, pid, t, source: sources.append(source), lambda el: {})
    hello = block("hello")
    for at, inside in ((10, [hello]), (20, [hello, block("ok")])):
        r.changed(region(*inside), 5, at)
        r.late(at + 2)
    assert sources == [{"region": (1,)}, {"region": (1,), "added": True}]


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


@both_ways
@pytest.mark.parametrize("last", ("ok", "message 3"))
def test_one_message_drawn_again_is_said_alone(regions, last, aria):
    """It can be another one with the same text: nothing tells."""
    chat = [*map(block, SHORT[:3]), block(last)]
    assert said_after(regions, chat, [*chat[:3], block(last)], aria=aria) == [last]


# What Edge shows (seen live): a plain div or p is an element, a plain span is not, and its text is right in the box.
@both_ways
@pytest.mark.parametrize("kind", (TEXT, LINK, 50005))
def test_a_message_right_in_a_box_that_loses_another_one_is_said(regions, aria, kind):
    def box(*items):
        return Node(children=items, rid=(7,), control=False)

    old, typing, new = (Node(kind, words) for words in ("hello", "is typing", "good morning"))
    assert said_after(regions, [box(old, typing)], [box(old, new)], aria=aria) == ["good morning"]
    regions.object._regions.clear()
    assert said_after(regions, [box(old, typing)], [box(typing, new)], aria=aria) == ["good morning"]  # the oldest goes


def test_a_link_alone_in_a_box_put_in_place_of_another_is_said(regions):
    def box(words):
        return Node(children=[Node(LINK, words)], rid=(7,), control=False)

    title = block("News")
    assert said_after(regions, [title, box("one")], [title, box("two")], aria=ADDITIONS) == ["two"]


@pytest.mark.parametrize("values", ({}, {"aria": "live=assertive", "live": 2}, {"aria": ADDITIONS}))
@pytest.mark.parametrize("errors", (1, 2, 3))
@pytest.mark.parametrize("kept", (0, 1))
def test_a_form_that_finds_the_same_few_errors_is_heard(regions, values, errors, kept):
    title, found = block("Check the form"), [block(f"Error {i}") for i in range(errors)]
    regions.change(region(title, *found, **values), 10)
    regions.change(region(title, *found[:kept if errors > 1 else 0], *map(block, [f"Error {i}" for i in range(kept if errors > 1 else 0, errors)]),
                          **values), 20)
    assert len(regions.said) == 2 and regions.said[1][0].endswith(f"Error {errors - 1}")


def test_a_form_with_fewer_errors_says_the_one_left(regions):
    title = block("Check the form")
    assert said_after(regions, [title, block("Error 1"), block("Error 2")], [title, block("Error 2")]) == ["Error 2"]


def rows(texts, how, first=100):
    """Rows whose elements stay: the page changes the text in them, or puts another one there."""
    return [Node(children=[Node(TEXT, words, rid=(first + i, "text") if how == "changed" else None)], rid=(first + i,),
                 control=False) for i, words in enumerate(texts)]


@both_ways
@pytest.mark.parametrize("how", ("changed", "put"))
@pytest.mark.parametrize("before, after, said", [
    (["one", "two"], ["two", "three"], "three"),
    (["one", "two", "three"], ["three", "four", "five"], "four five"),
    (["one", "two", "two", "three"], ["two", "two", "three", "four"], "four"),
    (["three", "two", "one"], ["four", "three", "two"], "four"),
    ([f"line {i}" for i in range(200)], [f"line {i}" for i in range(1, 201)], "line 200")])
def test_texts_that_roll_through_the_same_rows_say_the_new_one(regions, before, after, said, how, aria):
    assert said_after(regions, rows(before, how), rows(after, how), aria=aria) == [said]
    regions.object._regions.clear()
    title, end = block("Last calls"), Node(50000, "Clear")
    assert said_after(regions, [title, *rows(before, how), end], [title, *rows(after, how), end], aria=aria) == [said]


@pytest.mark.parametrize("how", ("changed", "put"))
def test_texts_that_change_place_in_no_clear_way_are_said_also_with_additions_alone(regions, how):
    before, after = ["one", "two", "one", "three"], ["two", "one", "four", "one"]
    assert "four" in said_after(regions, rows(before, how), rows(after, how), aria=ADDITIONS)[0]


@both_ways
@pytest.mark.parametrize("how", ("changed", "put"))
@pytest.mark.parametrize("count, pieces", [(600, 1), (5000, 1), (400, 3)])
def test_texts_that_roll_through_many_rows_say_the_new_one(regions, count, pieces, how, aria):
    def log(start):
        return [f"{'line' if n == 0 else 'part'} {i} {n}" for i in range(start, start + count) for n in range(pieces)]

    new = " ".join(log(1)[-pieces:])
    assert said_after(regions, rows(log(0), how), rows(log(1), how), aria=aria) == [new]


@pytest.mark.parametrize("before, after", [("one two", "two three two four"), ("one two three two", "two four five six")])
def test_texts_kept_in_two_places_are_all_said(regions, before, after):
    """Nothing tells which one is new."""
    assert said_after(regions, rows(before.split(), "changed"), rows(after.split(), "changed")) == [after]


@both_ways
@pytest.mark.parametrize("how", ("changed", "put"))
def test_texts_that_roll_while_one_is_corrected_say_the_two_in_a_long_region(regions, how, aria):
    before = [f"message {i}" for i in range(300)]
    after = [*before[1:], "hello"]
    after[150] = "message corrected"
    assert said_after(regions, rows(before, how), rows(after, how), aria=aria) == ["message corrected hello"]


@both_ways
@pytest.mark.parametrize("how", ("changed", "put"))
@pytest.mark.parametrize("count", (100, 700))
@pytest.mark.parametrize("change", ("typing", "typing, rows left", "one corrected", "a tick that moves", "the first ok goes"))
def test_a_message_with_a_known_text_is_said_while_the_rows_roll(regions, change, count, how, aria):
    """In a long region, with "ok" already in the chat, also in the row where the new one comes."""
    old = [f"message {i}" for i in range(count)]
    old[20] = old[50] = "ok"
    before, after = {
        "typing": ([*old, "is typing"], [*old[1:], "bye", "ok"]),
        "typing, rows left": ([*old, "is typing"], [*old, "ok"]),
        "one corrected": (old, [*old[1:30], "corrected", *old[31:], "ok"]),
        "a tick that moves": ([*old, "read"], [*old[2:], "bye", "read", "ok"]),
        "the first ok goes": (["ok", *old, "is typing"], [*old, "bye", "ok"]),
    }[change]
    if change == "the first ok goes" and count == 700:
        pytest.skip("a limit: too many texts to look at their order")
    if change == "typing, rows left" and aria == ADDITIONS:
        pytest.skip("a text that changed in its paragraph: the page asks for silence")
    said = said_after(regions, rows(before, how), rows(after, how), aria=aria)
    assert len(said) == 1 and said[0].split()[-1] == "ok" and len(said[0]) < 40


@both_ways
def test_a_row_put_among_the_others_is_said(regions, aria):
    """The page has as many rows as before, and one more at the end."""
    assert said_after(regions, rows(["one", "two"], "changed"), rows(["one", "between", "two"], "changed"), aria=aria) == ["between"]


@pytest.mark.parametrize("before, after, said", [("p q a b", "a b z p", "z p"), ("a b q p", "p z a b", "p z")])
def test_the_longest_run_kept_tells_how_the_rows_rolled(regions, before, after, said):
    assert said_after(regions, rows(before.split(), "changed"), rows(after.split(), "changed")) == [said]


@both_ways
def test_a_message_with_the_text_of_the_first_one_that_goes_is_said(regions, aria):
    """Not rows that rolled down and kept it."""
    before, after = "ok hello yes yes fine bye typing", "hello yes yes bye ok"
    assert said_after(regions, rows(before.split(), "changed"), rows(after.split(), "changed"), aria=aria)[0].endswith("ok")


def test_a_row_taken_away_from_the_middle_loses_nothing(regions):
    assert said_after(regions, rows(["one", "two", "three"], "changed"), rows(["one", "three"], "changed")) == ["one three"]


def test_the_run_found_in_the_texts_is_the_one_that_is_there():
    """Against a search that looks at every place."""
    lists = [list(letters) for n in range(1, 8) for letters in itertools.product("ab", repeat=n)]
    for run in lists:
        for pieces in [*lists[:62], *(run + run[k:] for k in range(len(run)))]:
            overlap = max(k for k in range(min(len(run), len(pieces)) + 1) if k == 0 or run[:k] == pieces[-k:])
            times = sum(pieces[i:i + len(run)] == run for i in range(len(pieces)))
            assert events._found(run, pieces) == (overlap, times)


@pytest.mark.parametrize("make", (lambda i: "ok", lambda i: "ok" if i % 2 else "no", lambda i: "ok" if i * i % 7 < 3 else "no",
                                  lambda i: "ok" if random.Random(i).random() < 0.5 else "no"))
@pytest.mark.parametrize("how", ("changed", "put", "drawn again"))
@pytest.mark.parametrize("count", (500, 5000))
def test_many_equal_texts_cost_little(make, how, count):
    """The time of the comparison alone, at its worst: the keys wait for whoever holds Python."""
    def look(texts, drawn):
        first = 100 if how != "drawn again" else drawn * 100_000
        return events._region_reading(region(*rows(texts, how, first)), True)

    texts = [make(i) for i in range(count)]
    region_text, after = events.RegionText(), look([*texts[1:], "ok"], 2)
    region_text.news(look(texts, 1), False)
    start = time.perf_counter()
    region_text.news(after, False)
    assert time.perf_counter() - start < 0.2


@pytest.mark.parametrize("how", ("changed", "put"))
def test_the_times_of_two_messages_are_not_texts_that_roll(regions, how):
    def chat(*times):
        first, second = rows(times, how)
        return [messages[0], first, messages[1], second]

    messages = [block("The first message of the chat"), block("The second message of the chat")]
    before, after = chat("1 minute ago", "2 minutes ago"), chat("2 minutes ago", "3 minutes ago")
    assert said_after(regions, before, after, aria=ADDITIONS) == []
    regions.object._regions.clear()
    assert said_after(regions, before, after) == ["2 minutes ago 3 minutes ago"]


@both_ways
def test_an_answer_that_grows_in_one_element_says_what_was_added(regions, aria):
    start = "Here is a long answer about the weather of today and of tomorrow in the"
    states = [rows([start + more], "changed") for more in (" no", " north", " north: rain", " north: rain, then sun")]
    assert said_after(regions, rows([start], "changed"), *states, aria=aria) == ["no", "north", "north: rain", "rain, then sun"]


@both_ways
@pytest.mark.parametrize("cursor", ("|", "▌", " ▌", "..."))
def test_an_answer_that_grows_before_a_cursor_says_what_was_added(regions, aria, cursor):
    start = "Here is a long answer about the weather of today and of tomorrow in the"
    states = [rows([start + more], "changed") for more in (" no" + cursor, " north. Rain" + cursor, " north. Rain now" + cursor,
                                                           " north. Rain now")]
    said = said_after(regions, rows([start + cursor], "changed"), *states, aria=aria)
    assert [words.removesuffix(cursor) for words in said] == ["no", "north. Rain", "now"]  # the cursor that goes is not news


@both_ways
@pytest.mark.parametrize("states, said", [
    (("20", "20 %"), ["%"]), (("20", "20 €"), ["€"]), (("5", "5 -", "5 - 3"), ["-", "3"]), (("city", "city?"), ["city?"]),
    (("city", "city 🎉"), ["🎉"]), (("the...", "the... a big dog..."), ["a big dog..."]), (("the...", "the a big dog..."), ["a big dog..."])])
def test_signs_at_the_end_of_a_long_text_are_said(regions, states, said, aria):
    start = "Here is a long answer about the weather of today and of tomorrow in "
    first, *others = [rows([start + end], "changed") for end in states]
    assert said_after(regions, first, *others, aria=aria) == said


@both_ways
@pytest.mark.parametrize("before, after", [("ok", "ok?"), ("ok", "ok!"), ("|", "Hello"), ("...", "Hello there"), ("20", "20 %")])
def test_a_short_text_that_ends_in_another_way_is_said(regions, before, after, aria):
    title = block("A title long enough not to be a very short region at all, here")
    assert said_after(regions, [title, *rows([before], "changed")], [title, *rows([after], "changed")], aria=aria)[0].endswith(after)


def test_dots_that_move_are_not_an_answer_that_grows(regions):
    states = [rows(["Anna is typing" + "." * n], "changed") for n in (1, 2, 3, 1)]
    assert said_after(regions, *states, aria=ADDITIONS) == []


def test_the_end_of_a_long_text_that_changes_is_said(regions):
    start = "How the people who tried the place this year have voted for it, all of them: "
    assert said_after(regions, rows([start + "★★☆"], "changed"), rows([start + "★★★"], "changed")) == [start + "★★★"]


def test_a_short_text_that_grows_is_said_whole(regions):
    chat = [block("A message long enough not to be a very short region at all, here")]
    assert said_after(regions, [*chat, *rows(["Error"], "changed")], [*chat, *rows(["Error in the name"], "changed")]) == ["Error in the name"]


def test_a_number_that_changes_in_a_long_region_keeps_its_label(regions):
    def cart(n):
        return [block("Your cart, with what you chose today in the shop"), block("Items:"), *rows([n], "changed"), block("Go to the till")]

    assert said_after(regions, cart("12"), cart("13")) == ["Items: 13"]


def test_a_reaction_added_to_a_message_does_not_say_the_message_again(regions):
    def message(*more):
        return Node(children=[Node(TEXT, "hello", rid=(8,)), *more], rid=(7,), control=False)

    assert said_after(regions, [message()], [message(text("liked"))]) == ["liked"]


def reading(ends, gap=None):
    """A long region drawn again (every element is new), of which only the two ends are read: as on the Mac."""
    pieces = [events.RegionPiece(words, (object(), object())) for words in ends]
    ids = {one for piece in pieces for one in piece.path}
    return events.RegionReading(pieces, " ".join(ends[:gap]), ids, ids, gap=gap)


@pytest.mark.parametrize("after, said", [
    ([*"abc", "u", *"xyz", "new"], "new"),  # u was there, and not read
    ([*"abc", "u", *"xy"], ""),             # one removed at the end
    (["new", *"ab", *"xyz"], "new"),
    ([*"bcd", *"xyz"], "")])                # the first removed: d was there, and not read
def test_what_comes_next_to_the_part_not_read_is_not_new(after, said):
    region_text = events.RegionText()
    region_text.news(reading([*"abc", *"xyz"], 3), False)
    assert region_text.news(reading(after, 3), False) == said


@pytest.mark.parametrize("before, after, said", [
    (["a1", "a2", "a3", "z1", "z2", "z3"], ["a2", "a3", "a4", "z2", "z3", "new"], "new"),    # a4 was not read
    (["a1", "a2", "a3", "z1", "z2", "z3"], ["new", "a1", "a2", "y9", "z1", "z2"], "new"),    # nor was y9
    (["a1", "a2", "a3", "z1", "z2", "z3"], ["a2", "ax", "a4", "z2", "zx", "new"], "zx new"),  # one corrected at each end
    (["a1", "a2", "a3", "z1", "z2", "z3"], ["new", "ax", "a1", "y9", "zx", "z1"], "new ax")])
def test_rows_that_roll_next_to_the_part_not_read(before, after, said):
    def look(texts):
        pieces = [events.RegionPiece(f"{words} {'long ' * 25}".strip(), (i,)) for i, words in enumerate(texts)]
        return events.RegionReading(pieces, "all", set(range(6)), set(range(6)), gap=3)

    region_text = events.RegionText()
    region_text.news(look(before), False)
    heard = region_text.news(look(after), False, texts=False)
    assert [word for word in heard.split() if word != "long"] == said.split()


def test_too_many_texts_are_not_compared_in_their_order(monkeypatch):
    compared = []

    class Matcher(events.SequenceMatcher):
        def __init__(self, junk, a, b, **more):
            compared.append(len(a) * len(b))
            super().__init__(junk, a, b, **more)

    monkeypatch.setattr(events, "SequenceMatcher", Matcher)
    for count in (100, 2000):
        texts = [f"{i % 7} {i}" for i in range(count)]
        region_text = events.RegionText()
        region_text.news(reading(texts), False)
        assert region_text.news(reading(["top", *texts[1:-1], "end"]), False) == "top end"
    assert len(compared) == 1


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
