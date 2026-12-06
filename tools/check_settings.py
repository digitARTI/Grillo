# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove delle impostazioni (fase 1 di PIANO_APPLICAZIONE_UNICA.md): precedenza, criteri, valori
fuori dai limiti, chiavi mancanti, importazione del .env, file rovinato.

    .venv\\Scripts\\python tools\\check_settings.py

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

from grillo import settings as I  # noqa: E402

outcomes: list[tuple[str, bool, str]] = []


def trial(name: str, ok: bool, detail_text: str = "") -> None:
    outcomes.append((name, bool(ok), detail_text))


class FakeVault(I.Credentials):
    def __init__(self, broken: bool = False):
        super().__init__("Finta:")
        self.data: dict[str, str] = {}
        self.broken = broken

    def read(self, key: str) -> str:
        return self.data.get(key, "")

    def write(self, key: str, value: str) -> None:
        if self.broken:
            raise OSError("cassaforte non disponibile")
        if value:
            self.data[key] = value
        else:
            self.data.pop(key, None)

    def delete(self, key: str) -> None:
        self.data.pop(key, None)


def write_json(f: Path, data) -> Path:
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return f


def new(folder: Path, user=None, package=None, machine=None, environment=None, vault=None):
    fu = folder / "utente" / "impostazioni.json"
    if user is not None:
        write_json(fu, {"versione": 1, "valori": user})
    fp = folder / "pacchetto" / "criteri.json"
    fm = folder / "macchina" / "criteri.json"
    if package is not None:
        write_json(fp, package)
    if machine is not None:
        write_json(fm, machine)
    return I.Settings(fu, [fp, fm], environment=environment or {}, credentials=vault or FakeVault())


def schema() -> None:
    today = ["LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_BASE_URL", "LLM_REASONING",
            "DECIDER_PROVIDER", "DECIDER_API_KEY", "DECIDER_MODEL", "DECIDER_BASE_URL", "DECIDER_REASONING",
            "VISION_PROVIDER", "VISION_API_KEY", "VISION_MODEL", "VISION_BASE_URL", "VISION_REASONING",
            "OPENAI_API_KEY", "OPENAI_MODEL", "OPENROUTER_API_KEY", "OLLAMA_BASE_URL",
            "WHISPER_MODEL", "MIC_DEVICE",  # trascrizione e voce solo sul PC: niente STT_BACKEND
            "TTS_BACKEND", "KOKORO_VOICE", "PIPER_VOICE",
            "DECIDER", "DECIDER_TIMEOUT", "TYPESAFE_URL", "TYPESAFE_API_KEY", "JEV_MODEL", "OCR_ENGINE",
            "SERIAL_PORT", "LETTORE_MOTORE", "LETTORE_VELOCITA", "LETTORE_VOLUME", "LETTORE_PIPER",
            "LETTORE_VOCE", "GRILLO_OVERLAY_TEMA"]
    missing = [v for v in today if v not in I._BY_VARIABLE]
    trial("schema: ci sono tutte le variabili di oggi", not missing, f"mancano {missing}" if missing else
          f"{len(today)} variabili, {len(I.SCHEMA)} impostazioni")
    example = re.findall(r"(?m)^#?\s*([A-Z][A-Z0-9_]+)=", (ROOT / ".env.example").read_text("utf-8"))
    missing = [v for v in example if v not in I._BY_VARIABLE]
    trial("schema: c'è tutto .env.example", not missing, f"mancano {missing}" if missing else f"{len(example)} variabili")
    broken_list = []
    for spec in I.SCHEMA.values():
        if spec.category not in I.CATEGORIES:
            broken_list.append(f"{spec.key}: categoria {spec.category}")
        if spec.choice_names and len(spec.choice_names) != len(spec.choices):
            broken_list.append(f"{spec.key}: nomi_scelte")
        if spec.kind != "segreto":
            try:
                v, notice = spec.convert(spec.default)
                if v != spec.default or notice:
                    broken_list.append(f"{spec.key}: il predefinito non è valido ({v!r})")
            except ValueError as e:
                broken_list.append(f"{spec.key}: {e}")
    trial("schema: predefiniti validi, categorie e scelte coerenti", not broken_list, "; ".join(broken_list))


def precedence(tmp: Path) -> None:
    k = "lettore.velocita"
    cases = [
        ("predefinito dello schema", {}, 3, "predefinita"),
        ("criteri del pacchetto", {"package": {"predefinite": {k: 4}}}, 4, "criteri"),
        ("criteri della macchina sul pacchetto", {"package": {"predefinite": {k: 4}},
                                                  "machine": {"predefinite": {k: 5}}}, 5, "criteri"),
        ("utente sui criteri", {"machine": {"predefinite": {k: 5}}, "user": {k: 6}}, 6, "utente"),
        ("ambiente sull'utente", {"user": {k: 6}, "environment": {"LETTORE_VELOCITA": "7"}}, 7, "ambiente"),
        ("variabile vuota non conta", {"user": {k: 6}, "environment": {"LETTORE_VELOCITA": " "}}, 6, "utente"),
        ("bloccata su tutto", {"user": {k: 6}, "environment": {"LETTORE_VELOCITA": "7"},
                               "machine": {"bloccate": {k: 8}}}, 8, "bloccata"),
        ("bloccata del pacchetto, la macchina la cambia", {"package": {"bloccate": {k: 8}},
                                                          "machine": {"bloccate": {k: 9}}}, 9, "bloccata"),
    ]
    for n, (name, kw, expected, origin) in enumerate(cases):
        spec = new(tmp / f"p{n}", **kw)
        v, o = spec.value(k), spec.origin(k)
        trial(f"precedenza: {name}", (v, o) == (expected, origin), f"{v} da {o}")


def values(tmp: Path) -> None:
    spec = new(tmp / "v1", user={"lettore.velocita": 15, "lettore.volume": "abc", "lettore.motore": "SAPI",
                                    "decisore.motore": "llm", "motori.cervello.servizio": "OpenRouter",
                                    "scheda.porta": "com7", "tastiera.eco_parole": "off",
                                    "motori.cervello.ragionamento": "false"},
                environment={"LETTORE_VOLUME": "-5"})
    trial("limiti: 15 diventa 10, con l'avviso", spec.value("lettore.velocita") == 10 and "lettore.velocita" in spec.problems,
          spec.problems.get("lettore.velocita", ""))
    trial("limiti: -5 dall'ambiente diventa 0", spec.value("lettore.volume") == 0, str(spec.value("lettore.volume")))
    settings2 = new(tmp / "v2", user={"lettore.volume": "abc", "lettore.velocita": 3.5, "lettore.motore": "pippo"},
                 package={"predefinite": {"lettore.volume": 80}})
    trial("tipo sbagliato: si salta e vale il livello sotto", settings2.value("lettore.volume") == 80
          and settings2.origin("lettore.volume") == "criteri" and "lettore.volume" in settings2.problems,
          settings2.problems.get("lettore.volume", ""))
    trial("intero con la virgola: rifiutato", settings2.value("lettore.velocita") == 3 and "lettore.velocita" in settings2.problems,
          settings2.problems.get("lettore.velocita", ""))
    trial("scelta che non esiste: predefinito", settings2.value("lettore.motore") == "piper", settings2.problems.get("lettore.motore", ""))
    trial("alias: SAPI è sapi5", (spec.value("lettore.motore"), spec.value("decisore.motore")) == ("sapi5", "llm"))
    trial("scelte senza maiuscole: OpenRouter", spec.value("motori.cervello.servizio") == "openrouter")
    trial("porta: com7 diventa COM7", spec.value("scheda.porta") == "COM7", spec.value("scheda.porta"))
    trial("sì e no: off e false", spec.value("tastiera.eco_parole") is False
          and spec.value("motori.cervello.ragionamento") == "no")
    settings3 = new(tmp / "v3", user={"scheda.porta": "COMX", "servizi.openai.chiave": "segreta"},
                 machine={"predefinite": {"tastiera.tasto_grillo": "ins", "servizi.openai.chiave": "x",
                                           "inventata.da.me": 1}})
    trial("porta scritta male: rifiutata", settings3.value("scheda.porta") == "auto" and "scheda.porta" in settings3.problems)
    trial("chiave nel file dell'utente: ignorata", settings3.value("servizi.openai.chiave") == ""
          and "servizi.openai.chiave" in settings3.problems)
    trial("chiave o nome sconosciuto nei criteri: ignorati, il resto vale",
          settings3.value("tastiera.tasto_grillo") == "ins" and "_criteri" in settings3.problems, settings3.problems.get("_criteri", ""))


def updates(tmp: Path) -> None:
    spec = new(tmp / "ag1")
    trial("aggiornamenti: predefinito «chiedi»", spec.value("aggiornamenti.modo") == "chiedi")
    spec = new(tmp / "ag2", machine={"bloccate": {"aggiornamenti.modo": "spento"}})
    trial("aggiornamenti: l'amministratore può spegnerli", spec.value("aggiornamenti.modo") == "spento"
          and spec.origin("aggiornamenti.modo") == "bloccata")
    spec = new(tmp / "ag3", user={"aggiornamenti.modo": "tutto"})
    trial("aggiornamenti: una scelta che non esiste vale il predefinito", spec.value("aggiornamenti.modo") == "chiedi"
          and "aggiornamenti.modo" in spec.problems)


def typing(tmp: Path) -> None:
    c = FakeVault()
    spec = new(tmp / "s1", machine={"bloccate": {"motori.cervello.servizio": "openai"}}, vault=c)
    v = spec.set("lettore.velocita", "12")
    data = json.loads(spec.user_file.read_text("utf-8"))
    trial("imposta: salva il valore convertito e nel limite", v == 10 and data["valori"] == {"lettore.velocita": 10}, str(data))
    try:
        spec.set("motori.cervello.servizio", "openai")
        trial("imposta: una bloccata si rifiuta", False)
    except I.Locked as e:
        trial("imposta: una bloccata si rifiuta", True, str(e))
    try:
        spec.set("lettore.motore", "pippo")
        trial("imposta: un valore sbagliato si rifiuta e il file resta", False)
    except ValueError:
        after = json.loads(spec.user_file.read_text("utf-8"))
        trial("imposta: un valore sbagliato si rifiuta e il file resta", after == data)
    spec.set("servizi.openai.chiave", " sk-prova ")
    text = spec.user_file.read_text("utf-8")
    trial("imposta: la chiave va nelle credenziali, non nel file",
          c.data.get("servizi.openai.chiave") == "sk-prova" and "sk-prova" not in text
          and spec.origin("servizi.openai.chiave") == "credenziali")
    spec.reset("lettore.velocita")
    spec.reset("servizi.openai.chiave")
    trial("ripristina: torna al predefinito", spec.value("lettore.velocita") == 3
          and spec.origin("servizi.openai.chiave") == "manca")
    trial("nessun file temporaneo lasciato", not list(spec.user_file.parent.glob("*.tmp")))
    # Un'altra versione ha scritto un'impostazione che questa non conosce: non si perde salvando.
    write_json(spec.user_file, {"versione": 2, "valori": {"futura.cosa": 1}, "altro": {"x": 1}})
    spec.reload()
    spec.set("lettore.volume", 50)
    data = json.loads(spec.user_file.read_text("utf-8"))
    trial("salvando non si perdono le cose sconosciute", data["valori"].get("futura.cosa") == 1
          and data.get("altro") == {"x": 1} and data["valori"]["lettore.volume"] == 50, str(data))


def corrupted_file(tmp: Path) -> None:
    f = tmp / "r1" / "utente" / "impostazioni.json"
    f.parent.mkdir(parents=True)
    f.write_text("{ non è json", encoding="utf-8")
    spec = I.Settings(f, [], environment={}, credentials=FakeVault())
    set_aside = list(f.parent.glob("impostazioni.json.rotto-*"))
    trial("file rovinato: messo da parte, valgono i predefiniti", not f.exists() and len(set_aside) == 1
          and spec.value("lettore.velocita") == 3 and spec.note, "; ".join(spec.note))


def engines(tmp: Path) -> None:
    from grillo import provider

    def profiles(env: dict, vault=None):
        old_cells = I.SETTINGS
        I.SETTINGS = new(tmp / f"m{len(outcomes)}", environment=env, vault=vault)
        provider._profiles.clear()
        try:
            return {r: provider._read(r) for r in ("cervello", "decisore", "vista")}
        except SystemExit as e:
            return str(e)
        finally:
            I.SETTINGS = old_cells
            provider._profiles.clear()

    p = profiles({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_MODEL": "m0"})
    trial("motori: con la sola chiave del servizio", isinstance(p, dict)
          and all((x.provider, x.model, x.api_key, x.reasoning) == ("openai", "m0", "g", True) for x in p.values()))
    p = profiles({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_API_KEY": "l", "VISION_API_KEY": "v", "LLM_MODEL": "M",
                 "VISION_REASONING": "no"})
    trial("motori: ruolo, poi cervello, poi servizio", isinstance(p, dict) and
          (p["cervello"].api_key, p["decisore"].api_key, p["vista"].api_key, p["vista"].model,
           p["vista"].reasoning, p["cervello"].reasoning) == ("l", "l", "v", "M", False, True))
    p = profiles({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_API_KEY": "l", "LLM_MODEL": "M", "DECIDER_PROVIDER": "ollama", "DECIDER_MODEL": "qwen"})
    trial("motori: un decisore diverso non prende le variabili del cervello", isinstance(p, dict)
          and (p["decisore"].provider, p["decisore"].api_key, p["decisore"].base_url) == ("ollama", "locale",
                                                                                         "http://127.0.0.1:11434/v1"))
    p = profiles({"LLM_PROVIDER": "openai", "LLM_MODEL": "M"})
    trial("motori: chiave mancante ferma Grillo con un messaggio chiaro", isinstance(p, str) and "chiave di OpenAI" in p, p)
    p = profiles({"LLM_PROVIDER": "openruoter", "OPENROUTER_API_KEY": "o"})
    trial("motori: servizio scritto male ferma Grillo", isinstance(p, str) and "openruoter" in p, p)
    p = profiles({"LLM_PROVIDER": "openrouter", "OPENROUTER_API_KEY": "o"})
    trial("motori: modello mancante ferma Grillo", isinstance(p, str) and "modello" in p, p)
    c = FakeVault()
    c.data["servizi.openai.chiave"] = "dalla-cassaforte"
    p = profiles({"LLM_PROVIDER": "openai", "LLM_MODEL": "M"}, vault=c)
    trial("motori: la chiave dalla Gestione credenziali", isinstance(p, dict) and p["cervello"].api_key == "dalla-cassaforte")


def importing(tmp: Path) -> None:
    env = tmp / "i1" / ".env"
    env.parent.mkdir(parents=True)
    env.write_text("# prova\nOPENAI_API_KEY=chiave-g\nOPENAI_MODEL=m0\nDECIDER=llm\nLETTORE_VELOCITA=99\n"
                   "LETTORE_MOTORE=pippo\nRIZZO_URL=http://x\nMIC_DEVICE=\nTYPESAFE_API_KEY=\n", encoding="utf-8")
    c = FakeVault()
    spec = new(tmp / "i1", vault=c, environment={})
    trial("importazione: da fare la prima volta", spec.to_import(env))
    outcome = spec.import_env(env)
    data = json.loads(spec.user_file.read_text("utf-8"))
    trial("importazione: valori nel file, chiave nelle credenziali, RIZZO_URL ignorata",
          data["valori"] == {"servizi.openai.modello": "m0", "decisore.motore": "llm", "lettore.velocita": 10}
          and c.data == {"servizi.openai.chiave": "chiave-g"} and outcome["ignorate"] == ["RIZZO_URL"]
          and "chiave-g" not in spec.user_file.read_text("utf-8"), json.dumps(outcome, ensure_ascii=False))
    trial("importazione: un valore sbagliato si scarta e si dice", len(outcome["scartate"]) == 1
          and "LETTORE_MOTORE" in outcome["scartate"][0])
    trial("importazione: il numero fuori limite si salva al limite", spec.value("lettore.velocita") == 10)
    trial("importazione: poi non si rifà", not spec.to_import(env))
    env.write_text(env.read_text("utf-8") + "LETTORE_VOLUME=50\n", encoding="utf-8")
    trial("importazione: si rifà se il .env cambia", spec.to_import(env))


def installed_start(tmp: Path) -> None:
    """_apri() come in un pacchetto installato: niente .git accanto al codice."""
    package = tmp / "a1" / "Grillo"
    package.mkdir(parents=True)
    (package / ".env").write_text("OPENAI_API_KEY=chiave-pacchetto\nLETTORE_VOLUME=70\n", encoding="utf-8")
    old = I.ROOT, I.DEVELOPMENT, os.environ.get("GRILLO_IMPOSTAZIONI"), os.environ.get("GRILLO_CRITERI")
    environment_before = dict(os.environ)
    try:
        I.ROOT, I.DEVELOPMENT = package, False
        os.environ["GRILLO_IMPOSTAZIONI"] = str(tmp / "a1" / "AppData" / "impostazioni.json")
        os.environ["GRILLO_CRITERI"] = "nessuno"
        os.environ.pop("LETTORE_VOLUME", None)
        c = FakeVault()
        spec = I._open(credentials=c)
        trial("avvio installato: il primo importa il .env", c.data.get("servizi.openai.chiave") == "chiave-pacchetto"
              and spec.value("lettore.volume") == 70 and spec.origin("lettore.volume") == "utente"
              and any("Imported" in n for n in spec.note), "; ".join(spec.note))
        spec = I._open(credentials=c)
        trial("avvio installato: il secondo non lo rilegge", not spec.note and "LETTORE_VOLUME" not in os.environ
              and spec.value("lettore.volume") == 70)
        (package / ".env").write_text("OPENAI_API_KEY=chiave-nuova\nLETTORE_VOLUME=60\n", encoding="utf-8")
        broken = FakeVault(broken=True)
        spec = I._open(credentials=broken)
        trial("avvio installato: se le credenziali non vanno, vale il .env come prima",
              os.environ.get("LETTORE_VOLUME") == "60" and spec.value("lettore.volume") == 60
              and any("failed" in n for n in spec.note), "; ".join(spec.note))
    finally:
        I.ROOT, I.DEVELOPMENT = old[0], old[1]
        os.environ.clear()
        os.environ.update(environment_before)


def real_credentials() -> None:
    """La Gestione credenziali di Windows, con un nome di prova che poi si cancella."""
    c = I.Credentials("GrilloProva:")
    k = "servizi.openai.chiave"
    try:
        c.delete(k)
        before = c.read(k)
        c.write(k, "chiave-àè-✓-" + "x" * 200)
        was_read = c.read(k)
        c.write(k, "seconda")
        second = c.read(k)
        c.delete(k)
        trial("credenziali vere: scrivi, rileggi, sostituisci, cancella",
              (before, was_read, second, c.read(k)) == ("", "chiave-àè-✓-" + "x" * 200, "seconda", ""))
    except Exception as e:
        trial("credenziali vere: scrivi, rileggi, sostituisci, cancella", False, f"{type(e).__name__}: {e}")
    finally:
        try:
            c.delete(k)
        except Exception:
            pass


def cost() -> None:
    # Quello che il modulo fa all'avvio: lo schema, poi file, criteri e .env. Non l'import dei moduli
    # standard (json, logging...), che il lettore carica comunque, né la compilazione del sorgente
    # (succede solo dove i .pyc non si scrivono, come con PYTHONDONTWRITEBYTECODE).
    ms = []
    for _ in range(7):
        t = time.perf_counter()
        I._schema()
        I._open()
        ms.append((time.perf_counter() - t) * 1000)
    ms.sort()
    trial("costo: schema e apertura sotto i 10 ms", ms[3] < 10, f"mediana {ms[3]:.1f} ms")
    spec = I.SETTINGS
    t = time.perf_counter()
    for _ in range(10000):
        spec.value("lettore.velocita")
    us = (time.perf_counter() - t) * 100
    trial("costo: una lettura sotto i 20 µs", us < 20, f"{us:.1f} µs")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="grillo-prove-") as d:
        tmp = Path(d)
        schema()
        precedence(tmp)
        values(tmp)
        typing(tmp)
        corrupted_file(tmp)
        engines(tmp)
        updates(tmp)
        importing(tmp)
        installed_start(tmp)
    real_credentials()
    cost()
    for name, ok, detail_text in outcomes:
        print(f"{'ok ' if ok else 'NO '} {name}" + (f"  [{detail_text}]" if detail_text else ""))
    failed = sum(not ok for _, ok, _ in outcomes)
    print(f"\n{len(outcomes) - failed} su {len(outcomes)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
