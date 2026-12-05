# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La finestra delle impostazioni: categorie a sinistra, impostazioni a destra, come in NVDA.

Si costruisce dallo schema (impostazioni.SCHEMA): ogni impostazione ha il suo controllo con il nome
detto dal lettore, l'aiuto come descrizione e il suggerimento. Quelle fissate dai criteri dell'IT
o da una variabile d'ambiente si vedono ma non si cambiano. Le chiavi non si leggono mai: il campo
dice solo se c'è.
"""

import json
import logging
import re
import threading

from PySide6.QtCore import QEventLoop, QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QProgressDialog,
                               QPushButton,
                               QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from .. import impostazioni as I
from .. import voci
from ..languages import profile

log = logging.getLogger("grillo.interfaccia")

_SEGRETO_C_E = "(impostata: scrivi qui solo per cambiarla)"
_SEGRETO_MANCA = "(non impostata)"
_MODELLO = re.compile(r"(motori|servizi)\.[a-z]+\.modello")  # i campi del modello, con la ricerca dei modelli
# I campi che valgono solo con un certo motore: si vedono solo quando quel motore è scelto.
DIPENDE = {
    "lettore.voce_piper": ("lettore.motore", {"piper"}),
    "lettore.fili_piper": ("lettore.motore", {"piper"}),
    **{chiave: ("lettore.motore", {f}) for f, chiave in voci.FAMIGLIE.items()},
    "assistente.voce_kokoro": ("assistente.motore_voce", {"kokoro"}),
    "assistente.voce_piper": ("assistente.motore_voce", {"piper"}),
    "decisore.modello_locale": ("decisore.motore", {"locale"}),
    "decisore.attesa": ("decisore.motore", {"llm", "jev"}),
    "decisore.typesafe_indirizzo": ("decisore.motore", {"jev"}),
    "decisore.typesafe_chiave": ("decisore.motore", {"jev"}),
    "decisore.jev_modello": ("decisore.motore", {"jev"}),
    # Il servizio del ruolo decisore lo usa solo il decisore «Il motore del decisore».
    **{f"motori.decisore.{campo}": ("decisore.motore", {"llm"})
       for campo in ("servizio", "modello", "indirizzo", "chiave", "ragionamento")},
}


def nomina(w, nome: str, descrizione: str = "") -> None:
    w.setAccessibleName(nome)
    if descrizione:
        w.setAccessibleDescription(descrizione)
        w.setToolTip(descrizione)


class _Esito(QObject):
    pronto = Signal(str)
    avanza = Signal(int)          # lo scaricamento di una voce, da 0 a 100
    voci_finite = Signal(str)     # «» se è andato bene, altrimenti l'errore da dire
    modelli = Signal(str, list, str, bool)  # servizio, modelli, errore, annuncia


class FinestraImpostazioni(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle("Impostazioni di Grillo")
        nomina(self, "Impostazioni di Grillo")
        self.resize(820, 560)
        self.controlli: dict[str, QWidget] = {}
        self.cancella: set[str] = set()  # chiavi da cancellare all'Applica
        self._righe: dict[str, tuple[QFormLayout, QWidget]] = {}
        self._esito = _Esito()
        self._esito.pronto.connect(self._prova_finita)
        self._esito.modelli.connect(self._modelli_trovati)
        self.esito_modelli: list[str] = []  # le ultime frasi dette dalla ricerca dei modelli (per le prove)

        I.IMPOSTAZIONI.ricarica()
        self._migra_voce()
        self._installate: list[dict] | None = None
        self.riavviati: list[str] = []  # i processi riavviati dall'ultimo Applica
        radice = QVBoxLayout(self)
        corpo = QHBoxLayout()
        self.categorie = QListWidget()
        nomina(self.categorie, "Categorie")
        self.categorie.setMaximumWidth(240)
        self.pagine = QStackedWidget()
        corpo.addWidget(self.categorie)
        corpo.addWidget(self.pagine, 1)
        radice.addLayout(corpo, 1)

        # Le pagine prima della casella e dei pulsanti: Qt mette il Tab nell'ordine in cui i controlli
        # nascono, e dall'elenco delle categorie Tab deve entrare nella pagina.
        per_categoria: dict[str, list[I.Impostazione]] = {}
        for imp in I.SCHEMA.values():
            per_categoria.setdefault(imp.categoria, []).append(imp)
        self._pagine_chiavi: list[list[str]] = []
        for cat, nome in I.CATEGORIE.items():
            if cat == "avanzate":
                self._aggiungi_pagina(nome, self._pagina_avanzate())
                self._pagine_chiavi.append([])
            elif per_categoria.get(cat):
                self._aggiungi_pagina(nome, self._pagina(cat, per_categoria[cat]))
                self._pagine_chiavi.append([imp.chiave for imp in per_categoria[cat]])

        self.avanzate = QCheckBox("Mostra anche le impostazioni &avanzate")
        self.avanzate.toggled.connect(self._mostra_avanzate)
        radice.addWidget(self.avanzate)
        pulsanti = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply)
        pulsanti.button(QDialogButtonBox.Ok).setText("OK")
        pulsanti.button(QDialogButtonBox.Cancel).setText("Annulla")
        pulsanti.button(QDialogButtonBox.Apply).setText("A&pplica")
        pulsanti.accepted.connect(self._ok)
        pulsanti.rejected.connect(self.reject)
        pulsanti.button(QDialogButtonBox.Apply).clicked.connect(self.applica)
        radice.addWidget(pulsanti)
        self.categorie.currentRowChanged.connect(self.pagine.setCurrentIndex)
        self.categorie.setCurrentRow(0)
        self._mostra_avanzate(False)
        # Cambiato un motore o un servizio, i campi che dipendono da lui compaiono o spariscono subito.
        for motore in {m for m, _ in DIPENDE.values()} | {f"motori.{r}.servizio" for r in I.RUOLI}:
            w = self.controlli.get(motore)
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda _=0: self._mostra_avanzate(self.avanzate.isChecked()))
        self._collega_ricerca_modelli()
        self.categorie.setFocus()

    # --- costruzione ---------------------------------------------------------------------------

    def _aggiungi_pagina(self, nome: str, pagina: QWidget) -> None:
        self.categorie.addItem(nome)
        scorre = QScrollArea()
        scorre.setWidgetResizable(True)
        scorre.setFocusPolicy(Qt.NoFocus)  # Tab va dritto al primo controllo, non all'area che scorre
        scorre.setWidget(pagina)
        nomina(scorre, nome)
        self.pagine.addWidget(scorre)

    def _pagina(self, cat: str, voci: list) -> QWidget:
        pagina = QWidget()
        forma = QFormLayout(pagina)
        forma.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        for imp in voci:
            w = self._controllo(imp)
            self.controlli[imp.chiave] = w
            if isinstance(w, QCheckBox):
                forma.addRow(w)
            else:
                etichetta = QLabel(imp.etichetta + ":")
                etichetta.setBuddy(w)
                if imp.tipo == "segreto" and not w.property("fissata"):
                    riga = QWidget()
                    h = QHBoxLayout(riga)
                    h.setContentsMargins(0, 0, 0, 0)
                    h.addWidget(w, 1)
                    via = QPushButton("Cancella")
                    nomina(via, f"Cancella {imp.etichetta.lower()}")
                    via.clicked.connect(lambda _=False, k=imp.chiave: self._cancella_chiave(k))
                    h.addWidget(via)
                    forma.addRow(etichetta, riga)
                    self._righe[imp.chiave] = (forma, riga)
                    continue
                forma.addRow(etichetta, w)
            self._righe[imp.chiave] = (forma, w)
        if cat == "voce_lettore":
            prova = QPushButton("Asc&olta la voce")
            nomina(prova, "Ascolta la voce", "Applica le impostazioni della voce e dice una frase di prova")
            prova.clicked.connect(self._ascolta)
            forma.addRow(prova)
        if cat == "motori":
            cerca = QPushButton("Cerca i &modelli")
            nomina(cerca, "Cerca i modelli", "Chiede ai servizi scelti quali modelli hanno e li mette negli elenchi "
                   "dei modelli. Parte anche da sola quando cambiano servizio, indirizzo o chiave.")
            cerca.clicked.connect(lambda: self.cerca_modelli(da_solo=False))
            forma.addRow(cerca)
            prova = QPushButton("P&rova il collegamento")
            nomina(prova, "Prova il collegamento", "Applica e manda una domanda breve al servizio del cervello")
            prova.clicked.connect(self._prova_motore)
            forma.addRow(prova)
        return pagina

    def _controllo(self, imp) -> QWidget:
        valore, origine = I.IMPOSTAZIONI.valore(imp.chiave), I.IMPOSTAZIONI.origine(imp.chiave)
        aiuto = imp.aiuto
        if origine in ("bloccata", "ambiente"):
            # Non un controllo disattivato: Tab lo salterebbe, e chi non vede non saprebbe né il valore
            # né perché non si cambia. Un campo di sola lettura si raggiunge e si legge.
            perche = "fissata dai criteri dell'IT" if origine == "bloccata" else "fissata da una variabile d'ambiente"
            w = QLineEdit(self._come_si_legge(imp, valore))
            w.setReadOnly(True)
            w.setProperty("fissata", True)
            nomina(w, f"{imp.etichetta} ({perche})", (aiuto + " " if aiuto else "") +
                   ("Non si può cambiare da qui." if origine == "bloccata" else
                    "Finché c'è la variabile (o il file .env dello sviluppo), vale quella."))
            return w
        if imp.tipo == "si_no":
            w = QCheckBox(imp.etichetta)
            w.setChecked(bool(valore))
        elif imp.scelte:
            w = QComboBox()
            for s, nome in zip(imp.scelte, imp.nomi_scelte or imp.scelte):
                w.addItem(nome, s)
            w.setCurrentIndex(max(0, imp.scelte.index(valore) if valore in imp.scelte else 0))
        elif imp.chiave in voci.FAMIGLIE.values():
            # Le voci installate di questo motore, da un elenco (vedi voci.py).
            famiglia = next(f for f, k in voci.FAMIGLIE.items() if k == imp.chiave)
            righe = voci.scelte(self._voci_installate(), str(valore or ""), famiglia)
            w = QComboBox()
            for salvato, nome in righe:
                w.addItem(nome, salvato)
            w.setCurrentIndex(voci.indice(righe, str(valore or "")))
            quante = sum(1 for salvato, nome in righe[1:] if not nome.endswith("(non trovata)"))
            aiuto = (aiuto + " " if aiuto else "") + (f"{quante} voci in elenco." if quante else
                                                      "Nessuna voce installata: si usa Windows OneCore.")
        elif imp.chiave == "assistente.voce_kokoro":
            w = QComboBox()
            della_lingua = voci.voci_kokoro()
            # «»: la predefinita della lingua di Grillo (grillo/languages), che cambia con la lingua.
            w.addItem(f"Predefinita: {della_lingua[0][1]}", "")
            for salvato, nome in della_lingua:
                w.addItem(nome, salvato)
            if valore and valore not in [v for v, _ in della_lingua]:
                # Un'altra voce, scelta in un'altra lingua o scritta a mano prima: non si perde.
                w.addItem(dict(voci.VOCI_KOKORO).get(str(valore), str(valore)), str(valore))
            w.setCurrentIndex(max(0, w.findData(str(valore or ""))))
        elif imp.chiave in ("lettore.voce_piper", "assistente.voce_piper"):
            # Le voci Piper che ci sono in modelli\\piper, con il loro nome (vedi voci.py).
            w = QComboBox()
            try:
                from ..config import CONFIG

                presenti = voci.piper_presenti(CONFIG.models_dir / "piper")
            except Exception:
                presenti = []
            # «»: per l'assistente la predefinita della lingua di Grillo (grillo/languages).
            predefinita = profile().piper_voice
            nome_predefinita = dict(voci.scelte_piper(presenti, predefinita)).get(predefinita, predefinita)
            vuota = f"Predefinita: {nome_predefinita.replace(' ' + voci.DA_SCARICARE, '')}"
            if imp.chiave == "lettore.voce_piper":
                # «Come l'assistente» va detta con il nome: la voce Piper dell'assistente è su un'altra pagina,
                # e si vede solo se anche l'assistente usa Piper.
                sua = str(I.IMPOSTAZIONI.valore("assistente.voce_piper") or "") or predefinita
                nome_suo = dict(voci.scelte_piper(presenti, sua)).get(sua, sua).replace(" (non installata)", "").replace(" " + voci.DA_SCARICARE, "")
                vuota = f"Come la voce Piper dell'assistente ({nome_suo})" if sua else "Come la voce Piper dell'assistente"
            righe = voci.scelte_piper(presenti, str(valore or ""), vuota=vuota)
            for salvato, nome in righe:
                w.addItem(nome, salvato)
            w.setCurrentIndex(voci.indice_piper(righe, str(valore or "")))
        elif imp.tipo == "intero":
            w = QSpinBox()
            w.setRange(int(imp.minimo if imp.minimo is not None else -10**6),
                       int(imp.massimo if imp.massimo is not None else 10**6))
            w.setValue(int(valore))
        elif imp.tipo == "decimale":
            w = QDoubleSpinBox()
            fine = imp.minimo is not None and imp.massimo is not None and imp.massimo - imp.minimo <= 1
            w.setDecimals(2 if fine else 1)  # una soglia come 0,92 vuole i centesimi
            w.setSingleStep(0.01 if fine else 0.5)
            w.setRange(imp.minimo if imp.minimo is not None else -1e6, imp.massimo if imp.massimo is not None else 1e6)
            w.setValue(float(valore))
        elif imp.tipo == "segreto":
            w = QLineEdit()
            w.setEchoMode(QLineEdit.Password)
            w.setPlaceholderText(_SEGRETO_C_E if valore else _SEGRETO_MANCA)
            aiuto = (aiuto + " " if aiuto else "") + ("La chiave c'è." if valore else "La chiave non c'è.")
        elif _MODELLO.fullmatch(imp.chiave):
            # Un elenco che si riempie con i modelli del servizio (Cerca i modelli, o da solo quando
            # cambiano servizio, indirizzo o chiave), ma in cui si può anche scrivere.
            w = QComboBox()
            w.setEditable(True)
            w.setInsertPolicy(QComboBox.NoInsert)
            w.setEditText(str(valore))
            aiuto = (aiuto + " " if aiuto else "") + "Si sceglie dall'elenco dei modelli del servizio, o si scrive."
        else:
            w = QLineEdit(str(valore))
        nomina(w, imp.etichetta, aiuto)
        if isinstance(w, QComboBox) and w.isEditable():
            nomina(w.lineEdit(), imp.etichetta, aiuto)  # il campo dentro l'elenco prende il focus: va detto anche lui
        return w

    @staticmethod
    def _come_si_legge(imp, valore) -> str:
        if imp.tipo == "segreto":
            return "impostata" if valore else "non impostata"
        if imp.tipo == "si_no":
            return "sì" if valore else "no"
        if imp.scelte and valore in imp.scelte and imp.nomi_scelte:
            return imp.nomi_scelte[imp.scelte.index(valore)]
        return str(valore) if valore != "" else "vuoto"

    def _pagina_avanzate(self) -> QWidget:
        pagina = QWidget()
        v = QVBoxLayout(pagina)
        for testo, fa, cosa in (("&Esporta le impostazioni…", self._esporta, "Salva un file con le impostazioni, "
                                 "senza le chiavi"),
                                ("&Importa le impostazioni…", self._importa, "Legge un file esportato da un altro PC"),
                                ("Ripristina &tutte le impostazioni predefinite", self._ripristina_tutto,
                                 "Toglie tutte le tue scelte, chiavi escluse")):
            b = QPushButton(testo)
            nomina(b, testo.replace("&", "").rstrip("…"), cosa)
            b.clicked.connect(fa)
            v.addWidget(b)
        file = I.IMPOSTAZIONI.file_utente
        info = QLabel(f"File delle impostazioni: {file or 'nessuno'}")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByKeyboard | Qt.TextSelectableByMouse)
        v.addWidget(info)
        v.addStretch(1)
        return pagina

    def _voci_installate(self) -> list[dict]:
        if self._installate is None:
            try:
                self._installate = voci.elenco()
            except Exception:
                self._installate = []
        return self._installate

    def _migra_voce(self) -> None:
        """Le scelte di prima (motore «Windows», una voce sola) nei motori nuovi, se il lettore non l'ha già fatto."""
        try:
            if voci.VECCHIA in I.IMPOSTAZIONI.chiavi_utente():
                cambiate = voci.migra(I.IMPOSTAZIONI, voci.elenco())
                if cambiate:
                    log.info("Scelte della voce di prima portate nei motori nuovi: %s", ", ".join(cambiate))
        except Exception:
            log.exception("Non riesco a portare la voce di Windows scelta prima")

    def _scelto(self, chiave: str):
        """Il valore scelto adesso nella finestra (quello salvato, se il campo è fissato)."""
        w = self.controlli.get(chiave)
        if w is None or w.property("fissata"):
            return I.IMPOSTAZIONI.valore(chiave)
        return self._valore(chiave)

    def _mostra_avanzate(self, si: bool) -> None:
        ruoli = [r for r in I.RUOLI if r != "decisore" or self._scelto("decisore.motore") == "llm"]
        servizi_usati = {self._servizio_di(r) for r in ruoli}

        def visibile(chiave: str) -> bool:
            imp = I.SCHEMA[chiave]
            if chiave in DIPENDE:
                motore, valgono = DIPENDE[chiave]
                if self._scelto(motore) not in valgono:
                    return False  # anche con le avanzate: vale solo con l'altro motore
            if si:
                return True
            if chiave.startswith("servizi."):
                return not imp.avanzata and chiave.split(".")[1] in servizi_usati
            return not imp.avanzata

        for chiavi in self._pagine_chiavi:
            # Una pagina con sole impostazioni avanzate (Pagine web) le mostra comunque: vuota non serve.
            tutte = not any(visibile(k) for k in chiavi) and not any(k in DIPENDE for k in chiavi)
            for k in chiavi:
                forma, w = self._righe[k]
                forma.setRowVisible(w, tutte or visibile(k))

    # --- valori --------------------------------------------------------------------------------

    def _valore(self, chiave: str):
        w = self.controlli.get(chiave)
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QComboBox):
            return w.currentText().strip() if w.isEditable() else w.currentData()
        if isinstance(w, (QSpinBox, QDoubleSpinBox)):
            return w.value()
        if isinstance(w, QLineEdit):
            return w.text().strip()
        return None

    def aggiorna(self, chiavi: list[str]) -> None:
        """Rimette nei controlli il valore salvato di queste chiavi (cambiate da un altro processo)."""
        for chiave in chiavi:
            w, imp = self.controlli.get(chiave), I.SCHEMA.get(chiave)
            if w is None or imp is None or imp.tipo == "segreto" or w.property("fissata"):
                continue
            valore = I.IMPOSTAZIONI.valore(chiave)
            w.blockSignals(True)  # come aprire la finestra: non fa partire la ricerca dei modelli
            try:
                if isinstance(w, QCheckBox):
                    w.setChecked(bool(valore))
                elif isinstance(w, QComboBox):
                    if w.isEditable():
                        w.setEditText(str(valore))
                    elif (i := w.findData(valore)) >= 0:
                        w.setCurrentIndex(i)
                elif isinstance(w, QSpinBox):
                    w.setValue(int(valore))
                elif isinstance(w, QDoubleSpinBox):
                    w.setValue(float(valore))
                elif isinstance(w, QLineEdit):
                    w.setText(str(valore))
            finally:
                w.blockSignals(False)

    def _cancella_chiave(self, chiave: str) -> None:
        self.cancella.add(chiave)
        w = self.controlli[chiave]
        w.clear()
        w.setPlaceholderText(_SEGRETO_MANCA + " (si cancella con Applica)")
        self.ui.dici("La chiave si cancella quando premi Applica")

    _VOCI_PIPER = ("lettore.voce_piper", "assistente.voce_piper")

    def _voci_da_scaricare(self) -> set[str]:
        """Le voci Piper scelte che non ci sono ancora sul PC: chiede e le scarica (con l'avanzamento, che si
        può annullare). Restituisce le chiavi da non salvare: rifiutate o non scaricate."""
        from .. import scarica_voci

        servono: dict[str, dict] = {}
        for k in self._VOCI_PIPER:
            w = self.controlli.get(k)
            nome = self._valore(k) if w is not None and not w.property("fissata") else None
            voce = scarica_voci.del_catalogo(nome) if nome and nome != I.IMPOSTAZIONI.valore(k) else None
            if voce and not scarica_voci.presente(voce, scarica_voci.cartella()):
                servono[k] = voce
        if not servono:
            return set()
        voci_ = list({v["nome"]: v for v in servono.values()}.values())
        quali, mb = scarica_voci.nomi(voci_), scarica_voci.megabyte(voci_)
        r = QMessageBox.question(self, "Voce da scaricare",
                                 f"{'La voce' if len(voci_) == 1 else 'Le voci'} {quali} non {'è' if len(voci_) == 1 else 'sono'} "
                                 f"sul PC. {'La' if len(voci_) == 1 else 'Le'} scarico adesso da Hugging Face? Sono circa {mb} "
                                 "megabyte.", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        errore = "no" if r != QMessageBox.Yes else self._scarica(voci_, quali)
        if not errore:
            return set()
        for k in servono:  # torna la voce di prima: quella nuova non c'è
            w = self.controlli[k]
            w.setCurrentIndex(max(0, w.findData(str(I.IMPOSTAZIONI.valore(k) or ""))))
        if errore != "no":
            QMessageBox.warning(self, "Voce non scaricata", errore)
        return set(servono)

    def _scarica(self, voci_: list[dict], quali: str) -> str:
        """Scarica le voci in un thread, con una finestra di avanzamento. «» se è andata bene, se no l'errore."""
        from .. import scarica_voci

        attesa = QProgressDialog(f"Scarico {quali}…", "Annulla", 0, 100, self)
        attesa.setWindowTitle("Scarico la voce")
        attesa.setWindowModality(Qt.WindowModal)
        attesa.setMinimumDuration(0)
        nomina(attesa, f"Scarico {quali}")
        fermo = threading.Event()
        attesa.canceled.connect(fermo.set)
        giro = QEventLoop()
        esito: list[str] = []

        def finito(e: str) -> None:
            esito.append(e)
            giro.quit()

        self._esito.avanza.connect(attesa.setValue)
        self._esito.voci_finite.connect(finito)

        def lavora() -> None:
            try:
                scarica_voci.scarica_tutte(voci_, avanzamento=lambda x: self._esito.avanza.emit(int(x * 100)),
                                           fermo=fermo.is_set)
                self._esito.voci_finite.emit("")
            except scarica_voci.ErroreVoce as e:
                self._esito.voci_finite.emit(str(e))
            except Exception as e:
                log.exception("Scaricamento delle voci")
                self._esito.voci_finite.emit(f"Non riesco a scaricare la voce: {type(e).__name__}.")

        self.ui.dici(f"Scarico {quali}")
        threading.Thread(target=lavora, name="scarica-voci", daemon=True).start()
        if not esito:
            giro.exec()
        self._esito.avanza.disconnect(attesa.setValue)
        self._esito.voci_finite.disconnect(finito)
        attesa.close()
        if not esito[0]:
            scaricate = {v["nome"] for v in voci_}
            for k in self._VOCI_PIPER:  # non sono più «da scaricare»
                w = self.controlli.get(k)
                for i in range(w.count() if isinstance(w, QComboBox) else 0):
                    if w.itemData(i) in scaricate:
                        w.setItemText(i, w.itemText(i).replace(" " + voci.DA_SCARICARE, ""))
            self.ui.dici(f"{'Voce scaricata' if len(voci_) == 1 else 'Voci scaricate'}: {quali}")
        return esito[0]

    def applica(self) -> bool:
        cambiate, errori = [], []
        salta = self._voci_da_scaricare()
        for chiave, w in self.controlli.items():
            if w.property("fissata") or chiave in salta:
                continue
            imp, nuovo = I.SCHEMA[chiave], self._valore(chiave)
            try:
                if imp.tipo == "segreto":
                    if chiave in self.cancella:
                        I.IMPOSTAZIONI.ripristina(chiave)
                        cambiate.append(chiave)
                    elif nuovo:
                        I.IMPOSTAZIONI.imposta(chiave, nuovo)
                        w.clear()
                        w.setPlaceholderText(_SEGRETO_C_E)
                        cambiate.append(chiave)
                    continue
                if nuovo != I.IMPOSTAZIONI.valore(chiave):
                    I.IMPOSTAZIONI.imposta(chiave, nuovo)
                    cambiate.append(chiave)
            except (ValueError, I.Bloccata) as e:
                errori.append(f"{imp.etichetta}: {e}")
            except Exception as e:
                errori.append(f"{imp.etichetta}: {type(e).__name__}: {e}")
        self.cancella.clear()
        self.riavviati = []
        if errori:
            QMessageBox.warning(self, "Impostazioni non salvate", "\n".join(errori))
        if cambiate:
            log.info("Impostazioni cambiate: %s", ", ".join(cambiate))
            da_riavviare = self.ui.impostazioni_cambiate(cambiate)
            if da_riavviare:
                self._chiedi_riavvio(da_riavviare)
        return not errori

    def _chiedi_riavvio(self, chi: list[str]) -> None:
        nomi = {"nucleo": "il lettore", "assistente": "l'assistente"}
        quali = " e ".join(nomi[c] for c in chi)
        r = QMessageBox.question(self, "Riavvio", f"Alcune modifiche valgono dal prossimo avvio: riavvio {quali} adesso?",
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            for c in chi:
                self.ui.invia("supervisore", {"t": "riavvia", "chi": c})
            self.riavviati = list(chi)

    def _ok(self) -> None:
        if self.applica():
            self.accept()

    # --- modelli dei servizi -------------------------------------------------------------------

    def _servizio_di(self, ruolo: str) -> str:
        # _scelto, non _valore: un servizio fissato dall'IT è un campo di testo con il nome che si legge
        # («OpenAI»), non la scelta («openai»).
        return self._scelto(f"motori.{ruolo}.servizio") or self._scelto("motori.cervello.servizio") or ""

    def _collega_ricerca_modelli(self) -> None:
        """La ricerca parte da sola quando cambia un servizio o si finisce di scrivere un indirizzo o una chiave."""
        for ruolo in I.RUOLI:
            w = self.controlli.get(f"motori.{ruolo}.servizio")
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda _=0, r=ruolo: self.cerca_modelli(True, [self._servizio_di(r)]))
            for campo in ("indirizzo", "chiave"):
                w = self.controlli.get(f"motori.{ruolo}.{campo}")
                if isinstance(w, QLineEdit) and not w.isReadOnly():
                    w.editingFinished.connect(lambda r=ruolo: self.cerca_modelli(True, [self._servizio_di(r)]))
        for servizio in I.SERVIZI:
            for campo in ("indirizzo", "chiave"):
                w = self.controlli.get(f"servizi.{servizio}.{campo}")
                if isinstance(w, QLineEdit) and not w.isReadOnly():
                    w.editingFinished.connect(lambda s=servizio: self.cerca_modelli(True, [s]))

    def _scritto(self, servizio: str, campo: str) -> str:
        """Indirizzo o chiave appena scritti (non ancora applicati) per il servizio: del ruolo, poi del servizio."""
        chiavi = [f"motori.{r}.{campo}" for r in I.RUOLI if self._servizio_di(r) == servizio]
        for k in chiavi + [f"servizi.{servizio}.{campo}"]:
            w = self.controlli.get(k)
            if isinstance(w, QLineEdit) and not w.isReadOnly() and w.text().strip():
                return w.text().strip()
        return ""

    def cerca_modelli(self, da_solo: bool = False, servizi: list[str] | None = None) -> None:
        """Chiede l'elenco dei modelli ai servizi scelti (tutti quelli dei ruoli, se non detti) e riempie gli
        elenchi dei modelli. da_solo: partita da sola; se manca la chiave o il servizio non risponde, tace."""
        servizi = [s for s in dict.fromkeys(servizi or [self._servizio_di(r) for r in I.RUOLI]) if s in I.SERVIZI]
        if not da_solo:
            self.ui.dici("Cerco i modelli")
            self.esito_modelli = []
        for servizio in servizi:
            indirizzo, chiave = self._scritto(servizio, "indirizzo"), self._scritto(servizio, "chiave")

            def cerca(s=servizio, i=indirizzo, c=chiave) -> None:
                from .. import provider

                modelli, errore = provider.cerca_modelli(s, i, c)
                self._esito.modelli.emit(s, modelli, errore, not da_solo or not errore)

            threading.Thread(target=cerca, name="cerca-modelli", daemon=True).start()

    def _modelli_trovati(self, servizio: str, modelli: list, errore: str, annuncia: bool) -> None:
        nome = I.SERVIZI[servizio]["nome"]
        if errore:
            if annuncia:
                self._di_modelli(errore)
            return
        from .. import provider

        campi = [f"motori.{r}.modello" for r in I.RUOLI if self._servizio_di(r) == servizio]
        campi.append(f"servizi.{servizio}.modello")
        fuori = []
        for k in campi:
            w = self.controlli.get(k)
            if not isinstance(w, QComboBox) or not w.isEditable():
                continue  # fissato dall'IT o da una variabile: non si tocca
            attuale = w.currentText().strip()
            w.clear()
            w.addItems(modelli)
            if k == "motori.cervello.modello" and not attuale and not I.SERVIZI[servizio].get("modello"):
                attuale = provider.modello_proposto(servizio, modelli)  # senza predefinito il cervello ne vuole uno
            w.setEditText(attuale)
            if attuale and attuale not in modelli:
                fuori.append(f"{attuale}, scritto in {I.SCHEMA[k].etichetta}")
        quanti = "un modello" if len(modelli) == 1 else f"{len(modelli)} modelli"
        frase = f"{nome} ha {quanti}" + (f": {modelli[0]}." if len(modelli) == 1 else ": si scelgono con le frecce nei "
                                           "campi del modello.")
        if fuori:
            frase += f" Attenzione, {nome} non ha {'; '.join(fuori)}."
        elif "motori.cervello.modello" in campi and not self._valore("motori.cervello.modello") \
                and not I.SERVIZI[servizio].get("modello"):
            frase += " Scegli il modello del cervello."
        if annuncia:
            self._di_modelli(frase)

    def _di_modelli(self, frase: str) -> None:
        self.esito_modelli.append(frase)
        self.ui.dici(frase)

    # --- prove ---------------------------------------------------------------------------------

    def _ascolta(self) -> None:
        da_riavviare = {k for k in self.controlli if k.startswith("lettore.") and not I.SCHEMA[k].subito
                        and not self.controlli[k].property("fissata") and self._valore(k) != I.IMPOSTAZIONI.valore(k)}
        if not self.applica():
            return
        if "nucleo" in self.riavviati:
            return  # il lettore riparte e lo dice con la voce nuova: una frase adesso la direbbe la vecchia
        if da_riavviare:
            self.ui.dici("Questa è ancora la voce di prima: il motore e la voce nuovi si sentono dopo il riavvio "
                         "del lettore.")
            return
        self.ui.dici("Questa è la voce del lettore di Grillo, alla velocità che hai scelto.")

    def _prova_motore(self) -> None:
        if not self.applica():
            return
        self.ui.dici("Provo il collegamento")

        def prova() -> None:
            from .. import provider

            self._esito.pronto.emit(provider.prova_collegamento())

        threading.Thread(target=prova, name="prova-motore", daemon=True).start()

    def _prova_finita(self, esito: str) -> None:
        self.ui.dici(esito)
        QMessageBox.information(self, "Prova del collegamento", esito)

    # --- avanzate ------------------------------------------------------------------------------

    def _esporta(self) -> None:
        nome, _ = QFileDialog.getSaveFileName(self, "Esporta le impostazioni", "impostazioni-grillo.json",
                                              "Impostazioni (*.json)")
        if not nome:
            return
        valori = {k: I.IMPOSTAZIONI.valore(k) for k, imp in I.SCHEMA.items()
                  if imp.tipo != "segreto" and I.IMPOSTAZIONI.origine(k) == "utente"}
        with open(nome, "w", encoding="utf-8") as f:
            json.dump({"versione": I.VERSIONE, "valori": valori}, f, ensure_ascii=False, indent=2)
        self.ui.dici("Impostazioni esportate, senza le chiavi")

    def _importa(self) -> None:
        nome, _ = QFileDialog.getOpenFileName(self, "Importa le impostazioni", "", "Impostazioni (*.json)")
        if not nome:
            return
        try:
            with open(nome, encoding="utf-8-sig") as f:
                valori = json.load(f).get("valori", {})
        except (OSError, ValueError, AttributeError) as e:
            QMessageBox.warning(self, "Importazione", f"Il file non si legge: {e}")
            return
        cambiate, scartate = [], []
        for k, v in valori.items():
            imp = I.SCHEMA.get(k)
            if imp is None or imp.tipo == "segreto":
                scartate.append(k)
                continue
            try:
                I.IMPOSTAZIONI.imposta(k, v)
                cambiate.append(k)
            except (ValueError, I.Bloccata):
                scartate.append(k)
        da_riavviare = self.ui.impostazioni_cambiate(cambiate)
        QMessageBox.information(self, "Importazione", f"Importate {len(cambiate)} impostazioni"
                                + (f"; scartate: {', '.join(scartate)}" if scartate else "") + ".")
        if da_riavviare:
            self._chiedi_riavvio(da_riavviare)
        self.close()

    def _ripristina_tutto(self) -> None:
        r = QMessageBox.question(self, "Ripristina", "Tolgo tutte le tue scelte e torno ai valori predefiniti? "
                                 "Le chiavi restano.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        cambiate = [k for k, imp in I.SCHEMA.items() if imp.tipo != "segreto" and I.IMPOSTAZIONI.origine(k) == "utente"]
        for k in cambiate:
            I.IMPOSTAZIONI.ripristina(k)
        da_riavviare = self.ui.impostazioni_cambiate(cambiate)
        if da_riavviare:
            self._chiedi_riavvio(da_riavviare)
        self.close()
