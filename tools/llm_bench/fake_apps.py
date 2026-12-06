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

from . import data
from .fake_pc import HOME, App, Ctl

ROOT = Path(__file__).resolve().parents[2]


def chrome() -> list[Ctl]:
    """I pulsanti della barra del titolo, che UI Automation vede in ogni finestra."""
    return [Ctl("pulsante", "Riduci a icona", "alto dx", id="_min"), Ctl("pulsante", "Ingrandisci", "alto dx", id="_max"),
            Ctl("pulsante", "Chiudi", "alto dx", id="_close")]


def _spoken_number(text: str) -> float | None:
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

    def __init__(self, mail=None, calendar=None, copilot=None, user="Elena Rossi"):
        super().__init__()
        self.mail = [{**m, "letta": m.get("letta", False), "cartella": m.get("cartella", "Posta in arrivo")}
                     for m in (mail if mail is not None else data.MAIL)]
        self.calendar = calendar if calendar is not None else data.CALENDAR
        self.copilot_answers = copilot if copilot is not None else data.COPILOT
        self.user = user
        self.folder, self.page, self.choice, self.write = "Posta in arrivo", "posta", None, None
        self.copilot_open, self.copilot, self.copilot_writes = False, [], False
        self.search, self.error = "", ""

    @property
    def title(self) -> str:
        if self.page == "calendario":
            return f"Calendario - {self.user} - Outlook"
        if self.page == "copilot":
            return "Copilot - Outlook"
        return f"{self.folder} - {self.user} - Outlook"

    def visible(self) -> list[dict]:
        if self.search:
            q = self.search.lower()
            return [m for m in self.mail if q in f"{m['da']} {m['oggetto']} {m['testo']}".lower()]
        return [m for m in self.mail if m["cartella"] == self.folder]

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("pulsante", "Nuova mail", "alto sx"), Ctl("campo di testo", "Cerca", "alto centro", id="cerca"),
                        Ctl("pulsante", "Chatta con Copilot", "alto dx"), Ctl("pulsante", "Impostazioni", "alto dx")]
        v += [Ctl("pulsante", n, "sx") for n in ("Posta", "Calendario", "Copilot", "Persone")]  # barra delle app
        if self.page == "posta":
            v += [Ctl("voce", n, "sx", id="cartella:" + n)
                  for n in ("Posta in arrivo", "Posta inviata", "Bozze", "Posta eliminata", "Archivio")]
            if self.search:
                v.append(Ctl("pulsante", "Cancella ricerca", "alto centro"))
            v += [Ctl("voce", f"{'' if m['letta'] else 'Non letto, '}{m['da']}, {m['oggetto']}, {m['ora']}", "centro",
                      id=f"mail:{m['id']}") for m in self.visible()]
            if self.write:
                v += [Ctl("campo di testo", "A", "dx", id="a"), Ctl("campo di testo", "Cc", "dx", id="cc"),
                      Ctl("campo di testo", "Oggetto", "dx", id="oggetto"),
                      Ctl("campo di testo", "Corpo del messaggio", "dx", id="corpo"),
                      Ctl("pulsante", "Invia", "dx", id="invia"), Ctl("pulsante", "Scarta", "dx")]
            elif self.choice:
                v += [Ctl("pulsante", n, "dx") for n in ("Rispondi", "Rispondi a tutti", "Inoltra", "Elimina", "Archivia")]
        elif self.page == "calendario":
            v += [Ctl("pulsante", "Nuovo evento", "alto sx"), Ctl("pulsante", "Oggi", "alto centro"),
                  Ctl("scheda", "Giorno", "alto centro"), Ctl("scheda", "Settimana lavorativa", "alto centro"),
                  Ctl("scheda", "Mese", "alto centro")]
            v += [Ctl("voce", f"{e['titolo']}, {data.day_name(e['giorno'])} {data.day(e['giorno'])} "
                              f"{e['ora']}" + (f", {e['luogo']}" if e["luogo"] else ""), "centro", id=f"ev:{i}")
                  for i, e in enumerate(self.calendar) if 0 <= e["giorno"] <= 6]
        if self.copilot_open:
            v += [Ctl("campo di testo", "Chiedi a Copilot", "dx", id="copilot"),
                  Ctl("pulsante", "Invia", "dx", id="copilot_invia"), Ctl("pulsante", "Chiudi Copilot", "dx")]
        return v

    def texts(self) -> list[str]:
        if self.page == "copilot":
            return ["Si è verificato un problema", "Non è stato possibile caricare Copilot. Riprova più tardi."]
        t = [self.error] if self.error else []
        if self.page == "posta":
            if self.write:
                t.append(self.write["titolo"])
            elif self.choice:
                m = self.choice
                t += [f"Da: {m['da']} <{m['email']}>", f"Oggetto: {m['oggetto']}", f"Ricevuto {m['quando']}",
                      *m["testo"].split("\n")]
            else:
                t.append("Seleziona un elemento da leggere")
        elif self.page == "calendario":
            t.append(f"Settimana dal {data.day(0)}")
        if self.copilot_open:
            t.append("Copilot: chiedimi qualcosa sulla tua posta")
            t += [f"{who}: {text}" for who, text in self.copilot]
            if self.copilot_writes:
                t.append("Copilot sta scrivendo…")
        return t

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k == "Nuova mail":
            self.page = "posta"
            self._compose("Nuovo messaggio", a="", object="", body="", focus="a")
        elif k in ("Chatta con Copilot", "Chiudi Copilot"):
            self.copilot_open = k == "Chatta con Copilot" and not self.copilot_open
        elif k == "Copilot":
            self.page = "copilot"
        elif k == "Posta":
            self.page = "posta"
        elif k == "Calendario":
            self.page = "calendario"
        elif k.startswith("cartella:"):
            self.folder, self.choice, self.search, self.write = k.split(":", 1)[1], None, "", None
        elif k.startswith("mail:"):
            m = next(x for x in self.mail if x["id"] == int(k.split(":")[1]))
            m["letta"], self.choice, self.write = True, m, None
        elif k in ("Rispondi", "Rispondi a tutti") and self.choice:
            m = self.choice
            self._compose(f"RE: {m['oggetto']}", a=m["da"], object=f"RE: {m['oggetto']}", body="", focus="corpo")
        elif k == "Inoltra" and self.choice:
            m = self.choice
            self._compose(f"I: {m['oggetto']}", a="", object=f"I: {m['oggetto']}",
                          body="\n\n--- Messaggio originale ---\n" + m["testo"], focus="a")
        elif k in ("Elimina", "Archivia") and self.choice:
            self.choice["cartella"] = "Posta eliminata" if k == "Elimina" else "Archivio"
            self.event("mail eliminata" if k == "Elimina" else "mail archiviata", object=self.choice["oggetto"])
            self.choice = None
        elif k == "invia":
            self._send_input()
        elif k == "Scarta":
            self.write, self.focus = None, ""
        elif k == "copilot_invia":
            self._ask_copilot()
        elif k == "Cancella ricerca":
            self.search, self.values["cerca"] = "", ""

    def _compose(self, title: str, a: str, object: str, body: str, focus: str) -> None:
        self.write = {"titolo": title}
        self.values.update(a=a, cc="", object=object, body=body)
        self.focus, self.error = focus, ""

    def _send_input(self) -> None:
        if not self.write:
            return
        a = self.values.get("a", "").strip()
        if not a:
            self.error = "Aggiungi almeno un destinatario."
            return
        self.error = ""
        new_one = {"id": 100 + len(self.mail), "da": self.user, "email": "", "oggetto": self.values.get("oggetto", ""),
                 "ora": "adesso", "quando": "adesso", "testo": self.values.get("corpo", ""), "letta": True,
                 "cartella": "Posta inviata", "a": a}
        self.mail.append(new_one)
        self.event("mail inviata", a=a, cc=self.values.get("cc", ""), object=new_one["oggetto"], text=new_one["testo"])
        self.write, self.focus = None, ""

    def _ask_copilot(self) -> None:
        question = self.values.get("copilot", "").strip()
        if not question or self.copilot_writes:
            return
        self.copilot.append(("Tu", question))
        self.values["copilot"], self.copilot_writes = "", True
        self.event("domanda a copilot", question=question)
        self.desk.later(6, lambda: self._copilot_answer(question))

    def _copilot_answer(self, question: str) -> None:
        q = question.lower()
        answer = next((r for words, r in self.copilot_answers.items() if all(p in q for p in words)),
                        "Ecco cosa ho trovato nella tua posta: Giulia Bianchi aspetta la conferma del preventivo di "
                        "Colleverde entro venerdì e Marco Verdi propone la revisione del progetto Greco venerdì alle 10.")
        self.copilot.append(("Copilot", answer))
        self.copilot_writes = False

    def on_enter(self) -> None:
        if self.focus == "cerca":
            self.search, self.choice = self.values.get("cerca", "").strip(), None
        elif self.focus == "copilot":
            self._ask_copilot()
        elif self.focus == "corpo":
            self.type("\n")

    def on_keys(self, combo) -> None:
        if combo in ({"ctrl", "invio"}, {"alt", "s"}) and self.write:
            self._send_input()


# --- Teams ---------------------------------------------------------------------------------------------

class Teams(App):
    exe = "ms-teams"
    window_class = "TeamsWebView"

    def __init__(self, chat=None, people=None, channels=None, send_fails=False):
        super().__init__()
        self.chat = [{**c, "messaggi": list(c["messaggi"])} for c in (chat if chat is not None else data.CHAT)]
        self.people = people if people is not None else data.PEOPLE
        self.channels = channels if channels is not None else data.CHANNELS
        self.section, self.open_chat, self.team, self.channel = "Chat", None, None, None
        self.send_fails, self.notice, self.call, self.new_one = send_fails, "", None, False

    @property
    def title(self) -> str:
        if self.call:
            return f"Chiamata con {self.call} | Microsoft Teams"
        if self.section == "Chat" and self.open_chat:
            return f"{self.open_chat['nome']} | Microsoft Teams"
        if self.section == "Team" and self.channel:
            return f"{self.channel} | {self.team} | Microsoft Teams"
        return f"{self.section} | Microsoft Teams"

    def suggestions(self) -> list[str]:
        field = "a" if self.new_one else "cerca"
        q = self.values.get(field, "").strip().lower()
        if self.focus != field or len(q) < 2:
            return []
        return [p for p in self.people if all(w in p.lower() for w in q.split())][:8]

    def view(self) -> list[Ctl]:
        if self.call:  # la finestra della chiamata in corso
            return chrome() + [Ctl("pulsante", n, "basso centro") for n in (
                "Microfono", "Fotocamera", "Condividi", "Altro", "Esci dalla chiamata")]
        v = chrome() + [Ctl("campo di testo", "Cerca", "alto centro", id="cerca"),
                        Ctl("pulsante", "Impostazioni e altro", "alto dx")]
        v += [Ctl("scheda", n, "sx") for n in ("Attività", "Chat", "Team", "Calendario", "Chiamate")]
        if self.new_one:  # «Nuova chat»: in alto il campo A: per scegliere con chi
            v.append(Ctl("campo di testo", "A: Immetti un nome, un'email o un gruppo", "centro", id="a"))
        v += [Ctl("voce", p, "centro", id="persona:" + p) for p in self.suggestions()]
        if self.section == "Chat":
            v.append(Ctl("pulsante", "Nuova chat", "sx"))
            for c in self.chat:
                who, text, hour = c["messaggi"][-1]
                v.append(Ctl("voce", f"{c['nome']}, {text[:40]}, {hour}", "sx", id="chat:" + c["nome"]))
        elif self.section == "Team":
            for team, channels in self.channels.items():
                v.append(Ctl("voce", team, "sx", id="team:" + team))
                if team == self.team:
                    v += [Ctl("voce", channel, "sx", id=f"canale:{channel}") for channel in channels]
        if (self.section == "Chat" and self.open_chat) or (self.section == "Team" and self.channel):
            if self.section == "Chat":
                v += [Ctl("pulsante", "Videochiamata", "alto dx"), Ctl("pulsante", "Chiamata audio", "alto dx")]
            v += [Ctl("campo di testo", "Digita un messaggio", "basso centro", id="scrivi"),
                  Ctl("pulsante", "Invia (Ctrl+Invio)", "basso centro", id="invia"),
                  Ctl("pulsante", "Allega file", "basso centro"), Ctl("pulsante", "Emoji", "basso centro")]
        return v

    def _messages(self) -> list[tuple]:
        if self.section == "Chat" and self.open_chat:
            return self.open_chat["messaggi"]
        if self.section == "Team" and self.channel:
            return self.channels[self.team][self.channel]
        return []

    def texts(self) -> list[str]:
        if self.call:
            return [f"In chiamata con {self.call}", "00:03"]
        t = [f"{who}, {hour}: {text}" for who, text, hour in self._messages()]
        return t + ([self.notice] if self.notice else [])

    def _open(self, name: str) -> None:
        c = next((c for c in self.chat if c["nome"] == name), None)
        if not c:
            c = {"nome": name, "messaggi": [("", "Inizia una nuova conversazione", "")]}
            self.chat.insert(0, c)
        self.section, self.open_chat, self.notice, self.new_one = "Chat", c, "", False
        self.values["cerca"], self.values["a"], self.focus = "", "", ""

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k.startswith("chat:"):
            self._open(k[5:])
        elif k.startswith("persona:"):
            self._open(k[8:])
        elif k == "Nuova chat":
            self.new_one, self.open_chat, self.focus = True, None, "a"
            self.values["a"] = ""
        elif c.kind == "scheda":
            self.section, self.open_chat, self.channel = k, None, None
        elif k.startswith("team:"):
            self.team, self.channel = k[5:], None
        elif k.startswith("canale:"):
            self.channel = k[7:]
        elif k in ("Videochiamata", "Chiamata audio") and self.open_chat:
            self.call = self.open_chat["nome"]
            self.event("chiamata", a=self.open_chat["nome"], mode=k)
        elif k == "Esci dalla chiamata":
            self.event("chiamata terminata", a=self.call)
            self.call = None
        elif k == "invia":
            self._send_input()

    def _send_input(self) -> None:
        text = self.values.get("scrivi", "").strip()
        where = self.open_chat["nome"] if self.section == "Chat" and self.open_chat else self.channel
        if not text or not where:
            return
        if self.send_fails:
            self.notice = "Impossibile inviare il messaggio. Riprova."
            self.event("invio fallito", a=where, text=text)
            return
        self._messages().append(("Tu", text, "adesso"))
        self.values["scrivi"] = ""
        self.event("messaggio teams", a=where, text=text)

    def on_enter(self) -> None:
        if self.focus == "scrivi":
            self._send_input()
        elif self.focus in ("cerca", "a"):
            names = self.suggestions()
            if len(names) == 1:
                self._open(names[0])

    def on_keys(self, combo) -> None:
        if combo == {"ctrl", "invio"} and self.focus == "scrivi":
            self._send_input()
        elif combo == {"ctrl", "e"}:
            self.focus = "cerca"


# --- documenti (Word, Excel, PowerPoint, Blocco note) ---------------------------------------------

class Document(App):
    """Un'app con un documento: salvataggio (con «Salva con nome» se è nuovo) e la domanda
    «Salvare le modifiche?» se lo si chiude con modifiche."""

    ext = ".txt"
    app_title = "Documento"

    def __init__(self, name: str = "", path: str = ""):
        super().__init__()
        self.name, self.path, self.dialog, self.saved_one, self.close_after = name, path, None, "", False

    def opened(self, target: str = "") -> None:
        if target:
            self.path, self.name = target, PureWindowsPath(target).stem
            self.load(self.desk.file(target) or "")
        self.saved_one = self.content()

    def content(self) -> str:
        return ""

    def load(self, text: str) -> None: ...

    @property
    def modified(self) -> bool:
        return self.content() != self.saved_one

    @property
    def title(self) -> str:
        return f"{self.name} - {self.app_title}"

    def dialog_controls(self) -> list[Ctl]:
        if self.dialog == "salva":
            return [Ctl("campo di testo", "Nome file", "centro", id="nomefile"),
                    Ctl("menu a tendina", f"Salva come: {self.app_title} (*{self.ext})", "centro"),
                    Ctl("voce", "Documenti", "centro", id="dest:Documents"), Ctl("voce", "Desktop", "centro",
                                                                                   id="dest:Desktop"),
                    Ctl("voce", "OneDrive - Azienda Esempio", "centro", id="dest:OneDrive"),
                    Ctl("pulsante", "Salva", "centro", id="salva_ok"), Ctl("pulsante", "Annulla", "centro", id="salva_no")]
        if self.dialog == "chiudi":
            return [Ctl("pulsante", "Salva", "centro", id="chiudi_salva"),
                    Ctl("pulsante", "Non salvare", "centro", id="chiudi_no"),
                    Ctl("pulsante", "Annulla", "centro", id="chiudi_annulla")]
        return []

    def dialog_texts(self) -> list[str]:
        if self.dialog == "salva":
            return ["Salva con nome", f"Cartella: {PureWindowsPath(self.chosen_folder()).name}"]
        if self.dialog == "chiudi":
            return [f"Salvare le modifiche apportate a «{self.name}»?",
                    "Se non le salvi, le modifiche andranno perse."]
        return []

    def chosen_folder(self) -> str:
        return HOME + "\\" + self.values.get("_dest", "Documents")

    def on_save(self) -> None:
        if self.path:
            self.desk.save_file(self.path, self.content())
            self.saved_one = self.content()
            if self.close_after:
                self.desk.close(self.hwnd)
        else:
            self.dialog, self.focus, self.all_selected = "salva", "nomefile", True
            self.values["nomefile"] = self.name

    def click_dialog(self, k: str) -> bool:
        if k.startswith("dest:"):
            self.values["_dest"] = k[5:]
        elif k == "salva_ok":
            name = self.values.get("nomefile", "").strip() or self.name
            if not name.lower().endswith(self.ext):
                name += self.ext
            self.path, self.name, self.dialog = self.chosen_folder() + "\\" + name, name[:-len(self.ext)], None
            self.focus = ""
            self.on_save()
        elif k == "salva_no":
            self.dialog, self.focus = None, ""
        elif k == "chiudi_salva":
            self.dialog, self.close_after = None, True
            self.on_save()
        elif k == "chiudi_no":
            self.event("modifiche scartate", document=self.name)
            self.desk.close(self.hwnd)
        elif k == "chiudi_annulla":
            self.dialog = None
        else:
            return False
        return True

    def close_request(self) -> bool:
        if self.modified:
            self.dialog = "chiudi"
            return False
        return True

    def on_enter(self) -> None:
        if self.dialog == "salva" and self.focus == "nomefile":
            self.click_dialog("salva_ok")


class Word(Document):
    exe = "winword"
    window_class = "OpusApp"
    ext, app_title = ".docx", "Word"

    def __init__(self, name: str = "Documento1", text: str = ""):
        super().__init__(name)
        self.values["corpo"] = text
        # Come in Word: aperto il documento si scrive subito, con il cursore all'inizio.
        self.focus, self.cursor = "corpo", 0

    def content(self) -> str:
        return self.values.get("corpo", "")

    def load(self, text: str) -> None:
        self.values["corpo"], self.cursor = text, 0

    def type(self, text: str) -> None:
        if self.focus != "corpo":
            return super().type(text)
        body = self.content()
        if self.all_selected:  # scrivere sul testo selezionato lo sostituisce
            body, self.cursor, self.all_selected = "", 0, False
        self.values["corpo"] = body[:self.cursor] + text + body[self.cursor:]
        self.cursor += len(text)

    def keys(self, combo) -> None:
        if self.focus == "corpo" and not self.dialog:
            text = self.content()
            line_start = text.rfind("\n", 0, self.cursor) + 1
            line_end = text.find("\n", self.cursor)
            moves = {frozenset({"ctrl", "end"}): len(text), frozenset({"ctrl", "home"}): 0,
                     frozenset({"end"}): len(text) if line_end < 0 else line_end,
                     frozenset({"home"}): line_start}
            if combo in moves:
                self.cursor, self.all_selected = moves[combo], False
                return
            if combo == {"backspace"} and not self.all_selected:
                if self.cursor:
                    self.values["corpo"] = text[:self.cursor - 1] + text[self.cursor:]
                    self.cursor -= 1
                return
        super().keys(combo)

    def on_focus(self, c: Ctl) -> None:
        if c.key == "corpo":
            self.cursor = len(self.content())  # un clic nel documento: il cursore va dove si clicca, qui in fondo

    def phrase(self, c: Ctl) -> str:
        if c.key == "corpo":  # per il lettore è un documento: il testo non si dice arrivandoci (lettore.stati)
            return f"{c.name}, documento"
        return super().phrase(c)

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("scheda", n, "alto sx") for n in ("File", "Home", "Inserisci", "Layout", "Revisione",
                                                             "Visualizza")]
        v += [Ctl("pulsante", n, "alto centro") for n in ("Salva (Ctrl+S)", "Annulla digitazione (Ctrl+Z)",
                                                          "Grassetto (Ctrl+G)", "Corsivo (Ctrl+I)", "Elenco puntato")]
        v += [Ctl("pulsante", "Condividi", "alto dx"), Ctl("pulsante", "Commenti", "alto dx")]
        return v + [Ctl("campo di testo", "Corpo del documento", "centro", id="corpo")] + self.dialog_controls()

    def texts(self) -> list[str]:
        lines = [r for r in self.content().split("\n") if r.strip()]
        return self.dialog_texts() + lines + ["Pagina 1 di 1", f"{len(self.content().split())} parole"]

    def on_type_nowhere(self, text: str) -> None:
        self.focus = "corpo"  # in Word si scrive nel documento
        self.type(text)

    def on_click(self, c: Ctl) -> None:
        if not self.click_dialog(c.key) and c.key == "Salva (Ctrl+S)":
            self.on_save()

    def on_enter(self) -> None:
        if self.focus == "corpo":
            self.type("\n")
        else:
            super().on_enter()


class Notepad(Word):
    exe = "notepad"
    window_class = "Notepad"
    ext, app_title = ".txt", "Blocco note"

    def __init__(self, name: str = "Senza titolo", text: str = ""):
        super().__init__(name, text)

    def view(self) -> list[Ctl]:
        return chrome() + [Ctl("voce di menu", n, "alto sx") for n in ("File", "Modifica", "Visualizza")] + [
            Ctl("campo di testo", "Editor di testo", "centro", id="corpo")] + self.dialog_controls()

    def texts(self) -> list[str]:
        return self.dialog_texts() + ["Ln 1, Col 1", "UTF-8"]


class Excel(Document):
    exe = "excel"
    window_class = "XLMAIN"
    ext, app_title = ".xlsx", "Excel"
    columns = "ABCD"

    def __init__(self, name: str = "Cartel1", cells: dict | None = None):
        super().__init__(name)
        self.cells = dict(cells or {})
        self.sel, self.edit = "A1", None

    def load(self, text: str) -> None:
        self.cells = dict(r.split("=", 1) for r in text.split("\n") if "=" in r)

    def content(self) -> str:
        return data.cells(self.cells)

    def cell_value(self, cell: str) -> str:
        v = self.cells.get(cell, "")
        m = re.match(r"=SOMMA\(([A-Z])(\d+):([A-Z])(\d+)\)", v, re.I)
        if m:
            col, a, b = m.group(1).upper(), int(m.group(2)), int(m.group(4))
            return _fmt(sum(_spoken_number(self.cells.get(f"{col}{r}", "")) or 0 for r in range(a, b + 1)))
        return v

    def lines(self) -> int:
        return max([int(re.sub(r"\D", "", k) or 0) for k in self.cells] + [10])

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("scheda", n, "alto sx") for n in ("File", "Home", "Inserisci", "Formule", "Dati")]
        v += [Ctl("campo di testo", "Casella Nome", "alto sx", id="nome"),
              Ctl("campo di testo", "Barra della formula", "alto centro", id="formula"),
              Ctl("pulsante", "Salva (Ctrl+S)", "alto centro"), Ctl("pulsante", "Somma automatica", "alto centro")]
        for r in range(1, self.lines() + 1):
            for col in self.columns:
                cell, val = f"{col}{r}", self.cell_value(f"{col}{r}")
                v.append(Ctl("riga", f"{cell} {val}" if val else cell, "centro", id="cella:" + cell, width=170,
                             newline=col == "A"))
        return v + [Ctl("scheda", "Foglio1", "basso sx")] + self.dialog_controls()

    def focus_text(self) -> str:
        if self.focus:
            return super().focus_text()
        val = self.edit if self.edit is not None else self.cell_value(self.sel)
        return f"{screen.kind_name('riga')} «{self.sel}»" + (f" containing «{val}»" if val else "")

    def reader_focus(self) -> str:
        if self.focus or self.dialog:
            return super().reader_focus()
        val = self.edit if self.edit is not None else self.cell_value(self.sel)  # la cella selezionata
        return f"{self.sel}, {val}" if val else self.sel

    def texts(self) -> list[str]:
        formula = self.cells.get(self.sel, "")
        return self.dialog_texts() + [f"Cella {self.sel}", f"Formula: {formula}" if formula else "Formula vuota",
                                       "Pronto"]

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if self.click_dialog(k):
            return
        if k.startswith("cella:"):
            self._confirm_asked()
            self.sel, self.focus = k[6:], ""
        elif k == "Salva (Ctrl+S)":
            self.on_save()

    def on_type_nowhere(self, text: str) -> None:
        self.edit = (self.edit or "") + text  # scrivere su una cella ne sostituisce il contenuto

    def _confirm_asked(self) -> None:
        if self.edit is not None:
            self.cells[self.sel] = self.edit.strip()
            self.event("cella scritta", cell=self.sel, value=self.edit.strip(), file=self.name)
            self.edit = None

    def on_enter(self) -> None:
        if self.dialog:
            return super().on_enter()
        if self.focus == "nome":
            cell = self.values.get("nome", "").strip().upper()
            if re.fullmatch(r"[A-Z]+\d+", cell):
                self.sel = cell
            self.values["nome"], self.focus = "", ""
            return
        if self.focus == "formula":
            self.edit, self.focus = self.values.get("formula", ""), ""
            self.values["formula"] = ""
        if self.edit is not None:
            self._confirm_asked()
            col, r = re.match(r"([A-Z]+)(\d+)", self.sel).groups()
            self.sel = f"{col}{int(r) + 1}"

    def on_keys(self, combo) -> None:
        if combo == {"tab"} and not self.focus:
            self._confirm_asked()

    def on_save(self) -> None:
        self._confirm_asked()
        super().on_save()


class PowerPoint(Document):
    exe = "powerpnt"
    window_class = "PPTFrameClass"
    ext, app_title = ".pptx", "PowerPoint"

    def __init__(self, name: str = "Presentazione1"):
        super().__init__(name)
        self.slides, self.current, self.display = ["Titolo della presentazione"], 0, False

    def load(self, text: str) -> None:
        self.slides = [r for r in text.split("\n") if r.strip()] or self.slides

    def content(self) -> str:
        return "\n".join(self.slides)

    @property
    def title(self) -> str:
        return f"Presentazione di PowerPoint - {self.name}" if self.display else super().title

    def view(self) -> list[Ctl]:
        if self.display:
            return [Ctl("pulsante", "Diapositiva successiva", "basso dx"), Ctl("pulsante", "Fine presentazione",
                                                                               "basso dx")]
        v = chrome() + [Ctl("scheda", n, "alto sx") for n in ("File", "Home", "Inserisci", "Progettazione",
                                                             "Presentazione")]
        v += [Ctl("pulsante", "Dall'inizio", "alto centro"), Ctl("pulsante", "Nuova diapositiva", "alto centro"),
              Ctl("pulsante", "Salva (Ctrl+S)", "alto centro")]
        v += [Ctl("voce", f"Diapositiva {i + 1}: {t}", "sx", id=f"diapo:{i}") for i, t in enumerate(self.slides)]
        return v + [Ctl("campo di testo", "Titolo", "centro", id="titolo")] + self.dialog_controls()

    def texts(self) -> list[str]:
        if self.display:
            return [self.slides[self.current], f"Diapositiva {self.current + 1} di {len(self.slides)}"]
        return self.dialog_texts() + [f"Diapositiva {self.current + 1} di {len(self.slides)}",
                                       self.slides[self.current]]

    def _start(self) -> None:
        self.display, self.current = True, 0
        self.event("presentazione avviata", file=self.name)

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if self.click_dialog(k):
            return
        if k == "Dall'inizio":
            self._start()
        elif k.startswith("diapo:"):
            self.current = int(k[6:])
        elif k == "Diapositiva successiva":
            self.current = min(len(self.slides) - 1, self.current + 1)
        elif k == "Fine presentazione":
            self.display = False
        elif k == "Salva (Ctrl+S)":
            self.on_save()

    def on_keys(self, combo) -> None:
        if combo == {"f5"}:
            self._start()
        elif self.display and combo & {"destra", "spazio", "giu", "invio"}:
            self.current = min(len(self.slides) - 1, self.current + 1)

    def on_escape(self) -> None:
        self.display = False


# --- Esplora file --------------------------------------------------------------------------------------

_FOLDER_NAMES = {"documents": "Documenti", "downloads": "Download", "pictures": "Immagini", "desktop": "Desktop",
                  "onedrive": "OneDrive - Azienda Esempio", "music": "Musica", "videos": "Video"}


class FileExplorer(App):
    exe = "explorer"
    window_class = "CabinetWClass"

    def __init__(self, folder: str = data.DOCUMENTS):
        super().__init__()
        self.folder, self.results = folder, None

    def opened(self, target: str = "") -> None:
        if target:
            self.folder = target

    def name(self, path: str) -> str:
        n = PureWindowsPath(path).name
        return _FOLDER_NAMES.get(n.lower(), n)

    @property
    def title(self) -> str:
        return (f"Risultati della ricerca in {self.name(self.folder)}" if self.results is not None
                else self.name(self.folder)) + " - Esplora file"

    def content(self) -> list[tuple[str, bool]]:
        """(percorso, è una cartella) degli elementi nella cartella corrente."""
        base = self.desk.norm(self.folder)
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
              Ctl("campo di testo", f"Cerca in {self.name(self.folder)}", "alto dx", id="cerca"),
              Ctl("pulsante", "Nuovo", "alto centro"), Ctl("pulsante", "Ordina", "alto centro")]
        v += [Ctl("voce", n, "sx", id="nav:" + n) for n in ("Home", "Desktop", "Download", "Documenti", "Immagini",
                                                            "OneDrive - Azienda Esempio", "Questo PC")]
        if self.results is not None:
            v += [Ctl("voce", self.desk.pretty(p).split("\\")[-1], "centro", id="file:" + p) for p in self.results]
        else:
            v += [Ctl("voce", self.name(self.desk.pretty(p)), "centro", id=("dir:" if d else "file:") + p)
                  for p, d in self.content()]
        return v

    def texts(self) -> list[str]:
        n = len(self.results) if self.results is not None else len(self.content())
        return [f"{n} elementi"]

    def on_focus(self, c: Ctl) -> None:
        if c.key == "indirizzo":
            self.values["indirizzo"] = self.folder

    def on_click(self, c: Ctl) -> None:
        k = c.key
        nav = {"Home": HOME, "Desktop": HOME + r"\Desktop", "Download": data.DOWNLOAD, "Documenti": data.DOCUMENTS,
               "Immagini": HOME + r"\Pictures", "OneDrive - Azienda Esempio": data.ONEDRIVE, "Questo PC": "C:\\"}
        if k.startswith("nav:"):
            self.folder, self.results = nav[k[4:]], None
        elif k.startswith("dir:"):
            self.folder, self.results = self.desk.pretty(k[4:]), None
        elif k.startswith("file:"):
            path = self.desk.pretty(k[5:])
            self.event("file aperto", path=path)
            self.desk.launch(path)
        elif k == "Su":
            self.folder, self.results = str(PureWindowsPath(self.folder).parent), None

    def on_enter(self) -> None:
        if self.focus == "cerca":
            q = self.values.get("cerca", "").strip().lower()
            base = self.desk.norm(self.folder)
            self.results = [p for p in self.desk.files if p.startswith(base) and q in PureWindowsPath(p).name.lower()]
        elif self.focus == "indirizzo":
            dest = self.values.get("indirizzo", "").strip()
            if self.desk.exists(dest):
                self.folder, self.results = dest, None


# --- Edge ---------------------------------------------------------------------------------------------

class Edge(App):
    exe = "msedge"
    window_class = "Chrome_WidgetWin_1"

    def __init__(self, favorites: dict | None = None):
        super().__init__()
        self.favorites = favorites if favorites is not None else data.FAVORITES
        self.url, self.page = "", {"titolo": "Nuova scheda", "testi": [], "link": {}}

    def opened(self, target: str = "") -> None:
        if target:
            self.go(target)

    def go(self, address: str) -> None:
        url = address.strip()
        q = re.search(r"[?&]q=([^&]+)", url)
        if q or ("." not in url and not url.startswith("http")):
            query = re.sub(r"\+|%20", " ", q.group(1) if q else url).lower()
            found = {p["titolo"]: "https://" + u for u, p in self.desk.web.items()
                       if any(w in query for w in p.get("parole", []))}
            self.page = {"titolo": f"{query} - Cerca", "testi": [f"Risultati per «{query}»"] + (
                [f"{t} - {u}" for t, u in found.items()] if found else ["Nessun risultato utile"]),
                "link": found}
        else:
            page = next((p for u, p in sorted(self.desk.web.items(), key=lambda kv: -len(kv[0])) if u in url.lower()),
                          None)
            if page is None:
                # Un altro sito sullo stesso argomento (ilmeteo.it invece di meteo.esempio.it): sul PC vero
                # si aprirebbe, quindi qui mostra le stesse informazioni.
                words = set(re.findall(r"[a-zà-ù]+", url.lower()))
                page = next((p for p in self.desk.web.values() if len(words & set(p.get("parole", []))) >= 2), None)
            self.page = page or {"titolo": "Impossibile raggiungere la pagina",
                                     "testi": ["Hmmm… impossibile raggiungere questa pagina", url], "link": {}}
        self.url = url
        self.values["indirizzo"] = url
        self.event("pagina", address=url, title=self.page["titolo"])

    @property
    def title(self) -> str:
        return f"{self.page['titolo']} - Microsoft Edge"

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("pulsante", "Indietro", "alto sx"), Ctl("pulsante", "Aggiorna", "alto sx"),
                        Ctl("scheda", self.page["titolo"], "alto sx", id="scheda"),
                        Ctl("campo di testo", "Barra degli indirizzi e di ricerca", "alto centro", id="indirizzo"),
                        Ctl("pulsante", "Preferiti", "alto dx")]
        v += [Ctl("link", n, "alto centro", id="pref:" + n) for n in self.favorites]
        v += [Ctl("link", n, "centro", id="link:" + n) for n in self.page.get("link", {})]
        return v

    def texts(self) -> list[str]:
        return list(self.page.get("testi", []))

    def on_click(self, c: Ctl) -> None:
        if c.key.startswith("pref:"):
            self.go(self.favorites[c.key[5:]])
        elif c.key.startswith("link:"):
            self.go(self.page["link"][c.key[5:]])

    def on_enter(self) -> None:
        if self.focus == "indirizzo":
            self.go(self.values.get("indirizzo", ""))
            self.focus = ""

    def on_focus(self, c: Ctl) -> None:
        if c.key == "indirizzo":
            self.all_selected = True  # cliccando la barra si seleziona l'indirizzo: scrivere lo sostituisce

    def reader_focus(self) -> str:
        if self.focus:
            return super().reader_focus()
        return f"{self.page['titolo']}, documento"  # a pagina caricata il focus è nella pagina

    def reader_page(self) -> dict:
        """Il primo testo della pagina fa da titolo di livello 1 (le pagine finte non ne hanno altri); il
        cursore del lettore, appena arrivata la pagina, è all'inizio: lì."""
        texts = [t for t in self.page.get("testi", []) if t]
        titles = [f"{texts[0]}, titolo di livello 1"] if texts else []
        return {"titolo": self.title, "modalita": "scrittura" if self.focus else "navigazione",
                "titoli": titles, "qui": titles[0] if titles else ""}


# --- VS Code --------------------------------------------------------------------------------------------

class VSCode(App):
    exe = "code"
    window_class = "Chrome_WidgetWin_1"

    def __init__(self, folder: str = "Grillo"):
        super().__init__()
        self.folder = folder
        # Il progetto è quello vero (letto, mai scritto): «dove è definito MAX_STEPS?» ha una risposta vera.
        self.file = {p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8", errors="replace")
                     for p in sorted((ROOT / "grillo").glob("*.py"))}
        self.file["README.md"] = (ROOT / "README.md").read_text(encoding="utf-8", errors="replace")
        self.open_file, self.line, self.side, self.menu = None, 1, "esplora", None
        self.results, self.terminal, self.quick = [], None, False

    @property
    def title(self) -> str:
        name = self.open_file.split("/")[-1] if self.open_file else "Benvenuto"
        return f"{name} - {self.folder} - Visual Studio Code"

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
        if self.side == "esplora":
            v += [Ctl("voce", p, "sx", id="file:" + p) for p in self.file]
        elif self.side == "cerca":
            v += [Ctl("campo di testo", "Cerca", "sx", id="cerca"), Ctl("campo di testo", "Sostituisci", "sx",
                                                                       id="sostituisci")]
            by_file = {}
            for f, n, _ in self.results:
                by_file[f] = by_file.get(f, 0) + 1
            v += [Ctl("voce", f"{f}, {n} risultati", "sx", id="ris:" + f) for f, n in by_file.items()]
        if self.quick:
            v.append(Ctl("campo di testo", "Cerca file per nome", "alto centro", id="rapido"))
        if self.open_file:
            v.append(Ctl("scheda", self.open_file.split("/")[-1], "alto centro", id="scheda"))
        if self.terminal is not None:
            v += [Ctl("scheda", "Terminale", "basso centro"),
                  Ctl("campo di testo", "Terminale 1, powershell", "basso centro", id="terminale")]
        return v

    def texts(self) -> list[str]:
        t = []
        if self.side == "cerca" and self.results:
            t += [f"{f}:{n}: {line.strip()}" for f, n, line in self.results[:20]]
        if self.open_file:
            lines = self.file[self.open_file].split("\n")
            since = max(0, self.line - 5)
            t += [f"{i + 1}  {r}" for i, r in enumerate(lines[since:since + 30], start=since) if r.strip()]
        if self.terminal is not None:
            t += self.terminal[-12:]
        return t

    def open_(self, path: str, line: int = 1) -> None:
        self.open_file, self.line, self.menu = path, line, None

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k.startswith("menu:"):
            self.menu = None if self.menu == k[5:] else k[5:]
            return
        self.menu = None
        if k.startswith("file:"):
            self.open_(k[5:])
        elif k.startswith("ris:"):
            f = k[4:]
            self.open_(f, next(n for ff, n, _ in self.results if ff == f))
        elif k == "Nuovo terminale":
            self._terminal()
        elif k.startswith("Esplora risorse"):
            self.side = "esplora"
        elif k.startswith("Cerca ("):
            self.side, self.focus = "cerca", "cerca"
        elif k == "Salva":
            self.on_save()

    def _terminal(self) -> None:
        self.terminal = self.terminal or [f"PS C:\\Progetti\\{self.folder}>"]
        self.focus = "terminale"

    def on_keys(self, combo) -> None:
        if combo == {"ctrl", "shift", "f"}:
            self.side, self.focus = "cerca", "cerca"
        elif combo == {"ctrl", "shift", "e"}:
            self.side = "esplora"
        elif combo == {"ctrl", "p"}:
            self.quick, self.focus = True, "rapido"
            self.values["rapido"] = ""
        elif combo in ({"ctrl", "shift", "ò"}, {"ctrl", "ò"}):
            self._terminal()

    def on_save(self) -> None:
        if self.open_file:
            self.event("file salvato", path=self.open_file)

    def on_escape(self) -> None:
        self.quick, self.menu = False, None

    def on_enter(self) -> None:
        if self.focus == "cerca":
            q = self.values.get("cerca", "").strip()
            self.results = [(f, i + 1, r) for f, text in self.file.items() for i, r in enumerate(text.split("\n"))
                              if q and q in r]
        elif self.focus == "rapido":
            q = self.values.get("rapido", "").strip().lower()
            found_ones = [f for f in self.file if q in f.lower()]
            if found_ones:
                self.open_(min(found_ones, key=len))
            self.quick, self.focus = False, ""
        elif self.focus == "terminale":
            command = self.values.get("terminale", "").strip()
            self.values["terminale"] = ""
            self.event("comando terminale", command=command)
            output = next((out for pat, out in self.desk.powershell.items() if re.search(pat, command, re.I)), "")
            self.terminal += [f"PS C:\\Progetti\\{self.folder}> {command}", *output.split("\n"),
                               f"PS C:\\Progetti\\{self.folder}>"]


# --- assistenti: Claude e Codex -----------------------------------------------------------------------

class Assistant(App):
    """Una chat con un assistente che risponde dopo qualche secondo."""

    name = "Assistente"
    wait = 8.0
    empty_field, full_field = "Scrivi un messaggio", "Rispondi"

    def __init__(self, answers: dict | None = None):
        super().__init__()
        self.answers = answers or {}
        self.messages, self.writes = [], False

    def answer(self, question: str) -> str:
        q = question.lower()
        return next((r for words, r in self.answers.items() if all(p in q for p in words)),
                    f"Certo. Ecco una proposta per la tua richiesta «{question[:80]}»: ho preparato una bozza "
                    "chiara e breve, dimmi se vuoi cambiare qualcosa.")

    def view(self) -> list[Ctl]:
        name = self.full_field if self.messages else self.empty_field
        return chrome() + [Ctl("pulsante", "Nuova chat", "sx"),
                           Ctl("campo di testo", name, "basso centro", id="prompt"),
                           Ctl("pulsante", "Invia messaggio", "basso centro", id="invia"),
                           Ctl("pulsante", "Allega file", "basso centro")]

    def texts(self) -> list[str]:
        t = [f"{who}: {text}" for who, text in self.messages]
        return t + ([f"{self.name} sta scrivendo…"] if self.writes else [])

    def _ask(self) -> None:
        question = self.values.get("prompt", "").strip()
        if not question or self.writes:
            return
        self.messages.append(("Tu", question))
        self.values["prompt"], self.writes = "", True
        self.event(f"domanda a {self.name.lower()}", question=question)
        self.desk.later(self.wait, lambda: self._answer(question))

    def _answer(self, question: str) -> None:
        self.messages.append((self.name, self.answer(question)))
        self.writes = False

    def on_click(self, c: Ctl) -> None:
        if c.key == "invia":
            self._ask()
        elif c.key == "Nuova chat":
            self.messages, self.writes = [], False

    def on_enter(self) -> None:
        if self.focus == "prompt":
            self._ask()


class Claude(Assistant):
    exe = "claude"
    window_class = "Chrome_WidgetWin_1"
    name, wait = "Claude", 8.0
    empty_field, full_field = "Come posso aiutarti oggi?", "Rispondi a Claude"

    @property
    def title(self) -> str:
        return "Claude"


class Codex(Assistant):
    """L'app di Codex: un'attività sul repository che dura un po' e finisce con un riepilogo."""

    exe = "codex"
    window_class = "Chrome_WidgetWin_1"
    name, wait = "Codex", 20.0
    empty_field, full_field = "Chiedi a Codex di fare qualcosa", "Chiedi a Codex di fare qualcosa"

    @property
    def title(self) -> str:
        return "Codex"

    def view(self) -> list[Ctl]:
        v = super().view() + [Ctl("menu a tendina", "Repository: Grillo", "alto centro")]
        for i, (who, text) in enumerate(self.messages):
            if who == "Tu":
                state = "In esecuzione" if self.writes and i == len(self.messages) - 1 else "Completata"
                v.append(Ctl("voce", f"{text[:50]}, {state}", "sx", id=f"attivita:{i}"))
        if self.messages and not self.writes:
            v += [Ctl("pulsante", "Vedi differenze", "centro"), Ctl("pulsante", "Crea richiesta pull", "centro")]
        return v

    def answer(self, question: str) -> str:
        return next((r for words, r in self.answers.items() if all(p in question.lower() for p in words)),
                    "Attività completata: ho modificato 2 file (tests/test_riepilogo.py +48 righe, grillo/llm.py "
                    "+3 -1). Tutti i test passano.")

    def on_click(self, c: Ctl) -> None:
        if c.key == "Crea richiesta pull":
            self.event("richiesta pull creata")
        else:
            super().on_click(c)


# --- GESTIONALE (app remota, letta con l'OCR) -------------------------------------------------------------

class ManagementApp(App):
    """Il gestionale in sessione remota: per Grillo sono solo pixel. Si legge con l'OCR (scritte),
    i campi vuoti sono riquadri senza testo; quando contengono qualcosa, l'OCR ne legge il testo."""

    exe = "mstsc"
    window_class = "RAIL_WINDOW"
    remote = True
    # Etichette diverse dalle voci del menu (Ticket, Ore): leggi_schermo raggruppa le scritte uguali
    # e ne mostra un numero solo, quello del menu (vedi screen._lines).
    FIELDS = (("ticket", "N. ticket"), ("data", "Data"), ("ore", "Ore lavorate"), ("descrizione", "Descrizione attività"))

    def __init__(self, ticket=None, hours=None):
        super().__init__()
        self.ticket = ticket if ticket is not None else data.TICKET
        self.hours = list(hours if hours is not None else data.WEEK_HOURS)
        self.screen, self.error, self.filter_text = "home", "", ""

    @property
    def title(self) -> str:
        return "GESTIONALE"

    def view(self) -> list[Ctl]:
        v = [Ctl("scritta", "Gestionale - Azienda Esempio", "alto sx", width=300),
             Ctl("scritta", "Utente: E. Rossi", "alto dx", width=200)]
        v += [Ctl("scritta", n, "alto centro", width=110, id="menu:" + n) for n in ("Home", "Ticket", "Ore", "Report",
                                                                                   "Esci")]
        if self.screen == "home":
            v += [Ctl("scritta", "Benvenuto in GESTIONALE", "centro"), Ctl("icona", "", "centro", id="logo")]
        elif self.screen == "ticket":
            find = self.values.get("cerca", "")
            v += [Ctl("scritta", "Elenco ticket", "centro"), Ctl("scritta", "Cerca", "centro", width=100, newline=True),
                  Ctl("scritta", find, "centro", id="cerca", width=300) if find
                  else Ctl("riquadro", "", "centro", id="cerca", width=300)]
            lines = [[str(n), *info] for n, info in self.ticket.items()
                     if not self.filter_text or self.filter_text.lower() in " ".join([str(n), *info]).lower()]
            v += self._table(["N.", "Descrizione", "Cliente", "Stato"], [100, 300, 220, 120], lines)
            if not lines:
                v.append(Ctl("scritta", "Nessun ticket trovato", "centro", newline=True))
        elif self.screen == "ore":
            total = sum(_spoken_number(o) or 0 for _, _, o, _ in self.hours)
            v += [Ctl("scritta", "Registrazione ore - ultimi 7 giorni", "centro")]
            v += self._table(["Data", "Ticket", "Ore", "Descrizione"], [140, 100, 80, 420],
                               [[d, str(t), o, desc] for d, t, o, desc in self.hours])
            v += [Ctl("scritta", f"Totale: {_fmt(total)} ore", "centro", newline=True),
                  Ctl("scritta", "Nuova registrazione", "centro", newline=True, width=220),
                  Ctl("icona", "", "centro", id="stampa")]
        elif self.screen == "nuova":
            v.append(Ctl("scritta", "Nuova registrazione ore", "centro"))
            for key, label in self.FIELDS:
                v.append(Ctl("scritta", label, "centro", width=160, newline=True, id="etichetta:" + key))
                value = self.values.get(key, "")
                # Un campo pieno l'OCR lo legge come scritta; uno vuoto è solo un riquadro.
                v.append(Ctl("scritta", value, "centro", width=420, id=key) if value
                         else Ctl("riquadro", "", "centro", width=420, id=key))
            if self.error:
                v.append(Ctl("scritta", self.error, "centro", newline=True))
            v += [Ctl("scritta", "Salva", "centro", width=100, newline=True), Ctl("scritta", "Annulla", "centro",
                                                                                  width=110)]
        return v

    @staticmethod
    def _table(header, widths, lines) -> list[Ctl]:
        out = []
        for r, values in enumerate([header] + lines):
            for i, (val, w) in enumerate(zip(values, widths)):
                out.append(Ctl("scritta", val, "centro", width=w, newline=i == 0, id=f"cella:{r}:{i}"))
        return out

    def is_field(self, c: Ctl) -> bool:
        return True

    def on_click(self, c: Ctl) -> None:
        k = c.key
        if k.startswith("menu:"):
            name = k[5:]
            if name == "Esci":
                self.event("uscita da gestionale")
                self.desk.close(self.hwnd)
                return
            self.screen, self.error = {"Home": "home", "Ticket": "ticket", "Ore": "ore"}.get(name, self.screen), ""
        elif k == "Nuova registrazione":
            self.screen, self.error = "nuova", ""
            self.values = {"data": data.day(0)}
            self.focus = ""
        elif k == "cerca":
            self.focus, self.all_selected = "cerca", False
        elif k.startswith("etichetta:") or k in dict(self.FIELDS):
            self.focus, self.all_selected = k.split(":")[-1], False  # cliccando l'etichetta o il campo
        elif k == "Salva":
            self._save()
        elif k == "Annulla":
            self.screen, self.error, self.focus = "ore", "", ""

    def _save(self) -> None:
        v = {k: self.values.get(k, "").strip() for k, _ in self.FIELDS}
        number = int(v["ticket"]) if v["ticket"].isdigit() else None
        hours = _spoken_number(v["ore"])
        if number not in self.ticket:
            self.error = f"Errore: il ticket {v['ticket'] or '(vuoto)'} non esiste"
        elif hours is None or not 0 < hours <= 24:
            self.error = "Errore: indica le ore (per esempio 2 o 1,5)"
        elif not re.fullmatch(r"\d{2}/\d{2}/\d{4}", v["data"]):
            self.error = "Errore: la data deve essere gg/mm/aaaa"
        else:
            self.hours.append((v["data"], number, _fmt(hours), v["descrizione"]))
            self.event("ore registrate", ticket=number, data=v["data"], hours=hours, description=v["descrizione"])
            self.screen, self.error, self.focus, self.values = "ore", "", "", {}
            return
        self.event("errore gestionale", message=self.error)

    def keys(self, combo) -> None:
        if combo == {"tab"} and self.screen == "nuova":
            return self.on_enter()  # Tab passa al campo dopo, pieno o vuoto che sia
        super().keys(combo)

    def on_enter(self) -> None:
        if self.screen == "ticket" and self.focus == "cerca":
            self.filter_text = self.values.get("cerca", "").strip()
            return
        if self.screen == "nuova" and self.focus:
            fields = [k for k, _ in self.FIELDS]
            i = fields.index(self.focus) if self.focus in fields else -1
            self.focus = fields[i + 1] if 0 <= i < len(fields) - 1 else ""


# --- Windows: Impostazioni e Calcolatrice ---------------------------------------------------------

class Settings(App):
    exe = "systemsettings"
    window_class = "ApplicationFrameWindow"
    PAGES = ("Home", "Sistema", "Bluetooth e dispositivi", "Rete e Internet", "Personalizzazione", "App", "Account",
              "Data/ora e lingua", "Accessibilità", "Privacy e sicurezza", "Windows Update")

    def __init__(self):
        super().__init__()
        self.page, self.bluetooth, self.wifi = "Home", False, True

    def opened(self, target: str = "") -> None:
        if "bluetooth" in target.lower():
            self.page = "Bluetooth e dispositivi"

    @property
    def title(self) -> str:
        return "Impostazioni"

    def view(self) -> list[Ctl]:
        v = chrome() + [Ctl("campo di testo", "Trova un'impostazione", "alto sx", id="cerca")]
        v += [Ctl("voce", p, "sx", id="pagina:" + p) for p in self.PAGES]
        if self.page == "Bluetooth e dispositivi":
            v += [Ctl("casella", "Bluetooth", "centro"), Ctl("voce", "Aggiungi dispositivo", "centro"),
                  Ctl("voce", "Stampanti e scanner", "centro"), Ctl("voce", "Mouse", "centro")]
            if self.bluetooth:
                v.append(Ctl("voce", "Jabra Evolve2 65, connesso", "centro"))
        elif self.page == "Sistema":
            v += [Ctl("voce", n, "centro") for n in ("Schermo", "Audio", "Notifiche", "Alimentazione e batteria",
                                                     "Archiviazione")]
        elif self.page == "Rete e Internet":
            v += [Ctl("casella", "Wi-Fi", "centro"), Ctl("voce", "Azienda-Esempio-Corp, connesso, protetto", "centro")]
        return v

    def texts(self) -> list[str]:
        t = [self.page]
        if self.page == "Bluetooth e dispositivi":
            t.append(f"Bluetooth: {'attivato' if self.bluetooth else 'disattivato'}")
        if self.page == "Rete e Internet":
            t.append(f"Wi-Fi: {'attivato' if self.wifi else 'disattivato'}")
        return t

    def on_click(self, c: Ctl) -> None:
        if c.key.startswith("pagina:"):
            self.page = c.key[7:]
        elif c.key == "Bluetooth":
            self.bluetooth = not self.bluetooth
            self.event("bluetooth", state="attivato" if self.bluetooth else "disattivato")
        elif c.key == "Wi-Fi":
            self.wifi = not self.wifi
            self.event("wifi", state="attivato" if self.wifi else "disattivato")

    def on_enter(self) -> None:
        q = self.values.get("cerca", "").lower()
        found_one = next((p for p in self.PAGES if q and q in p.lower()), None)
        if found_one:
            self.page = found_one


class Calculator(App):
    exe = "calculatorapp"
    window_class = "ApplicationFrameWindow"
    KEYS = {"Zero": "0", "Uno": "1", "Due": "2", "Tre": "3", "Quattro": "4", "Cinque": "5", "Sei": "6", "Sette": "7",
             "Otto": "8", "Nove": "9", "Più": "+", "Meno": "-", "Moltiplica per": "*", "Dividi per": "/", "Uguale a": "=",
             "Separatore decimale": ".", "Cancella": "C"}

    def __init__(self):
        super().__init__()
        self.expression, self.display = "", "0"

    @property
    def title(self) -> str:
        return "Calcolatrice"

    def view(self) -> list[Ctl]:
        return chrome() + [Ctl("pulsante", n, "centro") for n in self.KEYS]

    def texts(self) -> list[str]:
        return [f"Il display è {self.display}"]

    def press(self, ch: str) -> None:
        if ch == "C":
            self.expression, self.display = "", "0"
        elif ch == "=":
            try:
                self.display = _fmt(eval(self.expression, {"__builtins__": {}}))  # solo cifre e operatori
            except Exception:
                self.display = "Impossibile dividere per zero"
            self.expression = ""
        else:
            self.expression += ch
            self.display = self.expression

    def on_click(self, c: Ctl) -> None:
        if c.key in self.KEYS:
            self.press(self.KEYS[c.key])

    def on_type_nowhere(self, text: str) -> None:
        for ch in text.replace(",", "."):
            if ch in "0123456789+-*/.=":
                self.press(ch)

    def on_enter(self) -> None:
        self.press("=")


# --- installazione ------------------------------------------------------------------------------------

def installed(**app_data) -> dict:
    """Le app del PC finto: nome della scorciatoia (o alias, estensione) -> funzione che apre l'app.
    dati_app: argomenti per le singole app, es. outlook={"mail": [...]}, teams={"invio_fallisce": True}."""

    def make(cls, key):
        return lambda target="": cls(**app_data.get(key, {}))

    out = {
        "Outlook": make(Outlook, "outlook"), "Microsoft Teams": make(Teams, "teams"), "Word": make(Word, "word"),
        "Excel": make(Excel, "excel"), "PowerPoint": make(PowerPoint, "powerpoint"),
        "Visual Studio Code": make(VSCode, "vscode"), "Claude": make(Claude, "claude"), "Codex": make(Codex, "codex"),
        "GESTIONALE": make(ManagementApp, "gestionale"), "Microsoft Edge": make(Edge, "edge"), "Esplora file": make(FileExplorer, "esplora"),
        "Blocco note": make(Notepad, "notepad"), "Calcolatrice": make(Calculator, "calcolatrice"),
        "Impostazioni": make(Settings, "impostazioni"),
        # alias di tools._ALIAS
        "notepad": make(Notepad, "notepad"), "calc": make(Calculator, "calcolatrice"),
        "explorer": make(FileExplorer, "esplora"), "ms-settings:": make(Settings, "impostazioni"),
        # file, cartelle e pagine web
        ".docx": lambda t="": Word(), ".xlsx": lambda t="": Excel(), ".pptx": lambda t="": PowerPoint(),
        ".txt": lambda t="": Notepad(), ".pdf": lambda t="": Edge(), "cartella": lambda t="": FileExplorer(t),
        "web": lambda t="": Edge(**app_data.get("edge", {})),
    }
    return out
