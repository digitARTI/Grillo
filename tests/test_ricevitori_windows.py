# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei ricevitori che hanno bisogno di Windows vero: COM, registro, il programma di NVDA.

Si lanciano su Windows (python -m pytest tests/test_ricevitori_windows.py); altrove si saltano.
Il client di NVDA si cerca in GRILLO_CLIENT_NVDA (una nvdaControllerClient a 64 bit): senza, le
prove che lo usano si saltano.
"""

import os
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="serve Windows")

from grillo import ricevitori as r  # noqa: E402

CHIAVE = r"Software\Classes\FreedomSci.JawsApi"

# Come chiama Sonarpad: per nome, in modo tardivo. Stampa quello che risponde e quanto ci mette.
CLIENTE_JAWS = r'''
import sys, time
import win32com.client.dynamic as d
t = time.perf_counter()
try:
    j = d.Dispatch("FreedomSci.JawsApi")
    for testo in sys.argv[1:]:
        print("SayString", repr(j.SayString(testo, False)))
    j.StopSpeech()
    print("RunFunction", repr(j.RunFunction('BrailleString("x")')))
except Exception as e:
    print("ERRORE", type(e).__name__)
print("secondi", round(time.perf_counter() - t, 2))
'''

# Un lettore finto in un altro processo: tiene acceso il ricevitore di JAWS finché non lo si uccide.
SERVENTE = r'''
import sys, time
sys.coinit_flags = 0
from grillo import ricevitori as r
j = r.RicevitoreJaws(r.Ingresso(lambda e: None))
print("avviato", j.avvia(), flush=True)
time.sleep(60)
'''


def _cliente(*testi):
    fatto = subprocess.run([sys.executable, "-c", CLIENTE_JAWS, *testi], capture_output=True, text=True, timeout=20)
    return fatto.stdout


def _aspetta(condizione, secondi=5.0):
    fine = time.monotonic() + secondi
    while not condizione() and time.monotonic() < fine:
        time.sleep(0.02)
    return condizione()


def _secondi(uscita):
    return float(uscita.rsplit("secondi", 1)[1])


def _registrato():
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHIAVE))
        return True
    except OSError:
        return False


@pytest.fixture
def jaws():
    visti = []
    j = r.RicevitoreJaws(r.Ingresso(visti.append))
    assert j.avvia() and j.attivo
    yield j, visti
    j.ferma()


def test_jaws_say_string_arriva_a_grillo(jaws):
    _, visti = jaws
    uscita = _cliente("      Copiato", "")
    assert uscita.count("SayString True") == 2 and "RunFunction True" in uscita and "ERRORE" not in uscita
    # Il vuoto risponde vero e non si dice; BrailleString("x") arriva per la barra.
    assert [(e[0], e[1], e[2]) for e in visti] == [("detto_da_app", "Copiato", "jaws"), ("braille_da_app", "x", "jaws")]


def test_jaws_fermato_non_resta_registrato(jaws):
    j, _ = jaws
    assert _registrato() and not r.progid_altrui()
    j.ferma()
    assert not j.attivo and not _registrato()
    uscita = _cliente("x")
    assert "ERRORE" in uscita and _secondi(uscita) < 2


def test_jaws_lettore_caduto_non_fa_aspettare():
    servente = subprocess.Popen([sys.executable, "-c", SERVENTE], stdout=subprocess.PIPE, text=True)
    try:
        assert servente.stdout.readline().strip() == "avviato True"
        assert "SayString True" in _cliente("vivo")
        servente.kill()
        servente.wait(5)
        assert _registrato()                         # la caduta lascia le chiavi
        uscita = _cliente("morto")
        assert "ERRORE" in uscita and _secondi(uscita) < 2
    finally:
        servente.kill()
        r.togli_registrazione()
    assert not _registrato()


def test_jaws_si_riavvia_sui_resti_di_una_caduta():
    r.RicevitoreJaws._registra()                     # chiavi rimaste, nessuno che serve
    j = r.RicevitoreJaws(r.Ingresso(lambda e: None))
    try:
        assert j.avvia()
        assert "SayString True" in _cliente("dopo")
    finally:
        j.ferma()


def test_togli_registrazione_senza_niente_non_e_un_errore():
    r.togli_registrazione()
    r.togli_registrazione()
    assert not _registrato()


CLIENT_NVDA = os.environ.get("GRILLO_CLIENT_NVDA", "")
CLIENTE_NVDA = r'''
import ctypes, sys
d = ctypes.WinDLL(sys.argv[1])
d.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
d.nvdaController_brailleMessage.argtypes = [ctypes.c_wchar_p]
f = d.nvdaController_brailleMessage if len(sys.argv) > 3 else d.nvdaController_speakText
print(d.nvdaController_testIfRunning(), f(sys.argv[2]) if len(sys.argv) > 2 else "-")
'''


@pytest.mark.skipif(not os.path.exists(CLIENT_NVDA), reason="manca GRILLO_CLIENT_NVDA")
def test_nvda_programma_vero_e_client_vero():
    visti = []
    n = r.RicevitoreNvda(r.Ingresso(visti.append))

    def chiama(*a):
        return subprocess.run([sys.executable, "-c", CLIENTE_NVDA, CLIENT_NVDA, *a], capture_output=True,
                              text=True, timeout=30).stdout.split()

    try:
        assert n.avvia()
        assert chiama("prova nvda") == ["0", "0"]
        assert _aspetta(lambda: visti)
        assert [(e[1], e[2]) for e in visti] == [("prova nvda", "nvda")]
        assert chiama("riga 3", "braille") == ["0", "0"]   # brailleMessage: arriva come braille, non come voce
        assert _aspetta(lambda: len(visti) == 2)
        assert visti[1][:3] == ("braille_da_app", "riga 3", "nvda")
        assert not r.RicevitoreNvda(r.Ingresso(lambda e: None)).avvia()   # il nome è già preso
        n.ferma()
        assert chiama()[0] != "0"                    # chiuso il programma, il nome è libero
    finally:
        n.ferma()


# Un'applicazione che crea l'oggetto una volta e lo tiene: parla a ogni riga che riceve.
CLIENTE_CHE_TIENE = r'''
import sys
import win32com.client.dynamic as d
j = d.Dispatch("FreedomSci.JawsApi")
print("pronto", flush=True)
for riga in sys.stdin:
    try:
        print(repr(j.SayString(riga.strip(), False)), flush=True)
    except Exception as e:
        print("ERRORE", type(e).__name__, flush=True)
'''


def test_jaws_un_app_che_tiene_l_oggetto_non_parla_piu_a_grillo_spento(jaws):
    j, visti = jaws
    app = subprocess.Popen([sys.executable, "-c", CLIENTE_CHE_TIENE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           text=True)
    try:
        assert app.stdout.readline().strip() == "pronto"
        app.stdin.write("prima\n")
        app.stdin.flush()
        assert app.stdout.readline().strip() == "True"
        j.ferma()                                    # Grillo si fa da parte (JAWS aperto, o impostazione spenta)
        app.stdin.write("dopo\n")
        app.stdin.flush()
        # Falso (l'oggetto risponde ancora) o errore COM (non c'è più): in tutti e due i casi, per l'app, JAWS qui non c'è.
        assert app.stdout.readline().strip() in ("False", "ERRORE com_error")
        assert [e[1] for e in visti] == ["prima"]
    finally:
        app.kill()


# --- applicazioni a 32 bit: il PowerShell a 32 bit di Windows fa da applicazione --------------

PS32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "SysWOW64", "WindowsPowerShell", "v1.0",
                    "powershell.exe")
CLIENT_NVDA_32 = os.environ.get("GRILLO_CLIENT_NVDA_32", "")


def _ps32(comandi):
    fatto = subprocess.run([PS32, "-NoProfile", "-Command", comandi], capture_output=True, text=True, timeout=60)
    return fatto.stdout.split()


@pytest.mark.skipif(not os.path.exists(PS32), reason="manca il PowerShell a 32 bit")
def test_jaws_da_un_applicazione_a_32_bit(jaws):
    _, visti = jaws
    uscita = _ps32("[IntPtr]::Size; $j = New-Object -ComObject FreedomSci.JawsApi; $j.SayString('da trentadue', $false)")
    assert uscita == ["4", "True"]                   # 4: è davvero un processo a 32 bit
    assert [(e[1], e[2]) for e in visti] == [("da trentadue", "jaws")]


@pytest.mark.skipif(not (os.path.exists(PS32) and os.path.exists(CLIENT_NVDA_32)),
                    reason="manca il PowerShell a 32 bit o GRILLO_CLIENT_NVDA_32")
def test_nvda_da_un_applicazione_a_32_bit():
    visti = []
    n = r.RicevitoreNvda(r.Ingresso(visti.append))
    firma = ('[DllImport(@"' + CLIENT_NVDA_32 + '")] public static extern int nvdaController_testIfRunning(); '
             '[DllImport(@"' + CLIENT_NVDA_32 + '", CharSet = CharSet.Unicode)] '
             "public static extern int nvdaController_speakText(string testo);")
    try:
        assert n.avvia()
        uscita = _ps32("[IntPtr]::Size; $c = Add-Type -MemberDefinition '" + firma + "' -Name Nvda32 -PassThru; "
                       "$c::nvdaController_testIfRunning(); $c::nvdaController_speakText('da trentadue')")
        assert uscita == ["4", "0", "0"]
        assert _aspetta(lambda: visti)
        assert [(e[1], e[2]) for e in visti] == [("da trentadue", "nvda")]
    finally:
        n.ferma()


# --- il programma di NVDA vero, senza client: nome, chiusura, caduta del lettore ----------------

# Un lettore finto in un altro processo: tiene acceso il programma di NVDA finché non lo si uccide.
PADRE_NVDA = r"""
import time
from grillo import ricevitori as r
n = r.RicevitoreNvda(r.Ingresso(lambda e: None))
print("avviato", n.avvia(), flush=True)
time.sleep(60)
"""


def _nvda_muto():
    return r.RicevitoreNvda(r.Ingresso(lambda e: None))


def test_nvda_il_nome_e_di_uno_solo_e_si_libera():
    primo, secondo = _nvda_muto(), _nvda_muto()
    try:
        assert primo.avvia() and primo.attivo
        assert not secondo.avvia() and "1740" in secondo.motivo   # il nome del servizio è già preso
        primo.ferma()
        assert not primo.attivo
        assert secondo.avvia()                       # chiuso il programma, il nome è libero subito
    finally:
        primo.ferma()
        secondo.ferma()


def test_nvda_lettore_caduto_il_programma_esce_e_libera_il_nome():
    padre = subprocess.Popen([sys.executable, "-c", PADRE_NVDA], stdout=subprocess.PIPE, text=True)
    dopo = _nvda_muto()
    try:
        assert padre.stdout.readline().strip() == "avviato True"
        assert not dopo.avvia()                      # finché il lettore vive il nome è suo
        padre.kill()
        padre.wait(5)
        assert _aspetta(dopo.avvia, 5.0)             # caduto il lettore, il programma esce da solo
    finally:
        padre.kill()
        dopo.ferma()


def test_jaws_registrazione_fallita_non_lascia_chiavi(monkeypatch):
    import pythoncom

    def rotto(*a):
        raise RuntimeError("finto")

    monkeypatch.setattr(pythoncom, "CoRegisterClassObject", rotto)
    j = r.RicevitoreJaws(r.Ingresso(lambda e: None))
    try:
        assert not j.avvia() and "finto" in j.motivo
        assert not _registrato()
    finally:
        j.ferma()


def test_processi_aperti_solo_di_questa_sessione():
    io = os.path.basename(sys.executable).lower()
    assert io in r.processi_aperti()
    assert io not in r.processi_aperti(sessione=0x7FFFFFF0)   # una sessione che non esiste: non siamo lì


# --- il programma di NVDA vero con il client vero e ingresso ostile -------------------------------

CLIENTE_OSTILE = r"""
import ctypes, sys, threading
d = ctypes.WinDLL(sys.argv[1])
d.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
d.nvdaController_speakSsml.argtypes = [ctypes.c_wchar_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
modo = sys.argv[2]
if modo == "ssml":
    ssml = "<speak>uno <mark name='m'/>due &amp; tre</speak>"
    print(d.nvdaController_speakSsml(ssml, -1, 0, 1), d.nvdaController_speakSsml(ssml.replace("uno", "quattro"), -1, 0, 0))
elif modo == "enorme":
    print(d.nvdaController_speakText("x" * 200_000), d.nvdaController_speakText("dopo"))
elif modo == "surrogato":
    print(d.nvdaController_speakText("mezzo \ud83d carattere"), d.nvdaController_speakText("dopo"))
elif modo == "insieme":
    esiti = []
    def parla(n):
        for i in range(50):
            esiti.append(d.nvdaController_speakText(f"filo {n} messaggio {i} " + "abc " * 40))
    fili = [threading.Thread(target=parla, args=(n,)) for n in range(8)]
    [f.start() for f in fili]
    [f.join() for f in fili]
    print(len(esiti), sum(1 for e in esiti if e))
"""


class Tutto:
    """Un ingresso senza limiti, per vedere tutto quello che il programma di NVDA passa."""

    def __init__(self):
        self.visti = []

    def testo(self, grezzo, canale, ssml=False):
        self.visti.append(r.senza_ssml(grezzo) if ssml else r.pulisci(grezzo))


@pytest.fixture
def nvda_vero():
    tutto = Tutto()
    n = r.RicevitoreNvda(tutto)
    assert n.avvia()
    yield n, tutto.visti
    n.ferma()


def _ostile(modo):
    return subprocess.run([sys.executable, "-c", CLIENTE_OSTILE, CLIENT_NVDA, modo], capture_output=True, text=True,
                          timeout=60).stdout.split()


con_client = pytest.mark.skipif(not os.path.exists(CLIENT_NVDA), reason="manca GRILLO_CLIENT_NVDA")


@con_client
def test_nvda_speak_ssml_con_il_client_vero(nvda_vero):
    n, visti = nvda_vero
    assert _ostile("ssml") == ["0", "0"]             # asincrono e sincrono: tutti e due tornano subito
    assert _aspetta(lambda: len(visti) == 2)
    assert visti == ["uno due & tre", "quattro due & tre"] and n.attivo


@con_client
def test_nvda_un_messaggio_enorme_si_taglia_e_il_programma_resta(nvda_vero):
    n, visti = nvda_vero
    assert _ostile("enorme") == ["0", "0"]
    assert _aspetta(lambda: len(visti) == 2)
    assert visti == ["x" * r.LUNGO, "dopo"] and n.attivo


@con_client
def test_nvda_un_mezzo_carattere_non_rompe_niente(nvda_vero):
    n, visti = nvda_vero
    assert _ostile("surrogato")[-1] == "0"           # quello dopo arriva comunque
    assert _aspetta(lambda: "dopo" in visti)
    assert n.attivo and all("\ud83d" not in v for v in visti)
    if len(visti) == 2:
        assert visti[0].startswith("mezzo") and visti[0].endswith("carattere")


@con_client
def test_nvda_tante_chiamate_insieme_arrivano_intere(nvda_vero):
    import re

    n, visti = nvda_vero
    assert _ostile("insieme") == ["400", "0"]        # 8 fili per 50 messaggi, nessun errore
    assert _aspetta(lambda: len(visti) == 400, 10.0)
    giusto = re.compile(r"filo \d messaggio \d+ (abc ){39}abc")
    assert all(giusto.fullmatch(v) for v in visti)   # nessuna riga mescolata con un'altra
    assert len(set(visti)) == 400 and n.attivo


# --- come il lettore dice quello che riceve (Lettore._detto_da_app, senza avviare un lettore) -----

class VoceFinta:
    """Segna quello che le viene chiesto di dire. Con tasto=True, dopo il primo pezzo arriva un tasto."""

    def __init__(self, tasto=False):
        self.gen, self.tasto, self.detti = 0, tasto, []

    def generazione(self):
        return self.gen

    def parla(self):
        return False

    def di(self, testo, interrompi=True, da=None, forza=False, generazione=None, scritto=False):
        self.detti.append((testo, generazione))
        if self.tasto:
            self.gen += 1


@pytest.fixture
def lettore_finto():
    from types import SimpleNamespace

    modulo = pytest.importorskip("grillo.lettore")
    finto = SimpleNamespace(voce=VoceFinta(), ingresso=SimpleNamespace(detto=lambda: None), _arretrato=r.Arretrato(),
                            _annunciati={}, _detti_da_app={}, braille=pytest.importorskip("grillo.braille").Braille(None))
    return modulo.Lettore, finto


def test_lettore_un_tasto_a_meta_ferma_anche_i_pezzi_dopo(lettore_finto):
    Lettore, finto = lettore_finto
    finto.voce = VoceFinta(tasto=True)
    Lettore._detto_da_app(finto, "parole da dire " * 80, "nvda", time.perf_counter())
    assert len(finto.voce.detti) >= 4
    # Tutti i pezzi con la generazione di prima del tasto: la voce, che ora ne ha un'altra, li scarta.
    assert {g for _, g in finto.voce.detti} == {0}


def test_lettore_dopo_un_messaggio_lungo_il_seguente_passa(lettore_finto):
    Lettore, finto = lettore_finto
    t = time.perf_counter()
    Lettore._detto_da_app(finto, "x" * 4000, "nvda", t)
    prima = len(finto.voce.detti)
    Lettore._detto_da_app(finto, "dopo", "nvda", t)   # la voce è ferma: niente in attesa
    assert finto.voce.detti[prima:] == [("dopo", 0)]


def test_lettore_avviso_e_messaggio_uguali_si_dicono_una_volta(lettore_finto):
    Lettore, finto = lettore_finto
    t = time.perf_counter()
    Lettore._detto_da_app(finto, "Copiato", "nvda", t)
    Lettore._annuncio(finto, "Copiato", 0, t)         # la stessa frase come notifica di Windows
    assert [d[0] for d in finto.voce.detti] == ["Copiato"]
    Lettore._annuncio(finto, "Salvato", 0, t)
    Lettore._detto_da_app(finto, "Salvato", "jaws", t)
    assert [d[0] for d in finto.voce.detti] == ["Copiato", "Salvato"]
    Lettore._detto_da_app(finto, "Riga 3", "nvda", t)
    Lettore._detto_da_app(finto, "Riga 3", "nvda", t)   # l'app l'ha detto due volte apposta: due volte
    assert [d[0] for d in finto.voce.detti][2:] == ["Riga 3", "Riga 3"]
