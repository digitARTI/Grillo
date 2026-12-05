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
        self.setWindowTitle("Menu di Grillo")
        nomina(self, "Menu di Grillo")
        v = QVBoxLayout(self)
        self.elenco = QListWidget()
        nomina(self.elenco, "Menu di Grillo", "Frecce per scegliere, Invio per aprire, Esc per chiudere")
        for chiave, testo in VOCI_MENU:
            voce = QListWidgetItem(testo.replace("&", "").rstrip("…"))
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
        self.setWindowTitle("Nuovo tasto")
        nomina(self, "Nuovo tasto")
        v = QVBoxLayout(self)
        self.testo = (f"Nuovo tasto per «{comando}». Premi il tasto da usare insieme al tasto Grillo, anche con Control, "
                      "Maiuscolo o Alt. Esc annulla.")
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
        self.setWindowTitle("Comandi da tastiera di Grillo")
        nomina(self, "Comandi da tastiera di Grillo")
        v = QVBoxLayout(self)
        nome_tasto = TASTI_GRILLO[leggi("tastiera.tasto_grillo")][1]
        intro = QLabel(f"Tieni premuto il tasto Grillo ({nome_tasto}) e premi il tasto del comando. I comandi sono "
                       "divisi per argomento: frecce su e giù per muoverti, destra e sinistra per aprire e "
                       "chiudere un argomento. Per cambiare un tasto scegli il comando e premi «Cambia il tasto». In fondo ci "
                       "sono i tasti senza il tasto Grillo e i gesti del touchpad, che non si cambiano. Premuto due "
                       "volte di fila, il tasto Grillo fa il suo mestiere normale.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.albero = QTreeWidget()
        nomina(self.albero, "Comandi di Grillo")
        self.albero.setColumnCount(2)
        self.albero.setHeaderLabels(["Comando", "Tasti"])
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
                indietro = " Con Maiuscolo va all'indietro." if con_maiuscolo and len(tasti) == 1 else ""
                voce.setData(0, Qt.UserRole + 1, f"{dove}{indietro} Questo tasto non si cambia.")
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
        for b in (_pulsante("C&ambia il tasto…", self._cambia, "Il comando scelto avrà un altro tasto"),
                  _pulsante("&Ripristina questo", self._ripristina, "Il comando scelto torna al suo tasto di base"),
                  _pulsante("Ripristina &tutti", self._ripristina_tutti, "Tutti i comandi tornano ai tasti di base")):
            riga.addWidget(b)
        v.addLayout(riga)
        v.addWidget(_pulsante("&Chiudi", self.close))
        self.resize(760, 640)
        self._riempi()
        self.albero.setCurrentItem(self.albero.topLevelItem(0).child(0))
        self.albero.setFocus()

    def _riempi(self) -> None:
        """Scrive tasti e spiegazioni nelle voci che ci sono già: l'albero non si rifà, così dopo un cambio
        si resta sulla stessa voce e il lettore non perde il punto."""
        scelte = self.c.personalizzati()
        tasti = {m: t for t, (m, detto, _) in self.c.attivi(scelte).items() if detto}
        cosa = self.c.descrizioni()
        for metodo, voce in self.voci.items():
            t = tasti.get(metodo)
            nome = f"Grillo più {self.c.nome_tasto(t)}" if t else "nessun tasto"
            if metodo in scelte:
                nome += " (cambiato)"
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

    def _mostra_spiegazione(self, voce: QTreeWidgetItem | None, *_) -> None:
        if voce is None:
            testo = ""
        elif voce.parent() is None:
            testo = f"{voce.text(0)}: {voce.childCount()} comandi."
        else:
            testo = voce.data(0, Qt.UserRole + 1) or ""
        self.spiegazione.setText(testo)
        self.spiegazione.setAccessibleName(testo or "Spiegazione del comando scelto")

    def _metodo(self) -> str | None:
        """Il comando scelto; None su un argomento o su un tasto delle pagine web, che non si cambiano."""
        voce = self.albero.currentItem()
        metodo = voce.data(0, Qt.UserRole) if voce is not None else None
        if voce is not None and not metodo:
            self.ui.dici("Questo è un argomento: scegli uno dei suoi comandi" if voce.parent() is None
                         else "I tasti senza il tasto Grillo non si cambiano")
        return metodo

    def applica(self, metodo: str, tasto) -> bool:
        """Dà il tasto al comando; se lo aveva un altro, chiede prima di toglierglielo. True se fatto."""
        scelte = self.c.personalizzati()
        cosa = self.c.descrizioni()
        altro = self.c.attivi(scelte).get(tasto)
        if altro and altro[0] != metodo:
            r = QMessageBox.question(self, "Tasto già usato",
                                     f"Grillo più {self.c.nome_tasto(tasto)} fa già «{cosa.get(altro[0], altro[0])}». Lo "
                                     f"sposto qui? Quel comando resterà senza tasto finché non gliene dai uno.",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return False
            if altro[1]:  # era il tasto principale di un comando: quel comando resta senza
                scelte[altro[0]] = None
        scelte[metodo] = tasto
        return self._salva(scelte, f"Grillo più {self.c.nome_tasto(tasto)}: {cosa.get(metodo, metodo)}")

    def _salva(self, scelte: dict, detto: str) -> bool:
        try:
            self.c.salva_personalizzati(scelte)
        except Exception as e:
            QMessageBox.warning(self, "Comandi", f"Non riesco a salvare: {e}")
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
            self._salva(scelte, "Tasto di base ripristinato")
        elif metodo:
            self.ui.dici("Questo comando ha già il suo tasto di base")

    def _ripristina_tutti(self) -> None:
        r = QMessageBox.question(self, "Ripristina", "Tutti i comandi tornano ai tasti di base?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r == QMessageBox.Yes:
            self._salva({}, "Tutti i tasti di base ripristinati")


class FinestraDizionario(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle("Dizionario di pronuncia di Grillo")
        nomina(self, "Dizionario di pronuncia di Grillo")
        v = QVBoxLayout(self)
        intro = QLabel("Le parole che la voce sbaglia e come dirle. «Solo così» vale solo per la parola scritta "
                       "esattamente così, maiuscole comprese.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.tabella = QTableWidget(0, 3)
        nomina(self.tabella, "Parole del dizionario")
        self.tabella.setHorizontalHeaderLabels(["Scritto", "Detto", "Solo così"])
        self.tabella.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for voce in dizionario.leggi_voci():
            self._riga(voce)
        v.addWidget(self.tabella, 1)
        riga = QHBoxLayout()
        for b in (_pulsante("&Aggiungi", lambda: self._riga({"scritto": "", "detto": "", "maiuscole": False}, True)),
                  _pulsante("&Togli", self._togli, "Toglie la parola selezionata"),
                  _pulsante("Asc&olta", self._ascolta, "Dice come si pronuncia la parola selezionata"),
                  _pulsante("&Salva", self._salva), _pulsante("&Chiudi", self.close)):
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
            self.ui.dici("Parola tolta")

    def _ascolta(self) -> None:
        i = self.tabella.currentRow()
        if i >= 0 and self.tabella.item(i, 1):
            # grezzo: si deve sentire quello che c'è scritto nella casella, non una sua riscrittura
            self.ui.dici(self.tabella.item(i, 1).text() or self.tabella.item(i, 0).text(), grezzo=True)

    def _salva(self) -> None:
        try:
            dizionario.salva_voci(self._voci())
        except Exception as e:
            QMessageBox.warning(self, "Dizionario", f"Non riesco a salvare: {e}")
            return
        self.ui.impostazioni_cambiate(["dizionario"])
        self.ui.dici("Dizionario salvato")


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
        chi = {"user": "Tu", "grillo": "Grillo"}
        return "\n\n".join(f"{ora} {chi.get(ruolo, ruolo)}: {t}" for ora, ruolo, t in self.voci) or \
            "Ancora nessuna conversazione."


class FinestraCronologia(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle("Cronologia della conversazione con Grillo")
        nomina(self, "Cronologia della conversazione con Grillo")
        v = QVBoxLayout(self)
        self.testo = QPlainTextEdit(ui.cronologia.testo())
        self.testo.setReadOnly(True)
        self.testo.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        nomina(self.testo, "Conversazione")
        v.addWidget(self.testo, 1)
        riga = QHBoxLayout()
        for b in (_pulsante("&Copia tutto", lambda: (QApplication.clipboard().setText(ui.cronologia.testo()), ui.dici("Copiato"))),
                  _pulsante("C&ancella la cronologia", self._cancella), _pulsante("&Chiudi", self.close)):
            riga.addWidget(b)
        v.addLayout(riga)
        self.resize(640, 520)
        self.testo.setFocus()

    def _cancella(self) -> None:
        r = QMessageBox.question(self, "Cancella la cronologia", "Cancello tutta la cronologia delle conversazioni?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        self.ui.cronologia.cancella()
        self.testo.setPlainText(self.ui.cronologia.testo())
        self.ui.dici("Cronologia cancellata")


class _Stato(QObject):
    arrivato = Signal(object)


class FinestraDiagnostica(QDialog):
    DIARI = ("supervisore", "lettore", "braille", "assistente", "interfaccia")

    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle("Diagnostica di Grillo")
        nomina(self, "Diagnostica di Grillo")
        self._stato = _Stato()
        self._stato.arrivato.connect(self._mostra_stato)
        v = QVBoxLayout(self)
        self.processi = QTableWidget(0, 5)
        nomina(self.processi, "Processi di Grillo")
        self.processi.setHorizontalHeaderLabels(["Processo", "Stato", "PID", "Avvii", "Ultimo codice"])
        self.processi.verticalHeader().setVisible(False)
        self.processi.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.processi.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.processi.setMaximumHeight(140)
        v.addWidget(self.processi)
        riga = QHBoxLayout()
        etichetta = QLabel("&Diario:")
        self.diario = QComboBox()
        nomina(self.diario, "Diario")
        etichetta.setBuddy(self.diario)
        self.diario.addItems(self.DIARI)
        self.diario.currentTextChanged.connect(self._mostra_diario)
        riga.addWidget(etichetta)
        riga.addWidget(self.diario, 1)
        v.addLayout(riga)
        self.righe = QPlainTextEdit()
        self.righe.setReadOnly(True)
        self.righe.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        nomina(self.righe, "Ultime righe del diario")
        v.addWidget(self.righe, 1)
        riga = QHBoxLayout()
        for b in (_pulsante("A&ggiorna", self.aggiorna),
                  _pulsante("Riavvia l'&assistente", lambda: self._riavvia("assistente")),
                  _pulsante("Riavvia il &lettore", lambda: self._riavvia("nucleo")),
                  _pulsante("Copia il &rapporto", self._copia, "Copia negli appunti stato, impostazioni e diari, "
                            "senza le chiavi"),
                  _pulsante("&Chiudi", self.close)):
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
            stato = "fermo, troppi crolli" if p.get("rinuncia") else ("attivo" if p.get("vivo") else "fermo")
            if p.get("vivo") and not p.get("collegato"):
                stato = "attivo, non collegato"
            for j, valore in enumerate((p["chi"], stato, p.get("pid") or "-", p.get("avvii"),
                                        "-" if p.get("ultimo_codice") is None else p["ultimo_codice"])):
                self.processi.setItem(i, j, QTableWidgetItem(str(valore)))
        if r is None:
            self.processi.setRowCount(1)
            self.processi.setItem(0, 0, QTableWidgetItem("Il supervisore non risponde"))

    @staticmethod
    def _coda(nome: str, n: int = 60) -> str:
        f = ROOT / "logs" / f"{nome}.log"
        try:
            return "\n".join(f.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return f"(nessun diario {f.name})"

    def _mostra_diario(self, nome: str) -> None:
        self.righe.setPlainText(self._coda(nome))
        self.righe.moveCursor(self.righe.textCursor().MoveOperation.End)

    def _riavvia(self, chi: str) -> None:
        self.ui.invia("supervisore", {"t": "riavvia", "chi": chi})
        self.ui.dici("Riavvio " + ("l'assistente" if chi == "assistente" else "il lettore"))

    def _copia(self) -> None:
        I = impostazioni
        righe = ["Rapporto di Grillo", time.strftime("%Y-%m-%d %H:%M:%S"), "", "Processi:"]
        for i in range(self.processi.rowCount()):
            righe.append("  " + " | ".join((self.processi.item(i, j).text() if self.processi.item(i, j) else "")
                                           for j in range(self.processi.columnCount())))
        righe += ["", "Impostazioni (le chiavi dicono solo se ci sono):"]
        for k in I.SCHEMA:
            righe.append(f"  {k} = {I._mostra(I.IMPOSTAZIONI, k)} ({I.IMPOSTAZIONI.origine(k)})")
        for testo in I.IMPOSTAZIONI.problemi.values():
            righe.append(f"  Problema: {testo}")
        for nome in self.DIARI:
            righe += ["", f"--- {nome}.log ---", self._coda(nome, 40)]
        QApplication.clipboard().setText("\n".join(righe))
        self.ui.dici("Rapporto copiato negli appunti")
