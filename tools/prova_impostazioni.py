# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle impostazioni (fase 1 di PIANO_APPLICAZIONE_UNICA.md): precedenza, criteri, valori
fuori dai limiti, chiavi mancanti, importazione del .env, file rovinato.

    .venv\\Scripts\\python tools\\prova_impostazioni.py

Non tocca né il file dell'utente vero né il .env: lavora in una cartella temporanea con una
cassaforte finta. Una sola prova usa la Gestione credenziali vera, con il nome «GrilloProva:...»,
e alla fine lo cancella. Nessun tasto, nessun suono, nessuna rete.
"""

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from grillo import impostazioni as I  # noqa: E402

esiti: list[tuple[str, bool, str]] = []


def prova(nome: str, ok: bool, dettaglio: str = "") -> None:
    esiti.append((nome, bool(ok), dettaglio))


class CassaforteFinta(I.Credenziali):
    def __init__(self, rotta: bool = False):
        super().__init__("Finta:")
        self.dati: dict[str, str] = {}
        self.rotta = rotta

    def leggi(self, chiave: str) -> str:
        return self.dati.get(chiave, "")

    def scrivi(self, chiave: str, valore: str) -> None:
        if self.rotta:
            raise OSError("cassaforte non disponibile")
        if valore:
            self.dati[chiave] = valore
        else:
            self.dati.pop(chiave, None)

    def cancella(self, chiave: str) -> None:
        self.dati.pop(chiave, None)


def scrivi_json(f: Path, dati) -> Path:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
    return f


def nuove(cartella: Path, utente=None, pacchetto=None, macchina=None, ambiente=None, cassaforte=None):
    fu = cartella / "utente" / "impostazioni.json"
    if utente is not None:
        scrivi_json(fu, {"versione": 1, "valori": utente})
    fp = cartella / "pacchetto" / "criteri.json"
    fm = cartella / "macchina" / "criteri.json"
    if pacchetto is not None:
        scrivi_json(fp, pacchetto)
    if macchina is not None:
        scrivi_json(fm, macchina)
    return I.Impostazioni(fu, [fp, fm], ambiente=ambiente or {}, credenziali=cassaforte or CassaforteFinta())


def schema() -> None:
    oggi = ["LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_REASONING",
            "DECIDER_PROVIDER", "DECIDER_API_KEY", "DECIDER_MODEL", "DECIDER_BASE_URL", "DECIDER_REASONING",
            "VISION_PROVIDER", "VISION_API_KEY", "VISION_MODEL", "VISION_BASE_URL", "VISION_REASONING",
            "OPENAI_API_KEY", "OPENAI_MODEL", "OPENROUTER_API_KEY", "OLLAMA_BASE_URL",
            "WHISPER_MODEL", "MIC_DEVICE",  # trascrizione e voce solo sul PC: niente STT_BACKEND
            "TTS_BACKEND", "KOKORO_VOICE", "PIPER_VOICE",
            "DECIDER", "DECIDER_TIMEOUT", "TYPESAFE_URL", "TYPESAFE_API_KEY", "JEV_MODEL", "OCR_ENGINE",
            "SERIAL_PORT", "LETTORE_MOTORE", "LETTORE_VELOCITA", "LETTORE_VOLUME", "LETTORE_PIPER",
            "LETTORE_VOCE", "GRILLO_OVERLAY_TEMA"]
    mancano = [v for v in oggi if v not in I._PER_VARIABILE]
    prova("schema: ci sono tutte le variabili di oggi", not mancano, f"mancano {mancano}" if mancano else
          f"{len(oggi)} variabili, {len(I.SCHEMA)} impostazioni")
    esempio = re.findall(r"(?m)^#?\s*([A-Z][A-Z0-9_]+)=", (ROOT / ".env.example").read_text("utf-8"))
    mancano = [v for v in esempio if v not in I._PER_VARIABILE]
    prova("schema: c'è tutto .env.example", not mancano, f"mancano {mancano}" if mancano else f"{len(esempio)} variabili")
    rotte = []
    for imp in I.SCHEMA.values():
        if imp.categoria not in I.CATEGORIE:
            rotte.append(f"{imp.chiave}: categoria {imp.categoria}")
        if imp.nomi_scelte and len(imp.nomi_scelte) != len(imp.scelte):
            rotte.append(f"{imp.chiave}: nomi_scelte")
        if imp.tipo != "segreto":
            try:
                v, avviso = imp.converti(imp.predefinito)
                if v != imp.predefinito or avviso:
                    rotte.append(f"{imp.chiave}: il predefinito non è valido ({v!r})")
            except ValueError as e:
                rotte.append(f"{imp.chiave}: {e}")
    prova("schema: predefiniti validi, categorie e scelte coerenti", not rotte, "; ".join(rotte))


def precedenza(tmp: Path) -> None:
    k = "lettore.velocita"
    casi = [
        ("predefinito dello schema", {}, 3, "predefinita"),
        ("criteri del pacchetto", {"pacchetto": {"predefinite": {k: 4}}}, 4, "criteri"),
        ("criteri della macchina sul pacchetto", {"pacchetto": {"predefinite": {k: 4}},
                                                  "macchina": {"predefinite": {k: 5}}}, 5, "criteri"),
        ("utente sui criteri", {"macchina": {"predefinite": {k: 5}}, "utente": {k: 6}}, 6, "utente"),
        ("ambiente sull'utente", {"utente": {k: 6}, "ambiente": {"LETTORE_VELOCITA": "7"}}, 7, "ambiente"),
        ("variabile vuota non conta", {"utente": {k: 6}, "ambiente": {"LETTORE_VELOCITA": " "}}, 6, "utente"),
        ("bloccata su tutto", {"utente": {k: 6}, "ambiente": {"LETTORE_VELOCITA": "7"},
                               "macchina": {"bloccate": {k: 8}}}, 8, "bloccata"),
        ("bloccata del pacchetto, la macchina la cambia", {"pacchetto": {"bloccate": {k: 8}},
                                                          "macchina": {"bloccate": {k: 9}}}, 9, "bloccata"),
    ]
    for n, (nome, kw, atteso, origine) in enumerate(casi):
        imp = nuove(tmp / f"p{n}", **kw)
        v, o = imp.valore(k), imp.origine(k)
        prova(f"precedenza: {nome}", (v, o) == (atteso, origine), f"{v} da {o}")


def valori(tmp: Path) -> None:
    imp = nuove(tmp / "v1", utente={"lettore.velocita": 15, "lettore.volume": "abc", "lettore.motore": "SAPI",
                                    "decisore.motore": "llm", "motori.cervello.servizio": "OpenRouter",
                                    "scheda.porta": "com7", "tastiera.eco_parole": "off",
                                    "motori.cervello.ragionamento": "false"},
                ambiente={"LETTORE_VOLUME": "-5"})
    prova("limiti: 15 diventa 10, con l'avviso", imp.valore("lettore.velocita") == 10 and "lettore.velocita" in imp.problemi,
          imp.problemi.get("lettore.velocita", ""))
    prova("limiti: -5 dall'ambiente diventa 0", imp.valore("lettore.volume") == 0, str(imp.valore("lettore.volume")))
    imp2 = nuove(tmp / "v2", utente={"lettore.volume": "abc", "lettore.velocita": 3.5, "lettore.motore": "pippo"},
                 pacchetto={"predefinite": {"lettore.volume": 80}})
    prova("tipo sbagliato: si salta e vale il livello sotto", imp2.valore("lettore.volume") == 80
          and imp2.origine("lettore.volume") == "criteri" and "lettore.volume" in imp2.problemi,
          imp2.problemi.get("lettore.volume", ""))
    prova("intero con la virgola: rifiutato", imp2.valore("lettore.velocita") == 3 and "lettore.velocita" in imp2.problemi,
          imp2.problemi.get("lettore.velocita", ""))
    prova("scelta che non esiste: predefinito", imp2.valore("lettore.motore") == "piper", imp2.problemi.get("lettore.motore", ""))
    prova("alias: SAPI è windows", (imp.valore("lettore.motore"), imp.valore("decisore.motore")) == ("windows", "llm"))
    prova("scelte senza maiuscole: OpenRouter", imp.valore("motori.cervello.servizio") == "openrouter")
    prova("porta: com7 diventa COM7", imp.valore("scheda.porta") == "COM7", imp.valore("scheda.porta"))
    prova("sì e no: off e false", imp.valore("tastiera.eco_parole") is False
          and imp.valore("motori.cervello.ragionamento") == "no")
    imp3 = nuove(tmp / "v3", utente={"scheda.porta": "COMX", "servizi.openai.chiave": "segreta"},
                 macchina={"predefinite": {"tastiera.tasto_grillo": "ins", "servizi.openai.chiave": "x",
                                           "inventata.da.me": 1}})
    prova("porta scritta male: rifiutata", imp3.valore("scheda.porta") == "auto" and "scheda.porta" in imp3.problemi)
    prova("chiave nel file dell'utente: ignorata", imp3.valore("servizi.openai.chiave") == ""
          and "servizi.openai.chiave" in imp3.problemi)
    prova("chiave o nome sconosciuto nei criteri: ignorati, il resto vale",
          imp3.valore("tastiera.tasto_grillo") == "ins" and "_criteri" in imp3.problemi, imp3.problemi.get("_criteri", ""))


def aggiornamenti(tmp: Path) -> None:
    imp = nuove(tmp / "ag1")
    prova("aggiornamenti: predefinito «chiedi»", imp.valore("aggiornamenti.modo") == "chiedi")
    imp = nuove(tmp / "ag2", macchina={"bloccate": {"aggiornamenti.modo": "spento"}})
    prova("aggiornamenti: l'amministratore può spegnerli", imp.valore("aggiornamenti.modo") == "spento"
          and imp.origine("aggiornamenti.modo") == "bloccata")
    imp = nuove(tmp / "ag3", utente={"aggiornamenti.modo": "tutto"})
    prova("aggiornamenti: una scelta che non esiste vale il predefinito", imp.valore("aggiornamenti.modo") == "chiedi"
          and "aggiornamenti.modo" in imp.problemi)


def scrittura(tmp: Path) -> None:
    c = CassaforteFinta()
    imp = nuove(tmp / "s1", macchina={"bloccate": {"motori.cervello.servizio": "openai"}}, cassaforte=c)
    v = imp.imposta("lettore.velocita", "12")
    dati = json.loads(imp.file_utente.read_text("utf-8"))
    prova("imposta: salva il valore convertito e nel limite", v == 10 and dati["valori"] == {"lettore.velocita": 10}, str(dati))
    try:
        imp.imposta("motori.cervello.servizio", "openai")
        prova("imposta: una bloccata si rifiuta", False)
    except I.Bloccata as e:
        prova("imposta: una bloccata si rifiuta", True, str(e))
    try:
        imp.imposta("lettore.motore", "pippo")
        prova("imposta: un valore sbagliato si rifiuta e il file resta", False)
    except ValueError:
        dopo = json.loads(imp.file_utente.read_text("utf-8"))
        prova("imposta: un valore sbagliato si rifiuta e il file resta", dopo == dati)
    imp.imposta("servizi.openai.chiave", " sk-prova ")
    testo = imp.file_utente.read_text("utf-8")
    prova("imposta: la chiave va nelle credenziali, non nel file",
          c.dati.get("servizi.openai.chiave") == "sk-prova" and "sk-prova" not in testo
          and imp.origine("servizi.openai.chiave") == "credenziali")
    imp.ripristina("lettore.velocita")
    imp.ripristina("servizi.openai.chiave")
    prova("ripristina: torna al predefinito", imp.valore("lettore.velocita") == 3
          and imp.origine("servizi.openai.chiave") == "manca")
    prova("nessun file temporaneo lasciato", not list(imp.file_utente.parent.glob("*.tmp")))
    # Un'altra versione ha scritto un'impostazione che questa non conosce: non si perde salvando.
    scrivi_json(imp.file_utente, {"versione": 2, "valori": {"futura.cosa": 1}, "altro": {"x": 1}})
    imp.ricarica()
    imp.imposta("lettore.volume", 50)
    dati = json.loads(imp.file_utente.read_text("utf-8"))
    prova("salvando non si perdono le cose sconosciute", dati["valori"].get("futura.cosa") == 1
          and dati.get("altro") == {"x": 1} and dati["valori"]["lettore.volume"] == 50, str(dati))


def file_rovinato(tmp: Path) -> None:
    f = tmp / "r1" / "utente" / "impostazioni.json"
    f.parent.mkdir(parents=True)
    f.write_text("{ non è json", encoding="utf-8")
    imp = I.Impostazioni(f, [], ambiente={}, credenziali=CassaforteFinta())
    messi_da_parte = list(f.parent.glob("impostazioni.json.rotto-*"))
    prova("file rovinato: messo da parte, valgono i predefiniti", not f.exists() and len(messi_da_parte) == 1
          and imp.valore("lettore.velocita") == 3 and imp.note, "; ".join(imp.note))


def motori(tmp: Path) -> None:
    from grillo import provider

    def profili(amb: dict, cassaforte=None):
        vecchie = I.IMPOSTAZIONI
        I.IMPOSTAZIONI = nuove(tmp / f"m{len(esiti)}", ambiente=amb, cassaforte=cassaforte)
        provider._profili.clear()
        try:
            return {r: provider._leggi(r) for r in ("cervello", "decisore", "vista")}
        except SystemExit as e:
            return str(e)
        finally:
            I.IMPOSTAZIONI = vecchie
            provider._profili.clear()

    p = profili({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_MODEL": "m0"})
    prova("motori: con la sola chiave del servizio", isinstance(p, dict)
          and all((x.provider, x.modello, x.api_key, x.ragionamento) == ("openai", "m0", "g", True) for x in p.values()))
    p = profili({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_API_KEY": "l", "VISION_API_KEY": "v", "LLM_MODEL": "M",
                 "VISION_REASONING": "no"})
    prova("motori: ruolo, poi cervello, poi servizio", isinstance(p, dict) and
          (p["cervello"].api_key, p["decisore"].api_key, p["vista"].api_key, p["vista"].modello,
           p["vista"].ragionamento, p["cervello"].ragionamento) == ("l", "l", "v", "M", False, True))
    p = profili({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_API_KEY": "l", "LLM_MODEL": "M", "DECIDER_PROVIDER": "ollama", "DECIDER_MODEL": "qwen"})
    prova("motori: un decisore diverso non prende le variabili del cervello", isinstance(p, dict)
          and (p["decisore"].provider, p["decisore"].api_key, p["decisore"].base_url) == ("ollama", "locale",
                                                                                         "http://127.0.0.1:11434/v1"))
    p = profili({"LLM_PROVIDER": "openai", "LLM_MODEL": "M"})
    prova("motori: chiave mancante ferma Grillo con un messaggio chiaro", isinstance(p, str) and "chiave di OpenAI" in p, p)
    p = profili({"LLM_PROVIDER": "openruoter", "OPENROUTER_API_KEY": "o"})
    prova("motori: servizio scritto male ferma Grillo", isinstance(p, str) and "openruoter" in p, p)
    p = profili({"LLM_PROVIDER": "openrouter", "OPENROUTER_API_KEY": "o"})
    prova("motori: modello mancante ferma Grillo", isinstance(p, str) and "modello" in p, p)
    c = CassaforteFinta()
    c.dati["servizi.openai.chiave"] = "dalla-cassaforte"
    p = profili({"LLM_PROVIDER": "openai", "LLM_MODEL": "M"}, cassaforte=c)
    prova("motori: la chiave dalla Gestione credenziali", isinstance(p, dict) and p["cervello"].api_key == "dalla-cassaforte")


def importazione(tmp: Path) -> None:
    env = tmp / "i1" / ".env"
    env.parent.mkdir(parents=True)
    env.write_text("# prova\nOPENAI_API_KEY=chiave-g\nOPENAI_MODEL=m0\nDECIDER=llm\nLETTORE_VELOCITA=99\n"
                   "LETTORE_MOTORE=pippo\nRIZZO_URL=http://x\nMIC_DEVICE=\nTYPESAFE_API_KEY=\n", encoding="utf-8")
    c = CassaforteFinta()
    imp = nuove(tmp / "i1", cassaforte=c, ambiente={})
    prova("importazione: da fare la prima volta", imp.da_importare(env))
    esito = imp.importa_env(env)
    dati = json.loads(imp.file_utente.read_text("utf-8"))
    prova("importazione: valori nel file, chiave nelle credenziali, RIZZO_URL ignorata",
          dati["valori"] == {"servizi.openai.modello": "m0", "decisore.motore": "llm", "lettore.velocita": 10}
          and c.dati == {"servizi.openai.chiave": "chiave-g"} and esito["ignorate"] == ["RIZZO_URL"]
          and "chiave-g" not in imp.file_utente.read_text("utf-8"), json.dumps(esito, ensure_ascii=False))
    prova("importazione: un valore sbagliato si scarta e si dice", len(esito["scartate"]) == 1
          and "LETTORE_MOTORE" in esito["scartate"][0])
    prova("importazione: il numero fuori limite si salva al limite", imp.valore("lettore.velocita") == 10)
    prova("importazione: poi non si rifà", not imp.da_importare(env))
    env.write_text(env.read_text("utf-8") + "LETTORE_VOLUME=50\n", encoding="utf-8")
    prova("importazione: si rifà se il .env cambia", imp.da_importare(env))


def avvio_installato(tmp: Path) -> None:
    """_apri() come in un pacchetto installato: niente .git accanto al codice."""
    pacchetto = tmp / "a1" / "Grillo"
    pacchetto.mkdir(parents=True)
    (pacchetto / ".env").write_text("OPENAI_API_KEY=chiave-pacchetto\nLETTORE_VOLUME=70\n", encoding="utf-8")
    vecchi = I.ROOT, I.SVILUPPO, os.environ.get("GRILLO_IMPOSTAZIONI"), os.environ.get("GRILLO_CRITERI")
    ambiente_prima = dict(os.environ)
    try:
        I.ROOT, I.SVILUPPO = pacchetto, False
        os.environ["GRILLO_IMPOSTAZIONI"] = str(tmp / "a1" / "AppData" / "impostazioni.json")
        os.environ["GRILLO_CRITERI"] = "nessuno"
        os.environ.pop("LETTORE_VOLUME", None)
        c = CassaforteFinta()
        imp = I._apri(credenziali=c)
        prova("avvio installato: il primo importa il .env", c.dati.get("servizi.openai.chiave") == "chiave-pacchetto"
              and imp.valore("lettore.volume") == 70 and imp.origine("lettore.volume") == "utente"
              and any("Importato" in n for n in imp.note), "; ".join(imp.note))
        imp = I._apri(credenziali=c)
        prova("avvio installato: il secondo non lo rilegge", not imp.note and "LETTORE_VOLUME" not in os.environ
              and imp.valore("lettore.volume") == 70)
        (pacchetto / ".env").write_text("OPENAI_API_KEY=chiave-nuova\nLETTORE_VOLUME=60\n", encoding="utf-8")
        rotta = CassaforteFinta(rotta=True)
        imp = I._apri(credenziali=rotta)
        prova("avvio installato: se le credenziali non vanno, vale il .env come prima",
              os.environ.get("LETTORE_VOLUME") == "60" and imp.valore("lettore.volume") == 60
              and any("non riuscita" in n for n in imp.note), "; ".join(imp.note))
    finally:
        I.ROOT, I.SVILUPPO = vecchi[0], vecchi[1]
        os.environ.clear()
        os.environ.update(ambiente_prima)


def credenziali_vere() -> None:
    """La Gestione credenziali di Windows, con un nome di prova che poi si cancella."""
    c = I.Credenziali("GrilloProva:")
    k = "servizi.openai.chiave"
    try:
        c.cancella(k)
        prima = c.leggi(k)
        c.scrivi(k, "chiave-àè-✓-" + "x" * 200)
        letta = c.leggi(k)
        c.scrivi(k, "seconda")
        seconda = c.leggi(k)
        c.cancella(k)
        prova("credenziali vere: scrivi, rileggi, sostituisci, cancella",
              (prima, letta, seconda, c.leggi(k)) == ("", "chiave-àè-✓-" + "x" * 200, "seconda", ""))
    except Exception as e:
        prova("credenziali vere: scrivi, rileggi, sostituisci, cancella", False, f"{type(e).__name__}: {e}")
    finally:
        try:
            c.cancella(k)
        except Exception:
            pass


def costo() -> None:
    # Quello che il modulo fa all'avvio: lo schema, poi file, criteri e .env. Non l'import dei moduli
    # standard (json, logging...), che il lettore carica comunque, né la compilazione del sorgente
    # (succede solo dove i .pyc non si scrivono, come con PYTHONDONTWRITEBYTECODE).
    ms = []
    for _ in range(7):
        t = time.perf_counter()
        I._schema()
        I._apri()
        ms.append((time.perf_counter() - t) * 1000)
    ms.sort()
    prova("costo: schema e apertura sotto i 10 ms", ms[3] < 10, f"mediana {ms[3]:.1f} ms")
    imp = I.IMPOSTAZIONI
    t = time.perf_counter()
    for _ in range(10000):
        imp.valore("lettore.velocita")
    us = (time.perf_counter() - t) * 100
    prova("costo: una lettura sotto i 20 µs", us < 20, f"{us:.1f} µs")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="grillo-prove-") as d:
        tmp = Path(d)
        schema()
        precedenza(tmp)
        valori(tmp)
        scrittura(tmp)
        file_rovinato(tmp)
        motori(tmp)
        aggiornamenti(tmp)
        importazione(tmp)
        avvio_installato(tmp)
    credenziali_vere()
    costo()
    for nome, ok, dettaglio in esiti:
        print(f"{'ok ' if ok else 'NO '} {nome}" + (f"  [{dettaglio}]" if dettaglio else ""))
    falliti = sum(not ok for _, ok, _ in esiti)
    print(f"\n{len(esiti) - falliti} su {len(esiti)}")
    sys.exit(1 if falliti else 0)


if __name__ == "__main__":
    main()
