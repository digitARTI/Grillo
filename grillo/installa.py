# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Installing Grillo for colleagues, from the package made with tools\\create_package.py.

    "Install Grillo.cmd" in the package       python\\pythonw -m grillo.installa
    Start menu > Grillo > Uninstall Grillo     python\\pythonw -m grillo.installa --remove

It copies the package to %LOCALAPPDATA%\\Grillo (no administrator permissions), puts Grillo
in Automatic Run (reader and assistant together, see supervisor.py), in the Start menu,
with its settings, and on the desktop; then it starts Grillo. The Start menu shortcut has the
key Ctrl+Alt+G (START_KEY), which starts Grillo from anywhere. If the board is plugged in, the
assistant uses it.
Reinstalling updates the program and keeps the settings, the apps' memory, the logs and the position
of the overlay. Uninstalling removes everything: program, shortcuts, memory, logs, the user's
settings and the keys in the Credential Manager.

For tests: --folder DIR installs elsewhere, --shortcuts DIR puts the shortcuts there
instead of in Automatic Run, the Start menu and the desktop, --now starts without waiting for
the click and closes the window at the end, --no-start does not start Grillo at the end.
The Italian spellings of 0.1.x-0.2.1 (--rimuovi, --cartella, --collegamenti, --subito, --non-avviare) still work,
hidden from --help: the 0.1.x zip-install Uninstall shortcut calls --rimuovi (docs/compat-contracts.md 5.5, 5.6).
"""

import argparse
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout

from . import overlay as ui
from .config import ROOT
from .i18n import N_, _, current_language
from .installa_passi import is_grillo_dir, stop_running, remove_user_data

log = logging.getLogger("grillo.installa")

DEFAULT_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Grillo"
# Put back identical to the package (old files removed). Not modelli\: the package has no models, and the voices and
# models there were downloaded at the person's request (or came with an older package): a reinstall keeps them.
SYNCED = ("grillo", "python")
# The package files of 0.2 and of 0.1.x (create_package.py): they stay in the package.
NOT_COPIED = {"logs", "memoria", "overlay.ini", "Install Grillo.cmd", "README.txt",
              "Installa Grillo.cmd", "LEGGIMI.txt"}
OLD_FILES = ("CODICE_SORGENTE.txt",)  # renamed in 0.2 (SOURCE_CODE.txt): removed from an old install
CARD = 440
MAX_PATH = 259  # Windows, if long paths are not enabled (usually they are not)
FLAGS = ["-E", "-s"]  # as in create_package: no PYTHONPATH & co. nor the user's libraries


def _shell():
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    return win32com.client.Dispatch("WScript.Shell")


def shortcut_dirs(override: Path | None) -> tuple[Path, Path]:
    """(Automatic Run, Grillo folder in the Start menu)."""
    if override:
        return override / "Esecuzione automatica", override / "Menu Start" / "Grillo"
    shell = _shell()
    return Path(shell.SpecialFolders("Startup")), Path(shell.SpecialFolders("Programs")) / "Grillo"


def desktop_dir(override: Path | None) -> Path:
    if override:
        return override / "Desktop"
    return Path(_shell().SpecialFolders("Desktop"))






def _copy(src: Path, dst: Path, step) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while chunk := fi.read(4 << 20):
            fo.write(chunk)
            step(len(chunk))
    shutil.copystat(src, dst)


def install(src: Path, dst: Path, links: Path | None, progress, start: bool = True) -> None:
    """Copies the package, sets up the shortcuts and starts Grillo. progress(fraction, text)."""
    progress(0, _("Closing Grillo, if it is open…"))
    stop_running(dst)
    if src.resolve() != dst.resolve():
        progress(0, _("Getting the copy ready…"))
        todo, wanted = [], set()
        for path in src.rglob("*"):
            rel = path.relative_to(src)
            if rel.parts[0] in NOT_COPIED or path.is_dir():
                continue
            wanted.add(rel)
            target = dst / rel
            st = path.stat()
            if target.exists():
                old = target.stat()
                if old.st_size == st.st_size and int(old.st_mtime) == int(st.st_mtime):
                    continue  # already the same (reinstalling)
            todo.append((path, target, st.st_size))
        longest = max((len(str(rel)) for rel in wanted), default=0)
        if len(str(dst)) + 1 + longest > MAX_PATH:
            raise RuntimeError(f"the path {dst} is too long for Windows: choose a folder of at most "
                               f"{MAX_PATH - 1 - longest} characters")
        log.info("Copying %d files (%d MB) from %s to %s", len(todo), sum(s for *__, s in todo) >> 20, src, dst)
        for top in SYNCED:  # files of an old version the package no longer has
            for old in (dst / top).rglob("*") if (dst / top).exists() else ():
                if old.is_file() and old.relative_to(dst) not in wanted and "__pycache__" not in old.parts:
                    old.unlink()
        total = sum(size for *__, size in todo) or 1
        done = 0
        last = 0.0
        lock = threading.Lock()

        def step(n: int) -> None:
            nonlocal done, last
            with lock:
                done += n
                if time.monotonic() - last > 0.1:
                    last = time.monotonic()
                    progress(done / total, _("Copying files… {done} of {total} MB").format(done=done >> 20, total=total >> 20))

        # Several files at a time: on every new file the antivirus does its check, and one after another
        # (7500 files) the wait adds up.
        t0 = time.monotonic()
        with ThreadPoolExecutor(8) as pool:
            for f in [pool.submit(_copy, path, target, step) for path, target, __ in todo]:
                f.result()
        log.info("Copied in %.0f s", time.monotonic() - t0)
        # A full package starts from zero: the leftovers of the code-only updates are no longer needed.
        shutil.rmtree(dst / "grillo.vecchia", ignore_errors=True)
        shutil.rmtree(dst / "grillo.guasta", ignore_errors=True)
        shutil.rmtree(dst / "aggiornamenti", ignore_errors=True)
        for old in OLD_FILES:
            (dst / old).unlink(missing_ok=True)
        # The libraries' .pyc files are not in the package: making them now halves the first start
        # of Grillo (from about a minute to half a minute), when the colleague plugs in the board and waits.
        progress(1, _("Getting Python ready for the first start…"))
        t0 = time.monotonic()
        subprocess.run([str(dst / "python" / "python.exe"), *FLAGS, "-m", "compileall", "-q", "-j", "0",
                        str(dst / "python" / "Lib" / "site-packages"), str(dst / "grillo")],
                       cwd=dst, creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=900)
        log.info("Python compiled in %.0f s", time.monotonic() - t0)
    progress(1, _("Adding Grillo to the Start menu and the desktop…"))
    startup, menu = shortcut_dirs(links)
    folders = {"avvio": startup, "menu": menu, "desktop": desktop_dir(links)}
    for folder, name, args, what in LINKS:
        if not isinstance(name, str):  # the other language's one goes away (and the one of 0.1.x, in Italian)
            for other in name.values():
                (folders[folder] / other).unlink(missing_ok=True)
        if folder == "avvio" and not _start_wanted():
            continue
        key = START_KEY if (folder, name) == ("menu", "Grillo.lnk") else ""
        _link(folders[folder], link_name(name), args, what, dst, key)
    if not start:
        return
    progress(1, _("Starting Grillo…"))
    subprocess.Popen([str(dst / "python" / "pythonw.exe"), *FLAGS, "-m", "avvio"], cwd=dst, close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


# Starts Grillo from anywhere, like Ctrl+Alt+N for NVDA. Windows reads the key only from the shortcuts in the
# Start menu and on the desktop: it is on the Start menu one, which is always there (the desktop icon can be removed).
# The same key is in installatore/grillo.iss.
START_KEY = "CTRL+ALT+G"

# The Settings and Uninstall shortcuts have the name of Grillo's language, like those of the installer
# (installatore/grillo.iss). Each install removes the other language's ones, so there are never two of each.
SETTINGS_LINK = {"en": "Grillo Settings.lnk", "it": "Impostazioni di Grillo.lnk"}
UNINSTALL_LINK = {"en": "Uninstall Grillo.lnk", "it": "Disinstalla Grillo.lnk"}

# (where, file name, or the names by language, pythonw arguments, description to translate with _() when the
# shortcut is written). The Startup shortcut is always Grillo.lnk: autostart() and every uninstaller look for it.
LINKS = (
    ("avvio", "Grillo.lnk", "-E -s -m avvio", N_("Grillo: screen reader and assistant, when you sign in to Windows")),
    ("menu", "Grillo.lnk", "-E -s -m avvio", N_("Grillo: screen reader and assistant")),
    ("desktop", "Grillo.lnk", "-E -s -m avvio", N_("Grillo: screen reader and assistant (Ctrl+Alt+G)")),
    ("menu", SETTINGS_LINK, "-E -s -m grillo --settings", N_("The Grillo settings")),
    ("menu", UNINSTALL_LINK, "-E -s -m grillo.installa --remove", N_("Removes Grillo from this PC")),
)


def link_name(name: str | dict[str, str]) -> str:
    """The file name of a shortcut in Grillo's language (English if the language has none)."""
    if isinstance(name, str):
        return name
    return name.get(current_language(), name["en"])


def _link(folder: Path, name: str, args: str, what: str, dst: Path, key: str = "") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    lnk = _shell().CreateShortcut(str(folder / name))
    lnk.TargetPath, lnk.Arguments, lnk.WorkingDirectory = str(dst / "python" / "pythonw.exe"), args, str(dst)
    lnk.Description = _(what)
    if key:
        lnk.Hotkey = key
    icon = dst / "grillo" / "risorse" / "grillo.ico"
    if icon.exists():
        lnk.IconLocation = str(icon)
    lnk.Save()


def _start_wanted() -> bool:
    try:
        from .settings import read

        return bool(read("general.start_with_windows"))
    except Exception:
        return True


def autostart(yes: bool, links: Path | None = None) -> bool:
    """Puts Grillo in or takes it out of Automatic Run (the setting "Start Grillo when you sign in to
    Windows"). Only when installed: in development there is no package to start. True if done."""
    if not is_grillo_dir(ROOT):
        log.info("Start with Windows: Grillo is not installed here (%s), changing nothing", ROOT)
        return False
    startup, __ = shortcut_dirs(links)
    if yes:
        __, name, args, what = LINKS[0]
        _link(startup, name, args, what, ROOT)
    else:
        (startup / "Grillo.lnk").unlink(missing_ok=True)
    log.info("Start with Windows %s", "on" if yes else "off")
    return True


def remove(dst: Path, links: Path | None) -> None:
    """Closes Grillo, removes the shortcuts, the user's settings and the keys; the folder is
    deleted on exit."""
    if not is_grillo_dir(dst):
        raise RuntimeError(f"there is no Grillo in {dst}")
    stop_running(dst)
    startup, menu = shortcut_dirs(links)
    (startup / "Grillo.lnk").unlink(missing_ok=True)
    (desktop_dir(links) / "Grillo.lnk").unlink(missing_ok=True)
    shutil.rmtree(menu, ignore_errors=True)
    try:  # the JAWS name the reader registers for itself while it is open (receivers.py)
        from . import receivers

        receivers.remove_registration()
    except Exception as e:
        log.warning("JAWS registration not removed: %s", e)
    if links is None:  # in tests with --shortcuts the user's real data stays
        remove_user_data()




def delete_later(dst: Path) -> None:
    """Deletes the folder a few seconds after exit: the Python that is running is inside it."""
    if not is_grillo_dir(dst):
        return
    subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{dst}"', cwd=os.environ.get("TEMP", "C:\\"),
                     creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS)


# --- window ------------------------------------------------------------------------------

def _speak(text: str) -> None:
    """Says the text with the Windows voice, without waiting. Grillo is not running yet:
    whoever does not already have a screen reader on would hear nothing. With GRILLO_MUTE=1 (or GRILLO_MUTO=1) it stays silent."""
    if "1" in (os.environ.get("GRILLO_MUTE"), os.environ.get("GRILLO_MUTO")):
        return
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        global _voice
        _voice = _voice or win32com.client.Dispatch("SAPI.SpVoice")
        _voice.Speak(text, 1 | 2)  # asynchronous, and interrupts the previous sentence
    except Exception:
        log.debug("The Windows voice is not available", exc_info=True)


_voice = None


def _spoken_error(e: BaseException, dst: Path) -> str:
    """An error in simple words, fit to be listened to: the detail stays in the log."""
    if isinstance(e, PermissionError):
        line = _("I cannot write in {folder}. Close Grillo and the other programs that use that folder, then "
                 "try again.").format(folder=dst)
    elif isinstance(e, OSError) and e.errno == 28:
        line = _("There is not enough space on the disk. Free some and try again.")
    elif isinstance(e, OSError) and getattr(e, "winerror", 0) == 206:
        line = _("The path is too long. Choose a folder closer to the root of the disk.")
    else:
        line = _("Something did not work.")
    return _("{problem} The details are in the install.log file, in the Grillo logs folder.").format(problem=line)


class Progress(QProgressBar):
    """The progress bar: for Windows it is a real bar with its value, not a mute drawing."""

    def __init__(self, card: ui.GlassCard):
        super().__init__(card)
        self._card = card
        self.setRange(0, 100)
        self.setTextVisible(False)
        self.setFixedHeight(6)
        self.setAccessibleName(_("Progress"))

    def paintEvent(self, _):
        value = self.value() / 100
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        track = QPainterPath()
        track.addRoundedRect(r, 3, 3)
        p.fillPath(track, self._card.theme.button_hover)
        if value > 0:
            fill = QPainterPath()
            fill.addRoundedRect(QRectF(r.x(), r.y(), max(6.0, r.width() * value), r.height()), 3, 3)
            g = QLinearGradient(0, 0, r.width(), 0)
            g.setColorAt(0, ui.BLUE.lighter(130))
            g.setColorAt(1, ui.BLUE)
            p.fillPath(fill, g)


class Window(ui.GlassCard):
    _sig_progress = Signal(float, str)
    _sig_done = Signal(bool, str)

    def __init__(self, removing: bool, src: Path, dst: Path, links: Path | None, now: bool):
        super().__init__(CARD, overlay=False)
        self.removing, self.src, self.dst, self.links, self.now = removing, src, dst, links, now
        self.do_not_start = False  # for tests: installs without starting Grillo
        self._delete_on_exit = False
        self.code = 0
        self.setWindowTitle(_("Uninstall Grillo") if removing else _("Install Grillo"))
        root = QVBoxLayout(self)
        root.setContentsMargins(ui.MARGIN + 18, ui.MARGIN + 16, ui.MARGIN + 18, ui.MARGIN + 16)
        root.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(12)
        self._orb = ui.Orb(self)
        self._orb.set_mode("idle")
        head.addWidget(self._orb)
        self._title = QLabel(self)
        self._title.setFont(ui.text_font(17, QFont.DemiBold))
        head.addWidget(self._title, 1)
        root.addLayout(head)
        self._orb.setAccessibleName("")  # decorative: the state is already in the title and the text
        self._body = QLabel(self)
        self._body.setWordWrap(True)
        self._body.setFont(ui.text_font(13))
        self._body.setFixedWidth(CARD - 36)
        root.addWidget(self._body)
        self._bar = Progress(self)
        self._bar.hide()
        root.addWidget(self._bar)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self._no = ui.GlassButton(self, ui.CLOSE, _("Cancel"), size=34, focusable=True)
        self._no.clicked.connect(self.close)
        self._yes = ui.GlassButton(self, ui.CLOSE if removing else ui.CHECK, _("Uninstall") if removing else _("Install"),
                                   accent=ui.RED if removing else ui.BLUE, size=34, focusable=True)
        self._yes.clicked.connect(self._start)
        self._ok = ui.GlassButton(self, ui.CHECK, _("Close"), accent=ui.BLUE, size=34, focusable=True)
        self._ok.clicked.connect(self.close)
        self._ok.hide()
        for b in (self._no, self._yes, self._ok):
            buttons.addWidget(b)
        root.addLayout(buttons)
        self._sig_progress.connect(self._on_progress)
        self._sig_done.connect(self._on_done)
        if removing:
            self._show(_("Uninstall Grillo"), _(
                "I am removing Grillo from this PC: the program in {folder}, the shortcuts, the memory of the apps, "
                "the logs, your settings and the saved keys.").format(folder=self.dst))
        else:
            self._show(_("Install Grillo"), _(
                "Grillo, the screen reader and voice assistant, installs for your user in {folder} (about 650 MB, "
                "no administrator permissions needed).\n\nThen it starts by itself when you sign in to Windows and "
                "reads the screen while you use the keyboard, with a Windows voice. You turn on the assistant in the "
                "guided setup of the first start: it downloads what it needs, then answers if you speak to it holding "
                "down the Grillo key (Insert) plus V.").format(folder=self.dst))
        self.restyle()
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)
        self._last_quarter = -1
        self.setTabOrder(self._yes, self._no)
        if now:
            QTimer.singleShot(300, self._start)

    def showEvent(self, e):
        super().showEvent(e)
        if not self._yes.isHidden() and not self.now and not getattr(self, "_opened", False):
            self._opened = True
            self._yes.setFocus()  # Enter starts, Esc closes: no mouse
            _speak((_("{title}. Press Enter to uninstall, Escape to cancel.") if self.removing else
                    _("{title}. Press Enter to install, Escape to cancel.")).format(title=self.windowTitle()))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and (self._no.isVisible() or self._ok.isVisible()):
            self.close()
            return
        super().keyPressEvent(e)

    def restyle(self) -> None:
        t = self.theme
        self._title.setStyleSheet(f"color:{ui.css(t.text)};")
        self._body.setStyleSheet(f"color:{ui.css(t.text2)};")

    def _show(self, title: str, body: str) -> None:
        self._title.setText(title)
        self._body.setText(body)
        self._yes.setAccessibleDescription(body)  # the screen reader says it together with the button
        self.adjustSize()

    def _start(self) -> None:
        self._yes.hide()
        self._no.hide()
        self._orb.set_mode("thinking")
        if self.removing:
            self._show(_("Uninstalling Grillo…"), _("Closing Grillo and removing the shortcuts."))
            _speak(_("Uninstalling Grillo."))
        else:
            self._bar.show()
            self._show(_("Installing Grillo…"), _("Getting the copy ready…"))
            _speak(_("Installing Grillo. It takes about a minute."))
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self) -> None:
        try:
            if self.removing:
                remove(self.dst, self.links)
                self._delete_on_exit = True
                self._sig_done.emit(True, _("Grillo has been removed from this PC. The folder is deleted as soon as "
                                          "you close this window."))
            else:
                install(self.src, self.dst, self.links, self._sig_progress.emit, start=not self.do_not_start)
                self._sig_done.emit(True, _("Done! Grillo is starting and will speak shortly. At the first start a "
                                          "guided setup asks the few things that are needed. Grillo plus N opens "
                                          "the menu; Grillo is also in the Start menu, with its settings."))
        except Exception as e:
            log.exception("Installation or removal failed")
            self._sig_done.emit(False, _spoken_error(e, self.dst))

    def _on_progress(self, value: float, text: str) -> None:
        self._bar.setValue(int(value * 100))
        self._body.setText(text)
        fourth = int(value * 4)
        if fourth > self._last_quarter and fourth < 4:  # one announcement every quarter, not every step
            self._last_quarter = fourth
            if fourth:
                _speak(_("{percent} percent.").format(percent=fourth * 25))

    def _on_done(self, ok: bool, text: str) -> None:
        log.info("Finished (%s): %s", "ok" if ok else "error", text)
        self.code = 0 if ok else 1
        self._orb.set_mode("idle" if ok else "error")
        self._bar.hide()
        self._show((_("Grillo has been uninstalled") if self.removing else _("Grillo is installed")) if ok else
                   _("It did not work"), text)
        self.setWindowTitle((_("Grillo uninstalled") if self.removing else _("Grillo installed")) if ok else
                            (_("Uninstalling Grillo failed") if self.removing else _("Installing Grillo failed")))
        self._ok.show()
        self._ok.setFocus()
        self._ok.setAccessibleDescription(text)
        _speak(f"{self._title.text()}. {text}")
        if self.now:  # whoever launches --now does not see the window: time to hear the outcome
            QTimer.singleShot(2000 if "1" in (os.environ.get("GRILLO_MUTE"), os.environ.get("GRILLO_MUTO")) else 8000, self.close)

    def closeEvent(self, e):
        if self._delete_on_exit:
            delete_later(self.dst)
        super().closeEvent(e)
        QApplication.exit(self.code)


# The Italian spellings of 0.1.x-0.2.1 -> the English option with the same dest
ITALIAN_FLAGS = {"--rimuovi": "--remove", "--cartella": "--folder", "--collegamenti": "--shortcuts",
                 "--subito": "--now", "--non-avviare": "--no-start"}


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="grillo.installa", description="Installs or removes Grillo.")
    parser.add_argument("--remove", action="store_true", help="remove Grillo from this PC", dest="remove")
    parser.add_argument("--folder", type=Path, default=DEFAULT_DIR, help="where to install it", dest="folder")
    parser.add_argument("--shortcuts", type=Path, help="where to put the shortcuts (for tests)", dest="shortcuts")
    parser.add_argument("--now", action="store_true", help="do not wait for the click, and close at the end",
                        dest="immediately")
    parser.add_argument("--no-start", action="store_true", help="do not start Grillo at the end (for tests)",
                        dest="do_not_start")
    # default=SUPPRESS: an alias that is not given leaves the English option's default (DEFAULT_DIR) alone
    hidden = {"help": argparse.SUPPRESS, "default": argparse.SUPPRESS}
    parser.add_argument("--rimuovi", action="store_true", dest="remove", **hidden)
    parser.add_argument("--cartella", type=Path, dest="folder", **hidden)
    parser.add_argument("--collegamenti", type=Path, dest="shortcuts", **hidden)
    parser.add_argument("--subito", action="store_true", dest="immediately", **hidden)
    parser.add_argument("--non-avviare", action="store_true", dest="do_not_start", **hidden)
    return parser.parse_args(argv)


def main() -> None:
    args = parse_arguments()
    try:  # the installation log, next to Grillo's
        (args.folder / "logs").mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, filename=args.folder / "logs" / "install.log", encoding="utf-8",
                            format="%(asctime)s %(levelname)s %(message)s")
    except OSError:
        pass
    log.info("%s from %s to %s", "Uninstalling" if args.remove else "Installing", ROOT, args.folder)
    app = ui.app()
    w = Window(args.remove, ROOT, args.folder, args.shortcuts, args.immediately)
    w.do_not_start = args.do_not_start
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
