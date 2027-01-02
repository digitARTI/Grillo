# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the settings: precedence, policies, values
out of bounds, missing keys, .env import, damaged file.

    .venv\\Scripts\\python tools\\check_settings.py

It touches neither the real user's file nor the .env: it works in a temporary folder with a
fake safe. One test uses the real Credential Manager, with the name «GrilloProva:...»,
and deletes it at the end. No keys, no sound, no network.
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
os.environ["GRILLO_LANGUAGE"] = "it"   # the sentences checked here are the Italian ones

from grillo import settings as I  # noqa: E402

outcomes: list[tuple[str, bool, str]] = []


NO_LOGON_SESSION = 1312   # ERROR_NO_SUCH_LOGON_SESSION
not_tried: list[tuple[str, str]] = []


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
            raise OSError("vault not available")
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
    fu = folder / "utente" / "settings.json"
    if user is not None:
        write_json(fu, {"version": 2, "values": user})
    fp = folder / "pacchetto" / "policies.json"
    fm = folder / "macchina" / "policies.json"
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
            "WHISPER_MODEL", "MIC_DEVICE",  # transcription and voice only on the PC: no STT_BACKEND
            "TTS_BACKEND", "KOKORO_VOICE", "PIPER_VOICE",
            "DECIDER", "DECIDER_TIMEOUT", "TYPESAFE_URL", "TYPESAFE_API_KEY", "JEV_MODEL", "OCR_ENGINE",
            "SERIAL_PORT", "LETTORE_MOTORE", "LETTORE_VELOCITA", "LETTORE_VOLUME", "LETTORE_PIPER",
            "LETTORE_VOCE", "GRILLO_OVERLAY_TEMA", "READER_ENGINE", "READER_RATE", "READER_VOLUME",
            "READER_PIPER_VOICE", "READER_VOICE", "GRILLO_OVERLAY_THEME"]
    missing = [v for v in today if v not in I._BY_VARIABLE]
    trial("schema: all of today's variables are there", not missing, f"missing {missing}" if missing else
          f"{len(today)} variables, {len(I.SCHEMA)} settings")
    example = re.findall(r"(?m)^#?\s*([A-Z][A-Z0-9_]+)=", (ROOT / ".env.example").read_text("utf-8"))
    missing = [v for v in example if v not in I._BY_VARIABLE]
    trial("schema: everything in .env.example is there", not missing, f"missing {missing}" if missing else f"{len(example)} variables")
    broken_list = []
    for spec in I.SCHEMA.values():
        if spec.category not in I.CATEGORIES:
            broken_list.append(f"{spec.key}: category {spec.category}")
        if spec.choice_names and len(spec.choice_names) != len(spec.choices):
            broken_list.append(f"{spec.key}: choice_names")
        if spec.kind != "segreto":
            try:
                v, notice = spec.convert(spec.default)
                if v != spec.default or notice:
                    broken_list.append(f"{spec.key}: the default is not valid ({v!r})")
            except ValueError as e:
                broken_list.append(f"{spec.key}: {e}")
    trial("schema: valid defaults, consistent categories and choices", not broken_list, "; ".join(broken_list))


def precedence(tmp: Path) -> None:
    k = "reader.rate"
    cases = [
        ("default of the schema", {}, 3, "predefinita"),
        ("package policies", {"package": {"defaults": {k: 4}}}, 4, "criteri"),
        ("machine policies over the package", {"package": {"defaults": {k: 4}},
                                                  "machine": {"defaults": {k: 5}}}, 5, "criteri"),
        ("user over the policies", {"machine": {"defaults": {k: 5}}, "user": {k: 6}}, 6, "utente"),
        ("environment over the user", {"user": {k: 6}, "environment": {"LETTORE_VELOCITA": "7"}}, 7, "ambiente"),
        ("empty variable does not count", {"user": {k: 6}, "environment": {"LETTORE_VELOCITA": " "}}, 6, "utente"),
        ("locked over everything", {"user": {k: 6}, "environment": {"LETTORE_VELOCITA": "7"},
                               "machine": {"locked": {k: 8}}}, 8, "bloccata"),
        ("package lock, the machine changes it", {"package": {"locked": {k: 8}},
                                                          "machine": {"locked": {k: 9}}}, 9, "bloccata"),
    ]
    for n, (name, kw, expected, origin) in enumerate(cases):
        spec = new(tmp / f"p{n}", **kw)
        v, o = spec.value(k), spec.origin(k)
        trial(f"precedence: {name}", (v, o) == (expected, origin), f"{v} from {o}")


def values(tmp: Path) -> None:
    spec = new(tmp / "v1", user={"reader.rate": 15, "reader.volume": "abc", "reader.engine": "SAPI",
                                    "decider.engine": "llm", "engines.brain.service": "OpenRouter",
                                    "board.port": "com7", "keyboard.echo_words": "off",
                                    "engines.brain.reasoning": "false"},
                environment={"LETTORE_VOLUME": "-5"})
    trial("limits: 15 becomes 10, with the notice", spec.value("reader.rate") == 10 and "reader.rate" in spec.problems,
          spec.problems.get("reader.rate", ""))
    # Never 0: with a silent reader there is no going back by voice.
    trial("limits: -5 from the environment becomes 10, the lowest volume", spec.value("reader.volume") == 10,
          str(spec.value("reader.volume")))
    settings2 = new(tmp / "v2", user={"reader.volume": "abc", "reader.rate": 3.5, "reader.engine": "pippo"},
                 package={"defaults": {"reader.volume": 80}})
    trial("wrong type: skipped, the level below applies", settings2.value("reader.volume") == 80
          and settings2.origin("reader.volume") == "criteri" and "reader.volume" in settings2.problems,
          settings2.problems.get("reader.volume", ""))
    trial("integer with a decimal comma: rejected", settings2.value("reader.rate") == 3 and "reader.rate" in settings2.problems,
          settings2.problems.get("reader.rate", ""))
    trial("choice that does not exist: default", settings2.value("reader.engine") == I.SCHEMA["reader.engine"].default,
          settings2.problems.get("reader.engine", ""))
    trial("alias: SAPI is sapi5", (spec.value("reader.engine"), spec.value("decider.engine")) == ("sapi5", "llm"))
    trial("choices ignore case: OpenRouter", spec.value("engines.brain.service") == "openrouter")
    trial("port: com7 becomes COM7", spec.value("board.port") == "COM7", spec.value("board.port"))
    trial("yes and no: off and false", spec.value("keyboard.echo_words") is False
          and spec.value("engines.brain.reasoning") == "no")
    settings3 = new(tmp / "v3", user={"board.port": "COMX", "services.openai.key": "segreta"},
                 machine={"defaults": {"keyboard.grillo_key": "insert", "services.openai.key": "x",
                                           "inventata.da.me": 1}})
    trial("badly written port: rejected", settings3.value("board.port") == "auto" and "board.port" in settings3.problems)
    trial("key in the user file: ignored", settings3.value("services.openai.key") == ""
          and "services.openai.key" in settings3.problems)
    trial("unknown key or name in the policies: ignored, the rest applies",
          settings3.value("keyboard.grillo_key") == "insert" and "_criteri" in settings3.problems, settings3.problems.get("_criteri", ""))


def updates(tmp: Path) -> None:
    spec = new(tmp / "ag1")
    trial("updates: default «ask»", spec.value("updates.mode") == "ask")
    spec = new(tmp / "ag2", machine={"locked": {"updates.mode": "off"}})
    trial("updates: the administrator can turn them off", spec.value("updates.mode") == "off"
          and spec.origin("updates.mode") == "bloccata")
    spec = new(tmp / "ag3", user={"updates.mode": "tutto"})
    trial("updates: a choice that does not exist gets the default", spec.value("updates.mode") == "ask"
          and "updates.mode" in spec.problems)


def typing(tmp: Path) -> None:
    c = FakeVault()
    spec = new(tmp / "s1", machine={"locked": {"engines.brain.service": "openai"}}, vault=c)
    v = spec.set("reader.rate", "12")
    data = json.loads(spec.user_file.read_text("utf-8"))
    trial("set: saves the converted value, within the limit", v == 10 and data["values"] == {"reader.rate": 10}, str(data))
    try:
        spec.set("engines.brain.service", "openai")
        trial("set: a locked one is refused", False)
    except I.Locked as e:
        trial("set: a locked one is refused", True, str(e))
    try:
        spec.set("reader.engine", "pippo")
        trial("set: a wrong value is refused and the file stays", False)
    except ValueError:
        after = json.loads(spec.user_file.read_text("utf-8"))
        trial("set: a wrong value is refused and the file stays", after == data)
    spec.set("services.openai.key", " sk-prova ")
    text = spec.user_file.read_text("utf-8")
    trial("set: the key goes into the credentials, not the file",
          c.data.get("services.openai.key") == "sk-prova" and "sk-prova" not in text
          and spec.origin("services.openai.key") == "credenziali")
    spec.reset("reader.rate")
    spec.reset("services.openai.key")
    trial("reset: back to the default", spec.value("reader.rate") == 3
          and spec.origin("services.openai.key") == "manca")
    trial("no temporary file left behind", not list(spec.user_file.parent.glob("*.tmp")))
    # Another version wrote a setting this one does not know: it is not lost on saving.
    write_json(spec.user_file, {"version": 2, "values": {"futura.cosa": 1}, "altro": {"x": 1}})
    spec.reload()
    spec.set("reader.volume", 50)
    data = json.loads(spec.user_file.read_text("utf-8"))
    trial("saving does not lose unknown things", data["values"].get("futura.cosa") == 1
          and data.get("altro") == {"x": 1} and data["values"]["reader.volume"] == 50, str(data))


def corrupted_file(tmp: Path) -> None:
    f = tmp / "r1" / "utente" / "settings.json"
    f.parent.mkdir(parents=True)
    f.write_text("{ non è json", encoding="utf-8")
    spec = I.Settings(f, [], environment={}, credentials=FakeVault())
    set_aside = list(f.parent.glob("settings.json.damaged-*"))
    # On the Mac the new file starts with the mark of first_run.py: the assistant is not turned on in the person's place.
    new = json.loads(f.read_text("utf-8"))["values"] == {"general.old_defaults_kept": True} if f.exists() else False
    trial("damaged file: set aside, the defaults apply", new is (sys.platform == "darwin") and len(set_aside) == 1
          and spec.value("reader.rate") == 3 and spec.note, "; ".join(spec.note))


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
    trial("engines: with only the service key", isinstance(p, dict)
          and all((x.provider, x.model, x.api_key, x.reasoning) == ("openai", "m0", "g", True) for x in p.values()))
    p = profiles({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_API_KEY": "l", "VISION_API_KEY": "v", "LLM_MODEL": "M",
                 "VISION_REASONING": "no"})
    trial("engines: role, then brain, then service", isinstance(p, dict) and
          (p["cervello"].api_key, p["decisore"].api_key, p["vista"].api_key, p["vista"].model,
           p["vista"].reasoning, p["cervello"].reasoning) == ("l", "l", "v", "M", False, True))
    p = profiles({"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "g", "LLM_API_KEY": "l", "LLM_MODEL": "M", "DECIDER_PROVIDER": "ollama", "DECIDER_MODEL": "qwen"})
    trial("engines: a different decider does not take the brain variables", isinstance(p, dict)
          and (p["decisore"].provider, p["decisore"].api_key, p["decisore"].base_url) == ("ollama", "locale",
                                                                                         "http://127.0.0.1:11434/v1"))
    p = profiles({"LLM_PROVIDER": "openai", "LLM_MODEL": "M"})
    trial("engines: a missing key stops Grillo with a clear message", isinstance(p, str) and "chiave di OpenAI" in p, p)
    p = profiles({"LLM_PROVIDER": "openruoter", "OPENROUTER_API_KEY": "o"})
    trial("engines: a badly written service stops Grillo", isinstance(p, str) and "openruoter" in p, p)
    p = profiles({"LLM_PROVIDER": "openrouter", "OPENROUTER_API_KEY": "o"})
    trial("engines: a missing model stops Grillo", isinstance(p, str) and "modello" in p, p)
    c = FakeVault()
    c.data["services.openai.key"] = "dalla-cassaforte"
    p = profiles({"LLM_PROVIDER": "openai", "LLM_MODEL": "M"}, vault=c)
    trial("engines: the key from Credential Manager", isinstance(p, dict) and p["cervello"].api_key == "dalla-cassaforte")


def importing(tmp: Path) -> None:
    env = tmp / "i1" / ".env"
    env.parent.mkdir(parents=True)
    env.write_text("# prova\nOPENAI_API_KEY=chiave-g\nOPENAI_MODEL=m0\nDECIDER=llm\nLETTORE_VELOCITA=99\n"
                   "LETTORE_MOTORE=pippo\nRIZZO_URL=http://x\nMIC_DEVICE=\nTYPESAFE_API_KEY=\n", encoding="utf-8")
    c = FakeVault()
    spec = new(tmp / "i1", vault=c, environment={})
    trial("import: to do the first time", spec.to_import(env))
    outcome = spec.import_env(env)
    data = json.loads(spec.user_file.read_text("utf-8"))
    trial("import: values in the file, key in the credentials, RIZZO_URL ignored",
          data["values"] == {"services.openai.model": "m0", "decider.engine": "llm", "reader.rate": 10}
          and c.data == {"services.openai.key": "chiave-g"} and outcome["ignorate"] == ["RIZZO_URL"]
          and "chiave-g" not in spec.user_file.read_text("utf-8"), json.dumps(outcome, ensure_ascii=False))
    trial("import: a wrong value is discarded and reported", len(outcome["scartate"]) == 1
          and "LETTORE_MOTORE" in outcome["scartate"][0])
    trial("import: an out-of-limit number is saved at the limit", spec.value("reader.rate") == 10)
    trial("import: then it is not redone", not spec.to_import(env))
    env.write_text(env.read_text("utf-8") + "LETTORE_VOLUME=50\n", encoding="utf-8")
    trial("import: redone if the .env changes", spec.to_import(env))


def installed_start(tmp: Path) -> None:
    """_open() as in an installed package: no .git next to the code."""
    package = tmp / "a1" / "Grillo"
    package.mkdir(parents=True)
    (package / ".env").write_text("OPENAI_API_KEY=chiave-pacchetto\nLETTORE_VOLUME=70\n", encoding="utf-8")
    old = I.ROOT, I.DEVELOPMENT, os.environ.get("GRILLO_SETTINGS"), os.environ.get("GRILLO_POLICIES")
    environment_before = dict(os.environ)
    try:
        I.ROOT, I.DEVELOPMENT = package, False
        os.environ["GRILLO_SETTINGS"] = str(tmp / "a1" / "AppData" / "settings.json")
        os.environ["GRILLO_POLICIES"] = "none"
        os.environ.pop("LETTORE_VOLUME", None)
        c = FakeVault()
        spec = I._open(credentials=c)
        trial("installed start: the first imports the .env", c.data.get("services.openai.key") == "chiave-pacchetto"
              and spec.value("reader.volume") == 70 and spec.origin("reader.volume") == "utente"
              and any("Imported" in n for n in spec.note), "; ".join(spec.note))
        spec = I._open(credentials=c)
        trial("installed start: the second does not reread it", not spec.note and "LETTORE_VOLUME" not in os.environ
              and spec.value("reader.volume") == 70)
        (package / ".env").write_text("OPENAI_API_KEY=chiave-nuova\nLETTORE_VOLUME=60\n", encoding="utf-8")
        broken = FakeVault(broken=True)
        spec = I._open(credentials=broken)
        trial("installed start: if the credentials fail, the .env applies as before",
              os.environ.get("LETTORE_VOLUME") == "60" and spec.value("reader.volume") == 60
              and any("failed" in n for n in spec.note), "; ".join(spec.note))
    finally:
        I.ROOT, I.DEVELOPMENT = old[0], old[1]
        os.environ.clear()
        os.environ.update(environment_before)


def real_credentials() -> None:
    """The Windows Credential Manager, with a test name that is then deleted."""
    name = "real credentials: write, reread, replace, delete"
    c = I.Credentials("GrilloProva:")
    k = "services.openai.key"
    try:
        c.delete(k)
        before = c.read(k)
        c.write(k, "chiave-àè-✓-" + "x" * 200)
        was_read = c.read(k)
        c.write(k, "seconda")
        second = c.read(k)
        c.delete(k)
        trial(name, (before, was_read, second, c.read(k)) == ("", "chiave-àè-✓-" + "x" * 200, "seconda", ""))
    except Exception as e:
        if getattr(e, "winerror", None) == NO_LOGON_SESSION:
            not_tried.append((name, "an SSH session has no Credential Manager: run it from the desktop"))
        else:
            trial(name, False, f"{type(e).__name__}: {e}")
    finally:
        try:
            c.delete(k)
        except Exception:
            pass


def cost() -> None:
    # What the module does at startup: the schema, then file, policies and .env. Not the import of the
    # standard modules (json, logging...), which the reader loads anyway, nor the compilation of the source
    # (it only happens where the .pyc files are not written, as with PYTHONDONTWRITEBYTECODE).
    ms = []
    for _ in range(7):
        t = time.perf_counter()
        I._schema()
        I._open()
        ms.append((time.perf_counter() - t) * 1000)
    ms.sort()
    trial("cost: schema and opening under 10 ms", ms[3] < 10, f"median {ms[3]:.1f} ms")
    spec = I.SETTINGS
    t = time.perf_counter()
    for _ in range(10000):
        spec.value("reader.rate")
    us = (time.perf_counter() - t) * 100
    trial("cost: one read under 20 µs", us < 20, f"{us:.1f} µs")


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
    for name, why in not_tried:
        print(f"--  {name}  [not tried: {why}]")
    failed = sum(not ok for _, ok, _ in outcomes)
    print(f"\n{len(outcomes) - failed} of {len(outcomes)}" + (f", {len(not_tried)} not tried" if not_tried else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
