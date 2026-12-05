# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove della logica pura dei ricevitori (girano anche sul Mac: niente Windows)."""

from grillo import ricevitori as r


def test_pulisci():
    assert r.pulisci("      Copiato  \r\n negli appunti ") == "Copiato negli appunti"
    assert r.pulisci("") == "" and r.pulisci("   ") == "" and r.pulisci(None) == ""
    assert r.pulisci("a\x00b\x07c") == "abc"
    assert len(r.pulisci("x" * 100_000)) == r.LUNGO == 5000


def test_senza_ssml():
    assert r.senza_ssml('<speak>Riga <mark name="a"/>12 &amp; fine</speak>') == "Riga 12 & fine"
    assert r.senza_ssml("<speak>ciao") == "ciao"
    assert r.senza_ssml("testo semplice") == "testo semplice"
    assert r.senza_ssml(None) == ""


def test_doppioni():
    d = r.Doppioni()
    assert d.nuovo("Salvato", "nvda", 10.0)
    assert not d.nuovo("Salvato", "jaws", 10.2)      # altro canale, entro mezzo secondo
    assert d.nuovo("Salvato", "nvda", 10.3)          # stesso canale: si ripete
    assert d.nuovo("Salvato", "jaws", 11.0)          # altro canale, ma è passato più di mezzo secondo
    assert d.nuovo("Altro", "jaws", 11.1)


def test_puo_partire():
    assert r.puo_partire("nvda", {"explorer.exe"}, False)[0]
    assert not r.puo_partire("nvda", {"nvda.exe"}, False)[0]
    assert not r.puo_partire("jaws", {"jfw.exe"}, False)[0]
    assert not r.puo_partire("jaws", set(), True)[0]
    assert r.puo_partire("jaws", {"nvda.exe"}, False)[0]
    assert r.puo_partire("nvda", {"nvda.exe"}, False)[1]   # c'è un motivo da scrivere nel diario


def test_ingresso():
    visti = []
    i = r.Ingresso(visti.append)
    i.testo("   Copiato ", "jaws")
    i.testo("", "nvda")
    i.testo(None, "nvda")
    i.testo("   ", "jaws")
    i.testo("Copiato", "nvda")                       # doppione dall'altro canale
    assert [(e[0], e[1], e[2]) for e in visti] == [("detto_da_app", "Copiato", "jaws")]


def test_coda_limitata():
    visti = []
    i = r.Ingresso(visti.append)
    for n in range(50):
        i.testo(f"riga {n}", "nvda")
    assert len(visti) == r.IN_CODA == 20
    i.detto()
    i.testo("riga dopo", "nvda")
    assert len(visti) == 21


# --- il ricevitore di NVDA, con un programma figlio finto che parla lo stesso protocollo ---

import sys
import time

FIGLIO = r'''
import sys
righe = {righe!r}
for r in righe:
    sys.stdout.buffer.write(r.encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()
if {resta!r}:
    sys.stdin.buffer.read()
'''


def _figlio(tmp_path, righe, resta=True):
    f = tmp_path / "figlio.py"
    f.write_text(FIGLIO.format(righe=righe, resta=resta), encoding="utf-8")
    return [sys.executable, str(f)]


def _aspetta(condizione, secondi=3.0):
    fine = time.monotonic() + secondi
    while not condizione() and time.monotonic() < fine:
        time.sleep(0.01)
    return condizione()


def test_nvda_riceve_testo_e_ssml(tmp_path):
    visti = []
    comando = _figlio(tmp_path, ["pronto", "testo\tciao àè €", "ssml\t<speak>uno <mark name='m'/>due</speak>"])
    n = r.RicevitoreNvda(r.Ingresso(visti.append), comando)
    assert n.avvia() and n.attivo
    assert _aspetta(lambda: len(visti) == 2)
    assert [(e[1], e[2]) for e in visti] == [("ciao àè €", "nvda"), ("uno due", "nvda")]
    n.ferma()
    assert not n.attivo


def test_nvda_nome_occupato(tmp_path):
    n = r.RicevitoreNvda(r.Ingresso(lambda e: None), _figlio(tmp_path, ["errore 1740"], resta=False))
    assert not n.avvia() and not n.attivo


def test_nvda_programma_mancante(tmp_path):
    n = r.RicevitoreNvda(r.Ingresso(lambda e: None), [str(tmp_path / "non_esiste.exe")])
    assert not n.avvia() and not n.attivo


def test_nvda_figlio_morto_non_e_attivo(tmp_path):
    n = r.RicevitoreNvda(r.Ingresso(lambda e: None), _figlio(tmp_path, ["pronto"], resta=False))
    assert n.avvia()
    assert _aspetta(lambda: not n.attivo)
    n.ferma()                                        # fermare un figlio già morto non è un errore


def test_nvda_si_riavvia(tmp_path):
    visti = []
    n = r.RicevitoreNvda(r.Ingresso(visti.append), _figlio(tmp_path, ["pronto", "testo\tuno"]))
    assert n.avvia() and _aspetta(lambda: len(visti) == 1)
    n.ferma()
    assert n.avvia() and n.attivo
    n.ferma()


# --- il sorvegliante: accende e spegne i ricevitori ---------------------------------------

class Finto:
    """Un ricevitore finto. cadute: quante volte avvia() fallisce prima di riuscire; -1 solleva."""

    def __init__(self, ingresso, cadute=0):
        self.attivo, self.cadute = False, cadute

    def avvia(self):
        if self.cadute < 0:
            raise OSError("rotto")
        if self.cadute:
            self.cadute -= 1
            return False
        self.attivo = True
        return True

    def ferma(self):
        self.attivo = False


class Orologio:
    def __init__(self):
        self.ora = 100.0

    def __call__(self):
        return self.ora


def _ricevitori(aperti=None, vuole=lambda c: True, fabbriche=None, altrui=lambda: False, orologio=None):
    return r.Ricevitori(lambda e: None, vuole, processi=lambda: set(aperti or ()), ogni=0,
                        fabbriche=fabbriche or {"nvda": Finto, "jaws": Finto}, progid_altrui=altrui,
                        orologio=orologio or Orologio())


def test_si_fa_da_parte_e_torna():
    aperti = {"explorer.exe"}
    r_ = _ricevitori(aperti)
    r_.passo()
    assert r_.attivi() == {"nvda", "jaws"}
    aperti.add("nvda.exe")
    r_.passo()
    assert r_.attivi() == {"jaws"}
    aperti.discard("nvda.exe")
    r_.passo()
    assert r_.attivi() == {"nvda", "jaws"}
    aperti.add("jfw.exe")
    r_.passo()
    assert r_.attivi() == {"nvda"}


def test_jaws_installato_non_si_registra():
    r_ = _ricevitori(altrui=lambda: True)
    r_.passo()
    assert r_.attivi() == {"nvda"}


def test_impostazione_spenta_e_riaccesa():
    volute = {"nvda"}
    r_ = _ricevitori(vuole=lambda c: c in volute)
    r_.passo()
    assert r_.attivi() == {"nvda"}
    volute.add("jaws")
    volute.discard("nvda")
    r_.passo()
    assert r_.attivi() == {"jaws"}


def test_riavvio_dopo_un_avvio_fallito():
    orologio = Orologio()
    r_ = _ricevitori(fabbriche={"nvda": lambda i: Finto(i, cadute=1), "jaws": Finto}, orologio=orologio)
    r_.passo()
    assert r_.attivi() == {"jaws"}
    orologio.ora += 1.0
    r_.passo()
    assert r_.attivi() == {"nvda", "jaws"}


def test_un_avvio_che_fallisce_sempre_si_riprova_sempre_piu_di_rado():
    tentativi = []

    class Rotto(Finto):
        def avvia(self):
            tentativi.append(orologio.ora)
            return False

    orologio = Orologio()
    r_ = _ricevitori(fabbriche={"nvda": Rotto, "jaws": Finto}, orologio=orologio)
    for _ in range(1200):                            # dieci minuti, un giro ogni mezzo secondo
        r_.passo()
        orologio.ora += 0.5
    assert 8 <= len(tentativi) <= 25                 # non 1200: si aspetta sempre di più, fino a un minuto
    assert tentativi[-1] - tentativi[-2] <= 60.0


def test_un_ricevitore_caduto_riparte_ma_non_a_raffica():
    avvii = []

    class Fragile(Finto):
        def avvia(self):
            avvii.append(orologio.ora)
            self.attivo = True
            return True

    orologio = Orologio()
    r_ = _ricevitori(fabbriche={"nvda": Fragile, "jaws": Finto}, orologio=orologio)
    for _ in range(120):
        r_.passo()
        r_._ricevitori["nvda"].attivo = False        # cade subito dopo ogni avvio
        orologio.ora += 0.5
    assert 3 <= len(avvii) <= 12


def test_un_canale_lento_non_ritarda_l_altro():
    import threading

    partito, via = threading.Event(), threading.Event()

    class Lento(Finto):
        def avvia(self):
            partito.set()
            via.wait(5)
            return super().avvia()

    aperti = set()
    r_ = _ricevitori(aperti, fabbriche={"nvda": Finto, "jaws": Lento})
    r_.passo_di("nvda")
    lento = threading.Thread(target=r_.passo_di, args=("jaws",))
    lento.start()
    assert partito.wait(2)
    aperti.add("nvda.exe")
    r_.passo_di("nvda")                              # non aspetta JAWS, che sta ancora partendo
    assert "nvda" not in r_.attivi()
    via.set()
    lento.join(5)


def test_un_ricevitore_rotto_non_ferma_l_altro():
    r_ = _ricevitori(fabbriche={"nvda": lambda i: Finto(i, cadute=-1), "jaws": Finto})
    r_.passo()                                       # non solleva
    assert r_.attivi() == {"jaws"}


def test_chiudi_spegne_tutto():
    r_ = _ricevitori()
    r_.passo()
    r_.chiudi()
    assert r_.attivi() == set()
    r_.passo()                                       # dopo la chiusura non riaccende niente
    assert r_.attivi() == set()


# --- testo ostile o fuori misura (revisione finale) ---------------------------------------

def test_ssml_rotto_e_lungo_non_blocca():
    t = time.perf_counter()
    assert r.senza_ssml("<" * 100_000) is not None
    assert r.senza_ssml("<speak>" + "a <b" * 200_000) is not None
    assert time.perf_counter() - t < 0.5


def test_testo_enorme_si_taglia_prima_di_lavorarlo():
    t = time.perf_counter()
    assert len(r.pulisci("parola " * 5_000_000)) <= r.LUNGO
    assert time.perf_counter() - t < 0.5


def test_surrogati_spaiati_via():
    assert r.pulisci("a\ud800b") == "ab"
    r.pulisci("a\ud800b").encode("utf-8")              # si può scrivere nel diario


def test_a_pezzi():
    assert r.a_pezzi("corto") == ["corto"]
    assert r.a_pezzi("") == []
    testo = " ".join(f"parola{i}" for i in range(600))
    pezzi = r.a_pezzi(testo)
    assert all(len(p) <= r.PEZZO for p in pezzi) and " ".join(pezzi) == testo
    assert all(len(p) <= r.PEZZO for p in r.a_pezzi("x" * 1000)) and "".join(r.a_pezzi("x" * 1000)) == "x" * 1000


def test_arretrato_un_flusso_continuo_non_si_accumula():
    a = r.Arretrato()
    adesso, accettati = 0.0, 0
    for _ in range(900):                             # cinque minuti: tre messaggi da due secondi al secondo
        accettati += a.accetta("x" * 30, adesso, generazione=1)
        adesso += 1 / 3
    assert a.secondi(adesso) <= r.ATTESA + 5         # mai più di ATTESA secondi di voce in attesa
    assert 100 <= accettati < 450


def test_arretrato_un_messaggio_lungo_passa_e_un_tasto_azzera():
    a = r.Arretrato()
    assert a.accetta("x" * 5000, 0.0, generazione=1)     # da solo passa, anche se dura minuti
    assert not a.accetta("dopo", 0.1, generazione=1)     # dietro non si accoda altro
    assert a.accetta("dopo", 0.2, generazione=2)         # un tasto ha zittito la voce: si riparte


def test_arretrato_un_articolo_a_paragrafi_passa_tutto():
    a = r.Arretrato()                                    # un'app che legge: sei paragrafi in un secondo
    assert all(a.accetta("x" * 500, i * 0.1, generazione=1) for i in range(6))


def test_arretrato_la_voce_ferma_azzera_la_stima():
    a = r.Arretrato()
    assert a.accetta("x" * 5000, 0.0, generazione=1)     # stimato cinque minuti e mezzo
    assert not a.accetta("dopo", 100.0, generazione=1)
    # La voce ha finito prima della stima (o era spenta): non c'è niente in attesa, si accetta.
    assert a.accetta("dopo", 100.0, generazione=1, ferma=True)
    assert a.secondi(100.0) < 1


def test_doppioni_tanti_messaggi_diversi_non_costano():
    d = r.Doppioni()
    t = time.perf_counter()
    for i in range(20_000):
        d.nuovo(f"messaggio {i}", "nvda", 10.0 + i * 1e-5)
    assert time.perf_counter() - t < 3.0             # largo: conta che non sia quadratico
    assert len(d._quando) <= 20_000 and d.nuovo("messaggio 1", "nvda", 20.0) and len(d._quando) == 1


def test_ingresso_pieno_non_lavora_e_non_riempie_il_diario(caplog):
    import logging

    visti = []
    i = r.Ingresso(visti.append)
    with caplog.at_level(logging.INFO, logger="grillo.ricevitori"):
        for n in range(5000):
            i.testo(f"riga {n}", "nvda")
    assert len(visti) == r.IN_CODA
    assert len(caplog.records) <= 2                  # un avviso, non uno per messaggio scartato
    assert len(i._doppioni._quando) <= r.IN_CODA


def test_oggetto_jaws_tace_quando_il_ricevitore_e_spento(monkeypatch):
    visti = []
    monkeypatch.setattr(r, "_ingresso_jaws", r.Ingresso(visti.append))
    oggetto = r.OggettoJaws()
    assert oggetto.SayString("uno", False) is True
    monkeypatch.setattr(r, "_ingresso_jaws", None)   # Grillo si è fatto da parte: l'app tiene ancora l'oggetto
    assert oggetto.SayString("due", False) is False
    assert [e[1] for e in visti] == ["uno"]


def test_nvda_riga_enorme_non_rompe_la_lettura(tmp_path):
    visti = []
    comando = _figlio(tmp_path, ["pronto", "testo\t" + "x" * 3_000_000, "testo\tdopo"])
    n = r.RicevitoreNvda(r.Ingresso(visti.append), comando)
    assert n.avvia()
    assert _aspetta(lambda: len(visti) == 2, 10)
    assert len(visti[0][1]) <= r.LUNGO and visti[1][1] == "dopo"
    n.ferma()


def test_nvda_se_la_lettura_si_rompe_il_figlio_si_chiude(tmp_path):
    class Rotto:
        def testo(self, grezzo, canale):
            raise MemoryError

    n = r.RicevitoreNvda(Rotto(), _figlio(tmp_path, ["pronto", "testo\tuno"]))
    assert n.avvia()
    assert _aspetta(lambda: not n.attivo)            # non resta «attivo» con nessuno che legge
    n.ferma()


def test_nvda_non_scrive_nel_diario_a_ogni_tentativo(tmp_path, caplog):
    import logging

    n = r.RicevitoreNvda(r.Ingresso(lambda e: None), [str(tmp_path / "non_esiste.exe")])
    with caplog.at_level(logging.INFO, logger="grillo.ricevitori"):
        for _ in range(5):
            assert not n.avvia()
    assert not caplog.records and n.motivo           # il motivo lo scrive il sorvegliante, una volta


def test_ssml_con_commenti_e_cdata():
    assert r.senza_ssml("<speak><!-- nota > per chi legge -->uno<![CDATA[ due ]]> tre</speak>") == "uno due tre"
    assert r.senza_ssml("<speak>prima<!-- mai chiuso") == "prima"
    assert r.senza_ssml("<!--" * 50_000 + "fine") is not None       # non quadratico


def test_ssml_tagliato_a_meta_marcatore_non_dice_il_marcatore():
    ssml = "parola" + " " * 19_986 + '<break time="500ms"/> fine'    # il taglio a GREZZO cade dentro il marcatore
    assert len(ssml) > r.GREZZO and "<" in ssml[:r.GREZZO][-10:]
    detto = r.senza_ssml(ssml)
    assert "<" not in detto and "break" not in detto
    assert r.senza_ssml("due < tre") == "due < tre"                  # non tagliato: un «<» da solo resta


def test_ingresso_pieno_non_lavora_nemmeno_l_ssml(monkeypatch):
    lavorati = []
    i = r.Ingresso(lambda e: None)
    for n in range(r.IN_CODA):
        i.testo(f"<speak>riga {n}</speak>", "nvda", ssml=True)
    monkeypatch.setattr(r, "senza_ssml", lambda ssml: lavorati.append(ssml) or "")
    i.testo("<speak>in più</speak>", "nvda", ssml=True)
    assert not lavorati                                # coda piena: scartato prima di ogni lavoro


def test_ingresso_ssml(tmp_path):
    visti = []
    r.Ingresso(visti.append).testo("<speak>uno <mark name='m'/>due</speak>", "nvda", ssml=True)
    assert [e[1] for e in visti] == ["uno due"]


def test_nvda_pronto_con_una_versione_dopo(tmp_path):
    # Un programma più nuovo può aggiungere qualcosa dopo «pronto»: il codice di oggi lo accetta.
    visti = []
    n = r.RicevitoreNvda(r.Ingresso(visti.append), _figlio(tmp_path, ["pronto 2", "novita\tignorata", "testo\tuno"]))
    assert n.avvia()
    assert _aspetta(lambda: len(visti) == 1) and visti[0][1] == "uno"
    n.ferma()
    assert not r.RicevitoreNvda(r.Ingresso(visti.append), _figlio(tmp_path, ["prontissimo"])).avvia()


def test_braille_string_di_jaws():
    assert r.braille_string('BrailleString("Salvato")') == "Salvato"
    assert r.braille_string(' BrailleString ( "a \\"b\\" c\\\\" ) ') == 'a "b" c\\'
    assert r.braille_string("BrailleString(\"\")") == ""
    for no in ('SayString("x")', 'BrailleString("x") + Beep()', "BrailleString(x)", None, 3,
               'BrailleString("' + "x" * (r.GREZZO + 100) + '")'):
        assert r.braille_string(no) is None


def test_il_braille_delle_app_va_in_coda_come_la_voce_ma_per_conto_suo():
    visti = []
    i = r.Ingresso(visti.append)
    i.testo("Salvato", "nvda")
    i.braille("Salvato", "nvda")      # lo stesso testo, ma per la barra: non è un doppione della voce
    i.braille("Salvato", "jaws")      # questo sì, dall'altro canale
    i.braille("  ", "jaws")
    assert [(e[0], e[1], e[2]) for e in visti] == [("detto_da_app", "Salvato", "nvda"),
                                                   ("braille_da_app", "Salvato", "nvda")]


def test_nvda_riceve_il_braille(tmp_path):
    visti = []
    n = r.RicevitoreNvda(r.Ingresso(visti.append), _figlio(tmp_path, ["pronto", "braille\tRiga 3 \x07colonna 5"]))
    assert n.avvia()
    assert _aspetta(lambda: len(visti) == 1)
    assert visti[0][:3] == ("braille_da_app", "Riga 3 colonna 5", "nvda")
    n.ferma()
