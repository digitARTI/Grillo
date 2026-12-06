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
from ..i18n import _, ngettext
from ..languages import profile

log = logging.getLogger("grillo.interfaccia")



def _segreto_c_e() -> str:
    return _("(set: type here only to change it)")


def _segreto_manca() -> str:
    return _("(not set)")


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


def _nome_piper(nome: str) -> str:
    """Il nome di una voce Piper com'è (l'etichetta del catalogo, o il nome del file), senza «da scaricare» o
    «non installata»: quelli si aggiungono solo alle righe dell'elenco, e così non c'è un testo tradotto da togliere."""
    return dict(voci.scelte_piper([nome], nome)).get(nome, nome)


class _Esito(QObject):
    pronto = Signal(str)
    avanza = Signal(int)          # lo scaricamento di una voce, da 0 a 100
    voci_finite = Signal(str)     # «» se è andato bene, altrimenti l'errore da dire
    modelli = Signal(str, list, str, bool)  # servizio, modelli, errore, annuncia


class FinestraImpostazioni(QDialog):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle(_("Grillo settings"))
        nomina(self, _("Grillo settings"))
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
        nomina(self.categorie, _("Categories"))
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
        for cat in I.CATEGORIE:
            nome = I.nome_categoria(cat)
            if cat == "avanzate":
                self._aggiungi_pagina(nome, self._pagina_avanzate())
                self._pagine_chiavi.append([])
            elif per_categoria.get(cat):
                self._aggiungi_pagina(nome, self._pagina(cat, per_categoria[cat]))
                self._pagine_chiavi.append([imp.chiave for imp in per_categoria[cat]])

        self.avanzate = QCheckBox(_("Show the &advanced settings too"))
        self.avanzate.toggled.connect(self._mostra_avanzate)
        radice.addWidget(self.avanzate)
        pulsanti = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply)
        pulsanti.button(QDialogButtonBox.Ok).setText("OK")  # uguale in tutte e due le lingue
        pulsanti.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        pulsanti.button(QDialogButtonBox.Apply).setText(_("A&pply"))
        pulsanti.accepted.connect(self._ok)
        pulsanti.rejected.connect(self.reject)
        pulsanti.button(QDialogButtonBox.Apply).clicked.connect(self.applica)
        radice.addWidget(pulsanti)
        self.categorie.currentRowChanged.connect(self.pagine.setCurrentIndex)
        self.categorie.setCurrentRow(0)
        self._mostra_avanzate(False)
        # Cambiato un motore o un servizio, i campi che dipendono da lui compaiono o spariscono subito.
        for motore in {m for m, __ in DIPENDE.values()} | {f"motori.{r}.servizio" for r in I.RUOLI}:
            w = self.controlli.get(motore)
            if isinstance(w, QComboBox):
                w.currentIndexChanged.connect(lambda __=0: self._mostra_avanzate(self.avanzate.isChecked()))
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
                etichetta = QLabel(imp.testo_etichetta() + ":")
                etichetta.setBuddy(w)
                if imp.tipo == "segreto" and not w.property("fissata"):
                    riga = QWidget()
                    h = QHBoxLayout(riga)
                    h.setContentsMargins(0, 0, 0, 0)
                    h.addWidget(w, 1)
                    clear_button = QPushButton(_("Clear"))
                    nomina(clear_button, _("Clear {setting}").format(setting=imp.testo_etichetta().lower()))
                    clear_button.clicked.connect(lambda __=False, k=imp.chiave: self._cancella_chiave(k))
                    h.addWidget(clear_button)
                    forma.addRow(etichetta, riga)
                    self._righe[imp.chiave] = (forma, riga)
                    continue
                forma.addRow(etichetta, w)
            self._righe[imp.chiave] = (forma, w)
        if cat == "voce_lettore":
            prova = QPushButton(_("&Listen to the voice"))
            nomina(prova, _("Listen to the voice"), _("Applies the voice settings and says a test sentence"))
            prova.clicked.connect(self._ascolta)
            forma.addRow(prova)
        if cat == "motori":
            cerca = QPushButton(_("Find the &models"))
            nomina(cerca, _("Find the models"), _("Asks the chosen services which models they have and puts them in "
                                                  "the model lists. It also starts by itself when the service, the "
                                                  "address or the key changes."))
            cerca.clicked.connect(lambda: self.cerca_modelli(da_solo=False))
            forma.addRow(cerca)
            prova = QPushButton(_("&Test the connection"))
            nomina(prova, _("Test the connection"), _("Applies and sends a short question to the brain service"))
            prova.clicked.connect(self._prova_motore)
            forma.addRow(prova)
        return pagina

    def _controllo(self, imp) -> QWidget:
        valore, origine = I.IMPOSTAZIONI.valore(imp.chiave), I.IMPOSTAZIONI.origine(imp.chiave)
        aiuto, etichetta = imp.testo_aiuto(), imp.testo_etichetta()
        if origine in ("bloccata", "ambiente"):
            # Non un controllo disattivato: Tab lo salterebbe, e chi non vede non saprebbe né il valore
            # né perché non si cambia. Un campo di sola lettura si raggiunge e si legge.
            perche = _("set by the IT policies") if origine == "bloccata" else _("set by an environment variable")
            w = QLineEdit(self._come_si_legge(imp, valore))
            w.setReadOnly(True)
            w.setProperty("fissata", True)
            nomina(w, f"{etichetta} ({perche})", (aiuto + " " if aiuto else "") +
                   (_("It cannot be changed from here.") if origine == "bloccata" else
                    _("As long as the variable (or the .env file of development) is there, it wins.")))
            return w
        if imp.tipo == "si_no":
            w = QCheckBox(etichetta)
            w.setChecked(bool(valore))
        elif imp.scelte:
            w = QComboBox()
            for s, nome in zip(imp.scelte, imp.testi_scelte() or imp.scelte):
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
            # Le voci trovate in Windows: non la riga di una voce scelta che non c'è più (vedi voci.scelte).
            installate = {str(e.get("nome")) for e in self._voci_installate()}
            quante = sum(1 for salvato, __ in righe[1:] if salvato in installate)
            aiuto = (aiuto + " " if aiuto else "") + (
                ngettext("{n} voice in the list.", "{n} voices in the list.", quante).format(n=quante) if quante
                else _("No voice installed: Windows OneCore is used."))
        elif imp.chiave == "assistente.voce_kokoro":
            w = QComboBox()
            della_lingua = voci.voci_kokoro()
            # «»: la predefinita della lingua di Grillo (grillo/languages), che cambia con la lingua.
            w.addItem(_("Default: {voice}").format(voice=della_lingua[0][1]), "")
            for salvato, nome in della_lingua:
                w.addItem(nome, salvato)
            if valore and valore not in [v for v, __ in della_lingua]:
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
            vuota = _("Default: {voice}").format(voice=_nome_piper(predefinita))
            if imp.chiave == "lettore.voce_piper":
                # «Come l'assistente» va detta con il nome: la voce Piper dell'assistente è su un'altra pagina,
                # e si vede solo se anche l'assistente usa Piper.
                sua = str(I.IMPOSTAZIONI.valore("assistente.voce_piper") or "") or predefinita
                vuota = (_("Same voice as the assistant ({voice})").format(voice=_nome_piper(sua)) if sua
                         else _("Same voice as the assistant"))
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
            w.setPlaceholderText(_segreto_c_e() if valore else _segreto_manca())
            aiuto = (aiuto + " " if aiuto else "") + (_("The key is set.") if valore else _("The key is not set."))
        elif _MODELLO.fullmatch(imp.chiave):
            # Un elenco che si riempie con i modelli del servizio (Cerca i modelli, o da solo quando
            # cambiano servizio, indirizzo o chiave), ma in cui si può anche scrivere.
            w = QComboBox()
            w.setEditable(True)
            w.setInsertPolicy(QComboBox.NoInsert)
            w.setEditText(str(valore))
            aiuto = (aiuto + " " if aiuto else "") + _("Choose from the list of the service models, or type it.")
        else:
            w = QLineEdit(str(valore))
        nomina(w, etichetta, aiuto)
        if isinstance(w, QComboBox) and w.isEditable():
            nomina(w.lineEdit(), etichetta, aiuto)  # il campo dentro l'elenco prende il focus: va detto anche lui
        return w

    @staticmethod
    def _come_si_legge(imp, valore) -> str:
        if imp.tipo == "segreto":
            return _("set") if valore else _("not set")
        if imp.tipo == "si_no":
            return _("yes") if valore else _("no")
        if imp.scelte and valore in imp.scelte and imp.nomi_scelte:
            return imp.testi_scelte()[imp.scelte.index(valore)]
        return str(valore) if valore != "" else _("empty")

    def _pagina_avanzate(self) -> QWidget:
        pagina = QWidget()
        v = QVBoxLayout(pagina)
        for testo, fa, cosa in ((_("&Export the settings…"), self._esporta,
                                 _("Saves a file with the settings, without the keys")),
                                (_("&Import the settings…"), self._importa, _("Reads a file exported from another PC")),
                                (_("Restore &all the default settings"), self._ripristina_tutto,
                                 _("Removes all your choices, except the keys"))):
            b = QPushButton(testo)
            nomina(b, testo.replace("&", "").rstrip("…"), cosa)
            b.clicked.connect(fa)
            v.addWidget(b)
        file = I.IMPOSTAZIONI.file_utente
        info = QLabel(_("Settings file: {file}").format(file=file or _("none")))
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
                    log.info("Old voice choices moved to the new engines: %s", ", ".join(cambiate))
        except Exception:
            log.exception("Cannot move the Windows voice chosen before")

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
        w.setPlaceholderText(_segreto_manca() + " " + _("(cleared with Apply)"))
        self.ui.dici(_("The key is cleared when you press Apply"))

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
        domanda = ngettext("The voice {names} is not on the PC. Shall I download it now from Hugging Face? It is about "
                           "{mb} megabytes.",
                           "The voices {names} are not on the PC. Shall I download them now from Hugging Face? They "
                           "are about {mb} megabytes.", len(voci_)).format(names=quali, mb=mb)
        r = QMessageBox.question(self, _("Voice to download"), domanda, QMessageBox.Yes | QMessageBox.No,
                                 QMessageBox.Yes)
        errore = "no" if r != QMessageBox.Yes else self._scarica(voci_, quali)
        if not errore:
            return set()
        for k in servono:  # torna la voce di prima: quella nuova non c'è
            w = self.controlli[k]
            w.setCurrentIndex(max(0, w.findData(str(I.IMPOSTAZIONI.valore(k) or ""))))
        if errore != "no":
            QMessageBox.warning(self, _("Voice not downloaded"), errore)
        return set(servono)

    def _scarica(self, voci_: list[dict], quali: str) -> str:
        """Scarica le voci in un thread, con una finestra di avanzamento. «» se è andata bene, se no l'errore."""
        from .. import scarica_voci

        attesa = QProgressDialog(_("Downloading {names}…").format(names=quali), _("Cancel"), 0, 100, self)
        attesa.setWindowTitle(_("Downloading the voice"))
        attesa.setWindowModality(Qt.WindowModal)
        attesa.setMinimumDuration(0)
        nomina(attesa, _("Downloading {names}").format(names=quali))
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
            except Exception:
                log.exception("Voice download failed")
                self._esito.voci_finite.emit(_("I cannot download the voice."))

        self.ui.dici(_("Downloading {names}").format(names=quali))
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
            self.ui.dici(ngettext("Voice downloaded: {names}", "Voices downloaded: {names}", len(voci_)).format(
                names=quali))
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
                        w.setPlaceholderText(_segreto_c_e())
                        cambiate.append(chiave)
                    continue
                if nuovo != I.IMPOSTAZIONI.valore(chiave):
                    I.IMPOSTAZIONI.imposta(chiave, nuovo)
                    cambiate.append(chiave)
            except (ValueError, I.Bloccata) as e:
                errori.append(f"{imp.testo_etichetta()}: {e}")
            except Exception as e:
                errori.append(f"{imp.testo_etichetta()}: {type(e).__name__}: {e}")
        self.cancella.clear()
        self.riavviati = []
        if errori:
            QMessageBox.warning(self, _("Settings not saved"), "\n".join(errori))
        if cambiate:
            log.info("Settings changed: %s", ", ".join(cambiate))
            da_riavviare = self.ui.impostazioni_cambiate(cambiate)
            if da_riavviare:
                self._chiedi_riavvio(da_riavviare)
        return not errori

    def _chiedi_riavvio(self, chi: list[str]) -> None:
        nomi = {"nucleo": _("the screen reader"), "assistente": _("the assistant")}
        quali = nomi[chi[0]] if len(chi) == 1 else _("{first} and {second}").format(first=nomi[chi[0]],
                                                                                    second=nomi[chi[1]])
        r = QMessageBox.question(self, _("Restart needed"),
                                 _("Some changes apply from the next start: shall I restart {what} now?").format(
                                     what=quali), QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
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
            self.ui.dici(_("Looking for the models"))
            self.esito_modelli = []
        for servizio in servizi:
            indirizzo, chiave = self._scritto(servizio, "indirizzo"), self._scritto(servizio, "chiave")

            def cerca(s=servizio, i=indirizzo, c=chiave) -> None:
                from .. import provider

                modelli, errore = provider.cerca_modelli(s, i, c)
                self._esito.modelli.emit(s, modelli, errore, not da_solo or not errore)

            threading.Thread(target=cerca, name="cerca-modelli", daemon=True).start()

    def _modelli_trovati(self, servizio: str, modelli: list, errore: str, annuncia: bool) -> None:
        nome = I.nome_servizio(servizio)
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
                fuori.append(_("{model}, written in {setting}").format(model=attuale,
                                                                      setting=I.SCHEMA[k].testo_etichetta()))
        if len(modelli) == 1:
            frase = _("{service} has one model: {model}.").format(service=nome, model=modelli[0])
        else:
            frase = _("{service} has {n} models: choose them with the arrows in the model fields.").format(
                service=nome, n=len(modelli))
        if fuori:
            frase += " " + _("Warning, {service} does not have {models}.").format(service=nome, models="; ".join(fuori))
        elif "motori.cervello.modello" in campi and not self._valore("motori.cervello.modello") \
                and not I.SERVIZI[servizio].get("modello"):
            frase += " " + _("Choose the brain model.")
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
            self.ui.dici(_("This is still the old voice: you will hear the new engine and voice after the screen "
                           "reader restarts."))
            return
        self.ui.dici(_("This is the voice of the Grillo screen reader, at the rate you chose."))

    def _prova_motore(self) -> None:
        if not self.applica():
            return
        self.ui.dici(_("Testing the connection"))

        def prova() -> None:
            from .. import provider

            self._esito.pronto.emit(provider.prova_collegamento())

        threading.Thread(target=prova, name="prova-motore", daemon=True).start()

    def _prova_finita(self, esito: str) -> None:
        self.ui.dici(esito)
        QMessageBox.information(self, _("Connection test"), esito)

    # --- avanzate ------------------------------------------------------------------------------

    def _esporta(self) -> None:
        nome, __ = QFileDialog.getSaveFileName(self, _("Export the settings"), "impostazioni-grillo.json",
                                               _("Settings (*.json)"))
        if not nome:
            return
        valori = {k: I.IMPOSTAZIONI.valore(k) for k, imp in I.SCHEMA.items()
                  if imp.tipo != "segreto" and I.IMPOSTAZIONI.origine(k) == "utente"}
        with open(nome, "w", encoding="utf-8") as f:
            json.dump({"versione": I.VERSIONE, "valori": valori}, f, ensure_ascii=False, indent=2)
        self.ui.dici(_("Settings exported, without the keys"))

    def _importa(self) -> None:
        nome, __ = QFileDialog.getOpenFileName(self, _("Import the settings"), "", _("Settings (*.json)"))
        if not nome:
            return
        try:
            with open(nome, encoding="utf-8-sig") as f:
                valori = json.load(f).get("valori", {})
        except (OSError, ValueError, AttributeError) as e:
            QMessageBox.warning(self, _("Import of the settings"), _("The file cannot be read: {error}").format(error=e))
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
        QMessageBox.information(self, _("Import of the settings"),
                                ngettext("Imported {n} setting", "Imported {n} settings", len(cambiate)).format(
                                    n=len(cambiate))
                                + (_("; discarded: {keys}").format(keys=", ".join(scartate)) if scartate else "") + ".")
        if da_riavviare:
            self._chiedi_riavvio(da_riavviare)
        self.close()

    def _ripristina_tutto(self) -> None:
        r = QMessageBox.question(self, _("Restore the defaults"), _("Shall I remove all your choices and go back to the "
                                                                   "default values? The keys stay."),
                                 QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        cambiate = [k for k, imp in I.SCHEMA.items() if imp.tipo != "segreto" and I.IMPOSTAZIONI.origine(k) == "utente"]
        for k in cambiate:
            I.IMPOSTAZIONI.ripristina(k)
        da_riavviare = self.ui.impostazioni_cambiate(cambiate)
        if da_riavviare:
            self._chiedi_riavvio(da_riavviare)
        self.close()
