# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Le finestre piccole dell'interfaccia: menu di Grillo, comandi da tastiera, dizionario di
pronuncia, cronologia e diagnostica. Solo controlli standard, ognuno con il suo nome."""

import json
import logging
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QHBoxLayout,
                               QHeaderView, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QTableWidget, QTableWidgetItem, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from .. import dizionario, impostazioni
from ..config import ROOT
from ..i18n import _, ngettext
from ..impostazioni import leggi
from .finestra_impostazioni import nomina

log = logging.getLogger("grillo.interfaccia")


def _pulsante(testo: str, fa, descrizione: str = "") -> QPushButton:
    b = QPushButton(testo)
    nomina(b, testo.replace("&", "").rstrip("…"), descrizione)
    b.clicked.connect(fa)
    return b


class MenuGrillo(QDialog):
    """Grillo+N: lo stesso elenco del menu dell'icona, in una finestra che si usa con le frecce."""

    def __init__(self, ui):
        super().__init__()
        from . import VOCI_MENU

        self.ui = ui
        self.setWindowTitle(_("Grillo menu"))
        nomina(self, _("Grillo menu"))
        v = QVBoxLayout(self)
        self.elenco = QListWidget()
        nomina(self.elenco, _("Grillo menu"), _("Arrow keys to choose, Enter to open, Escape to close"))
        for chiave, testo in VOCI_MENU:
            voce = QListWidgetItem(_(testo).replace("&", "").rstrip("…"))
            voce.setData(Qt.UserRole, chiave)
            self.elenco.addItem(voce)
        self.elenco.setCurrentRow(0)
        self.elenco.itemActivated.connect(self._scelta)
        v.addWidget(self.elenco)
        self.resize(320, 300)

    def _scelta(self, voce: QListWidgetItem) -> None:
        chiave = voce.data(Qt.UserRole)
        self.close()
        self.ui.apri(chiave)


class CatturaTasto(QDialog):
    """«Premi il nuovo tasto»: si preme il tasto da usare con il tasto Grillo (che qui non serve: lo
    terrebbe il lettore), con Control o Maiuscolo se si vuole. Esc annulla."""

    def __init__(self, ui, comando: str):
        super().__init__()
        self.tasto = None
        self.setWindowTitle(_("New key"))
        nomina(self, _("New key"))
        v = QVBoxLayout(self)
        self.testo = _('New key for "{command}". Press the key to use with the Grillo key, with Control, '
                       "Shift or Alt if you like. Escape cancels.").format(command=comando)
        spiega = QLabel(self.testo)
        spiega.setWordWrap(True)
        spiega.setFocusPolicy(Qt.StrongFocus)  # prende i tasti, e il lettore lo legge arrivandoci
        nomina(spiega, self.testo)
        v.addWidget(spiega)
        self.resize(420, 120)
        ui.dici(self.testo)

    def keyPressEvent(self, e) -> None:
        from ..comandi import NON_ASSEGNABILI, chiave

        vk = e.nativeVirtualKey()
        if e.key() == Qt.Key_Escape:
            self.reject()
            return
        if vk in NON_ASSEGNABILI or e.key() in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            return  # un modificatore da solo: si aspetta il tasto vero
        self.tasto = chiave(bool(e.modifiers() & Qt.ControlModifier), bool(e.modifiers() & Qt.ShiftModifier), int(vk),
                            bool(e.modifiers() & Qt.AltModifier))
        self.accept()


class FinestraComandi(QDialog):
    def __init__(self, ui):
        super().__init__()
        from .. import comandi
        from ..comandi import SENZA_GRILLO
        from ..tasti import TASTI_GRILLO

        self.ui, self.c = ui, comandi
        self.setWindowTitle(_("Grillo keyboard commands"))
        nomina(self, _("Grillo keyboard commands"))
        v = QVBoxLayout(self)
        nome_tasto = TASTI_GRILLO[leggi("tastiera.tasto_grillo")][1]
        intro = QLabel(_("Hold down the Grillo key ({key}) and press the key of the command. The commands "
                         "are grouped by topic: up and down arrows to move, right and left to open and close "
                         'a topic. To change a key, choose the command and press "Change key". At the end '
                         "there are the keys that do not use the Grillo key and the touchpad gestures, which "
                         "cannot be changed. Pressed twice in a row, the Grillo key does its normal job.").format(key=nome_tasto))
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.albero = QTreeWidget()
        nomina(self.albero, _("Grillo commands"))
        self.albero.setColumnCount(2)
        self.albero.setHeaderLabels([_("Command"), _("Keys")])
        self.albero.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.albero.setSelectionMode(QAbstractItemView.SingleSelection)
        self.albero.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.albero.header().setStretchLastSection(False)
        self.voci: dict[str, QTreeWidgetItem] = {}  # metodo -> la sua voce nell'albero
        for argomento, metodi in comandi.CATEGORIE:
            ramo = QTreeWidgetItem(self.albero, [argomento])
            for metodo in metodi:
                voce = QTreeWidgetItem(ramo)
                voce.setData(0, Qt.UserRole, metodo)
                self.voci[metodo] = voce
        # I tasti senza tasto Grillo (pagine web, revisione, gesti, sempre) non si cambiano: solo da leggere.
        for argomento, dove, elenco, con_maiuscolo in SENZA_GRILLO:
            ramo = QTreeWidgetItem(self.albero, [argomento])
            for tasti, cosa in elenco:
                voce = QTreeWidgetItem(ramo, [cosa, tasti])
                voce.setData(0, Qt.AccessibleTextRole, f"{cosa}: {tasti}")
                if con_maiuscolo and len(tasti) == 1:
                    spiega = _("{where} With Shift it goes backwards. This key cannot be changed.").format(where=dove)
                else:
                    spiega = _("{where} This key cannot be changed.").format(where=dove)
                voce.setData(0, Qt.UserRole + 1, spiega)
        self.albero.expandAll()
        v.addWidget(self.albero, 1)
        self.spiegazione = QLabel()
        self.spiegazione.setWordWrap(True)
        # Solo per chi guarda: chi usa il lettore sente la spiegazione già sulla voce dell'albero, e qui
        # con Tab sentirebbe solo il nome dell'etichetta (il lettore di Grillo non legge il suo testo).
        self.spiegazione.setFocusPolicy(Qt.NoFocus)
        v.addWidget(self.spiegazione)
        self.albero.currentItemChanged.connect(self._mostra_spiegazione)
        riga = QHBoxLayout()
        for b in (_pulsante(_("Change &key…"), self._cambia, _("The chosen command gets another key")),
                  _pulsante(_("&Reset this one"), self._ripristina, _("The chosen command goes back to its basic key")),
                  _pulsante(_("Reset &all"), self._ripristina_tutti, _("All commands go back to the basic keys"))):
            riga.addWidget(b)
        v.addLayout(riga)
        v.addWidget(_pulsante(_("&Close"), self.close))
        self.resize(760, 640)
        self._riempi()
        self.albero.setCurrentItem(self.albero.topLevelItem(0).child(0))
        self.albero.setFocus()

    def _riempi(self) -> None:
        """Scrive tasti e spiegazioni nelle voci che ci sono già: l'albero non si rifà, così dopo un cambio
        si resta sulla stessa voce e il lettore non perde il punto."""
        scelte = self.c.personalizzati()
        tasti = {m: t for t, (m, detto, __) in self.c.attivi(scelte).items() if detto}
        cosa = self.c.descrizioni()
        for metodo, voce in self.voci.items():
            t = tasti.get(metodo)
            nome = _("Grillo plus {key}").format(key=self.c.nome_tasto(t)) if t else _("no key")
            if metodo in scelte:
                nome += " " + _("(changed)")
            spiega = self.c.SPIEGAZIONI.get(metodo, "")
            voce.setText(0, cosa.get(metodo, metodo))
            voce.setText(1, nome)
            voce.setToolTip(0, spiega)
            voce.setData(0, Qt.UserRole + 1, spiega)
            # Il lettore dice una colonna sola: nella prima mettiamo tutto, spiegazione compresa (un tasto
            # qualsiasi la interrompe). Non come descrizione: il lettore di Grillo non la legge.
            voce.setData(0, Qt.AccessibleTextRole, f"{cosa.get(metodo, metodo)}, {nome}. {spiega}")
        self.albero.resizeColumnToContents(1)
        self._mostra_spiegazione(self.albero.currentItem())

    def _mostra_spiegazione(self, voce: QTreeWidgetItem | None, *__) -> None:
        if voce is None:
            testo = ""
        elif voce.parent() is None:
            testo = ngettext("{topic}: {n} command.", "{topic}: {n} commands.", voce.childCount()).format(
                topic=voce.text(0), n=voce.childCount())
        else:
            testo = voce.data(0, Qt.UserRole + 1) or ""
        self.spiegazione.setText(testo)
        self.spiegazione.setAccessibleName(testo or _("Explanation of the chosen command"))

    def _metodo(self) -> str | None:
        """Il comando scelto; None su un argomento o su un tasto delle pagine web, che non si cambiano."""
        voce = self.albero.currentItem()
        metodo = voce.data(0, Qt.UserRole) if voce is not None else None
        if voce is not None and not metodo:
            self.ui.dici(_("This is a topic: choose one of its commands") if voce.parent() is None
                         else _("The keys that do not use the Grillo key cannot be changed"))
        return metodo

    def applica(self, metodo: str, tasto) -> bool:
        """Dà il tasto al comando; se lo aveva un altro, chiede prima di toglierglielo. True se fatto."""
        scelte = self.c.personalizzati()
        cosa = self.c.descrizioni()
        altro = self.c.attivi(scelte).get(tasto)
        if altro and altro[0] != metodo:
            r = QMessageBox.question(self, _("Key already used"),
                                     _('Grillo plus {key} already does "{command}". Do I move it here? That '
                                       "command will have no key until you give it one.").format(
                                         key=self.c.nome_tasto(tasto), command=cosa.get(altro[0], altro[0])),
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return False
            if altro[1]:  # era il tasto principale di un comando: quel comando resta senza
                scelte[altro[0]] = None
        scelte[metodo] = tasto
        return self._salva(scelte, _("Grillo plus {key}: {command}").format(
            key=self.c.nome_tasto(tasto), command=cosa.get(metodo, metodo)))

    def _salva(self, scelte: dict, detto: str) -> bool:
        try:
            self.c.salva_personalizzati(scelte)
        except Exception as e:
            QMessageBox.warning(self, _("Commands"), _("I cannot save: {error}").format(error=e))
            return False
        self.ui.impostazioni_cambiate(["tasti"])
        self._riempi()
        self.ui.dici(detto)
        return True

    def _cambia(self) -> None:
        metodo = self._metodo()
        if not metodo:
            return
        d = CatturaTasto(self.ui, self.c.descrizioni().get(metodo, metodo))
        if d.exec() and d.tasto:
            self.applica(metodo, d.tasto)

    def _ripristina(self) -> None:
        metodo = self._metodo()
        scelte = self.c.personalizzati()
        if metodo and metodo in scelte:
            del scelte[metodo]
            self._salva(scelte, _("Basic key restored"))
        elif metodo:
            self.ui.dici(_("This command already has its basic key"))

    def _ripristina_tutti(self) -> None:
        r = QMessageBox.question(self, _("Reset"), _("Do all the commands go back to the basic keys?"),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r == QMessageBox.Yes:
            self._salva({}, _("All the basic keys restored"))


class FinestraDizionario(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo pronunciation dictionary"))
        nomina(self, _("Grillo pronunciation dictionary"))
        v = QVBoxLayout(self)
        intro = QLabel(_('The words the voice gets wrong, and how to say them. "Exact match" applies only to '
                         "the word written exactly like this, capitals included."))
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.tabella = QTableWidget(0, 3)
        nomina(self.tabella, _("Dictionary words"))
        self.tabella.setHorizontalHeaderLabels([_("Written"), _("Said"), _("Exact match")])
        self.tabella.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for voce in dizionario.leggi_voci():
            self._riga(voce)
        v.addWidget(self.tabella, 1)
        riga = QHBoxLayout()
        for b in (_pulsante(_("&Add"), lambda: self._riga({"scritto": "", "detto": "", "maiuscole": False}, True)),
                  _pulsante(_("&Remove"), self._togli, _("Removes the selected word")),
                  _pulsante(_("&Listen"), self._ascolta, _("Says how the selected word is pronounced")),
                  _pulsante(_("&Save"), self._salva), _pulsante(_("&Close"), self.close)):
            riga.addWidget(b)
        v.addLayout(riga)
        self.resize(640, 460)

    def _riga(self, voce: dict, nuova: bool = False) -> None:
        i = self.tabella.rowCount()
        self.tabella.insertRow(i)
        self.tabella.setItem(i, 0, QTableWidgetItem(voce["scritto"]))
        self.tabella.setItem(i, 1, QTableWidgetItem(voce["detto"]))
        spunta = QTableWidgetItem()
        spunta.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        spunta.setCheckState(Qt.Checked if voce["maiuscole"] else Qt.Unchecked)
        self.tabella.setItem(i, 2, spunta)
        if nuova:
            self.tabella.setCurrentCell(i, 0)
            self.tabella.editItem(self.tabella.item(i, 0))

    def _voci(self) -> list[dict]:
        out = []
        for i in range(self.tabella.rowCount()):
            scritto = (self.tabella.item(i, 0).text() if self.tabella.item(i, 0) else "").strip()
            if scritto:
                out.append({"scritto": scritto, "detto": (self.tabella.item(i, 1).text() or "").strip(),
                            "maiuscole": self.tabella.item(i, 2).checkState() == Qt.Checked})
        return out

    def _togli(self) -> None:
        i = self.tabella.currentRow()
        if i >= 0:
            self.tabella.removeRow(i)
            if self.tabella.rowCount():
                self.tabella.setCurrentCell(min(i, self.tabella.rowCount() - 1), 0)
            self.ui.dici(_("Word removed"))

    def _ascolta(self) -> None:
        i = self.tabella.currentRow()
        if i >= 0 and self.tabella.item(i, 1):
            # grezzo: si deve sentire quello che c'è scritto nella casella, non una sua riscrittura
            self.ui.dici(self.tabella.item(i, 1).text() or self.tabella.item(i, 0).text(), grezzo=True)

    def _salva(self) -> None:
        try:
            dizionario.salva_voci(self._voci())
        except Exception as e:
            QMessageBox.warning(self, _("Dictionary"), _("I cannot save: {error}").format(error=e))
            return
        self.ui.impostazioni_cambiate(["dizionario"])
        self.ui.dici(_("Dictionary saved"))


class Cronologia:
    """Le domande e le risposte di questa sessione; anche su file se sicurezza.cronologia è acceso."""

    def __init__(self):
        self.voci: list[tuple[str, str, str]] = []  # (ora, ruolo, testo)
        self._file = None
        utente = impostazioni.IMPOSTAZIONI.file_utente
        if utente is not None:
            self._file = utente.parent / "cronologia.jsonl"
            if leggi("sicurezza.cronologia"):
                self._carica()

    def _carica(self) -> None:
        try:
            for riga in self._file.read_text(encoding="utf-8").splitlines()[-500:]:
                d = json.loads(riga)
                self.voci.append((d["ora"], d["ruolo"], d["testo"]))
        except (OSError, ValueError, KeyError):
            pass

    def aggiungi(self, ruolo: str, testo: str) -> None:
        voce = (time.strftime("%d/%m %H:%M"), ruolo, testo)
        self.voci.append(voce)
        if self._file is not None and leggi("sicurezza.cronologia"):
            try:
                self._file.parent.mkdir(parents=True, exist_ok=True)
                with self._file.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"ora": voce[0], "ruolo": ruolo, "testo": testo}, ensure_ascii=False) + "\n")
            except OSError as e:
                log.warning("Cronologia non salvata: %s", e)

    def salva_su_file(self, si: bool) -> None:
        if not si and self._file is not None:
            self._file.unlink(missing_ok=True)  # spenta: quello che c'era sul disco non resta

    def cancella(self) -> None:
        self.voci.clear()
        if self._file is not None:
            self._file.unlink(missing_ok=True)

    def testo(self) -> str:
        chi = {"user": _("You"), "grillo": "Grillo"}
        return "\n\n".join(f"{ora} {chi.get(ruolo, ruolo)}: {t}" for ora, ruolo, t in self.voci) or \
            _("No conversation yet.")


class FinestraCronologia(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("History of the conversation with Grillo"))
        nomina(self, _("History of the conversation with Grillo"))
        v = QVBoxLayout(self)
        self.testo = QPlainTextEdit(ui.cronologia.testo())
        self.testo.setReadOnly(True)
        self.testo.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        nomina(self.testo, _("Conversation"))
        v.addWidget(self.testo, 1)
        riga = QHBoxLayout()
        for b in (_pulsante(_("Co&py all"), lambda: (QApplication.clipboard().setText(ui.cronologia.testo()), ui.dici(_("Copied")))),
                  _pulsante(_("Clear &history"), self._cancella), _pulsante(_("&Close"), self.close)):
            riga.addWidget(b)
        v.addLayout(riga)
        self.resize(640, 520)
        self.testo.setFocus()

    def _cancella(self) -> None:
        r = QMessageBox.question(self, _("Clear the history"), _("Do I clear the whole history of the conversations?"),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        self.ui.cronologia.cancella()
        self.testo.setPlainText(self.ui.cronologia.testo())
        self.ui.dici(_("History cleared"))


class _Stato(QObject):
    arrivato = Signal(object)


class FinestraDiagnostica(QDialog):
    DIARI = ("supervisore", "lettore", "braille", "assistente", "interfaccia")

    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo diagnostics"))
        nomina(self, _("Grillo diagnostics"))
        self._stato = _Stato()
        self._stato.arrivato.connect(self._mostra_stato)
        v = QVBoxLayout(self)
        self.processi = QTableWidget(0, 5)
        nomina(self.processi, _("Grillo processes"))
        self.processi.setHorizontalHeaderLabels([_("Process"), _("State"), "PID", _("Starts"), _("Last code")])
        self.processi.verticalHeader().setVisible(False)
        self.processi.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.processi.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.processi.setMaximumHeight(140)
        v.addWidget(self.processi)
        riga = QHBoxLayout()
        etichetta = QLabel(_("&Log:"))
        self.diario = QComboBox()
        nomina(self.diario, _("Log"))
        etichetta.setBuddy(self.diario)
        self.diario.addItems(self.DIARI)
        self.diario.currentTextChanged.connect(self._mostra_diario)
        riga.addWidget(etichetta)
        riga.addWidget(self.diario, 1)
        v.addLayout(riga)
        self.righe = QPlainTextEdit()
        self.righe.setReadOnly(True)
        self.righe.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        nomina(self.righe, _("Last lines of the log"))
        v.addWidget(self.righe, 1)
        riga = QHBoxLayout()
        for b in (_pulsante(_("Re&fresh"), self.aggiorna),
                  _pulsante(_("Restart the &assistant"), lambda: self._riavvia("assistente")),
                  _pulsante(_("Restart the &reader"), lambda: self._riavvia("nucleo")),
                  _pulsante(_("Copy the re&port"), self._copia, _("Copies the state, the settings and the logs "
                                                                "to the clipboard, without the keys")),
                  _pulsante(_("&Close"), self.close)):
            riga.addWidget(b)
        v.addLayout(riga)
        self.resize(820, 560)
        self.aggiorna()

    def aggiorna(self) -> None:
        def chiedi() -> None:
            col = getattr(self.ui, "col", None)
            r = col.chiedi({"t": "stato?", "a": "supervisore"}, 2.0) if col else None
            self._stato.arrivato.emit(r)

        threading.Thread(target=chiedi, daemon=True).start()
        self._mostra_diario(self.diario.currentText())

    def _mostra_stato(self, r) -> None:
        processi = (r or {}).get("processi") or []
        self.processi.setRowCount(len(processi))
        for i, p in enumerate(processi):
            stato = _("stopped, too many crashes") if p.get("rinuncia") else (
                _("running") if p.get("vivo") else _("stopped"))
            if p.get("vivo") and not p.get("collegato"):
                stato = _("running, not connected")
            for j, valore in enumerate((p["chi"], stato, p.get("pid") or "-", p.get("avvii"),
                                        "-" if p.get("ultimo_codice") is None else p["ultimo_codice"])):
                self.processi.setItem(i, j, QTableWidgetItem(str(valore)))
        if r is None:
            self.processi.setRowCount(1)
            self.processi.setItem(0, 0, QTableWidgetItem(_("The supervisor does not answer")))

    @staticmethod
    def _coda(nome: str, n: int = 60) -> str:
        f = ROOT / "logs" / f"{nome}.log"
        try:
            return "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return _("(no log {name})").format(name=f.name)

    def _mostra_diario(self, nome: str) -> None:
        self.righe.setPlainText(self._coda(nome))
        self.righe.moveCursor(self.righe.textCursor().MoveOperation.End)

    def _riavvia(self, chi: str) -> None:
        self.ui.invia("supervisore", {"t": "riavvia", "chi": chi})
        self.ui.dici(_("Restarting the assistant") if chi == "assistente" else _("Restarting the reader"))

    def _copia(self) -> None:
        I = impostazioni
        righe = [_("Grillo report"), time.strftime("%Y-%m-%d %H:%M:%S"), "", _("Processes:")]
        for i in range(self.processi.rowCount()):
            righe.append("  " + " | ".join((self.processi.item(i, j).text() if self.processi.item(i, j) else "")
                                           for j in range(self.processi.columnCount())))
        righe += ["", _("Settings (keys only say whether they are there):")]
        for k in I.SCHEMA:
            righe.append(f"  {k} = {I._mostra(I.IMPOSTAZIONI, k)} ({I.IMPOSTAZIONI.origine(k)})")
        for testo in I.IMPOSTAZIONI.problemi.values():
            righe.append("  " + _("Problem: {text}").format(text=testo))
        for nome in self.DIARI:
            righe += ["", f"--- {nome}.log ---", self._coda(nome, 40)]
        QApplication.clipboard().setText("\n".join(righe))
        self.ui.dici(_("Report copied to the clipboard"))
