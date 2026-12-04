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
    assert [(e[1], e[2]) for e in visti] == [("Copiato", "jaws")]   # il vuoto risponde vero e non si dice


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
print(d.nvdaController_testIfRunning(), d.nvdaController_speakText(sys.argv[2]) if len(sys.argv) > 2 else "-")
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
        time.sleep(0.3)
        assert [(e[1], e[2]) for e in visti] == [("prova nvda", "nvda")]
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
        assert app.stdout.readline().strip() != "True"   # falso o errore: per l'app qui JAWS non c'è più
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
        time.sleep(0.3)
        assert [(e[1], e[2]) for e in visti] == [("da trentadue", "nvda")]
    finally:
        n.ferma()
