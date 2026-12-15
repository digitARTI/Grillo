# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the pure logic of Java programs (they run everywhere: no Windows, no Java)."""

from grillo import java as j


def info(role, name="", states="enabled,focusable,visible,showing", index=0):
    return {"name": name, "description": "", "role_en_US": role, "states_en_US": states, "indexInParent": index,
            "x": 10, "y": 20, "width": 100, "height": 30}


def test_a_button():
    d = j.description(info("push button", "Apri  conferma"), hwnd=7)
    assert (d["nome"], d["tipo"], d["abilitato"], d["hwnd"]) == ("Apri conferma", 50000, True, 7)
    assert d["rect"] == (10, 20, 100, 30) and d["java"] is True


def test_a_checkbox_with_and_without_a_check():
    d = j.description(info("check box", "Accetto la prova", "enabled,focusable,visible,showing,checked"))
    assert (d["tipo"], d["ha_spunta"], d["spunta"]) == (50002, True, 1)
    assert j.description(info("check box", "Accetto la prova"))["spunta"] == 0


def test_an_option_button_is_selected_or_not():
    d = j.description(info("radio button", "Rosso", "enabled,checked"))
    assert (d["tipo"], d["ha_selezione"], d["selezionato"]) == (50013, True, True)
    assert j.description(info("radio button", "Verde"))["selezionato"] is False


def test_an_unavailable_element():
    assert j.description(info("push button", "Salva", "focusable,visible"))["abilitato"] is False


def test_the_voice_chosen_in_a_list_arrives_as_a_label_and_becomes_a_voice_with_the_position():
    d = j.description(info("label", "secondo", index=1), kind=j.LIST_ENTRY, amount=3)
    assert (d["tipo"], d["posizione"], d["quanti"]) == (50007, 2, 3)


def test_a_tree_branch_says_whether_it_is_open():
    d = j.description(info("label", "Ramo", "enabled,selected,expanded", 0), kind=j.TREE_ITEM, amount=2)
    assert (d["tipo"], d["ha_espansione"], d["espansione"]) == (50024, True, 1)
    assert j.description(info("label", "Ramo", "enabled,collapsed"), kind=j.TREE_ITEM)["espansione"] == 0


def test_the_menu_items():
    d = j.description(info("menu", "Recenti", index=2), kind=j.MENU_ITEM, amount=4)
    assert (d["tipo"], d["di_menu"], d["posizione"], d["quanti"]) == (50011, ["sottomenu"], 3, 4)
    assert d["menu_java"] is True and "ha_espansione" not in d
    checked = j.description(info("check box", "Sola lettura", "enabled,checked"), kind=j.MENU_ITEM)
    assert checked["di_menu"] == ["spuntata"] and "ha_spunta" not in checked


def test_a_text_field_is_a_password():
    assert j.description(info("text", "Nome"))["tipo"] == 50004
    d = j.description(info("password text", "Password"))
    assert (d["tipo"], d["password"]) == (50004, True)


def test_a_slider_says_its_value():
    # JSlider: the value comes from the bridge's AccessibleValue, not from the name.
    d = j.description(info("slider", "Volume"), value="40")
    assert (d["tipo"], d["ha_valore"], d["valore"]) == (50015, True, "40")
    assert "ha_valore" not in j.description(info("slider", "Volume"))
    assert "ha_valore" not in j.description(info("push button", "OK"), value="1")


def test_an_unknown_role_does_not_break():
    d = j.description(info("desktop icon", "Cestino"))
    assert d["tipo"] is None and d["tipo_locale"] == "desktop icon" and d["nome"] == "Cestino"


def test_the_chosen_tab():
    d = j.description(info("page tab", "Scheda due", "enabled,selected", 1), kind=j.TAB, amount=2)
    assert (d["tipo"], d["selezionato"], d["posizione"], d["quanti"]) == (50019, True, 2, 2)


def test_where_to_find_the_bridge_library():
    places = j.where_to_look(r"C:\Java\jdk-21\bin\javaw.exe", {"JAVA_HOME": r"C:\Java\jdk-17", "SystemRoot": r"C:\Windows"})
    assert [p.replace("/", "\\").lower() for p in places] == [
        r"c:\java\jdk-21\bin\windowsaccessbridge-64.dll", r"c:\java\jdk-17\bin\windowsaccessbridge-64.dll",
        r"c:\windows\system32\windowsaccessbridge-64.dll"]
    assert len(j.where_to_look(None, {})) == 1


def test_the_frame_of_a_java_window():
    assert j.java_window({"tipo": 50032, "classe": "SunAwtFrame"}) and j.java_window({"classe": "SunAwtDialog"})
    assert not j.java_window({"classe": "Notepad"}) and not j.java_window(None)


def test_an_open_menu_is_not_checked():
    # of an open menu Java also says "checked": it is not a tick
    d = j.description(info("menu", "File", "enabled,selected,checked"), kind=j.MENU_ITEM, amount=2)
    assert d["di_menu"] == ["sottomenu"]
    assert j.description(info("radio button", "Grande", "enabled,checked"), kind=j.MENU_ITEM)["di_menu"] == ["spuntata"]


def test_which_state_changes_count_as_a_focus():
    # plain menu items send nothing else: they become "choices" or "focused"
    assert j.choice_now("enabled,focusable,visible,showing,selected") and j.choice_now("focused")
    assert not j.choice_now("enabled,visible") and not j.choice_now("") and not j.choice_now(None)


def _tried_paths(tmp_path, monkeypatch, ui_access):
    """Which libraries the bridge tries to load, with an app folder and a trusted one (both exist)."""
    from grillo import elevation

    app, system = tmp_path / "app" / j.LIBRARY, tmp_path / "trusted" / j.LIBRARY
    for p in (app, system):
        p.parent.mkdir()
        p.write_bytes(b"MZ")
    monkeypatch.setattr(j, "where_to_look", lambda executable: [str(app), str(system)])
    monkeypatch.setattr(elevation, "has_ui_access", lambda: ui_access)
    monkeypatch.setattr(elevation, "trusted_file", lambda p: "trusted" in p)
    monkeypatch.setattr(elevation, "_resolve", lambda p: p)
    tried = []

    def run(self, path, ready):
        tried.append(path)
        ready.set()

    monkeypatch.setattr(j.Bridge, "_run", run)
    assert j.Bridge(lambda *_: None, lambda *_: None)._start(1) is False
    return tried, str(app), str(system)


def test_with_ui_access_the_app_folder_is_not_tried(tmp_path, monkeypatch):
    tried, app, system = _tried_paths(tmp_path, monkeypatch, True)
    assert tried == [system]


def test_without_ui_access_the_order_is_unchanged(tmp_path, monkeypatch):
    tried, app, system = _tried_paths(tmp_path, monkeypatch, False)
    assert tried == [app, system]


# --- the selection ------------------------------------------------------------------------------------------------

class FakeBridge:
    """The bridge's library on one text field: the positions as Java gives them, the text at most CHUNK at a time."""

    def __init__(self, text, start, end, answers=True):
        self.text, self.start, self.end, self.answers, self.asked = text, start, end, answers, []

    def getAccessibleTextInfo(self, vm, object, info, x, y):
        info._obj.charCount = len(self.text)
        return self.answers

    def getAccessibleTextSelectionInfo(self, vm, object, info):
        info._obj.start, info._obj.end = self.start, self.end
        return self.answers

    def getAccessibleTextRange(self, vm, object, start, end, buffer, size):
        assert end - start < j.CHUNK and size == end - start + 2
        self.asked.append((start, end))
        buffer.value = self.text[start:end + 1]
        return True


def _selected(*args, **more):
    bridge = j.Bridge(lambda *_: None, lambda *_: None)
    bridge._dll, bridge._focused = FakeBridge(*args, **more), (1, 2)
    return bridge


def test_the_java_selection_is_given_as_it_is():
    assert _selected("ciao mondo", 0, 5).selection() == "ciao "
    assert _selected("uno\ndue", 2, 5).selection() == "o\nd"
    assert _selected("ciao", 3, 1).selection() == "ia"      # made backwards
    assert _selected("ciao", 2, 2).selection() == ""
    assert _selected("", 0, 0).selection() == ""


def test_a_long_java_selection_is_read_in_pieces():
    text = "abcde" * 3000
    bridge = _selected(text, 1, len(text))
    assert bridge.selection() == text[1:] and len(bridge._dll.asked) == 3
    assert len(_selected("x" * (j.SELECTION_MAX + 5), 0, j.SELECTION_MAX + 5).selection()) == j.SELECTION_MAX


def test_where_java_has_no_text_the_selection_is_not_known():
    assert _selected("ciao", 0, 2, answers=False).selection() is None
    assert j.Bridge(lambda *_: None, lambda *_: None).selection() is None


def test_the_selection_of_a_java_password_is_not_asked():
    from types import SimpleNamespace

    from grillo.app_modules.java import JavaModule

    module = JavaModule.__new__(JavaModule)
    module.l = SimpleNamespace(java=SimpleNamespace(selection=lambda: "segreto"))
    assert module.selection({"java": True}) == "segreto"
    assert module.selection({"java": True, "password": True}) is None
