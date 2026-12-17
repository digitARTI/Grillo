# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Tests of the updates (grillo/aggiorna.py): signature, release check, download, zip, application
and rollback to the previous version. A fake release served by a local server; no real network, no
keys. PyNaCl is needed.

    .venv\\Scripts\\python tools\\check_updates.py
"""

import hashlib
import json
import re
import os
import sys
import tempfile
import threading
import zipfile
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["GRILLO_LANGUAGE"] = "it"   # the sentences checked here are the Italian ones

from nacl.signing import SigningKey  # noqa: E402

from grillo import aggiorna as A  # noqa: E402
from tools import publish_release as P  # noqa: E402

outcomes: list[tuple[str, bool, str]] = []


def trial(name: str, ok: bool, detail_text: str = "") -> None:
    outcomes.append((name, bool(ok), detail_text))


def raises(f, *a, **k) -> str:
    try:
        f(*a, **k)
    except A.ErroreAggiornamento as e:
        return str(e)
    return ""


def key() -> tuple[SigningKey, str]:
    k = SigningKey.generate()
    return k, k.verify_key.encode().hex()


def zip_of(path: Path, voices: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in voices.items():
            z.writestr(name, data)


def release(folder: Path, k: SigningKey, version: str, base: int = 2, minimums: dict | None = None,
            voices: dict | None = None, wrong_hash: bool = False) -> None:
    """Writes to folder what GitHub would serve: the API and the three assets."""
    voices = voices or {"grillo/__init__.py": b"", "grillo/version.py": f'VERSION = "{version}"\nBASE = {base}\n'.encode()}
    z = folder / f"grillo-{version}.zip"
    zip_of(z, voices)
    data = z.read_bytes()
    man = {"versione": version, "base": base, "pacchetti_minimi": minimums or {}, "file": z.name,
           "dimensione": len(data), "sha256": "0" * 64 if wrong_hash else hashlib.sha256(data).hexdigest(),
           "note": f"Novità della {version}."}
    mb = json.dumps(man).encode()
    (folder / f"grillo-{version}.json").write_bytes(mb)
    (folder / f"grillo-{version}.json.sig").write_bytes(k.sign(mb).signature)
    base_url = f"http://127.0.0.1:{PORT}/{folder.name}"
    api = {"tag_name": f"v{version}", "assets": [{"name": n, "browser_download_url": f"{base_url}/{n}"}
                                                  for n in (z.name, f"grillo-{version}.json", f"grillo-{version}.json.sig")]}
    (folder.parent / f"{folder.name}.api.json").write_text(json.dumps(api), encoding="utf-8")


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def signatures(tmp: Path) -> None:
    k1, p1 = key()
    k2, p2 = key()
    _, p3 = key()
    m = json.dumps({"versione": "0.2.0"}).encode()
    s = k2.sign(m).signature
    trial("signature: valid with the second key of the list", A.verify_manifest(m, s, (p1, p2))["versione"] == "0.2.0")
    trial("signature: no key of the list recognizes it", "firma" in raises(A.verify_manifest, m, s, (p1, p3)))
    trial("signature: manifest changed after signing", "firma" in raises(A.verify_manifest, m + b" ", s, (p1, p2)))
    trial("signature: empty list", bool(raises(A.verify_manifest, m, s, ())))
    trial("versions: 0.10.0 is after 0.9.0", A.numbers("0.10.0") > A.numbers("0.9.0") and A.numbers("1.0.0") > A.numbers("0.99.9"))
    trial("versions: nonsense text", bool(raises(A.numbers, "abc")))
    trial("packages: one that is there", A.packages_ok({"pip": "0"}))
    trial("packages: one that is missing", not A.packages_ok({"pacchetto-che-non-esiste-xyz": "1.0"}))
    trial("packages: version too high", not A.packages_ok({"pip": "999"}))


def dangerous_zips(tmp: Path) -> None:
    def check_zip(name, voices, expected):
        z = tmp / ("z-" + re.sub(r"\W+", "-", name) + ".zip")
        zip_of(z, voices)
        trial(f"zip: {name}", expected in raises(A.check_zip, z) if expected else not raises(A.check_zip, z))
    ok = {"grillo/__init__.py": b"", "grillo/a.py": b"x=1"}
    check_zip("valid", ok, "")
    check_zip("with ..", {**ok, "grillo/../fuori.py": b""}, "percorso")
    check_zip("absolute path", {**ok, "/etc/x": b""}, "percorso")
    check_zip("outside grillo/", {**ok, "altro/x.py": b""}, "percorso")
    check_zip("with a dll", {**ok, "grillo/x.dll": b""}, "eseguibile")
    check_zip("with an uppercase bat", {**ok, "grillo/X.BAT": b""}, "eseguibile")
    check_zip("pyd with a trailing dot", {**ok, "grillo/x.pyd.": b""}, "non ammesso")
    check_zip("reserved name", {**ok, "grillo/NUL.txt": b""}, "non ammesso")
    check_zip("name with a trailing space", {**ok, "grillo/a.py ": b""}, "non ammesso")
    check_zip("without __init__", {"grillo/a.py": b""}, "versione di Grillo")


def network(tmp: Path) -> None:
    k, pub = key()
    _, other = key()
    site = tmp / "sito"
    site.mkdir()
    server = HTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(site)))
    global PORT
    PORT = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    source = lambda name: A.Source(f"http://127.0.0.1:{PORT}/{name}.api.json", ("127.0.0.1",), https=False)  # noqa: E731

    def new_one(name, version, **kw):
        (site / name).mkdir(exist_ok=True)
        release(site / name, k, version, **kw)
        return name

    n = new_one("ok", "0.2.0")
    d = A.check(source(n), (pub,), 2, "0.1.0")
    trial("check: a new version", isinstance(d, A.Available) and d.version == "0.2.0" and "Novità" in d.note, str(d))
    trial("check: the same version", A.check(source(n), (pub,), 2, "0.2.0") is None)
    trial("check: one older than the installed", A.check(source(n), (pub,), 2, "0.3.0") is None)
    trial("check: wrong key, no announcement", A.check(source(n), (other,), 2, "0.1.0") is None)
    b = new_one("base", "0.2.0", base=3)
    r = A.check(source(b), (pub,), 2, "0.1.0")
    trial("check: higher base, the full package is needed", isinstance(r, str) and "completo" in r, str(r))
    m = new_one("minimi", "0.2.0", minimums={"pacchetto-che-non-esiste-xyz": "1"})
    r = A.check(source(m), (pub,), 2, "0.1.0")
    trial("check: minimum package missing", isinstance(r, str) and "completo" in r, str(r))
    trial("check: host not allowed", A.check(A.Source(source(n).api, ("esempio.it",), False), (pub,), 2, "0.1.0") is None)
    trial("check: no network", A.check(A.Source("http://127.0.0.1:9/x", ("127.0.0.1",), False), (pub,), 2, "0.1.0") is None)

    folder = tmp / "scarichi"
    folder.mkdir()
    z = A.download(d, folder, source(n))
    trial("download: right file", z.is_file() and hashlib.sha256(z.read_bytes()).hexdigest() == d.sha256)
    h = new_one("hash", "0.2.0", wrong_hash=True)
    dh = A.check(source(h), (pub,), 2, "0.1.0")
    trial("download: different hash, discarded", "controllo" in raises(A.download, dh, folder / "h", source(h)) if dh else False)
    trial("download: no half-written file left", not list((folder / "h").glob("*")) if (folder / "h").exists() else True)
    big = A.Available(**{**d.__dict__, "size": A.MAX_ZIP + 1})
    trial("download: too big", "grande" in raises(A.download, big, folder, source(n)))
    who_updates(tmp, source, pub, n)
    server.shutdown()
    return d, z


def who_updates(tmp: Path, source, pub: str, name: str) -> None:
    """The rules that touch the user (grillo/updater.py), with the fake release «ok» (0.2.0)."""
    import threading

    from grillo import updater as G

    G.RESTART_WAIT = 0.01
    # No voice of the catalog is missing: otherwise, on a PC without them, «already up to date» would really download them
    # from the network into modelli\\piper.
    G.download_voices.missing_ones = lambda *a, **k: []

    def new(mode="ask", busy=False, version="0.1.0", release_name=name):
        root = tmp / f"ag-{len(spoken_all)}"
        (root / "grillo").mkdir(parents=True)
        spoken_texts, relaunches = [], []
        spoken_all.append(spoken_texts)
        g = G.Updater(spoken_texts.append, lambda: busy, lambda: relaunches.append(1), threading.Event(), lambda: True, root,
                           source(release_name), (pub,), version, 2, lambda: mode)
        return g, spoken_texts, relaunches, root

    spoken_all: list = []
    g, spoken_texts, relaunches, _ = new()
    g.check_and_announce()
    g.check_and_announce()
    trial("announcement: only once, with the key to update", len(spoken_texts) == 1 and "0.2.0" in spoken_texts[0] and "più U" in spoken_texts[0], str(spoken_texts))
    g, spoken_texts, relaunches, _ = new(mode="notify")
    g.check_and_announce()
    trial("announcement: in «avvisa» mode without the key", len(spoken_texts) == 1 and "più U" not in spoken_texts[0], str(spoken_texts))
    calls = []
    truth, A.check = A.check, lambda *a, **k: calls.append(1)
    try:
        g, spoken_texts, relaunches, _ = new(mode="off")
        g.check_and_announce()
        g.request()
    finally:
        A.check = truth
    trial("off: no network request, and it says so if asked", not calls and len(spoken_texts) == 1 and "spenti" in spoken_texts[0], str(spoken_texts))
    g, spoken_texts, relaunches, root = new()
    g.request()
    trial("request: downloads, prepares, says it restarts and restarts", relaunches == [1] and (root / "aggiornamenti" / "pronto.json").is_file()
          and any("Mi riavvio" in x for x in spoken_texts) and any("Scarico" in x for x in spoken_texts), str(spoken_texts))
    g, spoken_texts, relaunches, root = new(busy=True)
    g.request()
    trial("request with the assistant at work: ready but does not restart", not relaunches and (root / "aggiornamenti" / "pronto.json").is_file()
          and any("ha finito" in x for x in spoken_texts), str(spoken_texts))
    spoken2, relaunches2 = [], []
    g2 = G.Updater(spoken2.append, lambda: False, lambda: relaunches2.append(1), threading.Event(), lambda: True, root,
                        source(name), (pub,), "0.1.0", 2, lambda: "ask")
    g2.request()
    trial("request repeated with the assistant free: does not download again, restarts", relaunches2 == [1] and not any("Scarico" in x for x in spoken2), str(spoken2))
    g, spoken_texts, relaunches, _ = new(version="0.2.0")
    g.request()
    trial("request: already up to date", not relaunches and "già aggiornato" in spoken_texts[-1], str(spoken_texts))
    g, spoken_texts, relaunches, _ = new()
    g.stopped.set()
    g.request()
    trial("request: if Grillo is closing it does not restart", not relaunches)


def swap(tmp: Path, d, z: Path) -> None:
    def installation(name: str) -> Path:
        r = tmp / name
        (r / "grillo").mkdir(parents=True)
        (r / "grillo" / "version.py").write_text('VERSION = "0.1.0"\n', encoding="utf-8")
        return r

    r = installation("i1")
    trial("apply: nothing to apply", A.applica(r) is None)
    A.prepare(z, d, r)
    trial("prepare: ready, the old folder intact", (r / "aggiornamenti" / "pronto.json").is_file()
          and "0.1.0" in (r / "grillo" / "version.py").read_text())
    v = A.applica(r)
    trial("apply: the new one in place of the old", v == "0.2.0" and "0.2.0" in (r / "grillo" / "version.py").read_text()
          and "0.1.0" in (r / "grillo.vecchia" / "version.py").read_text() and not (r / "aggiornamenti" / "pronto.json").exists())
    trial("apply: nothing the second time", A.applica(r) is None)
    trial("start 1 after the update: nothing to say", A.all_avvio(r) is None)
    trial("start 2: still nothing", A.all_avvio(r) is None)
    t = A.all_avvio(r)
    trial("start 3 without success: roll back", bool(t) and "versione precedente" in t
          and "0.1.0" in (r / "grillo" / "version.py").read_text() and "0.2.0" in A.discarded(r), str(t))
    trial("roll back: the discarded update is not tried again", A.discarded(r) == ["0.2.0"])

    r = installation("i2")
    A.prepare(z, d, r)
    A.applica(r)
    A.all_avvio(r)
    A.mark_succeeded(r)
    trial("succeeded: the start after no longer counts", A.all_avvio(r) is None and A.all_avvio(r) is None and A.all_avvio(r) is None
          and "0.2.0" in (r / "grillo" / "version.py").read_text() and not (r / "aggiornamenti" / "in_prova.json").exists())

    r = installation("i3")
    A.prepare(z, d, r)
    A.applica(r)
    (r / "grillo").rename(r / "grillo.sparita")  # as if the application had been interrupted between the two renames
    t = A.all_avvio(r)
    trial("interruption: at start the old one is restored", (r / "grillo" / "version.py").is_file() and bool(t), str(t))

    r = installation("i4")
    trial("go_back: without an old version, no", A.go_back(r) is False)
    A.prepare(z, d, r)
    A.applica(r)
    A.mark_succeeded(r)
    trial("go_back: with the old one, yes", A.go_back(r) is True and "0.1.0" in (r / "grillo" / "version.py").read_text()
          and "0.2.0" in A.discarded(r))
    r = installation("i5")
    A.prepare(z, d, r)
    A.applica(r)
    heavy = r / "grillo" / "version.py"
    trial("prepare: discards an invalid zip", "eseguibile" in raises(A.prepare, tmp / "z-with-a-dll.zip", d, r))
    trial("apply: the version written in the state", json.loads((r / "aggiornamenti" / "in_prova.json").read_text())["versione"] == "0.2.0" and heavy.exists())


def publication(tmp: Path) -> None:
    k, pub = key()
    trial("publication: the real keys are two, in hexadecimal", len(A.KEYS) == 2
          and all(len(c) == 64 and bytes.fromhex(c) for c in A.KEYS))
    trial("publication: key inside the repo rejected", not P.key_outside_repo(ROOT / "tools" / "k.key"))
    trial("publication: key outside the repo accepted", P.key_outside_repo(tmp / "k.key"))
    secret = k.encode().hex()
    f = tmp / "contiene.txt"
    f.write_text("prima " + secret + " dopo")
    g = tmp / "pulito.txt"
    g.write_text("niente")
    trial("publication: finds the key inside a file", P.contains_key(f, secret) and not P.contains_key(g, secret))
    output = tmp / "release"
    z = P.build("9.9.9", 2, {}, "prova", output)
    trial("publication: the code zip is valid", not raises(A.check_zip, z))
    trial("publication: no binaries or cache", all(not n.endswith((".pyc", ".dll", ".exe")) and "__pycache__" not in n
                                                       for n in zipfile.ZipFile(z).namelist()))
    old_cells = A.KEYS
    A.KEYS = (pub,)
    try:
        s = P.signature("9.9.9", secret, output)
        man = A.verify_manifest((output / "grillo-9.9.9.json").read_bytes(), s.read_bytes(), (pub,))
        trial("publication: signed and verifiable manifest", man["versione"] == "9.9.9"
              and man["sha256"] == hashlib.sha256(z.read_bytes()).hexdigest())
        A.KEYS = old_cells
        trial("publication: an unlisted key stops the script", bool(raises_exit(P.signature, "9.9.9", secret, output)))
    finally:
        A.KEYS = old_cells


def raises_exit(f, *a) -> str:
    try:
        f(*a)
    except SystemExit as e:
        return str(e)
    return ""


def hard_cases(tmp: Path, d, z: Path) -> None:
    def installation(name: str) -> Path:
        r = tmp / name
        (r / "grillo").mkdir(parents=True)
        (r / "grillo" / "version.py").write_text('VERSION = "0.1.0"\n', encoding="utf-8")
        return r

    r = installation("d1")
    A.prepare(z, d, r)
    (r / "grillo").rename(r / "grillo.vecchia")  # grillo\\ gone and the old one is the only copy
    trial("apply: without grillo\\ it does not touch the old one", A.applica(r) is None and (r / "grillo.vecchia" / "version.py").is_file())

    r = installation("d2")
    A.prepare(z, d, r)
    A.applica(r)
    trial("on_trial: after the application, yes", A.on_trial(r))
    trial("mark_failed: marks", A.mark_failed(r))
    t1 = A.all_avvio(r)
    trial("failed: at the first start after, the old one returns", bool(t1) and "precedente" in t1
          and "0.1.0" in (r / "grillo" / "version.py").read_text() and not A.on_trial(r), str(t1))
    trial("mark_failed: without a trial it does nothing", A.mark_failed(r) is False)

    r = installation("d3")
    trial("ask_rollback: without an old one, no", A.ask_rollback(r) is False)
    A.prepare(z, d, r)
    A.applica(r)
    A.mark_succeeded(r)
    trial("ask_rollback: with the old one, yes", A.ask_rollback(r) is True)
    t2 = A.all_avvio(r)
    trial("ask_rollback: at restart the old one returns, with the right sentence", t2 == "Ho rimesso la versione precedente."
          and "0.1.0" in (r / "grillo" / "version.py").read_text() and "0.2.0" in A.discarded(r), str(t2))

    f = A.Source("https://api.github.com/x", ("api.github.com", ".githubusercontent.com"))
    handler = A._AllowedOnly(f)
    trial("redirect: to a host not allowed, rejected",
          "ammessi" in raises(handler.redirect_request, None, None, 302, "", {}, "https://esempio.org/x"))
    trial("host: subdomain allowed, similar host not", A._allowed("https://objects.githubusercontent.com/a", f)
          and not A._allowed("https://githubusercontent.com.evil.it/a", f) and not A._allowed("http://api.github.com/x", f))


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="grillo-agg-") as t:
        tmp = Path(t)
        signatures(tmp)
        dangerous_zips(tmp)
        d, z = network(tmp)
        swap(tmp, d, z)
        hard_cases(tmp, d, z)
        publication(tmp)
    ko = 0
    for name, ok, detail in outcomes:
        print(("ok  " if ok else "NO  ") + name + (f"  [{detail}]" if detail and not ok else ""))
        ko += not ok
    print(f"\n{len(outcomes) - ko} of {len(outcomes)}")
    sys.exit(1 if ko else 0)


PORT = 0
if __name__ == "__main__":
    main()
