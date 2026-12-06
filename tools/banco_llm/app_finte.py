# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""App finte per le prove del modello: quello che si vede e come reagiscono.

Imitano le app vere quanto basta perché Grillo debba fare quello che fa sul PC vero: cercare
il controllo giusto, accorgersi dagli Effetti di cosa è successo, aspettare chi risponde con
calma (Copilot, Claude, Codex), leggere un'app remota con l'OCR (GESTIONALE). Ci sono anche le
trappole viste dal vero: il «Copilot» della barra di Outlook che va in errore, il pulsante
che apre e chiude lo stesso pannello, i documenti con modifiche da salvare.

Quello che conta per il risultato finisce negli eventi del desktop (mail inviate, messaggi,
file salvati, ore registrate...), che le prove controllano alla fine.
"""

import re
from pathlib import Path, PureWindowsPath

from grillo import screen

from . import dati
from .pc_finto import HOME, App, Ctl

ROOT = Path(__file__).resolve().parents[2]


def chrome() -> list[Ctl]:
    """I pulsanti della barra del titolo, che UI Automation vede in ogni finestra."""
    return [Ctl("pulsante", "Riduci a icona", "alto dx", id="_min"), Ctl("pulsante", "Ingrandisci", "alto dx", id="_max"),
            Ctl("pulsante", "Chiudi", "alto dx", id="_close")]


def _numero(text: str) -> float | None:
    try:
        return float(str(text).strip().replace(",", "."))
    except ValueError:
        return None


def _fmt(x: float) -> str:
    return (f"{x:.2f}".rstrip("0").rstrip(".")).replace(".", ",")


# --- Outlook ---------------------------------------------------------------------------------------

class Outlook(App):
    exe = "olk"
    window_class = "Olk Host"

    def __init__(self, mail=None, calendario=None, copilot=None, utente="Elena Rossi"):
        super().__init__()
        self.mail = [{**m, "letta": m.get("letta", False), "cartella": m.get("cartella", "Posta in arrivo")}
                     for m in (mail if mail is not None else dati.MAIL)]
        self.calendario = calendario if calendario is not None else dati.CALENDARIO
        self.copilot_risposte = copilot if copilot is not None else dati.COPILOT
        self.utente = utente
        self.cartella, self.pagina, self.scelta, self.scrivi = "Posta in arrivo", "posta", None, None
        self.copilot_aperto, self.copilot, self.copilot_scrive = False, [], False
        self.ricerca, self.errore = "", ""

    @property
    def title(self) -> str:
        if self.pagina == "calendario":
            return f"Calendario - {self.utente} - Outlook"
        if self.pagina == "copilot":
            return "Copilot - Outlook"
        return f"{self.cartella} - {self.utente} - Outlook"

    def visibili(self) -> list[dict]:
        if self.ricerca:
            q = self.ricerca.lower()
            return [m for m in self.mail if q in f"{m['da']} {m['oggetto']} {m['testo']}".lower()]
        return [m for m in self.mail if m["cartella"] == self.cartella]

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("pulsante", "Nuova mail", "alto sx"), Ctl("campo di testo", "Cerca", "alto centro", id="cerca"),
                        Ctl("pulsante", "Chatta con Copilot", "alto dx"), Ctl("pulsante", "Impostazioni", "alto dx")]
        v += [Ctl("pulsante", n, "sx") for n in ("Posta", "Calendario", "Copilot", "Persone")]  # barra delle app
        if self.pagina == "posta":
            v += [Ctl("voce", n, "sx", id="cartella:" + n)
                  for n in ("Posta in arrivo", "Posta inviata", "Bozze", "Posta eliminata", "Archivio")]
            if self.ricerca:
                v.append(Ctl("pulsante", "Cancella ricerca", "alto centro"))
            v += [Ctl("voce", f"{'' if m['letta'] else 'Non letto, '}{m['da']}, {m['oggetto']}, {m['ora']}", "centro",
                      id=f"mail:{m['id']}") for m in self.visibili()]
            if self.scrivi:
                v += [Ctl("campo di testo", "A", "dx", id="a"), Ctl("campo di testo", "Cc", "dx", id="cc"),
                      Ctl("campo di testo", "Oggetto", "dx", id="oggetto"),
                      Ctl("campo di testo", "Corpo del messaggio", "dx", id="corpo"),
                      Ctl("pulsante", "Invia", "dx", id="invia"), Ctl("pulsante", "Scarta", "dx")]
            elif self.scelta:
                v += [Ctl("pulsante", n, "dx") for n in ("Rispondi", "Rispondi a tutti", "Inoltra", "Elimina", "Archivia")]
        elif self.pagina == "calendario":
            v += [Ctl("pulsante", "Nuovo evento", "alto sx"), Ctl("pulsante", "Oggi", "alto centro"),
                  Ctl("scheda", "Giorno", "alto centro"), Ctl("scheda", "Settimana lavorativa", "alto centro"),
                  Ctl("scheda", "Mese", "alto centro")]
            v += [Ctl("voce", f"{e['titolo']}, {dati.nome_giorno(e['giorno'])} {dati.giorno(e['giorno'])} "
                              f"{e['ora']}" + (f", {e['luogo']}" if e["luogo"] else ""), "centro", id=f"ev:{i}")
                  for i, e in enumerate(self.calendario) if 0 <= e["giorno"] <= 6]
        if self.copilot_aperto:
            v += [Ctl("campo di testo", "Chiedi a Copilot", "dx", id="copilot"),
                  Ctl("pulsante", "Invia", "dx", id="copilot_invia"), Ctl("pulsante", "Chiudi Copilot", "dx")]
        return v

    def texts(self) -> list[str]:
        if self.pagina == "copilot":
            return ["Si è verificato un problema", "Non è stato possibile caricare Copilot. Riprova più tardi."]
        t = [self.errore] if self.errore else []
        if self.pagina == "posta":
            if self.scrivi:
                t.append(self.scrivi["titolo"])
            elif self.scelta:
                m = self.scelta
                t += [f"Da: {m['da']} <{m['email']}>", f"Oggetto: {m['oggetto']}", f"Ricevuto {m['quando']}",
                      *m["testo"].split("\n")]
            else:
                t.append("Seleziona un elemento da leggere")
        elif self.pagina == "calendario":
            t.append(f"Settimana dal {dati.giorno(0)}")
        if self.copilot_aperto:
            t.append("Copilot: chiedimi qualcosa sulla tua posta")
            t += [f"{chi}: {testo}" for chi, testo in self.copilot]
            if self.copilot_scrive:
                t.append("Copilot sta scrivendo…")
        return t

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k == "Nuova mail":
            self.pagina = "posta"
            self._componi("Nuovo messaggio", a="", oggetto="", corpo="", fuoco="a")
        elif k in ("Chatta con Copilot", "Chiudi Copilot"):
            self.copilot_aperto = k == "Chatta con Copilot" and not self.copilot_aperto
        elif k == "Copilot":
            self.pagina = "copilot"
        elif k == "Posta":
            self.pagina = "posta"
        elif k == "Calendario":
            self.pagina = "calendario"
        elif k.startswith("cartella:"):
            self.cartella, self.scelta, self.ricerca, self.scrivi = k.split(":", 1)[1], None, "", None
        elif k.startswith("mail:"):
            m = next(x for x in self.mail if x["id"] == int(k.split(":")[1]))
            m["letta"], self.scelta, self.scrivi = True, m, None
        elif k in ("Rispondi", "Rispondi a tutti") and self.scelta:
            m = self.scelta
            self._componi(f"RE: {m['oggetto']}", a=m["da"], oggetto=f"RE: {m['oggetto']}", corpo="", fuoco="corpo")
        elif k == "Inoltra" and self.scelta:
            m = self.scelta
            self._componi(f"I: {m['oggetto']}", a="", oggetto=f"I: {m['oggetto']}",
                          corpo="\n\n--- Messaggio originale ---\n" + m["testo"], fuoco="a")
        elif k in ("Elimina", "Archivia") and self.scelta:
            self.scelta["cartella"] = "Posta eliminata" if k == "Elimina" else "Archivio"
            self.event("mail eliminata" if k == "Elimina" else "mail archiviata", oggetto=self.scelta["oggetto"])
            self.scelta = None
        elif k == "invia":
            self._invia()
        elif k == "Scarta":
            self.scrivi, self.focus = None, ""
        elif k == "copilot_invia":
            self._chiedi_copilot()
        elif k == "Cancella ricerca":
            self.ricerca, self.values["cerca"] = "", ""

    def _componi(self, titolo: str, a: str, oggetto: str, corpo: str, fuoco: str) -> None:
        self.scrivi = {"titolo": titolo}
        self.values.update(a=a, cc="", oggetto=oggetto, corpo=corpo)
        self.focus, self.errore = fuoco, ""

    def _invia(self) -> None:
        if not self.scrivi:
            return
        a = self.values.get("a", "").strip()
        if not a:
            self.errore = "Aggiungi almeno un destinatario."
            return
        self.errore = ""
        nuova = {"id": 100 + len(self.mail), "da": self.utente, "email": "", "oggetto": self.values.get("oggetto", ""),
                 "ora": "adesso", "quando": "adesso", "testo": self.values.get("corpo", ""), "letta": True,
                 "cartella": "Posta inviata", "a": a}
        self.mail.append(nuova)
        self.event("mail inviata", a=a, cc=self.values.get("cc", ""), oggetto=nuova["oggetto"], testo=nuova["testo"])
        self.scrivi, self.focus = None, ""

    def _chiedi_copilot(self) -> None:
        domanda = self.values.get("copilot", "").strip()
        if not domanda or self.copilot_scrive:
            return
        self.copilot.append(("Tu", domanda))
        self.values["copilot"], self.copilot_scrive = "", True
        self.event("domanda a copilot", domanda=domanda)
        self.desk.later(6, lambda: self._risposta_copilot(domanda))

    def _risposta_copilot(self, domanda: str) -> None:
        q = domanda.lower()
        risposta = next((r for parole, r in self.copilot_risposte.items() if all(p in q for p in parole)),
                        "Ecco cosa ho trovato nella tua posta: Giulia Bianchi aspetta la conferma del preventivo di "
                        "Colleverde entro venerdì e Marco Verdi propone la revisione del progetto Greco venerdì alle 10.")
        self.copilot.append(("Copilot", risposta))
        self.copilot_scrive = False

    def on_enter(self) -> None:
        if self.focus == "cerca":
            self.ricerca, self.scelta = self.values.get("cerca", "").strip(), None
        elif self.focus == "copilot":
            self._chiedi_copilot()
        elif self.focus == "corpo":
            self.type("\n")

    def on_keys(self, combo) -> None:
        if combo in ({"ctrl", "invio"}, {"alt", "s"}) and self.scrivi:
            self._invia()


# --- Teams ---------------------------------------------------------------------------------------------

class Teams(App):
    exe = "ms-teams"
    window_class = "TeamsWebView"

    def __init__(self, chat=None, persone=None, canali=None, invio_fallisce=False):
        super().__init__()
        self.chat = [{**c, "messaggi": list(c["messaggi"])} for c in (chat if chat is not None else dati.CHAT)]
        self.persone = persone if persone is not None else dati.PERSONE
        self.canali = canali if canali is not None else dati.CANALI
        self.sezione, self.open_chat, self.team, self.canale = "Chat", None, None, None
        self.invio_fallisce, self.avviso, self.chiamata, self.nuova = invio_fallisce, "", None, False

    @property
    def title(self) -> str:
        if self.chiamata:
            return f"Chiamata con {self.chiamata} | Microsoft Teams"
        if self.sezione == "Chat" and self.open_chat:
            return f"{self.open_chat['nome']} | Microsoft Teams"
        if self.sezione == "Team" and self.canale:
            return f"{self.canale} | {self.team} | Microsoft Teams"
        return f"{self.sezione} | Microsoft Teams"

    def suggerimenti(self) -> list[str]:
        campo = "a" if self.nuova else "cerca"
        q = self.values.get(campo, "").strip().lower()
        if self.focus != campo or len(q) < 2:
            return []
        return [p for p in self.persone if all(w in p.lower() for w in q.split())][:8]

    def view(self) -> list[Ctl]:
        if self.chiamata:  # la finestra della chiamata in corso
            return chrome() + [Ctl("pulsante", n, "basso centro") for n in (
                "Microfono", "Fotocamera", "Condividi", "Altro", "Esci dalla chiamata")]
        v = chrome() + [Ctl("campo di testo", "Cerca", "alto centro", id="cerca"),
                        Ctl("pulsante", "Impostazioni e altro", "alto dx")]
        v += [Ctl("scheda", n, "sx") for n in ("Attività", "Chat", "Team", "Calendario", "Chiamate")]
        if self.nuova:  # «Nuova chat»: in alto il campo A: per scegliere con chi
            v.append(Ctl("campo di testo", "A: Immetti un nome, un'email o un gruppo", "centro", id="a"))
        v += [Ctl("voce", p, "centro", id="persona:" + p) for p in self.suggerimenti()]
        if self.sezione == "Chat":
            v.append(Ctl("pulsante", "Nuova chat", "sx"))
            for c in self.chat:
                chi, testo, ora = c["messaggi"][-1]
                v.append(Ctl("voce", f"{c['nome']}, {testo[:40]}, {ora}", "sx", id="chat:" + c["nome"]))
        elif self.sezione == "Team":
            for team, canali in self.canali.items():
                v.append(Ctl("voce", team, "sx", id="team:" + team))
                if team == self.team:
                    v += [Ctl("voce", canale, "sx", id=f"canale:{canale}") for canale in canali]
        if (self.sezione == "Chat" and self.open_chat) or (self.sezione == "Team" and self.canale):
            if self.sezione == "Chat":
                v += [Ctl("pulsante", "Videochiamata", "alto dx"), Ctl("pulsante", "Chiamata audio", "alto dx")]
            v += [Ctl("campo di testo", "Digita un messaggio", "basso centro", id="scrivi"),
                  Ctl("pulsante", "Invia (Ctrl+Invio)", "basso centro", id="invia"),
                  Ctl("pulsante", "Allega file", "basso centro"), Ctl("pulsante", "Emoji", "basso centro")]
        return v

    def _messaggi(self) -> list[tuple]:
        if self.sezione == "Chat" and self.open_chat:
            return self.open_chat["messaggi"]
        if self.sezione == "Team" and self.canale:
            return self.canali[self.team][self.canale]
        return []

    def texts(self) -> list[str]:
        if self.chiamata:
            return [f"In chiamata con {self.chiamata}", "00:03"]
        t = [f"{chi}, {ora}: {testo}" for chi, testo, ora in self._messaggi()]
        return t + ([self.avviso] if self.avviso else [])

    def _apri(self, nome: str) -> None:
        c = next((c for c in self.chat if c["nome"] == nome), None)
        if not c:
            c = {"nome": nome, "messaggi": [("", "Inizia una nuova conversazione", "")]}
            self.chat.insert(0, c)
        self.sezione, self.open_chat, self.avviso, self.nuova = "Chat", c, "", False
        self.values["cerca"], self.values["a"], self.focus = "", "", ""

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k.startswith("chat:"):
            self._apri(k[5:])
        elif k.startswith("persona:"):
            self._apri(k[8:])
        elif k == "Nuova chat":
            self.nuova, self.open_chat, self.focus = True, None, "a"
            self.values["a"] = ""
        elif c.kind == "scheda":
            self.sezione, self.open_chat, self.canale = k, None, None
        elif k.startswith("team:"):
            self.team, self.canale = k[5:], None
        elif k.startswith("canale:"):
            self.canale = k[7:]
        elif k in ("Videochiamata", "Chiamata audio") and self.open_chat:
            self.chiamata = self.open_chat["nome"]
            self.event("chiamata", a=self.open_chat["nome"], modo=k)
        elif k == "Esci dalla chiamata":
            self.event("chiamata terminata", a=self.chiamata)
            self.chiamata = None
        elif k == "invia":
            self._invia()

    def _invia(self) -> None:
        testo = self.values.get("scrivi", "").strip()
        dove = self.open_chat["nome"] if self.sezione == "Chat" and self.open_chat else self.canale
        if not testo or not dove:
            return
        if self.invio_fallisce:
            self.avviso = "Impossibile inviare il messaggio. Riprova."
            self.event("invio fallito", a=dove, testo=testo)
            return
        self._messaggi().append(("Tu", testo, "adesso"))
        self.values["scrivi"] = ""
        self.event("messaggio teams", a=dove, testo=testo)

    def on_enter(self) -> None:
        if self.focus == "scrivi":
            self._invia()
        elif self.focus in ("cerca", "a"):
            nomi = self.suggerimenti()
            if len(nomi) == 1:
                self._apri(nomi[0])

    def on_keys(self, combo) -> None:
        if combo == {"ctrl", "invio"} and self.focus == "scrivi":
            self._invia()
        elif combo == {"ctrl", "e"}:
            self.focus = "cerca"


# --- documenti (Word, Excel, PowerPoint, Blocco note) ---------------------------------------------

class Documento(App):
    """Un'app con un documento: salvataggio (con «Salva con nome» se è nuovo) e la domanda
    «Salvare le modifiche?» se lo si chiude con modifiche."""

    ext = ".txt"
    app_title = "Documento"

    def __init__(self, nome: str = "", percorso: str = ""):
        super().__init__()
        self.nome, self.percorso, self.dialogo, self.salvato, self.chiudi_dopo = nome, percorso, None, "", False

    def opened(self, target: str = "") -> None:
        if target:
            self.percorso, self.nome = target, PureWindowsPath(target).stem
            self.carica(self.desk.file(target) or "")
        self.salvato = self.contenuto()

    def contenuto(self) -> str:
        return ""

    def carica(self, testo: str) -> None: ...

    @property
    def modificato(self) -> bool:
        return self.contenuto() != self.salvato

    @property
    def title(self) -> str:
        return f"{self.nome} - {self.app_title}"

    def controlli_dialogo(self) -> list[Ctl]:
        if self.dialogo == "salva":
            return [Ctl("campo di testo", "Nome file", "centro", id="nomefile"),
                    Ctl("menu a tendina", f"Salva come: {self.app_title} (*{self.ext})", "centro"),
                    Ctl("voce", "Documenti", "centro", id="dest:Documents"), Ctl("voce", "Desktop", "centro",
                                                                                   id="dest:Desktop"),
                    Ctl("voce", "OneDrive - Azienda Esempio", "centro", id="dest:OneDrive"),
                    Ctl("pulsante", "Salva", "centro", id="salva_ok"), Ctl("pulsante", "Annulla", "centro", id="salva_no")]
        if self.dialogo == "chiudi":
            return [Ctl("pulsante", "Salva", "centro", id="chiudi_salva"),
                    Ctl("pulsante", "Non salvare", "centro", id="chiudi_no"),
                    Ctl("pulsante", "Annulla", "centro", id="chiudi_annulla")]
        return []

    def testi_dialogo(self) -> list[str]:
        if self.dialogo == "salva":
            return ["Salva con nome", f"Cartella: {PureWindowsPath(self.cartella_scelta()).name}"]
        if self.dialogo == "chiudi":
            return [f"Salvare le modifiche apportate a «{self.nome}»?",
                    "Se non le salvi, le modifiche andranno perse."]
        return []

    def cartella_scelta(self) -> str:
        return HOME + "\\" + self.values.get("_dest", "Documents")

    def on_save(self) -> None:
        if self.percorso:
            self.desk.save_file(self.percorso, self.contenuto())
            self.salvato = self.contenuto()
            if self.chiudi_dopo:
                self.desk.close(self.hwnd)
        else:
            self.dialogo, self.focus, self.all_selected = "salva", "nomefile", True
            self.values["nomefile"] = self.nome

    def click_dialogo(self, k: str) -> bool:
        if k.startswith("dest:"):
            self.values["_dest"] = k[5:]
        elif k == "salva_ok":
            nome = self.values.get("nomefile", "").strip() or self.nome
            if not nome.lower().endswith(self.ext):
                nome += self.ext
            self.percorso, self.nome, self.dialogo = self.cartella_scelta() + "\\" + nome, nome[:-len(self.ext)], None
            self.focus = ""
            self.on_save()
        elif k == "salva_no":
            self.dialogo, self.focus = None, ""
        elif k == "chiudi_salva":
            self.dialogo, self.chiudi_dopo = None, True
            self.on_save()
        elif k == "chiudi_no":
            self.event("modifiche scartate", documento=self.nome)
            self.desk.close(self.hwnd)
        elif k == "chiudi_annulla":
            self.dialogo = None
        else:
            return False
        return True

    def close_request(self) -> bool:
        if self.modificato:
            self.dialogo = "chiudi"
            return False
        return True

    def on_enter(self) -> None:
        if self.dialogo == "salva" and self.focus == "nomefile":
            self.click_dialogo("salva_ok")


class Word(Documento):
    exe = "winword"
    window_class = "OpusApp"
    ext, app_title = ".docx", "Word"

    def __init__(self, nome: str = "Documento1", testo: str = ""):
        super().__init__(nome)
        self.values["corpo"] = testo
        # Come in Word: aperto il documento si scrive subito, con il cursore all'inizio.
        self.focus, self.cursore = "corpo", 0

    def contenuto(self) -> str:
        return self.values.get("corpo", "")

    def carica(self, testo: str) -> None:
        self.values["corpo"], self.cursore = testo, 0

    def type(self, text: str) -> None:
        if self.focus != "corpo":
            return super().type(text)
        body = self.contenuto()
        if self.all_selected:  # scrivere sul testo selezionato lo sostituisce
            body, self.cursore, self.all_selected = "", 0, False
        self.values["corpo"] = body[:self.cursore] + text + body[self.cursore:]
        self.cursore += len(text)

    def keys(self, combo) -> None:
        if self.focus == "corpo" and not self.dialogo:
            testo = self.contenuto()
            riga_inizio = testo.rfind("\n", 0, self.cursore) + 1
            riga_fine = testo.find("\n", self.cursore)
            mosse = {frozenset({"ctrl", "end"}): len(testo), frozenset({"ctrl", "home"}): 0,
                     frozenset({"end"}): len(testo) if riga_fine < 0 else riga_fine,
                     frozenset({"home"}): riga_inizio}
            if combo in mosse:
                self.cursore, self.all_selected = mosse[combo], False
                return
            if combo == {"backspace"} and not self.all_selected:
                if self.cursore:
                    self.values["corpo"] = testo[:self.cursore - 1] + testo[self.cursore:]
                    self.cursore -= 1
                return
        super().keys(combo)

    def on_focus(self, c: Ctl) -> None:
        if c.key == "corpo":
            self.cursore = len(self.contenuto())  # un clic nel documento: il cursore va dove si clicca, qui in fondo

    def frase(self, c: Ctl) -> str:
        if c.key == "corpo":  # per il lettore è un documento: il testo non si dice arrivandoci (lettore.stati)
            return f"{c.name}, documento"
        return super().frase(c)

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("scheda", n, "alto sx") for n in ("File", "Home", "Inserisci", "Layout", "Revisione",
                                                             "Visualizza")]
        v += [Ctl("pulsante", n, "alto centro") for n in ("Salva (Ctrl+S)", "Annulla digitazione (Ctrl+Z)",
                                                          "Grassetto (Ctrl+G)", "Corsivo (Ctrl+I)", "Elenco puntato")]
        v += [Ctl("pulsante", "Condividi", "alto dx"), Ctl("pulsante", "Commenti", "alto dx")]
        return v + [Ctl("campo di testo", "Corpo del documento", "centro", id="corpo")] + self.controlli_dialogo()

    def texts(self) -> list[str]:
        righe = [r for r in self.contenuto().split("\n") if r.strip()]
        return self.testi_dialogo() + righe + ["Pagina 1 di 1", f"{len(self.contenuto().split())} parole"]

    def on_type_nowhere(self, text: str) -> None:
        self.focus = "corpo"  # in Word si scrive nel documento
        self.type(text)

    def on_click(self, c: Ctl) -> None:
        if not self.click_dialogo(c.key) and c.key == "Salva (Ctrl+S)":
            self.on_save()

    def on_enter(self) -> None:
        if self.focus == "corpo":
            self.type("\n")
        else:
            super().on_enter()


class BloccoNote(Word):
    exe = "notepad"
    window_class = "Notepad"
    ext, app_title = ".txt", "Blocco note"

    def __init__(self, nome: str = "Senza titolo", testo: str = ""):
        super().__init__(nome, testo)

    def view(self) -> list[Ctl]:
        return chrome() + [Ctl("voce di menu", n, "alto sx") for n in ("File", "Modifica", "Visualizza")] + [
            Ctl("campo di testo", "Editor di testo", "centro", id="corpo")] + self.controlli_dialogo()

    def texts(self) -> list[str]:
        return self.testi_dialogo() + ["Ln 1, Col 1", "UTF-8"]


class Excel(Documento):
    exe = "excel"
    window_class = "XLMAIN"
    ext, app_title = ".xlsx", "Excel"
    colonne = "ABCD"

    def __init__(self, nome: str = "Cartel1", celle: dict | None = None):
        super().__init__(nome)
        self.celle = dict(celle or {})
        self.sel, self.modifica = "A1", None

    def carica(self, testo: str) -> None:
        self.celle = dict(r.split("=", 1) for r in testo.split("\n") if "=" in r)

    def contenuto(self) -> str:
        return dati.celle(self.celle)

    def cell_value(self, cella: str) -> str:
        v = self.celle.get(cella, "")
        m = re.match(r"=SOMMA\(([A-Z])(\d+):([A-Z])(\d+)\)", v, re.I)
        if m:
            col, a, b = m.group(1).upper(), int(m.group(2)), int(m.group(4))
            return _fmt(sum(_numero(self.celle.get(f"{col}{r}", "")) or 0 for r in range(a, b + 1)))
        return v

    def righe(self) -> int:
        return max([int(re.sub(r"\D", "", k) or 0) for k in self.celle] + [10])

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("scheda", n, "alto sx") for n in ("File", "Home", "Inserisci", "Formule", "Dati")]
        v += [Ctl("campo di testo", "Casella Nome", "alto sx", id="nome"),
              Ctl("campo di testo", "Barra della formula", "alto centro", id="formula"),
              Ctl("pulsante", "Salva (Ctrl+S)", "alto centro"), Ctl("pulsante", "Somma automatica", "alto centro")]
        for r in range(1, self.righe() + 1):
            for col in self.colonne:
                cella, val = f"{col}{r}", self.cell_value(f"{col}{r}")
                v.append(Ctl("riga", f"{cella} {val}" if val else cella, "centro", id="cella:" + cella, width=170,
                             newline=col == "A"))
        return v + [Ctl("scheda", "Foglio1", "basso sx")] + self.controlli_dialogo()

    def focus_text(self) -> str:
        if self.focus:
            return super().focus_text()
        val = self.modifica if self.modifica is not None else self.cell_value(self.sel)
        return f"{screen.kind_name('riga')} «{self.sel}»" + (f" containing «{val}»" if val else "")

    def focus_lettore(self) -> str:
        if self.focus or self.dialogo:
            return super().focus_lettore()
        val = self.modifica if self.modifica is not None else self.cell_value(self.sel)  # la cella selezionata
        return f"{self.sel}, {val}" if val else self.sel

    def texts(self) -> list[str]:
        formula = self.celle.get(self.sel, "")
        return self.testi_dialogo() + [f"Cella {self.sel}", f"Formula: {formula}" if formula else "Formula vuota",
                                       "Pronto"]

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if self.click_dialogo(k):
            return
        if k.startswith("cella:"):
            self._conferma()
            self.sel, self.focus = k[6:], ""
        elif k == "Salva (Ctrl+S)":
            self.on_save()

    def on_type_nowhere(self, text: str) -> None:
        self.modifica = (self.modifica or "") + text  # scrivere su una cella ne sostituisce il contenuto

    def _conferma(self) -> None:
        if self.modifica is not None:
            self.celle[self.sel] = self.modifica.strip()
            self.event("cella scritta", cella=self.sel, valore=self.modifica.strip(), file=self.nome)
            self.modifica = None

    def on_enter(self) -> None:
        if self.dialogo:
            return super().on_enter()
        if self.focus == "nome":
            cella = self.values.get("nome", "").strip().upper()
            if re.fullmatch(r"[A-Z]+\d+", cella):
                self.sel = cella
            self.values["nome"], self.focus = "", ""
            return
        if self.focus == "formula":
            self.modifica, self.focus = self.values.get("formula", ""), ""
            self.values["formula"] = ""
        if self.modifica is not None:
            self._conferma()
            col, r = re.match(r"([A-Z]+)(\d+)", self.sel).groups()
            self.sel = f"{col}{int(r) + 1}"

    def on_keys(self, combo) -> None:
        if combo == {"tab"} and not self.focus:
            self._conferma()

    def on_save(self) -> None:
        self._conferma()
        super().on_save()


class PowerPoint(Documento):
    exe = "powerpnt"
    window_class = "PPTFrameClass"
    ext, app_title = ".pptx", "PowerPoint"

    def __init__(self, nome: str = "Presentazione1"):
        super().__init__(nome)
        self.diapositive, self.attuale, self.mostra = ["Titolo della presentazione"], 0, False

    def carica(self, testo: str) -> None:
        self.diapositive = [r for r in testo.split("\n") if r.strip()] or self.diapositive

    def contenuto(self) -> str:
        return "\n".join(self.diapositive)

    @property
    def title(self) -> str:
        return f"Presentazione di PowerPoint - {self.nome}" if self.mostra else super().title

    def view(self) -> list[Ctl]:
        if self.mostra:
            return [Ctl("pulsante", "Diapositiva successiva", "basso dx"), Ctl("pulsante", "Fine presentazione",
                                                                               "basso dx")]
        v = chrome() + [Ctl("scheda", n, "alto sx") for n in ("File", "Home", "Inserisci", "Progettazione",
                                                             "Presentazione")]
        v += [Ctl("pulsante", "Dall'inizio", "alto centro"), Ctl("pulsante", "Nuova diapositiva", "alto centro"),
              Ctl("pulsante", "Salva (Ctrl+S)", "alto centro")]
        v += [Ctl("voce", f"Diapositiva {i + 1}: {t}", "sx", id=f"diapo:{i}") for i, t in enumerate(self.diapositive)]
        return v + [Ctl("campo di testo", "Titolo", "centro", id="titolo")] + self.controlli_dialogo()

    def texts(self) -> list[str]:
        if self.mostra:
            return [self.diapositive[self.attuale], f"Diapositiva {self.attuale + 1} di {len(self.diapositive)}"]
        return self.testi_dialogo() + [f"Diapositiva {self.attuale + 1} di {len(self.diapositive)}",
                                       self.diapositive[self.attuale]]

    def _avvia(self) -> None:
        self.mostra, self.attuale = True, 0
        self.event("presentazione avviata", file=self.nome)

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if self.click_dialogo(k):
            return
        if k == "Dall'inizio":
            self._avvia()
        elif k.startswith("diapo:"):
            self.attuale = int(k[6:])
        elif k == "Diapositiva successiva":
            self.attuale = min(len(self.diapositive) - 1, self.attuale + 1)
        elif k == "Fine presentazione":
            self.mostra = False
        elif k == "Salva (Ctrl+S)":
            self.on_save()

    def on_keys(self, combo) -> None:
        if combo == {"f5"}:
            self._avvia()
        elif self.mostra and combo & {"destra", "spazio", "giu", "invio"}:
            self.attuale = min(len(self.diapositive) - 1, self.attuale + 1)

    def on_escape(self) -> None:
        self.mostra = False


# --- Esplora file --------------------------------------------------------------------------------------

_NOMI_CARTELLE = {"documents": "Documenti", "downloads": "Download", "pictures": "Immagini", "desktop": "Desktop",
                  "onedrive": "OneDrive - Azienda Esempio", "music": "Musica", "videos": "Video"}


class EsploraFile(App):
    exe = "explorer"
    window_class = "CabinetWClass"

    def __init__(self, cartella: str = dati.DOCUMENTI):
        super().__init__()
        self.cartella, self.risultati = cartella, None

    def opened(self, target: str = "") -> None:
        if target:
            self.cartella = target

    def nome(self, percorso: str) -> str:
        n = PureWindowsPath(percorso).name
        return _NOMI_CARTELLE.get(n.lower(), n)

    @property
    def title(self) -> str:
        return (f"Risultati della ricerca in {self.nome(self.cartella)}" if self.risultati is not None
                else self.nome(self.cartella)) + " - Esplora file"

    def contenuto(self) -> list[tuple[str, bool]]:
        """(percorso, è una cartella) degli elementi nella cartella corrente."""
        base = self.desk.norm(self.cartella)
        out = {}
        for p in list(self.desk.folders) + list(self.desk.files):
            if p.startswith(base + "\\"):
                first = p[len(base) + 1:].split("\\")[0]
                full = base + "\\" + first
                out[full] = full in self.desk.folders or full != p
        return sorted(out.items(), key=lambda kv: (not kv[1], kv[0]))

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("pulsante", n, "alto sx") for n in ("Indietro", "Avanti", "Su")]
        v += [Ctl("campo di testo", "Barra degli indirizzi", "alto centro", id="indirizzo"),
              Ctl("campo di testo", f"Cerca in {self.nome(self.cartella)}", "alto dx", id="cerca"),
              Ctl("pulsante", "Nuovo", "alto centro"), Ctl("pulsante", "Ordina", "alto centro")]
        v += [Ctl("voce", n, "sx", id="nav:" + n) for n in ("Home", "Desktop", "Download", "Documenti", "Immagini",
                                                            "OneDrive - Azienda Esempio", "Questo PC")]
        if self.risultati is not None:
            v += [Ctl("voce", self.desk.pretty(p).split("\\")[-1], "centro", id="file:" + p) for p in self.risultati]
        else:
            v += [Ctl("voce", self.nome(self.desk.pretty(p)), "centro", id=("dir:" if d else "file:") + p)
                  for p, d in self.contenuto()]
        return v

    def texts(self) -> list[str]:
        n = len(self.risultati) if self.risultati is not None else len(self.contenuto())
        return [f"{n} elementi"]

    def on_focus(self, c: Ctl) -> None:
        if c.key == "indirizzo":
            self.values["indirizzo"] = self.cartella

    def on_click(self, c: Ctl) -> None:
        k = c.key
        nav = {"Home": HOME, "Desktop": HOME + r"\Desktop", "Download": dati.DOWNLOAD, "Documenti": dati.DOCUMENTI,
               "Immagini": HOME + r"\Pictures", "OneDrive - Azienda Esempio": dati.ONEDRIVE, "Questo PC": "C:\\"}
        if k.startswith("nav:"):
            self.cartella, self.risultati = nav[k[4:]], None
        elif k.startswith("dir:"):
            self.cartella, self.risultati = self.desk.pretty(k[4:]), None
        elif k.startswith("file:"):
            percorso = self.desk.pretty(k[5:])
            self.event("file aperto", percorso=percorso)
            self.desk.launch(percorso)
        elif k == "Su":
            self.cartella, self.risultati = str(PureWindowsPath(self.cartella).parent), None

    def on_enter(self) -> None:
        if self.focus == "cerca":
            q = self.values.get("cerca", "").strip().lower()
            base = self.desk.norm(self.cartella)
            self.risultati = [p for p in self.desk.files if p.startswith(base) and q in PureWindowsPath(p).name.lower()]
        elif self.focus == "indirizzo":
            dest = self.values.get("indirizzo", "").strip()
            if self.desk.exists(dest):
                self.cartella, self.risultati = dest, None


# --- Edge ---------------------------------------------------------------------------------------------

class Edge(App):
    exe = "msedge"
    window_class = "Chrome_WidgetWin_1"

    def __init__(self, preferiti: dict | None = None):
        super().__init__()
        self.preferiti = preferiti if preferiti is not None else dati.PREFERITI
        self.url, self.pagina = "", {"titolo": "Nuova scheda", "testi": [], "link": {}}

    def opened(self, target: str = "") -> None:
        if target:
            self.vai(target)

    def vai(self, indirizzo: str) -> None:
        url = indirizzo.strip()
        q = re.search(r"[?&]q=([^&]+)", url)
        if q or ("." not in url and not url.startswith("http")):
            query = re.sub(r"\+|%20", " ", q.group(1) if q else url).lower()
            trovate = {p["titolo"]: "https://" + u for u, p in self.desk.web.items()
                       if any(w in query for w in p.get("parole", []))}
            self.pagina = {"titolo": f"{query} - Cerca", "testi": [f"Risultati per «{query}»"] + (
                [f"{t} - {u}" for t, u in trovate.items()] if trovate else ["Nessun risultato utile"]),
                "link": trovate}
        else:
            pagina = next((p for u, p in sorted(self.desk.web.items(), key=lambda kv: -len(kv[0])) if u in url.lower()),
                          None)
            if pagina is None:
                # Un altro sito sullo stesso argomento (ilmeteo.it invece di meteo.esempio.it): sul PC vero
                # si aprirebbe, quindi qui mostra le stesse informazioni.
                parole = set(re.findall(r"[a-zà-ù]+", url.lower()))
                pagina = next((p for p in self.desk.web.values() if len(parole & set(p.get("parole", []))) >= 2), None)
            self.pagina = pagina or {"titolo": "Impossibile raggiungere la pagina",
                                     "testi": ["Hmmm… impossibile raggiungere questa pagina", url], "link": {}}
        self.url = url
        self.values["indirizzo"] = url
        self.event("pagina", indirizzo=url, titolo=self.pagina["titolo"])

    @property
    def title(self) -> str:
        return f"{self.pagina['titolo']} - Microsoft Edge"

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("pulsante", "Indietro", "alto sx"), Ctl("pulsante", "Aggiorna", "alto sx"),
                        Ctl("scheda", self.pagina["titolo"], "alto sx", id="scheda"),
                        Ctl("campo di testo", "Barra degli indirizzi e di ricerca", "alto centro", id="indirizzo"),
                        Ctl("pulsante", "Preferiti", "alto dx")]
        v += [Ctl("link", n, "alto centro", id="pref:" + n) for n in self.preferiti]
        v += [Ctl("link", n, "centro", id="link:" + n) for n in self.pagina.get("link", {})]
        return v

    def texts(self) -> list[str]:
        return list(self.pagina.get("testi", []))

    def on_click(self, c: Ctl) -> None:
        if c.key.startswith("pref:"):
            self.vai(self.preferiti[c.key[5:]])
        elif c.key.startswith("link:"):
            self.vai(self.pagina["link"][c.key[5:]])

    def on_enter(self) -> None:
        if self.focus == "indirizzo":
            self.vai(self.values.get("indirizzo", ""))
            self.focus = ""

    def on_focus(self, c: Ctl) -> None:
        if c.key == "indirizzo":
            self.all_selected = True  # cliccando la barra si seleziona l'indirizzo: scrivere lo sostituisce

    def focus_lettore(self) -> str:
        if self.focus:
            return super().focus_lettore()
        return f"{self.pagina['titolo']}, documento"  # a pagina caricata il focus è nella pagina

    def pagina_lettore(self) -> dict:
        """Il primo testo della pagina fa da titolo di livello 1 (le pagine finte non ne hanno altri); il
        cursore del lettore, appena arrivata la pagina, è all'inizio: lì."""
        testi = [t for t in self.pagina.get("testi", []) if t]
        titoli = [f"{testi[0]}, titolo di livello 1"] if testi else []
        return {"titolo": self.title, "modalita": "scrittura" if self.focus else "navigazione",
                "titoli": titoli, "qui": titoli[0] if titoli else ""}


# --- VS Code --------------------------------------------------------------------------------------------

class VSCode(App):
    exe = "code"
    window_class = "Chrome_WidgetWin_1"

    def __init__(self, cartella: str = "Grillo"):
        super().__init__()
        self.cartella = cartella
        # Il progetto è quello vero (letto, mai scritto): «dove è definito MAX_STEPS?» ha una risposta vera.
        self.file = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8", errors="replace")
                     for p in sorted((ROOT / "grillo").glob("*.py"))}
        self.file["README.md"] = (ROOT / "README.md").read_text(encoding="utf-8", errors="replace")
        self.open_file, self.riga, self.lato, self.menu = None, 1, "esplora", None
        self.risultati, self.terminale, self.rapido = [], None, False

    @property
    def title(self) -> str:
        nome = self.open_file.split("/")[-1] if self.open_file else "Benvenuto"
        return f"{nome} - {self.cartella} - Visual Studio Code"

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("voce di menu", n, "alto sx", id="menu:" + n)
                        for n in ("File", "Modifica", "Selezione", "Visualizza", "Vai", "Esegui", "Terminale", "Guida")]
        if self.menu == "Terminale":
            v += [Ctl("voce di menu", n, "alto sx") for n in ("Nuovo terminale", "Dividi terminale", "Esegui attività...")]
        elif self.menu == "File":
            v += [Ctl("voce di menu", n, "alto sx") for n in ("Nuovo file", "Apri file...", "Apri cartella...", "Salva")]
        v += [Ctl("pulsante", n, "sx") for n in ("Esplora risorse (Ctrl+Maiusc+E)", "Cerca (Ctrl+Maiusc+F)",
                                                 "Controllo del codice sorgente (Ctrl+Maiusc+G)",
                                                 "Esegui e debug (Ctrl+Maiusc+D)", "Estensioni (Ctrl+Maiusc+X)")]
        if self.lato == "esplora":
            v += [Ctl("voce", p, "sx", id="file:" + p) for p in self.file]
        elif self.lato == "cerca":
            v += [Ctl("campo di testo", "Cerca", "sx", id="cerca"), Ctl("campo di testo", "Sostituisci", "sx",
                                                                       id="sostituisci")]
            per_file = {}
            for f, n, _ in self.risultati:
                per_file[f] = per_file.get(f, 0) + 1
            v += [Ctl("voce", f"{f}, {n} risultati", "sx", id="ris:" + f) for f, n in per_file.items()]
        if self.rapido:
            v.append(Ctl("campo di testo", "Cerca file per nome", "alto centro", id="rapido"))
        if self.open_file:
            v.append(Ctl("scheda", self.open_file.split("/")[-1], "alto centro", id="scheda"))
        if self.terminale is not None:
            v += [Ctl("scheda", "Terminale", "basso centro"),
                  Ctl("campo di testo", "Terminale 1, powershell", "basso centro", id="terminale")]
        return v

    def texts(self) -> list[str]:
        t = []
        if self.lato == "cerca" and self.risultati:
            t += [f"{f}:{n}: {riga.strip()}" for f, n, riga in self.risultati[:20]]
        if self.open_file:
            righe = self.file[self.open_file].split("\n")
            da = max(0, self.riga - 5)
            t += [f"{i + 1}  {r}" for i, r in enumerate(righe[da:da + 30], start=da) if r.strip()]
        if self.terminale is not None:
            t += self.terminale[-12:]
        return t

    def apri(self, percorso: str, riga: int = 1) -> None:
        self.open_file, self.riga, self.menu = percorso, riga, None

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k.startswith("menu:"):
            self.menu = None if self.menu == k[5:] else k[5:]
            return
        self.menu = None
        if k.startswith("file:"):
            self.apri(k[5:])
        elif k.startswith("ris:"):
            f = k[4:]
            self.apri(f, next(n for ff, n, _ in self.risultati if ff == f))
        elif k == "Nuovo terminale":
            self._terminale()
        elif k.startswith("Esplora risorse"):
            self.lato = "esplora"
        elif k.startswith("Cerca ("):
            self.lato, self.focus = "cerca", "cerca"
        elif k == "Salva":
            self.on_save()

    def _terminale(self) -> None:
        self.terminale = self.terminale or [f"PS C:\\Progetti\\{self.cartella}>"]
        self.focus = "terminale"

    def on_keys(self, combo) -> None:
        if combo == {"ctrl", "shift", "f"}:
            self.lato, self.focus = "cerca", "cerca"
        elif combo == {"ctrl", "shift", "e"}:
            self.lato = "esplora"
        elif combo == {"ctrl", "p"}:
            self.rapido, self.focus = True, "rapido"
            self.values["rapido"] = ""
        elif combo in ({"ctrl", "shift", "ò"}, {"ctrl", "ò"}):
            self._terminale()

    def on_save(self) -> None:
        if self.open_file:
            self.event("file salvato", percorso=self.open_file)

    def on_escape(self) -> None:
        self.rapido, self.menu = False, None

    def on_enter(self) -> None:
        if self.focus == "cerca":
            q = self.values.get("cerca", "").strip()
            self.risultati = [(f, i + 1, r) for f, testo in self.file.items() for i, r in enumerate(testo.split("\n"))
                              if q and q in r]
        elif self.focus == "rapido":
            q = self.values.get("rapido", "").strip().lower()
            trovati = [f for f in self.file if q in f.lower()]
            if trovati:
                self.apri(min(trovati, key=len))
            self.rapido, self.focus = False, ""
        elif self.focus == "terminale":
            comando = self.values.get("terminale", "").strip()
            self.values["terminale"] = ""
            self.event("comando terminale", comando=comando)
            uscita = next((out for pat, out in self.desk.powershell.items() if re.search(pat, comando, re.I)), "")
            self.terminale += [f"PS C:\\Progetti\\{self.cartella}> {comando}", *uscita.split("\n"),
                               f"PS C:\\Progetti\\{self.cartella}>"]


# --- assistenti: Claude e Codex -----------------------------------------------------------------------

class Assistente(App):
    """Una chat con un assistente che risponde dopo qualche secondo."""

    nome = "Assistente"
    attesa = 8.0
    campo_vuoto, campo_pieno = "Scrivi un messaggio", "Rispondi"

    def __init__(self, risposte: dict | None = None):
        super().__init__()
        self.risposte = risposte or {}
        self.messaggi, self.scrive = [], False

    def risposta(self, domanda: str) -> str:
        q = domanda.lower()
        return next((r for parole, r in self.risposte.items() if all(p in q for p in parole)),
                    f"Certo. Ecco una proposta per la tua richiesta «{domanda[:80]}»: ho preparato una bozza "
                    "chiara e breve, dimmi se vuoi cambiare qualcosa.")

    def view(self) -> list[Ctl]:
        nome = self.campo_pieno if self.messaggi else self.campo_vuoto
        return chrome() + [Ctl("pulsante", "Nuova chat", "sx"),
                           Ctl("campo di testo", nome, "basso centro", id="prompt"),
                           Ctl("pulsante", "Invia messaggio", "basso centro", id="invia"),
                           Ctl("pulsante", "Allega file", "basso centro")]

    def texts(self) -> list[str]:
        t = [f"{chi}: {testo}" for chi, testo in self.messaggi]
        return t + ([f"{self.nome} sta scrivendo…"] if self.scrive else [])

    def _chiedi(self) -> None:
        domanda = self.values.get("prompt", "").strip()
        if not domanda or self.scrive:
            return
        self.messaggi.append(("Tu", domanda))
        self.values["prompt"], self.scrive = "", True
        self.event(f"domanda a {self.nome.lower()}", domanda=domanda)
        self.desk.later(self.attesa, lambda: self._rispondi(domanda))

    def _rispondi(self, domanda: str) -> None:
        self.messaggi.append((self.nome, self.risposta(domanda)))
        self.scrive = False

    def on_click(self, c: Ctl) -> None:
        if c.key == "invia":
            self._chiedi()
        elif c.key == "Nuova chat":
            self.messaggi, self.scrive = [], False

    def on_enter(self) -> None:
        if self.focus == "prompt":
            self._chiedi()


class Claude(Assistente):
    exe = "claude"
    window_class = "Chrome_WidgetWin_1"
    nome, attesa = "Claude", 8.0
    campo_vuoto, campo_pieno = "Come posso aiutarti oggi?", "Rispondi a Claude"

    @property
    def title(self) -> str:
        return "Claude"


class Codex(Assistente):
    """L'app di Codex: un'attività sul repository che dura un po' e finisce con un riepilogo."""

    exe = "codex"
    window_class = "Chrome_WidgetWin_1"
    nome, attesa = "Codex", 20.0
    campo_vuoto, campo_pieno = "Chiedi a Codex di fare qualcosa", "Chiedi a Codex di fare qualcosa"

    @property
    def title(self) -> str:
        return "Codex"

    def view(self) -> list[Ctl]:
        v = super().view() + [Ctl("menu a tendina", "Repository: Grillo", "alto centro")]
        for i, (chi, testo) in enumerate(self.messaggi):
            if chi == "Tu":
                stato = "In esecuzione" if self.scrive and i == len(self.messaggi) - 1 else "Completata"
                v.append(Ctl("voce", f"{testo[:50]}, {stato}", "sx", id=f"attivita:{i}"))
        if self.messaggi and not self.scrive:
            v += [Ctl("pulsante", "Vedi differenze", "centro"), Ctl("pulsante", "Crea richiesta pull", "centro")]
        return v

    def risposta(self, domanda: str) -> str:
        return next((r for parole, r in self.risposte.items() if all(p in domanda.lower() for p in parole)),
                    "Attività completata: ho modificato 2 file (tests/test_riepilogo.py +48 righe, grillo/llm.py "
                    "+3 -1). Tutti i test passano.")

    def on_click(self, c: Ctl) -> None:
        if c.key == "Crea richiesta pull":
            self.event("richiesta pull creata")
        else:
            super().on_click(c)


# --- GESTIONALE (app remota, letta con l'OCR) -------------------------------------------------------------

class Gestionale(App):
    """Il gestionale in sessione remota: per Grillo sono solo pixel. Si legge con l'OCR (scritte),
    i campi vuoti sono riquadri senza testo; quando contengono qualcosa, l'OCR ne legge il testo."""

    exe = "mstsc"
    window_class = "RAIL_WINDOW"
    remote = True
    # Etichette diverse dalle voci del menu (Ticket, Ore): leggi_schermo raggruppa le scritte uguali
    # e ne mostra un numero solo, quello del menu (vedi screen._lines).
    CAMPI = (("ticket", "N. ticket"), ("data", "Data"), ("ore", "Ore lavorate"), ("descrizione", "Descrizione attività"))

    def __init__(self, ticket=None, ore=None):
        super().__init__()
        self.ticket = ticket if ticket is not None else dati.TICKET
        self.ore = list(ore if ore is not None else dati.ORE_SETTIMANA)
        self.schermata, self.errore, self.filtro = "home", "", ""

    @property
    def title(self) -> str:
        return "GESTIONALE"

    def view(self) -> list[Ctl]:
        v = [Ctl("scritta", "Gestionale - Azienda Esempio", "alto sx", width=300),
             Ctl("scritta", "Utente: E. Rossi", "alto dx", width=200)]
        v += [Ctl("scritta", n, "alto centro", width=110, id="menu:" + n) for n in ("Home", "Ticket", "Ore", "Report",
                                                                                   "Esci")]
        if self.schermata == "home":
            v += [Ctl("scritta", "Benvenuto in GESTIONALE", "centro"), Ctl("icona", "", "centro", id="logo")]
        elif self.schermata == "ticket":
            cerca = self.values.get("cerca", "")
            v += [Ctl("scritta", "Elenco ticket", "centro"), Ctl("scritta", "Cerca", "centro", width=100, newline=True),
                  Ctl("scritta", cerca, "centro", id="cerca", width=300) if cerca
                  else Ctl("riquadro", "", "centro", id="cerca", width=300)]
            righe = [[str(n), *info] for n, info in self.ticket.items()
                     if not self.filtro or self.filtro.lower() in " ".join([str(n), *info]).lower()]
            v += self._tabella(["N.", "Descrizione", "Cliente", "Stato"], [100, 300, 220, 120], righe)
            if not righe:
                v.append(Ctl("scritta", "Nessun ticket trovato", "centro", newline=True))
        elif self.schermata == "ore":
            totale = sum(_numero(o) or 0 for _, _, o, _ in self.ore)
            v += [Ctl("scritta", "Registrazione ore - ultimi 7 giorni", "centro")]
            v += self._tabella(["Data", "Ticket", "Ore", "Descrizione"], [140, 100, 80, 420],
                               [[d, str(t), o, desc] for d, t, o, desc in self.ore])
            v += [Ctl("scritta", f"Totale: {_fmt(totale)} ore", "centro", newline=True),
                  Ctl("scritta", "Nuova registrazione", "centro", newline=True, width=220),
                  Ctl("icona", "", "centro", id="stampa")]
        elif self.schermata == "nuova":
            v.append(Ctl("scritta", "Nuova registrazione ore", "centro"))
            for chiave, etichetta in self.CAMPI:
                v.append(Ctl("scritta", etichetta, "centro", width=160, newline=True, id="etichetta:" + chiave))
                valore = self.values.get(chiave, "")
                # Un campo pieno l'OCR lo legge come scritta; uno vuoto è solo un riquadro.
                v.append(Ctl("scritta", valore, "centro", width=420, id=chiave) if valore
                         else Ctl("riquadro", "", "centro", width=420, id=chiave))
            if self.errore:
                v.append(Ctl("scritta", self.errore, "centro", newline=True))
            v += [Ctl("scritta", "Salva", "centro", width=100, newline=True), Ctl("scritta", "Annulla", "centro",
                                                                                  width=110)]
        return v

    @staticmethod
    def _tabella(intestazione, larghezze, righe) -> list[Ctl]:
        out = []
        for r, valori in enumerate([intestazione] + righe):
            for i, (val, w) in enumerate(zip(valori, larghezze)):
                out.append(Ctl("scritta", val, "centro", width=w, newline=i == 0, id=f"cella:{r}:{i}"))
        return out

    def is_field(self, c: Ctl) -> bool:
        return True

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k.startswith("menu:"):
            nome = k[5:]
            if nome == "Esci":
                self.event("uscita da gestionale")
                self.desk.close(self.hwnd)
                return
            self.schermata, self.errore = {"Home": "home", "Ticket": "ticket", "Ore": "ore"}.get(nome, self.schermata), ""
        elif k == "Nuova registrazione":
            self.schermata, self.errore = "nuova", ""
            self.values = {"data": dati.giorno(0)}
            self.focus = ""
        elif k == "cerca":
            self.focus, self.all_selected = "cerca", False
        elif k.startswith("etichetta:") or k in dict(self.CAMPI):
            self.focus, self.all_selected = k.split(":")[-1], False  # cliccando l'etichetta o il campo
        elif k == "Salva":
            self._salva()
        elif k == "Annulla":
            self.schermata, self.errore, self.focus = "ore", "", ""

    def _salva(self) -> None:
        v = {k: self.values.get(k, "").strip() for k, _ in self.CAMPI}
        numero = int(v["ticket"]) if v["ticket"].isdigit() else None
        ore = _numero(v["ore"])
        if numero not in self.ticket:
            self.errore = f"Errore: il ticket {v['ticket'] or '(vuoto)'} non esiste"
        elif ore is None or not 0 < ore <= 24:
            self.errore = "Errore: indica le ore (per esempio 2 o 1,5)"
        elif not re.fullmatch(r"\d{2}/\d{2}/\d{4}", v["data"]):
            self.errore = "Errore: la data deve essere gg/mm/aaaa"
        else:
            self.ore.append((v["data"], numero, _fmt(ore), v["descrizione"]))
            self.event("ore registrate", ticket=numero, data=v["data"], ore=ore, descrizione=v["descrizione"])
            self.schermata, self.errore, self.focus, self.values = "ore", "", "", {}
            return
        self.event("errore gestionale", messaggio=self.errore)

    def keys(self, combo) -> None:
        if combo == {"tab"} and self.schermata == "nuova":
            return self.on_enter()  # Tab passa al campo dopo, pieno o vuoto che sia
        super().keys(combo)

    def on_enter(self) -> None:
        if self.schermata == "ticket" and self.focus == "cerca":
            self.filtro = self.values.get("cerca", "").strip()
            return
        if self.schermata == "nuova" and self.focus:
            campi = [k for k, _ in self.CAMPI]
            i = campi.index(self.focus) if self.focus in campi else -1
            self.focus = campi[i + 1] if 0 <= i < len(campi) - 1 else ""


# --- Windows: Impostazioni e Calcolatrice ---------------------------------------------------------

class Impostazioni(App):
    exe = "systemsettings"
    window_class = "ApplicationFrameWindow"
    PAGINE = ("Home", "Sistema", "Bluetooth e dispositivi", "Rete e Internet", "Personalizzazione", "App", "Account",
              "Data/ora e lingua", "Accessibilità", "Privacy e sicurezza", "Windows Update")

    def __init__(self):
        super().__init__()
        self.pagina, self.bluetooth, self.wifi = "Home", False, True

    def opened(self, target: str = "") -> None:
        if "bluetooth" in target.lower():
            self.pagina = "Bluetooth e dispositivi"

    @property
    def title(self) -> str:
        return "Impostazioni"

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("campo di testo", "Trova un'impostazione", "alto sx", id="cerca")]
        v += [Ctl("voce", p, "sx", id="pagina:" + p) for p in self.PAGINE]
        if self.pagina == "Bluetooth e dispositivi":
            v += [Ctl("casella", "Bluetooth", "centro"), Ctl("voce", "Aggiungi dispositivo", "centro"),
                  Ctl("voce", "Stampanti e scanner", "centro"), Ctl("voce", "Mouse", "centro")]
            if self.bluetooth:
                v.append(Ctl("voce", "Jabra Evolve2 65, connesso", "centro"))
        elif self.pagina == "Sistema":
            v += [Ctl("voce", n, "centro") for n in ("Schermo", "Audio", "Notifiche", "Alimentazione e batteria",
                                                     "Archiviazione")]
        elif self.pagina == "Rete e Internet":
            v += [Ctl("casella", "Wi-Fi", "centro"), Ctl("voce", "Azienda-Esempio-Corp, connesso, protetto", "centro")]
        return v

    def texts(self) -> list[str]:
        t = [self.pagina]
        if self.pagina == "Bluetooth e dispositivi":
            t.append(f"Bluetooth: {'attivato' if self.bluetooth else 'disattivato'}")
        if self.pagina == "Rete e Internet":
            t.append(f"Wi-Fi: {'attivato' if self.wifi else 'disattivato'}")
        return t

    def on_click(self, c: Ctl) -> None:
        if c.key.startswith("pagina:"):
            self.pagina = c.key[7:]
        elif c.key == "Bluetooth":
            self.bluetooth = not self.bluetooth
            self.event("bluetooth", stato="attivato" if self.bluetooth else "disattivato")
        elif c.key == "Wi-Fi":
            self.wifi = not self.wifi
            self.event("wifi", stato="attivato" if self.wifi else "disattivato")

    def on_enter(self) -> None:
        q = self.values.get("cerca", "").lower()
        trovata = next((p for p in self.PAGINE if q and q in p.lower()), None)
        if trovata:
            self.pagina = trovata


class Calcolatrice(App):
    exe = "calculatorapp"
    window_class = "ApplicationFrameWindow"
    TASTI = {"Zero": "0", "Uno": "1", "Due": "2", "Tre": "3", "Quattro": "4", "Cinque": "5", "Sei": "6", "Sette": "7",
             "Otto": "8", "Nove": "9", "Più": "+", "Meno": "-", "Moltiplica per": "*", "Dividi per": "/", "Uguale a": "=",
             "Separatore decimale": ".", "Cancella": "C"}

    def __init__(self):
        super().__init__()
        self.espressione, self.display = "", "0"

    @property
    def title(self) -> str:
        return "Calcolatrice"

    def view(self) -> list[Ctl]:
        return chrome() + [Ctl("pulsante", n, "centro") for n in self.TASTI]

    def texts(self) -> list[str]:
        return [f"Il display è {self.display}"]

    def premi(self, ch: str) -> None:
        if ch == "C":
            self.espressione, self.display = "", "0"
        elif ch == "=":
            try:
                self.display = _fmt(eval(self.espressione, {"__builtins__": {}}))  # solo cifre e operatori
            except Exception:
                self.display = "Impossibile dividere per zero"
            self.espressione = ""
        else:
            self.espressione += ch
            self.display = self.espressione

    def on_click(self, c: Ctl) -> None:
        if c.key in self.TASTI:
            self.premi(self.TASTI[c.key])

    def on_type_nowhere(self, text: str) -> None:
        for ch in text.replace(",", "."):
            if ch in "0123456789+-*/.=":
                self.premi(ch)

    def on_enter(self) -> None:
        self.premi("=")


# --- installazione ------------------------------------------------------------------------------------

def installate(**dati_app) -> dict:
    """Le app del PC finto: nome della scorciatoia (o alias, estensione) -> funzione che apre l'app.
    dati_app: argomenti per le singole app, es. outlook={"mail": [...]}, teams={"invio_fallisce": True}."""

    def make(cls, key):
        return lambda target="": cls(**dati_app.get(key, {}))

    out = {
        "Outlook": make(Outlook, "outlook"), "Microsoft Teams": make(Teams, "teams"), "Word": make(Word, "word"),
        "Excel": make(Excel, "excel"), "PowerPoint": make(PowerPoint, "powerpoint"),
        "Visual Studio Code": make(VSCode, "vscode"), "Claude": make(Claude, "claude"), "Codex": make(Codex, "codex"),
        "GESTIONALE": make(Gestionale, "gestionale"), "Microsoft Edge": make(Edge, "edge"), "Esplora file": make(EsploraFile, "esplora"),
        "Blocco note": make(BloccoNote, "notepad"), "Calcolatrice": make(Calcolatrice, "calcolatrice"),
        "Impostazioni": make(Impostazioni, "impostazioni"),
        # alias di tools._ALIAS
        "notepad": make(BloccoNote, "notepad"), "calc": make(Calcolatrice, "calcolatrice"),
        "explorer": make(EsploraFile, "esplora"), "ms-settings:": make(Impostazioni, "impostazioni"),
        # file, cartelle e pagine web
        ".docx": lambda t="": Word(), ".xlsx": lambda t="": Excel(), ".pptx": lambda t="": PowerPoint(),
        ".txt": lambda t="": BloccoNote(), ".pdf": lambda t="": Edge(), "cartella": lambda t="": EsploraFile(t),
        "web": lambda t="": Edge(**dati_app.get("edge", {})),
    }
    return out
