# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""La procedura guidata del primo avvio: le poche scelte che servono per cominciare.

Parla da subito con la voce del lettore: ogni pagina si dice quando compare, insieme al focus che arriva
sulla pagina (il lettore legge da sé i controlli, non il testo della pagina; detto a parte, il focus lo
zittirebbe). Le scelte valgono alla fine, con
«Fine»; «Annulla» lascia tutto com'era e la procedura si riapre al prossimo avvio.
"""

import logging
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSpinBox, QWizard, QWizardPage)

from .. import impostazioni as I
from ..impostazioni import leggi
from ..tasti import TASTI_GRILLO
from .finestra_impostazioni import nomina

log = logging.getLogger("grillo.interfaccia")


class _Esito(QObject):
    pronto = Signal(str)


class _Modelli(QObject):
    trovati = Signal(str, list, str)  # servizio, modelli, errore (dal thread della ricerca alla finestra)


class _Pagina(QWizardPage):
    def __init__(self, guida, titolo: str, testo: str):
        super().__init__()
        self.guida = guida
        self.setTitle(titolo)
        self.testo = testo
        self.forma = QFormLayout(self)
        spiega = QLabel(testo)
        spiega.setWordWrap(True)
        # Raggiungibile con Tab e letta insieme al titolo della pagina: nelle pagine senza altri
        # controlli (Benvenuto, Fatto) sarebbe l'unico modo per sentire cosa dice la pagina.
        spiega.setFocusPolicy(Qt.StrongFocus)
        nomina(spiega, titolo, testo)
        self.forma.addRow(spiega)

    def initializePage(self) -> None:
        self.guida.ui.dici(f"{self.title()}. {self.testo}", col_focus=True)


class _PaginaAssistente(_Pagina):
    def initializePage(self) -> None:
        super().initializePage()
        self.guida.cerca_modelli(da_solo=True, annuncia=False)  # zitta: sta parlando la pagina

    def validatePage(self) -> bool:
        return self.guida.senza_chiave_va_bene()


class Guida(QWizard):
    def __init__(self, ui):
        super().__init__()
        self.ui = ui
        self.setWindowTitle("Grillo: primo avvio")
        nomina(self, "Grillo: primo avvio")
        self.setWizardStyle(QWizard.ClassicStyle)
        self.setButtonText(QWizard.NextButton, "&Avanti")
        self.setButtonText(QWizard.BackButton, "&Indietro")
        self.setButtonText(QWizard.FinishButton, "&Fine")
        self.setButtonText(QWizard.CancelButton, "Annulla")
        self._esito = _Esito()
        self._esito.pronto.connect(self._prova_finita)

        p = _Pagina(self, "Benvenuto in Grillo", "Grillo legge lo schermo mentre ti sposti con la tastiera, e un "
                    "assistente fa le cose per te quando glielo chiedi a voce. Qui scegli le poche cose che servono "
                    "per cominciare: Avanti per andare avanti, Esc per lasciare tutto com'è.")
        self.addPage(p)

        p = _Pagina(self, "Il tasto Grillo", "Tenuto premuto insieme a un altro tasto dà i comandi a Grillo, come "
                    "in NVDA. Per esempio tasto Grillo più T legge il titolo della finestra. Se usi anche NVDA, JAWS o "
                    "Narrator, scegli il tasto Applicazioni o Bloc Scorr: gli altri lettori usano Ins e Bloc Maiusc.")
        self.tasto = QComboBox()
        for chiave, (_, nome) in TASTI_GRILLO.items():
            self.tasto.addItem(nome, chiave)
        self.tasto.setCurrentIndex(list(TASTI_GRILLO).index(leggi("tastiera.tasto_grillo")))
        nomina(self.tasto, "Tasto Grillo")
        p.forma.addRow("&Tasto Grillo:", self.tasto)
        self.addPage(p)

        p = _Pagina(self, "Velocità della voce", "Da meno 10 a 10. Scegli e premi Prova per sentirla.")
        self.velocita = QSpinBox()
        self.velocita.setRange(-10, 10)
        self.velocita.setValue(leggi("lettore.velocita"))
        nomina(self.velocita, "Velocità della voce")
        prova = QPushButton("&Prova")
        nomina(prova, "Prova la velocità")
        prova.clicked.connect(self._prova_voce)
        p.forma.addRow("&Velocità:", self.velocita)
        p.forma.addRow(prova)
        self.addPage(p)

        p = _Pagina(self, "Avvio con Windows", "Grillo può partire da solo quando accedi a Windows.")
        self.avvio = QCheckBox("Avvia Grillo all'acce&sso a Windows")
        self.avvio.setChecked(leggi("generale.avvio_con_windows"))
        p.forma.addRow(self.avvio)
        self.aggiorna = QCheckBox("&Controlla ogni giorno se c'è una versione nuova di Grillo")
        self.aggiorna.setChecked(leggi("aggiornamenti.modo") != "spento")
        nomina(self.aggiorna, "Controlla ogni giorno se c'è una versione nuova di Grillo",
               "Una richiesta anonima a GitHub, senza dati su di te. Non installa niente senza che tu lo chieda.")
        p.forma.addRow(self.aggiorna)
        self.addPage(p)

        p = _PaginaAssistente(self, "L'assistente", "L'assistente capisce quello che chiedi a voce e lo fa sul PC: "
                              "serve un servizio di intelligenza artificiale con la tua chiave personale, che ti dà "
                              "chi ti ha dato Grillo. Scrivila qui e premi Prova il collegamento. La chiave resta "
                              "nelle credenziali di Windows del tuo utente. Se l'assistente non ti serve, togli la "
                              "spunta: Grillo resta un lettore di schermo, senza rete.")
        self.assistente = QCheckBox("Usa anche l'a&ssistente")
        self.assistente.setChecked(leggi("generale.avvia_assistente"))
        imp = I.SCHEMA["motori.cervello.servizio"]
        self.servizio = QComboBox()
        for s, nome in zip(imp.scelte, imp.nomi_scelte):
            self.servizio.addItem(nome, s)
        self.servizio.setCurrentIndex(imp.scelte.index(leggi("motori.cervello.servizio")))
        nomina(self.servizio, "Servizio dell'assistente")
        self.indirizzo = QLineEdit()
        nomina(self.indirizzo, "Indirizzo del servizio", "L'endpoint delle API, compatibile con OpenAI. Vuoto: "
               "quello noto del servizio. Serve per «Altro servizio compatibile».")
        self.chiave = QLineEdit()
        self.chiave.setEchoMode(QLineEdit.Password)
        nomina(self.chiave, "Chiave del servizio", "Vuota: resta quella di adesso, se c'è")
        # Il modello si sceglie dall'elenco che il servizio dà (cercato da solo quando ci sono indirizzo e
        # chiave), oppure si scrive.
        self.modello = QComboBox()
        self.modello.setEditable(True)
        self.modello.setInsertPolicy(QComboBox.NoInsert)
        self.modello.setEditText(leggi("motori.cervello.modello"))
        for w in (self.modello, self.modello.lineEdit()):  # anche il campo dentro l'elenco prende il focus
            nomina(w, "Modello", "Si riempie da solo con i modelli del servizio quando ci sono indirizzo e chiave. "
                   "Vuoto: quello predefinito del servizio, se ce l'ha.")
        self._modelli = _Modelli()
        self._modelli.trovati.connect(self._modelli_trovati)
        self._annuncia, self.esito_modelli = True, ""
        self.servizio.currentIndexChanged.connect(self._servizio_cambiato)
        self.chiave.editingFinished.connect(lambda: self.cerca_modelli(da_solo=True))
        self.indirizzo.editingFinished.connect(lambda: self.cerca_modelli(da_solo=True))
        self._segnaposto_chiave()
        cerca = QPushButton("Cerca i &modelli")
        nomina(cerca, "Cerca i modelli", "Chiede al servizio quali modelli ha e li mette nell'elenco Modello")
        cerca.clicked.connect(lambda: self.cerca_modelli(da_solo=False))
        prova = QPushButton("Prova il &collegamento")
        nomina(prova, "Prova il collegamento")
        prova.clicked.connect(self._prova_motore)
        p.forma.addRow(self.assistente)
        p.forma.addRow("S&ervizio:", self.servizio)
        p.forma.addRow("In&dirizzo:", self.indirizzo)
        p.forma.addRow("C&hiave:", self.chiave)
        p.forma.addRow("M&odello:", self.modello)
        p.forma.addRow(cerca)
        p.forma.addRow(prova)
        self.addPage(p)

        p = _Pagina(self, "Il microfono", "Quello con cui parli all'assistente, tenendo premuto Grillo più V.")
        self.microfono = QComboBox()
        self.microfono.addItem("Quello predefinito di Windows", "")
        try:
            import sounddevice as sd

            nomi = {d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0}
            for nome in sorted(nomi):
                self.microfono.addItem(nome, nome)
        except Exception as e:
            log.warning("Microfoni non elencati: %s", e)
        attuale = leggi("ascolto.microfono")
        self.microfono.setCurrentIndex(max(0, self.microfono.findData(attuale)))
        nomina(self.microfono, "Microfono")
        p.forma.addRow("&Microfono:", self.microfono)
        self.addPage(p)

        self.addPage(_Pagina(self, "Fatto", "Premi Fine per salvare. Tasto Grillo più N apre il menu di Grillo, con le "
                             "impostazioni e questa procedura; tasto Grillo più 1 dice tutti i comandi."))
        self.resize(620, 420)

    def _segnaposto_chiave(self) -> None:
        servizio = self.servizio.currentData()
        c_e = bool(I.IMPOSTAZIONI.valore(f"servizi.{servizio}.chiave"))
        self.chiave.setPlaceholderText("(impostata: scrivi solo per cambiarla)" if c_e else "(non impostata)")
        if I.SERVIZI.get(servizio, {}).get("locale"):
            self.chiave.setPlaceholderText("(sul PC non serve una chiave)")
        noto = I.IMPOSTAZIONI.valore(f"servizi.{servizio}.indirizzo") or I.SERVIZI.get(servizio, {}).get("url", "")
        self.indirizzo.clear()
        self.indirizzo.setPlaceholderText(noto or "(da scrivere: l'indirizzo delle API)")

    def _servizio_cambiato(self) -> None:
        self._segnaposto_chiave()
        self.modello.clear()  # i modelli di un altro servizio non valgono
        self.modello.setEditText("")
        self.cerca_modelli(da_solo=True)

    def cerca_modelli(self, da_solo: bool, annuncia: bool = True) -> None:
        """Chiede l'elenco dei modelli al servizio, con indirizzo e chiave scritti qui o già salvati.
        da_solo: partita da sola (chiave o indirizzo appena scritti, servizio cambiato): se manca qualcosa
        tace, invece di dire un errore a chi non ha ancora finito di scrivere.
        annuncia: dice quanti modelli ha trovato (no all'arrivo sulla pagina, che si sta leggendo)."""
        self._annuncia = annuncia
        servizio = self.servizio.currentData()
        indirizzo, chiave = self.indirizzo.text().strip(), self.chiave.text().strip()
        info = I.SERVIZI.get(servizio, {})
        pronto = (indirizzo or I.IMPOSTAZIONI.valore(f"servizi.{servizio}.indirizzo") or info.get("url")) and \
            (chiave or I.IMPOSTAZIONI.valore(f"servizi.{servizio}.chiave") or info.get("locale"))
        if da_solo and not pronto:
            return
        if not da_solo:
            self.ui.dici("Cerco i modelli")

        def cerca() -> None:
            from .. import provider

            modelli, errore = provider.cerca_modelli(servizio, indirizzo, chiave)
            self._modelli.trovati.emit(servizio, modelli, errore)

        threading.Thread(target=cerca, name="cerca-modelli", daemon=True).start()

    def _modelli_trovati(self, servizio: str, modelli: list, errore: str) -> None:
        if servizio != self.servizio.currentData():
            return  # nel frattempo è stato scelto un altro servizio
        if errore:
            if self._annuncia:
                self.ui.dici(errore)
            return
        from .. import provider

        attuale = self.modello.currentText().strip()
        self.modello.clear()
        self.modello.addItems(modelli)
        scelto = provider.modello_proposto(servizio, modelli, attuale)
        self.modello.setEditText(scelto)
        nome = I.SERVIZI[servizio]["nome"]
        quanti = "un modello" if len(modelli) == 1 else f"{len(modelli)} modelli"
        self.esito_modelli = f"{nome} ha {quanti}. " + (f"Scelto {scelto}." if scelto else
                                                         "Scegli il modello con le frecce nel campo Modello.")
        if self._annuncia:
            self.ui.dici(self.esito_modelli)

    def manca_chiave(self) -> bool:
        """L'assistente è scelto, il servizio vuole una chiave e non ce n'è né scritta né salvata."""
        servizio = self.servizio.currentData()
        if not self.assistente.isChecked() or I.SERVIZI.get(servizio, {}).get("locale") or self.chiave.text().strip():
            return False
        return not any(I.IMPOSTAZIONI.valore(k) for k in (f"servizi.{servizio}.chiave", "motori.cervello.chiave"))

    def senza_chiave_va_bene(self) -> bool:
        """Avanti senza chiave: si può (la si mette dopo), ma va detto che l'assistente non partirà."""
        if not self.manca_chiave():
            return True
        nome = I.SERVIZI[self.servizio.currentData()]["nome"]
        r = QMessageBox.question(self, "Manca la chiave", f"Senza la tua chiave di {nome} l'assistente non può partire. "
                                 "Puoi metterla anche dopo, dal menu di Grillo: Impostazioni, Motori dell'assistente. "
                                 "Vado avanti senza chiave?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return r == QMessageBox.Yes

    def _scelte(self) -> dict:
        servizio = self.servizio.currentData()
        out = {"tastiera.tasto_grillo": self.tasto.currentData(), "lettore.velocita": self.velocita.value(),
               "generale.avvio_con_windows": self.avvio.isChecked(),
               "aggiornamenti.modo": "chiedi" if self.aggiorna.isChecked() else "spento",
               "generale.avvia_assistente": self.assistente.isChecked(),
               "motori.cervello.servizio": servizio, "ascolto.microfono": self.microfono.currentData()}
        return {**out, **self._motore()}

    def _motore(self) -> dict:
        """Servizio, indirizzo, chiave e modello del cervello come sono scritti nella pagina."""
        servizio = self.servizio.currentData()
        out = {"motori.cervello.servizio": servizio, "motori.cervello.modello": self.modello.currentText().strip()}
        if self.indirizzo.text().strip():
            out[f"servizi.{servizio}.indirizzo"] = self.indirizzo.text().strip()
        if self.chiave.text().strip():
            out[f"servizi.{servizio}.chiave"] = self.chiave.text().strip()
        return out

    def _salva(self, scelte: dict) -> list[str]:
        cambiate = []
        for k, v in scelte.items():
            if I.IMPOSTAZIONI.bloccata(k) or I.IMPOSTAZIONI.origine(k) == "ambiente":
                continue
            try:
                if I.SCHEMA[k].tipo == "segreto" or v != I.IMPOSTAZIONI.valore(k):
                    I.IMPOSTAZIONI.imposta(k, v)
                    cambiate.append(k)
            except (ValueError, I.Bloccata) as e:
                log.warning("Procedura guidata: %s non salvata (%s)", k, e)
        return cambiate

    def _prova_voce(self) -> None:
        self.ui.impostazioni_cambiate(self._salva({"lettore.velocita": self.velocita.value()}))
        self.ui.dici("Questa è la voce di Grillo a questa velocità.")

    def _prova_motore(self) -> None:
        self._salva(self._motore())
        self.chiave.clear()
        self._segnaposto_chiave()
        self.ui.dici("Provo il collegamento")

        def prova() -> None:
            from .. import provider

            self._esito.pronto.emit(provider.prova_collegamento())

        threading.Thread(target=prova, name="prova-motore", daemon=True).start()

    def _prova_finita(self, esito: str) -> None:
        self.ui.dici(esito)
        QMessageBox.information(self, "Prova del collegamento", esito)

    def accept(self) -> None:
        cambiate = self._salva({**self._scelte(), "generale.guida_fatta": True})
        da_riavviare = self.ui.impostazioni_cambiate(cambiate)  # accende o spegne anche l'assistente
        for chi in da_riavviare:
            if chi == "assistente" and ("generale.avvia_assistente" in cambiate or not leggi("generale.avvia_assistente")):
                continue  # appena acceso (parte già con le scelte nuove) o spento
            self.ui.invia("supervisore", {"t": "riavvia", "chi": chi})
        self.ui.dici("Impostazioni salvate. Buon lavoro con Grillo.")
        super().accept()
