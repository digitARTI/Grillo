# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove degli aggiornamenti (grillo/aggiorna.py): firma, controllo delle release, scarico, zip, applicazione
e ritorno alla versione precedente. Una finta release servita da un server locale; niente rete vera, niente
tasti. Serve PyNaCl.

    .venv\\Scripts\\python tools\\prova_aggiornamenti.py
"""

import hashlib
import json
import re
import sys
import tempfile
import threading
import zipfile
from functools import partial
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nacl.signing import SigningKey  # noqa: E402

from grillo import aggiorna as A  # noqa: E402
from tools import pubblica_release as P  # noqa: E402

esiti: list[tuple[str, bool, str]] = []


def prova(nome: str, ok: bool, dettaglio: str = "") -> None:
    esiti.append((nome, bool(ok), dettaglio))


def solleva(f, *a, **k) -> str:
    try:
        f(*a, **k)
    except A.ErroreAggiornamento as e:
        return str(e)
    return ""


def chiave() -> tuple[SigningKey, str]:
    k = SigningKey.generate()
    return k, k.verify_key.encode().hex()


def zip_di(percorso: Path, voci: dict[str, bytes]) -> None:
    with zipfile.ZipFile(percorso, "w") as z:
        for nome, dati in voci.items():
            z.writestr(nome, dati)


def release(cartella: Path, k: SigningKey, versione: str, base: int = 2, minimi: dict | None = None,
            voci: dict | None = None, hash_sbagliato: bool = False) -> None:
    """Scrive in cartella quello che GitHub servirebbe: l'API e i tre asset."""
    voci = voci or {"grillo/__init__.py": b"", "grillo/versione.py": f'VERSIONE = "{versione}"\nBASE = {base}\n'.encode()}
    z = cartella / f"grillo-{versione}.zip"
    zip_di(z, voci)
    dati = z.read_bytes()
    man = {"versione": versione, "base": base, "pacchetti_minimi": minimi or {}, "file": z.name,
           "dimensione": len(dati), "sha256": "0" * 64 if hash_sbagliato else hashlib.sha256(dati).hexdigest(),
           "note": f"Novità della {versione}."}
    mb = json.dumps(man).encode()
    (cartella / f"grillo-{versione}.json").write_bytes(mb)
    (cartella / f"grillo-{versione}.json.sig").write_bytes(k.sign(mb).signature)
    base_url = f"http://127.0.0.1:{PORTA}/{cartella.name}"
    api = {"tag_name": f"v{versione}", "assets": [{"name": n, "browser_download_url": f"{base_url}/{n}"}
                                                  for n in (z.name, f"grillo-{versione}.json", f"grillo-{versione}.json.sig")]}
    (cartella.parent / f"{cartella.name}.api.json").write_text(json.dumps(api), encoding="utf-8")


class Silenzioso(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def firme(tmp: Path) -> None:
    k1, p1 = chiave()
    k2, p2 = chiave()
    _, p3 = chiave()
    m = json.dumps({"versione": "0.2.0"}).encode()
    s = k2.sign(m).signature
    prova("firma: valida con la seconda chiave dell'elenco", A.verifica_manifesto(m, s, (p1, p2))["versione"] == "0.2.0")
    prova("firma: nessuna chiave dell'elenco la riconosce", "firma" in solleva(A.verifica_manifesto, m, s, (p1, p3)))
    prova("firma: manifesto cambiato dopo la firma", "firma" in solleva(A.verifica_manifesto, m + b" ", s, (p1, p2)))
    prova("firma: elenco vuoto", bool(solleva(A.verifica_manifesto, m, s, ())))
    prova("versioni: 0.10.0 è dopo 0.9.0", A.numeri("0.10.0") > A.numeri("0.9.0") and A.numeri("1.0.0") > A.numeri("0.99.9"))
    prova("versioni: testo senza senso", bool(solleva(A.numeri, "abc")))
    prova("pacchetti: uno che c'è", A.pacchetti_ok({"pip": "0"}))
    prova("pacchetti: uno che manca", not A.pacchetti_ok({"pacchetto-che-non-esiste-xyz": "1.0"}))
    prova("pacchetti: versione troppo alta", not A.pacchetti_ok({"pip": "999"}))


def zip_pericolosi(tmp: Path) -> None:
    def prova_zip(nome, voci, atteso):
        z = tmp / ("z-" + re.sub(r"\W+", "-", nome) + ".zip")
        zip_di(z, voci)
        prova(f"zip: {nome}", atteso in solleva(A.controlla_zip, z) if atteso else not solleva(A.controlla_zip, z))
    ok = {"grillo/__init__.py": b"", "grillo/a.py": b"x=1"}
    prova_zip("valido", ok, "")
    prova_zip("con ..", {**ok, "grillo/../fuori.py": b""}, "percorso")
    prova_zip("percorso assoluto", {**ok, "/etc/x": b""}, "percorso")
    prova_zip("fuori da grillo/", {**ok, "altro/x.py": b""}, "percorso")
    prova_zip("con una dll", {**ok, "grillo/x.dll": b""}, "eseguibile")
    prova_zip("con un bat in maiuscolo", {**ok, "grillo/X.BAT": b""}, "eseguibile")
    prova_zip("pyd con il punto finale", {**ok, "grillo/x.pyd.": b""}, "non ammesso")
    prova_zip("nome riservato", {**ok, "grillo/NUL.txt": b""}, "non ammesso")
    prova_zip("nome con lo spazio finale", {**ok, "grillo/a.py ": b""}, "non ammesso")
    prova_zip("senza __init__", {"grillo/a.py": b""}, "versione di Grillo")


def rete(tmp: Path) -> None:
    k, pub = chiave()
    _, altra = chiave()
    sito = tmp / "sito"
    sito.mkdir()
    server = HTTPServer(("127.0.0.1", 0), partial(Silenzioso, directory=str(sito)))
    global PORTA
    PORTA = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fonte = lambda nome: A.Fonte(f"http://127.0.0.1:{PORTA}/{nome}.api.json", ("127.0.0.1",), https=False)  # noqa: E731

    def nuova(nome, versione, **kw):
        (sito / nome).mkdir(exist_ok=True)
        release(sito / nome, k, versione, **kw)
        return nome

    n = nuova("ok", "0.2.0")
    d = A.controlla(fonte(n), (pub,), 2, "0.1.0")
    prova("controllo: una versione nuova", isinstance(d, A.Disponibile) and d.versione == "0.2.0" and "Novità" in d.note, str(d))
    prova("controllo: la stessa versione", A.controlla(fonte(n), (pub,), 2, "0.2.0") is None)
    prova("controllo: una più vecchia dell'installata", A.controlla(fonte(n), (pub,), 2, "0.3.0") is None)
    prova("controllo: chiave sbagliata, nessun annuncio", A.controlla(fonte(n), (altra,), 2, "0.1.0") is None)
    b = nuova("base", "0.2.0", base=3)
    r = A.controlla(fonte(b), (pub,), 2, "0.1.0")
    prova("controllo: base più alta, serve il pacchetto completo", isinstance(r, str) and "completo" in r, str(r))
    m = nuova("minimi", "0.2.0", minimi={"pacchetto-che-non-esiste-xyz": "1"})
    r = A.controlla(fonte(m), (pub,), 2, "0.1.0")
    prova("controllo: pacchetto minimo mancante", isinstance(r, str) and "completo" in r, str(r))
    prova("controllo: host non ammesso", A.controlla(A.Fonte(fonte(n).api, ("esempio.it",), False), (pub,), 2, "0.1.0") is None)
    prova("controllo: rete assente", A.controlla(A.Fonte("http://127.0.0.1:9/x", ("127.0.0.1",), False), (pub,), 2, "0.1.0") is None)

    cartella = tmp / "scarichi"
    cartella.mkdir()
    z = A.scarica(d, cartella, fonte(n))
    prova("scarico: file giusto", z.is_file() and hashlib.sha256(z.read_bytes()).hexdigest() == d.sha256)
    h = nuova("hash", "0.2.0", hash_sbagliato=True)
    dh = A.controlla(fonte(h), (pub,), 2, "0.1.0")
    prova("scarico: hash diverso, scartato", "controllo" in solleva(A.scarica, dh, cartella / "h", fonte(h)) if dh else False)
    prova("scarico: nessun file lasciato a metà", not list((cartella / "h").glob("*")) if (cartella / "h").exists() else True)
    grande = A.Disponibile(**{**d.__dict__, "dimensione": A.MAX_ZIP + 1})
    prova("scarico: troppo grande", "grande" in solleva(A.scarica, grande, cartella, fonte(n)))
    chi_aggiorna(tmp, fonte, pub, n)
    server.shutdown()
    return d, z


def chi_aggiorna(tmp: Path, fonte, pub: str, nome: str) -> None:
    """Le regole che toccano l'utente (grillo/aggiornatore.py), con la finta release «ok» (0.2.0)."""
    import threading

    from grillo import aggiornatore as G

    G.ATTESA_RIAVVIO = 0.01

    def nuovo(modo="chiedi", occupato=False, versione="0.1.0", nome_release=nome):
        radice = tmp / f"ag-{len(detti_tutti)}"
        (radice / "grillo").mkdir(parents=True)
        detti, ril = [], []
        detti_tutti.append(detti)
        g = G.Aggiornatore(detti.append, lambda: occupato, lambda: ril.append(1), threading.Event(), lambda: True, radice,
                           fonte(nome_release), (pub,), versione, 2, lambda: modo)
        return g, detti, ril, radice

    detti_tutti: list = []
    g, detti, ril, _ = nuovo()
    g.controlla_e_annuncia()
    g.controlla_e_annuncia()
    prova("annuncio: una volta sola, con il tasto per aggiornare", len(detti) == 1 and "0.2.0" in detti[0] and "più U" in detti[0], str(detti))
    g, detti, ril, _ = nuovo(modo="avvisa")
    g.controlla_e_annuncia()
    prova("annuncio: in modo «avvisa» senza il tasto", len(detti) == 1 and "più U" not in detti[0], str(detti))
    chiamate = []
    vera, A.controlla = A.controlla, lambda *a, **k: chiamate.append(1)
    try:
        g, detti, ril, _ = nuovo(modo="spento")
        g.controlla_e_annuncia()
        g.richiesta()
    finally:
        A.controlla = vera
    prova("spento: nessuna richiesta di rete, e lo dice se glielo chiedi", not chiamate and len(detti) == 1 and "spenti" in detti[0], str(detti))
    g, detti, ril, radice = nuovo()
    g.richiesta()
    prova("richiesta: scarica, prepara, dice che si riavvia e riavvia", ril == [1] and (radice / "aggiornamenti" / "pronto.json").is_file()
          and any("Mi riavvio" in x for x in detti) and any("Scarico" in x for x in detti), str(detti))
    g, detti, ril, radice = nuovo(occupato=True)
    g.richiesta()
    prova("richiesta con l'assistente al lavoro: pronto ma non riavvia", not ril and (radice / "aggiornamenti" / "pronto.json").is_file()
          and any("ha finito" in x for x in detti), str(detti))
    detti2, ril2 = [], []
    g2 = G.Aggiornatore(detti2.append, lambda: False, lambda: ril2.append(1), threading.Event(), lambda: True, radice,
                        fonte(nome), (pub,), "0.1.0", 2, lambda: "chiedi")
    g2.richiesta()
    prova("richiesta ripetuta a assistente libero: non riscarica, riavvia", ril2 == [1] and not any("Scarico" in x for x in detti2), str(detti2))
    g, detti, ril, _ = nuovo(versione="0.2.0")
    g.richiesta()
    prova("richiesta: già aggiornato", not ril and "già aggiornato" in detti[-1], str(detti))
    g, detti, ril, _ = nuovo()
    g.fermo.set()
    g.richiesta()
    prova("richiesta: se Grillo si sta chiudendo non si riavvia", not ril)


def scambio(tmp: Path, d, z: Path) -> None:
    def installazione(nome: str) -> Path:
        r = tmp / nome
        (r / "grillo").mkdir(parents=True)
        (r / "grillo" / "versione.py").write_text('VERSIONE = "0.1.0"\n', encoding="utf-8")
        return r

    r = installazione("i1")
    prova("applica: niente da applicare", A.applica(r) is None)
    A.prepara(z, d, r)
    prova("prepara: pronto, la cartella vecchia intatta", (r / "aggiornamenti" / "pronto.json").is_file()
          and "0.1.0" in (r / "grillo" / "versione.py").read_text())
    v = A.applica(r)
    prova("applica: la nuova al posto della vecchia", v == "0.2.0" and "0.2.0" in (r / "grillo" / "versione.py").read_text()
          and "0.1.0" in (r / "grillo.vecchia" / "versione.py").read_text() and not (r / "aggiornamenti" / "pronto.json").exists())
    prova("applica: la seconda volta niente", A.applica(r) is None)
    prova("avvio 1 dopo l'aggiornamento: niente da dire", A.all_avvio(r) is None)
    prova("avvio 2: ancora niente", A.all_avvio(r) is None)
    t = A.all_avvio(r)
    prova("avvio 3 senza successo: ritorno indietro", bool(t) and "versione precedente" in t
          and "0.1.0" in (r / "grillo" / "versione.py").read_text() and "0.2.0" in A.scartate(r), str(t))
    prova("ritorno indietro: l'aggiornamento scartato non si riprova", A.scartate(r) == ["0.2.0"])

    r = installazione("i2")
    A.prepara(z, d, r)
    A.applica(r)
    A.all_avvio(r)
    A.segna_riuscito(r)
    prova("riuscito: l'avvio dopo non conta più", A.all_avvio(r) is None and A.all_avvio(r) is None and A.all_avvio(r) is None
          and "0.2.0" in (r / "grillo" / "versione.py").read_text() and not (r / "aggiornamenti" / "in_prova.json").exists())

    r = installazione("i3")
    A.prepara(z, d, r)
    A.applica(r)
    (r / "grillo").rename(r / "grillo.sparita")  # come se l'applicazione si fosse interrotta tra le due rinomine
    t = A.all_avvio(r)
    prova("interruzione: all'avvio si ripristina la vecchia", (r / "grillo" / "versione.py").is_file() and bool(t), str(t))

    r = installazione("i4")
    prova("torna_indietro: senza versione vecchia, no", A.torna_indietro(r) is False)
    A.prepara(z, d, r)
    A.applica(r)
    A.segna_riuscito(r)
    prova("torna_indietro: con la vecchia, sì", A.torna_indietro(r) is True and "0.1.0" in (r / "grillo" / "versione.py").read_text()
          and "0.2.0" in A.scartate(r))
    r = installazione("i5")
    A.prepara(z, d, r)
    A.applica(r)
    pesante = r / "grillo" / "versione.py"
    prova("prepara: scarta uno zip non valido", "eseguibile" in solleva(A.prepara, tmp / "z-con-una-dll.zip", d, r))
    prova("applica: la versione scritta nello stato", json.loads((r / "aggiornamenti" / "in_prova.json").read_text())["versione"] == "0.2.0" and pesante.exists())


def pubblicazione(tmp: Path) -> None:
    k, pub = chiave()
    prova("pubblicazione: le chiavi vere sono due, in esadecimale", len(A.CHIAVI) == 2
          and all(len(c) == 64 and bytes.fromhex(c) for c in A.CHIAVI))
    prova("pubblicazione: chiave dentro il repo rifiutata", not P.chiave_fuori_dal_repo(ROOT / "tools" / "k.key"))
    prova("pubblicazione: chiave fuori dal repo accettata", P.chiave_fuori_dal_repo(tmp / "k.key"))
    segreta = k.encode().hex()
    f = tmp / "contiene.txt"
    f.write_text("prima " + segreta + " dopo")
    g = tmp / "pulito.txt"
    g.write_text("niente")
    prova("pubblicazione: trova la chiave dentro un file", P.contiene_chiave(f, segreta) and not P.contiene_chiave(g, segreta))
    uscita = tmp / "release"
    z = P.costruisci("9.9.9", 2, {}, "prova", uscita)
    prova("pubblicazione: lo zip del codice è valido", not solleva(A.controlla_zip, z))
    prova("pubblicazione: senza binari né cache", all(not n.endswith((".pyc", ".dll", ".exe")) and "__pycache__" not in n
                                                       for n in zipfile.ZipFile(z).namelist()))
    vecchie = A.CHIAVI
    A.CHIAVI = (pub,)
    try:
        s = P.firma("9.9.9", segreta, uscita)
        man = A.verifica_manifesto((uscita / "grillo-9.9.9.json").read_bytes(), s.read_bytes(), (pub,))
        prova("pubblicazione: manifesto firmato e verificabile", man["versione"] == "9.9.9"
              and man["sha256"] == hashlib.sha256(z.read_bytes()).hexdigest())
        A.CHIAVI = vecchie
        prova("pubblicazione: una chiave non elencata fa fermare lo script", bool(solleva_uscita(P.firma, "9.9.9", segreta, uscita)))
    finally:
        A.CHIAVI = vecchie


def solleva_uscita(f, *a) -> str:
    try:
        f(*a)
    except SystemExit as e:
        return str(e)
    return ""


def casi_difficili(tmp: Path, d, z: Path) -> None:
    def installazione(nome: str) -> Path:
        r = tmp / nome
        (r / "grillo").mkdir(parents=True)
        (r / "grillo" / "versione.py").write_text('VERSIONE = "0.1.0"\n', encoding="utf-8")
        return r

    r = installazione("d1")
    A.prepara(z, d, r)
    (r / "grillo").rename(r / "grillo.vecchia")  # grillo\\ sparita e la vecchia è l'unica copia
    prova("applica: senza grillo\\ non tocca la vecchia", A.applica(r) is None and (r / "grillo.vecchia" / "versione.py").is_file())

    r = installazione("d2")
    A.prepara(z, d, r)
    A.applica(r)
    prova("in_prova: dopo l'applicazione sì", A.in_prova(r))
    prova("segna_fallita: segna", A.segna_fallita(r))
    t1 = A.all_avvio(r)
    prova("fallita: al primo avvio dopo torna la vecchia", bool(t1) and "precedente" in t1
          and "0.1.0" in (r / "grillo" / "versione.py").read_text() and not A.in_prova(r), str(t1))
    prova("segna_fallita: senza prova non fa niente", A.segna_fallita(r) is False)

    r = installazione("d3")
    prova("chiedi_ritorno: senza vecchia, no", A.chiedi_ritorno(r) is False)
    A.prepara(z, d, r)
    A.applica(r)
    A.segna_riuscito(r)
    prova("chiedi_ritorno: con la vecchia, sì", A.chiedi_ritorno(r) is True)
    t2 = A.all_avvio(r)
    prova("chiedi_ritorno: al riavvio torna la vecchia, con la frase giusta", t2 == "Ho rimesso la versione precedente."
          and "0.1.0" in (r / "grillo" / "versione.py").read_text() and "0.2.0" in A.scartate(r), str(t2))

    f = A.Fonte("https://api.github.com/x", ("api.github.com", ".githubusercontent.com"))
    gestore = A._SoloAmmessi(f)
    prova("reindirizzamento: verso un host non ammesso, rifiutato",
          "ammessi" in solleva(gestore.redirect_request, None, None, 302, "", {}, "https://esempio.org/x"))
    prova("host: sottodominio ammesso, host simile no", A._ammesso("https://objects.githubusercontent.com/a", f)
          and not A._ammesso("https://githubusercontent.com.evil.it/a", f) and not A._ammesso("http://api.github.com/x", f))


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="grillo-agg-") as t:
        tmp = Path(t)
        firme(tmp)
        zip_pericolosi(tmp)
        d, z = rete(tmp)
        scambio(tmp, d, z)
        casi_difficili(tmp, d, z)
        pubblicazione(tmp)
    ko = 0
    for nome, ok, dett in esiti:
        print(("ok  " if ok else "NO  ") + nome + (f"  [{dett}]" if dett and not ok else ""))
        ko += not ok
    print(f"\n{len(esiti) - ko} su {len(esiti)}")
    sys.exit(1 if ko else 0)


PORTA = 0
if __name__ == "__main__":
    main()
