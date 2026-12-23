# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The assistant on macOS (grillo/mac and the Mac branches of tools, screen, llm and __main__), without touching
the real desktop: the accessibility, the keys and the apps are faked. Only on macOS (PyObjC)."""

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "darwin":
    pytest.skip("solo su macOS", allow_module_level=True)
pytest.importorskip("ApplicationServices")

from grillo import desktop, llm, screen, tools  # noqa: E402
from grillo.mac import ax, keyboard, system  # noqa: E402

page_wait = sys.modules.get("grillo.page_wait")


# --- ax: kinds, names, reading of a window -----------------------------------------

def test_roles_become_the_kinds_of_screen():
    assert ax.kind("AXButton", None) == "pulsante"
    assert ax.kind("AXRadioButton", "AXTabButton") == "scheda"  # the subrole wins
    assert ax.kind("AXTextField", "AXSearchField") == "campo di testo"
    assert ax.kind("AXGroup", None) is None
    assert set(ax.ROLES.values()) | set(ax.SUBROLES.values()) <= set(screen._KINDS)


def test_the_name_is_the_title_then_the_description_then_the_hint_of_a_field():
    assert ax.name_of("AXButton", "Invia", "freccia", None, None) == "Invia"
    assert ax.name_of("AXButton", "", "Indietro", None, None) == "Indietro"
    assert ax.name_of("AXTextField", "", "", "Anna", "Cerca") == "Cerca"  # the value is not the name of a field
    assert ax.name_of("AXRow", None, None, "Riga 1", None) == "Riga 1"
    assert ax.name_of("AXSlider", None, None, 5, None) == ""


class Node:
    def __init__(self, role, rect=None, title="", value=None, enabled=True, subrole=None, children=()):
        self.role, self.rect, self.title, self.value = role, rect, title, value
        self.enabled, self.subrole, self.children = enabled, subrole, list(children)


@pytest.fixture
def fake_tree(monkeypatch):
    """A window 0,0-400,300 with a button, a field, a text, a disabled button, one out of the window and a group
    whose children are read."""
    window = Node("AXWindow", (0, 0, 400, 300), "Posta", children=[
        Node("AXButton", (10, 10, 60, 30), "Invia"),
        Node("AXTextField", (10, 40, 300, 60), "", value="ciao"),
        Node("AXStaticText", (10, 70, 200, 90), value="Nuovo messaggio"),
        Node("AXButton", (70, 10, 120, 30), "Elimina", enabled=False),
        Node("AXButton", (10, 900, 60, 920), "Sotto"),
        Node("AXGroup", (0, 100, 400, 300), children=[Node("AXCheckBox", (10, 110, 30, 130), "Ricevuta")]),
        Node("AXTextArea", (0, 140, 400, 300), "", value="Caro Mario,\nti scrivo"),
    ])

    def attrs(el, names, strict=False):
        values = {"AXRole": el.role, "AXSubrole": el.subrole, "AXTitle": el.title, "AXDescription": "",
                  "AXValue": el.value, "AXPlaceholderValue": None, "AXPosition": el.rect, "AXSize": el.rect,
                  "AXEnabled": el.enabled, "AXChildren": el.children}
        return [values[n] for n in names]

    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "frame", lambda p, s: p)
    monkeypatch.setattr(ax, "element", lambda w: window if w == 5 else None)
    monkeypatch.setattr(ax, "rect", lambda w: window.rect)
    return window


def test_a_window_is_read_in_order_without_the_hidden_and_the_disabled(fake_tree):
    controls, texts = ax.read(5, 600, 800)
    assert [(k, n) for k, n, r, el in controls] == [("pulsante", "Invia"), ("campo di testo", ""),
                                                    ("casella", "Ricevuta"), ("campo di testo", "")]
    assert texts == ["Nuovo messaggio", "Caro Mario,\nti scrivo"]  # the text of a document is read too


SECURE = "AXSecureTextField"
GONE, CANNOT = -25202, -25204  # kAXErrorInvalidUIElement, kAXErrorCannotComplete


def secret(place, **more):
    return Node("AXTextField", place, "Password", value="••••", subrole=SECURE, **more)


class Clock:
    """The time of the search: it passes only when it is waited for. at: moment -> what happens then."""

    def __init__(self):
        self.now, self.at = 0.0, {}

    def sleep(self, seconds):
        self.now += seconds
        for moment in sorted(m for m in self.at if m <= self.now):
            self.at.pop(moment)()


@pytest.fixture
def mac(monkeypatch):
    """The accessibility and the windows on the screen, faked below ax.py: trees of Node, and what the system answers
    about them. mac.windows: (app, window or None, place, level), front to back; the picture of window number 1 is of
    the first one."""
    import Quartz

    m = SimpleNamespace(windows=[], errors={}, slow=set(), finds={}, asked=[], clock=Clock(), browsers=set(),
                        transparent=set(), names={}, awakened=[])
    AS = ax.AS

    def fails(el):
        err = m.errors.get(el, 0)
        if isinstance(err, list):
            err = err.pop(0) if err else 0
        if el in m.slow:
            m.clock.now += ax.TIMEOUT
            return CANNOT
        return err

    def value(el, name):
        if isinstance(el, int):
            return [w for p, w, *__ in m.windows if p == el and w] if name == "AXWindows" else None
        if name in ("AXPosition", "AXSize"):
            return el.rect
        if name == "AXWindow":
            return next((w for __, w, *___ in m.windows if w and w is not el and el in walk(w)), None)
        if name == "AXParent":
            return next((n for __, w, *___ in m.windows if w for n in walk(w) if el in n.children), None)
        return getattr(el, name, None) if hasattr(el, name) else {
            "AXRole": el.role, "AXSubrole": el.subrole, "AXTitle": el.title, "AXValue": el.value,
            "AXChildren": el.children}.get(name)

    def walk(n):
        yield n
        for c in n.children:
            yield from walk(c)

    def multiple(el, names, options, out):
        m.asked.append(el)
        err = fails(el)
        return (err, None) if err else (0, [value(el, n) for n in names])

    def search(page, name, arg, out):
        found = m.finds.get(page)
        if name != "AXUIElementsForSearchPredicate" or found is None:
            return -25205, None
        assert arg["AXResultsLimit"] == -1 and not arg["AXVisibleOnly"] and not arg["AXImmediateDescendantsOnly"]
        role = {"AXTextFieldSearchKey": "AXTextField", "AXFrameSearchKey": "AXWebArea"}[arg["AXSearchKey"]]
        return 0, [n for n in found if n.role == role]

    def hit(app, x, y, out):
        under = [n for p, w, *__ in m.windows if p == app and w for n in walk(w)
                 if n.rect and n.rect[0] <= x < n.rect[2] and n.rect[1] <= y < n.rect[3]]
        return (0, under[-1]) if under else (-25212, None)

    def on_screen(*__):
        return [{"kCGWindowOwnerPID": p, "kCGWindowOwnerName": m.names.get(p, ""), "kCGWindowLayer": level,
                 "kCGWindowAlpha": 1, "kCGWindowNumber": p, "kCGWindowBounds": {
                     "X": r[0], "Y": r[1], "Width": r[2] - r[0], "Height": r[3] - r[1]}}
                for p, __, r, level in m.windows]

    def pixels(rect, option, shown, image_option):
        from PIL import Image

        return Image.new("RGBA", (10, 10), (9, 9, 9, 0 if shown in m.transparent else 255))

    monkeypatch.setattr(AS, "AXUIElementCopyMultipleAttributeValues", multiple)
    monkeypatch.setattr(AS, "AXUIElementCopyAttributeValue", lambda el, name, out: (fails(el), value(el, name)))
    monkeypatch.setattr(AS, "AXUIElementCopyParameterizedAttributeValue", search)
    monkeypatch.setattr(AS, "AXUIElementCopyElementAtPosition", hit)
    monkeypatch.setattr(AS, "AXUIElementCreateApplication", lambda p: p)
    monkeypatch.setattr(AS, "AXUIElementSetMessagingTimeout", lambda *__: 0)
    monkeypatch.setattr(AS, "AXUIElementSetAttributeValue",
                        lambda p, name, on: m.awakened.append((p, name)) or (0 if p in m.browsers else -25205))
    monkeypatch.setattr(ax, "_is_error", lambda v: False)
    monkeypatch.setattr(ax, "frame", lambda p, s: p)
    monkeypatch.setattr(ax.programs, "name", lambda p: "")
    monkeypatch.setattr(ax.time, "sleep", m.clock.sleep)
    monkeypatch.setattr(ax.time, "monotonic", lambda: m.clock.now)
    for where, name in ((ax, "_awakened"), (ax, "_awaken_at"), (ax, "_with_pages"), (page_wait, "_settled")):
        if hasattr(where, name):
            monkeypatch.setattr(where, name, type(getattr(where, name))())
    monkeypatch.setattr(Quartz, "CGWindowListCopyWindowInfo", on_screen)
    monkeypatch.setattr(Quartz, "CGWindowListCreateImage", pixels)
    monkeypatch.setattr(Quartz, "CGImageGetBitsPerPixel", lambda i: 32)
    monkeypatch.setattr(Quartz, "CGImageGetWidth", lambda i: i.width)
    monkeypatch.setattr(Quartz, "CGImageGetHeight", lambda i: i.height)
    monkeypatch.setattr(Quartz, "CGImageGetBytesPerRow", lambda i: i.width * 4)
    monkeypatch.setattr(Quartz, "CGImageGetDataProvider", lambda i: i)
    monkeypatch.setattr(Quartz, "CGDataProviderCopyData", lambda i: i.tobytes())

    def show(*children, app=9, place=(0, 0, 400, 300), level=0, title="Posta", behind=True):
        w = Node("AXWindow", place, title, children=children)
        m.windows.insert(len(m.windows) if behind else 0, (app, w, place, level))
        return w

    m.show = show
    m.number = lambda w: ax.number(next(p for p, x, *__ in m.windows if x is w), w)
    return m


def covered(mac, window):
    """The places covered in the picture of a window; "no picture" if it is not taken."""
    from grillo import passwords

    try:
        return sorted(passwords.fields(mac.number(window)))
    except passwords.CannotTell:
        return "no picture"


BUTTON = ("AXButton", (300, 5, 350, 20), "Invia")
A, B = (10, 40, 200, 60), (10, 100, 200, 120)


def page(*children, place=(0, 30, 400, 300)):
    return Node("AXWebArea", place, children=children)


def test_the_password_fields_of_a_window_are_covered(mac):
    w = mac.show(Node(*BUTTON), Node("AXGroup", (0, 30, 400, 300), children=[secret(A), Node("AXTextField", B)]))
    assert covered(mac, w) == [A]
    assert mac.clock.now == 0  # a window without pages is not waited for


def test_a_window_with_only_a_password_is_not_waited_for(mac):
    assert covered(mac, mac.show(secret(A))) == [A] and mac.clock.now == 0


def test_a_window_not_known_gives_no_picture(mac):
    from grillo import passwords

    with pytest.raises(passwords.CannotTell):
        passwords.fields(999)


def test_the_passwords_of_a_long_page_are_all_covered_without_walking_it(mac):
    text = Node("AXStaticText", (0, 0, 9, 9))
    first, last = secret(A), secret(B)
    web = page(first, *[text] * 9000, last)
    w = mac.show(web)
    mac.finds[web] = [first, last]
    assert covered(mac, w) == [A, B]
    assert text not in mac.asked


def test_a_page_is_walked_whole_if_the_browser_cannot_search(mac):
    deep = secret(A)
    for __ in range(60):
        deep = Node("AXGroup", (0, 0, 9, 9), children=[deep])
    w = mac.show(page(secret(B), deep, *[Node("AXStaticText", (0, 0, 9, 9)) for __ in range(7000)]))
    assert covered(mac, w) == [A, B]


def test_an_app_that_stops_answering_gives_no_picture(mac):
    group = Node("AXGroup", (0, 30, 400, 300))
    w = mac.show(Node(*BUTTON), secret(A), group)
    mac.slow.add(group)
    assert covered(mac, w) == "no picture"


@pytest.mark.parametrize("error", [CANNOT, -25200])
@pytest.mark.parametrize("where", ["window", "page"])
def test_a_part_that_never_answers_does_not_hide_the_others(mac, where, error):
    """A field that keeps failing took with it the whole page, and the picture left with the others uncovered."""
    dead, alive = secret(A), secret(B)
    web = page(dead, alive)
    w = mac.show(Node(*BUTTON), web if where == "page" else dead, alive)
    if where == "page":
        mac.finds[web] = [dead, alive]
    mac.errors[dead] = error
    assert covered(mac, w) == "no picture"
    mac.errors[dead] = [error]  # once only
    assert covered(mac, w) == ([A, B, B] if where == "page" else [A, B])


def test_what_is_really_gone_is_left_out_and_nothing_else(mac):
    gone, alive = secret(A), secret(B)
    web = page(gone, alive)
    w = mac.show(web)
    mac.finds[web] = [gone, alive]
    mac.errors[gone] = GONE
    assert covered(mac, w) == [B]


def test_a_field_without_a_place_gives_no_picture(mac):
    w = mac.show(Node(*BUTTON), secret(None))
    assert covered(mac, w) == "no picture"


def test_a_search_that_does_not_end_gives_no_picture(mac, monkeypatch):
    w = mac.show(Node(*BUTTON), secret(A))
    ask = ax.AS.AXUIElementCopyMultipleAttributeValues

    def late(*args):
        mac.clock.now += 2
        return ask(*args)

    monkeypatch.setattr(ax.AS, "AXUIElementCopyMultipleAttributeValues", late)
    monkeypatch.setattr(ax, "TIMEOUT", 100)
    assert covered(mac, w) == "no picture"


# --- pages that are not there yet

FRAME = [Node("AXButton", (5, 5, 15, 15), subrole="AXCloseButton"), Node("AXGroup", (0, 30, 400, 300))]
TOOLBAR = [Node("AXToolbar", (0, 0, 400, 30), children=[Node(*BUTTON)]), Node("AXGroup", (0, 30, 400, 300))]
# As Chrome is: the place of the page is not an empty box, because it has small ones in it.
CHROME = [Node("AXToolbar", (0, 0, 400, 30), children=[Node(*BUTTON), Node("AXTextField", (70, 5, 300, 25), "Cerca")]),
          Node("AXGroup", (0, 30, 400, 300), children=[Node("AXGroup", (390, 30, 400, 40))])]


@pytest.mark.parametrize("before", [FRAME, TOOLBAR, [page()]], ids=["empty", "toolbar", "empty page"])
@pytest.mark.parametrize("browser", [True, False])
def test_a_page_that_comes_late_is_waited_for(mac, before, browser):
    """Also when the app was awakened by someone else, just before (awaken says False)."""
    for just_awakened in (True, False):
        w = mac.show(*before)
        if browser:
            mac.browsers.add(9)
        if not just_awakened:
            ax.awaken(9)
        mac.clock.at = {mac.clock.now + 1.2: lambda w=w: w.children.append(page(secret(A)))}
        assert covered(mac, w) == [A]
        mac.windows.clear()


@pytest.mark.parametrize("before", [TOOLBAR, CHROME], ids=["toolbar", "chrome"])
def test_a_browser_without_its_page_gives_no_picture_and_is_not_taken_for_ready(mac, before):
    w = mac.show(*before)
    mac.browsers.add(9)
    mac.clock.at = {4.6: lambda: w.children.append(page(secret(A)))}
    assert covered(mac, w) == "no picture"
    assert covered(mac, w) == [A]  # «try again» works
    w.children.pop()
    w.title = "Accesso"  # it goes to another page, that is not described yet
    assert covered(mac, w) == "no picture"


def settings(*more):
    """A window of a browser that is not a page: settings, save, a bubble."""
    return [Node("AXGroup", (0, 0, 400, 300), children=[
        *(Node("AXCheckBox", (10, y, 380, y + 20), "Scelta") for y in range(10, 290, 60)), *more])]


def test_a_window_of_a_browser_that_never_has_a_page_is_pictured_at_once(mac):
    mac.browsers.add(9)
    w = mac.show(*settings(secret(A)))
    assert covered(mac, w) == [A] and mac.clock.now < 0.1
    # Its list is described, also where it is empty.
    w = mac.show(Node(*BUTTON), Node("AXOutline", (0, 40, 400, 300)), title="Salva")
    mac.windows.pop(0)
    assert covered(mac, w) == [] and mac.clock.now < 0.1


@pytest.mark.parametrize("role", ["AXTabGroup", "AXImage"])
def test_what_does_not_describe_its_place_does_not_stand_for_the_page(mac, role):
    mac.browsers.add(9)
    w = mac.show(*TOOLBAR[:1], Node(role, (0, 30, 400, 300)))
    assert covered(mac, w) == "no picture"


def test_an_app_with_a_browser_inside_can_have_windows_of_pixels(mac, monkeypatch):
    """OBS: most of its window is the picture of what it records."""
    monkeypatch.setattr(ax, "_embeds", lambda p: p == 9, raising=False)
    mac.browsers.add(9)
    w = mac.show(*CHROME)
    assert covered(mac, w) == [] and mac.clock.now >= 1.5
    waited = mac.clock.now
    assert covered(mac, w) == [] and mac.clock.now == waited
    w.title = "Accesso"
    mac.clock.at = {waited + 1: lambda: w.children.append(page(secret(A)))}
    assert covered(mac, w) == [A]


def test_chrome_that_refuses_to_be_awakened_is_a_browser_all_the_same(mac, monkeypatch, tmp_path):
    """It does not know AXManualAccessibility: without a page it was taken for a window without passwords."""
    where = tmp_path / "Contents/Frameworks/X Framework.framework/Versions/Current/Helpers/X Helper (Renderer).app"
    where.mkdir(parents=True)
    bundle = SimpleNamespace(bundleURL=lambda: SimpleNamespace(path=lambda: str(tmp_path)))
    monkeypatch.setattr(ax, "AppKit", SimpleNamespace(NSRunningApplication=SimpleNamespace(
        runningApplicationWithProcessIdentifier_=lambda p: bundle)))
    getattr(ax, "_chromium", SimpleNamespace(cache_clear=lambda: None)).cache_clear()
    w = mac.show(*FRAME)
    assert covered(mac, w) == "no picture"
    assert (9, "AXEnhancedUserInterface") in mac.awakened
    w.children.append(page(secret(A)))
    assert covered(mac, w) == [A] and ax.browser_shown(mac.number(w))
    ax._chromium.cache_clear()


def test_a_window_only_of_pixels_is_waited_for_once(mac):
    """A remote desktop: there is nothing to ask about, and the picture is the only way to know what is there."""
    w = mac.show(*FRAME)
    assert covered(mac, w) == [] and mac.clock.now >= 1.5
    waited = mac.clock.now
    assert covered(mac, w) == [] and mac.clock.now == waited


def test_a_page_is_searched_again_until_it_is_whole(mac):
    web = page(secret(A))
    w = mac.show(web)
    mac.clock.at = {0.4: lambda: web.children.append(secret(B))}  # the browser builds it a piece at a time
    assert covered(mac, w) == [A, B]


def test_a_frame_that_comes_later_is_waited_for(mac):
    first, frame, inside = secret(A), page(place=(0, 90, 400, 200)), secret(B)
    web = page(first)
    w = mac.show(web)
    mac.finds[web] = [first]
    assert covered(mac, w) == [A]
    mac.finds[web] = [first, frame]
    mac.clock.at = {mac.clock.now + 0.4: lambda: mac.finds[web].append(inside)}
    assert covered(mac, w) == [A, B]


def test_another_page_is_waited_for_and_the_same_one_is_not(mac):
    web = page(secret(A))
    w = mac.show(web)
    covered(mac, w)
    waited = mac.clock.now
    web.children[0].rect = B  # it moves: nothing found is kept
    assert covered(mac, w) == [B] and mac.clock.now == waited
    w.title = "Accesso"  # the title is new and the page is still the old one
    mac.clock.at = {mac.clock.now + 0.4: lambda: web.children.append(secret(A))}
    assert covered(mac, w) == [A, B]


def test_fields_that_never_stand_still_give_no_picture(mac, monkeypatch):
    web = page(secret(A))
    w = mac.show(web)
    sleep = mac.clock.sleep

    def flicker(seconds):
        sleep(seconds)
        web.children = [] if len(web.children) > 1 else [secret(A), secret(B)]
        web.AXLoaded = True

    monkeypatch.setattr(ax.time, "sleep", flicker)
    assert covered(mac, w) == "no picture"


# --- long lists

def rows(n, height=20):
    return [Node("AXRow", (0, 30 + i * height, 400, 50 + i * height), children=[
        Node("AXStaticText", (0, 30 + i * height, 90, 50 + i * height), value="x")]) for i in range(n)]


@pytest.mark.parametrize("kind", ["rows", "children", "places"])
def test_of_a_long_list_what_is_in_view_is_searched(mac, kind):
    many = rows(20_000)
    for i in (0, 13, 14):  # 13 is the last that shows in part, and the app does not count it
        many[i].children.append(secret(many[i].rect))
    header = Node("AXGroup", (0, 30, 400, 40), children=[secret(A)])
    table = Node("AXTable", (0, 30, 400, 300), children=[*many, header])
    if kind == "rows":
        table.AXRows, table.AXVisibleRows = many, many[:13]
    if kind == "children":
        table.children, table.AXVisibleChildren = many, many[:13]
    w = mac.show(Node(*BUTTON), table)
    found = covered(mac, w)
    assert many[0].rect in found and many[13].rect in found
    assert (A in found) == (kind != "children")
    if kind != "places":
        assert len(mac.asked) < 200


def test_a_long_list_that_does_not_say_what_is_in_view_is_given_up_soon(mac, monkeypatch):
    many = rows(3000)
    w = mac.show(Node(*BUTTON), Node("AXTable", (0, 30, 400, 300), children=many))
    ask = ax.AS.AXUIElementCopyMultipleAttributeValues

    def slow(*args):
        mac.clock.now += 0.005
        return ask(*args)

    monkeypatch.setattr(ax.AS, "AXUIElementCopyMultipleAttributeValues", slow)
    assert covered(mac, w) == "no picture" and mac.clock.now < 1.5 * ax.SEARCH_SECONDS


# --- the windows in front

BACK = (0, 0, 400, 300)


@pytest.mark.parametrize("level", [0, 3, 25, 101])
def test_a_password_in_a_window_in_front_is_covered(mac, level):
    w = mac.show(Node(*BUTTON))
    mac.show(Node(*BUTTON), secret(A), app=7, place=(5, 5, 250, 90), level=level, behind=False)
    mac.show(secret(B), app=7)  # another of the same app, behind
    mac.show(secret(B), app=6, place=(500, 0, 900, 300), behind=False)  # beside
    assert covered(mac, w) == [A]


def test_a_window_in_front_that_the_app_does_not_list_is_covered_whole(mac):
    w = mac.show(Node(*BUTTON))
    place = (50, 50, 200, 90)
    mac.windows.insert(0, (7, None, place, 25))
    assert covered(mac, w) == [place]
    mac.transparent.add(7)  # an invisible one over the screen hides nothing
    assert covered(mac, w) == []


@pytest.mark.parametrize("how", ["hung", "gone", "error", "never whole"])
def test_a_window_in_front_that_does_not_answer_is_covered_whole(mac, how):
    w = mac.show(Node(*BUTTON))
    place = (50, 50, 200, 90)
    front = mac.show(Node(*BUTTON), app=7, place=place, behind=False)
    if how == "hung":
        mac.slow.add(7)
    elif how == "never whole":
        front.children[:] = FRAME
        mac.browsers.add(7)
    else:
        mac.errors[front] = GONE if how == "gone" else -25200
    assert covered(mac, w) == [place]
    if how == "never whole":
        assert mac.clock.now < 0.1  # what covers it whole does not have to be waited for


def test_a_bubble_of_a_browser_in_front_hides_nothing(mac):
    w = mac.show(Node(*BUTTON))
    mac.browsers.add(7)
    mac.show(*settings(secret(A)), app=7, place=(0, 0, 400, 250), behind=False)
    assert covered(mac, w) == [A] and mac.clock.now < 0.1


def test_a_browser_is_followed_for_longer_also_when_it_is_in_front(mac):
    w = mac.show(Node(*BUTTON))
    assert covered(mac, w) == [] and not ax.browser_shown(mac.number(w))
    mac.browsers.add(7)
    mac.show(page(secret(A)), app=7, place=(5, 5, 250, 90), behind=False)
    assert covered(mac, w) == [A] and ax.browser_shown(mac.number(w))


def test_a_popover_of_the_window_is_searched_with_it(mac):
    popover = Node("AXPopover", (50, 50, 200, 90), children=[secret((60, 60, 90, 80))])
    w = mac.show(Node(*BUTTON), popover)
    mac.windows.insert(0, (9, None, (45, 40, 205, 95), 0))
    assert covered(mac, w) == [(60, 60, 90, 80)]


def test_the_menu_bar_and_the_dock_are_left_alone(mac):
    w = mac.show(Node(*BUTTON))
    for app, name in ((7, "Dock"), (8, "Window Server")):
        mac.names[app] = name
        mac.windows.insert(0, (app, None, (0, 0, 2000, 1000), 20))
    assert covered(mac, w) == []


def test_a_window_that_is_not_on_the_screen_gives_no_picture(mac):
    w = mac.show(Node(*BUTTON))
    n = mac.number(w)
    mac.windows[:] = [(9, w, (700, 0, 900, 300), 0)]
    from grillo import passwords

    with pytest.raises(passwords.CannotTell):
        passwords.fields(n)


@pytest.mark.parametrize("subrole, value", [("AXSecureTextField", ""), (None, "segreta")])
def test_what_is_in_a_password_field_is_not_read(monkeypatch, subrole, value):
    monkeypatch.setattr(ax, "focused_element", lambda: "field")
    monkeypatch.setattr(ax, "attrs", lambda el, names: ["AXTextField", subrole, "Accesso", "", "segreta", None])
    assert ax.focused() == ("campo di testo", "Accesso", value)


def test_capture_numbers_the_controls_as_on_windows(fake_tree, monkeypatch):
    monkeypatch.setattr(desktop, "foreground", lambda: 5)
    monkeypatch.setattr(desktop, "title", lambda w: "Posta")
    monkeypatch.setattr(desktop, "rect", lambda w: (0, 0, 400, 300))
    monkeypatch.setattr(desktop, "pid", lambda w: 0)
    monkeypatch.setattr(screen, "focused_label", lambda: "")
    monkeypatch.setattr(screen, "_needs_ocr", lambda snap: False)
    monkeypatch.setattr(screen, "is_own", lambda w: False)
    snap = screen.capture()
    again = screen.capture()
    assert [c.label() for c in snap.controls] == ["button «Invia»", "text field «(no name)»", "check box «Ricevuta»",
                                                  "text field «(no name)»"]
    assert [c.id for c in snap.controls] == [c.id for c in again.controls]  # the same numbers at the next reading
    assert screen.last is again
    assert [c.state for c in snap.controls] == ["", "", "", ""]  # the box gives no value: not known
    fake_tree.children[5].children[0].value = 1
    assert [c.state for c in screen.capture().controls] == ["", "", "checked", ""]
    fake_tree.children[5].children[0].value = 0
    assert [c.state for c in screen.capture().controls] == ["", "", "not checked", ""]


def test_a_click_uses_the_accessibility_command_and_otherwise_the_mouse(monkeypatch):
    pressed, clicks = [], []
    monkeypatch.setattr(ax, "press", lambda el, kind: pressed.append(kind) or el == "si")
    monkeypatch.setattr(ax, "gone", lambda el: False)
    monkeypatch.setattr(keyboard, "click", lambda x, y: clicks.append((x, y)))
    assert screen._click(screen.Control(1, "pulsante", "Invia", (0, 0, 10, 20), "si")) == "ax"
    assert screen._click(screen.Control(2, "pulsante", "Altro", (0, 0, 10, 20), "no")) == "mouse"
    assert screen._click(screen.Control(3, "scritta", "Testo", (10, 10, 30, 30), None)) == "mouse"
    assert pressed == ["pulsante", "pulsante"] and clicks == [(5, 10), (20, 20)]


def test_a_sheet_takes_the_title_of_its_window(monkeypatch):
    window = SimpleNamespace(AXTitle="Senza nome", AXRole="AXWindow")
    sheet = SimpleNamespace(AXTitle="", AXRole="AXSheet", AXParent=window)
    monkeypatch.setattr(ax, "element", lambda w: {1: window, 2: sheet}[w])
    monkeypatch.setattr(ax, "attr", lambda el, name: getattr(el, name, None))
    assert ax.title(2) == "Senza nome" and ax.title(1) == "Senza nome"


def test_the_apps_are_asked_to_the_system_each_time():
    """NSWorkspace's list stays as it was at start without a run loop: TextEdit opened later was missing."""
    import subprocess
    import time

    if system.running("calcolatrice"):
        pytest.skip("la Calcolatrice è già aperta: la prova non chiude le app dell'utente")
    p = subprocess.Popen(["/usr/bin/open", "-g", "-j", "-a", "Calculator"])
    p.wait()
    try:
        for __ in range(40):
            if system.running("calcolatrice"):
                break
            time.sleep(0.25)
        assert system.running("calcolatrice")
    finally:
        for a in system.running("calcolatrice"):
            a.terminate()


# --- tools: keys, text, programs --------------------------------------------------------

@pytest.fixture
def keys_sent(monkeypatch):
    sent = []
    monkeypatch.setattr(keyboard, "combo", lambda keys: sent.append(list(keys)))
    monkeypatch.setattr(keyboard, "write", lambda text: sent.append(text))
    monkeypatch.setattr(tools, "_active_title", lambda: "TextEdit")
    monkeypatch.setattr(desktop, "foreground", lambda: 7)
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    monkeypatch.setattr(tools, "_place", lambda w: ("textedit", ""))
    tools.forget_typed()
    return sent


def test_the_mac_keys_and_their_synonyms(keys_sent):
    assert tools.press_keys("command+f option+giù win+space ⌘+a") == "Pressed command+f option+giù win+space ⌘+a in «TextEdit»"
    assert keys_sent == [["cmd", "f"], ["alt", "giu"], ["cmd", "spazio"], ["cmd", "a"]]


def test_a_wrong_key_sends_nothing(keys_sent):
    assert tools.press_keys("cmd+a pippo+x").startswith("Unknown key")
    assert keys_sent == []


def test_write_text_goes_as_text_and_is_remembered_for_the_confirmation(keys_sent, monkeypatch):
    monkeypatch.setattr(screen, "focused_label", lambda: "")
    tools.write_text("ci vediamo domani alle dieci")
    assert keys_sent == ["ci vediamo domani alle dieci"]
    assert tools._sends({"keys": "enter"})  # Enter after a message asks first, as on Windows


@pytest.mark.parametrize("keys", ["cmd+w", "cmd+q", "cmd+backspace", "cmd+shift+backspace", "cmd+enter"])
def test_the_mac_shortcuts_that_close_send_or_delete_ask_first(keys, monkeypatch):
    monkeypatch.setattr(desktop, "foreground", lambda: 7)
    assert tools._sends({"keys": keys})


def test_powershell_is_off_on_the_mac_and_the_web_pages_are_on():
    names = {s["function"]["name"] for s in tools.schemas()}
    assert "run_powershell" not in names
    assert {"read_page", "ask_page", "browse_goal"} <= names
    assert {"press_keys", "read_screen", "click", "open_program"} <= names
    assert "cmd" in tools.TOOLS["press_keys"]["schema"]["function"]["description"]


def test_an_app_is_found_by_its_name_in_italian_or_in_english(monkeypatch, tmp_path):
    apps = [("Calcolatrice", tmp_path / "Calculator.app"), ("Calculator", tmp_path / "Calculator.app"),
            ("TextEdit", tmp_path / "TextEdit.app"), ("Google Chrome", tmp_path / "Google Chrome.app")]
    monkeypatch.setattr(system, "_apps", lambda: apps)
    assert system.find_app("calcolatrice").name == "Calculator.app"
    assert system.find_app("Blocco note").name == "TextEdit.app"
    assert system.find_app("chrome").name == "Google Chrome.app"
    assert system.find_app("Photoshop") is None


def test_open_program_opens_the_app_and_waits_for_its_window(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(system, "find_app", lambda name: tmp_path / "TextEdit.app")
    monkeypatch.setattr(system, "open_path", lambda p, app=None: opened.append(p))
    monkeypatch.setattr(tools, "_windows", lambda: [])
    monkeypatch.setattr(tools, "_to_front_when_open", lambda before: "Senza titolo")
    assert tools.open_program("TextEdit") == "TextEdit opened, in the foreground «Senza titolo»"
    assert opened == [tmp_path / "TextEdit.app"]


def test_close_program_quits_the_app_politely(monkeypatch):
    app = SimpleNamespace(localizedName=lambda: "TextEdit", isTerminated=lambda: True)
    quit_ = []
    monkeypatch.setattr(system, "running", lambda name: [app])
    monkeypatch.setattr(system, "quit_app", lambda a: quit_.append(a))
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    assert tools.close_program("textedit") == "Closed TextEdit"
    assert quit_ == [app]
    assert tools.describe_call("close_program", {"name": "textedit"}) == tools._("Close {name}").format(name="TextEdit")


# --- the model, the console, the single Grillo ------------------------------------------

def test_the_prompt_speaks_of_a_mac_and_of_its_shortcuts():
    prompt = llm.system_prompt()
    assert "{user}'s Mac" in prompt and "Windows PC" not in prompt and "cmd+c" in prompt
    prompt.format(user="Anna", language="Italian", now="lunedì", where="", plan="", journal="")


def test_grillo_s_terminal_window_is_its_own_and_the_others_are_not(monkeypatch):
    monkeypatch.setattr(ax, "ancestors", lambda: {100, 200})
    monkeypatch.setattr(desktop, "pid", lambda w: {1: 100, 2: 100, 3: 300}[w])
    monkeypatch.setattr(desktop, "title", lambda w: {1: "Grillo — python", 2: "zsh", 3: "Grillo"}[w])
    assert screen.is_own(1) and not screen.is_own(2) and not screen.is_own(3)


def test_a_second_grillo_does_not_start(monkeypatch, tmp_path):
    from grillo import instance

    monkeypatch.setenv("APPDATA", str(tmp_path))   # where the lock is
    first = instance.lock()
    assert first is not None and instance.lock() is None
    first.close()
    assert instance.lock() is not None


def test_the_glass_card_stays_on_screen_when_grillo_is_not_the_active_app(tmp_path, monkeypatch):
    """A Qt Tool window hides when its app is no longer the active one: after the Write field the card vanished
    as soon as the work app came back in front (and with it its buttons for VoiceOver)."""
    import os

    pytest.importorskip("PySide6", reason="without PySide6 there is no card")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from grillo import overlay

    monkeypatch.setattr(overlay, "data_dir", lambda: tmp_path)
    app = QApplication.instance() or QApplication([])
    card = overlay.Overlay(on_event=lambda ev: None)
    try:
        assert card.testAttribute(Qt.WA_MacAlwaysShowToolWindow)
    finally:
        card.deleteLater()
        app.processEvents()


# --- an app that does not answer -------------------------------------------------------

def test_the_time_limit_of_the_questions_comes_with_ax():
    """The assistant loads ax.py and never events.py: the limit must be set there."""
    import subprocess

    code = ("import ApplicationServices as AS\n"
            "limits = []\n"
            "AS.AXUIElementSetMessagingTimeout = lambda el, seconds: limits.append(seconds)\n"
            "import sys, grillo.mac.ax as ax\n"
            "assert 'grillo.mac.events' not in sys.modules\n"
            "assert limits == [ax.TIMEOUT], limits")
    done = subprocess.run([sys.executable, "-c", code], cwd=ax.__file__.rsplit("/grillo/", 1)[0], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stderr


def _silent_after(monkeypatch, fake_tree, n, seconds):
    """The app answers n questions about its elements, then each one fails after that many seconds."""
    asked, clock, real = [], [0.0], ax.attrs

    def attrs(el, names, **options):
        asked.append(el.title or el.value)
        if len(asked) <= n:
            return real(el, names)
        clock[0] += seconds
        if options.get("strict"):
            raise ax.Hung("AXRole")
        return [None] * len(names)

    monkeypatch.setattr(ax, "attrs", attrs)
    monkeypatch.setattr(ax, "answer", lambda el, name: "AXWindow")
    monkeypatch.setattr(ax, "time", SimpleNamespace(monotonic=lambda: clock[0]), raising=False)
    return asked


def test_a_window_that_stops_answering_is_read_as_far_as_it_goes(fake_tree, monkeypatch):
    asked = _silent_after(monkeypatch, fake_tree, 3, ax.TIMEOUT)
    controls, texts = ax._read(5, 600, 800)
    assert [c[1] for c in controls] == ["Invia", ""] and texts == []
    assert len(asked) == 4  # each of the others would wait as long


def test_one_element_that_fails_at_once_does_not_stop_the_reading(fake_tree, monkeypatch):
    asked = _silent_after(monkeypatch, fake_tree, 3, 0.0)  # a dead page inside a window that is alive
    ax._read(5, 600, 800)
    assert len(asked) == 8


def test_a_hung_window_is_asked_once(fake_tree, monkeypatch):
    def hung(el, name):
        raise ax.Hung(name)

    asked = _silent_after(monkeypatch, fake_tree, 0, ax.TIMEOUT)
    monkeypatch.setattr(ax, "answer", hung)
    assert ax._read(5, 600, 800) == ([], []) and asked == []


def test_a_press_the_app_has_not_answered_is_not_done_again(monkeypatch):
    """A button that opens a dialog can answer only when that closes: a click after it would press it twice."""
    done = []
    monkeypatch.setattr(ax, "attr_actions", lambda el: ["AXPress", "AXConfirm"])
    monkeypatch.setattr(ax.AS, "AXUIElementPerformAction", lambda el, action: done.append(action) or ax.CANNOT_COMPLETE)
    assert ax.press("el", "pulsante") is True and done == ["AXPress"]


# --- the assistant inside the whole Grillo ---------------------------------------------

def test_assistant_main_runs_the_run_loop_on_mac(monkeypatch):
    import sys as _sys
    import threading

    from grillo import assistant, route, stt

    loops, made, links = [], [], []

    class FakeRunLoop:
        def runUntilDate_(self, date):
            loops.append(threading.current_thread())
            if len(loops) >= 3 and links:  # the supervisor asks to quit, once the assistant has its channel
                links[0].callback({"t": "esci"}, b"")

    class FakeLink:
        def __init__(self, name, callback, on_closed=None):
            self.callback = callback
            links.append(self)

        def send(self, *a, **k):
            pass

        ask = reply = send

    class FakeGrillo:
        def __init__(self, **kw):
            made.append(threading.current_thread())
            self.brain = SimpleNamespace(cancel=lambda: None)
            self.speaker = SimpleNamespace(stop=lambda: None)

    foundation = SimpleNamespace(
        NSRunLoop=SimpleNamespace(currentRunLoop=lambda: FakeRunLoop()),
        NSDate=SimpleNamespace(dateWithTimeIntervalSinceNow_=lambda s: s))
    monkeypatch.setitem(_sys.modules, "Foundation", foundation)
    monkeypatch.setattr(assistant.platform, "MAC", True)
    monkeypatch.setattr(assistant, "Link", FakeLink)
    monkeypatch.setattr(stt, "whisper_missing", lambda: False)
    monkeypatch.setattr(route, "prepare", lambda: None)
    monkeypatch.setattr(assistant.settings, "read", lambda key: False if key != "decider.engine" else "cloud")
    monkeypatch.setattr(assistant, "Pronunciation", lambda: SimpleNamespace(load=lambda: None))

    assistant.main(FakeGrillo)

    main = threading.main_thread()
    assert len(loops) >= 3 and all(t is main for t in loops)
    assert [t.name for t in made] == ["assistente"]
