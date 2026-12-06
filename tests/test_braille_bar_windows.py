# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove del braille che servono Windows: liblouis.dll vera, la ricerca dei dispositivi HID, i tasti della
barra nel lettore. Una barra vera non serve: quella si prova a mano (logs/braille.log)."""

import sys
import time
from types import SimpleNamespace

import pytest

from grillo.i18n import _

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")


def test_liblouis_at_6_dots_puts_the_capital_sign_and_positions_match():
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp6")
    assert t.version.startswith("3.")
    cells, since, a = t("Ciao")
    assert len(cells) == 5                    # il segno di maiuscola prende una cella in più
    assert since == [0, 2, 3, 4]                 # la C è dopo il segno
    assert a[0] == a[1] == 0 and a[2:] == [1, 2, 3]
    assert all(0 <= c <= 0x3F for c in cells)  # 6 punti: niente punti 7 e 8


def test_liblouis_at_8_dots_is_one_character_one_cell_like_the_fallback_table():
    from grillo.braille_translate import Louis, table_8_dots

    t = Louis("it-it-comp8")
    text = "Grillo 2026, è già qui?"
    cells, since, a = t(text)
    assert cells == table_8_dots(text)[0]
    assert since == a == list(range(len(text)))


def test_liblouis_copes_with_characters_outside_the_basic_plane_and_empty_text():
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp8")
    cells, since, _ = t("a\U0001F600b")
    assert len(since) == 3 and len(cells) >= 3
    assert t("") == ([], [], [])


def test_hid_devices_are_found_without_errors():
    from grillo import braille_hid

    paths = braille_hid.paths()
    assert isinstance(paths, list)
    assert all(p.startswith("\\\\?\\") for p in paths)


def test_the_finder_starts_and_stops_without_a_bar():
    from grillo import braille_hid

    arrived = []
    c = braille_hid.Finder(arrived.append, each=0.2)
    time.sleep(0.6)
    c.stop()
    # Su questo PC non c'è una barra: niente deve arrivare al lettore, e niente deve cadere.
    assert all(m[0] != "barra" or m[1] is None for m in arrived)


@pytest.fixture
def with_bar(fake_reader, fake_display, monkeypatch):
    from grillo import braille
    from grillo.braille_hid import Gesture

    l = fake_reader
    l.braille = braille.Braille(fake_display)
    arrows = []
    monkeypatch.setattr(type(l), "_rotor_arrow", lambda self, vk, ctrl: arrows.append(vk))
    monkeypatch.setattr(type(l), "rotor_context", lambda self: "testo")
    l._last_element, l._line, l._word, l._read = {"tipo": 50004}, None, "", None
    return l, fake_display, arrows, Gesture


def test_forward_and_back_scroll_the_bar(with_bar):
    l, display, arrows, Gesture = with_bar
    l.braille.element([("nome", "a" * 30), ("ruolo", "pulsante")])
    l._bar_keys(Gesture(frozenset({"avanti"})), time.perf_counter())
    assert display.cursor is None and arrows == []
    l._bar_keys(Gesture(frozenset({"indietro"})), time.perf_counter())
    assert arrows == []


def test_at_the_end_of_the_line_forward_goes_to_the_next_line(with_bar, monkeypatch):
    l, display, arrows, Gesture = with_bar
    monkeypatch.setattr(type(l), "_more_lines", lambda self, when: True)
    l._line = ("ciao", 1)
    l._line_to_braille()
    l._bar_keys(Gesture(frozenset({"avanti"})), time.perf_counter())
    assert arrows == [0x28, 0x24]   # giù e Inizio


def test_a_routing_key_brings_the_cursor_to_that_character(with_bar):
    l, display, arrows, Gesture = with_bar
    l._line = ("ciao mondo", 2)
    l._line_to_braille()
    l._bar_keys(Gesture(frozenset(), (7,)), time.perf_counter())
    assert arrows == [0x27] * 5
    arrows.clear()
    l._line = ("ciao mondo", 7)
    l._line_to_braille()
    l._bar_keys(Gesture(frozenset(), (0,)), time.perf_counter())
    assert arrows == [0x25] * 7


def test_a_routing_key_on_a_message_closes_it_and_that_is_all(with_bar):
    l, display, arrows, Gesture = with_bar
    l._line = ("ciao", 0)
    l._line_to_braille()
    l.braille.message("Salvato", time.perf_counter())
    l._bar_keys(Gesture(frozenset(), (3,)), time.perf_counter())
    assert arrows == [] and display.line == "ciao"


def test_the_joystick_makes_the_arrows(with_bar):
    l, display, arrows, Gesture = with_bar
    l._bar_keys(Gesture(frozenset({"joystick_giu"})), time.perf_counter())
    assert arrows == [0x28]


def test_the_connected_and_disconnected_bar_is_said(fake_reader, fake_display):
    from types import SimpleNamespace

    bar = SimpleNamespace(name="Orbit Reader 20", cells=20, write=fake_display.write)
    fake_reader.bars = SimpleNamespace(bar=bar)
    fake_reader._bar(bar)
    assert fake_reader.voice.spoken[-1] == "Barra braille collegata: Orbit Reader 20, 20 celle"
    fake_reader._bar(None)
    assert fake_reader.voice.spoken[-1] == "Barra braille scollegata"


def test_hid_and_serial_ports_are_found_with_vid_and_pid():
    from grillo import braille_io

    hid = braille_io.hid_present()
    assert all(t.kind == "hid" and t.where.startswith("\\\\?\\") for t in hid)
    assert all(t.kind == "seriale" for t in braille_io.serials_present())


def test_the_finder_with_the_vendor_drivers_starts_and_stops_without_a_bar():
    from grillo import braille_hid, braille_vendors

    assert [m.NAME for m in braille_vendors.driver()] == ["Help Tech", "Eurobraille", "Baum", "HumanWare Brailliant"]
    arrived = []
    c = braille_hid.Finder(arrived.append, each=0.2, vendors=True, exclude={"COM1"})
    time.sleep(0.8)
    c.stop()
    assert all(m[0] != "barra" or m[1] is None for m in arrived)


@pytest.fixture
def written(with_bar, monkeypatch):
    from grillo import braille_keys

    l, display, arrows, Gesture = with_bar
    sent = []
    monkeypatch.setattr(braille_keys, "write", lambda text, delete=0: sent.append((delete, text)) or True)
    monkeypatch.setattr(braille_keys, "press", lambda text: sent.append(("premi", text)) or True)
    l._line = ("", 0)
    return l, sent, Gesture


def _dots(*n):
    return frozenset(f"punto{i}" for i in n)


def test_from_the_braille_keyboard_it_writes_and_the_bar_and_echo_follow(written):
    l, sent, Gesture = written
    for p in ((1, 4), (2, 4), (1,), (1, 3, 5)):            # c i a o, tabella a 8 punti di riserva
        l._bar_keys(Gesture(_dots(*p)), time.perf_counter())
    l._bar_keys(Gesture(frozenset({"spazio"})), time.perf_counter())
    assert "".join(t for c, t in sent) == "ciao "
    assert l._line == ("ciao ", 5)
    assert "ciao" in l.voice.spoken                            # l'eco della parola, come dalla tastiera


def test_the_dot_7_deletes_the_last_letter_of_the_word(written):
    l, sent, Gesture = written
    l._bar_keys(Gesture(_dots(1)), time.perf_counter())
    l._bar_keys(Gesture(_dots(7)), time.perf_counter())
    assert sent == [(0, "a"), (1, "")] and l._line == ("", 0)


def test_space_and_dots_make_the_map_commands(written, monkeypatch):
    l, sent, Gesture = written
    l._bar_keys(Gesture(_dots(1, 5) | {"spazio"}), time.perf_counter())
    assert sent == [("premi", "esc")]


def test_study_mode_says_the_character_and_does_not_move_the_cursor(with_bar):
    l, display, arrows, Gesture = with_bar
    l._line = ("ciao", 0)
    l._line_to_braille()
    l._bar_keys(Gesture(_dots(2, 3, 4) | {"spazio"}), time.perf_counter())
    assert l._studio and display.line == "studio"        # anche chi non sente lo sa
    l.braille.close_message()
    l._bar_keys(Gesture(frozenset(), (2,)), time.perf_counter())
    assert l.voice.spoken[-1] == "a" and arrows == []


def test_an_assistant_confirmation_is_given_with_s_on_the_braille_keyboard(with_bar):
    l, display, arrows, Gesture = with_bar
    sent = []
    l.channel = SimpleNamespace(send=sent.append)
    l.keys = SimpleNamespace(capture=None)
    l._ask_confirm("Invio il messaggio a Marco")
    assert display.line.startswith("Invio il messaggio")
    l._confirm_asked -= 1.0                                     # la domanda è stata letta
    l._bar_keys(Gesture(_dots(2, 3, 4)), time.perf_counter())   # s
    assert sent == [{"t": "confirm", "a": "assistente", "v": True, "src": "nucleo"}]
    assert not display.line.startswith("Invio il messaggio")


# I casi della segnalazione liblouis #1783 (NVDA #18110): a 6 punti si scrivevano cifre al posto di a-j, a 8
# punti la lettera dopo «h» spariva. Testo -> celle -> testo deve tornare uguale, con liblouis vera.
ITALIAN_CASES = ["abcdefghij", "hai", "chiave", "(prova)", "è però più così perché città lunedì", "Ciao Mondo",
                 "perché?"]


@pytest.mark.parametrize("table", ["it-it-comp6", "it-it-comp8"])
@pytest.mark.parametrize("text", ITALIAN_CASES)
def test_liblouis_italian_round_trips(table, text):
    from grillo.braille_translate import Louis

    t = Louis(table)
    assert t.back(t(text)[0]) == text


@pytest.mark.parametrize("table", ["en-ueb-g1", "en-us-comp8"])
@pytest.mark.parametrize("text", ["abcdefghij", "Hello World", "the quick brown fox", "what's this?"])
def test_liblouis_english_loads_and_round_trips(table, text):
    from grillo.braille_translate import Louis, choose

    t = Louis(table)
    cells, since, _ = t(text)
    assert cells and len(since) == len(text)
    assert t.back(cells) == text
    assert isinstance(choose(table)[0], Louis)


@pytest.mark.parametrize("text", ITALIAN_CASES)
def test_writing_one_cell_at_a_time_ends_up_with_the_same_text(text):
    from grillo.braille_keys import Writing
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp6")
    s, written = Writing(t.back), ""
    for word in text.split(" "):
        for c in t(word)[0]:
            delete, new = s.cell(c)
            written = written[:len(written) - delete] + new
        s.end()
        written += " "
    assert written.rstrip(" ") == text


def test_at_6_dots_a_symbol_with_an_accented_letter_cell_stays_a_symbol_at_word_start():
    from grillo.braille_translate import Louis

    t = Louis("it-it-comp6")
    assert t.back(t("[x] e /usr")[0]) == "[x] e /usr"
    assert t.back(t("città")[0]) == "città"


def test_in_a_one_line_field_scrolling_past_the_end_sends_no_arrows(with_bar, monkeypatch):
    l, display, arrows, Gesture = with_bar
    monkeypatch.setattr(type(l), "_more_lines", lambda self, when: False)   # barra degli indirizzi, ricerca
    l._line = ("ciao", 1)
    l._line_to_braille()
    l._bar_keys(Gesture(frozenset({"avanti"})), time.perf_counter())
    l._bar_keys(Gesture(frozenset({"indietro"})), time.perf_counter())
    assert arrows == []


def test_in_a_web_page_the_bar_arrows_are_grillo_ones(with_bar, monkeypatch):
    l, display, arrows, Gesture = with_bar
    quick_ones = []
    monkeypatch.setattr(type(l), "rotor_context", lambda self: "web")
    monkeypatch.setattr(type(l), "_quick", lambda self, ca, m, vk, t: quick_ones.append(vk))
    l._bar_keys(Gesture(frozenset({"joystick_giu"})), time.perf_counter())
    assert quick_ones == [0x28] and arrows == []


def test_the_left_and_right_space_count_as_the_space(written):
    l, sent, Gesture = written
    l._bar_keys(Gesture(frozenset({"spazio_destro"})), time.perf_counter())
    l._bar_keys(Gesture(_dots(1, 5) | {"spazio_sinistro"}), time.perf_counter())
    assert sent == [(0, " "), ("premi", "esc")]


def test_a_window_that_refuses_the_keys_is_said_and_the_line_does_not_change(language, written, monkeypatch):
    from grillo import braille_keys

    l, sent, Gesture = written
    monkeypatch.setattr(braille_keys, "write", lambda text, delete=0: False)
    l._bar_keys(Gesture(_dots(1)), time.perf_counter())
    assert l._line == ("", 0) and l.voice.spoken[-1] == _("This window does not accept typing from the display")
    if language == "it":  # ancora
        assert l.voice.spoken[-1] == "Questa finestra non accetta la scrittura dalla barra"


def test_during_a_confirmation_a_notice_does_not_cover_the_question_and_it_can_be_scrolled(with_bar):
    l, display, arrows, Gesture = with_bar
    l.channel = SimpleNamespace(send=lambda m: None)
    l.keys = SimpleNamespace(capture=None)
    l._ask_confirm("Invio il messaggio a Marco con il riepilogo della riunione")
    l.braille.message("Nuova email", time.perf_counter())
    assert display.line.startswith("Invio il messaggio")
    spoken_texts = len(l.voice.spoken)
    l._bar_keys(Gesture(frozenset({"avanti"})), time.perf_counter())
    assert not display.line.startswith("Invio") and len(l.voice.spoken) == spoken_texts   # scorre, non ripete
    l._bar_keys(Gesture(frozenset(), (1,)), time.perf_counter())
    assert l._confirm_asked is not None                                             # l'instradamento non risponde


def test_a_multi_line_bar_is_described_with_lines_and_cells_and_the_text_fills_them(fake_reader):
    written_ones = []
    bar = SimpleNamespace(name="Monarch", cells=10 * 32, lines=10, write=lambda c, cur: written_ones.append((c, cur)))
    fake_reader._line = ("x" * 40, 35)
    fake_reader._last_element = {"tipo": 50004}
    fake_reader.bars = SimpleNamespace(bar=bar)
    fake_reader._bar(bar)
    assert fake_reader.voice.spoken[-1] == "Barra braille collegata: Monarch, 10 righe da 32 celle"
    cells, cursor = written_ones[-1]
    assert len(cells) == 320 and cursor == 35    # la riga di 40 caratteri va a capo nella seconda riga della barra


def test_what_a_command_says_goes_on_the_bar_if_the_command_has_not_already_updated_it(with_bar):
    l, display, arrows, Gesture = with_bar
    l._eco = None
    l.braille.element([("nome", "Invia"), ("ruolo", "pulsante")])

    def say(text):
        l.voice.say(text)
        l._eco.append(text)                               # come fa la voce avvolta del lettore vero

    l._with_echo(lambda: say("Ore 10 e 30"))
    assert display.line == "Ore 10 e 30"
    l.braille.close_message()
    l._with_echo(lambda: (say("Documenti"), l.braille.element([("nome", "Documenti")])))
    assert display.line == "Documenti"                     # già sulla barra: niente avviso in più
    l._with_echo(lambda: say("Titolo, Esempio Dominio"), reading=True)   # una pagina web: resta
    l.braille.timestamp(time.perf_counter() + 1000)
    assert display.line == "Titolo, Esempio Domin"[:20]


def test_the_assistant_answer_accumulates_on_the_bar(with_bar):
    l, display, arrows, Gesture = with_bar
    l._assistant = ("", 0.0)
    l._assistant_answer("Ho aperto")
    l._assistant_answer("il Blocco note.")
    assert display.line == "Ho aperto il Blocco"   # la riga del finto toglie gli spazi in fondo


def test_the_usb_list_and_bluetooth_ports_are_read_without_errors():
    from grillo import braille_io

    usb = braille_io.usb_present()
    # Una macchina virtuale (la CI) può non avere nessun dispositivo USB: l'elenco può essere vuoto.
    assert isinstance(usb, list) and all(isinstance(v, int) and isinstance(p, int) for v, p in usb)
    assert all(t.bluetooth and t.where.upper().startswith("COM") for t in braille_io.bluetooth_present())


def test_a_bar_of_an_already_stopped_search_is_closed_and_not_used(fake_reader):
    is_closed = []
    old = SimpleNamespace(name="Vecchia", cells=20, write=lambda c, cur: None, close=lambda: is_closed.append(1))
    fake_reader.bars = SimpleNamespace(bar=None)
    fake_reader._bar(old)
    assert is_closed == [1] and fake_reader.braille.display is None and fake_reader.voice.spoken == []


def test_what_a_command_says_at_length_goes_on_the_bar_to_read_not_as_a_notice(with_bar):
    l, display, arrows, Gesture = with_bar
    l._eco = None

    def says_a_lot():
        for i in range(100):
            l.voice.say(f"riga {i} della pagina")
            l._eco.append(f"riga {i} della pagina")

    l._with_echo(says_a_lot)
    assert not l.braille.has_message() and display.line.startswith("riga 0 della pagin")


def test_a_new_question_to_the_assistant_restarts_the_answer(with_bar):
    l, display, arrows, Gesture = with_bar
    l._assistant = ("", 0.0)
    l._assistant_answer("Risposta di prima.")
    l._assistant = ("", 0.0)          # come fa Grillo+V quando si comincia a parlare
    l._assistant_answer("Nuova.")
    assert display.line == "Nuova."


def test_with_formatting_on_the_bold_of_the_line_goes_on_the_bar(with_bar, monkeypatch):
    from grillo import braille

    l, display, arrows, Gesture = with_bar
    l.braille = braille.Braille(display, highlight=str.upper)
    asked = []
    monkeypatch.setattr(the_events(), "line_formatting", lambda: asked.append(1) or [(5, 10)])
    l._formatting, l._formats = True, None
    l._line = ("ciao mondo", 0)
    l._formats_of("ciao mondo")
    l._line_to_braille()
    assert display.line == "ciao MONDO"
    l._line_to_braille()
    assert len(asked) == 1                     # la stessa riga non si richiede


def the_events():
    from grillo import events

    return events


def test_without_brltty_the_attempt_fails_at_once():
    from grillo import braille_brlapi

    t = time.perf_counter()
    with pytest.raises(OSError):
        braille_brlapi.Driver(lambda g: None, lambda d: None)
    assert time.perf_counter() - t < 2.0     # la ricerca ogni 3 secondi non deve rallentare


def test_a_confirmation_is_also_given_with_the_s_translated_by_brltty(with_bar):
    l, display, arrows, Gesture = with_bar
    sent = []
    l.channel = SimpleNamespace(send=sent.append)
    l.keys = SimpleNamespace(capture=None)
    l._ask_confirm("Spengo il PC")
    l._confirm_asked -= 1.0
    l._bar_keys(Gesture(frozenset({"carattere:s"})), time.perf_counter())
    assert sent and sent[0]["v"] is True
