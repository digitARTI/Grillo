# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Installazione di Grillo per i colleghi, dal pacchetto fatto con tools\\crea_pacchetto.py.

    «Installa Grillo.cmd» nel pacchetto        python\\pythonw -m grillo.installa
    menu Start > Grillo > Disinstalla Grillo    python\\pythonw -m grillo.installa --rimuovi

Copia il pacchetto in %LOCALAPPDATA%\\Grillo (niente permessi di amministratore), mette Grillo
in Esecuzione automatica (lettore e assistente insieme, vedi supervisore.py) e nel menu Start,
con le sue impostazioni; poi avvia Grillo. Se si attacca la scheda, la usa l'assistente.
Reinstallare aggiorna il programma e tiene impostazioni, memoria delle app, log e posizione
dell'overlay. Disinstallare toglie tutto: programma, collegamenti, memoria, log, impostazioni
dell'utente e chiavi nella Gestione credenziali.

Per le prove: --cartella DIR installa altrove, --collegamenti DIR mette lì i collegamenti
invece che in Esecuzione automatica e nel menu Start, --subito parte senza aspettare il clic
e chiude la finestra alla fine.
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

import psutil
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout

from . import overlay as ui
from .config import ROOT

log = logging.getLogger("grillo.installa")

DEFAULT_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Grillo"
SYNCED = ("grillo", "python", "modelli")  # rimesse identiche al pacchetto (via i file vecchi)
NOT_COPIED = {"logs", "memoria", "overlay.ini", "Installa Grillo.cmd", "LEGGIMI.txt"}
CARD = 440
MAX_PATH = 259  # Windows, se i percorsi lunghi non sono abilitati (di solito non lo sono)
FLAGS = ["-E", "-s"]  # come in crea_pacchetto: niente PYTHONPATH & co. né librerie dell'utente


def _shell():
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    return win32com.client.Dispatch("WScript.Shell")


def shortcut_dirs(override: Path | None) -> tuple[Path, Path]:
    """(Esecuzione automatica, cartella Grillo nel menu Start)."""
    if override:
        return override / "Esecuzione automatica", override / "Menu Start" / "Grillo"
    shell = _shell()
    return Path(shell.SpecialFolders("Startup")), Path(shell.SpecialFolders("Programs")) / "Grillo"


def is_grillo_dir(folder: Path) -> bool:
    """Una cartella dove è installato Grillo: solo lì si chiudono processi e si cancella."""
    return (folder / "grillo" / "installa.py").is_file() and (folder / "python" / "pythonw.exe").is_file()


def stop_running(folder: Path) -> int:
    """Chiude Grillo e l'agente che girano da quella cartella (tranne questo processo)."""
    if not is_grillo_dir(folder):
        return 0
    folder = folder.resolve()
    found = []
    for p in psutil.process_iter(["exe"]):
        try:
            exe = p.info["exe"]
            if p.pid != os.getpid() and exe and Path(exe).resolve().is_relative_to(folder):
                p.terminate()
                found.append(p)
        except (psutil.Error, OSError, ValueError):
            continue
    _, alive = psutil.wait_procs(found, timeout=5)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    return len(found)


def _copy(src: Path, dst: Path, step) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while chunk := fi.read(4 << 20):
            fo.write(chunk)
            step(len(chunk))
    shutil.copystat(src, dst)


def install(src: Path, dst: Path, links: Path | None, progress, avvia: bool = True) -> None:
    """Copia il pacchetto, sistema i collegamenti e avvia Grillo. progress(frazione, testo)."""
    progress(0, "Chiudo Grillo, se è aperto…")
    stop_running(dst)
    if src.resolve() != dst.resolve():
        progress(0, "Preparo la copia…")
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
                    continue  # già uguale (reinstallazione)
            todo.append((path, target, st.st_size))
        longest = max((len(str(rel)) for rel in wanted), default=0)
        if len(str(dst)) + 1 + longest > MAX_PATH:
            raise RuntimeError(f"il percorso {dst} è troppo lungo per Windows: scegli una cartella di al massimo "
                               f"{MAX_PATH - 1 - longest} caratteri")
        log.info("Copio %d file (%d MB) da %s in %s", len(todo), sum(s for *_, s in todo) >> 20, src, dst)
        for top in SYNCED:  # file di una versione vecchia che il pacchetto non ha più
            for old in (dst / top).rglob("*") if (dst / top).exists() else ():
                if old.is_file() and old.relative_to(dst) not in wanted and "__pycache__" not in old.parts:
                    old.unlink()
        total = sum(size for *_, size in todo) or 1
        done = 0
        last = 0.0
        lock = threading.Lock()

        def step(n: int) -> None:
            nonlocal done, last
            with lock:
                done += n
                if time.monotonic() - last > 0.1:
                    last = time.monotonic()
                    progress(done / total, f"Copio i file… {done >> 20} di {total >> 20} MB")

        # Più file alla volta: su ogni file nuovo l'antivirus fa il suo controllo, e in fila
        # (7500 file) l'attesa si somma.
        t0 = time.monotonic()
        with ThreadPoolExecutor(8) as pool:
            for f in [pool.submit(_copy, path, target, step) for path, target, _ in todo]:
                f.result()
        log.info("Copiati in %.0f s", time.monotonic() - t0)
        # Un pacchetto completo riparte da zero: gli avanzi degli aggiornamenti del solo codice non servono più.
        shutil.rmtree(dst / "grillo.vecchia", ignore_errors=True)
        shutil.rmtree(dst / "grillo.guasta", ignore_errors=True)
        shutil.rmtree(dst / "aggiornamenti", ignore_errors=True)
        # I .pyc delle librerie non sono nel pacchetto: farli adesso dimezza il primo avvio
        # di Grillo (da circa un minuto a mezzo), quando il collega attacca la scheda e aspetta.
        progress(1, "Preparo Python per il primo avvio…")
        t0 = time.monotonic()
        subprocess.run([str(dst / "python" / "python.exe"), *FLAGS, "-m", "compileall", "-q", "-j", "0",
                        str(dst / "python" / "Lib" / "site-packages"), str(dst / "grillo")],
                       cwd=dst, creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=900)
        log.info("Python compilato in %.0f s", time.monotonic() - t0)
    progress(1, "Aggiungo Grillo al menu Start…")
    startup, menu = shortcut_dirs(links)
    for folder, name, args, what in COLLEGAMENTI:
        if folder == "avvio" and not _avvio_voluto():
            continue
        _collegamento(startup if folder == "avvio" else menu, name, args, what, dst)
    if not avvia:
        return
    progress(1, "Avvio Grillo…")
    subprocess.Popen([str(dst / "python" / "pythonw.exe"), *FLAGS, "-m", "avvio"], cwd=dst, close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


# (dove, nome, argomenti di pythonw, descrizione)
COLLEGAMENTI = (
    ("avvio", "Grillo.lnk", "-E -s -m avvio", "Grillo: lettore di schermo e assistente, all'accesso a Windows"),
    ("menu", "Grillo.lnk", "-E -s -m avvio", "Grillo: lettore di schermo e assistente"),
    ("menu", "Impostazioni di Grillo.lnk", "-E -s -m grillo --impostazioni", "Le impostazioni di Grillo"),
    ("menu", "Disinstalla Grillo.lnk", "-E -s -m grillo.installa --rimuovi", "Toglie Grillo da questo PC"),
)


def _collegamento(folder: Path, name: str, args: str, what: str, dst: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    lnk = _shell().CreateShortcut(str(folder / name))
    lnk.TargetPath, lnk.Arguments, lnk.WorkingDirectory = str(dst / "python" / "pythonw.exe"), args, str(dst)
    lnk.Description = what
    icon = dst / "grillo" / "risorse" / "grillo.ico"
    if icon.exists():
        lnk.IconLocation = str(icon)
    lnk.Save()


def _avvio_voluto() -> bool:
    try:
        from .impostazioni import leggi

        return bool(leggi("generale.avvio_con_windows"))
    except Exception:
        return True


def avvio_automatico(si: bool, links: Path | None = None) -> bool:
    """Mette o toglie Grillo dall'Esecuzione automatica (impostazione «Avvia Grillo all'accesso a
    Windows»). Solo da installato: in sviluppo non c'è un pacchetto da avviare. True se fatto."""
    if not is_grillo_dir(ROOT):
        log.info("Avvio con Windows: Grillo non è installato qui (%s), non cambio niente", ROOT)
        return False
    startup, _ = shortcut_dirs(links)
    if si:
        _, name, args, what = COLLEGAMENTI[0]
        _collegamento(startup, name, args, what, ROOT)
    else:
        (startup / "Grillo.lnk").unlink(missing_ok=True)
    log.info("Avvio con Windows %s", "acceso" if si else "spento")
    return True


def remove(dst: Path, links: Path | None) -> None:
    """Chiude Grillo, toglie i collegamenti, le impostazioni dell'utente e le chiavi; la cartella si
    cancella all'uscita."""
    if not is_grillo_dir(dst):
        raise RuntimeError(f"in {dst} non c'è Grillo")
    stop_running(dst)
    startup, menu = shortcut_dirs(links)
    (startup / "Grillo.lnk").unlink(missing_ok=True)
    shutil.rmtree(menu, ignore_errors=True)
    if links is None:  # nelle prove con --collegamenti i dati veri dell'utente restano
        _togli_dati_utente()


def _togli_dati_utente() -> None:
    """Impostazioni, dizionario e cronologia in %APPDATA%\\Grillo, e le chiavi Grillo:* della Gestione
    credenziali: dopo la disinstallazione non resta niente."""
    cartella = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Grillo"
    if cartella.name == "Grillo" and cartella.is_dir():
        shutil.rmtree(cartella, ignore_errors=True)
        log.info("Tolta %s", cartella)
    try:
        import pywintypes
        import win32cred

        try:
            nomi = [c["TargetName"] for c in win32cred.CredEnumerate("Grillo:*", 0)]
        except pywintypes.error:
            nomi = []
        for nome in nomi:
            win32cred.CredDelete(nome, win32cred.CRED_TYPE_GENERIC, 0)
        log.info("Tolte %d chiavi dalla Gestione credenziali", len(nomi))
    except Exception as e:
        log.warning("Chiavi non tolte dalla Gestione credenziali: %s", e)


def delete_later(dst: Path) -> None:
    """Cancella la cartella qualche secondo dopo l'uscita: il Python che gira è lì dentro."""
    if not is_grillo_dir(dst):
        return
    subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{dst}"', cwd=os.environ.get("TEMP", "C:\\"),
                     creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS)


# --- finestra ------------------------------------------------------------------------------

def _parla(testo: str) -> None:
    """Dice il testo con la voce di Windows, senza aspettare. Grillo non è ancora in esecuzione:
    chi non ha già un lettore di schermo acceso non sentirebbe niente. Con GRILLO_MUTO=1 tace."""
    if os.environ.get("GRILLO_MUTO") == "1":
        return
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        global _voce
        _voce = _voce or win32com.client.Dispatch("SAPI.SpVoice")
        _voce.Speak(testo, 1 | 2)  # asincrono, e interrompe la frase precedente
    except Exception:
        log.debug("La voce di Windows non è disponibile", exc_info=True)


_voce = None


def _errore_detto(e: BaseException, dst: Path) -> str:
    """Un errore in parole semplici, adatte a essere ascoltate: il dettaglio resta nel diario."""
    if isinstance(e, PermissionError):
        riga = f"Non riesco a scrivere in {dst}. Chiudi Grillo e gli altri programmi che usano quella cartella, poi riprova."
    elif isinstance(e, OSError) and e.errno == 28:
        riga = "Non c'è abbastanza spazio sul disco. Liberane un po' e riprova."
    elif isinstance(e, OSError) and getattr(e, "winerror", 0) == 206:
        riga = "Il percorso è troppo lungo. Scegli una cartella più vicina alla radice del disco."
    else:
        riga = "Qualcosa non è andato."
    return f"{riga} Il dettaglio è nel file installazione.log, nella cartella logs di Grillo."


class Progress(QProgressBar):
    """La barra di avanzamento: per Windows è una vera barra con il suo valore, non un disegno muto."""

    def __init__(self, card: ui.GlassCard):
        super().__init__(card)
        self._card = card
        self.setRange(0, 100)
        self.setTextVisible(False)
        self.setFixedHeight(6)
        self.setAccessibleName("Avanzamento")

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
        self.non_avviare = False  # per le prove: installa senza avviare Grillo
        self._delete_on_exit = False
        self.code = 0
        self.setWindowTitle("Disinstalla Grillo" if removing else "Installa Grillo")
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
        self._orb.setAccessibleName("")  # decorativa: lo stato è già nel titolo e nel testo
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
        self._no = ui.GlassButton(self, ui.CLOSE, "Annulla", size=34, focusable=True)
        self._no.clicked.connect(self.close)
        self._yes = ui.GlassButton(self, ui.CLOSE if removing else ui.CHECK, "Disinstalla" if removing else "Installa",
                                   accent=ui.RED if removing else ui.BLUE, size=34, focusable=True)
        self._yes.clicked.connect(self._start)
        self._ok = ui.GlassButton(self, ui.CHECK, "Chiudi", accent=ui.BLUE, size=34, focusable=True)
        self._ok.clicked.connect(self.close)
        self._ok.hide()
        for b in (self._no, self._yes, self._ok):
            buttons.addWidget(b)
        root.addLayout(buttons)
        self._sig_progress.connect(self._on_progress)
        self._sig_done.connect(self._on_done)
        if removing:
            self._show("Disinstalla Grillo", f"Tolgo Grillo da questo PC: il programma in {self.dst}, i collegamenti, "
                                             "la memoria delle app, i log, le tue impostazioni e le chiavi salvate.")
        else:
            self._show("Installa Grillo", "Grillo, lettore di schermo e assistente vocale, si installa per il tuo "
                                          f"utente in {self.dst} (circa 1,4 GB, non servono permessi di "
                                          "amministratore).\n\nPoi parte da solo all'accesso a Windows: legge lo "
                                          "schermo mentre usi la tastiera, e risponde se gli parli tenendo premuto "
                                          "il tasto Grillo (Ins) più V.")
        self.restyle()
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.center().y() - self.height() // 2)
        self._ultimo_quarto = -1
        self.setTabOrder(self._yes, self._no)
        if now:
            QTimer.singleShot(300, self._start)

    def showEvent(self, e):
        super().showEvent(e)
        if not self._yes.isHidden() and not self.now and not getattr(self, "_aperta", False):
            self._aperta = True
            self._yes.setFocus()  # Invio avvia, Esc chiude: niente mouse
            _parla(f"{self.windowTitle()}. Premi Invio per {'disinstallare' if self.removing else 'installare'}, "
                   "Esc per annullare.")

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
        self._yes.setAccessibleDescription(body)  # il lettore di schermo la dice insieme al pulsante
        self.adjustSize()

    def _start(self) -> None:
        self._yes.hide()
        self._no.hide()
        self._orb.set_mode("thinking")
        if self.removing:
            self._show("Disinstallo Grillo…", "Chiudo Grillo e tolgo i collegamenti.")
            _parla("Disinstallo Grillo.")
        else:
            self._bar.show()
            self._show("Installo Grillo…", "Preparo la copia…")
            _parla("Installo Grillo. Ci vuole circa un minuto.")
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self) -> None:
        try:
            if self.removing:
                remove(self.dst, self.links)
                self._delete_on_exit = True
                self._sig_done.emit(True, "Grillo è stato tolto da questo PC. La cartella si cancella appena chiudi "
                                          "questa finestra.")
            else:
                install(self.src, self.dst, self.links, self._sig_progress.emit, avvia=not self.non_avviare)
                self._sig_done.emit(True, "Fatto! Grillo sta partendo e tra poco parla. Al primo avvio una procedura "
                                          "guidata ti chiede le poche cose che servono. Tasto Grillo più N apre il "
                                          "menu; Grillo è anche nel menu Start, con le sue impostazioni.")
        except Exception as e:
            log.exception("Non ci sono riuscito")
            self._sig_done.emit(False, _errore_detto(e, self.dst))

    def _on_progress(self, value: float, text: str) -> None:
        self._bar.setValue(int(value * 100))
        self._body.setText(text)
        quarto = int(value * 4)
        if quarto > self._ultimo_quarto and quarto < 4:  # un annuncio ogni quarto, non ogni passo
            self._ultimo_quarto = quarto
            if quarto:
                _parla(f"{quarto * 25} per cento.")

    def _on_done(self, ok: bool, text: str) -> None:
        log.info("Finito (%s): %s", "ok" if ok else "errore", text)
        self.code = 0 if ok else 1
        self._orb.set_mode("idle" if ok else "error")
        self._bar.hide()
        self._show(("Grillo è stato disinstallato" if self.removing else "Grillo è installato") if ok else
                   "Non ci sono riuscito", text)
        self.setWindowTitle(("Grillo disinstallato" if self.removing else "Grillo installato") if ok else
                            ("Disinstallazione" if self.removing else "Installazione") + " di Grillo non riuscita")
        self._ok.show()
        self._ok.setFocus()
        self._ok.setAccessibleDescription(text)
        _parla(f"{self._title.text()}. {text}")
        if self.now:  # chi lancia --subito non vede la finestra: il tempo di sentire l'esito
            QTimer.singleShot(2000 if os.environ.get("GRILLO_MUTO") == "1" else 8000, self.close)

    def closeEvent(self, e):
        if self._delete_on_exit:
            delete_later(self.dst)
        super().closeEvent(e)
        QApplication.exit(self.code)


def main() -> None:
    parser = argparse.ArgumentParser(prog="grillo.installa", description="Installa o toglie Grillo.")
    parser.add_argument("--rimuovi", action="store_true", help="toglie Grillo da questo PC")
    parser.add_argument("--cartella", type=Path, default=DEFAULT_DIR, help="dove installarlo")
    parser.add_argument("--collegamenti", type=Path, help="dove mettere i collegamenti (per le prove)")
    parser.add_argument("--subito", action="store_true", help="senza aspettare il clic, e chiude alla fine")
    parser.add_argument("--non-avviare", action="store_true", help="non avvia Grillo alla fine (per le prove)")
    parser.add_argument("--ferma", action="store_true", help="chiude Grillo se gira da --cartella (lo chiama l'installatore)")
    parser.add_argument("--pulisci-dati", action="store_true", help="toglie impostazioni, memoria e chiavi dell'utente "
                        "(lo chiama la disinstallazione dell'installatore)")
    args = parser.parse_args()
    try:  # il diario dell'installazione, accanto a quello di Grillo
        (args.cartella / "logs").mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, filename=args.cartella / "logs" / "installazione.log", encoding="utf-8",
                            format="%(asctime)s %(levelname)s %(message)s")
    except OSError:
        pass
    if args.ferma:  # senza finestre: servono all'installatore di Inno (installatore/grillo.iss)
        log.info("Fermo Grillo in %s: %d processi", args.cartella, stop_running(args.cartella))
        return
    if args.pulisci_dati:
        _togli_dati_utente()
        return
    log.info("%s da %s verso %s", "Disinstallo" if args.rimuovi else "Installo", ROOT, args.cartella)
    app = ui.app()
    w = Window(args.rimuovi, ROOT, args.cartella, args.collegamenti, args.subito)
    w.non_avviare = args.non_avviare
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
