# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Crea il pacchetto di Grillo per i colleghi: tutto quello che serve, senza internet.

    .venv\\Scripts\\python tools\\crea_pacchetto.py [--uscita dist\\Grillo] [--zip] [--solo-lettore]

Nel pacchetto:
- python\\    il Python del .venv (3.12) senza test, tkinter e documentazione, con le librerie
             di requirements.txt e le loro dipendenze copiate dal .venv: le stesse versioni
             provate qui, senza scaricare niente (la rete aziendale a volte blocca i download);
- grillo\\    il codice, con l'icona e le traduzioni compilate (locale\\*\\LC_MESSAGES\\grillo.mo);
- modelli\\   le voci Piper del catalogo (Paola, Serena, Ugo) e quelle scelte, il Whisper e Kokoro scelti nelle
             impostazioni, il classificatore dei comandi detti (e5-small int8, 130 MB) e il
             decisore sul PC (mMiniLM int8, 130 MB); con --solo-lettore solo Piper: circa 1 GB in meno;
- .env       le impostazioni del .env di questo PC **senza chiavi** (dal 19/11/2026, decisione del
             proprietario): ognuno mette la sua nella procedura del primo avvio o nelle
             impostazioni, e finisce nella Gestione credenziali del suo utente. Al primo avvio
             Grillo importa il .env nelle impostazioni dell'utente. Scheda e microfono in
             automatico, decisore sul motore del cervello;
- criteri.json  con --solo-lettore: l'assistente spento di base;
- «Installa Grillo.cmd» e LEGGIMI.txt.

Si mette in una cartella condivisa (o si passa lo .zip): il collega apre «Installa Grillo.cmd»
e segue la finestra (vedi grillo/installa.py).
"""

import argparse
import math
import re
import shutil
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

from dotenv import dotenv_values
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # per leggere le impostazioni di Grillo (i modelli da mettere nel pacchetto)
FLAGS = "-E -s"  # il Python del pacchetto ignora PYTHONPATH & co. e le librerie dell'utente

LIB_SKIP = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3"}
DLL_SKIP = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll"}
# Di PySide6 l'overlay usa solo Core, Gui e Widgets: il resto (Qt Quick, QML, Designer, OpenGL
# software, traduzioni, strumenti) resta fuori dal pacchetto.
QT_KEEP = {"__init__.py", "_config.py", "_git_pyside_version.py", "py.typed", "pyside6.abi3.dll",
           "Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd"}
QT_KEEP_DIRS = ("support/", "plugins/platforms/qwindows.dll", "plugins/imageformats/qico.dll", "plugins/styles/")
QT_RUNTIME = ("msvcp140", "vcruntime140", "concrt140", "vccorlib140")
ENV_PACKAGE = {"SERIAL_PORT": "auto", "MIC_DEVICE": "", "DECIDER": "locale"}  # decisore sul PC
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD)$", re.I)  # nomi da chiave: non vanno nel pacchetto

INSTALL_CMD = f"""@echo off
rem Installa Grillo per questo utente, in %LOCALAPPDATA%\\Grillo: non servono permessi di amministratore.
if not exist "%~dp0python\\pythonw.exe" (
    echo Non trovo i file di Grillo. Estrai tutto lo zip in una cartella e riprova.
    pause
    exit /b 1
)
echo Sto aprendo l'installazione di Grillo. Si apre una finestra: premi Invio per installare, Esc per annullare.
echo Se non senti niente entro dieci secondi, premi Alt e Tab.
start "" "%~dp0python\\pythonw.exe" {FLAGS} -m grillo.installa
timeout /t 5 >nul
"""

README = """Grillo, lettore di schermo e assistente vocale

Come si installa
Apri «Installa Grillo.cmd». Si apre una finestra: premi Invio per installare, Esc per annullare.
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
da qualsiasi punto. Lo trovi anche sul desktop e nel menu Start, con le sue impostazioni. Per
toglierlo: menu Start, Grillo, Disinstalla Grillo.

Privacy
L'assistente manda le tue richieste e, quando serve, le immagini delle finestre al servizio che
hai scelto. Lettura dello schermo, voce e trascrizione restano sul PC.

Se qualcosa non va
Menu di Grillo, Diagnostica, Copia il rapporto. I log sono in %LOCALAPPDATA%\\Grillo\\logs.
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
    """Le distribuzioni installate nel .venv che servono a requirements.txt, dipendenze comprese."""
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


def controlla_lock() -> list[str]:
    """Le librerie di questo .venv sono quelle di requirements-windows.lock? Le differenze, una per riga."""
    lock = ROOT / "requirements-windows.lock"
    if not lock.exists():
        return []
    diverse = []
    for riga in lock.read_text(encoding="utf-8").splitlines():
        riga = riga.strip()
        if not riga or riga.startswith("#"):
            continue
        nome, voluta = riga.split("==")
        try:
            trovata = metadata.version(nome)
        except metadata.PackageNotFoundError:
            diverse.append(f"{nome}: manca (serve {voluta})")
            continue
        if trovata.split("!")[-1] != voluta.split("!")[-1]:
            diverse.append(f"{nome}: c'è {trovata}, serve {voluta}")
    return diverse


def copy_libraries(site: Path) -> int:
    dists = closure(requirements())
    count = 0
    for key, dist in sorted(dists.items()):
        for f in dist.files or []:
            # Scripts\\*.exe e simili sono fuori da site-packages e non servono; i .pyc li rifà
            # Python al primo avvio (sono 4700 file in meno, e i percorsi più lunghi del pacchetto)
            if ".." in f.parts or "__pycache__" in f.parts:
                continue
            src = Path(dist.locate_file(f))
            if src.is_file():
                (site / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, site / f)
                count += 1
        log(f"    {dist.metadata['Name']} {dist.version}")
    # Grillo si importa da qualsiasi cartella: la radice del pacchetto è 3 livelli sopra site-packages.
    (site / "grillo.pth").write_text("../../..\n", encoding="utf-8")
    prune_qt(site / "PySide6")
    return len(dists)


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
    """L'icona di Grillo: la sfera verde con il riflesso, come nell'overlay."""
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
    """Le variabili del .env che sono chiavi: quelle delle impostazioni «segreto» e, per prudenza, ogni
    nome da chiave (…_KEY, TOKEN, SECRET, PASSWORD), anche di cose che Grillo non conosce."""
    from grillo.impostazioni import SCHEMA

    nomi = {e for imp in SCHEMA.values() if imp.tipo == "segreto" for e in imp.env}
    nomi |= {k for k in dotenv_values(ROOT / ".env" if (ROOT / ".env").exists() else ROOT / ".env.example")
             if SECRET_NAME.search(k)}
    return nomi


def write_env(dst: Path) -> None:
    """Il .env del pacchetto: le impostazioni di questo PC senza nessuna chiave. Ognuno mette la sua
    (procedura del primo avvio o impostazioni), che finisce nella Gestione credenziali del suo utente."""
    from grillo.impostazioni import _PER_VARIABILE  # le variabili che Grillo conosce

    sorgente = ROOT / ".env" if (ROOT / ".env").exists() else ROOT / ".env.example"  # chi clona non ha un .env
    values = dotenv_values(sorgente)
    segreti = secret_names()
    out, tolte, vecchie = [], [], []
    for line in sorgente.read_text(encoding="utf-8").splitlines():
        corpo = line.strip().lstrip("#").strip()  # anche le righe commentate: una chiave vecchia resta una chiave
        key = corpo.split("=", 1)[0].strip().removeprefix("export ").strip()
        if "=" in corpo and (key in segreti or SECRET_NAME.search(key)):
            tolte.append(key)
            continue
        if "=" in line and not line.lstrip().startswith("#") and key not in _PER_VARIABILE:
            vecchie.append(key)  # non più usata (STT_BACKEND, RIZZO_URL...): non serve ai colleghi
            continue
        if "=" in line and not line.lstrip().startswith("#") and key in ENV_PACKAGE:
            line = f"{key}={ENV_PACKAGE[key]}"
        out.append(line)
    testo = "\n".join(out) + "\n"
    # Controllo finale: nessun valore di una chiave di questo PC, sotto nessun nome.
    for nome in segreti:
        v = (values.get(nome) or "").strip()
        if len(v) >= 8 and v in testo:
            raise SystemExit(f"Il valore di {nome} è ancora nel .env del pacchetto: non lo creo")
    (dst / ".env").write_text(testo, encoding="utf-8")
    log(f"  .env senza chiavi (tolte: {', '.join(sorted(tolte)) or 'nessuna'}; non più usate: "
        f"{', '.join(sorted(vecchie)) or 'nessuna'})")


def copy_models(dst: Path, solo_lettore: bool = False) -> None:
    from grillo.impostazioni import leggi  # le stesse impostazioni con cui gira Grillo qui

    from grillo.voci import piper_del_pacchetto  # tutte le voci che le impostazioni fanno scegliere

    for voice in piper_del_pacchetto({leggi("assistente.voce_piper"), leggi("lettore.voce_piper")}):
        for ext in (".onnx", ".onnx.json"):
            src = ROOT / "modelli" / "piper" / (voice + ext)
            if not src.exists():
                raise SystemExit(f"Manca la voce Piper {src.name} in modelli/piper: lancia tools/scarica_modelli.py")
            (dst / "piper").mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / "piper" / src.name)
    if solo_lettore:
        return
    whisper = leggi("ascolto.whisper")
    found = list((ROOT / "modelli" / "whisper").glob(f"models--*--faster-whisper-{whisper}"))
    if not found:
        raise SystemExit(f"Manca il modello Whisper '{whisper}' in modelli/whisper: avvia Grillo una volta")
    for folder in found:
        shutil.copytree(folder, dst / "whisper" / folder.name, ignore=shutil.ignore_patterns(".locks"))
    if leggi("assistente.motore_voce") == "kokoro":
        for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):  # gli stessi di grillo/tts.py
            src = ROOT / "modelli" / "kokoro" / name
            if not src.exists():
                raise SystemExit(f"Manca {name} in modelli/kokoro: avvia Grillo una volta")
            (dst / "kokoro").mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst / "kokoro" / name)
    # Il classificatore dei comandi detti (instrada.py): solo la versione int8 e il tokenizzatore,
    # 130 MB. Se manca non è un errore: l'assistente usa solo la grammatica fissa.
    from grillo import instrada

    origine = instrada.CARTELLA / "onnx"
    if (origine / instrada.FILE_MODELLO).exists():
        arrivo = dst / "classificatore" / instrada.CARTELLA.name / "onnx"
        arrivo.mkdir(parents=True, exist_ok=True)
        for name in (instrada.FILE_MODELLO, "tokenizer.json"):
            shutil.copy2(origine / name, arrivo / name)
    else:
        log(f"  (classificatore assente in {origine}: nel pacchetto vale solo la grammatica dei comandi detti)")
    # Il decisore sul PC (decisore_locale.py), circa 130 MB: senza, quando la regola sulle parole non
    # basta, i candidati tornano al cervello.
    from grillo import decisore_locale

    model_name = leggi("decisore.modello_locale") or decisore_locale.PREDEFINITO
    if not decisore_locale.disponibile(model_name):  # il pacchetto ha DECIDER=locale (ENV_PACKAGE): il modello serve
        raise SystemExit(f"Manca il decisore {model_name} in {decisore_locale.CARTELLA}: vedi tools/bench_decisore_locale.py")
    origine = decisore_locale.CARTELLA / model_name
    for parte in ("config.json", "tokenizer.json", f"onnx/{decisore_locale.MODELLI[model_name][0]}"):
        arrivo = dst / "decisore" / model_name / parte
        arrivo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origine / parte, arrivo)


def main() -> None:
    parser = argparse.ArgumentParser(description="Crea il pacchetto di Grillo per i colleghi.")
    parser.add_argument("--uscita", type=Path, default=ROOT / "dist" / "Grillo", help="cartella del pacchetto")
    parser.add_argument("--zip", action="store_true", help="crea anche lo .zip accanto alla cartella")
    parser.add_argument("--commit", default="", help="il commit di github.com/digitARTI/Grillo da cui nasce il codice "
                        "(per CODICE_SORGENTE.txt; di base quello di questa cartella, se è un repository)")
    parser.add_argument("--ignora-lock", action="store_true",
                        help="costruisce anche se le librerie del .venv non sono quelle di requirements-windows.lock")
    parser.add_argument("--solo-lettore", action="store_true",
                        help="senza Whisper e Kokoro, con l'assistente spento di base (si accende dalle impostazioni)")
    args = parser.parse_args()
    if not args.ignora_lock:
        diverse = controlla_lock()
        if diverse:
            raise SystemExit("Il .venv non è quello di requirements-windows.lock (installalo con "
                             "`pip install -r requirements-windows.lock`, o usa --ignora-lock):\n  " + "\n  ".join(diverse))
    out: Path = args.uscita.resolve()
    if out.exists():
        if any(out.iterdir()) and not (out / "Installa Grillo.cmd").exists():
            raise SystemExit(f"{out} non è vuota e non è un pacchetto di Grillo: scegli un'altra cartella")
        shutil.rmtree(out)
    out.mkdir(parents=True)

    icon = ROOT / "grillo" / "risorse" / "grillo.ico"
    if not icon.exists():
        log("Disegno l'icona")
        make_icon(icon)
    log(f"Python {sys.version.split()[0]} da {sys.base_prefix}")
    copy_python(out / "python")
    log("Librerie dal .venv:")
    n = copy_libraries(out / "python" / "Lib" / "site-packages")
    log(f"  {n} librerie")
    log("Codice di Grillo")
    # Con il codice anche le traduzioni compilate (grillo/locale/*/LC_MESSAGES/grillo.mo, nel repo):
    # senza, Grillo parlerebbe solo inglese.
    if not list((ROOT / "grillo" / "locale").glob("*/LC_MESSAGES/grillo.mo")):
        raise SystemExit("Mancano le traduzioni compilate in grillo/locale: lancia tools/i18n.py compile")
    shutil.copytree(ROOT / "grillo", out / "grillo", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "avvio.py", out / "avvio.py")  # fuori da grillo\\: gli aggiornamenti non lo sostituiscono
    # Il programma che riceve i messaggi destinati a NVDA (grillo/ricevitori.py): fuori da grillo\\ anche lui,
    # perché un aggiornamento non può contenere programmi.
    (out / "nativo").mkdir(exist_ok=True)
    shutil.copy2(ROOT / "nativo" / "grillo_nvdactl.exe", out / "nativo" / "grillo_nvdactl.exe")
    # liblouis per il braille (grillo/braille_traduci.py): DLL separata e sostituibile (LGPL), con le tabelle
    # italiane e la licenza. Senza, il braille usa la tabella di riserva.
    shutil.copytree(ROOT / "nativo" / "liblouis", out / "nativo" / "liblouis", dirs_exist_ok=True)
    log("Modelli" + (" (solo il lettore)" if args.solo_lettore else ""))
    copy_models(out / "modelli", args.solo_lettore)
    write_env(out)
    if args.solo_lettore:
        (out / "criteri.json").write_text('{"predefinite": {"generale.avvia_assistente": false}}\n', encoding="utf-8")
    for nome in ("LICENSE", "THIRD_PARTY.md"):  # obblighi della GPL e della LGPL: la licenza viaggia con i file
        shutil.copy2(ROOT / nome, out / nome)
    commit = args.commit or subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    from grillo import versione

    (out / "CODICE_SORGENTE.txt").write_text(
        f"Grillo {versione.VERSIONE}\r\nIl codice sorgente di questo pacchetto è su https://github.com/digitARTI/Grillo\r\n"
        f"commit {commit or 'sconosciuto'}\r\nLicenza: GNU General Public License versione 3 o successiva (file LICENSE).\r\n"
        "Le licenze di librerie e modelli sono in THIRD_PARTY.md.\r\n", encoding="utf-8")
    (out / "Installa Grillo.cmd").write_text(INSTALL_CMD.replace("\n", "\r\n"), encoding="ascii")
    (out / "LEGGIMI.txt").write_text(README.replace("\n", "\r\n"), encoding="utf-8-sig")
    for part in ("python", "grillo", "modelli"):
        log(f"  {part:8} {size_of(out / part) / 2**20:7.0f} MB")
    log(f"Pacchetto pronto in {out} ({size_of(out) / 2**30:.2f} GB)")
    if args.zip:
        archive = out.with_suffix(".zip")
        log(f"Comprimo in {archive}…")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for f in sorted(out.rglob("*")):
                if f.is_file():
                    z.write(f, Path(out.name) / f.relative_to(out))
        log(f"  {archive.stat().st_size / 2**30:.2f} GB")


if __name__ == "__main__":
    main()
