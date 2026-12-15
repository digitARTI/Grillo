# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Creates Grillo's package for colleagues: everything needed, without internet.

    .venv\\Scripts\\python tools\\create_package.py [--output dist\\Grillo] [--zip] [--reader-only]

In the package:
- python\\    the .venv's Python (3.12) without tests, tkinter and documentation, with the libraries
             of requirements.txt and their dependencies copied from the .venv: the same versions
             tested here, without downloading anything (the company network sometimes blocks downloads),
             and comtypes\\gen generated for UI Automation and MSAA (the core with uiAccess imports only from there),
             and win32com\\gen_py with an empty index (pywin32's cache, never in %TEMP%);
- grillo\\    the code, with the icon and the compiled translations (locale\\*\\LC_MESSAGES\\grillo.mo);
- modelli\\   the Piper voices of the catalog (Paola, Serena, Ugo) and the chosen ones, the Whisper and Kokoro chosen in the
             settings, the spoken-command classifier (e5-small int8, 130 MB) and the
             on-PC decider (mMiniLM int8, 130 MB); with --reader-only only Piper: about 1 GB less;
- .env       the settings of this PC's .env **without keys** (since 19/11/2026, a decision of the
             owner): everyone puts their own in the first-start wizard or in the
             settings, and it ends up in their user's Credential Manager. At first start
             Grillo imports the .env into the settings the user has not set. Board and microphone
             automatic, decider on the PC; no voice (empty: the default of the user's language), and
             the package is not built if the .env names one;
- policies.json with --reader-only: the assistant off by default;
- «Install Grillo.cmd», README.txt (English, then Italian) and SOURCE_CODE.txt.

It goes in a shared folder (or the .zip is passed on): the colleague opens «Install Grillo.cmd»
and follows the window (see grillo/installa.py).
"""

import argparse

from cliflags import add_flag
from package_check import COMTYPES_GEN, PYWIN32_GEN, PYWIN32_INDEX, PYWIN32_INIT, package_problem
import math
import re
import shutil
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from PIL import Image


def dotenv_values(*args, **kwargs):
    """python-dotenv, imported only where the .env is read: the tests that use the rest of this module (the
    launcher's, the core's) do not need it installed."""
    from dotenv import dotenv_values as read

    return read(*args, **kwargs)


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # to read Grillo's settings (the models to put in the package)
FLAGS = "-E -s"  # the package's Python ignores PYTHONPATH & co. and the user's libraries

LIB_SKIP = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3"}
DLL_SKIP = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll"}
# Of PySide6 the overlay uses only Core, Gui and Widgets: the rest (Qt Quick, QML, Designer, software
# OpenGL, translations, tools) stays out of the package.
QT_KEEP = {"__init__.py", "_config.py", "_git_pyside_version.py", "py.typed", "pyside6.abi3.dll",
           "Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd"}
QT_KEEP_DIRS = ("support/", "plugins/platforms/qwindows.dll", "plugins/imageformats/qico.dll", "plugins/styles/")
QT_RUNTIME = ("msvcp140", "vcruntime140", "concrt140", "vccorlib140")
ENV_PACKAGE = {"SERIAL_PORT": "auto", "MIC_DEVICE": "", "DECIDER": "local"}  # decider on the PC
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD)$", re.I)  # key-like names: they do not go in the package

# The package files are in English, with the Italian text after it (in 0.1.x they were «Installa Grillo.cmd»,
# LEGGIMI.txt and CODICE_SORGENTE.txt). The install window itself speaks Grillo's language (grillo/installa.py).
INSTALL_CMD_NAME = "Install Grillo.cmd"
README_NAME = "README.txt"
SOURCE_NAME = "SOURCE_CODE.txt"
OLD_INSTALL_CMD_NAME = "Installa Grillo.cmd"  # a package made by 0.1.x

INSTALL_CMD = f"""@echo off
rem Installs Grillo for this user, in %LOCALAPPDATA%\\Grillo: no administrator permissions are needed.
rem Installa Grillo per questo utente, in %LOCALAPPDATA%\\Grillo: non servono permessi di amministratore.
if not exist "%~dp0python\\pythonw.exe" (
    echo I cannot find Grillo's files. Extract the whole zip into a folder and try again.
    echo Non trovo i file di Grillo. Estrai tutto lo zip in una cartella e riprova.
    pause
    exit /b 1
)
echo Opening Grillo's installation. A window opens: press Enter to install, Escape to cancel.
echo If you hear nothing within ten seconds, press Alt and Tab.
echo Sto aprendo l'installazione di Grillo. Si apre una finestra: premi Invio per installare, Esc per annullare.
echo Se non senti niente entro dieci secondi, premi Alt e Tab.
start "" "%~dp0python\\pythonw.exe" {FLAGS} -m grillo.installa
timeout /t 5 >nul
"""

README = """Grillo, screen reader and voice assistant
(Il testo in italiano è più sotto.)

How to install
Open «Install Grillo.cmd». A window opens: press Enter to install, Escape to cancel.
It takes about a minute and no administrator permissions are needed. At the end Grillo starts
and speaks.

The first start
A guided setup asks for the few things it needs: the Grillo key, the speed of the voice, starting
with Windows, the assistant and the microphone.

The assistant needs your key for a service compatible with OpenAI. Write it in the page «The
assistant» and press «Test the connection». It can also be added later: Grillo menu (Grillo key
and N), Settings, Assistant engines.

The key stays in the Windows Credential Manager of your user, not in a file. Without a key
Grillo works anyway as a screen reader.

The main commands
While you move with the keyboard Grillo says where you are. Commands are given by holding down
the Grillo key (Insert or Caps Lock) together with another key, as in NVDA.
Grillo key and 1: all the commands.
Grillo key and N: the Grillo menu.
Grillo key and V, held down: you talk to the assistant, let go when you have finished.
Grillo key and H: repeats the last answer.
Grillo key and Escape: stops the assistant.
Control: silences Grillo.
Grillo key and Q, twice: closes Grillo.

If you already use NVDA, JAWS or Narrator
They use Insert too and, sometimes, Caps Lock. Keep only one screen reader on, or choose for
Grillo a single key different from the other reader's: settings, Keyboard category, Grillo key.

If Windows blocks the installation
A file taken from the internet can have the «from elsewhere» mark, and Windows can warn you
(«Windows protected your PC»). Before extracting the zip: select it, press Alt and Enter, go with
Tab to the «Unblock» check box, press it with Space and confirm with Enter. If the warning appears
anyway, choose «More info» with Tab and Enter, then «Run anyway» and Enter. The antivirus may ask
for confirmation: the program is not digitally signed, because it is a test package.

Test version
This is a test package. When an official version comes out, Grillo will tell you by voice
(Grillo key and U to update).

Risky actions
Sending, closing, deleting and commands: the assistant does them only after your confirmation.
Grillo asks for it by voice: Y for yes, N for no.

Starting and removing
Grillo starts by itself when you sign in to Windows. To start it whenever you want press Control,
Alt and G, from anywhere. You also find it on the desktop and in the Start menu, with its
settings («Grillo Settings»). To remove it: Start menu, Grillo, «Uninstall Grillo». The names of
these two shortcuts follow the language of the installation (the language of the installer,
or Grillo's language if you installed with «Install Grillo.cmd»): in Italian they are
«Impostazioni di Grillo» and «Disinstalla Grillo».

Privacy
The assistant sends your requests and, when needed, the images of the windows to the service
you chose. Screen reading, voice and transcription stay on the PC.

If something goes wrong
Grillo menu, Diagnostics, Copy the report. The logs are in %LOCALAPPDATA%\\Grillo\\logs.


------------------------------------------------------------------------------------------------
Grillo, lettore di schermo e assistente vocale

Come si installa
Apri «Install Grillo.cmd». Si apre una finestra: premi Invio per installare, Esc per annullare.
Ci vuole circa un minuto e non servono permessi di amministratore. Alla fine Grillo parte e
parla.

Il primo avvio
Una procedura guidata chiede le poche cose che servono: il tasto Grillo, la velocità della voce,
l'avvio con Windows, l'assistente e il microfono.

L'assistente ha bisogno della tua chiave di un servizio compatibile con OpenAI. Scrivila nella
pagina «L'assistente» e premi «Prova il collegamento». Si può mettere anche dopo: menu di
Grillo (tasto Grillo e N), Impostazioni, Motori dell'assistente.

La chiave resta nella Gestione credenziali di Windows del tuo utente, non in un file. Senza
chiave Grillo funziona lo stesso come lettore di schermo.

I comandi principali
Mentre ti sposti con la tastiera Grillo dice dove sei. I comandi si danno tenendo premuto il
tasto Grillo (Ins o Bloc Maiusc) insieme a un altro tasto, come in NVDA.
Tasto Grillo e 1: tutti i comandi.
Tasto Grillo e N: il menu di Grillo.
Tasto Grillo e V, tenuto premuto: parli all'assistente, lasci quando hai finito.
Tasto Grillo e H: ripete l'ultima risposta.
Tasto Grillo ed Esc: ferma l'assistente.
Control: fa tacere Grillo.
Tasto Grillo e Q, due volte: chiude Grillo.

Se usi già NVDA, JAWS o Narrator
Anche loro usano Ins e, a volte, Bloc Maiusc. Tieni acceso un lettore solo, oppure scegli per
Grillo un solo tasto diverso da quello dell'altro lettore: impostazioni, categoria Tastiera,
Tasto Grillo.

Se Windows blocca l'installazione
Un file preso da internet può avere il segno «da fuori», e Windows può avvisare («Windows ha protetto il PC»).
Prima di estrarre lo zip: selezionalo, premi Alt e Invio, vai con Tab alla casella «Annulla blocco»
(Sblocca), premila con Spazio e conferma con Invio. Se l'avviso compare lo stesso, scegli con Tab
«Ulteriori informazioni» e Invio, poi «Esegui comunque» e Invio. L'antivirus può chiedere conferma:
il programma non è firmato digitalmente, perché è un pacchetto di prova.

Versione di prova
Questo è un pacchetto di prova. Quando uscirà una versione ufficiale, Grillo te lo dirà a voce
(tasto Grillo e U per aggiornare).

Le azioni rischiose
Inviare, chiudere, cancellare e i comandi: l'assistente li fa solo dopo la tua conferma. Grillo
la chiede a voce: S per sì, N per no.

Avvio e rimozione
Grillo parte da solo all'accesso a Windows. Per avviarlo quando vuoi premi Ctrl, Alt e G,
da qualsiasi punto. Lo trovi anche sul desktop e nel menu Start, con le sue impostazioni
(«Impostazioni di Grillo»). Per toglierlo: menu Start, Grillo, «Disinstalla Grillo». I nomi di
questi due collegamenti seguono la lingua dell'installazione (quella dell'installatore, o quella
di Grillo se hai installato con «Install Grillo.cmd»): in inglese sono «Grillo Settings» e
«Uninstall Grillo».

Privacy
L'assistente manda le tue richieste e, quando serve, le immagini delle finestre al servizio che
hai scelto. Lettura dello schermo, voce e trascrizione restano sul PC.

Se qualcosa non va
Menu di Grillo, Diagnostica, Copia il rapporto. I log sono in %LOCALAPPDATA%\\Grillo\\logs.
"""

SOURCE_CODE = """Grillo {version}
The source code of this package is at https://github.com/digitARTI/Grillo
commit {commit}
License: GNU General Public License version 3 or later (file LICENSE).
The licenses of libraries and models are in THIRD_PARTY.md.

Il codice sorgente di questo pacchetto è su https://github.com/digitARTI/Grillo, al commit indicato sopra.
Licenza: GNU General Public License versione 3 o successiva (file LICENSE).
Le licenze di librerie e modelli sono in THIRD_PARTY.md.
"""


def log(msg: str) -> None:
    print(msg, flush=True)


def size_of(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def copy_python(dst: Path) -> None:
    base = Path(sys.base_prefix)
    dst.mkdir(parents=True)
    for item in base.iterdir():
        if item.is_file() and (item.suffix.lower() in (".exe", ".dll") or item.name == "LICENSE.txt"):
            shutil.copy2(item, dst / item.name)
    shutil.copytree(base / "DLLs", dst / "DLLs", ignore=lambda d, names: [n for n in names if n in DLL_SKIP])
    lib = base / "Lib"
    shutil.copytree(lib, dst / "Lib", ignore=lambda d, names: [n for n in names if Path(d) == lib and n in LIB_SKIP])


def requirements() -> list[str]:
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return [ln.split("#")[0].strip() for ln in lines if ln.split("#")[0].strip()]


def closure(names: list[str]) -> dict[str, metadata.Distribution]:
    """The distributions installed in the .venv that requirements.txt needs, dependencies included."""
    todo, found = [Requirement(n) for n in names], {}
    while todo:
        req = todo.pop()
        key = canonicalize_name(req.name)
        if key in found:
            continue
        found[key] = dist = metadata.distribution(req.name)
        for extra in req.extras or {""}:
            for line in dist.requires or []:
                r = Requirement(line)
                if r.marker is None or r.marker.evaluate({"extra": extra}):
                    todo.append(r)
    return found


def check_lock() -> list[str]:
    """Are this .venv's libraries those of requirements-windows.lock? The differences, one per line."""
    lock = ROOT / "requirements-windows.lock"
    if not lock.exists():
        return []
    different = []
    for line in lock.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, wanted = line.split("==")
        try:
            found_one = metadata.version(name)
        except metadata.PackageNotFoundError:
            different.append(f"{name}: missing (needs {wanted})")
            continue
        if found_one.split("!")[-1] != wanted.split("!")[-1]:
            different.append(f"{name}: found {found_one}, needs {wanted}")
    return different


def copy_libraries(site: Path) -> int:
    dists = closure(requirements())
    count = 0
    for key, dist in sorted(dists.items()):
        for f in dist.files or []:
            # Scripts\\*.exe and the like are outside site-packages and are not needed; Python
            # rebuilds the .pyc at first start (that is 4700 fewer files, and the package's longer paths)
            if ".." in f.parts or "__pycache__" in f.parts:
                continue
            src = Path(dist.locate_file(f))
            if src.is_file():
                (site / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, site / f)
                count += 1
        log(f"    {dist.metadata['Name']} {dist.version}")
    # Grillo is imported from any folder: the package root is 3 levels above site-packages.
    (site / "grillo.pth").write_text("../../..\n", encoding="utf-8")
    prune_qt(site / "PySide6")
    return len(dists)


# The typelibs whose comtypes modules go in the package (stdole2.tlb comes with them, a dependency). IAccessible2 is
# not among them: its typelib is LibreOffice's UAccCOM.dll, not in the package (grillo/ia2.py generates it in memory).
COMTYPES_TYPELIBS = ("UIAutomationCore.dll", "oleacc.dll")
_GENERATE = ("import sys; sys.path.insert(0, sys.argv[1]); import comtypes.client as c\n"
             "for name in sys.argv[2:]: c.GetModule(name)\n"
             "print(c.gen_dir)")


def generate_comtypes(python: Path, site: Path) -> None:
    """comtypes\\gen of the package, generated by the package's Python: in Program Files a normal program cannot
    write it, and with uiAccess the core imports from there only (grillo/elevation.py). A module whose typelib differs
    on the user's PC is generated again (in memory with uiAccess, in the user's cache without)."""
    gen = site / "comtypes" / "gen"
    shutil.rmtree(gen, ignore_errors=True)
    done = subprocess.run([str(python), "-E", "-s", "-c", _GENERATE, str(site), *COMTYPES_TYPELIBS],
                          capture_output=True, text=True)
    lines = done.stdout.strip().splitlines()
    if done.returncode or not lines or Path(lines[-1]).resolve() != gen.resolve():
        raise SystemExit(f"comtypes did not generate its modules in {gen}:\n{done.stdout}{done.stderr}")
    shutil.rmtree(gen / "__pycache__", ignore_errors=True)   # as for the other libraries


def make_pywin32_gen(site: Path) -> None:
    """win32com\\gen_py of the package, with an empty index (dicts.dat): without that folder pywin32 keeps its cache of
    generated modules in %TEMP%\\gen_py, and reads the index there with pickle, so a normal program could put code in
    the core with uiAccess (grillo/elevation.py, pywin32_gen_protected). The index must be there: in Program Files
    pywin32 could not write it, and win32com.client would not load."""
    gen = site / "win32com" / "gen_py"
    shutil.rmtree(gen, ignore_errors=True)   # what the .venv generated stays out
    gen.mkdir(parents=True)
    (gen / "__init__.py").write_text(PYWIN32_INIT, encoding="utf-8")
    (gen / "dicts.dat").write_bytes(PYWIN32_INDEX)


def prune_qt(qt: Path) -> None:
    before = size_of(qt)
    for f in list(qt.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(qt).as_posix()
        if not (rel in QT_KEEP or rel.startswith(QT_KEEP_DIRS)
                or ("/" not in rel and f.name.lower().startswith(QT_RUNTIME))):
            f.unlink()
    for d in sorted((d for d in qt.rglob("*") if d.is_dir()), key=lambda d: len(d.parts), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    log(f"  PySide6: {before / 2**20:.0f} MB -> {size_of(qt) / 2**20:.0f} MB")


def make_icon(path: Path) -> None:
    """Grillo's icon: the green sphere with the reflection, as in the overlay."""
    n = 256
    img = Image.new("RGBA", (n, n))
    px = img.load()
    c, r = n / 2, n * 0.42
    for y in range(n):
        for x in range(n):
            d = math.hypot(x - c, y - c)
            if d > r + 1:
                continue
            lx, ly = x - (c - r * 0.35), y - (c - r * 0.45)  # luce in alto a sinistra
            t = min(1.0, math.hypot(lx, ly) / (r * 1.7))
            g = (int(48 + (180 - 48) * (1 - t) ** 2), int(209 - 90 * t), int(88 - 40 * t))
            hx, hy = (x - (c - r * 0.25)) / (r * 0.62), (y - (c - r * 0.48)) / (r * 0.4)
            spec = max(0.0, 1 - math.hypot(hx, hy)) * 0.75
            rgb = tuple(int(v + (255 - v) * spec) for v in g)
            alpha = int(255 * max(0.0, min(1.0, r + 1 - d)))
            px[x, y] = (*rgb, alpha)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


def secret_names() -> set[str]:
    """The .env variables that are keys: those of the «segreto» (secret) settings and, to be safe, every
    key-like name (…_KEY, TOKEN, SECRET, PASSWORD), even for things Grillo does not know."""
    from grillo.settings import SCHEMA

    names = {e for spec in SCHEMA.values() if spec.kind == "segreto" for e in spec.env}
    names |= {k for k in dotenv_values(ROOT / ".env" if (ROOT / ".env").exists() else ROOT / ".env.example")
             if SECRET_NAME.search(k)}
    return names


def voice_variables() -> set[str]:
    """The .env variables that name a voice. A voice is of one language: the package is for every language,
    and an empty voice is the default of the user's language (grillo/languages)."""
    from grillo.settings import SCHEMA

    return {e for key, spec in SCHEMA.items() if re.search(r"\.voice_(?!engine$)", key) for e in spec.env}


def pinned_voices(text: str) -> list[str]:
    """The voice variables that have a value in the text of a .env."""
    import io

    values = dotenv_values(stream=io.StringIO(text))
    return sorted(n for n in voice_variables() if (values.get(n) or "").strip())


def write_env(dst: Path) -> None:
    """The package's .env: this PC's settings without any key. Everyone puts their own
    (first-start wizard or settings), and it ends up in their user's Credential Manager."""
    from grillo.settings import _BY_VARIABLE  # the variables Grillo knows

    event_source = ROOT / ".env" if (ROOT / ".env").exists() else ROOT / ".env.example"  # whoever clones has no .env
    values = dotenv_values(event_source)
    secrets = secret_names()
    out, removed, old_cells = [], [], []
    for line in event_source.read_text(encoding="utf-8").splitlines():
        body = line.strip().lstrip("#").strip()  # commented lines too: an old key is still a key
        key = body.split("=", 1)[0].strip().removeprefix("export ").strip()
        if "=" in body and (key in secrets or SECRET_NAME.search(key)):
            removed.append(key)
            continue
        if "=" in line and not line.lstrip().startswith("#") and key not in _BY_VARIABLE:
            old_cells.append(key)  # no longer used (STT_BACKEND, RIZZO_URL...): not needed by colleagues
            continue
        if "=" in line and not line.lstrip().startswith("#") and key in ENV_PACKAGE:
            line = f"{key}={ENV_PACKAGE[key]}"
        out.append(line)
    text = "\n".join(out) + "\n"
    # Final check: no value of a key of this PC, under any name.
    for name in secrets:
        v = (values.get(name) or "").strip()
        if len(v) >= 8 and v in text:
            raise SystemExit(f"The value of {name} is still in the package .env: not creating it")
    # No voice of this PC: it would be every user's voice, whatever their language.
    if pinned := pinned_voices(text):
        raise SystemExit(f"{event_source} names a voice ({', '.join(f'{n}={values.get(n)}' for n in pinned)}): "
                         "the package would give it to every user, whatever their language. Leave it empty "
                         "(KOKORO_VOICE=) and choose your voice in Grillo's settings, then build again")
    (dst / ".env").write_text(text, encoding="utf-8")
    log(f"  .env without keys (removed: {', '.join(sorted(removed)) or 'none'}; no longer used: "
        f"{', '.join(sorted(old_cells)) or 'none'})")


def copy_models(dst: Path, reader_only: bool = False) -> None:
    from grillo.settings import read  # the same settings Grillo runs with here

    from grillo.voices import package_piper  # all the voices the settings let you choose

    for voice in package_piper({read("assistant.voice_piper"), read("reader.voice_piper")}):
        for ext in (".onnx", ".onnx.json"):
            src = ROOT / "modelli" / "piper" / (voice + ext)
            if not src.exists():
                raise SystemExit(f"Piper voice {src.name} is missing in modelli/piper: run tools/download_models.py")
            (dst / "piper").mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / "piper" / src.name)
    if reader_only:
        return
    whisper = read("listening.whisper")
    found = list((ROOT / "modelli" / "whisper").glob(f"models--*--faster-whisper-{whisper}"))
    if not found:
        raise SystemExit(f"Whisper model '{whisper}' is missing in modelli/whisper: start Grillo once")
    for folder in found:
        shutil.copytree(folder, dst / "whisper" / folder.name, ignore=shutil.ignore_patterns(".locks"))
    if read("assistant.voice_engine") == "kokoro":
        for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):  # the same as grillo/tts.py
            src = ROOT / "modelli" / "kokoro" / name
            if not src.exists():
                raise SystemExit(f"{name} is missing in modelli/kokoro: start Grillo once")
            (dst / "kokoro").mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / "kokoro" / name)
    # The spoken-command classifier (route.py): only the int8 version and the tokenizer,
    # 130 MB. If it is missing it is not an error: the assistant uses only the fixed grammar.
    from grillo import route

    origin = route.folder() / "onnx"
    if (origin / route.MODEL_FILE).exists():
        target = dst / "classificatore" / route.folder().name / "onnx"
        target.mkdir(parents=True, exist_ok=True)
        for name in (route.MODEL_FILE, "tokenizer.json"):
            shutil.copy2(origin / name, target / name)
    else:
        log(f"  (classifier missing in {origin}: the package has only the spoken-command grammar)")
    # The on-PC decider (local_decider.py), about 130 MB: without it, when the word rule is not
    # enough, the candidates go back to the brain.
    from grillo import local_decider

    model_name = read("decider.local_model") or local_decider.DEFAULT_VALUE
    if not local_decider.available(model_name):  # the package has DECIDER=locale (ENV_PACKAGE): the model is needed
        raise SystemExit(f"The decider {model_name} is missing in {local_decider.folder()}: see tools/bench_local_decider.py")
    origin = local_decider.folder() / model_name
    for part in ("config.json", "tokenizer.json", f"onnx/{local_decider.MODELS[model_name][0]}"):
        target = dst / "decisore" / model_name / part
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin / part, target)


def check_package(out: Path) -> None:
    """Stops the build, with the reason, if the package is not one to ship (the launcher missing, or its test twin in)."""
    problem = package_problem(out)
    if problem:
        raise SystemExit("The package is wrong: " + problem)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the Grillo package for colleagues.")
    add_flag(parser, "--output", "--uscita", type=Path, default=ROOT / "dist" / "Grillo", help="package folder", dest='output')
    parser.add_argument("--zip", action="store_true", help="also create the .zip next to the folder")
    parser.add_argument("--commit", default="", help="the commit of github.com/digitARTI/Grillo the code comes from "
                        "(for SOURCE_CODE.txt; by default the one of this folder, if it is a repository)")
    add_flag(parser, "--ignore-lock", "--ignora-lock", action="store_true",
                        help="build even if the .venv libraries are not those of requirements-windows.lock")
    add_flag(parser, "--reader-only", "--solo-lettore", action="store_true",
                        help="without Whisper and Kokoro, with the assistant off by default (it is turned on from the settings)", dest='reader_only')
    args = parser.parse_args()
    if not args.ignore_lock:
        different = check_lock()
        if different:
            raise SystemExit("The .venv is not the one of requirements-windows.lock (install it with "
                             "`pip install -r requirements-windows.lock`, or use --ignore-lock):\n  " + "\n  ".join(different))
    out: Path = args.output.resolve()
    if out.exists():
        if any(out.iterdir()) and not any((out / n).exists() for n in (INSTALL_CMD_NAME, OLD_INSTALL_CMD_NAME)):
            raise SystemExit(f"{out} is not empty and is not a Grillo package: choose another folder")
        shutil.rmtree(out)
    out.mkdir(parents=True)

    icon = ROOT / "grillo" / "risorse" / "grillo.ico"
    if not icon.exists():
        log("Drawing the icon")
        make_icon(icon)
    log(f"Python {sys.version.split()[0]} from {sys.base_prefix}")
    copy_python(out / "python")
    log("Libraries from the .venv:")
    n = copy_libraries(out / "python" / "Lib" / "site-packages")
    log(f"  {n} libraries")
    log(f"comtypes modules in {COMTYPES_GEN}")
    generate_comtypes(out / "python" / "python.exe", out / "python" / "Lib" / "site-packages")
    log(f"pywin32 cache in {PYWIN32_GEN}")
    make_pywin32_gen(out / "python" / "Lib" / "site-packages")
    log("Grillo code")
    # With the code also the compiled translations (grillo/locale/*/LC_MESSAGES/grillo.mo, in the repo):
    # without them, Grillo would speak only English.
    if not list((ROOT / "grillo" / "locale").glob("*/LC_MESSAGES/grillo.mo")):
        raise SystemExit("The compiled translations are missing in grillo/locale: run tools/i18n.py compile")
    shutil.copytree(ROOT / "grillo", out / "grillo", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "avvio.py", out / "avvio.py")  # outside grillo\\: updates do not replace it
    # The program that receives the messages meant for NVDA (grillo/receivers.py): outside grillo\\ too,
    # because an update cannot contain programs.
    (out / "nativo").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "nativo" / "grillo_nvdactl.exe", out / "nativo" / "grillo_nvdactl.exe")
    # The launcher of the core with uiAccess (nativo/lettore/): next to python312.dll, which it loads by its full
    # path. Not grillo_lettore_prova.exe, its twin without the permission, which only the tests use.
    shutil.copy2(ROOT / "nativo" / "grillo_lettore.exe", out / "python" / "grillo_lettore.exe")
    # The secure desktop launcher (nativo/protetto/), which Windows starts as SYSTEM for the prompts: next to
    # python312.dll too.
    shutil.copy2(ROOT / "nativo" / "grillo_protetto.exe", out / "python" / "grillo_protetto.exe")
    # liblouis for braille (grillo/braille_translate.py): a separate, replaceable DLL (LGPL), with the Italian
    # tables and the license. Without it, braille uses the fallback table.
    shutil.copytree(ROOT / "nativo" / "liblouis", out / "nativo" / "liblouis", dirs_exist_ok=True)
    log("Models" + (" (reader only)" if args.reader_only else ""))
    copy_models(out / "modelli", args.reader_only)
    write_env(out)
    if args.reader_only:
        (out / "policies.json").write_text('{"defaults": {"general.start_assistant": false}}\n', encoding="utf-8")
    for name in ("LICENSE", "THIRD_PARTY.md"):  # GPL and LGPL obligations: the license travels with the files
        shutil.copy2(ROOT / name, out / name)
    # The SHA-256 of the models: in the all-users install the system task checks a Kokoro download against it
    # (grillo/apply_pending.py). Outside grillo\, so a code update never changes it (it changes with BASE).
    shutil.copy2(ROOT / "modelli.sha256", out / "modelli.sha256")
    commit = args.commit or subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    from grillo import version

    (out / SOURCE_NAME).write_text(SOURCE_CODE.format(version=version.VERSION, commit=commit or "unknown")
                                   .replace("\n", "\r\n"), encoding="utf-8")
    (out / INSTALL_CMD_NAME).write_text(INSTALL_CMD.replace("\n", "\r\n"), encoding="ascii")
    (out / README_NAME).write_text(README.replace("\n", "\r\n"), encoding="utf-8-sig")
    for part in ("python", "grillo", "modelli"):
        log(f"  {part:8} {size_of(out / part) / 2**20:7.0f} MB")
    check_package(out)
    log(f"Package ready in {out} ({size_of(out) / 2**30:.2f} GB)")
    if args.zip:
        archive = out.with_suffix(".zip")
        log(f"Compressing into {archive}…")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(out.rglob("*")):
                if f.is_file():
                    z.write(f, Path(out.name) / f.relative_to(out))
        log(f"  {archive.stat().st_size / 2**30:.2f} GB")


if __name__ == "__main__":
    main()
