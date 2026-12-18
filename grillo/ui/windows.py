# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""The small windows of the interface: Grillo menu, keyboard commands, pronunciation dictionary,
history and diagnostics. Standard controls only, each with its name."""

import json
import logging
import threading
import time

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QHBoxLayout,
                               QHeaderView, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from .. import dictionary, migrate, settings
from ..i18n import _, ngettext
from ..install_mode import data_dir
from ..settings import read
from .settings_window import name_widget

log = logging.getLogger("grillo.ui")


def _button(text: str, action, description: str = "") -> QPushButton:
    b = QPushButton(text)
    name_widget(b, text.replace("&", "").rstrip("…"), description)
    b.clicked.connect(action)
    return b


class MenuGrillo(QDialog):
    """Grillo+N: the same list as the icon menu, in a window used with the arrows."""

    def __init__(self, ui):
        super().__init__()
        from . import MENU_ITEMS

        self.ui = ui
        self.setWindowTitle(_("Grillo menu"))
        name_widget(self, _("Grillo menu"))
        v = QVBoxLayout(self)
        self.listing = QListWidget()
        name_widget(self.listing, _("Grillo menu"), _("Arrow keys to choose, Enter to open, Escape to close"))
        for key, text in MENU_ITEMS:
            voice = QListWidgetItem(_(text).replace("&", "").rstrip("…"))
            voice.setData(Qt.UserRole, key)
            self.listing.addItem(voice)
        self.listing.setCurrentRow(0)
        self.listing.itemActivated.connect(self._choice)
        self.listing.installEventFilter(self)
        v.addWidget(self.listing)
        self.resize(320, 300)

    def eventFilter(self, obj, ev) -> bool:
        # Enter opens the item everywhere: on the Mac a list would activate it only with Command+O.
        if (obj is self.listing and ev.type() == QEvent.Type.KeyPress and ev.key() in (Qt.Key_Return, Qt.Key_Enter)
                and self.listing.currentItem() is not None):
            self._choice(self.listing.currentItem())
            return True
        return super().eventFilter(obj, ev)

    def _choice(self, voice: QListWidgetItem) -> None:
        key = voice.data(Qt.UserRole)
        self.close()
        self.ui.open_(key)


class KeyCapture(QDialog):
    """"Press the new key": press the key to use with the Grillo key (not needed here: the
    reader would hold it), with Control or Shift if wanted. Esc cancels."""

    def __init__(self, ui, command: str):
        super().__init__()
        self.key = None
        self.setWindowTitle(_("New key"))
        name_widget(self, _("New key"))
        v = QVBoxLayout(self)
        self.text = _('New key for "{command}". Press the key to use with the Grillo key, with Control, '
                       "Shift or Alt if you like. Escape cancels.").format(command=command)
        explain = QLabel(self.text)
        explain.setWordWrap(True)
        explain.setFocusPolicy(Qt.StrongFocus)  # takes the keys, and the reader reads it on arrival
        name_widget(explain, self.text)
        v.addWidget(explain)
        self.resize(420, 120)
        ui.say(self.text)

    def keyPressEvent(self, e) -> None:
        from ..commands import UNASSIGNABLE, key

        vk = e.nativeVirtualKey()
        if e.key() == Qt.Key_Escape:
            self.reject()
            return
        if vk in UNASSIGNABLE or e.key() in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            return  # a modifier alone: wait for the real key
        self.key = key(bool(e.modifiers() & Qt.ControlModifier), bool(e.modifiers() & Qt.ShiftModifier), int(vk),
                            bool(e.modifiers() & Qt.AltModifier))
        self.accept()


class CommandsWindow(QDialog):
    def __init__(self, ui):
        super().__init__()
        from .. import commands
        from ..commands import WITHOUT_GRILLO
        from ..keys import GRILLO_KEYS

        self.ui, self.c = ui, commands
        self.setWindowTitle(_("Grillo keyboard commands"))
        name_widget(self, _("Grillo keyboard commands"))
        v = QVBoxLayout(self)
        key_name = GRILLO_KEYS[read("keyboard.grillo_key")][1]
        intro = QLabel(_("Hold down the Grillo key ({key}) and press the key of the command. The commands "
                         "are grouped by topic: up and down arrows to move, right and left to open and close "
                         'a topic. To change a key, choose the command and press "Change key". At the end '
                         "there are the keys that do not use the Grillo key and the touchpad gestures, which "
                         "cannot be changed. Pressed twice in a row, the Grillo key does its normal job.").format(key=key_name))
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.tree = QTreeWidget()
        name_widget(self.tree, _("Grillo commands"))
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels([_("Command"), _("Keys")])
        self.tree.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setStretchLastSection(False)
        self.voices: dict[str, QTreeWidgetItem] = {}  # method -> its entry in the tree
        for argument, methods in commands.CATEGORIES:
            branch = QTreeWidgetItem(self.tree, [argument])
            for method in methods:
                voice = QTreeWidgetItem(branch)
                voice.setData(0, Qt.UserRole, method)
                self.voices[method] = voice
        # Keys without the Grillo key (web pages, review, gestures, always) cannot be changed: read only.
        for argument, where, listing, with_capital in WITHOUT_GRILLO:
            branch = QTreeWidgetItem(self.tree, [argument])
            for keys, what in listing:
                voice = QTreeWidgetItem(branch, [what, keys])
                voice.setData(0, Qt.AccessibleTextRole, f"{what}: {keys}")
                if with_capital and len(keys) == 1:
                    explain = _("{where} With Shift it goes backwards. This key cannot be changed.").format(where=where)
                else:
                    explain = _("{where} This key cannot be changed.").format(where=where)
                voice.setData(0, Qt.UserRole + 1, explain)
        self.tree.expandAll()
        v.addWidget(self.tree, 1)
        self.explanation = QLabel()
        self.explanation.setWordWrap(True)
        # Only for sighted users: whoever uses the reader hears the explanation already on the tree entry, and here
        # with Tab would hear only the label name (Grillo's reader does not read its text).
        self.explanation.setFocusPolicy(Qt.NoFocus)
        v.addWidget(self.explanation)
        self.tree.currentItemChanged.connect(self._show_explanation)
        line = QHBoxLayout()
        for b in (_button(_("Change &key…"), self._change, _("The chosen command gets another key")),
                  _button(_("&Reset this one"), self._restore, _("The chosen command goes back to its default key")),
                  _button(_("Reset &all"), self._restore_all, _("All commands go back to their default keys"))):
            line.addWidget(b)
        v.addLayout(line)
        v.addWidget(_button(_("&Close"), self.close))
        self.resize(760, 640)
        self._fill()
        self.tree.setCurrentItem(self.tree.topLevelItem(0).child(0))
        self.tree.setFocus()

    def _fill(self) -> None:
        """Write keys and explanations into the entries that already exist: the tree is not rebuilt, so after a change
        you stay on the same entry and the reader does not lose its place."""
        choices = self.c.custom()
        keys = {m: t for t, (m, spoken, __) in self.c.active_ones(choices).items() if spoken}
        what = self.c.descriptions()
        for method, voice in self.voices.items():
            t = keys.get(method)
            name = _("Grillo plus {key}").format(key=self.c.key_name(t)) if t else _("no key")
            if method in choices:
                name += " " + _("(changed)")
            explain = self.c.EXPLANATIONS.get(method, "")
            voice.setText(0, what.get(method, method))
            voice.setText(1, name)
            voice.setToolTip(0, explain)
            voice.setData(0, Qt.UserRole + 1, explain)
            # The reader says a single column: in the first we put everything, explanation included (any
            # key interrupts it). Not as a description: Grillo's reader does not read it.
            voice.setData(0, Qt.AccessibleTextRole, f"{what.get(method, method)}, {name}. {explain}")
        self.tree.resizeColumnToContents(1)
        self._show_explanation(self.tree.currentItem())

    def _show_explanation(self, voice: QTreeWidgetItem | None, *__) -> None:
        if voice is None:
            text = ""
        elif voice.parent() is None:
            text = ngettext("{topic}: {n} command.", "{topic}: {n} commands.", voice.childCount()).format(
                topic=voice.text(0), n=voice.childCount())
        else:
            text = voice.data(0, Qt.UserRole + 1) or ""
        self.explanation.setText(text)
        self.explanation.setAccessibleName(text or _("Explanation of the chosen command"))

    def _method(self) -> str | None:
        """The chosen command; None on a topic or on a web-page key, which cannot be changed."""
        voice = self.tree.currentItem()
        method = voice.data(0, Qt.UserRole) if voice is not None else None
        if voice is not None and not method:
            self.ui.say(_("This is a topic: choose one of its commands") if voice.parent() is None
                         else _("The keys that do not use the Grillo key cannot be changed"))
        return method

    def applica(self, method: str, key) -> bool:
        """Give the key to the command; if another had it, ask before taking it away. True if done."""
        choices = self.c.custom()
        what = self.c.descriptions()
        other = self.c.active_ones(choices).get(key)
        if other and other[0] != method:
            r = QMessageBox.question(self, _("Key already used"),
                                     _('Grillo plus {key} is already used for "{command}". Move it here? That '
                                       "command will have no key until you give it one.").format(
                                         key=self.c.key_name(key), command=what.get(other[0], other[0])),
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return False
            if other[1]:  # it was the main key of a command: that command is left without one
                choices[other[0]] = None
        choices[method] = key
        return self._save(choices, _("Grillo plus {key}: {command}").format(
            key=self.c.key_name(key), command=what.get(method, method)))

    def _save(self, choices: dict, spoken: str) -> bool:
        try:
            self.c.save_custom(choices)
        except Exception as e:
            QMessageBox.warning(self, _("Commands"), _("I cannot save: {error}").format(error=e))
            return False
        self.ui.settings_changed(["tasti"])
        self._fill()
        self.ui.say(spoken)
        return True

    def _change(self) -> None:
        method = self._method()
        if not method:
            return
        d = KeyCapture(self.ui, self.c.descriptions().get(method, method))
        if d.exec() and d.key:
            self.applica(method, d.key)

    def _restore(self) -> None:
        method = self._method()
        choices = self.c.custom()
        if method and method in choices:
            del choices[method]
            self._save(choices, _("Default key restored"))
        elif method:
            self.ui.say(_("This command already has its default key"))

    def _restore_all(self) -> None:
        r = QMessageBox.question(self, _("Reset"), _("Reset all commands to their default keys?"),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r == QMessageBox.Yes:
            self._save({}, _("All default keys restored"))


class DictionaryWindow(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo pronunciation dictionary"))
        name_widget(self, _("Grillo pronunciation dictionary"))
        v = QVBoxLayout(self)
        intro = QLabel(_('The words the voice gets wrong, and how to say them. "Exact match" applies only to '
                         "the word written exactly like this, capitals included."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.table = QTableWidget(0, 3)
        name_widget(self.table, _("Dictionary words"))
        self.table.setHorizontalHeaderLabels([_("Written"), _("Said"), _("Exact match")])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for voice in dictionary.read_voices():
            self._line(voice)
        v.addWidget(self.table, 1)
        line = QHBoxLayout()
        for b in (_button(_("&Add"), lambda: self._line({"written": "", "spoken": "", "match_case": False}, True)),
                  _button(_("&Remove"), self._remove, _("Removes the selected word")),
                  _button(_("&Listen"), self._listen, _("Says how the selected word is pronounced")),
                  _button(_("&Save"), self._save), _button(_("&Close"), self.close)):
            line.addWidget(b)
        v.addLayout(line)
        self.resize(640, 460)

    def _line(self, voice: dict, new_one: bool = False) -> None:
        i = self.table.rowCount()
        self.table.insertRow(i)
        self.table.setItem(i, 0, QTableWidgetItem(voice["written"]))
        self.table.setItem(i, 1, QTableWidgetItem(voice["spoken"]))
        check = QTableWidgetItem()
        check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        check.setCheckState(Qt.Checked if voice["match_case"] else Qt.Unchecked)
        self.table.setItem(i, 2, check)
        if new_one:
            self.table.setCurrentCell(i, 0)
            self.table.editItem(self.table.item(i, 0))

    def _entries(self) -> list[dict]:
        out = []
        for i in range(self.table.rowCount()):
            written = (self.table.item(i, 0).text() if self.table.item(i, 0) else "").strip()
            if written:
                out.append({"written": written, "spoken": (self.table.item(i, 1).text() or "").strip(),
                            "match_case": self.table.item(i, 2).checkState() == Qt.Checked})
        return out

    def _remove(self) -> None:
        i = self.table.currentRow()
        if i >= 0:
            self.table.removeRow(i)
            if self.table.rowCount():
                self.table.setCurrentCell(min(i, self.table.rowCount() - 1), 0)
            self.ui.say(_("Word removed"))

    def _listen(self) -> None:
        i = self.table.currentRow()
        if i >= 0 and self.table.item(i, 1):
            # raw: what is written in the box must be heard, not a rewrite of it
            self.ui.say(self.table.item(i, 1).text() or self.table.item(i, 0).text(), raw=True)

    def _save(self) -> None:
        try:
            dictionary.save_voices(self._entries())
        except Exception as e:
            QMessageBox.warning(self, _("Dictionary"), _("I cannot save: {error}").format(error=e))
            return
        self.ui.settings_changed(["dizionario"])
        self.ui.say(_("Dictionary saved"))


class History:
    """The questions and answers of this session; also in a file if security.history is on."""

    def __init__(self):
        self.voices: list[tuple[str, str, str]] = []  # (time, role, text)
        self._file = self._old_file = None
        user = settings.SETTINGS.user_file
        if user is not None:
            self._file = user.parent / "history.jsonl"
            self._old_file = user.parent / "cronologia.jsonl"  # 0.1.x: copied once to history.jsonl (migrate.py)
            if read("security.history"):
                self._load()

    def _load(self) -> None:
        try:
            for line in self._file.read_text(encoding="utf-8").splitlines()[-500:]:
                d = migrate.history_line(json.loads(line))  # the keys of 0.1.x too
                self.voices.append((d["time"], d["role"], d["text"]))
        except (OSError, ValueError, KeyError):
            pass

    def add(self, role: str, text: str) -> None:
        voice = (time.strftime("%d/%m %H:%M"), role, text)
        self.voices.append(voice)
        if self._file is not None and read("security.history"):
            try:
                self._file.parent.mkdir(parents=True, exist_ok=True)
                with self._file.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"time": voice[0], "role": role, "text": text}, ensure_ascii=False) + "\n")
            except OSError as e:
                log.warning("History not saved: %s", e)

    def _remove_files(self) -> None:
        # The copy left for a rollback goes too: the user asked for the history not to stay on disk.
        for f in (self._file, self._old_file):
            if f is not None:
                f.unlink(missing_ok=True)

    def save_to_file(self, yes: bool) -> None:
        if not yes:
            self._remove_files()  # off: what was on disk does not stay

    def delete(self) -> None:
        self.voices.clear()
        self._remove_files()

    def text(self) -> str:
        who = {"user": _("You"), "grillo": "Grillo"}
        return "\n\n".join(f"{hour} {who.get(role, role)}: {t}" for hour, role, t in self.voices) or \
            _("No conversation yet.")


class HistoryWindow(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("History of the conversation with Grillo"))
        name_widget(self, _("History of the conversation with Grillo"))
        v = QVBoxLayout(self)
        self.text = QPlainTextEdit(ui.history.text())
        self.text.setReadOnly(True)
        self.text.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        name_widget(self.text, _("Conversation"))
        v.addWidget(self.text, 1)
        line = QHBoxLayout()
        for b in (_button(_("Co&py all"), lambda: (QApplication.clipboard().setText(ui.history.text()), ui.say(_("Copied")))),
                  _button(_("Clear &history"), self._clear), _button(_("&Close"), self.close)):
            line.addWidget(b)
        v.addLayout(line)
        self.resize(640, 520)
        self.text.setFocus()

    def _clear(self) -> None:
        r = QMessageBox.question(self, _("Clear the history"), _("Clear the whole conversation history?"),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        self.ui.history.delete()
        self.text.setPlainText(self.ui.history.text())
        self.ui.say(_("History cleared"))


class _State(QObject):
    arrived = Signal(object)


class DiagnosticsWindow(QDialog):
    LOGS = ("supervisor.log", "reader.log", "braille.log", "assistant.log", "interface.log")

    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo diagnostics"))
        name_widget(self, _("Grillo diagnostics"))
        self._state = _State()
        self._state.arrived.connect(self._show_state)
        v = QVBoxLayout(self)
        self.processes = QTableWidget(0, 6)
        name_widget(self.processes, _("Grillo processes"))
        self.processes.setHorizontalHeaderLabels([_("Process"), _("State"), "PID", _("Starts"), _("Last code"),
                                                  _("Administrator apps")])
        self.processes.verticalHeader().setVisible(False)
        self.processes.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.processes.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.processes.setMaximumHeight(140)
        v.addWidget(self.processes)
        line = QHBoxLayout()
        label = QLabel(_("&Log:"))
        self.log_name = QComboBox()
        name_widget(self.log_name, _("Log"))
        label.setBuddy(self.log_name)
        self.log_name.addItems(self.LOGS)
        self.log_name.currentTextChanged.connect(self._show_log)
        line.addWidget(label)
        line.addWidget(self.log_name, 1)
        v.addLayout(line)
        self.lines = QPlainTextEdit()
        self.lines.setReadOnly(True)
        self.lines.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        name_widget(self.lines, _("Last lines of the log"))
        v.addWidget(self.lines, 1)
        line = QHBoxLayout()
        for b in (_button(_("Re&fresh"), self.aggiorna),
                  _button(_("Restart the &assistant"), lambda: self._restart("assistente")),
                  _button(_("Restart the &reader"), lambda: self._restart("nucleo")),
                  _button(_("Copy the re&port"), self._copy, _("Copies the state, the settings and the logs "
                                                                "to the clipboard, without the keys")),
                  _button(_("&Close"), self.close)):
            line.addWidget(b)
        v.addLayout(line)
        self.resize(820, 560)
        self.aggiorna()

    def aggiorna(self) -> None:
        def ask() -> None:
            col = getattr(self.ui, "col", None)
            r = col.ask({"t": "stato?", "a": "supervisore"}, 2.0) if col else None
            self._state.arrived.emit(r)

        threading.Thread(target=ask, daemon=True).start()
        self._show_log(self.log_name.currentText())

    def _show_state(self, r) -> None:
        processes = (r or {}).get("processi") or []
        self.processes.setRowCount(len(processes))
        for i, p in enumerate(processes):
            state = _("stopped, too many crashes") if p.get("rinuncia") else (
                _("running") if p.get("vivo") else _("stopped"))
            if p.get("vivo") and not p.get("collegato"):
                state = _("running, not connected")
            for j, value in enumerate((p["chi"], state, p.get("pid") or "-", p.get("avvii"),
                                        "-" if p.get("ultimo_codice") is None else p["ultimo_codice"],
                                        self._ui_access_text(p.get("ui_access")))):
                self.processes.setItem(i, j, QTableWidgetItem(str(value)))
        if r is None:
            self.processes.setRowCount(1)
            self.processes.setItem(0, 0, QTableWidgetItem(_("The supervisor does not answer")))

    @staticmethod
    def _ui_access_text(value: str | None) -> str:
        """The supervisor's "ui_access" of the core (Supervisor.state): whether it reads the apps started as
        administrator."""
        return {"yes": _("readable"), "pending": _("not yet known"), "fell_back": _("not readable (fell back)"),
                "per_user": _("not expected (per-user install)"),
                "standard": _("not expected (standard account)")}.get(value or "", "-")

    @staticmethod
    def _queue(name: str, n: int = 60) -> str:
        f = data_dir() / "logs" / name
        try:
            return "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return _("(no log {name})").format(name=f.name)

    def _show_log(self, name: str) -> None:
        self.lines.setPlainText(self._queue(name))
        self.lines.moveCursor(self.lines.textCursor().MoveOperation.End)

    def _restart(self, who: str) -> None:
        self.ui.send("supervisore", {"t": "riavvia", "chi": who})
        self.ui.say(_("Restarting the assistant") if who == "assistente" else _("Restarting the reader"))

    def _copy(self) -> None:
        I = settings
        lines = [_("Grillo report"), time.strftime("%Y-%m-%d %H:%M:%S"), "", _("Processes:")]
        for i in range(self.processes.rowCount()):
            lines.append("  " + " | ".join((self.processes.item(i, j).text() if self.processes.item(i, j) else "")
                                           for j in range(self.processes.columnCount())))
        lines += ["", _("Settings (keys only say whether they are there):")]
        for k in I.SCHEMA:
            lines.append(f"  {k} = {I._show(I.SETTINGS, k)} ({I.SETTINGS.origin(k)})")
        for text in I.SETTINGS.problems.values():
            lines.append("  " + _("Problem: {text}").format(text=text))
        for name in self.LOGS:
            lines += ["", f"--- {name} ---", self._queue(name, 40)]
        QApplication.clipboard().setText("\n".join(lines))
        self.ui.say(_("Report copied to the clipboard"))
